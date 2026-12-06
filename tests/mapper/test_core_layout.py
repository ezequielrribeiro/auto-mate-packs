"""Layout do mapper_core: sem sombra de stdlib e sem importar handlers de pack."""

import os
import sys

CORE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "packs",
    "mapper",
    "src",
    "automate_pack_mapper",
    "core",
)


def _modules():
    for entry in os.listdir(CORE):
        path = os.path.join(CORE, entry)
        if os.path.isfile(path) and entry.endswith(".py"):
            yield path


def test_core_does_not_shadow_stdlib():
    stdlib = set(sys.stdlib_module_names)
    clashes = sorted(
        os.path.basename(path)
        for path in _modules()
        if os.path.basename(path)[:-3] in stdlib
    )
    assert clashes == []


def test_core_does_not_import_pack_handlers():
    forbidden = ("mapper.tasks", "from ..mapper", "from .mapper")
    for path in _modules():
        text = open(path, encoding="utf-8").read()
        for needle in forbidden:
            assert needle not in text, f"{os.path.basename(path)}: {needle}"


def test_paths_point_to_mapper_home():
    from automate_pack_mapper.core import paths

    assert paths.MAPPER_HOME.name == "mapper"
    assert paths.MAPPER_HOME.parent.name == "packs"
    assert paths.WORKSPACE.name == "mapper"
    assert paths.WORKSPACE.parent.name == "workspace"
