"""Pack ``/brain``: handoff de sessão e notas de conhecimento."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

_HANDLERS = "automate_pack_brain.handlers"

JSON = Option("json", type="bool", help="Saída JSON")
PROJECT = Option(
    "project",
    metavar="nome",
    help="Projeto (padrão: --project, BRAIN_PROJECT, .automate.json, cwd)",
)
KIND_NEW = Option(
    "kind",
    choices=("adr", "decision", "concept", "bug", "runbook"),
    default="decision",
    help="Tipo de nota (template)",
)
KIND_FILTER = Option(
    "kind",
    choices=("adr", "decision", "concept", "bug", "runbook"),
    help="Filtra por kind",
)
TAGS = Option("tag", type="list", metavar="tags", help="Tags (vírgula ou repetição)")
TOUCHES = Option(
    "touches",
    type="list",
    metavar="caminhos",
    help="Arquivos/símbolos tocados (normalizados)",
)
SINCE = Option("since", metavar="AAAA-MM-DD", help="Só notas atualizadas desde a data")
LIMIT = Option("limit", type="int", metavar="n", help="Máximo de itens")
KIND_EDIT = Option(
    "kind",
    choices=("adr", "decision", "concept", "bug", "runbook"),
    help="Novo kind da nota",
)
STATUS_EDIT = Option(
    "status",
    choices=("active", "superseded", "archived"),
    help="Novo status da nota",
)
TAGS_SET = Option(
    "tag", type="list", default=None, metavar="tags", help="Define as tags (substitui)"
)
TOUCHES_SET = Option(
    "touches",
    type="list",
    default=None,
    metavar="caminhos",
    help="Define os touches (substitui; normalizados)",
)
RELATED_SET = Option(
    "related",
    type="list",
    default=None,
    metavar="kn-0001",
    help="Define os relacionados (substitui; ids validados)",
)

PACK = PackManifest(
    COMMAND="brain",
    DESCRIPTION="Handoff de sessão e notas de conhecimento em Markdown",
    CONFIG_SECTION="brain",
    SUBS={
        "init": SubCommand(
            "",
            f"{_HANDLERS}.init:run",
            "Cria a árvore do store e grava a raiz do projeto",
            options=(
                PROJECT,
                Option(
                    "storage",
                    choices=("local", "repo"),
                    default="local",
                    help="local: state dir; repo: <repo>/.brain",
                ),
                Option("root", type="path", metavar="dir", help="Raiz explícita do store"),
                Option("force", type="bool", help="Sobrescreve a seção brain existente"),
                JSON,
            ),
        ),
        "projects": SubCommand(
            "",
            f"{_HANDLERS}.projects:run",
            "Lista os projetos declarados e o efetivo",
            options=(PROJECT, JSON),
        ),
        "checkpoint": SubCommand(
            "",
            f"{_HANDLERS}.checkpoint:run",
            "Grava o handoff da sessão em sessions/",
            options=(
                Option("summary", required=True, metavar="texto", help="Estado atual"),
                Option(
                    "status",
                    choices=("in-progress", "done", "blocked"),
                    default="in-progress",
                    help="Status da sessão",
                ),
                Option("next", type="list", metavar="passo", help="Próximo passo"),
                Option("decision", type="list", metavar="texto", help="Decisão tomada"),
                Option("blocker", type="list", metavar="texto", help="Bloqueio"),
                TAGS,
                TOUCHES,
                PROJECT,
                Option("from-git", type="bool", help="Força a coleta via git"),
                Option("no-git", type="bool", help="Não consulta o git"),
                JSON,
            ),
        ),
        "resume": SubCommand(
            "",
            f"{_HANDLERS}.resume:run",
            "Retoma o contexto das últimas sessões dentro de um orçamento",
            options=(
                PROJECT,
                Option("last", type="int", metavar="n", help="Sessões (1-10)"),
                Option("budget", type="int", metavar="tokens", help="Orçamento em tokens"),
                Option("full", type="bool", help="Corpo completo das sessões"),
                JSON,
            ),
        ),
        "note": SubCommand(
            "",
            f"{_HANDLERS}.note:run",
            "Cria, lista, mostra, edita e exclui notas de conhecimento",
            options=(PROJECT, JSON),
            actions=(
                Action(
                    "new",
                    "Cria uma nota com template",
                    options=(
                        Option("title", required=True, metavar="texto"),
                        KIND_NEW,
                        Option("body", metavar="texto", help="Corpo da nota"),
                        Option("body-file", type="path", metavar="caminho"),
                        TAGS,
                        TOUCHES,
                        Option(
                            "related",
                            type="list",
                            metavar="kn-0001",
                            help="Ids relacionados (validados)",
                        ),
                        Option("pin", type="bool", help="Fixa a nota no resume"),
                        Option(
                            "suggest-touches",
                            type="bool",
                            help="Propõe touches via /mapper (opcional)",
                        ),
                    ),
                ),
                Action(
                    "list",
                    "Lista notas (updated desc)",
                    options=(KIND_FILTER, TAGS, TOUCHES, SINCE, LIMIT),
                ),
                Action(
                    "show",
                    "Mostra uma nota por id ou título",
                    options=(
                        Option("id", metavar="kn-0001"),
                        Option("title", metavar="texto"),
                        Option("full", type="bool", help="Inclui relações e backlinks"),
                    ),
                ),
                Action(
                    "edit",
                    "Edita uma nota existente por id",
                    options=(
                        Option("id", required=True, metavar="kn-0001"),
                        Option("title", metavar="texto", help="Novo título"),
                        KIND_EDIT,
                        STATUS_EDIT,
                        Option("body", metavar="texto", help="Novo corpo (substitui)"),
                        Option("body-file", type="path", metavar="caminho"),
                        TAGS_SET,
                        TOUCHES_SET,
                        RELATED_SET,
                        Option(
                            "pin",
                            type="bool",
                            default=None,
                            help="Fixa a nota (use --no-pin para desfixar)",
                        ),
                    ),
                ),
                Action(
                    "delete",
                    "Exclui uma nota por id (exige --yes)",
                    options=(
                        Option("id", required=True, metavar="kn-0001"),
                        Option("yes", type="bool", help="Confirma a exclusão"),
                        Option(
                            "force",
                            type="bool",
                            help="Exclui mesmo referenciada em related",
                        ),
                    ),
                ),
            ),
        ),
        "search": SubCommand(
            "",
            f"{_HANDLERS}.search:run",
            "Busca lexical ranqueada nas notas",
            options=(
                Option("query", required=True, metavar="texto"),
                KIND_FILTER,
                TAGS,
                TOUCHES,
                SINCE,
                LIMIT,
                PROJECT,
                JSON,
            ),
        ),
        "links": SubCommand(
            "",
            f"{_HANDLERS}.links:run",
            "Mostra relações, backlinks e órfãos de uma nota",
            options=(
                Option("id", required=True, metavar="kn-0001"),
                PROJECT,
                JSON,
            ),
        ),
        "verify": SubCommand(
            "",
            f"{_HANDLERS}.verify:run",
            "Valida ids, frontmatter, nomes e relações do store",
            options=(PROJECT, JSON),
        ),
    },
)
