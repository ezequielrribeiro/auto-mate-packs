"""Pack ``/mapper``: mapeamento de código-fonte e banco de dados."""

from __future__ import annotations

from automate_pack_mapper.core.pack_manifest import (
    CONFIG_OPTION,
    NO_CLIPBOARD_OPTION,
    PROJECT_OPTION,
    MapperPackManifest,
)
from automate.packs.args import Action, Option
from automate.packs.manifest import SubCommand

_HANDLERS = "automate_pack_mapper.handlers"

TASKS = (
    "code:skeleton",
    "code:search",
    "code:read",
    "code:outline",
    "code:symbol",
    "code:brief",
    "code:recall",
    "code:callers",
    "code:blast",
    "code:notes",
    "db:snapshot",
    "db:schema",
    "db:query",
    "db:links",
    "context:pack",
    "knowledge:verify",
    "knowledge:evals",
    "audit:removal",
    "audit:verify",
    "graph:stats",
    "graph:viz",
)


def _load_tasks() -> None:
    from automate_pack_mapper.tasks import (  # noqa: F401
        audit,
        blast,
        brief,
        db,
        env,
        evals,
        file,
        graph,
        jit,
        knowledge,
        links,
        notes,
        prompt,
        recall,
        skeleton,
        viz,
    )


PACK = MapperPackManifest(
    COMMAND="mapper",
    DESCRIPTION="Mapeamento: código-fonte, banco de dados e contexto",
    NAME="mapper",
    TASKS=TASKS,
    LOAD_TASKS=_load_tasks,
    EXTRAS=("pyyaml", "sqlglot", "ast-grep-py"),
    SUBS={
        "install": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:install",
            "Instala o plugin (dependências e config)",
            options=(
                Option("force", type="bool", help="Regenera a configuração"),
                Option("skip-docker", type="bool", help="Instala sem Docker"),
                Option("check-only", type="bool", help="Só valida pré-requisitos"),
                Option("python", metavar="caminho", help="Interpretador do CLI"),
                CONFIG_OPTION,
                PROJECT_OPTION,
            ),
        ),
        "prepare": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:prepare",
            "Monta a base de conhecimento do mapeamento",
            options=(
                Option("full", type="bool", help="Força a coleta completa"),
                CONFIG_OPTION,
                PROJECT_OPTION,
            ),
        ),
        "config": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:config",
            "Mostra caminhos, ferramentas e perfil de stack",
            options=(CONFIG_OPTION, PROJECT_OPTION),
        ),
        "projects": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:projects",
            "Lista os projetos declarados em mapper.projects",
            options=(CONFIG_OPTION,),
        ),
        "ask": SubCommand(
            "",
            f"{_HANDLERS}.ask:run",
            "Monta um prompt com o contexto pedido",
            options=(
                Option("question", required=True, metavar="texto"),
                Option(
                    "context",
                    metavar="lista",
                    help="map,brief,skeleton,db,code[,rag:<fonte>]",
                ),
                Option("budget", type="int", metavar="tokens"),
                NO_CLIPBOARD_OPTION,
                CONFIG_OPTION,
                PROJECT_OPTION,
            ),
        ),
        "hooks": SubCommand(
            "",
            f"{_HANDLERS}.hooks:run",
            "Hooks de git do workspace",
            actions=(
                Action("install", "Instala post-commit/post-merge"),
                Action("uninstall", "Remove os hooks"),
                Action("status", "Mostra o estado dos hooks"),
            ),
            options=(CONFIG_OPTION, PROJECT_OPTION),
            default_action="status",
        ),
        "run": SubCommand(
            "<tarefa> [--chave valor ...]",
            f"{_HANDLERS}.common:run_task",
            description="Executa uma tarefa do catálogo do pack",
            passthrough=True,
        ),
        "tasks": SubCommand(
            "",
            f"{_HANDLERS}.common:list_tasks",
            description="Lista as tarefas do pack e as de core",
            options=(CONFIG_OPTION, PROJECT_OPTION),
        ),
        "prompt": SubCommand(
            "",
            f"{_HANDLERS}.common:render_prompt",
            description="Prompt do pack para o LLM",
            options=(NO_CLIPBOARD_OPTION, CONFIG_OPTION, PROJECT_OPTION),
        ),
    },
)
