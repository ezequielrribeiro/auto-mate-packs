"""Pack ``/playwright``: interface para o playwright-cli."""

from __future__ import annotations

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

from automate_pack_playwright.core.catalog import (
    COMMANDS,
    RESERVED_SUBCOMMANDS,
    handler_name,
    markup_safe,
)

_HANDLERS = "automate_pack_playwright.handlers"

_VERBOSE_OPTION = Option(
    "verbose",
    type="bool",
    help="Inclui caminhos, origem do CLI e versões de node/npm",
)
_BROWSER_OPTION = Option(
    "browser",
    type="list",
    metavar="nome",
    help="Browser a verificar/instalar (repetível ou separado por vírgula)",
)


def _build_subs() -> dict[str, SubCommand]:
    subs: dict[str, SubCommand] = {
        "install": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:install",
            "Instala o playwright-cli via npm e verifica Node, npm e browsers",
            options=(
                Option(
                    "check-only",
                    type="bool",
                    help="Só verifica o ambiente, sem instalar nada",
                ),
                Option(
                    "force",
                    type="bool",
                    help="Reinstala/atualiza o @playwright/cli via npm",
                ),
                Option(
                    "version",
                    metavar="semver",
                    help="Versão do @playwright/cli (padrão: playwright.version ou latest)",
                ),
                _BROWSER_OPTION,
                Option(
                    "skip-browsers",
                    type="bool",
                    help="Não verifica nem instala browsers",
                ),
                Option(
                    "global",
                    type="bool",
                    help="Instala com npm -g em vez do prefixo local do pack",
                ),
                Option(
                    "with-deps",
                    type="bool",
                    help="Passa --with-deps ao playwright-cli install-browser",
                ),
            ),
        ),
        "doctor": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:doctor",
            "Verifica o ambiente (Node, npm, playwright-cli e browsers) sem alterar nada",
            options=(
                _BROWSER_OPTION,
                _VERBOSE_OPTION,
            ),
        ),
        "version": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:version",
            "Mostra a versão do playwright-cli em uso",
            options=(_VERBOSE_OPTION,),
        ),
        "commands": SubCommand(
            "",
            f"{_HANDLERS}.lifecycle:commands",
            "Lista os comandos do playwright-cli (ou a ajuda de um comando)",
            options=(
                Option(
                    "command",
                    metavar="nome",
                    help="Mostra a ajuda detalhada de um comando",
                ),
            ),
        ),
        "help-command": SubCommand(
            markup_safe("<comando> [argumentos...]"),
            f"{_HANDLERS}.lifecycle:help_command",
            "Mostra a ajuda detalhada de um comando do playwright-cli",
            passthrough=True,
        ),
        "run": SubCommand(
            markup_safe("[opções globais] <comando> [args...]"),
            f"{_HANDLERS}.run:run_raw",
            "Executa qualquer comando do playwright-cli com argumentos crus",
            passthrough=True,
        ),
    }

    for entry in COMMANDS:
        if entry.name in RESERVED_SUBCOMMANDS or entry.name in subs:
            continue
        subs[entry.name] = SubCommand(
            entry.usage,
            f"{_HANDLERS}.run:{handler_name(entry.name)}",
            entry.description,
            passthrough=True,
        )
    return subs


PACK = PackManifest(
    COMMAND="playwright",
    DESCRIPTION="Interface para o playwright-cli (browser, snapshots, rede e debug)",
    CONFIG_SECTION="playwright",
    SUBS=_build_subs(),
)
