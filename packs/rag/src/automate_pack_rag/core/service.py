"""Serviço de busca in-process com cache do índice por fonte."""

from __future__ import annotations

import os
import threading
from dataclasses import asdict

from .models import DocumentChunk
from .router import route_query
from .sources import Source


class IndexNotLoadedError(RuntimeError):
    """Índice ausente/incompatível; a mensagem já orienta o próximo passo."""


def serialize_chunk(chunk: DocumentChunk) -> dict:
    data = asdict(chunk)
    data["metadata"]["doc_type"] = data["metadata"]["doc_type"].value
    data["metadata"]["format"] = data["metadata"]["format"].value
    return data


def search_payload(query, used, routed, results) -> dict:
    return {
        "query": query,
        "doc_type_used": used,
        "routed_to": routed,
        "count": len(results),
        "results": results,
    }


def _index_mtime(source: Source) -> int:
    values = []
    for name in ("chunks.json", "embeddings.npy", "metadata.json"):
        try:
            values.append(
                os.stat(os.path.join(source.vector_db_dir, name)).st_mtime_ns
            )
        except OSError:
            continue
    return max(values) if values else 0


class RAGSearchService:
    def __init__(self, source: Source):
        self.source = source
        self._store = None
        self._mtime: int | None = None
        self._lock = threading.Lock()

    @property
    def store(self):
        self.ensure_loaded()
        return self._store

    def ensure_loaded(self) -> None:
        chunks_path = os.path.join(self.source.vector_db_dir, "chunks.json")
        if not os.path.isfile(chunks_path):
            raise IndexNotLoadedError(
                f"índice ausente em {self.source.vector_db_dir}; rode "
                f"/rag ingest --source {self.source.name}"
            )

        mtime = _index_mtime(self.source)
        with self._lock:
            if self._store is not None and self._mtime == mtime:
                return
            from .embedding import build_embedder
            from .vector_store import HybridVectorStore

            store = HybridVectorStore(
                self.source.embedding_model,
                self.source.device,
                embedder=build_embedder(self.source),
            )
            if not store.load(self.source.vector_db_dir):
                raise IndexNotLoadedError(
                    "índice incompatível/corrompido; rode "
                    f"/rag ingest --source {self.source.name} --full"
                )
            self._store = store
            self._mtime = mtime

    def health(self) -> dict:
        metadata = self.source.index_metadata()
        return {
            "status": "ok",
            "service": "rag",
            "source": self.source.name,
            "vector_index_loaded": self.source.has_index,
            "num_chunks": int(metadata.get("num_chunks", 0) or 0),
            "model": metadata.get("model") or self.source.embedding_model,
        }

    def resolve_filter(self, query: str, doc_type: str | None) -> dict:
        if not doc_type or doc_type == "auto":
            return route_query(query)
        return {"doc_type": [doc_type]}

    def search_chunks(
        self,
        query: str,
        doc_type: str = "auto",
        top_k: int | None = None,
    ) -> tuple[list[DocumentChunk], str, list[str] | None]:
        store = self.store
        k = int(top_k or self.source.top_k)
        if k <= 0:
            k = self.source.top_k
        filter_metadata = self.resolve_filter(query, doc_type)
        results = store.hybrid_search(
            query, top_k=k, filter_metadata=filter_metadata
        )

        routed = filter_metadata.get("doc_type")
        routed_list = (
            [str(item) for item in routed]
            if isinstance(routed, list) and routed
            else None
        )
        used = (
            doc_type
            if doc_type and doc_type != "auto"
            else (routed_list[0] if routed_list else "all")
        )
        return results, used, routed_list

    def search(
        self,
        query: str,
        doc_type: str = "auto",
        top_k: int | None = None,
    ) -> dict:
        results, used, routed = self.search_chunks(
            query, doc_type=doc_type, top_k=top_k
        )
        serialized = [serialize_chunk(chunk) for chunk in results]
        return search_payload(query, used, routed, serialized)


_SERVICES: dict[tuple, RAGSearchService] = {}
_CACHE_LOCK = threading.Lock()


def _key(source: Source) -> tuple:
    return (source.name, source.data, source.embedding_model, source.device)


def get_service(source: Source) -> RAGSearchService:
    key = _key(source)
    with _CACHE_LOCK:
        service = _SERVICES.get(key)
        if service is None:
            service = RAGSearchService(source)
            _SERVICES[key] = service
        return service


def clear_services(name: str | None = None) -> None:
    with _CACHE_LOCK:
        for key in list(_SERVICES):
            if name is None or key[0] == name:
                _SERVICES.pop(key, None)
