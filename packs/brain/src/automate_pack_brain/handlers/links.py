"""``/brain links``: relações explícitas, wikilinks e órfãos de uma nota."""

from __future__ import annotations

from automate_pack_brain.core import notes

from . import common


def _resolve(target: str, items: list[notes.Note]) -> notes.Note | None:
    return notes.by_id(items, target) or notes.by_title(items, target)


def run(pack, parsed):
    ctx = common.context(parsed)
    note_id = str(parsed.get("id") or "").strip()
    if not note_id:
        return common.fail("--id é obrigatório", kind="missing_required", missing=["id"])

    items = notes.notes(ctx.store)
    note = notes.by_id(items, note_id)
    if note is None:
        return common.fail(f"nota não encontrada: {note_id}")

    targets: list[str] = []
    for target in [*note.related, *notes.wikilinks(note.body)]:
        clean = str(target).strip()
        if clean and clean not in targets:
            targets.append(clean)

    outbound = []
    dangling = []
    for target in targets:
        resolved = _resolve(target, items)
        if resolved is None:
            dangling.append(target)
            outbound.append({"target": target, "found": False})
            continue
        outbound.append(
            {
                "target": target,
                "found": True,
                "id": resolved.id,
                "title": resolved.title,
                "file": resolved.rel,
            }
        )

    inbound = [
        {"id": item.id, "title": item.title, "file": item.rel}
        for item in notes.backlinks(note, items)
    ]

    payload = {
        "schema": "brain.links.v1",
        "id": note.id,
        "title": note.title,
        "outbound": outbound,
        "inbound": inbound,
        "dangling": dangling,
    }

    lines = [f"# Links: {note.id} — {note.title}", "", "Saída:"]
    if outbound:
        for item in outbound:
            if item["found"]:
                lines.append(f"- {item['target']} -> {item['id']} — {item['title']}")
            else:
                lines.append(f"- {item['target']} -> (órfão)")
    else:
        lines.append("- (nenhuma)")
    lines.extend(["", "Entrada:"])
    if inbound:
        lines.extend(f"- {item['id']} — {item['title']}" for item in inbound)
    else:
        lines.append("- (nenhuma)")
    if dangling:
        lines.extend(["", "Órfãos: " + ", ".join(dangling)])
    return common.emit(parsed, payload, "\n".join(lines))
