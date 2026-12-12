"""Renderização em texto/Markdown dos resultados do RAG."""

from __future__ import annotations

from .sources import Source


def _cut(text: str, limit: int) -> str:
    text = str(text or "")
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: max(limit - 40, 0)].rstrip() + "\n[...]"


def _label(metadata: dict) -> str:
    for key in ("filename", "source", "path"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "?"


def render_hits(payload: dict, max_chars_per_hit: int = 4000) -> str:
    """Um bloco Markdown por trecho recuperado."""
    results = payload.get("results") or []
    if not results:
        return "(nenhum trecho encontrado)"

    blocks: list[str] = []
    for index, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        head = f"### {index}. {_label(metadata)}"
        extra = []
        doc_type = metadata.get("doc_type")
        if doc_type:
            extra.append(str(doc_type))
        if metadata.get("format"):
            extra.append(str(metadata["format"]))
        score = item.get("score")
        if isinstance(score, (int, float)):
            extra.append(f"score={score:.4f}")
        if extra:
            head += f" ({', '.join(extra)})"
        source = metadata.get("source")
        if source and source != _label(metadata):
            head += f"\nsource: {source}"
        blocks.append(
            head + "\n\n" + _cut(item.get("page_content", ""), max_chars_per_hit)
        )
    return "\n\n".join(blocks) or "(nenhum trecho encontrado)"


def render_summary(payload: dict) -> str:
    count = payload.get("count")
    if count is None:
        count = len(payload.get("results") or [])
    routed = payload.get("routed_to") or []
    used = payload.get("doc_type_used") or "?"
    text = f"{count} trecho(s) encontrado(s) (doc_type={used})"
    if routed:
        text += f"; domínios: {', '.join(str(item) for item in routed)}"
    return text


def render_sources(sources: dict[str, Source], default: str = "") -> str:
    """Tabela simples das fontes configuradas (sem rede)."""
    lines = []
    for name, source in sources.items():
        marker = " *" if name == default else ""
        lines.append(f"{name}{marker}")
        if source.purpose:
            lines.append(f"  propósito: {source.purpose}")
        lines.append(f"  dados:     {source.data}")
        if source.has_index:
            metadata = source.index_metadata()
            count = metadata.get("num_chunks", 0)
            model = metadata.get("model") or source.embedding_model
            lines.append(f"  índice:    {count} chunk(s) (modelo {model})")
        else:
            lines.append("  índice:    ausente")
        mapping = ", ".join(
            f"{kind}->{doc_type}" for kind, doc_type in sorted(source.doc_types.items())
        )
        lines.append(f"  doc_types: {mapping}")
        lines.append(f"  embedding: {source.embedding_model} ({source.device})")
    return "\n".join(lines)
