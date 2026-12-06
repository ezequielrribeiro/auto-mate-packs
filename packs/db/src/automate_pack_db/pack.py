"""Pack ``/db``: utilitários de banco (dumps MySQL)."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="db",
    DESCRIPTION="Utilitários de banco de dados (dumps MySQL)",
    SUBS={
        "tools": SubCommand(
            "",
            "automate_pack_db.handlers.tools:run",
            "Otimiza ou instala um dump MySQL em uma nova janela",
            actions=(
                Action(
                    "optimize",
                    "Otimiza os INSERTs de um dump",
                    options=(
                        Option(
                            "file",
                            type="path",
                            required=True,
                            metavar="dump.sql",
                        ),
                    ),
                ),
                Action(
                    "install",
                    "Instala um dump em uma nova janela",
                    options=(
                        Option(
                            "file",
                            type="path",
                            required=True,
                            metavar="dump.sql",
                        ),
                        Option("database", required=True, metavar="db"),
                        Option("host", default="localhost", metavar="host"),
                        Option("user", default="root", metavar="usuario"),
                        Option("password", default="", metavar="senha"),
                        Option("port", type="int", metavar="porta"),
                    ),
                ),
            ),
        ),
    },
)
