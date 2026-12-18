"""``/brain note new|list|show``: notas de conhecimento."""

from __future__ import annotations

import contextlib
import io
from datetime import datetime
from pathlib import Path

from automate_pack_brain.core import config, frontmatter, notes, render
from automate_pack_brain.core.store import Store, read_text, write_text

from . import common

TEMPLATES = {
    "adr": ("Contexto", "Decisão", "Consequências"),
    "decision": ("Contexto", "Decisão", "Alternativas"),
    "concept": ("Definição", "Detalhes"),
    "bug": ("Sintoma", "Causa", "Correção"),
    "runbook": ("Quando usar", "Passos", "Verificação"),
}
DEFAULT_KIND = "decision"


def _template_body(kind: str, text: str) -> str:
    headings = TEMPLATES.get(kind) or TEMPLATES[DEFAULT_KIND]
    blocks = []
    for index, heading in enumerate(headings):
        content = text.strip() if index == 0 and text.strip() else ""
        blocks.append(f"## {heading}\n\n{content}".rstrip())
    return "\n\n".join(blocks) + "\n"


def _suggest_touches(pack, title: str) -> list[str]:
    """Consulta o ``/mapper`` (opcional); qualquer falha degrada para vazio."""
    from automate.api import run_command

    found: list[str] = []
    try:
        ok, payload, _output = run_command(
            ["/mapper", "run", "code:recall", f"--query={title}", "--json"]
        )
    except Exception:  # noqa: BLE001 - integração opcional
        return []
    if not ok or not isinstance(payload, dict):
        return []
    for item in payload.get("candidates") or []:
        anchor = item.get("anchor") or {}
        candidate = str(anchor.get("file") or "")
        if not candidate and anchor.get("type") == "path":
            candidate = str(anchor.get("value") or "")
        if candidate:
            found.append(candidate)
        if len(found) >= 3:
            break
    return notes.normalize_touches(found)


MAX_BODY_FILE_BYTES = 1_048_576  # 1 MiB


def _body_roots(ctx) -> list[Path]:
    roots = [Path.cwd().resolve()]
    store = getattr(ctx, "store", None)
    root = getattr(store, "root", None)
    if root:
        roots.append(Path(root).resolve())
    return roots


def _read_body_file(parsed, ctx=None) -> tuple[str | None, str | None]:
    raw = parsed.get("body_file")
    if not raw:
        return "", None
    path = Path(config.resolve(raw, str(Path.cwd()))).resolve()
    roots = _body_roots(ctx)
    if not any(path == root or root in path.parents for root in roots):
        return None, (
            f"arquivo fora das raízes permitidas ({raw}): use um caminho dentro "
            "do diretório atual ou do store do brain"
        )
    if not path.is_file():
        return None, f"arquivo não encontrado: {path}"
    try:
        if path.stat().st_size > MAX_BODY_FILE_BYTES:
            return None, (
                f"arquivo grande demais para --body-file: {path.name} "
                f"(máximo {MAX_BODY_FILE_BYTES} bytes)"
            )
        return read_text(path), None
    except OSError as exc:
        return None, f"não foi possível ler {path}: {exc}"


def _new(pack, parsed, ctx) -> tuple[bool, dict]:
    store: Store = ctx.store
    title = str(parsed.get("title") or "").strip()
    if not title:
        return common.fail("--title é obrigatório", kind="missing_value")

    kind = str(parsed.get("kind") or DEFAULT_KIND)
    data = ctx.config
    existing = notes.notes(store)

    related = [str(item).strip() for item in (parsed.get("related") or []) if str(item).strip()]
    known = {note.id.lower() for note in existing}
    missing = [item for item in related if item.lower() not in known]
    if missing:
        hint = ", ".join(note.id for note in sorted(existing, key=lambda n: n.id)[:5])
        return common.fail(
            "related com id desconhecido: " + ", ".join(missing)
            + (f" (ids: {hint})" if hint else ""),
            missing=missing,
        )

    body, error = _read_body_file(parsed, ctx)
    if error:
        return common.fail(error)
    inline = str(parsed.get("body") or "")
    if inline and body:
        return common.fail("--body e --body-file são exclusivos")
    body = inline or body or ""

    touches = notes.normalize_touches(parsed.get("touches"))
    if not touches and parsed.get("suggest_touches"):
        touches = _suggest_touches(pack, title)

    tags = [str(tag).strip() for tag in (parsed.get("tag") or []) if str(tag).strip()]
    note_id, number = store.next_note_id()
    path = store.note_path(note_id, title)
    now = datetime.now().astimezone().date().isoformat()

    meta = {
        "schema": notes.NOTE_SCHEMA,
        "id": note_id,
        "type": "knowledge",
        "kind": kind,
        "title": title,
        "status": "active",
        "project": ctx.project,
        "created": now,
        "updated": now,
        "tags": tags,
        "touches": touches,
        "related": related,
        "pinned": bool(parsed.get("pin")),
    }
    try:
        write_text(path, frontmatter.render(meta, _template_body(kind, body)))
    except OSError as exc:
        return common.fail(f"não foi possível gravar {path}: {exc}")

    store.bump_note_counter(number)
    rel = store.rel(path)
    payload = {
        "schema": "brain.note.new.v1",
        "id": note_id,
        "file": rel,
        "kind": kind,
        "tags": tags,
        "touches": touches,
        "related": related,
    }
    lines = [f"nota: {note_id} ({kind})", f"arquivo: {rel}"]
    if tags:
        lines.append(f"tags: {', '.join(tags)}")
    if touches:
        lines.append(f"touches: {', '.join(touches)}")
    return common.emit(parsed, payload, "\n".join(lines))


def _list(parsed, ctx) -> tuple[bool, dict]:
    store = ctx.store
    items = notes.filter_notes(
        notes.notes(store),
        kind=parsed.get("kind"),
        tag=parsed.get("tag"),
        touches=parsed.get("touches"),
        since=parsed.get("since"),
    )
    items.sort(key=lambda note: (note.updated, note.id), reverse=True)
    limit = common.parse_positive(parsed.get("limit"), 20, minimum=1)
    shown = items[:limit]
    payload = {
        "schema": "brain.note.list.v1",
        "total": len(items),
        "notes": [
            {
                "id": note.id,
                "title": note.title,
                "kind": note.kind,
                "updated": note.updated,
                "tags": note.tags,
                "path": note.rel,
            }
            for note in shown
        ],
    }
    lines = [f"notas: {len(items)} (exibindo {len(shown)})"]
    lines.extend(render.note_line(note) for note in shown)
    return common.emit(parsed, payload, "\n".join(lines))


def _show(parsed, ctx) -> tuple[bool, dict]:
    store = ctx.store
    note_id = str(parsed.get("id") or "").strip()
    title = str(parsed.get("title") or "").strip()
    if bool(note_id) == bool(title):
        return common.fail("informe exatamente um de --id ou --title", kind="invalid_value")

    items = notes.notes(store)
    note = notes.by_id(items, note_id) if note_id else notes.by_title(items, title)
    if note is None:
        target = note_id or title
        return common.fail(f"nota não encontrada: {target}")

    related = [item for item in (notes.by_id(items, ref) for ref in note.related) if item]
    backlinks = notes.backlinks(note, items)
    payload = {
        "schema": "brain.note.show.v1",
        "id": note.id,
        "file": note.rel,
        "frontmatter": note.data,
        "body": note.body.strip("\n"),
        "related": [
            {"id": item.id, "title": item.title, "file": item.rel} for item in related
        ],
        "backlinks": [
            {"id": item.id, "title": item.title, "file": item.rel} for item in backlinks
        ],
    }

    text = frontmatter.render(note.data, note.body)
    if parsed.get("full"):
        extra = []
        if related:
            extra.append(
                "## Relações\n\n" + "\n".join(f"- {item.id} — {item.title}" for item in related)
            )
        if backlinks:
            extra.append(
                "## Backlinks\n\n" + "\n".join(f"- {item.id} — {item.title}" for item in backlinks)
            )
        if extra:
            text = text.rstrip("\n") + "\n\n" + "\n\n".join(extra) + "\n"
    return common.emit(parsed, payload, text)


def run(pack, parsed):
    ctx = common.context(parsed)
    try:
        ctx.store.ensure()
    except OSError as exc:
        return common.fail(f"não foi possível preparar o store: {exc}")

    if parsed.action == "new":
        return _new(pack, parsed, ctx)
    if parsed.action == "list":
        return _list(parsed, ctx)
    if parsed.action == "show":
        return _show(parsed, ctx)
    return common.fail(f"ação desconhecida: {parsed.action}", kind="invalid_action")
