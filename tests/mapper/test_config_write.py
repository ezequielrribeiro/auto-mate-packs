"""Testes da escrita/leitura pontual da configuração do mapper."""

import json
import os

import pytest

from automate.factory import build_executor
from automate_pack_mapper.core.config import (
    ConfigError,
    get_value,
    load_config,
    merge_values,
    parse_assignment,
    write_section,
)


def _domain(values, tmp_path, name="cfg.json"):
    path = tmp_path / name
    path.write_text(json.dumps(values), encoding="utf-8")
    return path


def test_parse_assignment_keeps_json_types():
    assert parse_assignment("legacy.stack=python") == ("legacy.stack", "python")
    assert parse_assignment("legacy.encoding=utf-8") == ("legacy.encoding", "utf-8")
    assert parse_assignment("legacy.incremental=true") == ("legacy.incremental", True)
    assert parse_assignment("legacy.port=3") == ("legacy.port", 3)
    assert parse_assignment('legacy.extensions=[".go"]') == (
        "legacy.extensions",
        [".go"],
    )


def test_parse_assignment_splits_on_the_first_equals():
    assert parse_assignment("legacy.note=a=b") == ("legacy.note", "a=b")
    assert parse_assignment("legacy.empty=") == ("legacy.empty", "")


def test_parse_assignment_normalizes_paths(tmp_path):
    key, value = parse_assignment("legacy.repo_path=C:/projetos/exemplo")

    assert key == "legacy.repo_path"
    assert value == os.path.abspath("C:/projetos/exemplo")


def test_parse_assignment_rejects_invalid_keys():
    with pytest.raises(ConfigError, match="use chave=valor"):
        parse_assignment("legacy.stack")
    with pytest.raises(ConfigError, match="chave inválida"):
        parse_assignment("a..b=1")
    with pytest.raises(ConfigError, match="chave inválida"):
        parse_assignment(".a=1")


def test_merge_values_nests_and_last_key_wins():
    values = merge_values(
        [
            ("legacy.stack", "python"),
            ("legacy.extensions", [".go"]),
            ("legacy.stack", "ruby-postgres"),
            ("workspace", "C:/ws"),
        ]
    )

    assert values == {
        "legacy": {"stack": "ruby-postgres", "extensions": [".go"]},
        "workspace": "C:/ws",
    }


def test_write_section_root_writes_overlay_and_preserves_projects(
    tmp_path, monkeypatch
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AUTOMATE_HOME", str(home))
    monkeypatch.delenv("AUTOMATE_CONFIG", raising=False)
    (home / "automate.json").write_text("{}\n", encoding="utf-8")
    overlay = home / "automate.local.json"
    overlay.write_text(
        json.dumps({"mapper": {"projects": {"keep": {"legacy": {"stack": "python"}}}}}),
        encoding="utf-8",
    )

    target = write_section({"legacy": {"stack": "ruby-postgres"}}, force=True)

    assert target == str(overlay)
    data = json.loads(overlay.read_text(encoding="utf-8"))["mapper"]
    assert data["legacy"] == {"stack": "ruby-postgres"}
    assert data["projects"] == {"keep": {"legacy": {"stack": "python"}}}


def test_write_section_updates_explicit_json_file(tmp_path):
    path = _domain({"mapper": {"workspace": "old"}}, tmp_path)

    target = write_section({"legacy": {"stack": "python"}}, path=str(path), force=True)

    assert target == str(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["mapper"]["workspace"] == "old"
    assert data["mapper"]["legacy"] == {"stack": "python"}
    assert not (tmp_path / "cfg.local.json").exists()


def test_write_section_keeps_a_flat_json_config(tmp_path):
    path = _domain({"workspace": "ws", "legacy": {"stack": "python"}}, tmp_path)

    write_section({"legacy": {"stack": "java-oracle"}}, path=str(path), force=True)

    data = json.loads(path.read_text(encoding="utf-8"))
    assert "mapper" not in data
    assert data["legacy"] == {"stack": "java-oracle"}
    assert data["workspace"] == "ws"


def test_write_section_refuses_legacy_yaml(tmp_path):
    path = tmp_path / "mapper.yaml"
    path.write_text("workspace: ws\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="somente leitura"):
        write_section({"workspace": "ws"}, path=str(path), force=True)


def test_get_value_reads_the_effective_project(tmp_path):
    path = _domain(
        {
            "mapper": {
                "default": "demo",
                "projects": {"demo": {"legacy": {"stack": "dotnet-sqlserver"}}},
            }
        },
        tmp_path,
    )

    config = load_config(str(path), "demo")

    assert get_value(config, "legacy.stack") == "dotnet-sqlserver"
    with pytest.raises(ConfigError, match="chave não encontrada"):
        get_value(config, "legacy.nope")
    with pytest.raises(ConfigError, match="chave não encontrada"):
        get_value(config, "projects")


def test_executor_writes_and_reads_the_mapper_config(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AUTOMATE_HOME", str(home))
    monkeypatch.delenv("AUTOMATE_CONFIG", raising=False)
    (home / "automate.json").write_text("{}\n", encoding="utf-8")
    overlay = home / "automate.local.json"

    executor = build_executor()

    executor.execute("/mapper config --set legacy.stack=python --json")
    ok, data = executor.last_result
    assert ok is True
    assert data["set"] == {"legacy": {"stack": "python"}}
    assert data["config"] == str(overlay)
    assert json.loads(overlay.read_text(encoding="utf-8"))["mapper"]["legacy"][
        "stack"
    ] == "python"

    executor.execute("/mapper config --get legacy.stack --json")
    ok, data = executor.last_result
    assert ok is True
    assert data == {"key": "legacy.stack", "value": "python"}


def test_executor_rejects_set_and_get_together(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AUTOMATE_HOME", str(home))
    monkeypatch.delenv("AUTOMATE_CONFIG", raising=False)
    (home / "automate.json").write_text("{}\n", encoding="utf-8")

    executor = build_executor()

    executor.execute("/mapper config --set legacy.stack=python --get legacy.stack")

    ok, data = executor.last_result
    assert ok is False
    assert "--set/--get" in data["error"]
