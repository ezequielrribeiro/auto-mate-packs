"""Pack ``/rag``: cliente multi-fonte de RAG (importação, indexação e busca)."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

_HANDLERS = "automate_pack_rag.handlers"

SOURCE_OPTION = Option(
    "source", metavar="fonte", help="Fonte de RAG (padrão: rag.default)"
)
NO_CLIPBOARD_OPTION = Option(
    "no-clipboard", type="bool", help="Não copia o resultado para o clipboard"
)

PACK = PackManifest(
    COMMAND="rag",
    DESCRIPTION="RAG multi-fonte: importação, indexação e busca semântica",
    CONFIG_SECTION="rag",
    SUBS={
        "list": SubCommand(
            "",
            f"{_HANDLERS}.sources:run",
            "Lista as fontes configuradas",
            options=(
                Option(
                    "check",
                    type="bool",
                    help="Consulta /health de cada fonte",
                ),
            ),
        ),
        "import": SubCommand(
            "",
            f"{_HANDLERS}.import_:run",
            "Copia manuais, tickets ou outros documentos para o staging",
            options=(
                Option("path", type="path", required=True, metavar="caminho"),
                SOURCE_OPTION,
                Option(
                    "kind",
                    default="manuals",
                    choices=("manuals", "tickets", "wiki", "schema", "code"),
                    metavar="tipo",
                    help="manuals|tickets|wiki|schema|code",
                ),
            ),
        ),
        "sync": SubCommand(
            "",
            f"{_HANDLERS}.sync:run",
            "Publica o staging no backend e dispara a ingestão",
            options=(
                SOURCE_OPTION,
                Option("full", type="bool", help="Força a reindexação completa"),
            ),
        ),
        "search": SubCommand(
            "",
            f"{_HANDLERS}.search:run",
            "Consulta a API do RAG por trechos relevantes",
            options=(
                Option("query", required=True, metavar="texto"),
                SOURCE_OPTION,
                Option("top-k", type="int", metavar="n"),
                Option(
                    "doc-type",
                    default="auto",
                    choices=("auto", "user", "tech", "support"),
                    metavar="tipo",
                    help="Dominio: auto|user|tech|support",
                ),
                Option("json", type="bool", help="Devolve o payload cru do backend"),
            ),
        ),
        "serve": SubCommand(
            "",
            f"{_HANDLERS}.serve:run",
            "Inicia, para ou consulta a API do RAG",
            default_action="status",
            actions=(
                Action(
                    "start",
                    "Inicia a API do backend",
                    options=(
                        Option("host", metavar="host"),
                        Option("port", type="int", metavar="porta"),
                        Option("timeout", type="int", metavar="segundos"),
                    ),
                ),
                Action(
                    "stop",
                    "Para a API do backend",
                    options=(
                        Option("host", metavar="host"),
                        Option("port", type="int", metavar="porta"),
                    ),
                ),
                Action(
                    "status",
                    "Mostra o estado da API",
                    options=(
                        Option("host", metavar="host"),
                        Option("port", type="int", metavar="porta"),
                    ),
                ),
            ),
            options=(SOURCE_OPTION,),
        ),
        "ask": SubCommand(
            "",
            f"{_HANDLERS}.ask:run",
            "Monta um prompt com trechos do RAG e contexto do mapper",
            options=(
                Option("question", required=True, metavar="texto"),
                SOURCE_OPTION,
                Option(
                    "context",
                    metavar="lista",
                    help="map,brief,skeleton,db,code (via /mapper)",
                ),
                Option("budget", type="int", metavar="tokens"),
                NO_CLIPBOARD_OPTION,
            ),
        ),
    },
)
