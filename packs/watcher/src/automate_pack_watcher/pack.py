"""Pack ``/watcher``: observadores de clipboard e pasta."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

_HANDLERS = "automate_pack_watcher.handlers"

NAME = Option("name", metavar="nome", help="Nome da instância/preset")
TIMEOUT = Option(
    "timeout", type="int", default=15, metavar="segundos", help="Espera no stop"
)
TAIL = Option(
    "tail", type="int", default=20, metavar="linhas", help="Linhas do log no status"
)
INTERVAL = Option(
    "interval-ms", type="int", metavar="ms", help="Intervalo de polling"
)
MAX_COMMANDS = Option(
    "max-commands", type="int", metavar="n", help="Limite de comandos por evento"
)
MAX_CYCLES = Option(
    "max-cycles", type="int", default=0, metavar="n", help="Ciclos (0 = infinito)"
)
FOREGROUND = Option(
    "foreground",
    type="bool",
    default=None,
    help="Roda no processo atual (depuração)",
)
DRY_RUN = Option(
    "dry-run",
    type="bool",
    default=None,
    help="Observa e classifica sem executar",
)

CLIP_START = (
    INTERVAL,
    MAX_COMMANDS,
    MAX_CYCLES,
    FOREGROUND,
    DRY_RUN,
)

FOLDER_START = (
    Option("path", type="path", metavar="dir", help="Pasta observada"),
    Option(
        "include",
        type="list",
        default=None,
        metavar="globs",
        help="Globs incluídos (vírgula ou repetição)",
    ),
    Option(
        "exclude",
        type="list",
        default=None,
        metavar="globs",
        help="Globs excluídos (vírgula ou repetição)",
    ),
    Option("settle-ms", type="int", metavar="ms", help="Estabilidade antes de ler"),
    INTERVAL,
    Option(
        "include-existing",
        type="bool",
        default=None,
        help="Processa arquivos anteriores ao start",
    ),
    Option(
        "command",
        metavar="linha",
        help="Comando ad hoc para todos os arquivos (placeholders {file})",
    ),
    MAX_CYCLES,
    FOREGROUND,
    DRY_RUN,
)

PACK = PackManifest(
    COMMAND="watcher",
    DESCRIPTION="Observadores de clipboard e pasta que executam comandos",
    CONFIG_SECTION="watcher",
    SUBS={
        "list": SubCommand(
            "",
            f"{_HANDLERS}.sources:run",
            "Lista as fontes configuradas e o estado dos observadores",
            options=(
                Option("check", type="bool", help="Valida clipboard e pastas"),
            ),
        ),
        "clip": SubCommand(
            "",
            f"{_HANDLERS}.clip:run",
            "Observa o clipboard e executa blocos automate",
            options=(NAME,),
            actions=(
                Action(
                    "start",
                    "Inicia o observador de clipboard",
                    options=CLIP_START,
                ),
                Action("stop", "Para o observador", options=(TIMEOUT,)),
                Action("status", "Mostra o estado e o fim do log", options=(TAIL,)),
            ),
        ),
        "folder": SubCommand(
            "",
            f"{_HANDLERS}.folder:run",
            "Observa uma pasta e aplica as regras aos arquivos novos",
            options=(NAME,),
            actions=(
                Action(
                    "start",
                    "Inicia o observador de pasta",
                    options=FOLDER_START,
                ),
                Action("stop", "Para o observador", options=(TIMEOUT,)),
                Action("status", "Mostra o estado e o fim do log", options=(TAIL,)),
            ),
        ),
        "run": SubCommand(
            "",
            f"{_HANDLERS}.run:run",
            "Executa os blocos de um texto, arquivo ou do clipboard, uma vez",
            options=(
                Option("text", metavar="texto", help="Texto com blocos automate"),
                Option("file", type="path", metavar="caminho"),
                Option("clipboard", type="bool", help="Lê o clipboard uma vez"),
                Option(
                    "dry-run",
                    type="bool",
                    help="Mostra a classificação sem executar",
                ),
                Option(
                    "max-commands",
                    type="int",
                    metavar="n",
                    help="Limite de comandos por execução (0 = sem limite)",
                ),
            ),
        ),
    },
)
