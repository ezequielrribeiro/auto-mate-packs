"""Pack ``/dev``: task runner do runfile e scaffold de packs."""

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="dev",
    DESCRIPTION="Task runner do runfile e scaffold de packs",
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
        "new": SubCommand(
            "",
            "automate_pack_dev.handlers.new:run",
            "Gera o esqueleto de um pack (pyproject + entry point)",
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
            "Instala dependências de um pack runtime=uv em desenvolvimento (fora do store)",
            options=(
                Option("name", required=True, metavar="nome", help="pasta do pack ou nome em packs/"),
                Option("force", type="bool", help="reinstala as dependências"),
                Option("offline", type="bool", help="instala com --no-index (AUTOMATE_WHEELHOUSE)"),
            ),
        ),
    },
)
