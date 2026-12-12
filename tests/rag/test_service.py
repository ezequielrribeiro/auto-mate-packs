"""Testes do serviço de busca e do cache por fonte."""

from __future__ import annotations

import os

import pytest

from automate_pack_rag.core import embedding, index, service
from automate_pack_rag.core.service import IndexNotLoadedError, get_service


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


def _manual(source, text="Como alterar a senha no perfil.") -> str:
    path = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals", "manual.md"
    )
    _write(path, f"# Manual\n\n{text}\n")
    return path


def test_health_does_not_load_model(source, monkeypatch):
    _manual(source)
    index.ingest(source)
    svc = get_service(source)

    monkeypatch.setattr(
        embedding,
        "build_embedder",
        lambda source: (_ for _ in ()).throw(AssertionError("não deve carregar")),
    )
    health = svc.health()
    assert health["status"] == "ok"
    assert health["service"] == "rag"
    assert health["num_chunks"] >= 1
    assert health["vector_index_loaded"] is True


def test_missing_index_is_actionable(source):
    svc = get_service(source)
    with pytest.raises(IndexNotLoadedError, match="ingest"):
        svc.search("senha")


def test_search_filters_and_payload(source):
    _manual(source)
    _write(
        os.path.join(source.raw_dir, "tech", source.prefix, "wiki", "login.md"),
        "# Login\n\nO fluxo de login usa autenticação.\n",
    )
    index.ingest(source)
    svc = get_service(source)

    result = svc.search("login", top_k=5)
    assert result["count"] >= 1
    assert result["results"][0]["metadata"]["doc_type"] in ("user", "tech")

    explicit = svc.search("login", doc_type="user")
    assert explicit["doc_type_used"] == "user"
    assert all(
        item["metadata"]["doc_type"] == "user"
        for item in explicit["results"]
    )

    auto = svc.search("bug no php", doc_type="auto")
    assert auto["doc_type_used"] in ("tech", "support")
    assert auto["routed_to"] == ["tech", "support"]


def test_reload_after_ingest(source):
    _manual(source, "conteudo antigo sobre perfil")
    index.ingest(source)
    svc = get_service(source)
    assert svc.search("antigo")["count"] >= 1

    _manual(source, "conteudo novo sobre redefinicao")
    index.ingest(source)
    assert svc.search("redefinicao")["count"] >= 1


def test_clear_services(source):
    _manual(source)
    index.ingest(source)
    first = get_service(source)
    assert get_service(source) is first
    service.clear_services(source.name)
    assert get_service(source) is not first
