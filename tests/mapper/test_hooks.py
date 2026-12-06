"""Hooks: default sem notas e migração de config antiga (R0.7)."""

from automate_pack_mapper import hooks


def _config(tmp_path, tasks=None):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    config = {
        "workspace": str(tmp_path / "ws"),
        "legacy": {"repo_path": str(repo)},
    }
    if tasks is not None:
        config["hooks"] = {"tasks": tasks}
    return config


def test_default_hook_tasks_only_skeleton(tmp_path):
    tasks, _log, _repo = hooks._settings(_config(tmp_path))

    assert tasks == ["code:skeleton"]


def test_old_config_drops_notes_stale(tmp_path):
    tasks, _log, _repo = hooks._settings(_config(tmp_path, ["code:skeleton", "notes:stale"]))

    assert tasks == ["code:skeleton"]


def test_only_notes_falls_back_to_skeleton(tmp_path):
    tasks, _log, _repo = hooks._settings(_config(tmp_path, ["notes:stale"]))

    assert tasks == ["code:skeleton"]


def test_hook_script_passes_the_project(tmp_path):
    script = hooks._build_script(
        ["code:skeleton"],
        "python",
        "automate.py",
        "cfg.json",
        "log.txt",
        project="cli",
    )

    assert 'PROJECT="cli"' in script
    assert '--project "$PROJECT"' in script


def test_hook_script_without_projects_stays_flat():
    script = hooks._build_script(
        ["code:skeleton"], "python", "automate.py", "cfg.json", "log.txt"
    )

    assert "PROJECT" not in script
    assert "--project" not in script


def test_hook_script_exports_env_and_disables_clipboard():
    script = hooks._build_script(
        ["code:skeleton"],
        r"C:\runtime\python.exe",
        "automate",
        r"C:\state\automate.json",
        r"C:\ws\runs\hooks.log",
        project="cli",
        src_root=r"C:\portable\src",
        packs_root=r"C:\portable\packs",
    )

    assert 'export PYTHONPATH="C:/portable/src"' in script
    assert 'export AUTOMATE_PACKS="C:/portable/packs"' in script
    assert "AUTOMATE_NO_CLIPBOARD=1" in script
    assert "--no-clipboard" in script
    assert 'PYTHON="C:/runtime/python.exe"' in script
