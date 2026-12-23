"""``/brain verify``: consistência do store (read-only)."""

from __future__ import annotations

import re
import time

from automate_pack_brain.core import notes
from automate_pack_brain.core.frontmatter import FrontmatterError, parse
from automate_pack_brain.core.store import STORE_SCHEMA, read_text

from . import common

NOTE_NAME_RE = re.compile(r"^kn-\d{4,}-[a-z0-9][a-z0-9-]*\.md$")
SESSION_NAME_RE = re.compile(r"^s-\d{8}-\d{6}(-\d+)?-[a-z0-9][a-z0-9-]*\.md$")


def _folders(store):
    return (
        (store.knowledge_dir, "note", NOTE_NAME_RE, notes.NOTE_SCHEMA),
        (store.sessions_dir, "session", SESSION_NAME_RE, notes.SESSION_SCHEMA),
    )


def run(pack, parsed):
    ctx = common.context(parsed)
    store = ctx.store
    started = time.perf_counter()

    errors: list[str] = []
    warnings: list[str] = []
    seen: dict[str, str] = {}
    valid: list[notes.Note] = []
    files: list[tuple] = []

    for folder, source, name_re, schema in _folders(store):
        if not folder.is_dir():
            warnings.append(f"diretório ausente: {store.rel(folder)}")
            continue
        for path in sorted(folder.glob("*.md")):
            files.append((path, source))
            rel = store.rel(path)
            try:
                document = parse(read_text(path))
            except (OSError, FrontmatterError) as exc:
                errors.append(f"{rel}: frontmatter inválido ({exc})")
                continue
            note = notes.build(path, store.root, document, source)
            valid.append(note)
            if not name_re.match(path.name):
                errors.append(f"{rel}: nome fora do padrão")
            if note.schema and note.schema != schema:
                warnings.append(f"{rel}: schema {note.schema!r} (esperado {schema!r})")
            previous = seen.get(note.id)
            if previous:
                errors.append(f"id duplicado {note.id}: {previous} e {rel}")
            else:
                seen[note.id] = rel
            if not note.body.strip():
                warnings.append(f"{rel}: corpo vazio")
            seen_headings: set[str] = set()
            repeated: set[str] = set()
            for line in note.body.splitlines():
                match = notes.HEADING_RE.match(line)
                if not match:
                    continue
                heading = match.group(1).strip()
                if heading in seen_headings and heading not in repeated:
                    warnings.append(f"{rel}: cabeçalho repetido: {heading}")
                    repeated.add(heading)
                seen_headings.add(heading)
            if source == "note":
                if not note.kind:
                    warnings.append(f"{rel}: nota sem kind")
                elif note.kind not in notes.NOTE_KINDS:
                    warnings.append(f"{rel}: kind desconhecido {note.kind!r}")
                if not note.tags:
                    warnings.append(f"{rel}: nota sem tags")
                if not isinstance(note.data.get("pinned"), bool):
                    warnings.append(f"{rel}: pinned ausente ou não booleano")
            else:
                if not note.status:
                    warnings.append(f"{rel}: sessão sem status")
                elif note.status not in notes.SESSION_STATUSES:
                    warnings.append(f"{rel}: status desconhecido {note.status!r}")

    known_ids = {note.id for note in valid}
    for note in valid:
        for target in note.related:
            if target not in known_ids:
                errors.append(f"{note.rel}: related aponta para id inexistente: {target}")

    meta = store.meta()
    if meta:
        if str(meta.get("schema") or "") != STORE_SCHEMA:
            errors.append(f"brain.json: schema {meta.get('schema')!r} (esperado {STORE_SCHEMA!r})")
        numbers = store.note_numbers()
        try:
            next_id = int(meta.get("next_note_id") or 1)
        except (TypeError, ValueError):
            next_id = 1
            errors.append("brain.json: next_note_id inválido")
        if numbers and next_id <= max(numbers):
            errors.append(
                f"brain.json: next_note_id {next_id} <= maior id existente {max(numbers)}"
            )
        project = str(meta.get("project") or "")
        if project and project != ctx.project:
            warnings.append(
                f"brain.json: projeto {project!r} difere do efetivo {ctx.project!r}"
            )
    elif store.root.is_dir():
        warnings.append("brain.json ausente (ids ainda são alocados por varredura)")

    bytes_total = 0
    for path, _ in files:
        try:
            bytes_total += path.stat().st_size
        except OSError:
            pass
    scan_ms = round((time.perf_counter() - started) * 1000, 3)

    payload = {
        "schema": "brain.verify.v1",
        "project": ctx.project,
        "root": str(store.root),
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "notes": sum(1 for note in valid if note.source == "note"),
            "sessions": sum(1 for note in valid if note.source == "session"),
            "bytes": bytes_total,
            "scan_ms": scan_ms,
        },
    }

    stats = payload["stats"]
    lines = [
        f"# Verify — {ctx.project}",
        "",
        f"ok: {'sim' if payload['ok'] else 'não'}",
        (
            f"notas: {stats['notes']} • sessões: {stats['sessions']} "
            f"• {stats['bytes']} bytes • {stats['scan_ms']} ms"
        ),
        "",
        "Erros:",
    ]
    lines.extend(f"- {item}" for item in errors) if errors else lines.append("- nenhum")
    lines.extend(["", "Avisos:"])
    lines.extend(f"- {item}" for item in warnings) if warnings else lines.append("- nenhum")
    return common.emit(parsed, payload, "\n".join(lines))
