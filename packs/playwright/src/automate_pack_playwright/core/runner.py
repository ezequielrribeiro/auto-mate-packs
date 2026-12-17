"""Execução dos comandos do ``playwright-cli`` e montagem do resultado."""

from __future__ import annotations

import os
import time
from pathlib import Path

from . import env, output
from .catalog import split_command
from .proc import first_line, run_process, strip_ansi
from .settings import Settings, load_settings

_POSITIONAL_FILENAME_COMMANDS = ("state-save", "video-start")
_GLOBAL_VALUE_OPTIONS = ("-s", "--session", "--config")


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _combine(stdout: str, stderr: str) -> str:
    text_out = (stdout or "").strip()
    text_err = (stderr or "").strip()
    if text_out and text_err:
        return f"{text_out}\n{text_err}"
    return text_out or text_err


def _build_env(settings: Settings) -> tuple[dict[str, str], Path]:
    proc_env = os.environ.copy()
    if not proc_env.get("PLAYWRIGHT_MCP_OUTPUT_DIR"):
        try:
            settings.output_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        proc_env["PLAYWRIGHT_MCP_OUTPUT_DIR"] = str(settings.output_dir)
    if settings.session and not proc_env.get("PLAYWRIGHT_CLI_SESSION"):
        proc_env["PLAYWRIGHT_CLI_SESSION"] = settings.session

    raw_output = proc_env.get("PLAYWRIGHT_MCP_OUTPUT_DIR") or str(settings.output_dir)
    output_dir = Path(raw_output).expanduser()
    if not output_dir.is_absolute():
        output_dir = (Path.cwd() / output_dir).resolve()
    return proc_env, output_dir


def _scan_files(root: Path) -> dict[str, tuple[int, int]]:
    state: dict[str, tuple[int, int]] = {}
    try:
        if not root.is_dir():
            return state
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                path = Path(dirpath) / name
                try:
                    stat = path.stat()
                except OSError:
                    continue
                state[str(path.resolve())] = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return state
    return state


def _file_state(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _looks_like_placeholder(value: str) -> bool:
    return not value or "<" in value or ">" in value


def _explicit_paths(
    argv: list[str], command: str | None, rest: list[str], cwd: Path
) -> list[Path]:
    candidates: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--filename" and index + 1 < len(argv):
            candidates.append(argv[index + 1])
            index += 2
            continue
        if token.startswith("--filename="):
            candidates.append(token.split("=", 1)[1])
        index += 1

    if command in _POSITIONAL_FILENAME_COMMANDS:
        skip_value = False
        for token in rest:
            if skip_value:
                skip_value = False
                continue
            if token in _GLOBAL_VALUE_OPTIONS:
                skip_value = True
                continue
            if token.startswith("-"):
                continue
            candidates.append(token)
            break

    result: list[Path] = []
    for value in candidates:
        if _looks_like_placeholder(value):
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = cwd / path
        result.append(path)
    return result


def _summary(label: str, ok: bool, result, settings: Settings) -> str:
    if result.timed_out:
        return f"{label}: timeout após {settings.timeout_ms} ms"
    if ok:
        return f"{label}: ok"
    error = first_line(result.stderr) or first_line(result.stdout)
    if not error:
        error = f"exit {result.returncode}"
    if len(error) > 180:
        error = error[:177].rstrip() + "..."
    return f"{label}: erro ({error})"


def fail_block(
    task: str,
    summary: str,
    details: str,
    *,
    settings: Settings | None = None,
    exit_code: int = 2,
    started: float | None = None,
) -> tuple[bool, dict]:
    """Emite um bloco de erro sem executar o CLI."""
    cfg = settings or load_settings()
    duration_ms = _elapsed_ms(started) if started is not None else 0
    truncated = output.emit_block(
        task,
        summary,
        details,
        status="error",
        exit_code=exit_code,
        duration_ms=duration_ms,
        artifacts=[],
        max_chars=cfg.max_chars,
    )
    return False, {
        "status": "error",
        "exit_code": exit_code,
        "summary": summary,
        "truncated": truncated,
    }


def blank_command_result(
    task: str = "playwright:run", *, settings: Settings | None = None
) -> tuple[bool, dict]:
    return fail_block(
        task,
        "informe um comando do playwright-cli",
        "Uso: /playwright run [opções globais] <comando> [args...]\n"
        "Exemplos: /playwright run -s=demo goto https://exemplo.com\n"
        "Consulte /playwright commands para a lista de comandos.",
        settings=settings,
        exit_code=2,
    )


def missing_cli_block(
    task: str,
    label: str,
    settings: Settings,
    *,
    started: float | None = None,
    reason: str = "",
) -> tuple[bool, dict]:
    details = (
        "playwright-cli não encontrado ou não executável.\n"
        + (f"motivo: {reason}\n" if reason else "")
        + "Execute /playwright install para instalar via npm e verificar "
        "Node.js >= 20, npm e browsers.\n"
        "Use /playwright doctor para ver o diagnóstico completo do ambiente."
    )
    return fail_block(
        task,
        f"{label}: playwright-cli não instalado",
        details,
        settings=settings,
        exit_code=127,
        started=started,
    )


def strip_host_flags(argv: list[str]) -> list[str]:
    """Descarta opções globais do host (watcher/MCP) antes do playwright-cli."""
    return [
        token
        for token in (str(item) for item in argv)
        if token
        not in ("--yes", "--no-yes", "--clipboard", "--no-clipboard")
        and not token.startswith("--yes=")
    ]


def run_playwright(
    argv: list[str],
    *,
    task: str,
    command_name: str | None = None,
    settings: Settings | None = None,
) -> tuple[bool, dict]:
    """Executa ``playwright-cli <argv>`` e devolve o bloco ``automate-result``."""
    started = time.perf_counter()
    cfg = settings or load_settings()
    raw_argv = strip_host_flags([str(item) for item in argv])
    if not raw_argv:
        return blank_command_result(task, settings=cfg)

    _pre, command, rest = split_command(raw_argv)
    label = command_name or command or raw_argv[0]

    resolution = env.resolve_cli(cfg)
    if not resolution.found:
        return missing_cli_block(
            task,
            label,
            cfg,
            started=started,
            reason=resolution.reason,
        )

    cwd = Path.cwd()
    proc_env, output_dir = _build_env(cfg)
    explicit_targets = _explicit_paths(raw_argv, command, rest, cwd)

    before_output = _scan_files(output_dir)
    before_explicit = {str(path.resolve()): _file_state(path) for path in explicit_targets}

    result = run_process(
        [*resolution.prefix, *raw_argv],
        timeout_ms=cfg.timeout_ms,
        cwd=str(cwd),
        env=proc_env,
    )
    duration_ms = _elapsed_ms(started)

    after_output = _scan_files(output_dir)
    artifacts: set[str] = set()
    for path, state in after_output.items():
        if before_output.get(path) != state:
            artifacts.add(path)
    for path in explicit_targets:
        key = str(path.resolve())
        state = _file_state(path)
        if state is not None and before_explicit.get(key) != state:
            artifacts.add(key)
    artifact_list = sorted(artifacts)

    details = strip_ansi(_combine(result.stdout, result.stderr)).strip()
    if not details:
        details = "(sem saída)"
    exit_code = 124 if result.timed_out else result.returncode
    ok = not result.timed_out and result.returncode == 0
    summary = _summary(label, ok, result, cfg)
    truncated = output.emit_block(
        task,
        summary,
        details,
        status="success" if ok else "error",
        exit_code=exit_code,
        duration_ms=duration_ms,
        artifacts=artifact_list,
        max_chars=cfg.max_chars,
    )
    return ok, {
        "command": command or label,
        "argv": raw_argv,
        "status": "success" if ok else "error",
        "exit_code": exit_code,
        "summary": summary,
        "artifacts": artifact_list,
        "truncated": truncated,
        "timed_out": result.timed_out,
    }
