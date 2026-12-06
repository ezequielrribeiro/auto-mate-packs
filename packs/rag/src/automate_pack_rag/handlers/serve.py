"""``/rag serve``: start, stop e status do backend por fonte."""

from rich.markup import escape

from automate_pack_rag.core import serve as serve_core
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    try:
        source = get_source(parsed.get("source"))
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    action = parsed.action or "status"
    host = parsed.get("host")
    port = parsed.get("port")

    try:
        if action == "status":
            result = serve_core.status(source, host, port)
        elif action == "start":
            result = serve_core.start(
                source, host, port, timeout=parsed.get("timeout") or 60
            )
        else:
            result = serve_core.stop(source, host, port)
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc), "source": source.name, "action": action}

    color = "green" if result.success else "red"
    print(f"[{color}]{escape(result.message)}[/{color}]")
    if result.details:
        print(escape(result.details))

    running = result.running
    return result.success, {
        "action": result.action,
        "source": source.name,
        "api": result.api,
        "running": running,
        "pid": result.pid,
        "log": result.log,
    }
