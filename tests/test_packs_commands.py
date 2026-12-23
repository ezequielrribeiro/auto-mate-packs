"""Packs registrados no executor e comandos legados removidos."""

import os
import sys
import types

import pytest

from automate.factory import build_executor

PACKS = ("/docker", "/dev", "/desktop", "/rag", "/watcher", "/brain", "/playwright")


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


def test_removed_pack_files_are_gone():
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "packs")
    for removed in (
        "llm",
        "web",
        os.path.join("dev", "src", "automate_pack_dev", "handlers", "git.py"),
        os.path.join("dev", "src", "automate_pack_dev", "handlers", "plugin.py"),
    ):
        assert not os.path.exists(os.path.join(root, removed)), removed


def test_removed_packs_and_subcommands_are_gone(executor):
    commands = executor.registry.all()

    assert "/web" not in commands
    assert "/llm" not in commands

    subs = commands["/dev"].manifest.SUBS
    assert "new" in subs
    assert "plugin" not in subs
    assert "git" not in subs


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


def test_dev_run_watch_flag_spawns_background_child(executor, tmp_path, monkeypatch):
    from automate_pack_dev.handlers import run as dev_run

    (tmp_path / "runfile.py").write_text(
        "from automate.run import task\n\n\n@task\ndef harmless():\n    return 'ok'\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    spawned = []

    def fake_spawn(argv, options):
        spawned.append((list(argv), dict(options)))
        return {
            "running": True,
            "background": True,
            "pid": 4321,
            "log": str(tmp_path / "watch.log"),
            "tasks": [options["task"]],
        }

    monkeypatch.setattr(dev_run, "_spawn_watch_process", fake_spawn)

    ok, data, _ = _run(
        executor, "/dev run --task harmless --watch --watch-background"
    )

    assert ok is True
    assert data["task"] == "harmless"
    assert data["watch"]["running"] is True
    assert data["watch"]["tasks"] == ["harmless"]
    assert spawned and "--watch-background" in spawned[0][0]


def test_dev_watch_child_command_is_detached(tmp_path, monkeypatch):
    import os

    from automate_pack_dev.handlers import run as dev_run

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTOMATE_HOME", str(tmp_path))
    captured = {}

    class FakeProcess:
        pid = 4321

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return FakeProcess()

    monkeypatch.setattr(dev_run.subprocess, "Popen", fake_popen)

    argv = [
        "--task", "build", "--cwd", "sub", "--subprocess",
        "--watch-background", "--watch=false", "--option", "a=b",
    ]
    info = dev_run._spawn_watch_process(argv, {"task": "build"})

    command = captured["command"]
    assert "--watch" in command
    assert "--watch-background" not in command
    assert "--watch=false" not in command
    assert "--subprocess" not in command
    assert "--cwd" not in command and "sub" not in command
    assert "a=b" in command
    assert captured["kwargs"]["stdin"] is dev_run.subprocess.DEVNULL
    if os.name == "nt":
        assert captured["kwargs"]["creationflags"] & dev_run.subprocess.DETACHED_PROCESS
    else:
        assert captured["kwargs"]["start_new_session"] is True
    assert info["running"] is True and info["pid"] == 4321
    assert os.path.isfile(info["log"])


def test_dev_parse_watch_background_implies_watch():
    from automate_pack_dev.handlers.run import _parse

    assert _parse(["--task", "x", "--watch-background"])["watch"] is True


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


def test_dev_new_generates_a_pack(executor, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    ok, data, _ = _run(executor, "/dev new --name demo-pack")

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
    assert "references/pack-development.md" in skill

    pack_source = (package / "pack.py").read_text(encoding="utf-8")
    assert 'COMMAND="demo-pack"' in pack_source
    assert "automate_pack_demo_pack.handlers.main:run" in pack_source
    assert 'Option("exemplo"' in pack_source

    handler_source = (package / "handlers" / "main.py").read_text(encoding="utf-8")
    assert "def run(pack, parsed):" in handler_source
    assert "parse_args" not in handler_source

    ok, data, _ = _run(executor, "/dev new --name demo-pack")
    assert ok is False
    assert "já existe" in data["error"]
