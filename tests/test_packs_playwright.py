"""Testes do pack /playwright (sem depender de node/npm/browsers reais)."""

from __future__ import annotations

from pathlib import Path

import pytest

from automate_pack_playwright.core import catalog, env, output, proc, runner
from automate_pack_playwright.core import settings as settings_mod
from automate_pack_playwright.core.proc import ProcResult
from automate_pack_playwright.handlers import lifecycle
from automate_pack_playwright.handlers import run as run_handlers
from automate_pack_playwright.pack import PACK


def _settings(tmp_path, **overrides):
    data = {
        "version": "latest",
        "browsers": ("chromium",),
        "install_dir": tmp_path / "npm",
        "output_dir": tmp_path / "out",
        "timeout_ms": 5000,
        "install_timeout_ms": 5000,
        "max_chars": 12000,
        "session": None,
        "node": None,
        "npm": None,
        "cli": None,
    }
    data.update(overrides)
    return settings_mod.Settings(**data)


def _resolution(tmp_path):
    entry = tmp_path / "playwright-cli.js"
    return env.CliResolution(
        True,
        source="local",
        entry=str(entry),
        prefix=["fake-node", str(entry)],
    )


# ---------------------------------------------------------------------------
# Manifesto e catálogo
# ---------------------------------------------------------------------------
def test_manifest_exposes_lifecycle_and_catalog_handlers():
    assert PACK.COMMAND == "playwright"
    for name in ("install", "doctor", "version", "commands", "help-command", "run"):
        assert name in PACK.SUBS, name

    assert len(catalog.COMMANDS) > 80
    for entry in catalog.iter_commands():
        assert entry.name in PACK.SUBS, entry.name
        spec = PACK.SUBS[entry.name]
        assert spec.passthrough is True
        assert spec.usage
        assert callable(getattr(run_handlers, catalog.handler_name(entry.name)))
    assert "install" not in catalog.COMMAND_NAMES
    assert "help" not in catalog.COMMAND_NAMES


def test_split_command_handles_global_options():
    assert catalog.split_command(
        ["-s=demo", "--raw", "goto", "https://exemplo.com"]
    ) == (["-s=demo", "--raw"], "goto", ["https://exemplo.com"])
    assert catalog.split_command(["-s", "demo", "--session", "x", "click", "e1"]) == (
        ["-s", "demo", "--session", "x"],
        "click",
        ["e1"],
    )
    assert catalog.split_command(["--version"]) == (["--version"], None, [])
    assert catalog.split_command(
        ["--config", "c.json", "open", "https://x"]
    ) == (["--config", "c.json"], "open", ["https://x"])


def test_settings_defaults_and_custom_config(tmp_path):
    defaults = settings_mod.load_settings({})
    assert defaults.version == "latest"
    assert defaults.browsers == ("chromium",)
    assert defaults.install_dir.name == "npm"
    assert defaults.output_dir.parent.name == "output"
    assert defaults.timeout_ms == 120000
    assert defaults.max_chars == 12000

    custom = settings_mod.load_settings(
        {
            "playwright": {
                "version": "0.1.26",
                "browsers": "chromium, firefox,chromium",
                "install_dir": str(tmp_path / "custom-npm"),
                "output_dir": str(tmp_path / "custom-out"),
                "timeout_ms": 0,
                "install_timeout_ms": 99,
                "max_chars": 500,
                "session": "demo",
                "node": " node ",
                "npm": "npm",
                "cli": "cli.js",
            }
        }
    )
    assert custom.version == "0.1.26"
    assert custom.browsers == ("chromium", "firefox")
    assert custom.install_dir == (tmp_path / "custom-npm").resolve()
    assert custom.output_dir == (tmp_path / "custom-out").resolve()
    assert custom.timeout_ms == 0
    assert custom.install_timeout_ms == 99
    assert custom.max_chars == 500
    assert custom.session == "demo"
    assert custom.node == "node"
    assert custom.cli == "cli.js"

    invalid = settings_mod.load_settings(
        {"playwright": {"timeout_ms": "x", "max_chars": 0, "browsers": []}}
    )
    assert invalid.timeout_ms == 120000
    assert invalid.max_chars == 12000
    assert invalid.browsers == ("chromium",)


def test_workspace_slug_is_stable(tmp_path):
    first = settings_mod.workspace_slug(tmp_path)
    second = settings_mod.workspace_slug(tmp_path)
    assert first == second
    assert tmp_path.name in first


# ---------------------------------------------------------------------------
# Runner e bloco automate-result
# ---------------------------------------------------------------------------
def test_direct_command_forwards_args_and_emits_block(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    res = _resolution(tmp_path)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: res)
    calls = []

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        calls.append((argv, timeout_ms, cwd, env))
        return ProcResult(0, "### Page\n- URL: https://exemplo.com\n", "")

    monkeypatch.setattr(runner, "run_process", fake_run)

    ok, data = run_handlers.cmd_goto(None, ["https://exemplo.com"])
    assert ok is True
    assert data["command"] == "goto"
    assert data["exit_code"] == 0
    assert data["artifacts"] == []

    argv, timeout_ms, cwd, proc_env = calls[0]
    assert argv == ["fake-node", str(tmp_path / "playwright-cli.js"), "goto", "https://exemplo.com"]
    assert timeout_ms == 5000
    assert Path(cwd) == Path.cwd()
    assert proc_env["PLAYWRIGHT_MCP_OUTPUT_DIR"] == str(cfg.output_dir)

    printed = capsys.readouterr().out
    assert "```automate-result" in printed
    assert "task: playwright:goto" in printed
    assert "status: success" in printed
    assert "summary: \"goto: ok\"" in printed
    assert "### Page" in printed


def test_run_raw_forwards_global_options(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))
    calls = []

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        calls.append(argv)
        return ProcResult(0, '{"browsers":[]}', "")

    monkeypatch.setattr(runner, "run_process", fake_run)

    ok, data = run_handlers.run_raw(
        None, ["-s=demo", "--raw", "open", "https://exemplo.com"]
    )
    assert ok is True
    assert data["exit_code"] == 0
    assert calls[0][-4:] == ["-s=demo", "--raw", "open", "https://exemplo.com"]
    printed = capsys.readouterr().out
    assert "task: playwright:run" in printed


def test_runner_strips_host_flags_from_passthrough(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))
    calls = []

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        calls.append(argv)
        return ProcResult(0, "ok", "")

    monkeypatch.setattr(runner, "run_process", fake_run)

    ok, _ = run_handlers.cmd_snapshot(
        None,
        ["--depth=3", "--yes", "--yes=1", "--no-yes", "--no-clipboard", "--clipboard"],
    )
    assert ok is True
    tail = calls[0][2:]
    assert tail == ["snapshot", "--depth=3"]

    ok, _ = run_handlers.run_raw(None, ["snapshot", "--depth=3", "--yes", "--no-clipboard"])
    assert ok is True
    assert calls[1][2:] == ["snapshot", "--depth=3"]
    capsys.readouterr()


def test_run_raw_without_command_returns_error(capsys, tmp_path):
    ok, data = run_handlers.run_raw(None, [])
    assert ok is False
    assert data["exit_code"] == 2
    printed = capsys.readouterr().out
    assert "```automate-result" in printed
    assert "informe um comando" in printed


def test_error_truncation_artifacts_and_ansi(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path, max_chars=500, timeout_ms=1234)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))

    out_dir = cfg.output_dir
    out_dir.mkdir(parents=True)
    (out_dir / "old.yml").write_text("old", encoding="utf-8")

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        (out_dir / "page-2026.yml").write_text("snapshot novo", encoding="utf-8")
        return ProcResult(
            2,
            "\x1b[31m" + "linha grande\n" * 200 + "\x1b[0m",
            "erro na página",
        )

    monkeypatch.setattr(runner, "run_process", fake_run)

    ok, data = run_handlers.cmd_snapshot(None, [])
    assert ok is False
    assert data["exit_code"] == 2
    assert data["truncated"] is True
    artifact = str((out_dir / "page-2026.yml").resolve())
    assert artifact in data["artifacts"]
    assert str((out_dir / "old.yml").resolve()) not in data["artifacts"]

    printed = capsys.readouterr().out
    assert "status: error" in printed
    assert "exit_code: 2" in printed
    assert "truncated: true" in printed
    assert "[truncado:" in printed
    assert "\x1b" not in printed
    assert "erro na página" in printed
    assert artifact in printed


def test_explicit_filename_is_listed_as_artifact(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        (tmp_path / "home.png").write_bytes(b"png")
        return ProcResult(0, "screenshot salvo", "")

    monkeypatch.setattr(runner, "run_process", fake_run)

    ok, data = run_handlers.cmd_screenshot(None, ["--filename=home.png", "--full-page"])
    assert ok is True
    artifact = str((tmp_path / "home.png").resolve())
    assert data["artifacts"] == [artifact]
    printed = capsys.readouterr().out
    assert "artifacts:" in printed
    assert artifact in printed


def test_timeout_returns_124(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path, timeout_ms=250)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))
    monkeypatch.setattr(
        runner,
        "run_process",
        lambda argv, **kwargs: ProcResult(124, "", "", timed_out=True),
    )

    ok, data = run_handlers.cmd_click(None, ["e5"])
    assert ok is False
    assert data["exit_code"] == 124
    assert data["timed_out"] is True
    printed = capsys.readouterr().out
    assert "timeout após 250 ms" in printed
    assert "status: error" in printed


def test_missing_cli_returns_helpful_block(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(runner, "load_settings", lambda: cfg)
    monkeypatch.setattr(
        env,
        "resolve_cli",
        lambda _settings: env.CliResolution(False, reason="não encontrado"),
    )

    ok, data = run_handlers.cmd_list(None, ["--json"])
    assert ok is False
    assert data["exit_code"] == 127
    printed = capsys.readouterr().out
    assert "playwright-cli não instalado" in printed
    assert "/playwright install" in printed
    assert "status: error" in printed


def test_output_block_helper_truncates():
    block, truncated = output.build_block(
        "playwright:test",
        "resumo",
        "a" * 300,
        max_chars=200,
    )
    assert truncated is True
    assert "[truncado:" in block
    assert "task: playwright:test" in block


# ---------------------------------------------------------------------------
# Ambiente: resolução, verificação e instalação
# ---------------------------------------------------------------------------
def test_parse_version_and_validate_version_arg():
    assert env.parse_version("v20.11.1") == (20, 11, 1)
    assert env.parse_version("0.1.26\n") == (0, 1, 26)
    assert env.parse_version("sem versão") is None
    assert env.validate_version_arg("0.1.26") == "0.1.26"
    assert env.validate_version_arg(None) == "latest"
    with pytest.raises(ValueError):
        env.validate_version_arg("--force")
    with pytest.raises(ValueError):
        env.validate_version_arg("latest --x")


def test_resolve_cli_prefers_local_package(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    package = cfg.install_dir / "node_modules" / "@playwright" / "cli"
    package.mkdir(parents=True)
    (package / "package.json").write_text(
        '{"name":"@playwright/cli","version":"0.1.26","bin":{"playwright-cli":"playwright-cli.js"}}',
        encoding="utf-8",
    )
    (package / "playwright-cli.js").write_text("// cli", encoding="utf-8")
    monkeypatch.setattr(env, "find_node", lambda _settings: "node-fake")

    res = env.resolve_cli(cfg)
    assert res.found is True
    assert res.source == "local"
    assert res.prefix == ["node-fake", str((package / "playwright-cli.js").resolve())]


def test_resolve_cli_global_launcher(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    bin_dir = tmp_path / "global"
    package = bin_dir / "node_modules" / "@playwright" / "cli"
    package.mkdir(parents=True)
    (package / "playwright-cli.js").write_text("// cli", encoding="utf-8")
    launcher = bin_dir / "playwright-cli.cmd"
    launcher.write_text("@echo off", encoding="utf-8")

    monkeypatch.setattr(env, "find_node", lambda _settings: "node-fake")
    monkeypatch.setattr(env, "_which", lambda name: str(launcher) if name == "playwright-cli" else None)

    res = env.resolve_cli(cfg)
    assert res.found is True
    assert res.source == "global"
    assert res.prefix == ["node-fake", str((package / "playwright-cli.js").resolve())]


def test_resolve_cli_missing(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(env, "find_node", lambda _settings: "node-fake")
    monkeypatch.setattr(env, "_which", lambda name: None)
    monkeypatch.setattr(env, "_npm_global_root", lambda settings, node: None)
    res = env.resolve_cli(cfg)
    assert res.found is False
    assert "não encontrado" in res.reason


def _fake_verify_env(monkeypatch, tmp_path, *, node_version="v20.11.0", browser_dir=None):
    cfg = _settings(tmp_path)
    package = cfg.install_dir / "node_modules" / "@playwright" / "cli"
    package.mkdir(parents=True)
    (package / "playwright-cli.js").write_text("// cli", encoding="utf-8")
    browser_dir = browser_dir or (tmp_path / "browser")
    calls = []

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        calls.append(argv)
        if argv == ["node-fake", "--version"]:
            return ProcResult(0, node_version, "")
        if "npm-cli.js" in argv[0] and argv[-1] == "--version":
            return ProcResult(0, "10.8.0\n", "")
        if argv[-1:] == ["--version"]:
            return ProcResult(0, "0.1.26\n", "")
        if "install-browser" in argv and "--dry-run" in argv:
            return ProcResult(
                0,
                f"Chrome for Testing\n  Install location:    {browser_dir}\n",
                "",
            )
        return ProcResult(1, "", "comando inesperado: " + " ".join(argv))

    monkeypatch.setattr(env, "find_node", lambda _settings: "node-fake")
    monkeypatch.setattr(env, "run_process", fake_run)
    return cfg, browser_dir, calls


def test_verify_environment_ok(monkeypatch, tmp_path):
    browser_dir = tmp_path / "browser-ok"
    browser_dir.mkdir()
    cfg, _dir, calls = _fake_verify_env(monkeypatch, tmp_path, browser_dir=browser_dir)
    cfg = settings_mod.Settings(**{**cfg.__dict__, "npm": "npm-cli.js"})
    report = env.verify_environment(cfg, browsers=("chromium",))
    assert report["ok"] is True
    assert report["node"]["ok"] is True
    assert report["cli"]["version"] == "0.1.26"
    assert report["cli"]["source"] == "local"
    assert report["browsers"]["chromium"]["ok"] is True
    assert any("install-browser" in argv for argv in calls)


def test_verify_environment_detects_old_node_and_missing_browser(monkeypatch, tmp_path):
    browser_dir = tmp_path / "browser-missing"
    cfg, _dir, _calls = _fake_verify_env(
        monkeypatch, tmp_path, node_version="v18.19.0", browser_dir=browser_dir
    )
    cfg = settings_mod.Settings(**{**cfg.__dict__, "npm": "npm-cli.js"})
    report = env.verify_environment(cfg, browsers=("chromium",))
    assert report["ok"] is False
    assert report["node"]["ok"] is False
    assert "requer Node.js >= 20" in report["node"]["detail"]
    assert report["browsers"]["chromium"]["ok"] is False
    assert report["browsers"]["chromium"]["missing"] == [str(browser_dir)]


def test_install_check_only_does_not_run_anything(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    report = {"ok": True, "node": {}, "npm": {}, "cli": {}, "browsers": {}, "paths": {}}
    monkeypatch.setattr(env, "verify_environment", lambda settings, browsers=None: report)
    monkeypatch.setattr(
        env, "run_process", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("não deveria executar"))
    )
    result = env.install_environment(cfg, check_only=True)
    assert result["ok"] is True
    assert result["check_only"] is True
    assert result["actions"] == []


def test_install_runs_npm_and_browser(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    state = {"installed": False, "browser": False}
    browser_dir = tmp_path / "browser-installed"
    calls = []

    monkeypatch.setattr(env, "node_info", lambda _settings: {"ok": True, "version": "20.11.0", "detail": "v20.11.0"})
    monkeypatch.setattr(env, "npm_info", lambda _settings: {"ok": True, "version": "10.8.0", "detail": "10.8.0"})

    def fake_resolve(_settings):
        if state["installed"]:
            return _resolution(tmp_path)
        return env.CliResolution(False, reason="ausente")

    def fake_cli_info(resolution):
        if resolution.found:
            return {"ok": True, "version": "0.1.26", "source": resolution.source}
        return {"ok": False, "version": None, "detail": "ausente"}

    def fake_npm_command(_settings, args, *, node_exe=None):
        return ["fake-npm", *args]

    def fake_run(argv, *, timeout_ms=0, cwd=None, env=None):
        calls.append((argv, timeout_ms))
        if argv[:2] == ["fake-npm", "install"]:
            state["installed"] = True
            return ProcResult(0, "added 1 package", "")
        if "install-browser" in argv and "--dry-run" in argv:
            return ProcResult(0, f"  Install location:    {browser_dir}\n", "")
        if "install-browser" in argv:
            browser_dir.mkdir(parents=True, exist_ok=True)
            state["browser"] = True
            return ProcResult(0, "browser instalado", "")
        if argv[-1] == "--version":
            return ProcResult(0, "0.1.26\n", "")
        return ProcResult(1, "", "inesperado: " + " ".join(argv))

    monkeypatch.setattr(env, "resolve_cli", fake_resolve)
    monkeypatch.setattr(env, "cli_info", fake_cli_info)
    monkeypatch.setattr(env, "npm_command", fake_npm_command)
    monkeypatch.setattr(env, "run_process", fake_run)

    result = env.install_environment(cfg, browsers=("chromium",))
    assert result["ok"] is True
    assert state == {"installed": True, "browser": True}
    npm_actions = [a for a in result["actions"] if a["name"].startswith("npm install")]
    assert npm_actions and npm_actions[0]["ok"] is True
    assert "@playwright/cli@latest" in npm_actions[0]["name"]
    assert any("install-browser chromium" in a["name"] and a["ok"] for a in result["actions"])
    assert result["report"]["browsers"]["chromium"]["ok"] is True


def test_install_requires_node_and_npm(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(env, "node_info", lambda _settings: {"ok": False, "detail": "node não encontrado", "version": None})
    monkeypatch.setattr(env, "npm_info", lambda _settings: {"ok": True, "detail": "10", "version": "10"})
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: env.CliResolution(False))
    monkeypatch.setattr(env, "cli_info", lambda resolution: {"ok": False, "version": None, "detail": "ausente"})

    def fail_run(*args, **kwargs):
        raise AssertionError("npm não deveria rodar sem node")

    monkeypatch.setattr(env, "run_process", fail_run)
    report = {
        "ok": False,
        "node": {"ok": False, "detail": "node não encontrado"},
        "npm": {"ok": True, "detail": "10"},
        "cli": {"ok": False, "detail": "ausente"},
        "browsers": {},
        "paths": {},
    }
    monkeypatch.setattr(env, "verify_environment", lambda settings, browsers=None: report)

    result = env.install_environment(cfg)
    assert result["ok"] is False
    assert result["actions"][0]["ok"] is False
    assert "Node.js" in result["actions"][0]["output"]


def test_install_rejects_invalid_version(monkeypatch, tmp_path):
    cfg = _settings(tmp_path)
    with pytest.raises(ValueError):
        env.install_environment(cfg, version="--force")


# ---------------------------------------------------------------------------
# Handlers de ciclo de vida
# ---------------------------------------------------------------------------
def test_install_handler_emits_report_and_actions(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(lifecycle, "load_settings", lambda: cfg)
    fake_result = {
        "ok": True,
        "check_only": False,
        "skip_browsers": False,
        "actions": [{"name": "npm install", "ok": True, "output": ""}],
        "report": {
            "ok": True,
            "node": {"ok": True, "version": "20.11.0", "path": "node"},
            "npm": {"ok": True, "version": "10.8.0", "path": "npm"},
            "cli": {"ok": True, "version": "0.1.26", "source": "local", "entry": "cli.js"},
            "browsers": {"chromium": {"ok": True, "detail": "instalado", "locations": [], "missing": []}},
            "paths": {"install_dir": str(cfg.install_dir), "output_dir": str(cfg.output_dir)},
        },
    }
    monkeypatch.setattr(env, "install_environment", lambda *args, **kwargs: fake_result)

    ok, data = lifecycle.install(None, {"check_only": False})
    assert ok is True
    assert data["ok"] is True
    assert data["actions"] == [{"name": "npm install", "ok": True}]
    printed = capsys.readouterr().out
    assert "task: playwright:install" in printed
    assert "status: success" in printed
    assert "Ações:" in printed
    assert "playwright-cli 0.1.26" in printed
    assert "summary: \"ambiente OK" in printed


def test_install_handler_invalid_version_returns_error_block(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(lifecycle, "load_settings", lambda: cfg)
    monkeypatch.setattr(
        env,
        "install_environment",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("versão inválida")),
    )
    ok, data = lifecycle.install(None, {})
    assert ok is False
    assert data["exit_code"] == 2
    printed = capsys.readouterr().out
    assert "versão inválida" in printed
    assert "status: error" in printed


def test_doctor_handler_reports_failures(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(lifecycle, "load_settings", lambda: cfg)
    report = {
        "ok": False,
        "node": {"ok": False, "version": None, "detail": "node não encontrado"},
        "npm": {"ok": True, "version": "10.8.0", "path": "npm"},
        "cli": {"ok": False, "detail": "playwright-cli não encontrado"},
        "browsers": {},
        "paths": {"install_dir": str(cfg.install_dir), "output_dir": str(cfg.output_dir)},
    }
    monkeypatch.setattr(env, "verify_environment", lambda settings, browsers=None: report)

    ok, data = lifecycle.doctor(None, {"browser": [], "verbose": True})
    assert ok is False
    assert data["truncated"] is False
    printed = capsys.readouterr().out
    assert "task: playwright:doctor" in printed
    assert "status: error" in printed
    assert "pendências: node, playwright-cli" in printed
    assert "FALTA Node.js" in printed
    assert "FALTA playwright-cli" in printed
    assert f"install_dir: {cfg.install_dir}" in printed


def test_version_handler_verbose(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(lifecycle, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: _resolution(tmp_path))
    monkeypatch.setattr(
        lifecycle, "run_process", lambda argv, **kwargs: ProcResult(0, "0.1.26\n", "")
    )
    monkeypatch.setattr(
        env, "node_info", lambda _settings: {"ok": True, "version": "20.11.0", "path": "node"}
    )
    monkeypatch.setattr(
        env, "npm_info", lambda _settings: {"ok": True, "version": "10.8.0", "path": "npm"}
    )

    ok, data = lifecycle.version(None, {"verbose": True})
    assert ok is True
    assert data["version"] == "0.1.26"
    printed = capsys.readouterr().out
    assert "summary: \"playwright-cli 0.1.26\"" in printed
    assert "origem: local" in printed
    assert "entry:" in printed
    assert "node: 20.11.0" in printed


def test_version_missing_cli(monkeypatch, capsys, tmp_path):
    cfg = _settings(tmp_path)
    monkeypatch.setattr(lifecycle, "load_settings", lambda: cfg)
    monkeypatch.setattr(env, "resolve_cli", lambda _settings: env.CliResolution(False, reason="ausente"))
    ok, data = lifecycle.version(None, {})
    assert ok is False
    assert data["exit_code"] == 127


def test_commands_and_help_command_delegate(monkeypatch):
    calls = []

    def fake_run(argv, *, task, command_name=None, settings=None):
        calls.append((argv, task, command_name))
        return True, {"ok": True}

    monkeypatch.setattr(runner, "run_playwright", fake_run)

    assert lifecycle.commands(None, {"command": "click"})[0] is True
    assert lifecycle.commands(None, {})[0] is True
    assert lifecycle.help_command(None, ["snapshot"])[0] is True
    ok, _data = lifecycle.help_command(None, [])
    assert ok is False
    assert calls[0] == (["--help", "click"], "playwright:commands", "click")
    assert calls[1] == (["--help"], "playwright:commands", "help")
    assert calls[2] == (["--help", "snapshot"], "playwright:help-command", "help")


def test_handlers_do_not_parse_args_by_contract():
    """Guardas extras: os handlers do pack não têm parser local."""
    root = Path(__file__).resolve().parents[1] / "packs" / "playwright"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "parse_args(" not in text
