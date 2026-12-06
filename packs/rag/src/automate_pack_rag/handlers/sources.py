"""``/rag list``: fontes configuradas (e, opcionalmente, saúde)."""

from rich.markup import escape

from automate_pack_rag.core import client, render
from automate_pack_rag.core import sources as sources_core


def run(pack, parsed):
    try:
        sources = sources_core.load_sources()
    except Exception as exc:  # noqa: BLE001 - config é opcional
        print(f"[red]falha ao ler a configuração do /rag: {escape(str(exc))}[/red]")
        return False, {"error": str(exc), "sources": []}

    if not sources:
        print(escape(sources_core.unavailable_message()))
        return False, {"error": "nenhuma fonte configurada", "sources": []}

    default = sources_core.default_name()
    if not default and len(sources) == 1:
        default = next(iter(sources))

    print("[bold]Fontes de RAG:[/bold]")
    print(escape(render.render_sources(sources, default)))
    print()
    print(f"padrão: {default or '(informe --source)'}")

    checked = {}
    if parsed.get("check"):
        print()
        print("[bold]Saúde:[/bold]")
        for name, source in sources.items():
            ok, data = client.health(source)
            checked[name] = {
                "ok": ok,
                "status": data if isinstance(data, str) else "ok",
            }
            label = "ok" if ok else "indisponível"
            detail = "" if ok else f" — {data}"
            print(f"  {name}: {label}{escape(str(detail))}")

    return True, {
        "sources": [source.describe() for source in sources.values()],
        "default": default,
        "health": checked,
    }
