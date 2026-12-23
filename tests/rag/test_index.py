"""Testes da ingestão local, incremental, lock e reset."""

from __future__ import annotations

import os
import time
from dataclasses import replace

import pytest

from automate_pack_rag.core import embedding, index
from automate_pack_rag.core.lock import index_lock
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


def _manual(source) -> str:
    path = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals", "manual.md"
    )
    _write(path, "# Manual\n\nComo alterar a senha no perfil.\n")
    return path


def test_full_incremental_noop_remove_and_status(source):
    path = _manual(source)

    full = index.ingest(source)
    assert full.mode == "full"
    assert full.files == 1
    assert full.chunks >= 1
    assert source.has_index
    assert source.index_metadata()["model"] == source.embedding_model

    noop = index.ingest(source)
    assert noop.mode == "noop"
    assert noop.chunks == full.chunks

    _write(path, "# Manual\n\nComo redefinir a senha no perfil.\n")
    incremental = index.ingest(source)
    assert incremental.mode == "incremental"
    assert incremental.changed == 1
    assert incremental.removed == 0

    os.remove(path)
    removed = index.ingest(source)
    assert removed.mode == "incremental"
    assert removed.removed == 1
    assert removed.chunks == 0

    status = index.status(source)
    assert status["has_index"] is True
    assert status["num_chunks"] == 0
    assert status["vector_db_dir"] == source.vector_db_dir


def test_failed_file_is_not_marked_indexed_and_is_retried(source, monkeypatch):
    from automate_pack_rag.core import pipeline
    from automate_pack_rag.core.incremental import load_manifest

    good = _manual(source)
    bad = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals", "bad.md"
    )
    _write(bad, "# Bad\n\nPrimeira tentativa falha.\n")
    original = pipeline.chunk_file
    calls = {"bad": 0}

    def flaky(file_path, *args, **kwargs):
        if os.path.abspath(file_path) == os.path.abspath(bad):
            calls["bad"] += 1
            if calls["bad"] == 1:
                raise RuntimeError("pdf corrompido")
        return original(file_path, *args, **kwargs)

    monkeypatch.setattr(pipeline, "chunk_file", flaky)

    first = index.ingest(source)

    assert first.mode == "full"
    assert first.failed == 1
    manifest = load_manifest(source.processed_dir)["files"]
    assert good in manifest
    assert bad not in manifest

    second = index.ingest(source)

    assert second.mode == "incremental"
    assert second.failed == 0
    manifest = load_manifest(source.processed_dir)["files"]
    assert good in manifest and bad in manifest
    assert calls["bad"] == 2


def test_corrupt_index_forces_full_recovery(source):
    _manual(source)
    index.ingest(source)
    with open(os.path.join(source.vector_db_dir, "chunks.json"), "w", encoding="utf-8") as fh:
        fh.write("lixo")

    recovered = index.ingest(source)
    assert recovered.mode == "full"
    assert recovered.chunks >= 1
    assert source.index_metadata()["num_chunks"] == recovered.chunks


def test_model_change_forces_full(source):
    _manual(source)
    index.ingest(source)

    changed = replace(source, embedding_model="outro/modelo")
    result = index.ingest(changed)
    assert result.mode == "full"
    assert changed.index_metadata()["model"] == "outro/modelo"


def test_reset_keeps_raw(source):
    path = _manual(source)
    index.ingest(source)

    removed = index.reset(source)

    assert path and os.path.isfile(path)
    assert not source.has_index
    assert not os.path.isfile(
        os.path.join(source.vector_db_dir, "chunks.json")
    )
    assert not os.path.isdir(source.processed_dir)
    assert removed


def test_lock_is_exclusive_and_recovers_stale(source):
    os.makedirs(source.data, exist_ok=True)
    with index_lock(source, timeout=1.0):
        with pytest.raises(RagConfigError, match="em andamento"):
            with index_lock(source, timeout=0.3):
                pass

    lock_dir = os.path.join(source.data, ".ingest.lock")
    os.makedirs(lock_dir)
    with open(os.path.join(lock_dir, "pid"), "w", encoding="utf-8") as fh:
        fh.write("999999")
    old = time.time() - 7200
    os.utime(lock_dir, (old, old))

    with index_lock(source, timeout=1.0):
        assert os.path.isdir(lock_dir)
    assert not os.path.isdir(lock_dir)
