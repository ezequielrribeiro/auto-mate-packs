"""Segurança do mapper: raízes permitidas e symlinks."""

import os

import pytest

from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.core.util import ensure_allowed


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    return repo, ctx


def test_ensure_allowed_aceita_arquivo_do_repo(tmp_path):
    repo, ctx = _ctx(tmp_path)
    (repo / "a.txt").write_text("ok", encoding="utf-8")

    assert ensure_allowed(ctx, "a.txt") == os.path.realpath(repo / "a.txt")


def test_ensure_allowed_bloqueia_symlink_para_fora(tmp_path):
    repo, ctx = _ctx(tmp_path)
    outside = tmp_path / "fora.txt"
    outside.write_text("segredo", encoding="utf-8")
    link = repo / "link.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível neste ambiente")

    with pytest.raises(PermissionError):
        ensure_allowed(ctx, "link.txt")


def test_is_within_nao_escapa_por_prefixo(tmp_path):
    from automate_pack_mapper.core.util import is_within

    root = tmp_path / "repo"
    root.mkdir()
    sibling = tmp_path / "repo-outro" / "x.txt"
    assert is_within(str(sibling), [str(root)]) is False
    assert is_within(str(root / "ok.txt"), [str(root)]) is True
