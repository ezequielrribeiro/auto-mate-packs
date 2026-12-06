"""Testes do pack ``/watcher``: contrato, list e foreground."""

from __future__ import annotations

import json

from automate_pack_watcher.core import process
from automate_pack_watcher.core.sources import Event
from automate.factory import build_executor


class FakeSource:
    def __init__(self, batches):
        self.batches = list(batches)
        self.last_error = ""

    def poll(self, skip=None):
        if not self.batches:
            return []
        return self.batches.pop(0)


def _config(tmp_path, **watcher):
    path = tmp_path / "automate.json"
    data = {
        "version": 1,
        "watcher": {
            "workspace": str(tmp_path / "workspace"),
            **watcher,
        },
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _run(executor, line):
    output = executor.execute(line)
    ok, data = executor.last_result
    return ok, data, output


def test_pack_help_lists_the_subcommands():
    executor = build_executor()
    usage = executor.execute("/watcher --help")

    for sub in ("list", "clip", "folder", "run"):
        assert f"/watcher {sub}" in usage


def test_clip_requires_an_action():
    executor = build_executor()
    ok, data, _ = _run(executor, "/watcher clip")

    assert ok is False
    assert data["kind"] == "invalid_action"
    assert data["actions"] == ["start", "stop", "status"]


def test_list_without_config_shows_the_implicit_clip(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOMATE_CONFIG", str(tmp_path / "nao-existe.json"))
    executor = build_executor()

    ok, data, output = _run(executor, "/watcher list")

    assert ok is True
    assert data["sources"] == []
    assert "clip" in output


def test_list_with_config_and_check(tmp_path, monkeypatch):
    folder = tmp_path / "entrada"
    folder.mkdir()
    config_path = _config(
        tmp_path,
        sources={
            "clip": {"type": "clipboard"},
            "entrada": {"type": "folder", "path": str(folder)},
        },
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, output = _run(executor, "/watcher list --check")

    assert ok is True
    assert [item["name"] for item in data["sources"]] == ["clip", "entrada"]
    assert "entrada" in output
    assert data["sources"][1]["check"] == "ok"


def test_list_check_reports_missing_folder(tmp_path, monkeypatch):
    config_path = _config(
        tmp_path,
        sources={
            "sumiu": {"type": "folder", "path": str(tmp_path / "nao-existe")}
        },
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, _ = _run(executor, "/watcher list --check")

    assert ok is True
    assert data["sources"][0]["check"].startswith("pasta inexistente")


def test_folder_foreground_dry_run(tmp_path, monkeypatch):
    folder = tmp_path / "entrada"
    folder.mkdir()
    (folder / "nota.md").write_text(
        "```automate\n/docker env list\n```", encoding="utf-8"
    )
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, output = _run(
        executor,
        "/watcher folder start --name teste "
        f'--path "{folder}" --include-existing --settle-ms 0 '
        "--max-cycles 1 --dry-run --foreground",
    )

    assert ok is True
    assert data["name"] == "teste"
    assert data["processed"] == 1
    assert data["stop_reason"] == "max_cycles"
    assert "teste" in output


def test_clip_foreground_dry_run_with_fake_source(tmp_path, monkeypatch):
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    event = Event(
        source="clip",
        kind="clipboard",
        text="```automate\n/docker env list\n```",
        key="k1",
    )
    monkeypatch.setattr(process, "check_source", lambda _source: None)
    monkeypatch.setattr(
        process,
        "build_source",
        lambda _source, exclude_dirs=(): FakeSource([[event]]),
    )
    executor = build_executor()

    ok, data, output = _run(
        executor,
        "/watcher clip start --max-cycles 1 --dry-run --foreground",
    )

    assert ok is True
    assert data["name"] == "clip"
    assert data["processed"] == 1
    assert "clip" in output


def test_status_after_stopped_foreground(tmp_path, monkeypatch):
    folder = tmp_path / "entrada"
    folder.mkdir()
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()
    _run(
        executor,
        "/watcher folder start --name teste "
        f'--path "{folder}" --max-cycles 1 --dry-run --foreground',
    )

    ok, data, output = _run(
        executor, "/watcher folder status --name teste --tail 5"
    )

    assert ok is True
    assert data["instances"][0]["name"] == "teste"
    assert data["instances"][0]["running"] is False
    assert "teste" in output


def test_stop_unknown_instance_is_success(tmp_path, monkeypatch):
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, _ = _run(executor, "/watcher clip stop --name nao-existe")

    assert ok is True
    assert data["results"][0]["running"] is False


def test_run_clipboard_and_max_commands(tmp_path, monkeypatch):
    import sys
    import types

    module = types.ModuleType("pyperclip")
    module.paste = lambda: (
        "```automate\n/docker env list\n/docker logs php\n```"
    )
    monkeypatch.setitem(sys.modules, "pyperclip", module)
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, _ = _run(
        executor, "/watcher run --clipboard --dry-run --max-commands 1"
    )

    assert ok is True
    assert data["commands"] == 1
    assert data["truncated"] is True


def test_folder_start_rejects_missing_path(tmp_path, monkeypatch):
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, _ = _run(
        executor,
        f'/watcher folder start --path "{tmp_path / "nao-existe"}" '
        "--foreground",
    )

    assert ok is False
    assert "pasta inexistente" in data["message"]


def test_clip_start_rejects_unknown_name(tmp_path, monkeypatch):
    config_path = _config(tmp_path)
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config_path))
    executor = build_executor()

    ok, data, _ = _run(executor, "/watcher clip start --name outro")

    assert ok is False
    assert "desconhecida" in data["error"]
