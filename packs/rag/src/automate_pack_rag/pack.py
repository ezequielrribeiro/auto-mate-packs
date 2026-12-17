"""Pack ``/rag``: RAG local de documentos (ingestão e busca)."""

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

_HANDLERS = "automate_pack_rag.handlers"

SOURCE_OPTION = Option(
    "source", metavar="fonte", help="Fonte de RAG (padrão: rag.default)"
)
JSON_OPTION = Option("json", type="bool", help="Devolve JSON puro no stdout")
CLIPBOARD_OPTION = Option(
    "clipboard",
    type="bool",
    help="Copia o bloco automate-result para o clipboard",
)

PACK = PackManifest(
    COMMAND="rag",
    DESCRIPTION="RAG local de documentos: ingestão, busca híbrida e trechos relevantes",
    CONFIG_SECTION="rag",
    SUBS={
        "list": SubCommand(
            "",
            f"{_HANDLERS}.sources:run",
            "Lista as fontes locais e o estado do índice",
            options=(
                Option(
                    "check",
                    type="bool",
                    help="Verifica o índice de cada fonte",
                ),
            ),
        ),
        "import": SubCommand(
            "",
            f"{_HANDLERS}.import_:run",
            "Copia documentos para o raw da fonte local",
            options=(
                Option("path", type="path", required=True, metavar="caminho"),
                SOURCE_OPTION,
                Option(
                    "kind",
                    default="manuals",
                    choices=("manuals", "tickets", "wiki"),
                    metavar="tipo",
                    help="manuals|tickets|wiki",
                ),
                Option(
                    "sync",
                    type="bool",
                    help="Remove do destino o que não existe mais na origem",
                ),
            ),
        ),
        "ingest": SubCommand(
            "",
            f"{_HANDLERS}.ingest:run",
            "Indexa os documentos localmente (incremental por padrão)",
            options=(
                SOURCE_OPTION,
                Option("full", type="bool", help="Força a reindexação completa"),
            ),
        ),
        "search": SubCommand(
            "",
            f"{_HANDLERS}.search:run",
            "Busca híbrida local e renderiza os trechos",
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
                JSON_OPTION,
                CLIPBOARD_OPTION,
            ),
        ),
        "reset": SubCommand(
            "",
            f"{_HANDLERS}.reset:run",
            "Remove índice e artefatos processados (mantém os documentos)",
            options=(
                SOURCE_OPTION,
                Option(
                    "yes",
                    type="bool",
                    help="Confirma a remoção do índice da fonte",
                ),
                Option(
                    "purge-raw",
                    type="bool",
                    help="Também remove os documentos em raw da fonte",
                ),
            ),
        ),
    },
)
