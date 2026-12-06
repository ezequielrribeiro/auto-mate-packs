"""``/rag ask``: prompt com trechos do RAG e contexto opcional do mapper."""

from __future__ import annotations

import contextlib
import io

from rich.markup import escape

from automate_pack_rag.core import client, prompt, render
from automate_pack_rag.core.sources import (
    RagConfigError,
    get_source,
    load_sources,
)

MAPPER_CONTEXTS = ("map", "brief", "skeleton", "db", "code")


def run(pack, parsed):
    registry = getattr(getattr(pack, "context", None), "registry", None)
    return ask(
        parsed["question"],
        parsed.get("source"),
        parsed.get("context"),
        parsed.get("budget"),
        parsed.get("no_clipboard", False),
        registry=registry,
    )


def split_contexts(raw: str | None) -> tuple[list[str], list[str], list[str]]:
    """Separa ``(mapper, rag_sources, ignorados)`` da lista ``--context``."""
    mapper: list[str] = []
    rag_sources: list[str] = []
    ignored: list[str] = []
    for item in str(raw or "").split(","):
        name = item.strip()
        if not name:
            continue
        if name.startswith("rag:"):
            source = name.split(":", 1)[1].strip()
            if source:
                rag_sources.append(source)
            continue
        if name in MAPPER_CONTEXTS:
            mapper.append(name)
        else:
            ignored.append(name)
    return mapper, rag_sources, ignored


def _hits_section(source_name: str, question: str, source) -> tuple[str, str, str]:
    try:
        payload = client.search(source, question)
    except client.RagClientError as exc:
        return (
            f"rag:{source_name}",
            f"Trechos recuperados (RAG: {source_name})",
            f"(falha ao consultar o RAG: {exc})",
        )
    text = render.render_summary(payload) + "\n\n" + render.render_hits(payload)
    return (
        f"rag:{source_name}",
        f"Trechos recuperados (RAG: {source_name})",
        text,
    )


def mapper_section(registry, question: str, contexts: list[str]) -> str:
    """Contexto do mapper via contrato público do registry (sem import direto)."""
    if not contexts:
        return ""
    if registry is None:
        return "(registry de comandos indisponível; use /mapper ask)"
    command = registry.get("/mapper")
    if command is None:
        return "(pack /mapper não registrado)"

    argv = [
        "ask",
        "--question",
        question,
        "--context",
        ",".join(contexts),
        "--no-clipboard",
    ]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            ok, data = command.execute(argv)
    except Exception as exc:  # noqa: BLE001 - contexto é complementar
        return f"(falha ao consultar o /mapper: {exc})"

    text = buffer.getvalue().strip()
    if not ok:
        error = (data or {}).get("error") if isinstance(data, dict) else None
        return text or f"(falha ao montar o contexto do mapper: {error or 'erro'})"

    lines = text.splitlines()
    if lines and lines[0].strip().lower().startswith("pergunta:"):
        text = "\n".join(lines[1:]).lstrip()
    return text or "(sem contexto do mapper)"


def ask(
    question,
    source_name=None,
    context=None,
    budget=None,
    no_clipboard=False,
    *,
    registry=None,
):
    mapper_contexts, extra_sources, ignored = split_contexts(context)

    sections: list[tuple[str, str, str]] = []
    primary_error = ""
    try:
        primary = get_source(source_name)
    except RagConfigError as exc:
        primary = None
        primary_error = str(exc)
        sections.append(
            ("rag", "Trechos recuperados", f"(RAG indisponível: {exc})")
        )
    else:
        sections.append(_hits_section(primary.name, question, primary))

    if primary is None and source_name:
        print(f"[red]{escape(primary_error)}[/red]")
        return False, {"error": primary_error}
    if primary is None and not mapper_contexts and not extra_sources:
        print(f"[red]{escape(primary_error)}[/red]")
        return False, {"error": primary_error}

    seen = {primary.name} if primary else set()
    for name in extra_sources:
        if name in seen:
            continue
        seen.add(name)
        try:
            extra = get_source(name)
        except RagConfigError as exc:
            sections.append(
                (f"rag:{name}", f"Trechos recuperados (RAG: {name})", f"({exc})")
            )
            continue
        sections.append(_hits_section(name, question, extra))

    if mapper_contexts:
        sections.append(
            (
                "map",
                f"Contexto do mapper ({','.join(mapper_contexts)})",
                mapper_section(registry, question, mapper_contexts),
            )
        )

    if ignored:
        sections.append(
            (
                "notes",
                "Contextos ignorados",
                "Contextos desconhecidos: " + ", ".join(ignored),
            )
        )

    text, usage = prompt.fit_sections(question, sections, budget)

    copied = False
    if not no_clipboard:
        from automate.result_block import copy_to_clipboard

        copied = copy_to_clipboard(text)

    print(escape(text))

    available = sorted(load_sources()) if primary is None else None
    return True, {
        "copied": copied,
        "source": primary.name if primary else None,
        "sources": sorted(seen),
        "contexts": mapper_contexts,
        "ignored": ignored,
        "chars": len(text),
        "usage": usage,
        **({"available_sources": available} if available is not None else {}),
    }
