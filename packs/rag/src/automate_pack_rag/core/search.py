"""Busca local do pack ``/rag`` (sem HTTP)."""

from __future__ import annotations

from .service import IndexNotLoadedError, get_service
from .sources import RagConfigError, Source


def search(
    source: Source,
    query: str,
    top_k: int | None = None,
    doc_type: str | None = None,
) -> dict:
    text = str(query or "").strip()
    if not text:
        raise RagConfigError("consulta vazia: informe --query")

    try:
        return get_service(source).search(
            text, doc_type=doc_type or "auto", top_k=top_k
        )
    except IndexNotLoadedError as exc:
        raise RagConfigError(str(exc)) from exc
