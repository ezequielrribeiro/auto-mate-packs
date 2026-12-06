"""``/rag search``: consulta a API do backend e renderiza os trechos."""

import json

from rich.markup import escape

from automate_pack_rag.core import client, render
from automate_pack_rag.core.sources import RagConfigError, get_source


def run(pack, parsed):
    try:
        source = get_source(parsed.get("source"))
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    try:
        payload = client.search(
            source,
            parsed["query"],
            top_k=parsed.get("top_k"),
            doc_type=parsed.get("doc_type"),
        )
    except client.RagClientError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc), "source": source.name}

    if parsed.get("json"):
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        print(text)
    else:
        print(escape(render.render_summary(payload)))
        print()
        print(escape(render.render_hits(payload)))

    return True, {
        "source": source.name,
        "count": payload.get("count", len(payload.get("results") or [])),
        "doc_type_used": payload.get("doc_type_used"),
        "results": payload.get("results") or [],
    }
