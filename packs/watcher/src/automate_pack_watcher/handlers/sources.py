"""``/watcher list``: presets de fontes e estado dos observadores."""

from __future__ import annotations

import json
import os

from rich.markup import escape

from automate_pack_watcher.core import config, process
from automate_pack_watcher.core.sources import clipboard_available


def _check(source) -> str:
    if source.is_clipboard:
        ok, error = clipboard_available()
        return "ok" if ok else error
    if source.is_folder:
        if not source.path:
            return "sem path"
        return "ok" if os.path.isdir(source.path) else f"pasta inexistente: {source.path}"
    return f"tipo desconhecido: {source.type}"


def run(pack, parsed):
    try:
        settings = config.load_settings()
    except config.WatcherConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    running = set(process.running_names(settings))
    if not settings.sources:
        print("[yellow]nenhuma fonte configurada; usando o preset implícito clip.[/yellow]")
        print(json.dumps(config.sample(), indent=2, ensure_ascii=False))
        print()

    check = bool(parsed.get("check"))
    rows = []
    for name, source in settings.sources.items():
        status = "rodando" if name in running else "parado"
        where = (
            f"pasta {source.path}"
            if source.is_folder
            else f"intervalo {source.interval_ms} ms"
        )
        extra = ""
        if check:
            extra = f" — check: {_check(source)}"
        print(
            f"* {escape(name)} [{source.type}] {escape(where)} "
            f"({status}){escape(extra)}"
        )
        rows.append(
            {
                "name": name,
                "type": source.type,
                "path": source.path,
                "interval_ms": source.interval_ms,
                "running": name in running,
                **({"check": _check(source)} if check else {}),
            }
        )

    print(
        f"\npasta de trabalho: {escape(settings.workspace)}\n"
        f"allow_write={settings.allow_write} "
        f"allow_destructive={settings.allow_destructive} "
        f"redact={settings.redact}"
    )
    return True, {
        "default": settings.default,
        "workspace": settings.workspace,
        "allow_write": settings.allow_write,
        "allow_destructive": settings.allow_destructive,
        "sources": rows,
    }
