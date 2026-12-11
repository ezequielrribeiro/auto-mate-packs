"""``/brain resume``: contexto de retomada dentro de um orçamento de tokens."""

from __future__ import annotations

from automate_pack_brain.core import config, notes, render

from . import common


def _session_blocks(note: notes.Note, full: bool) -> list[tuple[str | None, str]]:
    heading = render.session_heading(note)
    meta = render.session_meta(note)
    blocks: list[tuple[str | None, str]] = [
        (None, heading + ("\n\n" + meta if meta else ""))
    ]
    if full:
        body = note.body.strip("\n")
        if body:
            blocks.append((None, body))
        return blocks
    for name in render.SESSION_SECTIONS:
        text = notes.section_text(note, name)
        if text:
            blocks.append((None, f"### {name}\n\n{text}"))
    return blocks


def run(pack, parsed):
    ctx = common.context(parsed)
    store = ctx.store

    last = common.parse_positive(
        parsed.get("last"), config.resume_last(ctx.config), minimum=1
    )
    last = min(last, config.MAX_LAST)
    budget = common.parse_positive(
        parsed.get("budget"), config.resume_budget(ctx.config), minimum=0
    )
    full = bool(parsed.get("full"))

    selected = notes.sessions(store)[:last]
    all_notes = notes.notes(store)
    pinned = sorted(
        (note for note in all_notes if note.pinned),
        key=lambda note: (note.updated, note.id),
        reverse=True,
    )
    recent = sorted(
        (note for note in all_notes if not note.pinned),
        key=lambda note: (note.updated, note.id),
        reverse=True,
    )[:5]
    fixed = pinned + recent

    header = [
        f"# Brain — {ctx.project}",
        "",
        f"root: {store.root}",
        f"notas: {len(all_notes)} • sessões: {len(notes.sessions(store))}",
    ]
    blocks: list[tuple[str | None, str]] = [(None, "\n".join(header))]

    if not selected:
        blocks.append(
            (
                None,
                "nenhuma sessão registrada; "
                'use /brain checkpoint --summary "..." ao encerrar o trabalho',
            )
        )
    for note in selected:
        blocks.extend(_session_blocks(note, full))

    if fixed:
        blocks.append(
            render.block(
                "Conhecimento fixado",
                "\n".join(render.note_line(note) for note in fixed),
            )
        )

    if all_notes:
        ordered = sorted(all_notes, key=lambda note: (note.updated, note.id), reverse=True)
        blocks.append(
            render.block(
                "Índice",
                "\n".join(render.note_line(note) for note in ordered),
            )
        )

    text, omitted = render.apply_budget(blocks, budget)
    chars = len(text)
    payload = {
        "schema": "brain.resume.v1",
        "project": ctx.project,
        "root": str(store.root),
        "sessions": [
            {
                "id": note.id,
                "date": note.date,
                "status": note.status,
                "file": note.rel,
            }
            for note in selected
        ],
        "knowledge": [
            {
                "id": note.id,
                "title": note.title,
                "kind": note.kind,
                "updated": note.updated,
                "file": note.rel,
            }
            for note in fixed
        ],
        "pinned": [note.id for note in pinned],
        "omitted": omitted,
        "chars": chars,
        "tokens_est": max(1, round(chars / 4)),
    }
    return common.emit(parsed, payload, text)
