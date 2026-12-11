"""Layout do store Markdown: ids, nomes, escrita atômica e colisão.

O store é uma árvore de ``.md`` por projeto; ``brain.json`` é a única exceção
(não-Markdown) e guarda apenas metadados de conveniência. Nada aqui depende de
índice persistente.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

STORE_SCHEMA = "brain.store.v1"
SESSION_GLOB = "s-*.md"
NOTE_GLOB = "kn-*.md"
NOTE_ID_RE = re.compile(r"^kn-(\d+)")

MAX_SLUG = 40


def slugify(text: str, *, maxlen: int = MAX_SLUG) -> str:
    """Slug ASCII estável para nomes de arquivo."""
    folded = unicodedata.normalize("NFKD", str(text or ""))
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if maxlen and len(slug) > maxlen:
        slug = slug[:maxlen].rstrip("-")
    return slug or "nota"


def read_text(path: Path) -> str:
    """UTF-8 sem BOM, quebras normalizadas para ``\\n``."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_text(path: Path, text: str) -> Path:
    """Escrita atômica (tmp no mesmo diretório + ``os.replace``), UTF-8/LF."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not payload.endswith("\n"):
        payload += "\n"
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return path


@dataclass(frozen=True)
class Store:
    """Raiz de um projeto do brain."""

    root: Path
    project: str

    # ------------------------------------------------------------------ paths
    @property
    def sessions_dir(self) -> Path:
        return Path(self.root) / "sessions"

    @property
    def knowledge_dir(self) -> Path:
        return Path(self.root) / "knowledge"

    @property
    def meta_file(self) -> Path:
        return Path(self.root) / "brain.json"

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(Path(self.root).resolve()).as_posix()
        except (OSError, ValueError):
            return Path(path).as_posix()

    def at(self, relpath: str) -> Path:
        return Path(self.root) / relpath

    # ------------------------------------------------------------------- meta
    def meta(self) -> dict:
        try:
            data = json.loads(Path(self.meta_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_meta(self, data: dict) -> None:
        write_text(self.meta_file, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def ensure(self) -> list[str]:
        """Cria ``sessions/``, ``knowledge/`` e ``brain.json``; devolve o criado."""
        created: list[str] = []
        for folder in (self.sessions_dir, self.knowledge_dir):
            if not folder.is_dir():
                folder.mkdir(parents=True, exist_ok=True)
                created.append(folder.name + "/")
        if not self.meta_file.exists():
            self._write_meta(
                {
                    "schema": STORE_SCHEMA,
                    "project": self.project,
                    "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "next_note_id": 1,
                }
            )
            created.append("brain.json")
        return created

    # -------------------------------------------------------------------- ids
    def note_numbers(self) -> list[int]:
        numbers = []
        if self.knowledge_dir.is_dir():
            for path in self.knowledge_dir.glob(NOTE_GLOB):
                match = NOTE_ID_RE.match(path.name)
                if match:
                    numbers.append(int(match.group(1)))
        return numbers

    def next_note_id(self) -> tuple[str, int]:
        numbers = self.note_numbers()
        floor = int(self.meta().get("next_note_id") or 1)
        number = max([floor, *(value + 1 for value in numbers)])
        return f"kn-{number:04d}", number

    def bump_note_counter(self, number: int) -> None:
        meta = self.meta()
        if not meta:
            return  # sem brain.json o id vem da varredura; não recria sozinho
        if int(meta.get("next_note_id") or 1) > number:
            return
        meta["next_note_id"] = number + 1
        self._write_meta(meta)

    # ---------------------------------------------------------------- nomes
    def session_identity(self, now: datetime | None = None) -> str:
        """Id ``s-YYYYMMDD-HHMMSS`` de um checkpoint; nunca colide."""
        now = now or datetime.now().astimezone()
        stamp = now.strftime("%Y%m%d-%H%M%S")
        counter = 1
        while True:
            candidate = f"s-{stamp}" if counter == 1 else f"s-{stamp}-{counter}"
            if not any(self.sessions_dir.glob(f"{candidate}-*.md")):
                return candidate
            counter += 1

    def session_path(self, identity: str, title: str) -> Path:
        return self.sessions_dir / f"{identity}-{slugify(title)}.md"

    def note_path(self, note_id: str, title: str) -> Path:
        return self.knowledge_dir / f"{note_id}-{slugify(title)}.md"

    def unique_path(self, path: Path) -> Path:
        """Se o nome já existe, acrescenta ``-2``, ``-3``… antes da extensão."""
        path = Path(path)
        if not path.exists():
            return path
        stem, suffix = path.stem, path.suffix
        counter = 2
        while True:
            candidate = path.with_name(f"{stem}-{counter}{suffix}")
            if not candidate.exists():
                return candidate
            counter += 1
