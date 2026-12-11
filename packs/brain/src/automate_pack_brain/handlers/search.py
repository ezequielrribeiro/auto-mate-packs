"""``/brain search``: busca lexical ranqueada com snippets."""

from __future__ import annotations

from automate_pack_brain.core import config, notes, render
from automate_pack_brain.core import search as core_search

from . import common


def run(pack, parsed):
    ctx = common.context(parsed)
    query = str(parsed.get("query") or "").strip()
    if not query:
        return common.fail("--query é obrigatório", kind="missing_required", missing=["query"])

    items = notes.filter_notes(
        notes.notes(ctx.store),
        kind=parsed.get("kind"),
        tag=parsed.get("tag"),
        touches=parsed.get("touches"),
        since=parsed.get("since"),
    )
    limit = common.parse_positive(
        parsed.get("limit"), config.search_limit(ctx.config), minimum=1
    )
    hits, terms = core_search.search(items, query, limit=max(len(items), 1))
    shown = hits[:limit]
    total = len(hits)

    payload = {
        "schema": "brain.search.v1",
        "project": ctx.project,
        "query": query,
        "terms": terms,
        "total": total,
        "hits": [
            {
                "id": hit.note.id,
                "title": hit.note.title,
                "path": hit.note.rel,
                "score": hit.score,
                "reason": hit.reason,
                "snippet": hit.snippet,
            }
            for hit in shown
        ],
    }

    lines = [
        f"# Busca: {query} (lexical)",
        f"- projeto: {ctx.project} — {len(items)} notas, {len(notes.sessions(ctx.store))} sessões",
        "",
    ]
    if not shown:
        lines.append("nenhum resultado")
    for position, hit in enumerate(shown, 1):
        lines.append(render.hit_block(position, hit))
    return common.emit(parsed, payload, "\n".join(lines))
