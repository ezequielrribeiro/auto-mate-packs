"""Pack ``/web``: conversão de páginas web em Markdown."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="web",
    DESCRIPTION="Converte e captura páginas web como Markdown",
    CONFIG_SECTION="web",
    EXTRAS=("requests", "beautifulsoup4", "markdownify", "selenium"),
    SUBS={
        "convert": SubCommand(
            "",
            "automate_pack_web.handlers.convert:run",
            "Faz scraping de uma URL e grava o conteúdo em Markdown",
            options=(
                Option("site", type="url", required=True, metavar="url"),
                Option("format", default="md", choices=("md",)),
            ),
        ),
        "capture": SubCommand(
            "",
            "automate_pack_web.handlers.capture:run",
            "Abre um Chrome controlado e captura a página atual",
            default_action="capture",
            actions=(
                Action("start", "Inicia o Chrome controlado"),
                Action(
                    "capture",
                    "Captura a página atual",
                    options=(
                        Option("format", default="md", choices=("md",)),
                    ),
                ),
                Action("stop", "Encerra o Chrome"),
            ),
        ),
    },
)
