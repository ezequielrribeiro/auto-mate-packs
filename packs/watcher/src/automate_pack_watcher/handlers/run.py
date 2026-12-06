"""``/watcher run``: executa blocos uma vez, sem observador."""

from __future__ import annotations

import os

from rich.markup import escape

from automate_pack_watcher.core import blocks, config
from automate_pack_watcher.core.executor import Executor

MAX_FILE_CHARS = 1_000_000


def _read_file(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read(MAX_FILE_CHARS)


def _read_source(parsed) -> tuple[str, str]:
    text = parsed.get("text")
    path = parsed.get("file")
    clip = bool(parsed.get("clipboard"))
    chosen = [bool(text), bool(path), clip]
    if sum(1 for item in chosen if item) != 1:
        raise ValueError(
            "informe exatamente uma fonte: --text, --file ou --clipboard"
        )

    if text:
        return str(text), "text"
    if path:
        if not os.path.isfile(path):
            raise ValueError(f"arquivo não encontrado: {path}")
        return _read_file(path), "file"
    try:
        import pyperclip
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "pyperclip não instalado; rode `pip install -r "
            "requirements-watcher.txt`"
        ) from exc
    try:
        return pyperclip.paste() or "", "clipboard"
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"não foi possível ler o clipboard: {exc}") from exc


def _print_result(result) -> None:
    label = result.status
    color = "green" if result.status in ("ok", "dry-run") else "red"
    print(f"[{color}]{label}[/{color}] {escape(result.command)}")
    if result.reason:
        print(f"  {escape(result.reason)}")
    if result.status == "dry-run" and result.prepared:
        print(f"  executaria: {escape(result.prepared)}")
    if result.output and result.status != "dry-run":
        print(escape(result.output))


def run(pack, parsed):
    try:
        text, origin = _read_source(parsed)
    except (OSError, ValueError) as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    max_commands = parsed.get("max_commands") or 0
    parsed_text = blocks.parse_text(
        text, max_commands=max_commands, allow_bare=True
    )
    for warning in parsed_text.warnings:
        print(f"[yellow]{escape(warning)}[/yellow]")

    if not parsed_text.commands:
        print("[yellow]nenhum bloco automate encontrado.[/yellow]")
        return True, {
            "origin": origin,
            "commands": 0,
            "ok": 0,
            "failed": 0,
            "results": [],
            "warnings": parsed_text.warnings,
        }

    settings = config.load_execution_settings()
    executor = Executor(settings)
    dry_run = bool(parsed.get("dry_run"))
    results = executor.run_many(parsed_text.commands, dry_run=dry_run)

    for result in results:
        _print_result(result)

    ok = sum(1 for result in results if result.status in ("ok", "dry-run"))
    failed = len(results) - ok
    success = failed == 0
    if not success:
        print(f"[red]{failed} comando(s) falharam.[/red]")
    return success, {
        "origin": origin,
        "commands": len(results),
        "ok": ok,
        "failed": failed,
        "truncated": parsed_text.truncated,
        "warnings": parsed_text.warnings,
        "results": [result.to_dict() for result in results],
    }
