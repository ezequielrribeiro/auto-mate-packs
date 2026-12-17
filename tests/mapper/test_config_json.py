"""Configuração única: seção ``mapper`` do automate.json (F5a)."""

import json

import pytest
import yaml

from automate_pack_mapper.core import config


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def _use_base(tmp_path, monkeypatch, data):
    base = tmp_path / "automate.json"
    _write(base, data)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(base))
    monkeypatch.delenv("MAPPER_CONFIG", raising=False)
    monkeypatch.delenv("HARNESS_CONFIG", raising=False)
    return base


def test_load_config_reads_the_mapper_section(tmp_path, monkeypatch):
    base = _use_base(
        tmp_path,
        monkeypatch,
        {"mapper": {"workspace": "ws", "legacy": {"repo_path": "repo"}}},
    )

    data = config.load_config()

    assert data["workspace"] == "ws"
    assert data["legacy"]["repo_path"] == "repo"
    assert data["_path"] == str(base.resolve())


def test_load_config_reads_legacy_harness_section(tmp_path, monkeypatch):
    _use_base(
        tmp_path,
        monkeypatch,
        {"harness": {"workspace": "ws", "legacy": {"repo_path": "repo"}}},
    )

    data = config.load_config()

    assert data["workspace"] == "ws"
    assert data["legacy"]["repo_path"] == "repo"


def test_local_overlay_wins(tmp_path, monkeypatch):
    base = _use_base(
        tmp_path,
        monkeypatch,
        {"mapper": {"workspace": "ws", "output": {"ask_budget": 100}}},
    )
    (tmp_path / "automate.local.json").write_text(
        json.dumps({"mapper": {"output": {"ask_budget": 900}}}), encoding="utf-8"
    )

    assert config.load_config()["output"]["ask_budget"] == 900


def test_json_file_with_section_or_standalone(tmp_path):
    with_section = tmp_path / "custom.json"
    _write(with_section, {"mapper": {"workspace": "a"}})
    assert config.load_config(str(with_section))["workspace"] == "a"

    standalone = tmp_path / "standalone.json"
    _write(standalone, {"workspace": "b"})
    assert config.load_config(str(standalone))["workspace"] == "b"


def test_legacy_yaml_still_loads(tmp_path, monkeypatch):
    path = tmp_path / "mapper.yaml"
    path.write_text(yaml.safe_dump({"workspace": "ws"}), encoding="utf-8")
    monkeypatch.setenv("MAPPER_CONFIG", str(path))

    assert config.load_config()["workspace"] == "ws"


def test_relative_paths_resolve_against_the_config_file(tmp_path, monkeypatch):
    _use_base(tmp_path, monkeypatch, {"mapper": {"workspace": "data/ws"}})

    data = config.load_config()

    assert config.get_workspace(data) == str((tmp_path / "data" / "ws").resolve())


def test_missing_config_has_a_clear_error(tmp_path, monkeypatch):
    base = tmp_path / "automate.json"
    _write(base, {"version": 1})
    monkeypatch.setenv("AUTOMATE_CONFIG", str(base))
    monkeypatch.delenv("MAPPER_CONFIG", raising=False)
    monkeypatch.delenv("HARNESS_CONFIG", raising=False)
    monkeypatch.setattr(config, "LEGACY_CONFIG", str(tmp_path / "nao-existe.yaml"))
    monkeypatch.setattr(config, "LEGACY_HARNESS_CONFIG", str(tmp_path / "nao-existe2.yaml"))

    with pytest.raises(config.ConfigError, match="seção 'mapper'"):
        config.load_config()


def test_explicit_root_path_still_applies_the_local_overlay(tmp_path, monkeypatch):
    """``/mapper prepare`` passa o caminho da config raiz; a seção ``mapper``
    pode existir só no ``automate.local.json``."""
    base = _use_base(tmp_path, monkeypatch, {"docker": {}})
    (tmp_path / "automate.local.json").write_text(
        json.dumps({"mapper": {"workspace": "ws"}}), encoding="utf-8"
    )

    data = config.load_config(str(base))

    assert data["workspace"] == "ws"


# ---------------------------------------------------------------------------
# Vários projetos (mapper.projects)
# ---------------------------------------------------------------------------
def _use_projects(tmp_path, monkeypatch, default="locadora"):
    outside = tmp_path / "elsewhere"
    outside.mkdir(exist_ok=True)
    monkeypatch.chdir(outside)
    section = {
        "workspace": "ws",
        "output": {"ask_budget": 100},
        "tools": {"rg": "rg"},
        "projects": {
            "locadora": {"legacy": {"repo_path": "repo-a", "stack": "php-mysql"}},
            "cli": {
                "workspace": "ws-cli",
                "legacy": {"repo_path": "repo-b", "stack": "python"},
            },
        },
    }
    if default is not None:
        section["default"] = default
    _use_base(tmp_path, monkeypatch, {"mapper": section})
    monkeypatch.delenv(config.PROJECT_ENV, raising=False)
    return tmp_path


def test_project_default_is_used_and_inherits_the_base(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch)

    data = config.load_config()

    assert data["_project"] == "locadora"
    assert data["legacy"]["repo_path"] == "repo-a"
    assert data["output"]["ask_budget"] == 100  # herdado da base
    assert data["tools"]["rg"] == "rg"
    assert data["workspace"] == "ws/locadora"  # <base>/<slug>
    assert "projects" not in data


def test_explicit_project_wins_over_the_default_and_env(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch)
    monkeypatch.setenv(config.PROJECT_ENV, "locadora")

    data = config.load_config(project="cli")

    assert data["_project"] == "cli"
    assert data["legacy"]["repo_path"] == "repo-b"
    assert data["workspace"] == "ws-cli"  # workspace próprio do projeto


def test_project_env_is_the_second_choice(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch)
    monkeypatch.setenv(config.PROJECT_ENV, "cli")

    assert config.load_config()["_project"] == "cli"


def test_unknown_project_lists_the_available_ones(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch)

    with pytest.raises(config.ConfigError, match="projeto desconhecido: nope"):
        config.load_config(project="nope")


def test_projects_without_default_require_an_explicit_choice(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch, default=None)

    with pytest.raises(config.ConfigError, match="--project"):
        config.load_config()


def test_project_selection_applies_to_yaml_configs(tmp_path, monkeypatch):
    path = tmp_path / "mapper.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "workspace": "ws",
                "default": "cli",
                "projects": {"cli": {"legacy": {"repo_path": "repo-cli"}}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MAPPER_CONFIG", str(path))
    monkeypatch.delenv(config.PROJECT_ENV, raising=False)

    data = config.load_config()

    assert data["_project"] == "cli"
    assert data["legacy"]["repo_path"] == "repo-cli"


def _use_projects_abs(tmp_path, monkeypatch, default="locadora"):
    """Projetos com ``repo_path`` absolutos e cwd dentro de ``repo-a``."""
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    (repo_a / "src").mkdir(parents=True)
    (repo_b / "src").mkdir(parents=True)
    section = {
        "workspace": "ws",
        "projects": {
            "locadora": {"legacy": {"repo_path": str(repo_a), "stack": "php-mysql"}},
            "cli": {
                "workspace": "ws-cli",
                "legacy": {"repo_path": str(repo_b), "stack": "python"},
            },
        },
    }
    if default is not None:
        section["default"] = default
    _use_base(tmp_path, monkeypatch, {"mapper": section})
    monkeypatch.delenv(config.PROJECT_ENV, raising=False)
    monkeypatch.chdir(repo_a)
    return repo_a, repo_b


def test_marker_selects_project_without_any_flag(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8"
    )

    assert config.load_config()["_project"] == "cli"


def test_marker_with_bom_is_read(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8-sig"
    )

    assert config.load_config()["_project"] == "cli"


def test_marker_is_found_in_a_parent_directory(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8"
    )
    monkeypatch.chdir(repo_a / "src")

    assert config.load_config()["_project"] == "cli"


def test_cwd_repo_path_selects_project_without_a_marker(tmp_path, monkeypatch):
    _, repo_b = _use_projects_abs(tmp_path, monkeypatch)
    monkeypatch.chdir(repo_b / "src")

    assert config.load_config()["_project"] == "cli"


def test_marker_wins_over_the_cwd_repo_path(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8"
    )

    # cwd casa com locadora, mas o marcador aponta cli.
    assert config.load_config()["_project"] == "cli"


def test_explicit_project_wins_over_marker_and_cwd(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8"
    )

    assert config.load_config(project="locadora")["_project"] == "locadora"


def test_env_wins_over_marker_and_cwd(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "cli"}), encoding="utf-8"
    )
    monkeypatch.setenv(config.PROJECT_ENV, "locadora")

    assert config.load_config()["_project"] == "locadora"


def test_unknown_marker_falls_back_to_the_cwd_repo_path(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    (repo_a / ".automate.json").write_text(
        json.dumps({"project": "nope"}), encoding="utf-8"
    )

    assert config.load_config()["_project"] == "locadora"


def test_most_specific_repo_path_wins(tmp_path, monkeypatch):
    repo_a, _ = _use_projects_abs(tmp_path, monkeypatch)
    nested = repo_a / "packages" / "web"
    (nested / "src").mkdir(parents=True)
    section = json.loads((tmp_path / "automate.json").read_text(encoding="utf-8"))
    section["mapper"]["projects"]["web"] = {
        "legacy": {"repo_path": str(nested), "stack": "node"}
    }
    (tmp_path / "automate.json").write_text(json.dumps(section), encoding="utf-8")
    monkeypatch.chdir(nested / "src")

    assert config.load_config()["_project"] == "web"


def test_without_marker_or_cwd_match_the_default_is_used(tmp_path, monkeypatch):
    _use_projects_abs(tmp_path, monkeypatch)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    monkeypatch.chdir(outside)

    assert config.load_config()["_project"] == "locadora"


def test_cwd_parent_of_multiple_projects_requires_explicit_choice(
    tmp_path, monkeypatch
):
    _use_projects_abs(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(config.ConfigError, match="vários projetos mapeados"):
        config.load_config()

    assert config.load_config(project="cli")["_project"] == "cli"


def test_flat_section_keeps_single_project_behavior(tmp_path, monkeypatch):
    _use_base(tmp_path, monkeypatch, {"mapper": {"workspace": "ws"}})

    data = config.load_config()

    assert "_project" not in data
    assert data["workspace"] == "ws"


def test_project_overview_summarizes_the_section(tmp_path, monkeypatch):
    _use_projects(tmp_path, monkeypatch)

    overview = config.project_overview()

    assert overview["default"] == "locadora"
    assert sorted(overview["projects"]) == ["cli", "locadora"]
    assert overview["projects"]["cli"]["repo_path"] == "repo-b"
    assert overview["projects"]["cli"]["workspace"].endswith("ws-cli")
    assert overview["projects"]["locadora"]["workspace"].endswith("ws/locadora")


def test_project_slug_sanitizes_the_name():
    assert config.project_slug("Minha Locadora") == "minha-locadora"
    assert config.project_slug("../evil") == "evil"
    assert config.project_slug("") == "default"
