"""``/rag reset``: remove índice e artefatos processados."""

from __future__ import annotations

import json
import time

from rich.markup import escape

from automate_pack_rag.core import index, output, service
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    started = time.perf_counter()
    try:
        source = get_source(parsed.get("source"))
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        output.emit(
            "/rag reset",
            "falha ao resolver a fonte",
            str(exc),
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc)}

    purge_raw = bool(parsed.get("purge_raw"))
    if not parsed.get("yes"):
        raw_note = (
            f" e os documentos em raw ({source.raw_dir})"
            if purge_raw
            else " (os documentos em raw não são apagados; use --purge-raw)"
        )
        message = (
            f"removeria o índice de {source.name}: {source.vector_db_dir} "
            f"e {source.processed_dir}{raw_note}.\n"
            "Repita com --yes."
        )
        print(f"[yellow]{escape(message)}[/yellow]")
        output.emit(
            "/rag reset",
            "confirmação necessária",
            message,
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": "confirmação necessária", "requires": "--yes"}

    try:
        removed = index.reset(source, purge_raw=purge_raw)
        service.clear_services(source.name)
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        output.emit(
            "/rag reset",
            "falha ao remover o índice",
            str(exc),
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc)}
    except OSError as exc:
        message = f"falha ao remover o índice: {exc}"
        print(f"[red]{escape(message)}[/red]")
        output.emit(
            "/rag reset",
            "falha ao remover o índice",
            message,
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": message}

    print(f"[green]índice de {source.name} removido[/green]")
    for path in removed:
        print(f"  - {escape(path)}")

    data = {"source": source.name, "removed": removed}
    output.emit(
        "/rag reset",
        f"{len(removed)} caminho(s) removido(s)",
        json.dumps(data, ensure_ascii=False, indent=2),
        started=started,
    )
    return True, data
