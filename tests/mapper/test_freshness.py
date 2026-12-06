"""Frescor por arquivo (F3a) e refresh opt-in (F3b)."""

import json
import os
import subprocess

from automate_pack_mapper import briefing, manifest, refresh
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import brief, knowledge, skeleton


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "Teste")
    (repo / "a.php").write_text("<?php\nfunction a() { return 1; }\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    return ctx, repo


def _edit(repo, value):
    (repo / "a.php").write_text(
        f"<?php\nfunction a() {{ return {value}000; }}\n", encoding="utf-8"
    )


def test_verify_path_and_brief_mark_stale_without_skeleton(tmp_path):
    ctx, repo = _ctx(tmp_path)
    _edit(repo, 2)

    per_file = knowledge.handle(ctx, {"path": "a.php"})
    packet = briefing.build(ctx, {"path": "a.php"})

    assert per_file.success is False
    assert per_file.exit_code == 2
    assert "a.php" in per_file.details
    assert packet["read_first"][0]["stale"] is True
    assert "[stale]" in briefing.render(packet)


def test_skeleton_check_detects_divergence_and_recovers(tmp_path):
    ctx, repo = _ctx(tmp_path)
    _edit(repo, 3)

    diverged = skeleton.handle(ctx, {"check": True})
    assert diverged.success is False
    assert diverged.status == "stale"
    assert "a.php" in diverged.details

    assert skeleton.handle(ctx, {}).success
    assert skeleton.handle(ctx, {"check": True}).success


def test_brief_refresh_reindexes_and_clears_stale(tmp_path):
    ctx, repo = _ctx(tmp_path)
    _edit(repo, 4)

    result = brief.handle(ctx, {"path": "a.php", "refresh": True, "json": True})

    assert result.success
    packet = json.loads(result.details.split("\n\n[redact:")[0])
    assert "stale" not in packet["read_first"][0]
    assert manifest.file_status(ctx, "a.php")["status"] == "fresh"


def test_no_refresh_env_disables_opt_in(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _edit(repo, 5)
    monkeypatch.setenv("MAPPER_NO_REFRESH", "1")

    packet = briefing.build(ctx, {"path": "a.php", "refresh": True})

    assert refresh.maybe(ctx, {"refresh": True}) is None
    # ``refresh`` é do handler; o build puro não reindexa, então segue stale.
    assert packet["read_first"][0]["stale"] is True
    assert os.path.isfile(
        os.path.join(ctx.workspace, "knowledge", "skeleton", "project.json")
    )
