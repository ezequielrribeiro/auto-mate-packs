"""Estado persistente e utilidades de arquivo do watcher."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field


def read_json(path: str, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write_json(path: str, data) -> None:
    """Grava JSON de forma atômica (temporário + ``os.replace``)."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".watcher-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, path)
    except Exception:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


def remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def tail(path: str, lines: int = 20, max_chars: int = 6000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.read()
    except OSError:
        return ""
    rows = content.splitlines()[-max(1, int(lines)) :]
    text = "\n".join(rows)
    return text[-max_chars:] if max_chars > 0 else text


@dataclass
class ObserverState:
    """Resumo visível em ``/watcher status``."""

    name: str
    type: str
    pid: int = 0
    running: bool = False
    started_at: str = ""
    finished_at: str = ""
    last_event: str = ""
    cycles: int = 0
    processed: int = 0
    errors: int = 0
    skipped: int = 0
    stop_reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "ObserverState":
        data = data if isinstance(data, dict) else {}
        return cls(
            name=str(data.get("name") or ""),
            type=str(data.get("type") or ""),
            pid=int(data.get("pid") or 0),
            running=bool(data.get("running")),
            started_at=str(data.get("started_at") or ""),
            finished_at=str(data.get("finished_at") or ""),
            last_event=str(data.get("last_event") or ""),
            cycles=int(data.get("cycles") or 0),
            processed=int(data.get("processed") or 0),
            errors=int(data.get("errors") or 0),
            skipped=int(data.get("skipped") or 0),
            stop_reason=str(data.get("stop_reason") or ""),
        )


@dataclass
class SeenStore:
    """Chaves de arquivos já processados, com limite de tamanho."""

    path: str
    limit: int = 10_000
    keys: list[str] = field(default_factory=list)
    _set: set[str] = field(default_factory=set, repr=False)
    _dirty: bool = field(default=False, repr=False)

    @classmethod
    def load(cls, path: str, limit: int = 10_000) -> "SeenStore":
        raw = read_json(path, [])
        keys = [str(item) for item in raw] if isinstance(raw, list) else []
        store = cls(path=path, limit=max(1, int(limit)))
        seen: list[str] = []
        for key in keys:
            if key not in store._set:
                seen.append(key)
                store._set.add(key)
        store.keys = seen[-store.limit :]
        store._set = set(store.keys)
        return store

    def __contains__(self, key: str) -> bool:
        return key in self._set

    def __len__(self) -> int:
        return len(self.keys)

    def add(self, key: str) -> bool:
        if not key or key in self._set:
            return False
        self.keys.append(key)
        self._set.add(key)
        if len(self.keys) > self.limit:
            for old in self.keys[: len(self.keys) - self.limit]:
                self._set.discard(old)
            self.keys = self.keys[-self.limit :]
        self._dirty = True
        return True

    @property
    def dirty(self) -> bool:
        return self._dirty

    def save(self, *, force: bool = False) -> None:
        if not self._dirty and not force:
            return
        write_json(self.path, self.keys)
        self._dirty = False
