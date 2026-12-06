"""Guardas do pack único de mapeamento (/mapper).

- não existe comando solto em ``commands/mapper*.py``;
- só ``/mapper`` é descoberto e o manifesto é ``MapperPackManifest``;
- subcomandos de execução/patch/watch/estado/cli/limpeza não existem;
- ``run`` é ``passthrough``; o mapa de donos cobre 21 tarefas + 2 de core.
"""

import os

from automate_pack_mapper.core import packs
from automate_pack_mapper.core.pack_manifest import MapperPackManifest
from automate.plugins import discover_packs

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COMMANDS = os.path.join(ROOT, "packs", "mapper", "src")


def test_no_loose_mapper_commands():
    loose = [
        name
        for name in os.listdir(COMMANDS)
        if name.startswith("mapper") and name.endswith(".py")
    ]
    assert loose == []


def test_only_the_mapper_pack_is_discovered():
    found = {
        entry.id: entry.manifest
        for entry in discover_packs()
        if isinstance(entry.manifest, MapperPackManifest)
    }

    assert set(found) == {"mapper"}
    manifest = found["mapper"]
    assert manifest.NAME == "mapper"
    assert manifest.LOAD_TASKS is not None


def test_mapping_owns_lifecycle_context_and_reports():
    subs = set(packs.mapper_manifest().SUBS)

    assert {
        "install",
        "prepare",
        "config",
        "ask",
        "hooks",
        "run",
        "tasks",
        "prompt",
    } <= subs
    for removed in (
        "start",
        "stop",
        "exec",
        "patch-apply",
        "watch-clip",
        "watch-downloads",
        "state-save",
        "state-load",
        "state-list",
        "clean-artifacts",
        "clean-runs",
        "cli-list",
    ):
        assert removed not in subs


def test_run_is_passthrough_with_free_usage():
    spec = packs.mapper_manifest().SUBS["run"]

    assert spec.passthrough is True
    assert spec.usage


def test_no_capability_option():
    for spec in packs.mapper_manifest().SUBS.values():
        assert all(option.name != "capability" for option in spec.options)


def test_owner_map_covers_every_mapping_task():
    owner = packs.owner_map()
    expected = set(packs.mapper_manifest().TASKS) | set(packs.CORE_TASKS)

    assert set(owner) == expected
    assert len(owner) == 23


def test_load_pack_uses_the_manifest_loader():
    from automate_pack_mapper.core import catalog

    catalog.load_pack("mapper")

    assert catalog.get_task("code:search") is not None
    assert catalog.get_task("shell:run") is None


def test_plugin_switch():
    assert packs.is_enabled({}, "mapper")
    assert packs.is_enabled({"plugins": {"mapper": {"enabled": False}}}, "mapper") is False
