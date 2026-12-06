"""Loop de observação: poll, regras, execução, estado e logs."""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass

from automate.result_block import copy_to_clipboard, format_result, new_id

from . import progress
from .blocks import parse_text
from .config import Settings, SourceConfig
from .executor import Executor
from .logs import EventLogger, now_iso
from .rules import expand_argv, rule_for
from .sources import FolderSource, build_source
from .state import ObserverState, SeenStore, remove, write_json


@dataclass
class LoopSummary:
    name: str
    type: str
    cycles: int = 0
    processed: int = 0
    errors: int = 0
    skipped: int = 0
    stop_reason: str = "finalizado"
    started_at: str = ""
    finished_at: str = ""


class WatcherLoop:
    """Executa o ciclo de uma fonte até stop, ``max_cycles`` ou Ctrl+C."""

    def __init__(
        self,
        source: SourceConfig,
        settings: Settings,
        executor: Executor,
        logger: EventLogger,
        paths: dict,
        *,
        source_obj=None,
        max_cycles: int = 0,
        dry_run: bool = False,
        sleep=time.sleep,
        now=time.time,
        publish=progress.publish,
    ):
        self.source = source
        self.settings = settings
        self.executor = executor
        self.logger = logger
        self.paths = paths
        self.max_cycles = max(0, int(max_cycles or 0))
        self.dry_run = bool(dry_run)
        self.sleep = sleep
        self.now = now
        self.publish = publish or progress.publish
        self.source_obj = source_obj or build_source(
            source, exclude_dirs=(settings.workspace,)
        )
        self.seen = (
            SeenStore.load(paths["seen"]) if source.is_folder else None
        )
        self.state = ObserverState(
            name=source.name, type=source.type, pid=os.getpid()
        )
        self._block_seen: dict[str, float] = {}
        self._dry_seen: set[str] = set()
        self._last_source_error = ""

    # ------------------------------------------------------------------ run
    def run(self) -> LoopSummary:
        self.state.started_at = now_iso()
        self.state.running = True
        self._save_state()
        self.logger.info(
            f"iniciando {self.source.type} (intervalo "
            f"{self.source.interval_ms} ms)"
        )

        reason = "finalizado"
        cycles = 0
        try:
            while True:
                if self._stop_requested():
                    reason = "stop"
                    break

                for event in self._poll():
                    self._handle(event)

                cycles += 1
                self.state.cycles = cycles
                self._save_state()
                if self.seen is not None and self.seen.dirty:
                    self.seen.save()

                if self._stop_requested():
                    reason = "stop"
                    break
                if self.max_cycles and cycles >= self.max_cycles:
                    reason = "max_cycles"
                    break
                self.sleep(max(self.source.interval_ms, 100) / 1000.0)
        except KeyboardInterrupt:
            reason = "interrompido"
        except Exception as exc:  # noqa: BLE001 - falha fica registrada no log
            reason = f"erro: {exc}"
            self.logger.info(f"erro fatal no loop: {exc}")

        self.state.running = False
        self.state.finished_at = now_iso()
        self.state.stop_reason = reason
        self._save_state()
        if self.seen is not None:
            self.seen.save()
        self.logger.info(f"encerrado: {reason}")
        remove(self.paths.get("stop", ""))
        return LoopSummary(
            name=self.source.name,
            type=self.source.type,
            cycles=self.state.cycles,
            processed=self.state.processed,
            errors=self.state.errors,
            skipped=self.state.skipped,
            stop_reason=reason,
            started_at=self.state.started_at,
            finished_at=self.state.finished_at,
        )

    # --------------------------------------------------------------- eventos
    def _stop_requested(self) -> bool:
        return os.path.isfile(self.paths.get("stop", ""))

    def _poll(self) -> list:
        try:
            if isinstance(self.source_obj, FolderSource):
                events = self.source_obj.poll(skip=self._seen_contains)
            else:
                events = self.source_obj.poll()
        except Exception as exc:  # noqa: BLE001
            self._log_source_error(str(exc))
            return []

        error = getattr(self.source_obj, "last_error", "")
        if error and error != self._last_source_error:
            self._log_source_error(error)
        elif not error:
            self._last_source_error = ""
        return events

    def _log_source_error(self, error: str) -> None:
        self._last_source_error = error
        self.logger.info(f"erro na fonte: {error}")

    def _seen_contains(self, key: str) -> bool:
        if key in self._dry_seen:
            return True
        return bool(self.seen is not None and key in self.seen)

    def _mark_seen(self, key: str) -> None:
        if not key:
            return
        if self.dry_run:
            self._dry_seen.add(key)
        elif self.seen is not None:
            self.seen.add(key)

    def _handle(self, event) -> None:
        if event.kind == "folder":
            self._handle_folder(event)
        else:
            self._handle_clipboard(event)

    def _handle_folder(self, event) -> None:
        if self._seen_contains(event.key):
            return
        if event.truncated:
            self.logger.info(f"{event.relative}: conteúdo truncado")
        rule = rule_for(self.source, event.relative)
        if rule.action == "ignore":
            self.state.skipped += 1
            self.logger.info(f"{event.relative}: ignorado pela regra")
            self._mark_seen(event.key)
            return

        if rule.action == "command":
            try:
                argv = expand_argv(
                    rule.command, path=event.path, mtime=event.mtime
                )
            except Exception as exc:  # noqa: BLE001
                self.state.errors += 1
                self.logger.info(f"{event.relative}: comando inválido: {exc}")
                self._mark_seen(event.key)
                return
            self._execute(argv, event)
        else:
            parsed = parse_text(
                event.text, max_commands=self.source.max_commands
            )
            self._warn(parsed.warnings, event)
            if parsed.empty:
                self.state.skipped += 1
                self.logger.info(f"{event.relative}: sem comandos")
            else:
                for line in parsed.commands:
                    self._execute_line(line, event)

        self._mark_seen(event.key)

    def _handle_clipboard(self, event) -> None:
        if event.truncated:
            self.logger.info("clipboard truncado")
        parsed = parse_text(
            event.text, max_commands=self.source.max_commands
        )
        self._warn(parsed.warnings, event)
        if parsed.empty:
            self.state.skipped += 1
            self.logger.info("clipboard sem comandos")
            return

        results = []
        for line in parsed.commands:
            if self._dedupe_block(line):
                self.state.skipped += 1
                self.logger.info(f"bloco repetido ignorado: {line}")
                continue
            results.append(self._execute_line(line, event))

        if self.source.write_result and results and not self.dry_run:
            self._write_result(results)

    def _warn(self, warnings: list[str], event) -> None:
        for warning in warnings:
            where = getattr(event, "relative", "") or "clipboard"
            self.logger.info(f"{where}: {warning}")

    # ------------------------------------------------------------- execução
    def _execute_line(self, line: str, event):
        result = self.executor.run_line(line, dry_run=self.dry_run)
        self._record(result, event)
        return result

    def _execute(self, argv: list[str], event):
        result = self.executor.execute_argv(argv, dry_run=self.dry_run)
        self._record(result, event)
        return result

    def _record(self, result, event) -> None:
        self.state.processed += 1
        if result.status in ("error", "blocked", "denied"):
            self.state.errors += 1
        self.state.last_event = now_iso()
        self.logger.event(
            {
                "source": self.source.name,
                "kind": event.kind,
                "file": getattr(event, "relative", "") or "",
                "command": result.command,
                "intent": result.intent,
                "status": result.status,
                "exit_code": result.exit_code,
                "duration_ms": result.duration_ms,
                "output": result.output,
                "reason": result.reason,
            }
        )
        self.publish(
            f"[watcher:{self.source.name}] {result.command} -> {result.status}"
        )
        if result.status in ("error", "blocked", "denied"):
            self._save_state()

    def _dedupe_block(self, line: str) -> bool:
        ttl = self.source.dedupe_ttl_s
        if ttl <= 0:
            return False
        digest = hashlib.sha256(line.encode("utf-8", "replace")).hexdigest()
        current = self.now()
        last = self._block_seen.get(digest)
        if last is not None and current - last < ttl:
            return True
        self._block_seen[digest] = current
        if len(self._block_seen) > 1000:
            cutoff = current - ttl
            self._block_seen = {
                key: stamp
                for key, stamp in self._block_seen.items()
                if stamp >= cutoff
            }
        return False

    def _write_result(self, results: list) -> None:
        details = []
        for result in results:
            line = f"- {result.status}: {result.command}"
            if result.output:
                line += "\n  " + result.output.replace("\n", "\n  ")
            details.append(line)
        duration = sum(result.duration_ms for result in results)
        block, _ = format_result(
            new_id(),
            f"watcher:{self.source.name}",
            "ok" if all(result.ok for result in results) else "error",
            0,
            duration,
            f"{len(results)} comando(s) observado(s)",
            "\n".join(details),
            [],
            12000,
            hint="aumente watcher.max_chars para ver mais",
        )
        copied = copy_to_clipboard(block)
        self.logger.info(
            "resultado copiado para o clipboard"
            if copied
            else "resultado não copiado (clipboard indisponível)"
        )

    def _save_state(self) -> None:
        try:
            write_json(self.paths["state_file"], self.state.to_dict())
        except OSError as exc:
            self.logger.info(f"não foi possível gravar o estado: {exc}")
