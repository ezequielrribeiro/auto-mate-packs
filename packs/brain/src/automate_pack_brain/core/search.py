"""Busca lexical determinística com ranking transparente (sem índice).

Pontos por campo: ``id`` 4 · ``title`` 5 · ``tags`` 3 · ``touches`` 2 ·
``body`` 1. Termos de 1–2 caracteres pesam menos; não há stemming nem
stopwords. O desempate é ``updated`` desc e depois ``id``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from automate_pack_brain.core.notes import Note, fold

TOKEN_RE = re.compile(r"[a-z0-9_]+")
WEIGHTS = {"id": 4.0, "title": 5.0, "tag": 3.0, "touches": 2.0, "body": 1.0}
FIELD_LABEL = {
    "id": "id",
    "title": "título",
    "tag": "tag",
    "touches": "touches",
    "body": "corpo",
}


def tokenize(text: str) -> list[str]:
    seen: set[str] = set()
    tokens: list[str] = []
    for token in TOKEN_RE.findall(fold(text)):
        if token and token not in seen:
            seen.add(token)
            tokens.append(token)
    return tokens


def _weight(token: str) -> float:
    if len(token) <= 2:
        return 0.3
    if len(token) == 3:
        return 0.6
    return 1.0


@dataclass
class Hit:
    note: Note
    score: float
    reason: str
    snippet: str


def _fields(note: Note, term: str) -> dict[str, float]:
    found: dict[str, float] = {}
    if term in note.id.lower():
        found["id"] = WEIGHTS["id"]
    title = fold(note.title)
    if term in title:
        found["title"] = WEIGHTS["title"]
    if any(term in fold(tag) for tag in note.tags):
        found["tag"] = WEIGHTS["tag"]
    if any(term in fold(item) for item in note.touches):
        found["touches"] = WEIGHTS["touches"]
    body = fold(note.body)
    if term in body:
        found["body"] = WEIGHTS["body"]
    return found


def _bonus(note: Note, term: str) -> float:
    title = fold(note.title).strip()
    bonus = 0.0
    if title == term:
        bonus += 6.0
    elif title.startswith(term):
        bonus += 2.0
    if re.search(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])", title):
        bonus += 3.0
    return bonus


def _snippet(note: Note, terms: list[str], *, radius: int = 1, width: int = 120) -> str:
    lines = note.body.splitlines()
    index = -1
    for position, line in enumerate(lines):
        lowered = fold(line)
        if any(term in lowered for term in terms):
            index = position
            break
    if index < 0:
        return ""
    start = max(index - radius, 0)
    end = min(index + radius + 1, len(lines))
    chunk = [line.strip() for line in lines[start:end] if line.strip()]
    if not chunk:
        return ""
    text = " / ".join(chunk)
    if len(text) > width:
        text = text[: width - 1].rstrip() + "…"
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(lines) else ""
    return f"{prefix}{text}{suffix}"


def search(
    items: list[Note], query: str, limit: int = 8, *, with_snippet: bool = True
) -> tuple[list[Hit], list[str]]:
    """Rankeia as notas; devolve ``(hits, termos)``."""
    terms = tokenize(query)
    if not terms:
        return [], []

    scored: list[Hit] = []
    for note in items:
        score = 0.0
        reasons: list[tuple[float, str]] = []
        for term in terms:
            weight = _weight(term)
            found = _fields(note, term)
            for field, base in found.items():
                score += base * weight
                reasons.append((base, f"{FIELD_LABEL[field]} contém \"{term}\""))
            if "title" in found:
                score += _bonus(note, term) * weight
            body_hits = fold(note.body).count(term)
            if body_hits > 1:
                score += min(body_hits - 1, 3) * 0.5
        if score <= 0:
            continue
        reason = max(reasons, key=lambda item: item[0])[1] if reasons else ""
        snippet = _snippet(note, terms) if with_snippet else ""
        scored.append(Hit(note=note, score=round(score, 3), reason=reason, snippet=snippet))

    scored.sort(key=lambda hit: (-hit.score, _updated_key(hit.note), hit.note.id))
    return scored[: max(1, limit)], terms


def _updated_key(note: Note) -> tuple[int, str]:
    # Ordenação desc por updated: inverte o texto via chave negativa simulada.
    return (-_ordinal(note.updated), note.id)


def _ordinal(value: str) -> int:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:14]
    return int(digits) if digits else 0
