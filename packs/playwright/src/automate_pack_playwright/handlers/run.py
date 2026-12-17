"""Encaminhamento passthrough dos comandos do ``playwright-cli``."""

from __future__ import annotations

from automate_pack_playwright.core import runner
from automate_pack_playwright.core.catalog import COMMANDS, handler_name


def run_raw(pack, argv):
    """``/playwright run [opções globais] <comando> [args...]``."""
    args = [str(item) for item in argv]
    if not args:
        return runner.blank_command_result("playwright:run")
    return runner.run_playwright(args, task="playwright:run")


def _make_handler(command: str):
    def handler(pack, argv):
        args = [str(item) for item in argv]
        return runner.run_playwright(
            [command, *args],
            task=f"playwright:{command}",
            command_name=command,
        )

    handler.__name__ = handler_name(command)
    handler.__doc__ = f"Encaminha '{command}' ao playwright-cli."
    return handler


for _entry in COMMANDS:
    globals()[handler_name(_entry.name)] = _make_handler(_entry.name)
del _entry
