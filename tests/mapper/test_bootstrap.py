"""Dependências explícitas: ``ensure_deps`` não altera o ``sys.path`` (F5b)."""

import sys

from automate_pack_mapper.core import bootstrap


def test_ensure_deps_does_not_mutate_sys_path():
    before = list(sys.path)

    assert bootstrap.ensure_deps(["modulo_que_nao_existe_xyz"]) is False

    assert sys.path == before


def test_ensure_deps_true_for_installed_dependency():
    assert bootstrap.ensure_deps(["yaml"]) is True


def test_hint_points_to_the_requirements_file():
    text = bootstrap.hint(["foo"])

    assert "requirements.txt" in text
    assert "foo" in text
    assert "uv pip install" in text
