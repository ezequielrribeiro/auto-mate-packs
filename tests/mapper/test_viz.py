"""graph:viz: export estático autocontido, sem servidor."""

import os

from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import links, skeleton, viz


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.php").write_text(
        "<?php\nfunction salvar() {\n"
        '  return "UPDATE tb_veiculos SET st=2";\n}\n',
        encoding="utf-8",
    )
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    assert links.handle(ctx, {}).success
    return ctx


def test_viz_export_writes_offline_html(tmp_path):
    ctx = _ctx(tmp_path)
    target = os.path.join(ctx.workspace, "site")

    result = viz.handle(ctx, {"export": target, "title": "Meu mapa"})

    assert result.success
    path = os.path.join(target, "index.html")
    assert os.path.isfile(path)
    html = open(path, encoding="utf-8").read()
    assert "Meu mapa" in html
    assert 'data-tab="context"' in html
    assert 'data-tab="code"' in html
    assert 'data-tab="outline"' in html
    assert "salvar" in html
    assert "tb_veiculos" in html
    assert "<script src=" not in html
    assert result.artifacts == [path]
