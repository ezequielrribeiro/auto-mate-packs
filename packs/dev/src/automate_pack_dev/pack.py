"""Pack ``/dev``: tasks do runfile, git e scaffold de packs."""

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="dev",
    DESCRIPTION="Tasks do runfile, comandos git e scaffolds",
    SUBS={
        "run": SubCommand(
            "[run] [--task <nome>] [--watch] [--watch-background] "
            "[--watch-pattern <glob>]... [--dry-run] [--continue] [--json] "
            "[--cwd <dir>] [--runfile <arquivo>] [--workspaces <glob>] "
            "[--filter <glob>] [--cache-dir <dir>] [--no-cache] [--force] "
            "[--subprocess] [--option chave=valor]... | list [--json] [--filter] | init",
            "automate_pack_dev.handlers.run:run",
            "Executa tasks do runfile.py",
            passthrough=True,
        ),
        "git": SubCommand(
            "",
            "automate_pack_dev.handlers.git:run",
            "Executa um comando git (precisa começar com 'git')",
            options=(
                Option("root-dir", required=True, metavar="dir"),
                Option("command", required=True, metavar="cmd"),
            ),
        ),
        "plugin": SubCommand(
            "",
            "automate_pack_dev.handlers.plugin:run",
            "Gera um pacote de plugin instalável (pyproject + entry point)",
            options=(
                Option("name", required=True, metavar="nome"),
                Option("root", default="packs", metavar="dir", help="diretório destino"),
                Option("deps", type="bool", help="cria requirements.txt e runtime=uv"),
            ),
        ),
        "pack": SubCommand(
            "",
            "automate_pack_dev.handlers.pack:run",
            "Gera o .matepack de um pack (instalação offline)",
            options=(
                Option("name", required=True, metavar="nome", help="pasta do pack ou nome em packs/"),
                Option("out", metavar="arquivo", help="destino (default: <pack>/dist/<cmd>-<versão>.matepack)"),
                Option("force", type="bool", help="sobrescreve o destino"),
            ),
        ),
        "deps": SubCommand(
            "",
            "automate_pack_dev.handlers.deps:run",
            "Instala as dependências do pack no interpretador do CLI (runtime=uv)",
            options=(
                Option("name", required=True, metavar="nome", help="pasta do pack ou nome em packs/"),
                Option("force", type="bool", help="reinstala as dependências"),
                Option("offline", type="bool", help="instala com --no-index (AUTOMATE_WHEELHOUSE)"),
            ),
        ),
    },
)
