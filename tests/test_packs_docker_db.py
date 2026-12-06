"""Packs /docker e /db registrados."""

import json

import pytest

from automate.factory import build_executor


@pytest.fixture(scope="module")
def executor():
    return build_executor()


def _run(executor, line):
    output = executor.execute(line)
    ok, data = executor.last_result
    return ok, data, output


def test_packs_are_registered(executor):
    commands = executor.registry.all()

    for name in ("/docker", "/db"):
        assert name in commands, name
        assert commands[name].owns_help is True

    for old in ("/environment", "/docker-container-run", "/container-terminal", "/db-tools"):
        assert old not in commands, old


def test_docker_help_lists_every_subcommand(executor):
    ok, data, output = _run(executor, "/docker --help")

    assert ok is True and data == {"help": True}
    for expected in (
        "/docker env list",
        "/docker exec --container <nome>",
        "/docker shell --container <nome>",
        "/docker logs --container <nome>",
    ):
        assert expected in output, expected


def test_docker_env_list_reads_the_config(executor, tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    config.write_text(
        json.dumps({"docker": {"environments": {"dev": "C:/nao-existe.yml"}}}),
        encoding="utf-8",
    )

    ok, data, output = _run(executor, "/docker env list")

    assert ok is True
    assert data == {"environments": {"dev": "MISSING"}}
    assert "Ambientes disponíveis" in output


def test_docker_env_empty_suggests_init(tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    executor = build_executor()

    ok, data, output = _run(executor, "/docker env list")

    assert ok is True
    assert data == {"environments": {}}
    assert "/docker env init" in output


def test_docker_exec_requires_container_and_command(executor):
    ok, data, _ = _run(executor, "/docker exec")

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["container", "command"]

    ok, data, _ = _run(executor, "/docker exec --container php-5")

    assert ok is False
    assert data["missing"] == ["command"]


def test_docker_shell_requires_a_container(executor):
    ok, data, _ = _run(executor, "/docker shell")

    assert ok is False
    assert data["missing"] == ["container"]


def test_docker_logs_requires_a_container(executor):
    ok, data, _ = _run(executor, "/docker logs")

    assert ok is False
    assert data["missing"] == ["container"]


def test_docker_env_requires_env_for_start(executor):
    ok, data, _ = _run(executor, "/docker env start")

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["env"]


def test_docker_env_rejects_option_from_another_action(executor):
    ok, data, _ = _run(executor, "/docker env list --env dev")

    assert ok is False
    assert data["kind"] == "unknown_option"
    assert data["option"] == "--env"


def test_docker_env_rejects_positional_env(executor):
    ok, data, _ = _run(executor, "/docker env start dev")

    assert ok is False
    assert data["kind"] == "unexpected_argument"
    assert data["argument"] == "dev"


def test_docker_logs_rejects_non_integer_lines(executor):
    ok, data, _ = _run(executor, "/docker logs --container php-5 --lines=abc")

    assert ok is False
    assert data["kind"] == "invalid_value"


def test_docker_logs_rejects_positional_container(executor):
    ok, data, _ = _run(executor, "/docker logs php-5")

    assert ok is False
    assert data["kind"] == "unexpected_argument"
    assert data["argument"] == "php-5"


def test_db_tools_requires_an_action(executor):
    ok, data, _ = _run(executor, "/db tools")

    assert ok is False
    assert data["kind"] == "invalid_action"
    assert data["actions"] == ["optimize", "install"]


def test_db_tools_reports_missing_dump(executor, tmp_path):
    missing = tmp_path / "nao-existe.sql"

    ok, data, _ = _run(executor, f'/db tools optimize --file "{missing}"')

    assert ok is False
    assert "arquivo não encontrado" in data["error"]


def test_db_tools_install_requires_database(executor, tmp_path):
    dump = tmp_path / "dump.sql"
    dump.write_text("-- vazio\n", encoding="utf-8")

    ok, data, _ = _run(executor, f'/db tools install --file "{dump}"')

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["database"]
