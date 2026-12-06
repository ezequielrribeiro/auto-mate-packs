"""Métricas opt-in (metrics.enabled) com redaction."""

import json
import os

from automate_pack_mapper import metrics
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import links, recall, skeleton


def _ctx(tmp_path, enabled):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.php").write_text(
        "<?php\nfunction salvar() {\n"
        '  return "UPDATE tb_veiculos SET st=2";\n}\n',
        encoding="utf-8",
    )
    ctx = TaskContext(
        config={
            "legacy": {"repo_path": str(repo)},
            "metrics": {"enabled": enabled},
        },
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    assert links.handle(ctx, {}).success
    return ctx


def test_metrics_disabled_writes_nothing(tmp_path):
    ctx = _ctx(tmp_path, False)

    assert metrics.record(ctx, "code:recall", {"query": "x"}) is None
    assert not os.path.isdir(os.path.join(ctx.workspace, "runs", "metrics"))


def test_metrics_enabled_records_recall(tmp_path):
    ctx = _ctx(tmp_path, True)

    result = recall.handle(ctx, {"query": "salvar", "json": True})

    assert result.success
    folder = os.path.join(ctx.workspace, "runs", "metrics")
    files = os.listdir(folder)
    assert len(files) == 1
    line = open(os.path.join(folder, files[0]), encoding="utf-8").read().strip()
    payload = json.loads(line)
    assert payload["schema"] == "mapper.metrics.v1"
    assert payload["task"] == "code:recall"
    assert payload["matched"] is True
