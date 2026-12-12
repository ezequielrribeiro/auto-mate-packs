"""``/rag search``: busca híbrida local."""

from __future__ import annotations

import json
import time

from rich.markup import escape

from automate_pack_rag.core import output, render, search
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    started = time.perf_counter()
    as_json = bool(parsed.get("json"))
    copy = bool(parsed.get("clipboard"))

    try:
        source = get_source(parsed.get("source"))
        payload = search.search(
            source,
            parsed["query"],
            top_k=parsed.get("top_k"),
            doc_type=parsed.get("doc_type"),
        )
    except RagConfigError as exc:
        message = str(exc)
        if as_json:
            print(json.dumps({"error": message}, ensure_ascii=False))
        else:
            print(f"[red]{escape(message)}[/red]")
            output.emit(
                "/rag search",
                "falha na busca",
                message,
                status="error",
                exit_code=1,
                started=started,
            )
        return False, {"error": message}
    except (OSError, ValueError) as exc:
        message = f"falha na busca: {exc}"
        if as_json:
            print(json.dumps({"error": message}, ensure_ascii=False))
        else:
            print(f"[red]{escape(message)}[/red]")
            output.emit(
                "/rag search",
                "falha na busca",
                message,
                status="error",
                exit_code=1,
                started=started,
            )
        return False, {"error": message}

    data = {
        "source": source.name,
        "count": payload.get("count", len(payload.get("results") or [])),
        "doc_type_used": payload.get("doc_type_used"),
        "results": payload.get("results") or [],
        "copied": False,
    }
    details = render.render_summary(payload) + "\n\n" + render.render_hits(payload)
    summary = f"{data['count']} trecho(s) (doc_type={data['doc_type_used']})"

    if as_json:
        if copy:
            _truncated, data["copied"] = output.emit(
                "/rag search",
                summary,
                details,
                started=started,
                clipboard=True,
                print_block=False,
            )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return True, data

    _truncated, data["copied"] = output.emit(
        "/rag search",
        summary,
        details,
        started=started,
        clipboard=copy,
    )
    return True, data
