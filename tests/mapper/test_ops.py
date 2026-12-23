"""Testes das operações de ciclo de vida do plugin (ops/config_template)."""

from pathlib import Path

from automate_pack_mapper import config_template, ops
from automate_pack_mapper.core.runner import ProcessResult
from automate_pack_mapper.core.task_types import TaskResult


def test_config_template_renders_plugin_root(tmp_path):
    root = tmp_path / "mapper"
    root.mkdir()
    (root / "mapper.example.json").write_text(
        '{"workspace": "{{PLUGIN_ROOT}}/workspace"}\n', encoding="utf-8"
    )

    rendered = config_template.render(root)

    assert "{{PLUGIN_ROOT}}" not in rendered
    assert root.as_posix() in rendered


def test_write_default_config_keeps_existing_unless_forced(tmp_path):
    import json

    root = tmp_path / "mapper"
    root.mkdir()
    (root / "mapper.example.json").write_text(
        '{"workspace": "{{PLUGIN_ROOT}}/workspace"}\n', encoding="utf-8"
    )
    base = tmp_path / "automate.json"
    base.write_text("{}\n", encoding="utf-8")

    target = config_template.write_default_config(root, target_config=base)
    assert target == base
    data = json.loads(base.read_text(encoding="utf-8"))
    assert data["mapper"]["workspace"].endswith("/workspace")

    data["mapper"]["workspace"] = "/manual"
    base.write_text(json.dumps(data), encoding="utf-8")
    config_template.write_default_config(root, target_config=base)
    assert json.loads(base.read_text(encoding="utf-8"))["mapper"]["workspace"] == "/manual"

    config_template.write_default_config(root, target_config=base, force=True)
    assert json.loads(base.read_text(encoding="utf-8"))["mapper"][
        "workspace"
    ].endswith("/workspace")


def test_write_config_script_runs_in_installed_layout_without_pythonpath(tmp_path):
    import json
    import os
    import shutil
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[2]
    source = repo / "packs" / "mapper" / "src" / "automate_pack_mapper"
    installed = tmp_path / "packs" / "mapper" / "automate_pack_mapper"
    shutil.copytree(source, installed)
    script = installed / "scripts" / "write_config.py"

    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MAPPER_CONFIG", "AUTOMATE_CONFIG", "PYTHONPATH"}
    }
    env["PYTHONPATH"] = str(repo.parent / "auto-mate" / "src")
    env["AUTOMATE_HOME"] = str(tmp_path / "home")

    # -S ignora site-packages/.pth: imita o Python do CLI sem o pacote no path.
    result = subprocess.run(
        [sys.executable, "-S", str(script)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    local = tmp_path / "home" / "automate.local.json"
    data = json.loads(local.read_text(encoding="utf-8"))
    assert data["mapper"]["workspace"].endswith("/workspace/mapper")


def test_resolve_config_uses_env(tmp_path, monkeypatch):
    config = tmp_path / "custom.yaml"
    config.write_text("workspace: ws\n", encoding="utf-8")
    monkeypatch.setenv("MAPPER_CONFIG", str(config))

    assert ops.resolve_config() == str(config)


def test_install_calls_plugin_installer(tmp_path, monkeypatch):
    plugin = tmp_path / "mapper"
    plugin.mkdir()
    (plugin / "install.ps1").write_text("# fake\n", encoding="utf-8")

    calls = {}

    def fake_run(cmd, cwd=None, timeout=60, shell=False, env=None, stream=None):
        calls["cmd"] = cmd
        calls["cwd"] = cwd
        calls["stream"] = stream
        return ProcessResult(0, "ok", "")

    written = {}

    def fake_write(root, force=False, target_config=None, workspace=None):
        written["force"] = force
        written["workspace"] = workspace
        return Path(root) / "workspace" / "mapper.yaml"

    monkeypatch.setattr(ops, "PLUGIN_ROOT", plugin)
    monkeypatch.setattr(ops, "run_process", fake_run)
    monkeypatch.setattr(ops, "write_default_config", fake_write)
    # Isola do overlay local da máquina (que pode declarar mapper.projects).
    monkeypatch.setattr(
        ops, "resolve_config", lambda *a, **k: str(tmp_path / "sem-config.json")
    )

    result = ops.install(force=True)

    assert result.success is True
    assert calls["cmd"][:2] == ["powershell", "-NoProfile"]
    assert "-ForceConfig" in calls["cmd"]
    assert "-WithRag" not in calls["cmd"]
    assert written["force"] is True


def test_install_passes_python_override_and_stream(tmp_path, monkeypatch):
    plugin = tmp_path / "mapper"
    plugin.mkdir()
    (plugin / "install.ps1").write_text("# fake\n", encoding="utf-8")

    calls = {}

    def fake_run(cmd, cwd=None, timeout=60, shell=False, env=None, stream=None):
        calls["cmd"] = cmd
        calls["stream"] = stream
        return ProcessResult(0, "ok", "")

    monkeypatch.setattr(ops, "PLUGIN_ROOT", plugin)
    monkeypatch.setattr(ops, "run_process", fake_run)
    monkeypatch.setattr(
        ops,
        "write_default_config",
        lambda root, force=False, **kwargs: Path(root) / "workspace" / "mapper.yaml",
    )
    monkeypatch.setattr(
        ops, "resolve_config", lambda *a, **k: str(tmp_path / "sem-config.json")
    )

    result = ops.install(python_exe=r"C:\Python314\python.exe")

    assert result.success is True
    assert "-PythonExe" in calls["cmd"]
    assert r"C:\Python314\python.exe" in calls["cmd"]
    assert callable(calls["stream"])


def test_install_reports_missing_installer(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "PLUGIN_ROOT", tmp_path)

    result = ops.install()

    assert result.success is False
    assert "instalador não encontrado" in result.summary


def test_prepare_indexes_skeleton_before_links(monkeypatch):
    tasks = []

    monkeypatch.setattr(ops, "ensure_config", lambda *args, **kwargs: "cfg")
    monkeypatch.setattr(ops, "_set_db_env", lambda *args, **kwargs: None)

    def fake_task(config, task, params=None, project=None):
        tasks.append(task)
        return TaskResult(True, f"{task} ok")

    monkeypatch.setattr(ops, "_run_task", fake_task)

    result = ops.prepare()

    assert result.success is True
    assert tasks == ["db:snapshot", "code:skeleton", "db:links"]


def test_prepare_continues_when_database_snapshot_is_unavailable(monkeypatch):
    tasks = []

    monkeypatch.setattr(ops, "ensure_config", lambda *args, **kwargs: "cfg")
    monkeypatch.setattr(ops, "_set_db_env", lambda *args, **kwargs: None)
    monkeypatch.setattr(ops, "Progress", lambda *a, **k: _SilentProgress())

    def fake_task(config, task, params=None, project=None):
        tasks.append(task)
        if task == "db:snapshot":
            return TaskResult(False, "docker indisponível e dump ausente", exit_code=2)
        return TaskResult(True, f"{task} ok")

    monkeypatch.setattr(ops, "_run_task", fake_task)

    result = ops.prepare()

    assert result.success is True
    assert tasks == ["db:snapshot", "code:skeleton", "db:links"]
    assert "aviso" in result.summary
    assert "db:snapshot: ignorado" in result.details


def test_prepare_still_fails_when_skeleton_fails(monkeypatch):
    tasks = []

    monkeypatch.setattr(ops, "ensure_config", lambda *args, **kwargs: "cfg")
    monkeypatch.setattr(ops, "_set_db_env", lambda *args, **kwargs: None)
    monkeypatch.setattr(ops, "Progress", lambda *a, **k: _SilentProgress())

    def fake_task(config, task, params=None, project=None):
        tasks.append(task)
        if task == "code:skeleton":
            return TaskResult(False, "sem permissão", exit_code=2)
        return TaskResult(True, f"{task} ok")

    monkeypatch.setattr(ops, "_run_task", fake_task)

    result = ops.prepare()

    assert result.success is False
    assert "interrompida em code:skeleton" in result.summary
    assert tasks == ["db:snapshot", "code:skeleton"]


class _SilentProgress:
    def __init__(self, *args, **kwargs):
        pass

    def start(self, *args, **kwargs):
        pass

    def log(self, *args, **kwargs):
        pass

    def finish(self, *args, **kwargs):
        pass


def test_config_info_includes_profile_and_skeleton(tmp_path, monkeypatch):
    import json

    plugin = tmp_path / "mapper"
    workspace = plugin / "workspace"
    workspace.mkdir(parents=True)
    config = workspace / "mapper.yaml"
    config.write_text(
        f"workspace: {workspace.as_posix()}\n"
        "legacy:\n"
        "  stack: java-oracle\n"
        f"  repo_path: {(tmp_path / 'repo').as_posix()}\n"
        "tools:\n"
        "  python: python\n",
        encoding="utf-8",
    )
    skeleton = workspace / "knowledge" / "skeleton"
    skeleton.mkdir(parents=True)
    (skeleton / "project.json").write_text(
        json.dumps({"files": 3, "symbols": 7, "stack": "java-oracle"}),
        encoding="utf-8",
    )

    monkeypatch.setattr(ops, "PLUGIN_ROOT", plugin)
    # Isola do overlay local da máquina (automate.local.json pode ter mapper).
    monkeypatch.setattr(ops, "resolve_config", lambda *args, **kwargs: str(config))

    info = ops.config_info()

    assert info["stack"] == "java-oracle"
    assert info["db_dialect"] == "oracle"
    assert info["encoding"] == "utf-8"
    assert ".java" in info["extensions"]
    assert info["skeleton"] == "3 arquivo(s), 7 símbolo(s)"
    assert info["skeleton_stack"] == "java-oracle"
    assert info["project"] == "default"
    assert "seção plana" in info["projects"]
    assert "capabilities" not in info


def test_projects_lists_the_declared_ones(tmp_path, monkeypatch):
    import json

    path = tmp_path / "cfg.json"
    path.write_text(
        json.dumps(
            {
                "mapper": {
                    "workspace": "ws",
                    "default": "cli",
                    "projects": {
                        "cli": {"legacy": {"repo_path": "repo-cli", "stack": "python"}}
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    result = ops.projects(str(path))

    assert result.success is True
    assert "1 projeto(s)" in result.summary
    assert "* cli: repo-cli" in result.details
    assert "workspace:" in result.details


def test_projects_rejects_config_outside_allowed_roots(tmp_path):
    import json

    path = tmp_path / "fora.json"
    path.write_text(
        json.dumps({"mapper": {"projects": {"cli": {}}}}), encoding="utf-8"
    )

    result = ops.projects(str(path))

    assert result.success is False
    assert result.status == "denied"
    assert "fora das raízes permitidas" in result.summary


def test_write_config_preserves_declared_projects(tmp_path, monkeypatch):
    import json

    base = tmp_path / "automate.json"
    base.write_text(
        json.dumps({"mapper": {"workspace": "ws", "projects": {"cli": {}}}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(base))
    monkeypatch.setattr(ops, "resolve_config", lambda *a, **k: str(base))

    target, note = ops._write_config(project="cli")

    assert target == str(base)
    assert "preservada" in note
    assert json.loads(base.read_text(encoding="utf-8"))["mapper"]["projects"] == {
        "cli": {}
    }


def test_fixture_lifecycle_is_not_in_ops():
    assert not hasattr(ops, "start")
    assert not hasattr(ops, "stop")


def test_real_template_workspace_is_outside_the_plugin():
    data = config_template.render_dict()

    assert data["workspace"] == config_template.STATE_WORKSPACE.as_posix()
    assert not data["workspace"].startswith(config_template.PLUGIN_ROOT.as_posix())
    assert data["tools"]["python"].endswith("python.exe") or data["tools"]["python"].endswith("/python")


def test_write_config_force_preserves_projects(tmp_path, monkeypatch):
    import json

    base = tmp_path / "automate.json"
    base.write_text(json.dumps({"mapper": {"workspace": "old"}}), encoding="utf-8")
    overlay = base.with_name("automate.local.json")
    overlay.write_text(
        json.dumps({"mapper": {"projects": {"cli": {}}}}), encoding="utf-8"
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(base))
    monkeypatch.setattr(ops, "resolve_config", lambda *a, **k: str(base))

    _target, note = ops._write_config(force=True, project="cli")

    data = json.loads(overlay.read_text(encoding="utf-8"))["mapper"]
    assert data["projects"] == {"cli": {}}
    assert data["workspace"] == config_template.STATE_WORKSPACE.as_posix()
    assert "preservado" in note


def _fake_installer(monkeypatch, tmp_path):
    """install.ps1 falso + escrita de config registrada em ``written``."""
    import json

    plugin = tmp_path / "mapper"
    plugin.mkdir()
    (plugin / "install.ps1").write_text("# fake\n", encoding="utf-8")
    base = tmp_path / "automate.json"
    base.write_text("{}\n", encoding="utf-8")
    written = {}

    def fake_run(cmd, cwd=None, timeout=60, shell=False, env=None, stream=None):
        return ProcessResult(0, "ok", "")

    def fake_write(root, force=False, target_config=None, workspace=None):
        written["force"] = force
        written["target"] = target_config
        written["workspace"] = workspace
        return base

    from automate_pack_mapper.core import config as config_mod

    def fake_section(values, path=None, force=False):
        written["values"] = values
        written["path"] = path
        written["section_force"] = force
        return str(path or base)

    monkeypatch.setattr(ops, "PLUGIN_ROOT", plugin)
    monkeypatch.setattr(ops, "run_process", fake_run)
    monkeypatch.setattr(ops, "write_default_config", fake_write)
    monkeypatch.setattr(config_mod, "write_section", fake_section)
    return written


def test_install_flags_write_overrides(tmp_path, monkeypatch):
    import os

    written = _fake_installer(monkeypatch, tmp_path)

    result = ops.install(
        repo="C:/projetos/exemplo",
        stack="dotnet-sqlserver",
        workspace="C:/mapper-ws",
        encoding="cp1252",
        db_name="locadora",
        schema_dump="C:/dumps/schema.sql",
        project="demo",
    )

    assert result.success is True
    override = written["values"]["projects"]["demo"]
    assert override["legacy"]["repo_path"] == os.path.abspath("C:/projetos/exemplo")
    assert override["legacy"]["schema_dump"] == os.path.abspath("C:/dumps/schema.sql")
    assert override["legacy"]["stack"] == "dotnet-sqlserver"
    assert override["legacy"]["encoding"] == "cp1252"
    assert override["legacy"]["db_name"] == "locadora"
    assert override["workspace"] == os.path.abspath("C:/mapper-ws")
    # Com ``--project`` o workspace explícito vai no bloco do projeto, não no base.
    assert written["workspace"] is None
    assert written["section_force"] is True


def test_install_without_flags_keeps_the_section(tmp_path, monkeypatch):
    written = _fake_installer(monkeypatch, tmp_path)

    result = ops.install()

    assert result.success is True
    assert "values" not in written


def test_install_check_only_does_not_write(tmp_path, monkeypatch):
    written = _fake_installer(monkeypatch, tmp_path)

    result = ops.install(check_only=True, repo="C:/projetos/exemplo")

    assert result.success is True
    assert written == {}


def test_write_config_flags_apply_overrides_and_preserve_projects(
    tmp_path, monkeypatch
):
    import json
    import os

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AUTOMATE_HOME", str(home))
    monkeypatch.delenv("AUTOMATE_CONFIG", raising=False)
    (home / "automate.json").write_text("{}\n", encoding="utf-8")
    overlay = home / "automate.local.json"
    overlay.write_text(
        json.dumps({"mapper": {"projects": {"keep": {"legacy": {"stack": "python"}}}}}),
        encoding="utf-8",
    )

    target, note = ops._write_config(
        overrides={
            "legacy": {"repo_path": os.path.abspath("C:/projetos/exemplo")},
            "workspace": os.path.abspath("C:/mapper-ws"),
        },
        workspace_abs=os.path.abspath("C:/mapper-ws"),
    )

    assert target == str(overlay)
    data = json.loads(overlay.read_text(encoding="utf-8"))["mapper"]
    assert data["projects"] == {"keep": {"legacy": {"stack": "python"}}}
    assert data["legacy"]["repo_path"] == os.path.abspath("C:/projetos/exemplo")
    assert data["workspace"] == os.path.abspath("C:/mapper-ws")
    assert "preservado" in note
