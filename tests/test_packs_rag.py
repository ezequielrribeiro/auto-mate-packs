"""Testes do pack ``/rag``: contrato, config, import, sync, search, serve e ask."""

from __future__ import annotations

import json
import os
import urllib.error
from types import SimpleNamespace

import pytest

from automate_pack_mapper import asking
from automate_pack_rag.core import client, ingest, prompt
from automate_pack_rag.core import serve as serve_core
from automate_pack_rag.core import sources as rag_sources
from automate_pack_mapper.handlers import ask as mapper_ask
from automate_pack_rag.handlers import ask as ask_handler
from automate.factory import build_executor


def _backend(tmp_path, **overrides) -> dict:
    backend = tmp_path / "backend"
    (backend / "data" / "raw").mkdir(parents=True, exist_ok=True)
    (backend / "main.py").write_text("# fake backend\n", encoding="utf-8")
    source = {
        "purpose": "teste",
        "api": "http://127.0.0.1:8111",
        "path": "backend",
        "python": ".venv/Scripts/python.exe",
    }
    source.update(overrides)
    return source


def configure(tmp_path, monkeypatch, sources=None, **extra):
    config = tmp_path / "automate.json"
    section = {
        "default": "docs",
        "workspace": str(tmp_path / "workspace"),
        "sources": sources if sources is not None else {"docs": _backend(tmp_path)},
    }
    section.update(extra)
    config.write_text(json.dumps({"version": 1, "rag": section}), encoding="utf-8")
    monkeypatch.setenv("AUTOMATE_CONFIG", str(config))
    return config


def _source(tmp_path, monkeypatch, **overrides):
    configure(tmp_path, monkeypatch, {"docs": _backend(tmp_path, **overrides)})
    return rag_sources.get_source()


# ---------------------------------------------------------------------------
# Contrato do pack
# ---------------------------------------------------------------------------
def test_pack_is_registered_with_the_contract_subcommands():
    executor = build_executor()

    assert "/rag" in executor.registry.all()
    usage = executor.execute("/rag --help")

    for sub in ("list", "import", "sync", "search", "serve", "ask"):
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
# Configuração multi-fonte
# ---------------------------------------------------------------------------
def test_sources_resolve_paths_and_doc_types(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch)

    items = rag_sources.load_sources()

    assert set(items) == {"docs"}
    source = items["docs"]
    assert source.api == "http://127.0.0.1:8111"
    assert source.path == os.path.abspath(tmp_path / "backend")
    assert source.python == os.path.abspath(
        tmp_path / "backend" / ".venv" / "Scripts" / "python.exe"
    )
    assert source.doc_type("manuals") == "user"
    assert source.doc_type("tickets") == "support"
    assert source.doc_type("desconhecido") == "tech"
    assert source.inbox == os.path.abspath(
        tmp_path / "workspace" / "sources" / "docs" / "inbox"
    )
    assert rag_sources.get_source().name == "docs"


def test_multiple_sources_require_explicit_choice(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {"docs": _backend(tmp_path), "legacy": {"api": "http://127.0.0.1:8112"}},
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
    source = _source(tmp_path, monkeypatch)
    origin = tmp_path / "origem"
    (origin / "sub").mkdir(parents=True)
    (origin / "__pycache__").mkdir()
    (origin / "a.md").write_text("manual", encoding="utf-8")
    (origin / "sub" / "b.txt").write_text("texto", encoding="utf-8")
    (origin / "c.bin").write_text("ignorado", encoding="utf-8")
    (origin / "__pycache__" / "x.md").write_text("cache", encoding="utf-8")

    result = ingest.import_files(source, str(origin), "manuals")

    assert result.count == 2
    assert result.skipped == 1
    assert (tmp_path / "workspace" / "sources" / "docs" / "inbox" / "manuals" / "a.md").is_file()
    assert (
        tmp_path
        / "workspace"
        / "sources"
        / "docs"
        / "inbox"
        / "manuals"
        / "sub"
        / "b.txt"
    ).is_file()


def test_import_rejects_the_staging_itself(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    os.makedirs(source.inbox)

    with pytest.raises(rag_sources.RagConfigError, match="staging"):
        ingest.import_files(source, source.inbox, "manuals")


def test_import_converts_tickets_json_to_markdown(tmp_path, monkeypatch):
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
                        {"autor": "ana", "data": "2026-01-01", "texto": "reproduzido"}
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )

    result = ingest.import_files(source, str(tickets), "tickets")

    assert result.tickets == 1
    target = tmp_path / "workspace" / "sources" / "docs" / "inbox" / "tickets" / "T-1.md"
    text = target.read_text(encoding="utf-8")
    assert "## Descrição" in text
    assert "O botão não responde" in text
    assert "ana" in text


# ---------------------------------------------------------------------------
# Publicação e ingestão
# ---------------------------------------------------------------------------
def test_publish_mirrors_staging_by_doc_type(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    inbox = tmp_path / "workspace" / "sources" / "docs" / "inbox"
    (inbox / "manuals").mkdir(parents=True)
    (inbox / "tickets").mkdir(parents=True)
    (inbox / "manuals" / "a.md").write_text("manual", encoding="utf-8")
    (inbox / "tickets" / "T-1.md").write_text("ticket", encoding="utf-8")

    result = ingest.publish(source)

    raw = tmp_path / "backend" / "data" / "raw"
    assert result.count == 2
    assert (raw / "user" / "docs" / "manuals" / "a.md").is_file()
    assert (raw / "support" / "docs" / "tickets" / "T-1.md").is_file()

    stale = raw / "support" / "docs" / "tickets" / "antigo.md"
    stale.write_text("velho", encoding="utf-8")
    (inbox / "tickets" / "T-1.md").unlink()

    ingest.publish(source)

    assert not stale.exists()


def test_sync_runs_main_ingest(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    inbox = tmp_path / "workspace" / "sources" / "docs" / "inbox" / "manuals"
    inbox.mkdir(parents=True)
    (inbox / "a.md").write_text("manual", encoding="utf-8")

    calls = {}

    def fake_run(command, **kwargs):
        calls["command"] = command
        calls["cwd"] = kwargs.get("cwd")
        calls["env"] = kwargs.get("env")
        return SimpleNamespace(returncode=0, stdout="ingest ok", stderr="")

    monkeypatch.setattr(ingest.subprocess, "run", fake_run)

    result = ingest.sync(source, full=True)

    assert result.success is True
    assert result.published == 1
    assert calls["command"] == [
        source.python,
        "main.py",
        "ingest",
        "--full",
    ]
    assert calls["cwd"] == source.path
    assert calls["env"]["PYTHONIOENCODING"] == "utf-8"


def test_sync_without_local_backend_is_actionable(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch, path="", python="")

    with pytest.raises(rag_sources.RagConfigError, match="backend local"):
        ingest.sync(source)


# ---------------------------------------------------------------------------
# Cliente HTTP
# ---------------------------------------------------------------------------
def test_search_posts_the_expected_payload(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    captured = {}

    def fake_request(url, payload=None, timeout=60.0):
        captured["url"] = url
        captured["payload"] = payload
        return {"results": [{"page_content": "trecho"}], "count": 1, "doc_type_used": "tech"}

    monkeypatch.setattr(client, "_request_json", fake_request)

    payload = client.search(source, "login", top_k=3, doc_type="tech")

    assert captured["url"] == "http://127.0.0.1:8111/api/search"
    assert captured["payload"] == {"query": "login", "doc_type": "tech", "top_k": 3}
    assert payload["count"] == 1


def test_search_rejects_empty_query(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)

    with pytest.raises(client.RagClientError, match="consulta vazia"):
        client.search(source, "   ")


def test_search_503_points_to_sync(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)

    def fake_request(url, payload=None, timeout=60.0):
        raise urllib.error.HTTPError(url, 503, "sem indice", None, None)

    monkeypatch.setattr(client, "_request_json", fake_request)

    with pytest.raises(client.RagClientError, match="rag sync"):
        client.search(source, "login")


def test_search_network_error_points_to_serve(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)

    def fake_request(url, payload=None, timeout=60.0):
        raise urllib.error.URLError("recusado")

    monkeypatch.setattr(client, "_request_json", fake_request)

    with pytest.raises(client.RagClientError, match="rag serve"):
        client.search(source, "login")


def test_search_json_output_is_valid_json(tmp_path, monkeypatch):
    _source(tmp_path, monkeypatch)
    monkeypatch.setattr(
        client,
        "search",
        lambda source, query, **kwargs: {
            "count": 1,
            "doc_type_used": "tech",
            "results": [{"page_content": "[trecho]", "metadata": {}}],
        },
    )
    executor = build_executor()

    output = executor.execute("/rag search --query login --json")

    assert output.startswith("{"), output
    payload = json.loads(output)
    assert payload["count"] == 1
    assert payload["results"][0]["page_content"] == "[trecho]"


# ---------------------------------------------------------------------------
# Serviço
# ---------------------------------------------------------------------------
def test_serve_status_reports_health(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    monkeypatch.setattr(
        serve_core,
        "health_at",
        lambda api, timeout=2.0: (True, {"status": "ok", "chunks": 12}),
    )

    result = serve_core.status(source)

    assert result.success is True
    assert result.running is True
    assert "rodando" in result.message
    assert "chunks" in result.details


def test_serve_status_reports_stopped(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch)
    monkeypatch.setattr(
        serve_core, "health_at", lambda api, timeout=2.0: (False, "recusado")
    )

    result = serve_core.status(source)

    assert result.success is True
    assert "parada" in result.message


def test_serve_start_requires_a_local_backend(tmp_path, monkeypatch):
    source = _source(tmp_path, monkeypatch, path="", python="")
    monkeypatch.setattr(serve_core, "is_healthy_at", lambda api, timeout=2.0: False)

    with pytest.raises(rag_sources.RagConfigError, match="backend local"):
        serve_core.start(source)


# ---------------------------------------------------------------------------
# Prompt e integração com o /mapper
# ---------------------------------------------------------------------------
def test_ask_splits_rag_and_mapper_contexts():
    mapper, rag, ignored = ask_handler.split_contexts("map,db,rag:docs,rag:,foo")

    assert mapper == ["map", "db"]
    assert rag == ["docs"]
    assert ignored == ["foo"]


def test_ask_rejects_an_explicit_unknown_source(tmp_path, monkeypatch):
    _source(tmp_path, monkeypatch)

    ok, data = ask_handler.ask("q?", "nao-existe", None, None, True)

    assert ok is False
    assert "desconhecida" in data["error"]


def test_ask_combines_rag_hits_and_mapper_context(tmp_path, monkeypatch, capsys):
    _source(tmp_path, monkeypatch)

    monkeypatch.setattr(
        ask_handler.client,
        "search",
        lambda source, question, **kwargs: {
            "count": 1,
            "doc_type_used": "user",
            "results": [
                {
                    "page_content": "trecho do manual",
                    "metadata": {"filename": "manual.md"},
                }
            ],
        },
    )

    calls = []

    class FakeCommand:
        def execute(self, argv):
            calls.append(argv)
            print("Pergunta: como funciona?\n\n## Mapa do código\n\nconteudo do mapa")
            return True, {}

    class FakeRegistry:
        def get(self, name):
            return FakeCommand() if name == "/mapper" else None

    ok, data = ask_handler.ask(
        "como funciona?",
        "docs",
        "map",
        3000,
        True,
        registry=FakeRegistry(),
    )

    output = capsys.readouterr().out
    assert ok is True
    assert data["copied"] is False
    assert "Trechos recuperados (RAG: docs)" in output
    assert "trecho do manual" in output
    assert "Contexto do mapper (map)" in output
    assert "conteudo do mapa" in output
    assert calls[0] == [
        "ask",
        "--question",
        "como funciona?",
        "--context",
        "map",
        "--no-clipboard",
    ]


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


def test_prompt_fit_sections_reports_usage():
    text, usage = prompt.fit_sections(
        "p?",
        [("rag", "RAG", "trecho\n" * 10), ("map", "Mapa", "mapa\n" * 10)],
        None,
    )

    assert "## RAG" in text and "## Mapa" in text
    assert any(line.startswith("rag:") for line in usage)
