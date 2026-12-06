"""Fontes observadas: clipboard e pasta.

As fontes não executam nada e não conhecem o CLI: produzem :class:`Event` para
o loop. O I/O é injetável (``read``, ``now``) para os testes rodarem sem
clipboard real, relógio real ou threads.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass

from .config import DEFAULT_EXCLUDED_DIRS, SourceConfig, WatcherConfigError
from .rules import matches


@dataclass(frozen=True)
class Event:
    """Mudança observada em uma fonte."""

    source: str
    kind: str
    text: str = ""
    path: str = ""
    name: str = ""
    relative: str = ""
    mtime: float = 0.0
    size: int = 0
    key: str = ""
    truncated: bool = False


def _digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", "replace")).hexdigest()


class ClipboardSource:
    """Emite um evento quando o clipboard muda (o conteúdo inicial é ignorado)."""

    def __init__(self, source: SourceConfig, read, *, now=time.time):
        self.source = source
        self.read = read
        self.now = now
        self.last = None
        self.last_error = ""
        self.prime()

    def prime(self) -> None:
        try:
            self.last = _digest(self.read() or "")
            self.last_error = ""
        except Exception as exc:  # noqa: BLE001 - clipboard pode estar bloqueado
            self.last = None
            self.last_error = str(exc)

    def poll(self) -> list[Event]:
        try:
            text = self.read() or ""
        except Exception as exc:  # noqa: BLE001 - tentamos de novo no próximo ciclo
            self.last_error = str(exc)
            return []

        self.last_error = ""
        digest = _digest(text)
        if digest == self.last:
            return []
        self.last = digest

        truncated = len(text) > self.source.max_chars
        if truncated:
            text = text[: self.source.max_chars]

        return [
            Event(
                source=self.source.name,
                kind="clipboard",
                text=text,
                key=digest,
                truncated=truncated,
            )
        ]


def _walk(root: str, exclude_dirs: set[str]):
    for current, dirs, files in os.walk(root, followlinks=False):
        kept = []
        for name in dirs:
            absolute = os.path.abspath(os.path.join(current, name))
            if name in DEFAULT_EXCLUDED_DIRS or absolute in exclude_dirs:
                continue
            kept.append(name)
        dirs[:] = kept
        for name in files:
            absolute = os.path.abspath(os.path.join(current, name))
            yield absolute, os.path.relpath(absolute, root)


class FolderSource:
    """Emite arquivos novos/alterados depois de ``settle_ms`` de estabilidade."""

    def __init__(
        self,
        source: SourceConfig,
        *,
        now=time.time,
        exclude_dirs=(),
    ):
        self.source = source
        self.now = now
        self.started = now()
        self._pending: dict[str, tuple[int, int, float]] = {}
        self._exclude_dirs = {os.path.abspath(path) for path in exclude_dirs}
        self.last_error = ""

    def _included(self, relative: str) -> bool:
        if any(matches(pattern, relative) for pattern in self.source.exclude):
            return False
        return any(matches(pattern, relative) for pattern in self.source.include)

    def _read(self, absolute: str) -> tuple[str, bool] | None:
        try:
            with open(absolute, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read(self.source.max_chars + 1)
        except OSError as exc:
            self.last_error = str(exc)
            return None
        truncated = len(text) > self.source.max_chars
        return (text[: self.source.max_chars] if truncated else text, truncated)

    def poll(self, skip=None) -> list[Event]:
        root = self.source.path
        if not root or not os.path.isdir(root):
            self.last_error = f"pasta inexistente: {root}"
            return []

        self.last_error = ""
        now = self.now()
        settle = max(self.source.settle_ms, 0) / 1000.0
        events: list[Event] = []

        for absolute, relative in _walk(root, self._exclude_dirs):
            rel = relative.replace("\\", "/")
            if not self._included(rel):
                continue
            try:
                info = os.stat(absolute)
            except OSError:
                continue
            if not os.path.isfile(absolute):
                continue
            if (
                not self.source.include_existing
                and info.st_mtime < self.started - 2
            ):
                continue

            key = f"{absolute}|{int(info.st_mtime)}|{info.st_size}"
            if skip is not None and skip(key):
                self._pending.pop(rel, None)
                continue

            pending = self._pending.get(rel)
            if (
                pending is None
                or pending[0] != info.st_size
                or pending[1] != int(info.st_mtime)
            ):
                pending = (info.st_size, int(info.st_mtime), now)
                self._pending[rel] = pending
            if settle and now - pending[2] < settle:
                continue

            read = self._read(absolute)
            if read is None:
                continue
            text, truncated = read
            events.append(
                Event(
                    source=self.source.name,
                    kind="folder",
                    text=text,
                    path=absolute,
                    name=os.path.basename(absolute),
                    relative=rel,
                    mtime=info.st_mtime,
                    size=info.st_size,
                    key=key,
                    truncated=truncated,
                )
            )

        return sorted(events, key=lambda event: event.path)


def build_source(
    source: SourceConfig,
    *,
    read=None,
    now=time.time,
    exclude_dirs=(),
):
    """Cria a fonte concreta; sem ``read``, importa ``pyperclip`` para clip."""
    if source.is_clipboard:
        if read is None:
            try:
                import pyperclip
            except Exception as exc:  # noqa: BLE001 - instalação opcional
                raise WatcherConfigError(
                    "pyperclip não instalado; rode `pip install -r "
                    "requirements-watcher.txt` ou use uma pasta"
                ) from exc
            read = pyperclip.paste
        try:
            return ClipboardSource(source, read, now=now)
        except Exception as exc:  # noqa: BLE001
            raise WatcherConfigError(f"não foi possível ler o clipboard: {exc}") from exc

    if source.is_folder:
        if not source.path or not os.path.isdir(source.path):
            raise WatcherConfigError(f"pasta inexistente: {source.path or '(vazia)'}")
        return FolderSource(source, now=now, exclude_dirs=exclude_dirs)

    raise WatcherConfigError(f"tipo de fonte desconhecido: {source.type}")


def clipboard_available() -> tuple[bool, str]:
    try:
        import pyperclip
    except Exception as exc:  # noqa: BLE001
        return False, f"pyperclip indisponível: {exc}"
    try:
        pyperclip.paste()
    except Exception as exc:  # noqa: BLE001
        return False, f"clipboard indisponível: {exc}"
    return True, ""
