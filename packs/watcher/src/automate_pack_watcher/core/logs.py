"""Logs do watcher: linha humana + JSONL, com rotação e redact."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from automate.security import redact

MAX_BYTES = 5_000_000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rotate(path: str, max_bytes: int) -> None:
    try:
        if os.path.getsize(path) < max_bytes:
            return
    except OSError:
        return
    backup = f"{path}.1"
    try:
        os.replace(path, backup)
    except OSError:
        try:
            os.remove(path)
        except OSError:
            pass


def _append(path: str, text: str, max_bytes: int) -> None:
    if not path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    _rotate(path, max_bytes)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text.rstrip("\n") + "\n")


class EventLogger:
    """Grava eventos de um observador nos logs do workspace."""

    def __init__(
        self,
        name: str,
        paths: dict,
        *,
        config: dict | None = None,
        redact_output: bool = True,
        max_bytes: int = MAX_BYTES,
    ):
        self.name = name
        self.paths = paths
        self.config = config or {}
        self.redact_output = redact_output
        self.max_bytes = max_bytes

    def _redact(self, text: str) -> str:
        if not self.redact_output or not text:
            return text
        try:
            policy = redact.get_policy(self.config)
            safe, _stats = redact.redact_text(text, policy)
            return safe
        except Exception:  # noqa: BLE001 - log nunca derruba o loop
            return text

    def info(self, message: str) -> None:
        line = f"[watcher:{self.name}] {message}"
        _append(self.paths.get("log", ""), self._redact(line), self.max_bytes)
        record = {
            "ts": now_iso(),
            "source": self.name,
            "kind": "info",
            "message": self._redact(message),
        }
        _append(
            self.paths.get("jsonl", ""),
            json.dumps(record, ensure_ascii=False),
            self.max_bytes,
        )

    def event(self, record: dict) -> None:
        record = dict(record)
        record.setdefault("ts", now_iso())
        record.setdefault("source", self.name)
        if self.redact_output:
            record["command"] = self._redact(str(record.get("command") or ""))
            record["output"] = self._redact(str(record.get("output") or ""))
            record["reason"] = self._redact(str(record.get("reason") or ""))

        duration = record.get("duration_ms")
        suffix = f" ({duration} ms)" if duration is not None else ""
        line = (
            f"[watcher:{record.get('source')}] {record.get('command', '')} "
            f"-> {record.get('status', '')}{suffix}"
        )
        _append(self.paths.get("log", ""), line, self.max_bytes)
        _append(
            self.paths.get("jsonl", ""),
            json.dumps(record, ensure_ascii=False),
            self.max_bytes,
        )
