"""``/rag import``: copia documentos para o raw da fonte local."""

from __future__ import annotations

import json
import time

from rich.markup import escape

from automate_pack_rag.core import ingest, output
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    started = time.perf_counter()
    try:
        source = get_source(parsed.get("source"))
        result = ingest.import_files(
            source,
            parsed["path"],
            parsed["kind"],
            sync=bool(parsed.get("sync")),
        )
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        output.emit(
            "/rag import",
            "falha ao importar",
            str(exc),
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc)}
    except (OSError, ValueError) as exc:
        message = f"falha ao importar: {exc}"
        print(f"[red]{escape(message)}[/red]")
        output.emit(
            "/rag import",
            "falha ao importar",
            message,
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc)}

    print(f"[green]/rag import[/green] fonte={source.name} tipo={result.kind}")
    print(
        f"{result.count} arquivo(s) copiado(s) para {escape(result.destination)}"
        + (f" ({result.tickets} ticket(s))" if result.tickets else "")
        + (f"; {result.skipped} ignorado(s)" if result.skipped else "")
    )
    for path in result.files:
        print(f"  - {escape(path)}")
    if result.removed:
        print(f"{len(result.removed)} arquivo(s) removido(s) do destino:")
        for path in result.removed:
            print(f"  - {escape(path)}")

    data = {
        "source": source.name,
        "kind": result.kind,
        "count": result.count,
        "tickets": result.tickets,
        "skipped": result.skipped,
        "destination": result.destination,
        "files": result.files,
        "removed": result.removed,
    }
    output.emit(
        "/rag import",
        f"{result.count} arquivo(s) importado(s)",
        json.dumps(data, ensure_ascii=False, indent=2),
        started=started,
    )
    return True, data
