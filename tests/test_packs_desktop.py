"""Pack /desktop (Windows): apps, task e metrics + guarda de plataforma."""

import json
import sys

import pytest

from automate.factory import build_executor


@pytest.fixture(scope="module")
def executor():
    return build_executor()


def _run(executor, line):
    output = executor.execute(line)
    ok, data = executor.last_result
    return ok, data, output


def test_pack_is_registered(executor):
    commands = executor.registry.all()

    desktop = commands["/desktop"]
    assert desktop.manifest.PLATFORM == "win32"

    for old in ("/load-app", "/task", "/metrics-report"):
        assert old not in commands, old


def test_platform_guard_blocks_other_platforms(executor, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")

    ok, data, output = _run(executor, "/desktop apps")

    assert ok is False
    assert "win32" in data["error"]
    assert "exige a plataforma" in output


def test_apps_requires_an_app(executor):
    ok, data, _ = _run(executor, "/desktop apps")

    assert ok is False
    assert data["error"] == "app não informado"


def test_apps_rejects_positional_app(executor):
    ok, data, _ = _run(executor, "/desktop apps chrome")

    assert ok is False
    assert data["kind"] == "unexpected_argument"
    assert data["argument"] == "chrome"


def test_apps_unknown_workspace_lists_available(tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    config.write_text(
        json.dumps(
            {
                "desktop": {
                    "workspaces": {"dev": {"apps": [{"app": "app-inexistente"}]}}
                }
            }
        ),
        encoding="utf-8",
    )
    executor = build_executor()

    ok, data, output = _run(executor, "/desktop apps --workspace nao-existe")

    assert ok is False
    assert "não encontrado" in data["error"]
    assert "Workspaces disponíveis" in output
    assert "dev (1 aplicações)" in output


def test_apps_workspace_skips_missing_binaries(tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    config.write_text(
        json.dumps(
            {
                "desktop": {
                    "workspaces": {"dev": {"apps": [{"app": "app-inexistente"}]}}
                }
            }
        ),
        encoding="utf-8",
    )
    executor = build_executor()

    ok, data, output = _run(executor, "/desktop apps --workspace dev")

    assert ok is False
    assert data["failed"] == ["app-inexistente"]
    assert data["launched"] == []
    assert "[SKIP]" in output


def test_task_requires_an_action(executor):
    ok, data, _ = _run(executor, "/desktop task")

    assert ok is False
    assert data["kind"] == "invalid_action"
    assert data["actions"] == ["start", "resume", "report", "list"]


def test_task_requires_code(executor):
    ok, data, _ = _run(executor, "/desktop task start")

    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["code"]


def test_metrics_without_config_asks_for_file(tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    executor = build_executor()

    ok, data, output = _run(executor, "/desktop metrics")

    assert ok is False
    assert "desktop.metrics_file" in data["error"]
    assert "automate.json" in output


def test_metrics_missing_file_reports_error(executor, tmp_path):
    missing = tmp_path / "nao-existe.json"

    ok, data, _ = _run(executor, f'/desktop metrics --file "{missing}"')

    assert ok is False
    assert "arquivo não encontrado" in data["error"]

def test_spawn_app_does_not_use_shell(monkeypatch):
    from automate_pack_desktop.handlers import apps

    seen = {}

    def fake_popen(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(apps.subprocess, "Popen", fake_popen)

    apps._spawn_app("notepad", '--flag "um dois" & calc')

    argv = seen["argv"]
    assert isinstance(argv, list)
    assert argv[0] == "notepad"
    assert "um dois" in argv
    assert "&" in argv and "calc" in argv
    assert "shell" not in seen["kwargs"]


def test_ps_term_escapes_single_quote():
    from automate_pack_desktop.handlers import apps

    assert apps._ps_term("C:/a'b/App.EXE") == "c:/a''b/app"

def test_task_list_reports_corrupt_storage(tmp_path, monkeypatch):
    from automate.packs.args import Args
    from automate_pack_desktop.handlers import task as task_handler
    from automate_pack_desktop.tasks import storage

    db = tmp_path / "tasks.json"
    db.write_text("{quebrado", encoding="utf-8")
    monkeypatch.setattr(storage, "DB_PATH", db)

    ok, data = task_handler.run(None, Args("list", {}, []))

    assert ok is False
    assert "tasks.json" in data["error"] or "ler" in data["error"]


def test_storage_append_event_cria_events_ausente(tmp_path, monkeypatch):
    from automate_pack_desktop.tasks import storage

    db = tmp_path / "tasks.json"
    db.write_text(json.dumps({"T-1": {"codigo": "T-1"}}), encoding="utf-8")
    monkeypatch.setattr(storage, "DB_PATH", db)

    storage.append_event("T-1", {"type": "started", "at": "agora"})

    saved = json.loads(db.read_text(encoding="utf-8"))
    assert saved["T-1"]["events"] == [{"type": "started", "at": "agora"}]


def test_storage_lock_preserves_events_from_two_processes(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    import time

    from automate_pack_desktop.tasks import storage

    db = tmp_path / "tasks.json"
    monkeypatch.setattr(storage, "DB_PATH", db)
    storage.create("T-A")
    storage.create("T-B")
    gate = tmp_path / "go"
    script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from automate_pack_desktop.tasks import storage\n"
        "storage.DB_PATH = Path(sys.argv[1])\n"
        "codigo, gate = sys.argv[2], Path(sys.argv[3])\n"
        "while not gate.exists():\n"
        "    time.sleep(0.01)\n"
        "for i in range(30):\n"
        "    storage.append_event(codigo, {'type': 'tick', 'at': str(i)})\n"
    )
    procs = [
        subprocess.Popen([sys.executable, "-c", script, str(db), code, str(gate)])
        for code in ("T-A", "T-B")
    ]
    time.sleep(0.2)
    gate.write_text("go", encoding="utf-8")
    for proc in procs:
        assert proc.wait(timeout=30) == 0
    saved = json.loads(db.read_text(encoding="utf-8"))
    assert len(saved["T-A"]["events"]) == 30
    assert len(saved["T-B"]["events"]) == 30
    assert (tmp_path / "tasks.json.lock").exists()


def test_report_includes_running_segment():
    from datetime import datetime, timedelta

    from automate_pack_desktop.tasks.domain import TaskState, build_report

    started = datetime.now() - timedelta(hours=2)
    report = build_report([{"type": "started", "at": started.isoformat()}])

    assert report["total_time"] >= timedelta(hours=1, minutes=59)
    assert report["session_count"] == 1
    assert report["sessions"][0] >= timedelta(hours=1, minutes=59)
