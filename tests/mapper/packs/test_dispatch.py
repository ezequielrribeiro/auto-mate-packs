"""Dispatch por dono: carrega o pack da tarefa sob demanda."""

import pytest

from automate_pack_mapper.core import catalog
from automate_pack_mapper.core.task_types import TaskContext


def _ctx(tmp_path):
    return TaskContext(
        config={"legacy": {"repo_path": str(tmp_path / "repo")}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )


def test_dispatch_loads_catalog_on_demand(tmp_path):
    result = catalog.dispatch("prompt", _ctx(tmp_path), {})

    assert result.success
    assert "catálogo" in result.summary.lower()


def test_dispatch_rejects_unknown_task(tmp_path):
    with pytest.raises(KeyError, match="inexistente"):
        catalog.dispatch("inexistente", _ctx(tmp_path), {})
