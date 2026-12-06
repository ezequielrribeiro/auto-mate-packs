"""Métricas opt-in (``metrics.enabled``) para brief/recall/blast.

Grava JSON Lines em ``<workspace>/runs/metrics/<data>.jsonl``. O payload passa
pelo mesmo ``redact`` da saída normal antes de tocar o disco.
"""

from __future__ import annotations

import json
import os
from datetime import datetime

from .core import redact
from .core.util import as_bool, workspace


def enabled(ctx) -> bool:
    return as_bool(((ctx.config or {}).get("metrics") or {}).get("enabled"), False)


def record(ctx, task: str, payload: dict) -> str | None:
    if not enabled(ctx):
        return None
    folder = os.path.join(workspace(ctx), "runs", "metrics")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{datetime.now().strftime('%Y%m%d')}.jsonl")
    entry = {
        "schema": "mapper.metrics.v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "task": task,
        **payload,
    }
    text = json.dumps(entry, ensure_ascii=False, sort_keys=True)
    text, _stats = redact.redact_text(text, redact.get_policy(ctx.config))
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    return path
