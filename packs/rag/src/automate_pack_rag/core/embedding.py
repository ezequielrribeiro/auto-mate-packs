"""Embeddings locais via ``sentence-transformers`` (import lazy)."""

from __future__ import annotations

from typing import Protocol

import numpy as np

from .sources import RagConfigError, Source

_MODEL_HINT = (
    "verifique a instalação das dependências (/pack install --ref packs/rag) "
    "e a rede/cache do HuggingFace; para outro modelo, ajuste "
    "rag.embedding.model e rode /rag ingest --full"
)


class Embedder(Protocol):
    def encode(
        self, texts: list[str], show_progress_bar: bool = False
    ) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    def __init__(self, model: str, device: str = "cpu"):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RagConfigError(
                "sentence-transformers não está instalado; rode "
                "/pack install --ref packs/rag"
            ) from exc
        try:
            self._model = SentenceTransformer(model, device=device)
        except Exception as exc:  # noqa: BLE001 - download/cache/device
            raise RagConfigError(
                f"falha ao carregar o modelo de embedding {model!r}: {exc}\n"
                f"{_MODEL_HINT}"
            ) from exc

    def encode(
        self, texts: list[str], show_progress_bar: bool = False
    ) -> np.ndarray:
        return np.asarray(
            self._model.encode(
                texts, show_progress_bar=show_progress_bar
            ),
            dtype=np.float32,
        )


def build_embedder(source: Source) -> Embedder:
    return SentenceTransformerEmbedder(source.embedding_model, source.device)


def normalize(matrix: np.ndarray) -> np.ndarray:
    """Normalização L2 por linha, segura para vetores zero."""
    array = np.asarray(matrix, dtype=np.float32)
    if array.ndim == 1:
        array = array.reshape(1, -1)
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    np.maximum(norms, 1e-12, out=norms)
    return array / norms
