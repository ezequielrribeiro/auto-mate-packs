"""Pack ``/llm``: envio de prompts para o CapoeiraHost."""

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="llm",
    DESCRIPTION="Envia prompts para o LLM via API do CapoeiraHost",
    CONFIG_SECTION="llm",
    EXTRAS=("requests",),
    SUBS={
        "send": SubCommand(
            "",
            "automate_pack_llm.handlers.send:run",
            "Envia um prompt em texto plano e imprime a resposta",
            options=(
                Option("prompt", required=True, metavar="texto"),
                Option("host", default="127.0.0.1", metavar="host"),
                Option("port", type="int", default=8765, metavar="porta"),
                Option("model", default="gemini-pro", metavar="modelo"),
                Option("system", metavar="texto"),
                Option(
                    "new-chat",
                    type="bool",
                    default=None,
                    help="Omisso não envia o campo; use --no-new-chat para false",
                ),
                Option("timeout", type="int", default=180, metavar="segundos"),
            ),
        ),
    },
)
