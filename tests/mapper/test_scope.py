"""Guardas do escopo do /mapper: só mapeamento de código e banco."""

import json
import re
from pathlib import Path

from automate_pack_mapper.core.catalog import all_tasks, load_tasks
from automate_pack_mapper.core.packs import mapper_manifest

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = ROOT / "packs" / "mapper" / "src" / "automate_pack_mapper"

REMOVED_TASKS = {
    "shell:run",
    "py:run",
    "docker:exec",
    "logs:tail",
    "git:run",
    "patch:apply",
    "watch:clip",
    "watch:downloads",
    "state:save",
    "state:load",
    "state:list",
    "cli:run",
    "cli:list",
    "test:run",
    "verify",
    "lint",
    "clean:artifacts",
    "clean:runs",
    "rag:serve",
    "rag:sync",
    "rag:search",
    "docs:import",
    "file:read",
    "graph:export",
}

REMOVED_MODULES = (
    "harness_exec",
    "harness_patch",
    "harness_watch",
    "harness_state",
    "harness_validate",
    "harness_cli",
    "harness_clean",
)


def test_removed_task_modules_are_gone():
    for name in REMOVED_MODULES:
        assert not (COMMANDS / "complements" / name).exists(), name
    assert not (COMMANDS / "packs" / "harness").exists()
    assert not (COMMANDS / "complements" / "harness").exists()
    assert not (COMMANDS / "complements" / "harness_core").exists()


def test_catalog_has_only_mapping_tasks():
    load_tasks()
    names = {spec.name for spec in all_tasks() if not spec.name.startswith("test:")}

    assert names.isdisjoint(REMOVED_TASKS)
    assert names == set(mapper_manifest().TASKS) | {"env:check", "prompt"}


def test_no_imports_of_removed_modules():
    pattern = re.compile(
        r"^\s*(?:from|import)\s+commands\.complements\.(" + "|".join(REMOVED_MODULES) + r")\b",
        re.MULTILINE,
    )
    offenders = []
    for path in COMMANDS.rglob("*.py"):
        if "vendor" in path.parts or ".venv" in path.parts:
            continue
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_example_config_is_json_without_out_of_scope_keys():
    path = COMMANDS / "mapper.example.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    for key in ("state", "watch", "cli", "patch", "pipelines", "rag"):
        assert key not in data
    assert data["legacy"]["db_user_env"] == "MAPPER_DB_USER"
    assert data["output"]["ask_context"] == "map,db"


def test_root_config_has_global_mcp_section():
    from automate import paths

    example = paths.example_file()
    data = json.loads(example.read_text(encoding="utf-8"))

    assert data["mcp"]["allow_write"] is False
    assert data["mcp"]["allow_destructive"] is False
    assert data["mcp"]["default_intent"] == "write"
