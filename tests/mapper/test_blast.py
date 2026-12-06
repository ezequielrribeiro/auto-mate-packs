"""code:blast e o gold separado de blast."""

import json
import subprocess

from automate_pack_mapper import evals
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import blast, jit, skeleton


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "Teste")
    (repo / "a.php").write_text("<?php\nfunction alvo() { return 1; }\n", encoding="utf-8")
    (repo / "b.php").write_text(
        "<?php\nfunction chama() {\n  alvo();\n}\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "a.php").write_text("<?php\nfunction alvo() { return 2; }\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "muda alvo")
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    return ctx, repo


def _fake_hits(monkeypatch, repo):
    def fake(ctx, name, max_results, profile):
        if name == "alvo":
            return [{"path": str(repo / "b.php"), "line": 3, "text": "alvo();"}], 1
        return [], 0

    monkeypatch.setattr(jit, "rg_bin", lambda ctx: "rg")
    monkeypatch.setattr(jit, "_reference_hits", fake)


def test_blast_lists_changed_symbols_and_callers(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)

    result = blast.handle(
        ctx, {"base": "HEAD~1", "depth": 1, "json": True, "max_symbols": 20}
    )

    assert result.success
    payload = json.loads(result.details)
    assert payload["schema"] == "mapper.blast.v1"
    assert payload["confidence"] == "heuristic"
    assert [item["path"] for item in payload["changed_files"]] == ["a.php"]
    assert [item["name"] for item in payload["symbols"]] == ["alvo"]
    assert [item["symbol"] for item in payload["callers"]] == ["chama"]
    assert "b.php" in [item["path"] for item in payload["files"]]


def test_blast_markdown_is_stable(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)

    result = blast.handle(ctx, {"base": "HEAD~1", "format": "markdown"})

    assert result.success
    assert "### Blast radius" in result.details
    assert "#### Arquivos" in result.details
    assert "#### Chamadores" in result.details


def test_blast_outside_git_is_clean_error(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )

    result = blast.handle(ctx, {})

    assert result.success is False
    assert result.status == "unavailable"
    assert "git" in result.summary


def test_blast_gold_recall(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)
    gold = [{"id": "local", "base": "HEAD~1", "expected": ["b.php"]}]

    data = evals.evaluate_blast(ctx, gold=gold, depth=1)

    assert data["schema"] == "mapper.evals.blast.v1"
    assert data["aggregate"]["tasks"] == 1
    assert data["aggregate"]["recall_at_5"] == 1.0
    assert data["aggregate"]["baseline_recall_at_5"] == 0.0
