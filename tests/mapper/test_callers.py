"""code:callers: BFS ``in`` sob demanda, sem arestas persistidas."""

import json

from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import jit, skeleton


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.php").write_text("<?php\nfunction alvo() {}\n", encoding="utf-8")
    (repo / "b.php").write_text(
        "<?php\nfunction chama() {\n  alvo();\n}\n", encoding="utf-8"
    )
    (repo / "c.php").write_text(
        "<?php\nfunction topo() {\n  chama();\n}\n", encoding="utf-8"
    )
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    return ctx, repo


def _fake_hits(monkeypatch, repo):
    calls = {
        "alvo": [(repo / "b.php", 3)],
        "chama": [(repo / "c.php", 3)],
    }

    def fake(ctx, name, max_results, profile):
        hits = [
            {"path": str(path), "line": line, "text": f"{name}();"}
            for path, line in calls.get(name, [])
        ]
        return hits[:max_results], len(hits)

    monkeypatch.setattr(jit, "rg_bin", lambda ctx: "rg")
    monkeypatch.setattr(jit, "_reference_hits", fake)


def test_callers_walk_depth_and_stop_at_limit(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)

    result = jit.handle_callers(ctx, {"name": "alvo", "depth": 2, "json": True})

    assert result.success
    payload = json.loads(result.details)
    assert payload["schema"] == "mapper.callers.v1"
    assert payload["confidence"] == "heuristic"
    assert [(item["symbol"], item["depth"]) for item in payload["callers"]] == [
        ("chama", 1),
        ("topo", 2),
    ]


def test_callers_depth_one_and_max_symbols(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)

    depth_one = json.loads(
        jit.handle_callers(ctx, {"name": "alvo", "depth": 1, "json": True}).details
    )
    limited = json.loads(
        jit.handle_callers(
            ctx, {"name": "alvo", "depth": 2, "max_symbols": 1, "json": True}
        ).details
    )

    assert [item["symbol"] for item in depth_one["callers"]] == ["chama"]
    assert len(limited["callers"]) == 1
    assert limited["truncated"] is True


def test_callers_requires_name(tmp_path, monkeypatch):
    ctx, repo = _ctx(tmp_path)
    _fake_hits(monkeypatch, repo)

    result = jit.handle_callers(ctx, {})

    assert result.success is False
    assert "obrigatório" in result.summary
