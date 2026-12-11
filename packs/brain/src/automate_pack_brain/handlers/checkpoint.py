"""``/brain checkpoint``: grava o handoff da sessão em ``sessions/``."""

from __future__ import annotations

from datetime import datetime

from automate_pack_brain.core import config, frontmatter, gitinfo, notes, render
from automate_pack_brain.core.store import Store, write_text

from . import common


def _body(
    summary: str,
    *,
    decisions: list[str],
    blockers: list[str],
    steps: list[str],
) -> str:
    sections: list[tuple[str, list[str]]] = [("Estado atual", [summary])]
    if decisions:
        sections.append(("Decisões", [f"- {item}" for item in decisions]))
    if blockers:
        sections.append(("Bloqueios", [f"- {item}" for item in blockers]))
    if steps:
        sections.append(
            ("Próximos passos", [f"{index}. {item}" for index, item in enumerate(steps, 1)])
        )
    blocks = []
    for title, lines in sections:
        blocks.append(f"## {title}\n\n" + "\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def run(pack, parsed):
    data = config.load_config()
    project = config.project_name(parsed.get("project"), data)
    store = Store(config.root_for(project, data), project)
    try:
        store.ensure()
    except OSError as exc:
        return common.fail(f"não foi possível preparar o store: {exc}")

    summary = str(parsed.get("summary") or "").strip()
    if not summary:
        return common.fail("--summary é obrigatório", kind="missing_value")

    if parsed.get("no_git") and parsed.get("from_git"):
        return common.fail("--no-git e --from-git são exclusivos")

    uses_git = config.checkpoint_git(data)
    if parsed.get("no_git"):
        uses_git = False
    elif parsed.get("from_git"):
        uses_git = True

    repo = config.repo_for(project, data)
    info = None
    warning = ""
    if uses_git:
        info = gitinfo.git_info(repo, recent_commits=config.recent_commits(data))
        if info is None:
            warning = f"git indisponível em {repo}; nota gravada sem git"

    touches = notes.normalize_touches(parsed.get("touches"))
    if not touches and info:
        touches = notes.normalize_touches(info.get("changed") or [])[:20]

    tags = [str(tag) for tag in (parsed.get("tag") or []) if str(tag).strip()]
    decisions = [str(item) for item in (parsed.get("decision") or []) if str(item).strip()]
    blockers = [str(item) for item in (parsed.get("blocker") or []) if str(item).strip()]
    steps = [str(item) for item in (parsed.get("next") or []) if str(item).strip()]

    now = datetime.now().astimezone()
    identity = store.session_identity(now)
    path = store.session_path(identity, summary)

    meta = {
        "schema": notes.SESSION_SCHEMA,
        "id": identity,
        "type": "session",
        "project": project,
        "date": now.isoformat(timespec="seconds"),
        "status": parsed.get("status") or "in-progress",
    }
    if info:
        meta["branch"] = info.get("branch") or ""
        meta["commit"] = info.get("commit") or ""
        meta["dirty"] = int(info.get("dirty") or 0)
    if tags:
        meta["tags"] = tags
    if touches:
        meta["touches"] = touches

    try:
        write_text(
            path,
            frontmatter.render(
                meta,
                _body(summary, decisions=decisions, blockers=blockers, steps=steps),
            ),
        )
    except OSError as exc:
        return common.fail(f"não foi possível gravar {path}: {exc}")

    rel = store.rel(path)
    payload = {
        "schema": "brain.checkpoint.v1",
        "id": identity,
        "file": rel,
        "status": meta["status"],
        "git": (
            {
                "branch": info.get("branch"),
                "commit": info.get("commit"),
                "dirty": info.get("dirty"),
                "commits": info.get("commits") or [],
            }
            if info
            else None
        ),
        "touches": touches,
    }

    lines = [f"checkpoint: {identity}", f"arquivo: {rel}", f"status: {meta['status']}"]
    if info:
        lines.append(
            f"git: {info.get('branch') or '?'} @ {info.get('commit') or '?'} "
            f"({info.get('dirty') or 0} alterado(s))"
        )
    if touches:
        lines.append(f"touches: {len(touches)}")
    if warning:
        lines.append(f"aviso: {warning}")
    lines.append("próximo: /brain resume")
    return common.emit(parsed, payload, "\n".join(lines))
