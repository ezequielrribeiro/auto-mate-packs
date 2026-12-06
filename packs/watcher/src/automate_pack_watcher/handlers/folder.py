"""``/watcher folder``: observador de pasta."""

from __future__ import annotations

from rich.markup import escape

from automate_pack_watcher.core import config, process

from . import common


def _load():
    try:
        return config.load_settings()
    except config.WatcherConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return None


def run(pack, parsed):
    action = parsed.action
    settings = _load()
    if settings is None:
        return False, {"error": "configuração inválida"}

    if action == "start":
        try:
            source = config.folder_source(
                settings,
                name=parsed.get("name"),
                path=parsed.get("path"),
                include=parsed.get("include"),
                exclude=parsed.get("exclude"),
                settle_ms=parsed.get("settle_ms"),
                interval_ms=parsed.get("interval_ms"),
                include_existing=parsed.get("include_existing"),
                command=parsed.get("command"),
            )
        except config.WatcherConfigError as exc:
            print(f"[red]{escape(str(exc))}[/red]")
            return False, {"error": str(exc)}

        max_cycles = parsed.get("max_cycles") or 0
        dry_run = bool(parsed.get("dry_run"))
        if parsed.get("foreground"):
            result = process.run_foreground(
                source,
                settings,
                max_cycles=max_cycles,
                dry_run=dry_run,
            )
        else:
            result = process.start(
                source,
                settings,
                max_cycles=max_cycles,
                dry_run=dry_run,
            )
        common.print_start(result)
        return result.success, result.to_dict()

    if action == "stop":
        results = process.stop(
            settings,
            name=parsed.get("name"),
            timeout=parsed.get("timeout") or 15,
        )
        ok = common.print_stop(results)
        return ok, {"results": [item.to_dict() for item in results]}

    tail_lines = parsed.get("tail")
    tail_lines = 20 if tail_lines is None else tail_lines
    instances = process.status(
        settings,
        name=parsed.get("name"),
        tail_lines=tail_lines,
    )
    common.print_status(instances, tail=bool(tail_lines))
    return True, {"instances": [item.to_dict() for item in instances]}
