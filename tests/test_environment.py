"""/docker env: config única (automate.json), sem fallback legado."""

import json

import pytest

from automate_pack_docker.handlers import env
from automate_pack_docker.pack import PACK
from automate.packs import config as conf
from automate.packs.args import parse


def _run(argv):
    return env.run(None, parse(PACK.SUBS["env"], argv))


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(path))
    return path


def test_init_creates_the_section_in_the_local_overlay(config_file, capsys):
    ok, data = _run(["init"])

    local = config_file.with_name("automate.local.json")
    assert ok is True
    assert data == {"path": str(local), "created": True}
    payload = json.loads(local.read_text(encoding="utf-8"))
    assert payload == {"docker": {"environments": env.SAMPLE_ENVIRONMENTS}}
    # a estrutura versionada não recebe dados da máquina
    assert not config_file.exists()
    out = capsys.readouterr().out
    assert "docker.environments criado" in out
    assert "/docker env list" in out


def test_init_keeps_existing_environments_without_force(config_file, capsys):
    existing = {"dev": "C:/dev/docker-compose.yml"}
    local = config_file.with_name("automate.local.json")
    local.write_text(
        json.dumps({"docker": {"environments": existing}}), encoding="utf-8"
    )

    ok, data = _run(["init"])

    assert ok is False
    assert "já existe" in data["error"]
    payload = json.loads(local.read_text(encoding="utf-8"))
    assert payload["docker"]["environments"] == existing
    assert "/docker env init --force" in capsys.readouterr().out


def test_init_force_overwrites_and_preserves_other_sections(config_file):
    local = config_file.with_name("automate.local.json")
    local.write_text(
        json.dumps(
            {
                "brain": {"port": 8080},
                "docker": {"environments": {"dev": "C:/dev.yml"}},
            }
        ),
        encoding="utf-8",
    )

    ok, _ = _run(["init", "--force"])

    assert ok is True
    payload = json.loads(local.read_text(encoding="utf-8"))
    assert payload["docker"]["environments"] == env.SAMPLE_ENVIRONMENTS
    assert payload["brain"] == {"port": 8080}


def test_list_suggests_init_when_no_environments(config_file, capsys):
    ok, data = _run(["list"])

    assert ok is True
    assert data == {"environments": {}}
    assert "/docker env init" in capsys.readouterr().out


def test_list_reads_the_section(config_file):
    config_file.write_text(
        json.dumps({"docker": {"environments": {"dev": "C:/nao-existe.yml"}}}),
        encoding="utf-8",
    )

    ok, data = _run(["list"])

    assert ok is True
    assert data == {"environments": {"dev": "MISSING"}}


def test_start_rejects_unknown_environment(config_file):
    config_file.write_text(
        json.dumps({"docker": {"environments": {"dev": "C:/dev.yml"}}}),
        encoding="utf-8",
    )

    ok, data = _run(["start", "--env", "nao-existe"])

    assert ok is False
    assert data["invalid_envs"] == ["nao-existe"]


def test_environments_accept_object_values(config_file):
    config_file.write_text(
        json.dumps(
            {
                "docker": {
                    "environments": {
                        "a": {"compose": "C:/a.yml"},
                        "b": {"path": "C:/b.yml"},
                        "c": 1,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    assert conf.docker_environments() == {
        "a": "C:/a.yml",
        "b": "C:/b.yml",
    }
