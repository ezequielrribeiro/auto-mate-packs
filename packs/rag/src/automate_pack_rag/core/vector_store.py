"""Índice híbrido BM25 + embeddings, persistido no diretório da fonte."""

from __future__ import annotations

import gc
import json
import os
import pickle

import numpy as np
from rank_bm25 import BM25Okapi

from .embedding import Embedder, normalize
from .models import DocumentChunk
from .sources import DEFAULT_DEVICE, DEFAULT_MODEL


def _read_metadata(db_dir: str) -> dict:
    path = os.path.join(db_dir, "metadata.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _load_index(
    db_dir: str, model: str | None = None
) -> tuple[list[DocumentChunk], np.ndarray, dict]:
    chunks_path = os.path.join(db_dir, "chunks.pkl")
    embeddings_path = os.path.join(db_dir, "embeddings.npy")
    if not os.path.isfile(chunks_path) or not os.path.isfile(embeddings_path):
        raise FileNotFoundError(f"índice incompleto em {db_dir}")

    metadata = _read_metadata(db_dir)
    if metadata.get("schema") != 2:
        raise ValueError("schema de índice incompatível")
    stored_model = metadata.get("model")
    if model and stored_model and stored_model != model:
        raise ValueError(
            f"índice gerado com o modelo {stored_model!r}; configurado {model!r}"
        )

    with open(chunks_path, "rb") as fh:
        chunks = pickle.load(fh)
    embeddings = np.load(embeddings_path)
    if not isinstance(chunks, list):
        raise ValueError("chunks.pkl não contém uma lista")
    if embeddings.ndim != 2 or len(chunks) != len(embeddings):
        raise ValueError("chunks e embeddings têm tamanhos diferentes")

    num_chunks = metadata.get("num_chunks")
    if num_chunks is not None and int(num_chunks) != len(chunks):
        raise ValueError("metadata.num_chunks não confere")
    dim = metadata.get("dim")
    if dim is not None and int(dim) != int(embeddings.shape[1]):
        raise ValueError("metadata.dim não confere")
    return chunks, embeddings, metadata


class HybridVectorStore:
    def __init__(
        self,
        embedding_model_name: str = DEFAULT_MODEL,
        device: str = DEFAULT_DEVICE,
        embedder: Embedder | None = None,
    ):
        if embedder is None:
            from .embedding import SentenceTransformerEmbedder

            embedder = SentenceTransformerEmbedder(embedding_model_name, device)
        self.embedding_model_name = embedding_model_name
        self.device = device
        self.embedder: Embedder | None = embedder
        self.chunks: list[DocumentChunk] = []
        self.embeddings: np.ndarray | None = None
        self.bm25: BM25Okapi | None = None
        self._tokenized_corpus: list[list[str]] = []

    def add_documents(self, chunks: list[DocumentChunk]) -> None:
        if not chunks:
            return
        if self.embedder is None:
            raise RuntimeError("embedder não inicializado")

        texts = [chunk.page_content for chunk in chunks]
        embeddings = normalize(
            self.embedder.encode(
                texts, show_progress_bar=len(texts) > 1
            )
        )

        if self.embeddings is None:
            self.embeddings = embeddings
            self.chunks = list(chunks)
        else:
            self.embeddings = np.vstack([self.embeddings, embeddings])
            self.chunks.extend(chunks)

        tokenized = [text.lower().split() for text in texts]
        if self.bm25 is None:
            self._tokenized_corpus = tokenized
        else:
            self._tokenized_corpus.extend(tokenized)
        self.bm25 = (
            BM25Okapi(self._tokenized_corpus)
            if self._tokenized_corpus
            else None
        )

    def remove_sources(self, sources: set[str]) -> int:
        if not sources or not self.chunks:
            return 0

        keep = [
            index
            for index, chunk in enumerate(self.chunks)
            if chunk.metadata.source not in sources
        ]
        removed = len(self.chunks) - len(keep)
        if removed == 0:
            return 0

        self.chunks = [self.chunks[index] for index in keep]
        if self.embeddings is not None:
            self.embeddings = self.embeddings[keep]
        self._rebuild_bm25()
        return removed

    def _rebuild_bm25(self) -> None:
        self._tokenized_corpus = [
            chunk.page_content.lower().split() for chunk in self.chunks
        ]
        self.bm25 = (
            BM25Okapi(self._tokenized_corpus)
            if self._tokenized_corpus
            else None
        )

    def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        filter_metadata: dict | None = None,
        alpha: float = 0.5,
    ) -> list[DocumentChunk]:
        if (
            not self.chunks
            or self.embeddings is None
            or self.bm25 is None
            or self.embedder is None
        ):
            return []

        query_embedding = normalize(self.embedder.encode([query]))
        dense_scores = (self.embeddings @ query_embedding.T).flatten()
        bm25_scores = np.asarray(
            self.bm25.get_scores(str(query).lower().split())
        )
        n = len(self.chunks)

        eligible: list[int] | None = None
        if filter_metadata:
            eligible = []
            for index, chunk in enumerate(self.chunks):
                match = True
                for key, value in filter_metadata.items():
                    actual = getattr(chunk.metadata, key, None)
                    if isinstance(value, list):
                        match = actual in value
                    else:
                        match = actual == value
                    if not match:
                        break
                if match:
                    eligible.append(index)
            if not eligible:
                return []

        dense_ranks = [int(i) for i in np.argsort(-dense_scores)]
        bm25_ranks = [int(i) for i in np.argsort(-bm25_scores)]

        if eligible is not None:
            eligible_set = set(eligible)
            dense_ranks = [i for i in dense_ranks if i in eligible_set]
            bm25_ranks = [i for i in bm25_ranks if i in eligible_set]

        rrf_scores = np.zeros(n, dtype=np.float32)
        for rank, index in enumerate(dense_ranks):
            rrf_scores[index] += alpha / (60 + rank + 1)
        for rank, index in enumerate(bm25_ranks):
            rrf_scores[index] += (1 - alpha) / (60 + rank + 1)

        candidates = eligible if eligible is not None else list(range(n))
        top_indices = sorted(
            candidates, key=lambda index: -rrf_scores[index]
        )[:top_k]
        return [self.chunks[index] for index in top_indices]

    def save(self, db_dir: str) -> None:
        os.makedirs(db_dir, exist_ok=True)

        with open(os.path.join(db_dir, "chunks.pkl"), "wb") as fh:
            pickle.dump(self.chunks, fh)
        if self.embeddings is not None:
            np.save(os.path.join(db_dir, "embeddings.npy"), self.embeddings)
        with open(os.path.join(db_dir, "tokenized_corpus.pkl"), "wb") as fh:
            pickle.dump(self._tokenized_corpus, fh)

        metadata = {
            "num_chunks": len(self.chunks),
            "schema": 2,
            "model": self.embedding_model_name,
            "dim": int(self.embeddings.shape[1])
            if self.embeddings is not None
            else 0,
        }
        with open(
            os.path.join(db_dir, "metadata.json"), "w", encoding="utf-8"
        ) as fh:
            json.dump(metadata, fh)

    def load(self, db_dir: str) -> bool:
        try:
            chunks, embeddings, _metadata = _load_index(
                db_dir, self.embedding_model_name
            )
        except (
            OSError,
            ValueError,
            EOFError,
            AttributeError,
            ImportError,
            pickle.UnpicklingError,
        ):
            return False

        self.chunks = chunks
        self.embeddings = embeddings
        tokenized_path = os.path.join(db_dir, "tokenized_corpus.pkl")
        try:
            with open(tokenized_path, "rb") as fh:
                tokenized = pickle.load(fh)
            if not isinstance(tokenized, list) or len(tokenized) != len(chunks):
                raise ValueError("tokenized_corpus não confere")
        except (OSError, ValueError, EOFError, AttributeError, pickle.UnpicklingError):
            tokenized = [chunk.page_content.lower().split() for chunk in chunks]

        self._tokenized_corpus = tokenized
        self.bm25 = (
            BM25Okapi(self._tokenized_corpus)
            if self._tokenized_corpus
            else None
        )
        return True

    @staticmethod
    def validate(db_dir: str, model: str | None = None) -> bool:
        try:
            _load_index(db_dir, model)
        except (
            OSError,
            ValueError,
            EOFError,
            AttributeError,
            ImportError,
            pickle.UnpicklingError,
        ):
            return False
        return True

    def clear(self) -> None:
        self.chunks.clear()
        self.embeddings = None
        self.bm25 = None
        self._tokenized_corpus.clear()
        self.embedder = None
        gc.collect()
