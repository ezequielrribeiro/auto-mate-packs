"""Pack ``/docker``: ambientes, contêineres e execução em Docker."""

from automate.packs.args import Action, Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="docker",
    DESCRIPTION="Ambientes e contêineres Docker",
    CONFIG_SECTION="docker",
    SUBS={
        "env": SubCommand(
            "",
            "automate_pack_docker.handlers.env:run",
            "Gerencia ambientes docker compose (automate.json)",
            actions=(
                Action(
                    "list",
                    "Lista ambientes e containers",
                    options=(Option("running", type="bool", help="Só ambientes ativos"),),
                ),
                Action(
                    "start",
                    "Sobe um ambiente",
                    options=(
                        Option(
                            "env",
                            type="list",
                            required=True,
                            metavar="nome",
                            help="Nome do ambiente (repetível ou separado por vírgula)",
                        ),
                    ),
                ),
                Action(
                    "stop",
                    "Derruba um ambiente",
                    options=(
                        Option(
                            "env",
                            type="list",
                            required=True,
                            metavar="nome",
                            help="Nome do ambiente (repetível ou separado por vírgula)",
                        ),
                    ),
                ),
                Action(
                    "init",
                    "Cria docker.environments no automate.local.json",
                    options=(Option("force", type="bool", help="Sobrescreve a seção"),),
                ),
            ),
        ),
        "exec": SubCommand(
            "",
            "automate_pack_docker.handlers.exec:run",
            "Executa um comando dentro de um container Linux",
            options=(
                Option("container", required=True, metavar="nome"),
                Option("command", required=True, metavar="cmd"),
            ),
        ),
        "shell": SubCommand(
            "",
            "automate_pack_docker.handlers.shell:run",
            "Abre um terminal PowerShell conectado ao container",
            options=(Option("container", required=True, metavar="nome"),),
        ),
        "logs": SubCommand(
            "",
            "automate_pack_docker.handlers.logs:run",
            "Mostra as últimas linhas de log do container",
            options=(
                Option("container", required=True, metavar="nome"),
                Option("lines", type="int", default=100, metavar="N"),
            ),
        ),
    },
)
