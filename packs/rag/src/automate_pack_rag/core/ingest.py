"""Importação para o staging, publicação no backend e ingestão do RAG."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

from .sources import (
    IMPORT_EXTENSIONS,
    IMPORT_KINDS,
    RagConfigError,
    Source,
    existing_backend,
)

TICKET_ATTACHMENT_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".pdf"}


@dataclass
class ImportResult:
    source: str
    kind: str
    destination: str
    files: list[str] = field(default_factory=list)
    skipped: int = 0
    tickets: int = 0

    @property
    def count(self) -> int:
        return len(self.files)


@dataclass
class PublishResult:
    destinations: dict[str, str] = field(default_factory=dict)
    count: int = 0


@dataclass
class SyncResult:
    source: str
    published: int = 0
    destinations: dict[str, str] = field(default_factory=dict)
    output: str = ""
    exit_code: int = 0

    @property
    def success(self) -> bool:
        return self.exit_code == 0


def _within(path: str, root: str) -> bool:
    absolute_path = os.path.abspath(path)
    absolute_root = os.path.abspath(root)
    try:
        return os.path.commonpath([absolute_path, absolute_root]) == absolute_root
    except ValueError:
        return False


def _ensure_import_target(source: Source, path: str, kind: str) -> tuple[str, str]:
    src = os.path.abspath(path)
    if not os.path.exists(src):
        raise RagConfigError(f"caminho não encontrado: {path}")
    if kind not in IMPORT_KINDS:
        raise RagConfigError(
            f"kind inválido: {kind} (use {', '.join(IMPORT_KINDS)})"
        )

    dst = os.path.abspath(os.path.join(source.inbox, kind))
    if src == dst or _within(src, dst) or _within(dst, src):
        raise RagConfigError(
            "o caminho de importação não pode conter (nem estar contido em) "
            f"o staging da fonte: {dst}"
        )
    return src, dst


def _allowed(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in IMPORT_EXTENSIONS


def _copy_file(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def _generic_import(src: str, dst: str) -> tuple[list[str], int]:
    files: list[str] = []
    skipped = 0

    if os.path.isfile(src):
        if _allowed(src):
            target = os.path.join(dst, os.path.basename(src))
            _copy_file(src, target)
            files.append(target)
        else:
            skipped += 1
        return files, skipped

    for root, dirs, names in os.walk(src):
        dirs[:] = sorted(
            name for name in dirs if name != "__pycache__" and not name.startswith(".")
        )
        for name in sorted(names):
            if not _allowed(name):
                skipped += 1
                continue
            full = os.path.join(root, name)
            relative = os.path.relpath(full, src)
            target = os.path.join(dst, relative)
            _copy_file(full, target)
            files.append(target)
    return files, skipped


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------
def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name)).strip("-.")
    return cleaned or "ticket"


def _ticket_markdown(ticket: dict) -> str:
    lines = [f"# Ticket {ticket.get('id', '')}: {ticket.get('titulo', '')}", ""]
    lines.append(f"- **ID:** {ticket.get('id', '')}")
    lines.append(f"- **Testadores:** {', '.join(ticket.get('testadores') or [])}")
    lines.append(
        f"- **Desenvolvedores:** {', '.join(ticket.get('desenvolvedores') or [])}"
    )
    lines.append(f"- **Tags:** {', '.join(ticket.get('tags') or [])}")
    lines.extend(["", "## Descrição", "", ticket.get("descricao", "")])

    if ticket.get("anexos"):
        lines.extend(["", "## Anexos", ""])
        for attachment in ticket["anexos"]:
            lines.append(f"- {attachment}")

    if ticket.get("comentarios"):
        lines.extend(["", "## Comentários", ""])
        for comment in ticket["comentarios"]:
            lines.append(
                f"- **{comment.get('autor', '')}** ({comment.get('data', '')}): "
                f"{comment.get('texto', '')}"
            )

    return "\n".join(lines) + "\n"


def _read_ticket_json(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        data = data.get("tickets") or []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def _ticket_source(src: str) -> tuple[list[dict], str]:
    """``(tickets, diretório_base)`` do arquivo/diretório informado."""
    if os.path.isfile(src):
        return _read_ticket_json(src), os.path.dirname(src)

    candidates = [os.path.join(src, "tickets.json")]
    candidates.extend(
        os.path.join(src, name)
        for name in sorted(os.listdir(src))
        if name.lower().endswith(".json")
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            try:
                return _read_ticket_json(candidate), src
            except (OSError, ValueError):
                continue
    return [], src


def _copy_ticket_attachments(
    base: str, dst: str, tickets: list[dict]
) -> tuple[list[str], int]:
    files: list[str] = []
    missing = 0
    for ticket in tickets:
        for attachment in ticket.get("anexos") or []:
            if not isinstance(attachment, str):
                continue
            candidate = (
                attachment if os.path.isabs(attachment) else os.path.join(base, attachment)
            )
            if not os.path.isfile(candidate):
                missing += 1
                continue
            if os.path.splitext(candidate)[1].lower() not in TICKET_ATTACHMENT_EXTENSIONS:
                continue
            target = os.path.join(dst, "anexos", os.path.basename(candidate))
            _copy_file(candidate, target)
            files.append(target)
    return files, missing


def _tickets_import(src: str, dst: str) -> tuple[list[str], int, int]:
    tickets, base = _ticket_source(src)
    if not tickets:
        return [], 0, 0

    files: list[str] = []
    for ticket in tickets:
        filename = _safe_name(f"{ticket.get('id', 'ticket')}.md")
        target = os.path.join(dst, filename)
        _copy_file_text(target, _ticket_markdown(ticket))
        files.append(target)

    attachments, _missing = _copy_ticket_attachments(base, dst, tickets)
    files.extend(attachments)
    return files, 0, len(tickets)


def _copy_file_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# ---------------------------------------------------------------------------
# Import / publish / sync
# ---------------------------------------------------------------------------
def import_files(source: Source, path: str, kind: str) -> ImportResult:
    """Copia ``path`` para ``<inbox>/<kind>`` preservando a estrutura."""
    src, dst = _ensure_import_target(source, path, kind)
    os.makedirs(dst, exist_ok=True)

    result = ImportResult(source=source.name, kind=kind, destination=dst)
    if kind == "tickets":
        files, skipped, tickets = _tickets_import(src, dst)
        if tickets:
            result.files = files
            result.skipped = skipped
            result.tickets = tickets
            return result

    result.files, result.skipped = _generic_import(src, dst)
    return result


def publish(source: Source) -> PublishResult:
    """Espelha o staging no ``data/raw`` do backend, por ``doc_type``."""
    if not os.path.isdir(source.inbox):
        return PublishResult()

    raw_root = source.raw_root
    if not raw_root:
        raise RagConfigError(
            f"a fonte '{source.name}' não tem backend local (`path` ausente)"
        )

    result = PublishResult()
    for kind in sorted(os.listdir(source.inbox)):
        kind_dir = os.path.join(source.inbox, kind)
        if kind not in IMPORT_KINDS or not os.path.isdir(kind_dir):
            continue
        destination = os.path.join(
            raw_root, source.doc_type(kind), source.prefix, kind
        )
        if os.path.isdir(destination):
            shutil.rmtree(destination)
        shutil.copytree(kind_dir, destination)
        result.destinations[kind] = destination
        for root, _dirs, files in os.walk(destination):
            result.count += len(files)
    return result


def _run_ingest(source: Source, full: bool) -> tuple[int, str]:
    command = [source.python, "main.py", "ingest"]
    if full:
        command.append("--full")

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        completed = subprocess.run(
            command,
            cwd=source.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=source.sync_timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") + (exc.stderr or "")
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return 124, f"ingestão excedeu {source.sync_timeout}s\n{output[-3000:]}"
    except OSError as exc:
        raise RagConfigError(
            f"falha ao executar a ingestão em {source.path}: {exc}"
        ) from exc

    output = (completed.stdout or "") + (completed.stderr or "")
    return completed.returncode, output[-4000:]


def sync(source: Source, full: bool = False) -> SyncResult:
    """Publica o staging e roda ``main.py ingest`` no backend da fonte."""
    problem = existing_backend(source)
    if problem:
        raise RagConfigError(problem)

    published = publish(source)
    code, output = _run_ingest(source, full)
    return SyncResult(
        source=source.name,
        published=published.count,
        destinations=published.destinations,
        output=output,
        exit_code=code,
    )
