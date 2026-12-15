"""Handler do ``/mapper ask``: monta o prompt com o contexto pedido."""

from __future__ import annotations

import contextlib
import io


def run(pack, args):
    registry = getattr(getattr(pack, "context", None), "registry", None)
    return ask(
        args.get("config"),
        args["question"],
        args.get("context"),
        args.get("budget"),
        args.get("no_clipboard", False),
        registry=registry,
        project=args.get("project"),
    )


def ask(
    config_path,
    question,
    context=None,
    budget=None,
    no_clipboard=False,
    *,
    registry=None,
    project=None,
):
    from automate_pack_mapper import asking, briefing, manifest
    from automate_pack_mapper.core import redact
    from automate_pack_mapper.core.catalog import get_task
    from automate_pack_mapper.core.engine import MapperEngine
    from automate_pack_mapper.core.task_types import TaskContext

    engine = MapperEngine(config_path=config_path, interactive=True, project=project)
    output_cfg = engine.config.get("output") or {}
    context = context or str(output_cfg.get("ask_context") or asking.DEFAULT_CONTEXT)
    if budget is None and output_cfg.get("ask_budget"):
        budget = int(output_cfg["ask_budget"])
    chars_per_token = int(
        output_cfg.get("token_chars") or asking.DEFAULT_CHARS_PER_TOKEN
    )
    wanted = {item.strip() for item in context.split(",") if item.strip()}
    rag_sources = [
        item.split(":", 1)[1].strip()
        for item in sorted(wanted)
        if item.startswith("rag:") and item.split(":", 1)[1].strip()
    ]
    wanted = {item for item in wanted if not item.startswith("rag:")}

    ctx = TaskContext(
        config=engine.config,
        workspace=engine.workspace,
        run_dir=engine.workspace,
    )

    sections = []

    # `notes` foi removido na R0.5; contextos antigos são ignorados.
    try:
        anchor = briefing.detect_anchor(ctx, question)
        if anchor:
            packet = briefing.build(
                ctx,
                {**anchor, "max_paths": 8, "budget": min(budget or 3000, 3000)},
            )
            if not packet.get("error") and packet.get("read_first"):
                sections.append(
                    ("brief", "Brief (âncora detectada)", briefing.render(packet))
                )
    except Exception:  # noqa: BLE001 - brief é complementar
        pass

    if "map" in wanted:
        sections.append(("map", "Mapa do código", map_context(engine)))

    if "skeleton" in wanted:
        sections.append(("skeleton", "Esqueleto do projeto", skeleton_context(engine)))

    if "code" in wanted:
        symbol = identifier(question)
        spec = get_task("code:search")
        if spec is not None and symbol:
            result = spec.handler(ctx, {"pattern": symbol, "max_results": 10})
            sections.append(("code", "Ocorrências no código", result.details))
        else:
            sections.append(
                (
                    "code",
                    "Ocorrências no código",
                    "(nenhum identificador reconhecido na pergunta; use code:search)",
                )
            )

    if "db" in wanted:
        sections.append(("db", "Contexto do banco", db_context(engine)))

    for source in rag_sources:
        sections.append(
            (
                f"rag:{source}",
                f"RAG ({source})",
                rag_context(registry, question, source),
            )
        )

    prompt, usage = asking.fit_sections(question, sections, budget, chars_per_token)

    try:
        warn = manifest.warning(manifest.verify(ctx))
        if warn:
            prompt = f"> {warn}\n\n{prompt}"
    except Exception:  # noqa: BLE001 - aviso é complementar
        pass

    policy = redact.get_policy(engine.config)
    if redact.applies(policy, "ask"):
        prompt, stats = redact.redact_text(prompt, policy)
        if stats:
            prompt += f"\n\n[redact: {redact.format_stats(stats)}]\n"

    copied = False
    if not no_clipboard:
        try:
            import pyperclip

            pyperclip.copy(prompt)
            copied = True
        except Exception:  # noqa: BLE001 - clipboard é best-effort
            copied = False

    print(prompt)
    return True, {"copied": copied}


def db_context(engine, max_chars: int = 8000) -> str:
    """Resumo compacto dos catálogos de schema para o contexto do prompt."""
    from automate_pack_mapper import db_store
    from automate_pack_mapper.core.databases import qualified_name
    from automate_pack_mapper.core.formatter import cut_head

    catalogs = db_store.load_catalogs(engine)
    if not catalogs:
        return "(schema-catalog.json não encontrado; rode db:snapshot)"

    multi = len(catalogs) > 1 or db_store.is_multi(
        getattr(engine, "config", None)
    )
    blocks = []
    for key, catalog in catalogs.items():
        if multi:
            meta = ", ".join(
                part
                for part in (
                    catalog.get("database"),
                    catalog.get("dialect"),
                )
                if part
            )
            blocks.append(f"## Banco: {key}" + (f" ({meta})" if meta else ""))
        for table in catalog.get("tables") or []:
            raw_name = table.get("name", "?")
            name = qualified_name(key, raw_name) if multi else raw_name
            columns = table.get("columns") or []
            cols = ", ".join(
                f"{column.get('name', '?')} {column.get('type', '?')}".rstrip()
                for column in columns
            )
            block = [f"### {name}", ""]
            if table.get("comment"):
                block.extend([f"_{table['comment']}_", ""])
            block.append(cols)
            blocks.append("\n".join(block))

    if not blocks:
        return "(nenhuma tabela no schema-catalog.json)"

    text = "\n\n".join(blocks)
    if len(text) > max_chars:
        text, _omitted = cut_head(
            text,
            max_chars,
            hint="Use `db:schema table=<nome>` para uma tabela específica.",
        )
    return text


def map_context(engine, max_chars: int = 20000) -> str:
    """Injeta o MAP.md (um índice por diretório) no prompt."""
    import os

    from automate_pack_mapper.core.formatter import cut_head

    path = os.path.join(engine.workspace, "knowledge", "skeleton", "MAP.md")
    if not os.path.isfile(path):
        return "(MAP.md não encontrado; rode `code:skeleton`)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:  # noqa: BLE001
        return f"(falha ao ler o mapa: {exc})"
    if len(text) > max_chars:
        text, _omitted = cut_head(
            text,
            max_chars,
            hint="Use `code:skeleton level=dir path=<diretório>`.",
        )
    return text


def skeleton_context(engine, max_chars: int = 20000) -> str:
    """Injeta o SKELETON.md (mapa leve) no prompt."""
    import os

    from automate_pack_mapper.core.formatter import cut_head

    path = os.path.join(engine.workspace, "knowledge", "skeleton", "SKELETON.md")
    if not os.path.isfile(path):
        return "(SKELETON.md não encontrado; rode `code:skeleton`)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:  # noqa: BLE001
        return f"(falha ao ler o esqueleto: {exc})"
    if len(text) > max_chars:
        text, _omitted = cut_head(
            text,
            max_chars,
            hint="Use `code:skeleton level=map` ou `level=dir path=<diretório>`.",
        )
    return text


def identifier(question: str) -> str | None:
    """Primeiro candidato a símbolo/tabela na pergunta (para o code:search)."""
    import re

    stop = {
        "como", "onde", "qual", "quais", "para", "pelo", "pela", "este",
        "esta", "isso", "quando", "funciona", "sistema", "tabela", "codigo",
        "código",
    }
    candidates = [
        token
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", question)
        if token.lower() not in stop
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda token: (
            "_" in token or any(char.isupper() for char in token[1:]),
            len(token),
        ),
        reverse=True,
    )
    return candidates[0]


def rag_context(registry, question: str, source: str, max_chars: int = 4000) -> str:
    """Trechos do ``/rag search``, consultado pelo registry (sem import direto)."""
    if registry is None:
        return "(registry de comandos indisponível; use /rag search)"
    command = registry.get("/rag")
    if command is None:
        return "(pack /rag não registrado)"

    argv = ["search", "--query", question, "--source", source, "--json"]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            ok, data = command.execute(argv)
    except Exception as exc:  # noqa: BLE001 - RAG é complementar
        return f"(falha ao consultar o /rag: {exc})"

    if not ok:
        error = (data or {}).get("error") if isinstance(data, dict) else None
        return f"(RAG indisponível: {error or 'falha'})"

    results = (data or {}).get("results") or []
    if not results:
        return "(nenhum trecho encontrado)"

    blocks = []
    for index, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        label = (
            metadata.get("filename")
            or metadata.get("source")
            or metadata.get("path")
            or "?"
        )
        content = str(item.get("page_content", ""))
        if len(content) > max_chars:
            content = content[: max_chars - 40].rstrip() + "\n[...]"
        blocks.append(f"### {index}. {label}\n\n{content}")
    return "\n\n".join(blocks) or "(nenhum trecho encontrado)"
