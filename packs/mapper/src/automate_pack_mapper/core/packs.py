"""Registro leve do pack de mapeamento (um único ``/mapper``)."""

from __future__ import annotations

from typing import Iterable

from .pack_manifest import MapperPackManifest

PACK = "mapper"
CORE = "core"
CORE_TASKS = ("env:check", "prompt")

_CACHE: dict[str, MapperPackManifest] | None = None
_OWNER: dict[str, str] | None = None


def manifests() -> dict[str, MapperPackManifest]:
    """Manifestos do mapper por id de pack (``mapper``)."""
    global _CACHE
    if _CACHE is None:
        from automate.plugins import discover_packs

        _CACHE = {
            entry.id: entry.manifest
            for entry in discover_packs()
            if isinstance(entry.manifest, MapperPackManifest)
        }
    return dict(_CACHE)


def mapper_manifest() -> MapperPackManifest:
    return manifests()[PACK]


def build_owner(items: Iterable[tuple[str, Iterable[str]]]) -> dict[str, str]:
    """Constrói ``tarefa -> pack``; nome duplicado é erro fatal."""
    owner: dict[str, str] = {}
    for pack, tasks in items:
        for task in tasks:
            if task in owner:
                raise ValueError(
                    f"tarefa duplicada: {task} em {owner[task]} e {pack}"
                )
            owner[task] = pack
    return owner


def owner_map(refresh: bool = False) -> dict[str, str]:
    """Mapa completo ``tarefa -> dono`` (inclui as tarefas de core)."""
    global _OWNER
    if _OWNER is None or refresh:
        items = [
            (PACK, mapper_manifest().TASKS),
            (CORE, CORE_TASKS),
        ]
        _OWNER = build_owner(items)
    return dict(_OWNER)


def owner_of(task: str) -> str | None:
    return owner_map().get(task)


def pack_tasks(pack: str) -> list[str]:
    if pack == CORE:
        return list(CORE_TASKS)
    return list(mapper_manifest().TASKS)


def pack_command(pack: str) -> str | None:
    """Comando que executa o dono (a família é toda ``/mapper``)."""
    if pack == CORE:
        return None
    return PACK


def pack_label(pack: str) -> str:
    return pack if pack == CORE else PACK


def config_key(pack: str) -> str:
    return PACK


def is_enabled(config: dict | None, pack: str) -> bool:
    """Pack habilitado? (``plugins.mapper``; ``plugins.harness`` como legado)."""
    config = config or {}
    plugins = config.get("plugins") or {}
    node = plugins.get(PACK)
    if node is None:
        node = plugins.get("harness")
    node = node if isinstance(node, dict) else {}
    return node.get("enabled", True) is not False


def allows(pack: str | None, owner: str | None) -> bool:
    """O comando ``pack`` pode executar uma tarefa do dono ``owner``?"""
    return not owner or owner == CORE or not pack or owner == pack or pack == PACK


def load_tasks() -> None:
    """Carrega os handlers de todas as tarefas (um loader, lazy)."""
    loader = mapper_manifest().LOAD_TASKS
    if loader is not None:
        loader()


__all__ = [
    "CORE",
    "CORE_TASKS",
    "PACK",
    "allows",
    "build_owner",
    "config_key",
    "mapper_manifest",
    "is_enabled",
    "load_tasks",
    "manifests",
    "owner_map",
    "owner_of",
    "pack_command",
    "pack_label",
    "pack_tasks",
]
