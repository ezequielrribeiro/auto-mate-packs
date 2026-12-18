"""Testes do índice híbrido e da validação de persistência."""

from __future__ import annotations

import json

from automate_pack_rag.core.models import (
    ChunkMetadata,
    DocType,
    DocumentChunk,
    FileFormat,
)
from automate_pack_rag.core.vector_store import HybridVectorStore


def _chunk(text: str, doc_type: str = "user", source: str = "a.md", index: int = 0):
    metadata = ChunkMetadata(
        source=source,
        filename=source.rsplit("/", 1)[-1],
        doc_type=DocType(doc_type),
        format=FileFormat.MARKDOWN,
        chunk_index=index,
    )
    return DocumentChunk(
        chunk_id=DocumentChunk.generate_id(source, index),
        page_content=text,
        metadata=metadata,
    )


def test_add_search_and_filter_before_top_k(tmp_path, fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents(
        [
            _chunk("manual de login passo a passo", "user", "manual.md"),
            _chunk("codigo php bug no checkout", "tech", "app.php"),
            _chunk("ticket login bug resolvido", "support", "ticket.md"),
        ]
    )

    results = store.hybrid_search("login", top_k=2)
    assert results

    filtered = store.hybrid_search(
        "login php", top_k=5, filter_metadata={"doc_type": ["user"]}
    )
    assert [item.metadata.doc_type for item in filtered] == [DocType.USER]

    tech_hits = store.hybrid_search(
        "login", top_k=5, filter_metadata={"doc_type": ["tech"]}
    )
    assert [item.metadata.doc_type for item in tech_hits] == [DocType.TECH]


def test_filter_without_eligible_returns_empty(fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents([_chunk("manual", "user")])
    assert (
        store.hybrid_search(
            "manual", top_k=5, filter_metadata={"doc_type": ["support"]}
        )
        == []
    )


def test_save_load_and_validate(tmp_path, fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents([_chunk("manual de login", "user")])
    db = tmp_path / "db"
    store.save(str(db))

    metadata = json.loads((db / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["num_chunks"] == 1
    assert metadata["schema"] == 2
    assert metadata["model"] == "BAAI/bge-m3"
    assert metadata["dim"] == fake_embedder.dim

    assert HybridVectorStore.validate(str(db))
    assert not HybridVectorStore.validate(str(db), "outro-modelo")

    loaded = HybridVectorStore(embedder=fake_embedder)
    assert loaded.load(str(db)) is True
    assert loaded.hybrid_search("login")


def test_corrupt_chunks_json_invalidates_index(tmp_path, fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents([_chunk("manual", "user")])
    db = tmp_path / "db"
    store.save(str(db))
    assert (db / "chunks.json").is_file()
    assert not (db / "chunks.pkl").exists()
    (db / "chunks.json").write_bytes(b"lixo")

    assert HybridVectorStore.validate(str(db)) is False
    assert not HybridVectorStore(embedder=fake_embedder).load(str(db))
    assert HybridVectorStore.validate(str(tmp_path / "ausente")) is False


def test_legacy_pickle_file_is_not_deserialized(tmp_path, fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents([_chunk("manual", "user")])
    db = tmp_path / "db"
    store.save(str(db))
    (db / "chunks.json").unlink()
    (db / "chunks.pkl").write_bytes(b"lixo")

    assert HybridVectorStore.validate(str(db)) is False
    assert not HybridVectorStore(embedder=fake_embedder).load(str(db))


def test_model_and_dim_mismatch_invalidate_index(tmp_path, fake_embedder):
    store = HybridVectorStore(embedding_model_name="modelo-a", embedder=fake_embedder)
    store.add_documents([_chunk("manual", "user")])
    db = tmp_path / "db"
    store.save(str(db))

    other = HybridVectorStore(embedding_model_name="modelo-b", embedder=fake_embedder)
    assert not other.load(str(db))
    assert not HybridVectorStore.validate(str(db), "modelo-b")

    metadata = json.loads((db / "metadata.json").read_text(encoding="utf-8"))
    metadata["dim"] = 99
    (db / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    assert HybridVectorStore.validate(str(db)) is False


def test_remove_sources_and_clear(tmp_path, fake_embedder):
    store = HybridVectorStore(embedder=fake_embedder)
    store.add_documents(
        [
            _chunk("a", "user", "a.md"),
            _chunk("b", "tech", "b.py"),
        ]
    )
    assert store.remove_sources({"a.md"}) == 1
    assert [item.metadata.source for item in store.chunks] == ["b.py"]

    store.clear()
    assert store.chunks == []
    assert store.embeddings is None
    assert store.bm25 is None
    assert store.hybrid_search("x") == []
