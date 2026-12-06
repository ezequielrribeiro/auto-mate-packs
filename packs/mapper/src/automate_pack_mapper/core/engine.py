"""Motor de execução das tarefas de mapeamento.

Sem contrato de blocos: ``run`` valida os parâmetros no catálogo, aplica a
confirmação de escrita e chama o handler diretamente. O resultado continua
saindo no envelope ``automate-result``; a pasta ``runs/<id>`` guarda só
logs de progresso.
"""

import json
import os
import time
import traceback
import uuid

from .catalog import get_task, load_tasks
from .config import get_output, get_workspace, load_config
from . import redact
from .formatter import format_result, mask_secrets
from .sinks import emit
from automate.packs.confirm import get_confirm_handler, set_confirm_handler

from .task_types import TaskContext


def new_id() -> str:
    return f"c-{uuid.uuid4().hex[:8]}"


def _error_details(exc: Exception) -> str:
    """Detalhes de uma exceção inesperada, com o caminho quando for OSError."""
    lines = [f"{type(exc).__name__}: {exc}"]
    filename = getattr(exc, "filename", None)
    if filename:
        lines.append(f"caminho: {filename}")
    winerror = getattr(exc, "winerror", None)
    if winerror:
        lines.append(f"winerror: {winerror}")

    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    lines.extend(["", trace[-3000:]])
    return "\n".join(lines)


class MapperEngine:
    def __init__(
        self,
        config_path: str | None = None,
        interactive: bool = True,
        yes: bool = False,
        dry_run: bool = False,
        sinks: list[str] | None = None,
        config: dict | None = None,
        pack: str | None = None,
        project: str | None = None,
    ):
        self.config = (
            config if config is not None else load_config(config_path, project)
        )
        self.workspace = get_workspace(self.config)
        self.output = get_output(self.config)
        self.pack = pack
        self.interactive = interactive
        self.yes = yes
        self.dry_run = dry_run
        self.sinks = sinks or self.output.get("default_sinks", ["stdout"])
        self.max_chars = int((self.output.get("max_chars") or {}).get("clipboard", 12000))
        load_tasks()

    def _run_dir(self, run_id: str) -> str:
        """Pasta da execução para logs de progresso (sem histórico indexado)."""
        path = os.path.join(self.workspace, "runs", run_id)
        os.makedirs(path, exist_ok=True)
        return path

    # ------------------------------------------------------------------
    def run(
        self,
        task: str,
        params: dict | None = None,
        *,
        yes: bool = False,
        dry_run: bool | None = None,
        origin: str = "user",
        emit_result: bool = True,
    ) -> tuple[str, str]:
        """Executa uma tarefa e devolve ``(texto, status)``."""
        start = time.time()
        block_id = new_id()
        params = dict(params or {})
        dry_run = self.dry_run if dry_run is None else dry_run

        spec = get_task(task)
        if spec is None:
            return self._finish(
                block_id,
                task,
                "denied",
                3,
                start,
                f"tarefa desconhecida: {task}",
                "",
                [],
                params,
                emit_result,
            )

        missing = [name for name in spec.required if name not in params]
        if missing:
            return self._finish(
                block_id,
                task,
                "error",
                2,
                start,
                f"parâmetros obrigatórios ausentes: {', '.join(missing)}",
                "",
                [],
                params,
                emit_result,
            )

        allowed = set(spec.required) | set(spec.optional)
        unknown = sorted(set(params) - allowed)
        if unknown:
            return self._finish(
                block_id,
                task,
                "error",
                2,
                start,
                f"parâmetros desconhecidos: {', '.join(unknown)}",
                "",
                [],
                params,
                emit_result,
            )

        approved = bool(yes or self.yes)
        if spec.intent != "read" and not approved:
            if not self.interactive:
                return self._finish(
                    block_id,
                    task,
                    "denied",
                    3,
                    start,
                    "escrita requer confirmação interativa (use --yes)",
                    "",
                    [],
                    params,
                    emit_result,
                )
            preview = self._preview(spec, params)
            if not self._confirm(task, params, preview):
                return self._finish(
                    block_id,
                    task,
                    "denied",
                    3,
                    start,
                    "recusado pelo usuário",
                    "",
                    [],
                    params,
                    emit_result,
                )

        if dry_run:
            if "dry_run" in allowed:
                params.setdefault("dry_run", True)
            else:
                return self._finish(
                    block_id,
                    task,
                    "success",
                    0,
                    start,
                    "dry-run: não executado",
                    "",
                    [],
                    params,
                    emit_result,
                )

        ctx = TaskContext(
            config=self.config,
            workspace=self.workspace,
            run_dir=self._run_dir(block_id),
            interactive=self.interactive,
            yes=approved,
            dry_run=dry_run,
            origin=origin,
        )

        try:
            result = spec.handler(ctx, params)
        except PermissionError as exc:
            return self._finish(
                block_id, task, "denied", 3, start, str(exc), "", [], params, emit_result
            )
        except Exception as exc:  # noqa: BLE001
            return self._finish(
                block_id,
                task,
                "error",
                1,
                start,
                f"erro ao executar: {exc}",
                _error_details(exc),
                [],
                params,
                emit_result,
            )

        status = result.status or ("success" if result.success else "failure")
        return self._finish(
            block_id,
            task,
            status,
            result.exit_code,
            start,
            result.summary,
            result.details,
            result.artifacts,
            params,
            emit_result,
            result.hint,
            result.meta,
        )

    # ------------------------------------------------------------------
    def _preview(self, spec, params: dict) -> str | None:
        """Texto exibido antes da confirmação (ex.: diff da ficha a gravar)."""
        if spec.preview_fn is None:
            return None
        try:
            ctx = TaskContext(
                config=self.config,
                workspace=self.workspace,
                run_dir=self._run_dir("preview"),
                interactive=self.interactive,
                yes=self.yes,
                dry_run=True,
                origin="user",
            )
            return spec.preview_fn(ctx, params)
        except Exception as exc:  # noqa: BLE001 - a prévia nunca impede a tarefa
            return f"(prévia indisponível: {exc})"

    def _confirm(self, task: str, params: dict, preview: str | None = None) -> bool:
        handler = get_confirm_handler()
        if handler is not None:
            try:
                return bool(handler(task, dict(params), preview))
            except Exception:  # noqa: BLE001 - host indisponível não autoriza
                return False

        print(f"\n[mapper] tarefa de escrita: {task}")
        print(json.dumps(params, ensure_ascii=False, indent=2))
        if preview:
            print(preview)
        try:
            answer = input("Executar? [y/N] ").strip().lower()
        except EOFError:
            return False
        return answer in ("y", "yes", "s", "sim")

    def _finish(
        self,
        block_id: str,
        task: str,
        status: str,
        exit_code: int,
        start: float,
        summary: str,
        details: str,
        artifacts: list[str],
        params: dict,
        emit_result: bool = True,
        hint: str = "",
        meta: dict | None = None,
    ) -> tuple[str, str]:
        duration = int((time.time() - start) * 1000)
        summary = mask_secrets(summary, self.config)
        details = mask_secrets(details, self.config)

        policy = redact.get_policy(self.config)
        if policy.enabled:
            stats: dict = {}
            details, stats = redact.redact_text(details, policy, stats)
            summary, stats = redact.redact_text(summary, policy, stats)
            if stats:
                summary = f"{summary} [redact: {redact.format_stats(stats)}]"

        text, _truncated = format_result(
            block_id,
            task,
            status,
            exit_code,
            duration,
            summary,
            details,
            artifacts,
            self.max_chars,
            hint,
        )

        if emit_result:
            emit(text, self.sinks)
        return text, status
