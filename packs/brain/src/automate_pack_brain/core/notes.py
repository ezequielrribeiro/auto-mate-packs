"""Leitura, filtros e relações das notas do brain."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from automate_pack_brain.core import frontmatter
from automate_pack_brain.core.frontmatter import FrontmatterError
from automate_pack_brain.core.store import (
    NOTE_GLOB,
    SESSION_GLOB,
    Store,
    read_text,
)

NOTE_SCHEMA = "brain.note.v1"
SESSION_SCHEMA = "brain.session.v1"
NOTE_KINDS = ("adr", "decision", "concept", "bug", "runbook")
SESSION_STATUSES = ("in-progress", "done", "blocked")
NOTE_STATUSES = ("active", "superseded", "archived")

WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
HEADING_RE = re.compile(r"^##\s+(.+?)\s*$")


def fold(text: str) -> str:
    """Minúsculas e sem acentos (usado em busca e comparação)."""
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def normalize_touch(value: str) -> str:
    """Mesma normalização do ``/mapper``: ``\\``→``/``, minúsculas, sem ``./``."""
    text = str(value or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lower()


def normalize_touches(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values or ():
        clean = normalize_touch(value)
        if clean and clean not in seen:
            seen.add(clean)
            result.append(clean)
    return result


@dataclass
class Note:
    """Uma nota de conhecimento ou sessão carregada do disco."""

    path: Path
    rel: str
    data: dict
    body: str
    source: str  # "note" | "session"

    @property
    def id(self) -> str:
        return str(self.data.get("id") or self.path.stem)

    @property
    def title(self) -> str:
        title = str(self.data.get("title") or "").strip()
        if title:
            return title
        heading = next((line[3:].strip() for line in self.body.splitlines() if line.startswith("## ")), "")
        return heading or self.path.stem

    @property
    def type(self) -> str:
        return str(self.data.get("type") or self.source)

    @property
    def kind(self) -> str:
        return str(self.data.get("kind") or "")

    @property
    def status(self) -> str:
        return str(self.data.get("status") or "")

    @property
    def project(self) -> str:
        return str(self.data.get("project") or "")

    @property
    def tags(self) -> list[str]:
        value = self.data.get("tags")
        return [str(item) for item in value] if isinstance(value, (list, tuple)) else []

    @property
    def touches(self) -> list[str]:
        value = self.data.get("touches")
        return [str(item) for item in value] if isinstance(value, (list, tuple)) else []

    @property
    def related(self) -> list[str]:
        value = self.data.get("related")
        return [str(item) for item in value] if isinstance(value, (list, tuple)) else []

    @property
    def pinned(self) -> bool:
        return self.data.get("pinned") is True

    @property
    def date(self) -> str:
        for key in ("date", "created", "updated"):
            value = self.data.get(key)
            if value:
                return str(value)
        try:
            return datetime.fromtimestamp(self.path.stat().st_mtime).astimezone().isoformat(
                timespec="seconds"
            )
        except OSError:
            return ""

    @property
    def updated(self) -> str:
        return str(self.data.get("updated") or self.date)

    @property
    def schema(self) -> str:
        return str(self.data.get("schema") or "")


def build(path: Path, root: Path, document: frontmatter.Document, source: str) -> Note:
    rel = path
    try:
        rel = path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        pass
    return Note(path=path, rel=rel.as_posix(), data=document.data, body=document.body, source=source)


def load(path: Path, root: Path, source: str) -> Note:
    document = frontmatter.parse(read_text(path))
    return build(path, root, document, source)


def scan(store: Store, source: str = "note") -> list[Note]:
    """Notas válidas, ignorando arquivos com frontmatter inválido."""
    folder = store.knowledge_dir if source == "note" else store.sessions_dir
    pattern = NOTE_GLOB if source == "note" else SESSION_GLOB
    if not folder.is_dir():
        return []
    notes: list[Note] = []
    for path in sorted(folder.glob(pattern)):
        try:
            notes.append(load(path, store.root, source))
        except (OSError, FrontmatterError):
            continue
    return notes


def sessions(store: Store) -> list[Note]:
    """Sessões da mais recente para a mais antiga (ordem do nome)."""
    return sorted(scan(store, "session"), key=lambda note: note.path.name, reverse=True)


def notes(store: Store) -> list[Note]:
    return scan(store, "note")


def _touch_match(stored: str, wanted: str) -> bool:
    return stored == wanted or stored.startswith(wanted + "/") or wanted.startswith(stored + "/")


def filter_notes(
    items: list[Note],
    *,
    kind: str | None = None,
    tag: str | None = None,
    touches: list[str] | None = None,
    since: str | None = None,
) -> list[Note]:
    """Filtros aplicados antes do score (busca) e na listagem."""
    wanted_kind = fold(kind) if kind else ""
    wanted_tag = fold(tag) if tag else ""
    wanted_touches = normalize_touches(touches)
    result = []
    for note in items:
        if wanted_kind and fold(note.kind) != wanted_kind:
            continue
        if wanted_tag and wanted_tag not in [fold(item) for item in note.tags]:
            continue
        if wanted_touches:
            stored = normalize_touches(note.touches)
            if not any(
                _touch_match(item, wanted) for item in stored for wanted in wanted_touches
            ):
                continue
        if since and note.updated[:10] < str(since)[:10]:
            continue
        result.append(note)
    return result


def by_id(items: list[Note], note_id: str) -> Note | None:
    wanted = str(note_id or "").strip().lower()
    for note in items:
        if note.id.lower() == wanted:
            return note
    return None


def by_title(items: list[Note], title: str) -> Note | None:
    wanted = fold(title).strip()
    for note in items:
        if fold(note.title).strip() == wanted:
            return note
    return None


def session_sections(note: Note) -> dict[str, list[str]]:
    """``## Título`` → linhas do corpo (na ordem do arquivo)."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in note.body.splitlines():
        match = HEADING_RE.match(line)
        if match:
            current = match.group(1).strip()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return {key: [line for line in value] for key, value in sections.items()}


def section_text(note: Note, heading: str) -> str:
    lines = session_sections(note).get(heading) or []
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def wikilinks(text: str) -> list[str]:
    return [match.group(1).strip() for match in WIKILINK_RE.finditer(text or "") if match.group(1).strip()]


def backlinks(note: Note, items: list[Note]) -> list[Note]:
    """Notas que citam o id ou o título desta (``related``, wikilink ou id no corpo)."""
    wanted_id = note.id.lower()
    wanted_title = fold(note.title).strip()
    pattern = re.compile(
        rf"(?<![a-z0-9_-]){re.escape(wanted_id)}(?![a-z0-9_-])"
    )
    result: list[Note] = []
    for other in items:
        if other.id == note.id:
            continue
        linked = {fold(target).strip() for target in other.related}
        linked.update(fold(target).strip() for target in wikilinks(other.body))
        if wanted_id in linked or wanted_title in linked or pattern.search(fold(other.body)):
            result.append(other)
    return sorted(result, key=lambda item: item.id)
