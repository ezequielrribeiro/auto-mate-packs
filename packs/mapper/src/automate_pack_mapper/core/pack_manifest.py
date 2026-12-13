"""Manifesto do pack de mapeamento.

Extensão leve de :class:`core.packs.manifest.PackManifest` com os metadados que
o catálogo consome (tarefas e loader lazy). O módulo só declara constantes — não
importa handlers nem PyYAML, para que ``core.packs.registry.discover()`` continue
barato no boot.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from automate.packs.args import Option
from automate.packs.manifest import PackManifest

HANDLERS = "automate_pack_mapper.handlers"

CONFIG_OPTION = Option("config", metavar="caminho", help="Configuração alternativa")
PROJECT_OPTION = Option(
    "project", metavar="nome", help="Projeto da seção mapper.projects"
)
YES_OPTION = Option("yes", type="bool", help="Aprova escritas sem perguntar")
DRY_RUN_OPTION = Option("dry-run", type="bool", help="Simula sem executar")
NO_CLIPBOARD_OPTION = Option("no-clipboard", type="bool", help="Não copia o resultado")
JSON_OPTION = Option("json", type="bool", help="Saída em JSON puro")
SET_OPTION = Option(
    "set",
    metavar="chave=valor|json",
    help="Grava uma atribuição (chave=valor) ou um objeto JSON",
)
GET_OPTION = Option("get", metavar="chave", help="Lê uma chave da config efetiva")

# Perfis de stack aceitos por ``install --stack`` (espelha ``profiles``).
STACK_CHOICES = (
    "php-mysql",
    "python",
    "java-oracle",
    "dotnet-sqlserver",
    "ruby-postgres",
    "node-postgres",
    "custom",
)


@dataclass(frozen=True)
class MapperPackManifest(PackManifest):
    """Um pack de mapeamento: manifesto do core + catálogo de tarefas."""

    NAME: str = ""
    TASKS: tuple[str, ...] = ()
    LOAD_TASKS: Callable[[], None] | None = None
