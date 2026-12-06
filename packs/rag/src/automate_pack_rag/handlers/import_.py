"""``/rag import``: copia documentos para o staging da fonte."""

from rich.markup import escape

from automate_pack_rag.core import ingest
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    try:
        source = get_source(parsed.get("source"))
        result = ingest.import_files(source, parsed["path"], parsed["kind"])
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}
    except (OSError, ValueError) as exc:
        print(f"[red]falha ao importar: {escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    print(
        f"[green]/rag import[/green] fonte={source.name} tipo={result.kind}"
    )
    print(
        f"{result.count} arquivo(s) copiado(s) para {escape(result.destination)}"
        + (f" ({result.tickets} ticket(s))" if result.tickets else "")
        + (f"; {result.skipped} ignorado(s)" if result.skipped else "")
    )
    for path in result.files:
        print(f"  - {escape(path)}")

    return True, {
        "source": source.name,
        "kind": result.kind,
        "count": result.count,
        "tickets": result.tickets,
        "skipped": result.skipped,
        "destination": result.destination,
        "files": result.files,
    }
