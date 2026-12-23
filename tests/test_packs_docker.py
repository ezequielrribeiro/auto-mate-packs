"""Pack /docker registrado."""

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

    for name in ("/docker",):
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


def test_docker_env_mixed_case_name_is_accepted(tmp_path, monkeypatch):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("services: {}\n", encoding="utf-8")
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    config.write_text(
        json.dumps({"docker": {"environments": {"Meu-Projeto": str(compose)}}}),
        encoding="utf-8",
    )
    from automate_pack_docker.handlers import env

    calls = []
    monkeypatch.setattr(env, "_run_compose", lambda argv: calls.append(argv) or True)
    executor = build_executor()

    ok, data, _ = _run(executor, "/docker env start --env Meu-Projeto")

    assert ok is True
    assert data["ok"] == ["meu-projeto"]
    assert calls and str(compose) in calls[0]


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

def test_run_compose_quotes_powershell_arguments(monkeypatch):
    from automate_pack_docker.handlers import env

    captured = {}

    def fake_ps(command, **kwargs):
        captured["command"] = command
        return True

    monkeypatch.setattr(env.sys, "platform", "win32")
    monkeypatch.setattr(env, "ps_launch", fake_ps)

    compose = "C:/a b/x' & calc & '.yml"
    argv = ["docker", "compose", "-f", compose, "up", "--build", "-d"]
    assert env._run_compose(argv) is True

    script = captured["command"]
    assert script.startswith("& 'docker' 'compose'")
    assert "'C:/a b/x'' & calc & ''.yml'" in script


def test_get_containers_uses_argv_without_shell(monkeypatch):
    from types import SimpleNamespace

    from automate_pack_docker.handlers import env

    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        return SimpleNamespace(
            stdout='{"Name":"c1","State":"running"}\n', stderr="", returncode=0
        )

    monkeypatch.setattr(env, "run_capture", fake_run)

    got = env._get_containers("C:/x/compose.yml")

    assert got == [{"name": "c1", "state": "running"}]
    assert isinstance(seen["argv"], list)
    assert seen["argv"][:4] == ["docker", "compose", "-f", "C:/x/compose.yml"]
    assert "shell" not in seen["kwargs"]
