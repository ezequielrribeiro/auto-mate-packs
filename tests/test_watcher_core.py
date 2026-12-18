"""Testes do núcleo do watcher: config, blocos, regras, fontes e estado."""

from __future__ import annotations

import json
import os

import pytest

from automate_pack_watcher.core import blocks, config, rules, state
from automate_pack_watcher.core.sources import (
    ClipboardSource,
    FolderSource,
    build_source,
)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def test_defaults_without_section():
    settings = config.load_settings({"version": 1})

    assert settings.default == "clip"
    assert settings.allow_write is False
    assert settings.allow_destructive is False
    assert settings.sources == {}
    assert settings.workspace.endswith(os.path.join("watcher", "workspace"))


def test_sources_are_parsed_and_paths_resolved(tmp_path, monkeypatch):
    base = tmp_path / "automate.json"
    base.write_text(
        json.dumps(
            {
                "watcher": {
                    "default": "downloads",
                    "allow_write": True,
                    "sources": {
                        "clip": {"type": "clipboard", "interval_ms": 500},
                        "downloads": {
                            "type": "folder",
                            "path": "entrada",
                            "include": ["*.md"],
                            "rules": [
                                {
                                    "match": "*.patch",
                                    "action": "command",
                                    "command": "/dev run --task apply --file {file}",
                                }
                            ],
                        },
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(base))
    (tmp_path / "entrada").mkdir()

    settings = config.load_settings()

    assert settings.default == "downloads"
    assert settings.allow_write is True
    assert settings.sources["clip"].interval_ms == 500
    downloads = settings.sources["downloads"]
    assert downloads.path == str((tmp_path / "entrada").resolve())
    assert downloads.include == ("*.md",)
    assert downloads.rules[0].action == "command"


def test_invalid_source_type_is_reported():
    with pytest.raises(config.WatcherConfigError):
        config.load_settings(
            {"watcher": {"sources": {"x": {"type": "telepathy"}}}}
        )


def test_invalid_rule_is_reported():
    with pytest.raises(config.WatcherConfigError):
        config.load_settings(
            {
                "watcher": {
                    "sources": {
                        "x": {
                            "type": "folder",
                            "path": "x",
                            "rules": [{"match": "*.md", "action": "command"}],
                        }
                    }
                }
            }
        )


def test_clip_source_is_implicit_and_accepts_overrides():
    settings = config.load_settings({"version": 1})

    source = config.clip_source(settings, interval_ms=900, max_commands=3)

    assert source.name == "clip"
    assert source.type == "clipboard"
    assert source.interval_ms == 900
    assert source.max_commands == 3


def test_folder_source_uses_preset_or_ad_hoc_path(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    settings = config.load_settings(
        {
            "watcher": {
                "sources": {
                    "entrada": {"type": "folder", "path": str(folder)},
                }
            }
        }
    )

    preset = config.folder_source(settings, name="entrada")
    assert preset.path == str(folder)

    ad_hoc = config.folder_source(settings, path=str(folder), settle_ms=0)
    assert ad_hoc.name == "entrada"
    assert ad_hoc.settle_ms == 0


def test_settings_round_trip():
    settings = config.load_settings(
        {
            "watcher": {
                "default": "clip",
                "allow_commands": ["/docker env list"],
                "sources": {"clip": {"type": "clipboard"}},
            }
        }
    )

    restored = config.settings_from_dict(config.settings_to_dict(settings))

    assert restored == settings


# ---------------------------------------------------------------------------
# Blocos
# ---------------------------------------------------------------------------
def test_extracts_commands_and_ignores_results():
    text = (
        "antes\n"
        "```automate\n"
        "# comentário\n"
        "/docker env list\n"
        "\n"
        "/mapper run code:search --pattern=foo\n"
        "```\n"
        "```automate-result\n"
        "/nao-executa\n"
        "```\n"
    )

    parsed = blocks.parse_text(text)

    assert parsed.commands == [
        "/docker env list",
        "/mapper run code:search --pattern=foo",
    ]
    assert parsed.blocks == 1
    assert parsed.warnings == []


def test_indented_fence_is_supported():
    text = '```automate\n    /docker env list\n    ```'
    # A indentação do fence inteiro é aceita; o conteúdo é dedentado.
    parsed = blocks.parse_text(text)
    assert parsed.commands == ["/docker env list"]


def test_line_without_slash_is_ignored_with_warning():
    parsed = blocks.parse_text("```automate\nexecute isso\n/docker env list\n```")

    assert parsed.commands == ["/docker env list"]
    assert len(parsed.warnings) == 1
    assert "não começa com /" in parsed.warnings[0]


def test_max_commands_and_bare_text():
    text = "/a\n/b\n/c"

    parsed_limited = blocks.parse_text(text, max_commands=2, allow_bare=True)
    assert parsed_limited.commands == ["/a", "/b"]
    assert parsed_limited.truncated is True

    assert blocks.parse_text(text).commands == []
    assert blocks.parse_text(text, allow_bare=True).commands == ["/a", "/b", "/c"]


def test_result_only_is_detected():
    text = "```automate-result\nharness: 1\n```"
    assert blocks.is_result_only(text)
    assert blocks.parse_text(text).commands == []


def test_command_fence_inside_result_is_not_executed():
    text = (
        "```automate-result\n"
        "details: |\n"
        "  ```automate\n"
        "  /nao-executa\n"
        "  ```\n"
        "```\n"
    )

    assert blocks.parse_text(text).commands == []


def test_bare_mode_does_not_execute_result_text():
    text = "```automate-result\nharness: 1\n```"

    assert blocks.parse_text(text, allow_bare=True).commands == []


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------
def _folder_source(tmp_path, **overrides):
    values = {
        "name": "entrada",
        "type": "folder",
        "path": str(tmp_path),
    }
    values.update(overrides)
    return config.SourceConfig(**values)


def test_first_matching_rule_wins(tmp_path):
    source = _folder_source(
        tmp_path,
        rules=(
            config.Rule("*.md", "ignore"),
            config.Rule("*", "blocks"),
        ),
    )

    assert rules.rule_for(source, "a.md").action == "ignore"
    assert rules.rule_for(source, "sub/a.txt").action == "blocks"


def test_ad_hoc_command_has_precedence(tmp_path):
    source = _folder_source(tmp_path, command="/dev run --task build")

    picked = rules.rule_for(source, "a.md")

    assert picked.action == "command"
    assert picked.command == "/dev run --task build"


def test_expand_argv_handles_placeholders(tmp_path):
    path = str(tmp_path / "com espaço" / "arquivo.md")

    argv = rules.expand_argv("/dev run --task apply --file {file}", path=path, mtime=10)

    assert argv[:5] == ["/dev", "run", "--task", "apply", "--file"]
    assert argv[5] == path
    assert "arquivo.md" in argv[5]


def test_expand_argv_keeps_whole_token_raw(tmp_path):
    path = str(tmp_path / "arquivo.md")

    argv = rules.expand_argv("/docker logs {file}", path=path, mtime=10)

    assert argv == ["/docker", "logs", path]


# ---------------------------------------------------------------------------
# Fontes
# ---------------------------------------------------------------------------
def test_clipboard_source_ignores_initial_and_reports_changes():
    current = {"text": "inicial"}
    source = config.SourceConfig(name="clip", type="clipboard")
    watcher = ClipboardSource(source, lambda: current["text"])

    assert watcher.poll() == []

    current["text"] = "```automate\n/docker env list\n```"
    events = watcher.poll()

    assert len(events) == 1
    assert events[0].kind == "clipboard"
    assert "/docker env list" in events[0].text
    assert watcher.poll() == []


def test_clipboard_source_records_read_errors():
    def broken():
        raise RuntimeError("clipboard ocupado")

    source = config.SourceConfig(name="clip", type="clipboard")
    watcher = ClipboardSource(source, broken)

    assert watcher.poll() == []
    assert "clipboard ocupado" in watcher.last_error


def test_folder_source_waits_for_settle_and_dedupe(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    file = folder / "nota.md"
    file.write_text("```automate\n/docker env list\n```", encoding="utf-8")

    clock = {"now": 1000.0}
    source = config.SourceConfig(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*.md",),
        include_existing=True,
        settle_ms=1000,
    )
    watcher = FolderSource(source, now=lambda: clock["now"])

    assert watcher.poll() == []
    clock["now"] += 0.5
    assert watcher.poll() == []
    clock["now"] += 0.6
    events = watcher.poll()

    assert len(events) == 1
    assert events[0].path == str(file)
    assert events[0].relative == "nota.md"
    assert watcher.poll(skip=lambda key: key == events[0].key) == []


def test_folder_source_applies_include_and_exclude(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    (folder / "nota.md").write_text("/a", encoding="utf-8")
    (folder / "segredo.md").write_text("/b", encoding="utf-8")
    (folder / "nota.txt").write_text("/c", encoding="utf-8")

    source = config.SourceConfig(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*.md",),
        exclude=("segredo*",),
        include_existing=True,
        settle_ms=0,
    )
    watcher = FolderSource(source, now=lambda: 1000.0)
    events = watcher.poll()

    assert [event.name for event in events] == ["nota.md"]


def test_folder_source_prunes_workspace_dirs_and_temp_files(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    (folder / "nota.md").write_text("/a", encoding="utf-8")
    (folder / "parcial.part").write_text("/b", encoding="utf-8")
    for name in (".git", ".venv", "__pycache__", "node_modules"):
        hidden = folder / name
        hidden.mkdir()
        (hidden / "ignorado.md").write_text("/c", encoding="utf-8")

    source = config.SourceConfig(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*",),
        include_existing=True,
        settle_ms=0,
    )
    events = FolderSource(source, now=lambda: 1000.0).poll()

    assert [event.name for event in events] == ["nota.md"]


def test_folder_source_include_existing_flag(tmp_path):
    folder = tmp_path / "entrada"
    folder.mkdir()
    file = folder / "antigo.md"
    file.write_text("/a", encoding="utf-8")
    os.utime(file, (1000.0, 1000.0))

    base = dict(
        name="entrada",
        type="folder",
        path=str(folder),
        include=("*.md",),
        settle_ms=0,
    )
    hidden = FolderSource(
        config.SourceConfig(**base, include_existing=False),
        now=lambda: 2000.0,
    )
    assert hidden.poll() == []

    visible = FolderSource(
        config.SourceConfig(**base, include_existing=True),
        now=lambda: 2000.0,
    )
    assert [event.name for event in visible.poll()] == ["antigo.md"]


def test_build_source_rejects_missing_folder(tmp_path):
    source = config.SourceConfig(
        name="entrada", type="folder", path=str(tmp_path / "nao-existe")
    )

    with pytest.raises(config.WatcherConfigError):
        build_source(source)


def test_build_source_uses_injected_clipboard_reader():
    source = config.SourceConfig(name="clip", type="clipboard")

    built = build_source(source, read=lambda: "")

    assert isinstance(built, ClipboardSource)


# ---------------------------------------------------------------------------
# Estado
# ---------------------------------------------------------------------------
def test_state_json_is_atomic_and_readable(tmp_path):
    path = tmp_path / "state.json"
    state.write_json(str(path), {"a": 1})

    assert state.read_json(str(path)) == {"a": 1}
    assert list(tmp_path.glob(".watcher-*.tmp")) == []


def test_seen_store_trims_and_persists(tmp_path):
    path = tmp_path / "seen.json"
    store = state.SeenStore.load(str(path), limit=3)
    assert store.add("a") is True
    assert store.add("a") is False
    store.add("b")
    store.add("c")
    store.add("d")
    store.save()

    assert len(store) == 3
    assert "a" not in store
    assert "d" in store

    loaded = state.SeenStore.load(str(path), limit=3)
    assert loaded.keys == ["b", "c", "d"]


def test_observer_state_round_trip():
    original = state.ObserverState(
        name="clip", type="clipboard", pid=10, running=True, processed=2
    )

    restored = state.ObserverState.from_dict(original.to_dict())

    assert restored == original


def test_is_watcher_process_recognizes_real_daemon_module(monkeypatch):
    from automate_pack_watcher.core import process

    real = "python -m automate_pack_watcher.core.daemon --spec x.json"
    monkeypatch.setattr(process, "pid_command", lambda pid: real)
    assert process._is_watcher_process(4242) is True

    monkeypatch.setattr(process, "pid_command", lambda pid: "notepad.exe")
    assert process._is_watcher_process(4242) is False
