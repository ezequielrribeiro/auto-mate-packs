"""Testes do pack ``/rag``: contrato, config, import, ingest e busca."""

from __future__ import annotations

import json
import os

import pytest

from automate.factory import build_executor
from automate_pack_rag.core import embedding
from automate_pack_rag.core import sources as rag_sources
from automate_pack_mapper import asking
from automate_pack_mapper.handlers import ask as mapper_ask


def configure(tmp_path, monkeypatch, sources=None, **extra):
    config = tmp_path / "automate.json"
    section = {
        "default": "docs",
        "workspace": str(tmp_path / "workspace"),
        "sources": sources
        if sources is not None
        else {"docs": {"purpose": "teste", "data": str(tmp_path / "data")}},
    }
    section.update(extra)
    config.write_text(
        json.dumps({"version": 1, "rag": section}), encoding="utf-8"
    )
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    return config


def _source(tmp_path, monkeypatch, **overrides):
    data = {"purpose": "teste", "data": str(tmp_path / "data")}
    data.update(overrides)
    configure(tmp_path, monkeypatch, {"docs": data})
    return rag_sources.get_source()


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _manual(source, text="Como alterar a senha no perfil."):
    path = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals", "manual.md"
    )
    _write(path, f"# Manual\n\n{text}\n")
    return path


# ---------------------------------------------------------------------------
# Contrato do pack
# ---------------------------------------------------------------------------
def test_pack_is_registered_with_the_contract_subcommands():
    executor = build_executor()

    assert "/rag" in executor.registry.all()
    usage = executor.execute("/rag --help")

    for sub in ("list", "import", "ingest", "search", "reset"):
        assert f"/rag {sub}" in usage


def test_missing_required_parameters_are_reported_by_the_pack():
    executor = build_executor()

    assert executor.execute("/rag search") is not None
    ok, data = executor.last_result
    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["query"]

    executor.execute("/rag import")
    ok, data = executor.last_result
    assert ok is False
    assert data["missing"] == ["path"]


def test_unknown_kind_is_rejected():
    executor = build_executor()

    executor.execute("/rag import --path . --kind livros")
    ok, data = executor.last_result
    assert ok is False
    assert data["kind"] == "invalid_value"


# ---------------------------------------------------------------------------
# Configuração local
# ---------------------------------------------------------------------------
def test_sources_resolve_data_and_defaults(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch)

    items = rag_sources.load_sources()

    assert set(items) == {"docs"}
    source = items["docs"]
    assert source.data == os.path.abspath(tmp_path / "data")
    assert source.raw_dir == os.path.join(source.data, "raw")
    assert source.prefix == "docs"
    assert source.embedding_model == "BAAI/bge-m3"
    assert source.device == "cpu"
    assert source.chunk_size == 512
    assert source.chunk_overlap == 64
    assert source.table_max_size == 4000
    assert source.doc_type("manuals") == "user"
    assert source.doc_type("tickets") == "support"
    assert source.doc_type("desconhecido") == "tech"
    assert rag_sources.get_source().name == "docs"


def test_source_and_global_overrides(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {
            "docs": {
                "data": "dados",
                "top_k": 9,
                "embedding": {"model": "mini", "device": "cuda"},
                "ingestion": {"chunk_size": 200, "chunk_overlap": 10},
            }
        },
        top_k=3,
        embedding={"model": "global"},
    )
    source = rag_sources.get_source()

    assert source.data == os.path.abspath(tmp_path / "dados")
    assert source.top_k == 9
    assert source.embedding_model == "mini"
    assert source.device == "cuda"
    assert source.chunk_size == 200
    assert source.chunk_overlap == 10


def test_legacy_config_is_rejected(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch, {"docs": {"api": "http://x"}})

    with pytest.raises(rag_sources.RagConfigError, match="config antiga"):
        rag_sources.get_source()


def test_llm_config_is_rejected(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch, llm={"model": "qwen"})

    with pytest.raises(rag_sources.RagConfigError, match="rag.llm"):
        rag_sources.get_source()


def test_invalid_doc_type_is_rejected(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {"docs": {"doc_types": {"manuals": "livro"}}},
    )

    with pytest.raises(rag_sources.RagConfigError, match="doc_type inválido"):
        rag_sources.get_source()


def test_multiple_sources_require_explicit_choice(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {
            "docs": {"data": str(tmp_path / "d1")},
            "legacy": {"data": str(tmp_path / "d2")},
        },
        default="",
    )

    with pytest.raises(rag_sources.RagConfigError, match="informe --source"):
        rag_sources.get_source()


def test_unknown_source_lists_available_sources(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch)

    with pytest.raises(rag_sources.RagConfigError, match="docs"):
        rag_sources.get_source("nao-existe")


def test_no_sources_explains_where_to_configure(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch, sources={})

    with pytest.raises(rag_sources.RagConfigError, match="automate.local.json"):
        rag_sources.get_source()


# ---------------------------------------------------------------------------
# Importação
# ---------------------------------------------------------------------------
def test_import_copies_allowed_files_preserving_structure(tmp_path, monkeypatch):
    from automate_pack_rag.core import ingest

    source = _source(tmp_path, monkeypatch)
    origin = tmp_path / "origem"
    (origin / "sub").mkdir(parents=True)
    (origin / "__pycache__").mkdir()
    (origin / "a.md").write_text("manual", encoding="utf-8")
    (origin / "sub" / "b.md").write_text("texto", encoding="utf-8")
    (origin / "c.bin").write_text("ignorado", encoding="utf-8")
    (origin / "old.php").write_text("<?php class X {}", encoding="utf-8")
    (origin / "__pycache__" / "x.md").write_text("cache", encoding="utf-8")

    result = ingest.import_files(source, str(origin), "manuals")

    assert result.count == 2
    assert result.skipped == 2
    destination = tmp_path / "data" / "raw" / "user" / "docs" / "manuals"
    assert (destination / "a.md").is_file()
    assert (destination / "sub" / "b.md").is_file()


def test_import_sync_removes_files_gone_from_origin(tmp_path, monkeypatch):
    from automate_pack_rag.core import ingest

    source = _source(tmp_path, monkeypatch)
    origin = tmp_path / "origem"
    (origin / "sub").mkdir(parents=True)
    (origin / "a.md").write_text("manual", encoding="utf-8")
    (origin / "sub" / "b.md").write_text("texto", encoding="utf-8")

    ingest.import_files(source, str(origin), "manuals")
    destination = tmp_path / "data" / "raw" / "user" / "docs" / "manuals"
    (origin / "sub" / "b.md").unlink()
    (origin / "sub" / "c.md").write_text("novo", encoding="utf-8")

    result = ingest.import_files(source, str(origin), "manuals", sync=True)

    assert (destination / "a.md").is_file()
    assert not (destination / "sub" / "b.md").exists()
    assert (destination / "sub" / "c.md").is_file()
    assert any(path.endswith("b.md") for path in result.removed)

    # sem --sync o arquivo antigo permanece
    (origin / "sub" / "c.md").unlink()
    ingest.import_files(source, str(origin), "manuals")
    assert (destination / "sub" / "c.md").is_file()


def test_import_rejects_the_destination_itself(tmp_path, monkeypatch):
    from automate_pack_rag.core import ingest

    source = _source(tmp_path, monkeypatch)
    destination = os.path.join(
        source.raw_dir, "user", source.prefix, "manuals"
    )
    os.makedirs(destination)

    with pytest.raises(rag_sources.RagConfigError, match="destino"):
        ingest.import_files(source, destination, "manuals")


def test_import_converts_tickets_json_to_markdown(tmp_path, monkeypatch):
    from automate_pack_rag.core import ingest

    source = _source(tmp_path, monkeypatch)
    tickets = tmp_path / "tickets"
    tickets.mkdir()
    (tickets / "tickets.json").write_text(
        json.dumps(
            [
                {
                    "id": "T-1",
                    "titulo": "Erro no checkout",
                    "descricao": "O botão não responde",
                    "tags": ["checkout"],
                    "comentarios": [
                        {
                            "autor": "ana",
                            "data": "2026-01-01",
                            "texto": "reproduzido",
                        }
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )

    result = ingest.import_files(source, str(tickets), "tickets")

    assert result.tickets == 1
    target = (
        tmp_path
        / "data"
        / "raw"
        / "support"
        / "docs"
        / "tickets"
        / "T-1.md"
    )
    text = target.read_text(encoding="utf-8")
    assert "## Descrição" in text
    assert "O botão não responde" in text
    assert "ana" in text


# ---------------------------------------------------------------------------
# Ingestão, busca e reset via executor
# ---------------------------------------------------------------------------
def test_ingest_search_and_reset(tmp_path, monkeypatch, fake_embedder):
    monkeypatch.setattr(
        embedding, "build_embedder", lambda source: fake_embedder
    )
    source = _source(tmp_path, monkeypatch)
    _manual(source)
    executor = build_executor()

    output = executor.execute("/rag ingest --source docs --full")
    ok, data = executor.last_result
    assert ok is True
    assert data["results"][0]["mode"] == "full"
    assert "automate-result" in output

    raw = executor.execute("/rag search --query senha --source docs --json")
    assert raw.startswith("{")
    payload = json.loads(raw)
    assert payload["count"] >= 1
    assert payload["results"][0]["metadata"]["doc_type"] == "user"

    text = executor.execute("/rag search --query senha --source docs")
    assert text.startswith("```automate-result")
    assert "task: /rag search" in text
    assert "### 1." in text

    executor.execute("/rag reset --source docs")
    ok, data = executor.last_result
    assert ok is False
    assert data["requires"] == "--yes"
    assert source.has_index

    executor.execute("/rag reset --source docs --yes")
    ok, data = executor.last_result
    assert ok is True
    assert not source.has_index
    assert os.path.isfile(os.path.join(source.raw_dir, "user", "docs", "manuals", "manual.md"))


def test_reset_purge_raw_removes_raw_only_when_requested(tmp_path, monkeypatch):
    from automate_pack_rag.core import index

    source = _source(tmp_path, monkeypatch)
    _manual(source)
    assert os.path.isdir(source.raw_dir)

    index.reset(source)
    assert os.path.isdir(source.raw_dir)

    index.reset(source, purge_raw=True)
    assert not os.path.exists(source.raw_dir)


def test_list_check_reports_orphans_from_manifest(tmp_path, monkeypatch):
    from automate_pack_rag.core import incremental, index

    source = _source(tmp_path, monkeypatch)
    missing = os.path.join(source.raw_dir, "user", "docs", "manuals", "sumiu.md")
    incremental.save_manifest(source.processed_dir, {missing: {"sha256": "x"}})

    assert index.orphans(source) == [missing]


def test_ingest_publishes_progress(tmp_path, monkeypatch, fake_embedder):
    from automate.packs import progress

    monkeypatch.setattr(
        embedding, "build_embedder", lambda source: fake_embedder
    )
    source = _source(tmp_path, monkeypatch)
    _manual(source)
    lines = []
    progress.set_sink(lines.append)
    try:
        executor = build_executor()
        executor.execute("/rag ingest --source docs --full")
    finally:
        progress.clear_sink(lines.append)

    assert any("/rag docs:" in line for line in lines)
    assert any("arquivos" in line for line in lines)


def test_search_clipboard_copies_result_block(
    tmp_path, monkeypatch, fake_embedder
):
    from automate_pack_rag.core import output as rag_output

    monkeypatch.setattr(
        embedding, "build_embedder", lambda source: fake_embedder
    )
    source = _source(tmp_path, monkeypatch)
    _manual(source)
    executor = build_executor()
    executor.execute("/rag ingest --source docs")

    captured = {}

    def fake_copy(text):
        captured["text"] = text
        return True

    monkeypatch.setattr(rag_output, "copy_to_clipboard", fake_copy)

    executor.execute(
        "/rag search --query senha --source docs --clipboard"
    )
    ok, data = executor.last_result
    assert ok is True
    assert data["copied"] is True
    assert captured["text"].startswith("```automate-result")
    assert "task: /rag search" in captured["text"]
    assert "senha" in captured["text"]

    captured.clear()
    raw = executor.execute(
        "/rag search --query senha --source docs --json --clipboard"
    )
    assert raw.startswith("{")
    assert "task: /rag search" in captured["text"]


def test_list_shows_local_index(tmp_path, monkeypatch, fake_embedder):
    monkeypatch.setattr(
        embedding, "build_embedder", lambda source: fake_embedder
    )
    source = _source(tmp_path, monkeypatch)
    _manual(source)
    executor = build_executor()
    executor.execute("/rag ingest --source docs")

    output = executor.execute("/rag list")
    ok, data = executor.last_result
    assert ok is True
    assert "docs" in output
    assert "índice" in output
    assert data["sources"][0]["has_index"] is True


# ---------------------------------------------------------------------------
# Integração opcional do /mapper (o /rag não depende dele)
# ---------------------------------------------------------------------------
def test_mapper_rag_context_uses_the_registry():
    calls = []

    class FakeCommand:
        def execute(self, argv):
            calls.append(argv)
            return True, {
                "results": [
                    {
                        "page_content": "trecho do manual",
                        "metadata": {"filename": "manual.md"},
                    }
                ]
            }

    class FakeRegistry:
        def get(self, name):
            return FakeCommand() if name == "/rag" else None

    text = mapper_ask.rag_context(FakeRegistry(), "como funciona?", "docs")

    assert "### 1. manual.md" in text
    assert "trecho do manual" in text
    assert calls[0] == [
        "search",
        "--query",
        "como funciona?",
        "--source",
        "docs",
        "--json",
    ]


def test_mapper_rag_context_without_pack_or_registry():
    class EmptyRegistry:
        def get(self, name):
            return None

    assert "não registrado" in mapper_ask.rag_context(EmptyRegistry(), "q", "docs")
    assert "indisponível" in mapper_ask.rag_context(None, "q", "docs")


def test_mapper_budget_uses_the_base_rag_priority():
    sections = [
        ("rag:docs", "RAG", "x " * 4000),
        ("map", "Mapa", "mapa\n" * 40),
    ]

    text, usage = asking.fit_sections("p?", sections, 150)

    assert "## Mapa" in text
    assert "## RAG" not in text
    assert "rag:docs: omitido" in "\n".join(usage)

def test_import_tickets_ignores_attachment_outside_base(tmp_path, monkeypatch):
    from automate_pack_rag.core import ingest

    source = _source(tmp_path, monkeypatch)
    secret = tmp_path / "segredo.pdf"
    secret.write_bytes(b"%PDF-1.4 segredo")
    tickets = tmp_path / "tickets"
    tickets.mkdir()
    (tickets / "ok.pdf").write_bytes(b"%PDF-1.4 ok")
    (tickets / "tickets.json").write_text(
        json.dumps(
            [
                {
                    "id": "T-1",
                    "titulo": "x",
                    "anexos": [str(secret), "ok.pdf", "../segredo.pdf"],
                }
            ]
        ),
        encoding="utf-8",
    )

    result = ingest.import_files(source, str(tickets), "tickets")

    assert result.tickets == 1
    dest = (
        tmp_path
        / "data"
        / "raw"
        / "support"
        / "docs"
        / "tickets"
        / "anexos"
    )
    names = sorted(p.name for p in dest.iterdir()) if dest.is_dir() else []
    assert names == ["ok.pdf"]


def test_load_sources_nao_cria_workspace(tmp_path, monkeypatch):
    config = tmp_path / "automate.json"
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    monkeypatch.setenv("AUTOMATE_HOME", str(tmp_path / "home"))
    config.write_text(
        json.dumps({"rag": {"default": "docs", "sources": {"docs": {}}}}),
        encoding="utf-8",
    )

    loaded = rag_sources.load_sources()

    assert "docs" in loaded
    ws = tmp_path / "home" / "workspace" / "rag"
    assert not ws.exists()
