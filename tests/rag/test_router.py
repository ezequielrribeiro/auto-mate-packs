"""Testes do roteador de domínio."""

from __future__ import annotations

from automate_pack_rag.core.router import route_query


def test_query_router_tech_domain():
    filter_meta = route_query("Como corrigir um bug no código PHP?")
    assert "tech" in filter_meta["doc_type"]
    assert "user" not in filter_meta["doc_type"]


def test_query_router_user_domain():
    filter_meta = route_query("Como usar o manual de login passo a passo?")
    assert "user" in filter_meta["doc_type"]
    assert "support" in filter_meta["doc_type"]


def test_query_router_mixed_domain():
    assert "doc_type" in route_query("Qual a função para login?")


def test_query_router_python_routes_to_tech():
    for query in [
        "Como importar um módulo python?",
        "Erro de sintaxe no script python",
        "O que significa async await nesse código?",
    ]:
        filter_meta = route_query(query)
        assert "tech" in filter_meta.get("doc_type", []), query
        assert "user" not in filter_meta["doc_type"], query


def test_query_router_javascript_routes_to_tech():
    for query in [
        "Bug no javascript do node_modules",
        "Como estruturar uma função javascript",
        "npm install falhou, o que faço?",
    ]:
        filter_meta = route_query(query)
        assert "tech" in filter_meta.get("doc_type", []), query
        assert "user" not in filter_meta["doc_type"], query
