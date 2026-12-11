"""Packs registrados no executor e comandos legados removidos."""

import os
import sys
import types

import pytest

from automate.factory import build_executor

PACKS = ("/docker", "/db", "/web", "/dev", "/llm", "/desktop", "/rag", "/watcher", "/brain")


@pytest.fixture(scope="module")
def executor():
    return build_executor()


def _run(executor, line):
    output = executor.execute(line)
    ok, data = executor.last_result
    return ok, data, output


@pytest.fixture
def fake_clipboard(monkeypatch):
    module = types.ModuleType("pyperclip")
    module.copy = lambda text: None
    module.paste = lambda: ""
    monkeypatch.setitem(sys.modules, "pyperclip", module)


def test_packs_are_registered(executor):
    commands = executor.registry.all()

    for name in PACKS:
        assert name in commands, name
        assert commands[name].owns_help is True


def test_old_plugin_names_are_gone(executor):
    commands = executor.registry.all()

    for old in (
        "/environment",
        "/docker-container-run",
        "/container-terminal",
        "/db-tools",
        "/convert-site",
        "/site-capture",
        "/run",
        "/run-git-cmd",
        "/generate-plugin",
        "/send-capoeira-host",
        "/load-app",
        "/task",
        "/metrics-report",
    ):
        assert old not in commands, old


def test_removed_plugin_files_are_gone():
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "commands")
    for removed in (
        "convert_site.py",
        "site_capture.py",
        "run_command.py",
        "run_git_cmd.py",
        "generate_plugin.py",
        "send_capoeira_host.py",
        "environment.py",
        "docker_container_run.py",
        "container_terminal.py",
        "db_tools.py",
        "load_app.py",
        "metrics_report.py",
        "task.py",
    ):
        assert not os.path.exists(os.path.join(root, removed)), removed


def test_help_lists_only_the_packs(executor, fake_clipboard):
    ok, data, printed = _run(executor, "/help")

    assert ok is True
    assert "task: help" in printed
    for name in PACKS:
        assert f"{name} - " in printed, name
    for old in ("/environment - ", "/convert-site - ", "/run - ", "/task - "):
        assert old not in printed, old
    assert data["count"] == len(executor.registry.all())


def test_dev_run_lists_the_runfile_tasks(executor):
    ok, data, _ = _run(executor, "/dev run list")

    assert ok is True
    assert "maintenance" in data["tasks"]


def test_dev_run_executes_a_task(executor, tmp_path, monkeypatch):
    (tmp_path / "runfile.py").write_text(
        "from automate.run import task\n\n\n@task\ndef harmless():\n    return 'ok'\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    ok, data, _ = _run(executor, "/dev run --task harmless")

    assert ok is True
    assert data["task"] == "harmless"


def test_dev_run_watch_flag(executor, tmp_path, monkeypatch):
    (tmp_path / "runfile.py").write_text(
        "from automate.run import task\n\n\n@task\ndef harmless():\n    return 'ok'\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    try:
        ok, data, _ = _run(
            executor, "/dev run --task harmless --watch --watch-background"
        )

        assert ok is True
        assert data["task"] == "harmless"
        assert data["watch"]["running"] is True
        assert data["watch"]["tasks"] == ["harmless"]
    finally:
        from automate.run.watcher import stop_all

        stop_all()


def test_dev_run_rejects_positional_task(executor):
    ok, data, _ = _run(executor, "/dev run harmless")

    assert ok is False
    assert data["kind"] == "invalid_action"


def test_dev_run_unknown_task_fails(executor, tmp_path, monkeypatch):
    (tmp_path / "runfile.py").write_text("from automate.run import task\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    ok, data, _ = _run(executor, "/dev run --task nao-existe")

    assert ok is False
    assert "não encontrada" in data["error"]


def test_dev_git_requires_a_git_command(executor, tmp_path):
    ok, data, _ = _run(
        executor, f'/dev git --root-dir "{tmp_path}" --command "rm -rf x"'
    )

    assert ok is False
    assert "deve iniciar com 'git'" in data["error"]


def test_web_convert_requires_a_url(executor):
    ok, data, _ = _run(executor, "/web convert")

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["site"]


def test_web_convert_rejects_unsupported_format(executor):
    ok, data, _ = _run(executor, "/web convert --site http://x --format pdf")

    assert ok is False
    assert data["kind"] == "invalid_value"
    assert data["choices"] == ["md"]


def test_web_convert_rejects_positional_url(executor):
    ok, data, _ = _run(executor, "/web convert http://x")

    assert ok is False
    assert data["kind"] == "unexpected_argument"


def test_llm_send_requires_a_prompt(executor):
    ok, data, _ = _run(executor, "/llm send")

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["prompt"]


def test_llm_send_rejects_invalid_port(executor):
    ok, data, _ = _run(executor, "/llm send --prompt x --port abc")

    assert ok is False
    assert data["kind"] == "invalid_value"
    assert data["option"] == "--port"


def test_web_capture_help_shows_the_subcommands(executor):
    ok, data, output = _run(executor, "/web capture --help")

    assert ok is True and data == {"help": True}
    assert "/web capture start" in output
    assert "/web capture [--format <valor>]" in output
    assert "/web capture stop" in output


def test_dev_plugin_generates_an_installable_package(executor, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    ok, data, _ = _run(executor, "/dev plugin --name demo-pack")

    base = tmp_path / "packs" / "demo-pack"
    package = base / "src" / "automate_pack_demo_pack"
    assert ok is True
    assert data["kind"] == "package"
    assert data["package"] == "automate_pack_demo_pack"

    assert (base / "pyproject.toml").is_file()
    assert (base / "automate-pack.json").is_file()
    assert (package / "pack.py").is_file()
    assert (package / "handlers" / "main.py").is_file()
    assert (
        base / "skills" / "automate-demo-pack" / "SKILL.md"
    ).is_file()
    assert data["skill"] == "automate-demo-pack"

    pyproject = (base / "pyproject.toml").read_text(encoding="utf-8")
    assert '[project.entry-points."automate.packs"]' in pyproject
    assert "automate_pack_demo_pack.pack:PACK" in pyproject
    assert "[tool.automate]" in pyproject
    assert 'skills = ["automate-demo-pack"]' in pyproject

    meta = (base / "automate-pack.json").read_text(encoding="utf-8")
    assert '"command": "demo-pack"' in meta
    assert '"skills": ["automate-demo-pack"]' in meta
    assert '"source_root": "src"' in meta

    skill = (base / "skills" / "automate-demo-pack" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "name: automate-demo-pack" in skill
    assert "/demo-pack" in skill

    pack_source = (package / "pack.py").read_text(encoding="utf-8")
    assert 'COMMAND="demo-pack"' in pack_source
    assert "automate_pack_demo_pack.handlers.main:run" in pack_source
    assert 'Option("exemplo"' in pack_source

    handler_source = (package / "handlers" / "main.py").read_text(encoding="utf-8")
    assert "def run(pack, parsed):" in handler_source
    assert "parse_args" not in handler_source

    ok, data, _ = _run(executor, "/dev plugin --name demo-pack")
    assert ok is False
    assert "já existe" in data["error"]
