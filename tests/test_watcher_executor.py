"""Testes do executor do watcher e do subcomando /watcher run."""

from __future__ import annotations

import os
import sys
import types

import pytest

from automate_pack_watcher.core import config
from automate_pack_watcher.core import executor as executor_module
from automate_pack_watcher.core.executor import Executor
from automate_pack_mapper.core.sinks import emit as mapper_emit
from automate.factory import build_executor
from automate.result_block import copy_to_clipboard


def _settings(**overrides):
    values = {
        "allow_write": False,
        "allow_destructive": False,
        "allow_commands": (),
        "redact": False,
        "deny_patterns": (),
    }
    values.update(overrides)
    return config.Settings(**values)


def _capture(monkeypatch, output="ok", error=False):
    captured = {}

    def fake_invoke(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        captured["no_clipboard"] = os.environ.get("AUTOMATE_NO_CLIPBOARD")
        return output, error

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)
    return captured


def test_read_runs_and_injects_no_clipboard(monkeypatch):
    captured = _capture(monkeypatch)
    executor = Executor(_settings(), {})

    result = executor.run_line("/mapper run code:search --pattern=x")

    assert result.status == "ok"
    assert captured["argv"] == [
        "mapper",
        "run",
        "code:search",
        "--pattern=x",
        "--no-clipboard",
    ]
    assert "--yes" not in captured["argv"]
    assert captured["no_clipboard"] == "1"
    assert os.environ.get("AUTOMATE_NO_CLIPBOARD") is None


def test_write_is_blocked_by_default(monkeypatch):
    called = {"value": False}

    def fake_invoke(*_args, **_kwargs):
        called["value"] = True
        return "ok", False

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)
    executor = Executor(_settings(), {})

    result = executor.run_line("/docker env start --env dev")

    assert result.status == "blocked"
    assert "watcher.allow_write" in result.reason
    assert called["value"] is False


def test_write_injects_yes_when_allowed(monkeypatch):
    captured = _capture(monkeypatch)
    executor = Executor(_settings(allow_write=True), {})

    result = executor.run_line("/mapper run audit:removal --target=tb_x")

    assert result.status == "ok"
    assert captured["argv"].count("--yes") == 1
    assert "--no-clipboard" in captured["argv"]


def test_yes_in_the_block_is_stripped(monkeypatch):
    captured = _capture(monkeypatch)
    executor = Executor(_settings(allow_write=True), {})

    executor.run_line("/mapper run audit:removal --target=tb_x --yes")

    assert captured["argv"].count("--yes") == 1


def test_destructive_requires_both_flags(monkeypatch):
    called = {"value": False}

    def fake_invoke(*_args, **_kwargs):
        called["value"] = True
        return "ok", False

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)

    blocked = Executor(_settings(allow_write=True), {}).run_line(
        "/db tools --install dump.sql"
    )
    assert blocked.status == "blocked"
    assert "destrutivo" in blocked.reason

    allowed = Executor(
        _settings(allow_write=True, allow_destructive=True), {}
    ).run_line("/db tools --install dump.sql")
    assert allowed.status == "ok"
    assert called["value"] is True


def test_denied_and_fixed_commands_never_run(monkeypatch):
    called = {"value": False}

    def fake_invoke(*_args, **_kwargs):
        called["value"] = True
        return "ok", False

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)
    executor = Executor(_settings(allow_write=True, allow_destructive=True), {})

    for line in ("/docker shell php", "/dev run watch default", "/llm send"):
        result = executor.run_line(line)
        assert result.status == "denied", line
    assert called["value"] is False


def test_deny_patterns_are_applied(monkeypatch):
    _capture(monkeypatch)
    config_dict = {"mcp": {"deny_patterns": [r"--force"]}}
    executor = Executor(_settings(), config_dict)

    result = executor.run_line("/mapper run code:search --pattern=--force")

    assert result.status == "blocked"
    assert "padrão proibido" in result.reason


def test_allow_commands_restricts_the_catalog(monkeypatch):
    _capture(monkeypatch)
    executor = Executor(
        _settings(allow_commands=("/docker env list",)), {}
    )

    assert executor.run_line("/docker env list").status == "ok"
    blocked = executor.run_line("/docker logs php")
    assert blocked.status == "blocked"
    assert "allow_commands" in blocked.reason


def test_dry_run_does_not_invoke(monkeypatch):
    called = {"value": False}

    def fake_invoke(*_args, **_kwargs):
        called["value"] = True
        return "ok", False

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)
    executor = Executor(_settings(), {})

    result = executor.run_line("/docker env list", dry_run=True)

    assert result.status == "dry-run"
    assert result.prepared == "/docker env list"
    assert called["value"] is False


def test_redaction_masks_output(monkeypatch):
    _capture(monkeypatch, output="contato a@b.com.br", error=False)
    executor = Executor(_settings(redact=True), {})

    result = executor.run_line("/docker env list")

    assert "a@b.com.br" not in result.output


def test_no_clipboard_env_is_honored_by_result_block(monkeypatch):
    copied = {"value": False}
    module = types.ModuleType("pyperclip")
    module.copy = lambda text: copied.__setitem__("value", True)
    monkeypatch.setitem(sys.modules, "pyperclip", module)
    monkeypatch.setenv("AUTOMATE_NO_CLIPBOARD", "1")

    assert copy_to_clipboard("texto") is False
    assert copied["value"] is False


def test_no_clipboard_env_is_honored_by_mapper_sink(monkeypatch):
    copied = {"value": False}
    module = types.ModuleType("pyperclip")
    module.copy = lambda text: copied.__setitem__("value", True)
    monkeypatch.setitem(sys.modules, "pyperclip", module)
    monkeypatch.setenv("AUTOMATE_NO_CLIPBOARD", "1")

    mapper_emit("texto", ["clipboard"])

    assert copied["value"] is False


# ---------------------------------------------------------------------------
# /watcher run
# ---------------------------------------------------------------------------
@pytest.fixture
def executor():
    return build_executor()


def _run(executor, line):
    output = executor.execute(line)
    ok, data = executor.last_result
    return ok, data, output


def test_run_text_dry_run(executor, monkeypatch):
    called = {"value": False}

    def fake_invoke(*_args, **_kwargs):
        called["value"] = True
        return "ok", False

    monkeypatch.setattr(executor_module.runner, "invoke", fake_invoke)

    ok, data, output = _run(
        executor,
        "/watcher run --text '/docker env list\n/docker logs php' --dry-run",
    )

    assert ok is True
    assert data["commands"] == 2
    assert data["failed"] == 0
    assert called["value"] is False
    assert "dry-run" in output


def test_run_requires_exactly_one_source(executor):
    ok, data, _ = _run(executor, "/watcher run")

    assert ok is False
    assert "exatamente uma fonte" in data["error"]


def test_run_file_executes_blocks(executor, tmp_path, monkeypatch):
    path = tmp_path / "nota.md"
    path.write_text(
        "```automate\n/docker env list\n```\n", encoding="utf-8"
    )
    captured = _capture(monkeypatch)

    ok, data, _ = _run(executor, f'/watcher run --file "{path}"')

    assert ok is True
    assert data["commands"] == 1
    assert captured["argv"][0] == "docker"


def test_run_reports_blocked_write(executor, tmp_path, monkeypatch):
    _capture(monkeypatch)
    path = tmp_path / "nota.md"
    path.write_text(
        "```automate\n/docker env start --env dev\n```\n", encoding="utf-8"
    )

    ok, data, output = _run(executor, f'/watcher run --file "{path}"')

    assert ok is False
    assert data["failed"] == 1
    assert "blocked" in output
