"""Prova ponta a ponta do motor documental sem rede nem torch."""

from __future__ import annotations

import os

import pytest

from automate_pack_rag.core import embedding, index, search, service
from automate_pack_rag.core.sources import RagConfigError


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture(autouse=True)
def _fake_embedder(monkeypatch, fake_embedder):
    monkeypatch.setattr(
        embedding, "build_embedder", lambda source: fake_embedder
    )
    service.clear_services()


def test_ingest_search_and_reset(source):
    manual = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals", "guia.md"
    )
    _write(manual, "# Guia\n\nComo alterar a senha no perfil.\n")

    full = index.ingest(source)
    assert full.mode == "full"
    assert full.chunks >= 1

    payload = search.search(source, "alterar a senha", doc_type="user")
    assert payload["count"] >= 1
    assert payload["results"][0]["metadata"]["doc_type"] == "user"
    assert payload["results"][0]["metadata"]["format"] == "markdown"
    assert "senha" in payload["results"][0]["page_content"]

    index.reset(source)
    service.clear_services()
    with pytest.raises(RagConfigError, match="ingest"):
        search.search(source, "senha")
