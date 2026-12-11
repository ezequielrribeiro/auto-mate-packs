"""``/brain projects``: projetos declarados e o efetivo."""

from __future__ import annotations

from automate_pack_brain.core import config

from . import common


def run(pack, parsed):
    data = config.load_config()
    declared = config.projects(data)
    effective = config.project_name(parsed.get("project"), data)
    default = str(config.section(data).get("default") or "")

    rows = []
    names = sorted(set(declared) | {effective})
    for name in names:
        node = config.project_node(name, data)
        root = config.root_for(name, data)
        repo = config.repo_for(name, data)
        rows.append(
            {
                "name": name,
                "root": str(root),
                "repo_path": str(node.get("repo_path") or ""),
                "effective": name == effective,
            }
        )

    payload = {
        "schema": "brain.projects.v1",
        "default": default,
        "project": effective,
        "projects": rows,
    }

    lines = [f"projeto efetivo: {effective}", f"default: {default or '(nenhum)'}"]
    for row in rows:
        mark = "*" if row["effective"] else " "
        repo = row["repo_path"] or "(cwd)"
        lines.append(f"{mark} {row['name']}  root={row['root']}  repo={repo}")
    return common.emit(parsed, payload, "\n".join(lines))
