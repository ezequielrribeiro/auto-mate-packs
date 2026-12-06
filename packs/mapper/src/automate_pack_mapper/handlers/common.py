"""Handlers dos subcomandos comuns aos packs do mapper.

Cada função é o alvo de um ``SubCommand``: recebe o ``PackCommand`` e ou os
``Args`` já validados pelo core, ou a ``argv`` crua (subcomando ``run``).
A implementação fica em ``mapper_core.commands``; aqui só há adaptação.
"""

from __future__ import annotations


def _config(args) -> str | None:
    """``--config`` já vem como chave snake_case no Args."""
    return args.get("config")


def _project(args) -> str | None:
    """``--project`` (projeto de ``mapper.projects``) ou ``None``."""
    return args.get("project")


# ---------------------------------------------------------------------------
# `run` (passthrough)
# ---------------------------------------------------------------------------
def run_task(pack, argv):
    from automate_pack_mapper.core import commands
    from automate_pack_mapper.core.args import extract_globals, parse_run_args
    from automate.packs.args import ArgError

    config_path, project, rest = extract_globals(list(argv))
    try:
        task, params, flags = parse_run_args(rest)
    except ArgError as exc:
        print(f"[{pack.name}] {exc.message}")
        return False, exc.payload()
    if not task:
        print(f"[{pack.name}] informe a tarefa")
        return False, {"error": "tarefa ausente"}

    return commands.run_task(
        pack.manifest.NAME,
        config_path,
        task,
        params,
        yes=flags["yes"],
        dry_run=flags["dry_run"],
        no_clipboard=flags["no_clipboard"],
        project=project,
    )


# ---------------------------------------------------------------------------
# Subcomandos tipados
# ---------------------------------------------------------------------------
def list_tasks(pack, args):
    from automate_pack_mapper.core import commands

    return commands.list_tasks(pack.manifest.NAME, _config(args), _project(args))


def render_prompt(pack, args):
    from automate_pack_mapper.core import commands

    return commands.render_prompt(
        pack.manifest.NAME,
        _config(args),
        no_clipboard=args.get("no_clipboard", False),
        project=_project(args),
    )
