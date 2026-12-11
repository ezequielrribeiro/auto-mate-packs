"""Renderização textual das respostas do ``/brain``."""

from __future__ import annotations

from automate_pack_brain.core.notes import Note

SESSION_SECTIONS = ("Estado atual", "Próximos passos", "Bloqueios", "Decisões")


def human_datetime(value: str) -> str:
    """``2026-12-08T22:15:03-03:00`` -> ``2026-12-08 22:15``."""
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text:
        text = text.replace("T", " ")
    return text[:16]


def block(title: str | None, body: str) -> tuple[str, str]:
    """Par ``(título, texto)`` já formatado com heading ``##``."""
    content = (body or "").strip("\n")
    if not title:
        return title, content
    return title, f"## {title}\n\n{content}" if content else f"## {title}"


def note_line(note: Note) -> str:
    kind = f" ({note.kind})" if note.kind else ""
    updated = f" — atualizado {note.updated[:10]}" if note.updated else ""
    return f"- {note.id} — {note.title}{kind}{updated}"


def session_heading(note: Note) -> str:
    label = human_datetime(note.date)
    return f"## {note.id}" + (f" — {label}" if label else "")


def session_meta(note: Note) -> str:
    parts = []
    if note.status:
        parts.append(f"status: {note.status}")
    branch = str(note.data.get("branch") or "")
    commit = str(note.data.get("commit") or "")
    if branch or commit:
        parts.append(f"git: {branch or '?'} @ {commit or '?'}")
    dirty = note.data.get("dirty")
    if isinstance(dirty, int) and dirty > 0:
        parts.append(f"{dirty} alterado(s)")
    return " • ".join(parts)


def apply_budget(
    blocks: list[tuple[str, str]], budget_chars: int
) -> tuple[str, int]:
    """Junta os blocos cortando por seção; devolve ``(texto, omitidos)``."""
    if not budget_chars or budget_chars <= 0:
        return "\n\n".join(text for _, text in blocks if text), 0

    out: list[str] = []
    used = 0
    omitted = 0
    cut = False
    for _, text in blocks:
        if not text:
            continue
        if cut:
            omitted += len(text)
            continue
        separator = 2 if out else 0
        remaining = budget_chars - used - separator
        if len(text) <= remaining:
            out.append(text)
            used += len(text) + separator
            continue
        keep = max(remaining - 160, 0)
        marker = (
            f"[omitido: {max(len(text) - keep, 0)} caracteres — "
            "use --full ou um --budget maior]"
        )
        piece = f"{text[:keep].rstrip()}\n{marker}" if keep else marker
        out.append(piece)
        omitted += max(len(text) - keep, 0)
        used = budget_chars
        cut = True
    return "\n\n".join(out), omitted


def hit_block(position: int, hit) -> str:
    note = hit.note
    score = f"{hit.score:g}"
    reason = f" — {hit.reason}" if hit.reason else ""
    lines = [f"{position}. {note.id} — {note.title} — {score}{reason}", f"   {note.rel}"]
    if hit.snippet:
        lines.append(f"   {hit.snippet}")
    return "\n".join(lines)
