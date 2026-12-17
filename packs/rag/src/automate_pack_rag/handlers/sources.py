"""``/rag list``: fontes locais, índice e saúde opcional."""

from __future__ import annotations

import json
import time

from rich.markup import escape

from automate_pack_rag.core import index, output, render
from automate_pack_rag.core import sources as sources_core


def run(pack, parsed):
    started = time.perf_counter()
    try:
        sources = sources_core.load_sources()
    except Exception as exc:  # noqa: BLE001 - config é opcional
        message = f"falha ao ler a configuração do /rag: {exc}"
        print(f"[red]{escape(message)}[/red]")
        output.emit(
            "/rag list",
            "erro de configuração",
            message,
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc), "sources": []}

    if not sources:
        message = sources_core.unavailable_message()
        print(escape(message))
        output.emit(
            "/rag list",
            "nenhuma fonte configurada",
            message,
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": "nenhuma fonte configurada", "sources": []}

    default = sources_core.default_name()
    if not default and len(sources) == 1:
        default = next(iter(sources))

    print("[bold]Fontes de RAG:[/bold]")
    print(escape(render.render_sources(sources, default)))
    print()
    print(f"padrão: {default or '(informe --source)'}")

    checks: dict[str, dict] = {}
    if parsed.get("check"):
        print()
        print("[bold]Saúde:[/bold]")
        for name, source in sources.items():
            status = index.status(source)
            orphan_paths = index.orphans(source)
            checks[name] = {"index": status, "orphans": orphan_paths}
            index_label = "ok" if status["has_index"] else "ausente"
            print(
                f"  {name}: índice={index_label} "
                f"({status['num_chunks']} chunk(s))"
            )
            if orphan_paths:
                print(
                    f"    aviso: {len(orphan_paths)} órfão(s) no índice "
                    "(arquivo removido do raw); rode `/rag ingest`"
                )
                for orphan in orphan_paths:
                    print(f"      - {escape(orphan)}")

    data = {
        "sources": [source.describe() for source in sources.values()],
        "default": default,
        "checks": checks,
    }
    output.emit(
        "/rag list",
        f"{len(sources)} fonte(s)",
        json.dumps(data, ensure_ascii=False, indent=2),
        started=started,
    )
    return True, data
