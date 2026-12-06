"""Tarefa ``code:notes``: lista/casa notas Markdown (somente leitura)."""

from __future__ import annotations

import json

from .. import notes
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_bool


def _matches(note: dict, wanted: list[str]) -> bool:
    if not wanted:
        return True
    touches = {
        str(item).replace("\\", "/").lower().lstrip("./")
        for item in note.get("touches") or []
    }
    for item in wanted:
        value = item.replace("\\", "/").lower().lstrip("./")
        if any(touch == value or touch.startswith(value + "/") for touch in touches):
            return True
    return False


def handle(ctx, params):
    raw = params.get("touches")
    if isinstance(raw, (list, tuple)):
        wanted = [str(item).strip() for item in raw if str(item).strip()]
    else:
        wanted = [item.strip() for item in str(raw or "").split(",") if item.strip()]
    items = [note for note in notes.load_notes(ctx) if _matches(note, wanted)]
    payload = {
        "schema": "mapper.notes.v1",
        "notes_dir": notes.notes_dir(ctx),
        "touches": wanted,
        "total": len(items),
        "notes": [
            {
                "title": note.get("title"),
                "path": note.get("relative"),
                "touches": note.get("touches") or [],
            }
            for note in items
        ],
    }
    if as_bool(params.get("json")):
        details = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        lines = [f"# Notas ({payload['total']})", f"- diretório: {payload['notes_dir']}", ""]
        if not items:
            lines.append("- (nenhuma nota)")
        for note in payload["notes"]:
            lines.append(
                f"- `{note['path']}` — {note['title']} — toca: {', '.join(note['touches']) or '-'}"
            )
        details = "\n".join(lines)
    return TaskResult(
        True,
        f"notas: {payload['total']}",
        details=details,
        meta={"total": payload["total"]},
    )


register(
    TaskSpec(
        name="code:notes",
        pack="mapper",
        intent="read",
        description="Lista notas de decisão e casa por arquivo, tabela ou símbolo",
        required=[],
        optional=["touches", "json"],
        handler=handle,
    )
)
