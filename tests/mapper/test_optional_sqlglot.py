"""sqlglot é opcional: code:* funciona; db:* avisa e db:links degrada."""

from automate_pack_mapper.tasks import db, links


def test_db_snapshot_unavailable_without_sqlglot(monkeypatch):
    monkeypatch.setattr(db, "sqlglot", None)

    result = db.handle_snapshot(None, {})

    assert result.success is False
    assert result.status == "unavailable"
    assert "sqlglot" in result.summary
    assert "pip install sqlglot" in (result.details or "")


def test_db_query_unavailable_without_sqlglot(monkeypatch):
    monkeypatch.setattr(db, "sqlglot", None)

    result = db.handle_query(None, {"sql": "SELECT 1"})

    assert result.success is False
    assert result.status == "unavailable"
    assert "sqlglot" in result.summary


def test_db_schema_still_works_from_catalog_without_sqlglot(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "knowledge" / "db").mkdir(parents=True)
    (workspace / "knowledge" / "db" / "schema-catalog.json").write_text(
        '{"tables": [{"name": "tb_x", "engine": "InnoDB", "columns": [], '
        '"indexes": [], "foreign_keys": []}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(db, "sqlglot", None)

    ctx = type("Ctx", (), {"config": {}, "workspace": str(workspace)})()
    result = db.handle_schema(ctx, {"table": "tb_x"})

    assert result.success is True
    assert "tb_x" in result.summary


def test_db_links_falls_back_to_heuristic_without_sqlglot(monkeypatch):
    monkeypatch.setattr(links, "sqlglot", None)
    links._parse_cached.cache_clear()

    entries, confidence, statements = links._analyze_sql("SELECT * FROM tb_clientes")

    assert confidence == "heuristic"
    assert statements is None
    assert ("tb_clientes", "read", "SELECT", "") in entries


def test_replace_is_write_without_sqlglot(monkeypatch):
    monkeypatch.setattr(links, "sqlglot", None)
    links._parse_cached.cache_clear()

    entries, confidence, statements = links._analyze_sql(
        "REPLACE INTO tb_clientes (nome) VALUES ('x')"
    )

    assert confidence == "heuristic"
    assert statements is None
    assert ("tb_clientes", "write", "REPLACE", "") in entries

    entries, _confidence, _statements = links._analyze_sql("REPLACE tb_clientes SET nome='x'")

    assert ("tb_clientes", "write", "REPLACE", "") in entries
