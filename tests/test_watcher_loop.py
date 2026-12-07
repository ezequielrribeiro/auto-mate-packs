"""Testes do loop do watcher e do ciclo de vida dos processos."""

from __future__ import annotations

import json
import os

from automate_pack_watcher.core import config, process
from automate_pack_watcher.core.executor import ExecutionResult
from automate_pack_watcher.core.logs import EventLogger
from automate_pack_watcher.core.loop import WatcherLoop
from automate_pack_watcher.core.sources import Event, FolderSource
from automate_pack_watcher.core.state import read_json


class FakeSource:
    def __init__(self, batches):
        self.batches = list(batches)
        self.last_error = ""

    def poll(self, skip=None):
        if not self.batches:
            return []
        return self.batches.pop(0)


class FakeExecutor:
    def __init__(self):
        self.lines = []
        self.argv = []

    def run_line(self, line, dry_run=False):
        self.lines.append((line, dry_run))
        return ExecutionResult(
            command=line, intent="read", status="ok", duration_ms=1
        )

    def execute_argv(self, argv, dry_run=False):
        self.argv.append((list(argv), dry_run))
        command = " ".join(argv)
        return ExecutionResult(
            command=command, intent="read", status="ok", duration_ms=1
        )


def _paths(tmp_path, name="clip"):
    settings = config.Settings(workspace=str(tmp_path / "workspace"))
    config.ensure_dirs(settings)
    return settings, config.instance_paths(settings, name)


def _loop(settings, paths, source, executor, source_obj, **kwargs):
    logger = EventLogger(
        source.name, paths, redact_output=False, max_bytes=1_000_000
    )
    return WatcherLoop(
        source,
        settings,
        executor,
        logger,
        paths,
        source_obj=source_obj,
        sleep=lambda _seconds: None,
        **kwargs,
    )


def test_clipboard_loop_executes_blocks_and_records_state(tmp_path):
    settings, paths = _paths(tmp_path)
    source = config.SourceConfig(
        name="clip", type="clipboard", interval_ms=100
    )
    event = Event(
        source="clip",
        kind="clipboard",
        text="```automate\n/docker env list\n```",
        key="k1",
    )
    executor = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        executor,
        FakeSource([[event]]),
        max_cycles=1,
    )

    summary = loop.run()

    assert summary.cycles == 1
    assert summary.processed == 1
    assert summary.errors == 0
    assert executor.lines == [("/docker env list", False)]
    assert os.path.isfile(paths["state_file"])
    assert os.path.isfile(paths["log"])
    state = read_json(paths["state_file"])
    assert state["processed"] == 1
    assert state["running"] is False
    with open(paths["jsonl"], encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    record = next(item for item in records if item.get("kind") == "clipboard")
    assert record["command"] == "/docker env list"
    assert record["status"] == "ok"


def test_stop_file_prevents_polling(tmp_path):
    settings, paths = _paths(tmp_path)
    source = config.SourceConfig(
        name="clip", type="clipboard", interval_ms=100
    )
    with open(paths["stop"], "w", encoding="utf-8") as handle:
        handle.write("stop")
    executor = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        executor,
        FakeSource([[Event(source="clip", kind="clipboard", text="/a")]]),
        max_cycles=10,
    )

    summary = loop.run()

    assert summary.stop_reason == "stop"
    assert executor.lines == []
    assert not os.path.exists(paths["stop"])


def test_clipboard_dedupe_ttl_skips_repeated_blocks(tmp_path):
    settings, paths = _paths(tmp_path)
    source = config.SourceConfig(
        name="clip",
        type="clipboard",
        interval_ms=100,
        dedupe_ttl_s=60,
    )
    event = Event(
        source="clip",
        kind="clipboard",
        text="```automate\n/a\n```",
        key="k1",
    )
    executor = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        executor,
        FakeSource([[event, event]]),
        max_cycles=1,
        now=lambda: 1000.0,
    )

    summary = loop.run()

    assert summary.processed == 1
    assert summary.skipped == 1


def test_folder_loop_marks_seen_and_skips_next_run(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    (folder / "nota.md").write_text(
        "```automate\n/docker env list\n```", encoding="utf-8"
    )
    settings, paths = _paths(tmp_path, "entrada")
    source = config.SourceConfig(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*.md",),
        include_existing=True,
        settle_ms=0,
        interval_ms=100,
    )

    first = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        first,
        FolderSource(source, exclude_dirs=(settings.workspace,)),
        max_cycles=1,
    )
    summary = loop.run()

    assert summary.processed == 1
    assert first.lines == [("/docker env list", False)]
    assert (folder / "nota.md").is_file()
    seen = read_json(paths["seen"])
    assert isinstance(seen, list) and len(seen) == 1

    second = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        second,
        FolderSource(source, exclude_dirs=(settings.workspace,)),
        max_cycles=1,
    )
    summary = loop.run()

    assert summary.processed == 0
    assert second.lines == []


def test_folder_command_rule_expands_placeholders(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    file = folder / "arquivo.patch"
    file.write_text("diff", encoding="utf-8")
    settings, paths = _paths(tmp_path, "entrada")
    source = config.SourceConfig(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*.patch",),
        include_existing=True,
        settle_ms=0,
        interval_ms=100,
        rules=(
            config.Rule(
                "*.patch",
                "command",
                "/dev git --root-dir . --command 'git apply {file}'",
            ),
        ),
    )

    executor = FakeExecutor()
    loop = _loop(
        settings,
        paths,
        source,
        executor,
        FolderSource(source, exclude_dirs=(settings.workspace,)),
        max_cycles=1,
    )
    loop.run()

    assert executor.argv
    argv, _dry = executor.argv[0]
    assert argv[:5] == ["/dev", "git", "--root-dir", ".", "--command"]
    assert str(file) in argv[5]


def test_process_status_reads_state_and_tail(tmp_path):
    settings, paths = _paths(tmp_path, "clip")
    with open(paths["log"], "w", encoding="utf-8") as handle:
        handle.write("linha 1\nlinha 2\n")
    with open(paths["state_file"], "w", encoding="utf-8") as handle:
        json.dump(
            {
                "name": "clip",
                "type": "clipboard",
                "running": False,
                "processed": 3,
                "errors": 1,
            },
            handle,
        )

    status = process.status_one("clip", settings, tail_lines=1)

    assert status.name == "clip"
    assert status.type == "clipboard"
    assert status.running is False
    assert status.state.processed == 3
    assert status.tail == "linha 2"


def test_process_stop_of_unknown_instance_is_idempotent(tmp_path):
    settings, _paths_ = _paths(tmp_path)

    result = process.stop_one("nao-existe", settings)

    assert result.success is True
    assert result.running is False


def test_process_start_spawns_and_registers_pid(tmp_path, monkeypatch):
    settings, paths = _paths(tmp_path, "clip")
    source = config.SourceConfig(name="clip", type="clipboard")

    monkeypatch.setattr(process, "check_source", lambda _source: None)
    monkeypatch.setattr(process, "pid_alive", lambda _pid: True)

    class FakeProcess:
        pid = 4242

        def poll(self):
            return None

    captured = {}

    def fake_popen(*_args, **kwargs):
        captured.update(kwargs)
        process.write_pid(paths["pid"], 4242)
        return FakeProcess()

    monkeypatch.setattr(process.subprocess, "Popen", fake_popen)

    result = process.start(source, settings, timeout=0.5)

    assert result.success is True
    assert result.pid == 4242
    assert os.path.isfile(paths["pid"])
    assert os.path.isfile(paths["spec"])
    source_root = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(process.__file__)))
    )
    assert source_root in captured["env"]["PYTHONPATH"].split(os.pathsep)


def test_process_start_refuses_duplicate_instance(tmp_path, monkeypatch):
    settings, paths = _paths(tmp_path, "clip")
    source = config.SourceConfig(name="clip", type="clipboard")
    process.write_pid(paths["pid"], 4242)
    monkeypatch.setattr(process, "pid_alive", lambda _pid: True)

    result = process.start(source, settings)

    assert result.success is True
    assert result.running is True
    assert "já está rodando" in result.message


def test_process_stop_writes_stop_and_cleans_pid(tmp_path, monkeypatch):
    settings, paths = _paths(tmp_path, "clip")
    process.write_pid(paths["pid"], 4242)
    calls = {"count": 0}

    def alive(_pid):
        calls["count"] += 1
        return calls["count"] < 2

    monkeypatch.setattr(process, "pid_alive", alive)
    monkeypatch.setattr(process, "_is_watcher_process", lambda _pid: True)

    result = process.stop_one("clip", settings, timeout=0.5)

    assert result.success is True
    assert result.running is False
    assert not os.path.exists(paths["pid"])
    assert not os.path.exists(paths["stop"])


def test_logger_rotates_and_redacts(tmp_path):
    settings, paths = _paths(tmp_path, "clip")
    logger = EventLogger(
        "clip",
        paths,
        config={"mcp": {"redact": {"enabled": True}}},
        redact_output=True,
        max_bytes=200,
    )

    for index in range(10):
        logger.event(
            {
                "source": "clip",
                "kind": "clipboard",
                "command": f"/docker env list {index}",
                "status": "ok",
                "output": "contato a@b.com.br",
            }
        )

    assert os.path.isfile(paths["log"] + ".1")
    with open(paths["log"], encoding="utf-8") as handle:
        content = handle.read()
    assert "a@b.com.br" not in content
