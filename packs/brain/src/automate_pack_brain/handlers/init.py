"""``/brain init``: cria a árvore do store e materializa a seção ``brain``."""

from __future__ import annotations

from automate_pack_brain.core import config
from automate_pack_brain.core.store import Store

from . import common


def run(pack, parsed):
    data = config.load_config()
    try:
        project = config.project_name(parsed.get("project"), data)
        storage = parsed.get("storage") or "local"
        root = config.target_root(
            project, data, storage=storage, root=parsed.get("root")
        )
    except config.BrainConfigError as exc:
        return common.fail(exc)

    store = Store(root, project)
    try:
        created = store.ensure()
    except OSError as exc:
        return common.fail(f"não foi possível criar a raiz {root}: {exc}")

    repo = config.repo_for(project, data)
    try:
        overlay, saved = config.save_project(
            project,
            root,
            repo,
            force=bool(parsed.get("force")),
            config=data,
        )
    except OSError as exc:
        return common.fail(f"não foi possível gravar a configuração: {exc}")

    payload = {
        "schema": "brain.init.v1",
        "project": project,
        "root": str(root),
        "repo_path": str(repo),
        "created": created,
        "saved": saved,
        "config": str(overlay),
    }

    lines = [
        f"brain: {project}",
        f"root: {root}",
        f"criado: {', '.join(created) if created else 'nada (já existia)'}",
        (
            f"config: {overlay} (gravado)"
            if saved
            else f"config: {overlay} (mantido; use --force para gravar)"
        ),
    ]
    return common.emit(parsed, payload, "\n".join(lines))
