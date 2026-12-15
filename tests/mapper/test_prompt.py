"""Prompt do LLM: catálogo vivo e o mesmo pipeline de saída das demais tarefas."""

import sys
import types

from automate_pack_mapper.core.catalog import load_tasks
from automate_pack_mapper.core.engine import MapperEngine
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import prompt


def _config(tmp_path, sinks=("stdout",)):
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    return {
        "workspace": str(tmp_path / "ws"),
        "legacy": {"repo_path": str(repo)},
        "output": {"default_sinks": list(sinks)},
        "policy": {},
    }


def _ctx(config=None):
    return TaskContext(config=config or {"policy": {}}, workspace=".", run_dir=".")


def _fake_clipboard(monkeypatch):
    copied: list[str] = []
    module = types.ModuleType("pyperclip")
    module.copy = copied.append
    module.paste = lambda: ""
    monkeypatch.setitem(sys.modules, "pyperclip", module)
    return copied


def test_prompt_lists_every_current_task():
    load_tasks()

    text = prompt.handle(_ctx(), {}).details

    for name in (
        "code:brief",
        "code:skeleton",
        "code:search",
        "db:snapshot",
        "db:links",
        "knowledge:verify",
        "audit:removal",
        "audit:verify",
        "graph:stats",
        "context:pack",
        "env:check",
        "prompt",
    ):
        assert f"`{name}`" in text
    assert "## Catálogo" in text


def test_prompt_does_not_list_removed_tasks():
    load_tasks()

    text = prompt.handle(_ctx(), {}).details

    for name in (
        "graph:export",
        "file:read",
        "docs:import",
        "rag:search",
        "patch:apply",
        "watch:clip",
        "shell:run",
        "cli:run",
        "state:save",
        "clean:runs",
        "test:run",
    ):
        assert f"`{name}`" not in text


def test_prompt_follows_the_registry_instead_of_a_hardcoded_list(monkeypatch):
    original = prompt.packs.pack_tasks
    monkeypatch.setattr(
        prompt.packs,
        "pack_tasks",
        lambda pack: ["code:nova", "code:skeleton"] if pack == "mapper" else original(pack),
    )

    text = prompt.handle(_ctx(), {}).details

    assert "`code:nova`" in text


def test_prompt_exposes_params_and_intent():
    load_tasks()

    text = prompt.handle(_ctx(), {}).details

    assert "`code:read` (read) (file, start?, end?, max_lines?)" in text
    assert "`db:query` (read) (sql, limit?, database?)" in text


def test_prompt_output_is_a_result_block_copied_to_the_clipboard(tmp_path, monkeypatch):
    copied = _fake_clipboard(monkeypatch)
    engine = MapperEngine(
        config=_config(tmp_path, sinks=("stdout", "clipboard")),
        interactive=False,
        pack="mapper",
    )

    text, status = engine.run("prompt", {})

    assert status == "success"
    assert text.startswith("```automate-result")
    assert "task: prompt" in text
    assert copied == [text]


def test_prompt_does_not_touch_the_clipboard_on_its_own(tmp_path, monkeypatch):
    copied = _fake_clipboard(monkeypatch)
    engine = MapperEngine(
        config=_config(tmp_path, sinks=("stdout",)),
        interactive=False,
        pack="mapper",
    )

    text, status = engine.run("prompt", {})

    assert status == "success"
    assert text.startswith("```automate-result")
    assert copied == []


def _write_config(tmp_path, sinks):
    import yaml

    path = tmp_path / "mapper.yaml"
    path.write_text(
        yaml.safe_dump(_config(tmp_path, sinks=sinks), allow_unicode=True),
        encoding="utf-8",
    )
    return str(path)


def test_cli_prompt_copies_the_result_block(tmp_path, monkeypatch):
    from automate_pack_mapper.core import cli

    path = _write_config(tmp_path, ("stdout", "clipboard"))
    copied = _fake_clipboard(monkeypatch)

    ok, _data = cli.execute("mapper", ["prompt", "--config", path])

    assert ok is True
    assert len(copied) == 1
    assert copied[0].startswith("```automate-result")


def test_cli_prompt_no_clipboard_keeps_the_clipboard_intact(tmp_path, monkeypatch):
    from automate_pack_mapper.core import cli

    path = _write_config(tmp_path, ("stdout", "clipboard"))
    copied = _fake_clipboard(monkeypatch)

    ok, _data = cli.execute("mapper", ["prompt", "--no-clipboard", "--config", path])

    assert ok is True
    assert copied == []
