"""Fixture da fonte local usada nos testes do motor RAG."""

from __future__ import annotations

import pytest

from automate_pack_rag.core.sources import Source


@pytest.fixture
def source(tmp_path) -> Source:
    return Source(
        name="docs",
        purpose="teste",
        data=str(tmp_path / "data"),
        raw_prefix="docs",
    )
