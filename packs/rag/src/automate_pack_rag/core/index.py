"""Orquestração da ingestão local, incremental e reset do índice."""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, replace
from typing import Callable

from .incremental import current_hashes, save_manifest
from .lock import index_lock
from .sources import RagConfigError, Source

Progress = Callable[[int, int, int], None]

_MODEL_HINT = (
    "verifique a instalação das dependências (/pack install --ref packs/rag) "
    "e a rede/cache do HuggingFace; para outro modelo, ajuste "
    "rag.embedding.model e rode /rag ingest --full"
)


@dataclass(frozen=True)
class IngestResult:
    source: str
    mode: str  # "full" | "incremental" | "noop"
    files: int = 0
    chunks: int = 0
    changed: int = 0
    removed: int = 0
    failed: int = 0
    seconds: float = 0.0


def _store(source: Source):
    from .embedding import build_embedder
    from .vector_store import HybridVectorStore

    return HybridVectorStore(
        source.embedding_model,
        source.device,
        embedder=build_embedder(source),
    )


def _model_error(exc: Exception) -> RagConfigError:
    return RagConfigError(f"falha ao carregar/gerar embeddings: {exc}\n{_MODEL_HINT}")


def _collector(progress: Progress | None) -> tuple[dict, Progress]:
    counts = {"done": 0, "total": 0, "chunks": 0}

    def collector(done: int, total: int, chunks: int) -> None:
        counts.update(done=done, total=total, chunks=chunks)
        if progress is not None:
            try:
                progress(done, total, chunks)
            except Exception:  # noqa: BLE001 - progresso nunca derruba a ingestão
                pass

    return counts, collector


def _clear_index(source: Source) -> list[str]:
    removed: list[str] = []
    for name in (
        "chunks.json",
        "chunks.pkl",
        "embeddings.npy",
        "tokenized_corpus.pkl",
        "metadata.json",
    ):
        path = os.path.join(source.vector_db_dir, name)
        if os.path.isfile(path):
            os.remove(path)
            removed.append(path)

    os.makedirs(source.processed_dir, exist_ok=True)
    with open(
        os.path.join(source.processed_dir, "chunks.json"),
        "w",
        encoding="utf-8",
    ) as fh:
        json.dump([], fh, ensure_ascii=False, indent=2)
    save_manifest(source.processed_dir, {})
    return removed


def _full_ingest(source: Source, progress: Progress | None = None) -> IngestResult:
    from .pipeline import run_ingestion

    start = time.perf_counter()
    counts, collector = _collector(progress)
    failures: list[str] = []
    chunks = run_ingestion(
        raw_dir=source.raw_dir,
        processed_dir=source.processed_dir,
        chunk_size=source.chunk_size,
        chunk_overlap=source.chunk_overlap,
        table_max_size=source.table_max_size,
        progress=collector,
        failures=failures,
    )
    if not chunks:
        _clear_index(source)
        hashes = current_hashes(source.raw_dir)
        for path in failures:
            hashes.pop(path, None)
        save_manifest(source.processed_dir, hashes)
        return IngestResult(
            source=source.name,
            mode="full",
            files=counts["total"],
            chunks=0,
            failed=len(failures),
            seconds=time.perf_counter() - start,
        )

    try:
        store = _store(source)
        store.add_documents(chunks)
        store.save(source.vector_db_dir)
    except RagConfigError:
        raise
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        raise _model_error(exc) from exc

    hashes = current_hashes(source.raw_dir)
    for path in failures:
        hashes.pop(path, None)
    save_manifest(source.processed_dir, hashes)
    return IngestResult(
        source=source.name,
        mode="full",
        files=counts["total"],
        chunks=len(chunks),
        failed=len(failures),
        seconds=time.perf_counter() - start,
    )


def _incremental(source: Source, progress: Progress | None) -> IngestResult:
    from .incremental import plan
    from .pipeline import _write_chunks_json, run_ingestion_for_files
    from .vector_store import HybridVectorStore

    start = time.perf_counter()
    changed, removed, current = plan(source.raw_dir, source.processed_dir)

    if not changed and not removed:
        if not HybridVectorStore.validate(
            source.vector_db_dir, source.embedding_model
        ):
            return _full_ingest(source, progress)
        metadata = source.index_metadata()
        return IngestResult(
            source=source.name,
            mode="noop",
            files=0,
            chunks=int(metadata.get("num_chunks", 0) or 0),
            seconds=time.perf_counter() - start,
        )

    failures: list[str] = []
    try:
        store = _store(source)
        if not store.load(source.vector_db_dir):
            return _full_ingest(source, progress)
        _counts, collector = _collector(progress)
        chunks = run_ingestion_for_files(
            changed,
            raw_dir=source.raw_dir,
            chunk_size=source.chunk_size,
            chunk_overlap=source.chunk_overlap,
            table_max_size=source.table_max_size,
            progress=collector,
            failures=failures,
        )
        failed = set(failures)
        store.remove_sources((set(changed) | set(removed)) - failed)
        store.add_documents(chunks)
        store.save(source.vector_db_dir)
    except RagConfigError:
        raise
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        raise _model_error(exc) from exc

    _write_chunks_json(source.processed_dir, store.chunks)
    save_manifest(
        source.processed_dir,
        {path: meta for path, meta in current.items() if path not in failed},
    )
    return IngestResult(
        source=source.name,
        mode="incremental",
        files=len(changed),
        chunks=len(store.chunks),
        changed=len(changed),
        removed=len(removed),
        failed=len(failures),
        seconds=time.perf_counter() - start,
    )


def ingest(
    source: Source,
    full: bool = False,
    progress: Progress | None = None,
) -> IngestResult:
    start = time.perf_counter()
    with index_lock(source):
        if full or not source.has_index:
            result = _full_ingest(source, progress)
        else:
            result = _incremental(source, progress)
    return replace(result, seconds=time.perf_counter() - start)


def reset(source: Source, *, purge_raw: bool = False) -> list[str]:
    with index_lock(source):
        removed = _clear_index(source)
        if os.path.isdir(source.processed_dir):
            shutil.rmtree(source.processed_dir, ignore_errors=True)
            removed.append(source.processed_dir)
        if purge_raw and os.path.isdir(source.raw_dir):
            shutil.rmtree(source.raw_dir, ignore_errors=True)
            removed.append(source.raw_dir)
        return removed


def orphans(source: Source) -> list[str]:
    """Arquivos no manifesto de ingestão que já não existem em raw."""
    from .incremental import load_manifest

    previous = load_manifest(source.processed_dir).get("files") or {}
    if not isinstance(previous, dict):
        return []
    return sorted(str(path) for path in previous if not os.path.isfile(str(path)))


def status(source: Source) -> dict:
    metadata = source.index_metadata()
    return {
        "has_index": source.has_index,
        "num_chunks": int(metadata.get("num_chunks", 0) or 0),
        "model": metadata.get("model"),
        "dim": metadata.get("dim"),
        "schema": metadata.get("schema"),
        "raw_dir": source.raw_dir,
        "processed_dir": source.processed_dir,
        "vector_db_dir": source.vector_db_dir,
        "metadata": metadata,
    }
