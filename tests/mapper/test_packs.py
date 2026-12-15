"""Inventário congelado das tarefas de mapeamento (escopo do /mapper)."""

import hashlib
import json
from collections import Counter

import pytest

from automate_pack_mapper.core import packs
from automate_pack_mapper.core.catalog import all_tasks, load_tasks

# Snapshot limpo no import do módulo: os testes de engine registram tarefas
# ``test:*`` dentro das funções, então não contaminam este retrato.
load_tasks()
_CATALOG = {spec.name: spec for spec in all_tasks()}

# nome -> (intent, required, optional), exatamente como registrado hoje.
EXPECTED = {
    "audit:removal": ("write", ["target"], ["kind", "matcher", "write", "json", "database"]),
    "audit:verify": ("read", [], ["ledger", "fail_on_leftovers", "json"]),
    "code:blast": (
        "read",
        [],
        ["base", "format", "depth", "json", "max_symbols"],
    ),
    "code:brief": (
        "read",
        [],
        [
            "path",
            "table",
            "database",
            "symbol",
            "dir",
            "changed",
            "query",
            "mode",
            "budget",
            "max_paths",
            "max_tables",
            "json",
            "refresh",
            "no_refresh",
        ],
    ),
    "code:callers": ("read", ["name"], ["depth", "max_symbols", "json"]),
    "code:notes": ("read", [], ["touches", "json"]),
    "code:outline": ("read", ["file"], []),
    "code:read": ("read", ["file"], ["start", "end", "max_lines"]),
    "code:recall": ("read", ["query"], ["limit", "path", "json", "min_score"]),
    "code:search": (
        "read",
        ["pattern"],
        [
            "path",
            "glob",
            "max_results",
            "scope",
            "group",
            "rank",
            "refresh",
            "no_refresh",
        ],
    ),
    "code:skeleton": (
        "read",
        [],
        [
            "full",
            "level",
            "path",
            "exclude",
            "split_map",
            "map_part_chars",
            "part",
            "check",
        ],
    ),
    "code:symbol": ("read", ["name"], ["kind", "max_results"]),
    "context:pack": ("read", ["files"], ["ranges", "budget"]),
    "db:links": ("read", [], ["file", "table", "database", "max_file_mb"]),
    "db:query": ("read", ["sql"], ["limit", "database"]),
    "db:schema": ("read", ["table"], ["database"]),
    "db:snapshot": ("read", [], ["source", "database"]),
    "env:check": ("read", [], []),
    "graph:stats": ("read", [], ["json"]),
    "graph:viz": ("write", ["export"], ["title"]),
    "knowledge:evals": (
        "read",
        [],
        [
            "budget",
            "max_paths",
            "blast",
            "depth",
            "json",
            "write",
            "min_recall",
            "fail_on_regression",
        ],
    ),
    "knowledge:verify": ("read", [], ["deep", "fail_on_dirty", "json", "path"]),
    "prompt": ("read", [], []),
}

OWNER = {name: ("core" if name in ("env:check", "prompt") else "mapper") for name in EXPECTED}

# Hash de EXPECTED (nome -> [intent, required, optional]). Qualquer mudança de
# assinatura exige atualizar este valor de forma explícita.
CONTRACT_SHA256 = "db05983cda373267fb86a9c80d050a85cb20edee896694204a27ecfc5a62327e"


def _catalog():
    return _CATALOG


def test_inventory_count():
    assert len(_catalog()) == 23


def test_inventory_matches_frozen_names():
    assert set(_catalog()) == set(EXPECTED)


def test_signatures_are_frozen():
    catalog = _catalog()
    for name, (intent, required, optional) in EXPECTED.items():
        spec = catalog[name]
        assert (spec.intent, spec.required, spec.optional) == (
            intent,
            required,
            optional,
        ), name


def test_owner_map_covers_every_task():
    assert set(packs.owner_map()) == set(EXPECTED)
    assert set(packs.owner_map().values()) <= {"mapper", "core"}


def test_target_pack_distribution():
    assert Counter(packs.owner_map().values()) == {"mapper": 21, "core": 2}


def test_manifest_owner_map_matches_frozen_owner():
    assert packs.owner_map() == OWNER


def test_task_spec_pack_matches_owner():
    for name, spec in _catalog().items():
        assert spec.pack == OWNER[name], name


def test_owner_of_representative_tasks():
    assert packs.owner_of("code:search") == "mapper"
    assert packs.owner_of("env:check") == "core"
    assert packs.owner_of("prompt") == "core"
    assert packs.owner_of("shell:run") is None
    assert packs.owner_of("patch:apply") is None
    assert packs.owner_of("inexistente") is None


def test_duplicate_owner_is_rejected():
    with pytest.raises(ValueError, match="tarefa duplicada: x"):
        packs.build_owner([("a", ["x"]), ("b", ["x"])])


def test_contract_hash_is_stable():
    payload = json.dumps(
        {name: list(signature) for name, signature in EXPECTED.items()},
        sort_keys=True,
        ensure_ascii=False,
    )
    assert hashlib.sha256(payload.encode("utf-8")).hexdigest() == CONTRACT_SHA256


def test_plugin_enabled_default_and_disabled():
    assert packs.is_enabled({}, "mapper")
    assert packs.is_enabled({"plugins": {"mapper": {"enabled": True}}}, "mapper")
    assert not packs.is_enabled({"plugins": {"mapper": {"enabled": False}}}, "mapper")
