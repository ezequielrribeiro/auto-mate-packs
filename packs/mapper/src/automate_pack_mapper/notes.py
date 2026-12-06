"""Notas de decisão em Markdown (F4 mínima).

Sem tabela nova, sem FTS e sem tarefa de escrita: as notas são arquivos ``.md``
em ``notes.path`` (padrão ``<workspace>/notes``) com frontmatter simples::

    ---
    title: Manter retry em 4
    touches: [codigo-fonte/aluguel/devolver.php, tb_alugueis, salvar_veiculo]
    ---

O ``code:brief`` faz um scan linear e inclui as notas cujo ``touches`` casa com
a âncora. O diretório de notas nunca pode ficar dentro de ``knowledge/`` (que é
regenerado pelo mapa).
"""

from __future__ import annotations

import os
import re

from automate_pack_mapper.core.config import resolve_path
from automate_pack_mapper.core.util import workspace

FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.S)


def _norm(value: str) -> str:
    return str(value or "").replace("\\", "/").strip().lstrip("./").lower()


def notes_dir(ctx) -> str:
    configured = ((ctx.config or {}).get("notes") or {}).get("path")
    if configured:
        path = os.path.abspath(resolve_path(ctx.config, str(configured)))
    else:
        path = os.path.join(workspace(ctx), "notes")
    knowledge = os.path.abspath(os.path.join(workspace(ctx), "knowledge"))
    try:
        inside_knowledge = os.path.commonpath([path, knowledge]) == knowledge
    except ValueError:
        inside_knowledge = False
    if inside_knowledge:
        # knowledge/ é gerado; notas vivem fora dele.
        return os.path.join(workspace(ctx), "notes")
    return path


def _parse_list(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    items = []
    for part in value.split(","):
        part = part.strip().strip("'\"")
        if part:
            items.append(part)
    return items


def parse_note(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}
    data = {"title": os.path.splitext(os.path.basename(path))[0], "touches": []}
    match = FRONTMATTER_RE.match(text)
    if match:
        for line in match.group(1).splitlines():
            key, _, raw = line.partition(":")
            key = key.strip().lower()
            raw = raw.strip()
            if key == "title":
                data["title"] = raw.strip("'\"") or data["title"]
            elif key == "touches":
                data["touches"] = _parse_list(raw)
        body = text[match.end() :]
    else:
        body = text
    data["path"] = path
    data["touches"] = [item for item in data["touches"] if item]
    data["body"] = body.strip()
    return data


def load_notes(ctx) -> list[dict]:
    folder = notes_dir(ctx)
    if not os.path.isdir(folder):
        return []
    notes = []
    for root, _dirs, files in os.walk(folder):
        for name in sorted(files):
            if not name.lower().endswith(".md"):
                continue
            note = parse_note(os.path.join(root, name))
            if note:
                note["relative"] = os.path.relpath(note["path"], folder).replace("\\", "/")
                notes.append(note)
    notes.sort(key=lambda item: (item.get("title") or "", item.get("relative") or ""))
    return notes


def _anchor_values(anchor: dict, paths: list[str] | None = None) -> list[str]:
    kind = anchor.get("type")
    values = []
    if kind == "table":
        values.append(anchor.get("value"))
    elif kind == "symbol":
        values.append(anchor.get("value"))
        values.extend(paths or [])
    elif kind == "path":
        values.append(anchor.get("value"))
        values.extend(anchor.get("resolved") or [])
        values.extend(paths or [])
    elif kind == "dir":
        values.append(anchor.get("value"))
    elif kind == "changed":
        values.extend(anchor.get("resolved") or [])
    return [_norm(value) for value in values if value]


def match(ctx, anchor: dict, paths: list[str] | None = None, limit: int = 5) -> list[dict]:
    """Notas cujo ``touches`` casa com a âncora (match exato ou prefixo de dir)."""
    wanted = _anchor_values(anchor, paths)
    if not wanted:
        return []
    kind = anchor.get("type")
    prefix = _norm(anchor.get("value") or "") if kind == "dir" else ""
    matched = []
    for note in load_notes(ctx):
        touches = [_norm(item) for item in note.get("touches") or []]
        hit = ""
        for touch in touches:
            if touch in wanted:
                hit = touch
                break
            if prefix and (touch == prefix or touch.startswith(prefix + "/")):
                hit = touch
                break
        if not hit:
            continue
        matched.append(
            {
                "title": note.get("title"),
                "path": note.get("relative"),
                "touches": note.get("touches") or [],
                "reason": f"toca {hit}",
            }
        )
        if len(matched) >= max(1, int(limit)):
            break
    return matched
