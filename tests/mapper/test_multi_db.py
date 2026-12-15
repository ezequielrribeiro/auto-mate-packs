"""Suporte a múltiplos bancos/schemas no mapper."""

import json
import os
from types import SimpleNamespace

import pytest

from automate_pack_mapper import briefing, db_store, graphdb, ops
from automate_pack_mapper.core import config
from automate_pack_mapper.core.databases import (
    database_dialect,
    normalize_databases,
    resolve_database,
)
from automate_pack_mapper.core.runner import ProcessResult
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.handlers.ask import db_context
from automate_pack_mapper.tasks import db, links


def _dump(tmp_path, name, sql):
    target = tmp_path / name
    target.write_text(sql, encoding="utf-8")
    return target


def _ctx(tmp_path, legacy):
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    return TaskContext(
        config={"legacy": {"repo_path": str(repo), **legacy}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )


def _multi_ctx(tmp_path):
    dump_a = _dump(
        tmp_path,
        "a.sql",
        "CREATE TABLE tb_shared (id int PRIMARY KEY, nome varchar(40));\n"
        "CREATE TABLE tb_a (id int PRIMARY KEY);\n",
    )
    dump_b = _dump(
        tmp_path,
        "b.sql",
        "CREATE TABLE tb_shared (codigo int PRIMARY KEY, valor int);\n"
        "CREATE TABLE tb_b (id int PRIMARY KEY);\n",
    )
    ctx = _ctx(
        tmp_path,
        {
            "stack": "php-mysql",
            "db_container": "mysql_box",
            "databases": {
                "rotacar": {"db_name": "rotacar", "schema_dump": str(dump_a)},
                "financeiro": {
                    "db_name": "financeiro",
                    "schema_dump": str(dump_b),
                },
            },
        },
    )
    return ctx, dump_a, dump_b


def test_normalize_single_legacy_is_unchanged(tmp_path):
    dump = tmp_path / "schema.sql"
    entries = normalize_databases(
        {
            "legacy": {
                "stack": "php-mysql",
                "db_name": "rotacar",
                "db_container": "box",
                "schema_dump": str(dump),
            }
        }
    )

    assert len(entries) == 1
    entry = entries[0]
    assert entry["key"] == "rotacar"
    assert entry["db_name"] == "rotacar"
    assert entry["container"] == "box"
    assert entry["dump"] == os.path.abspath(str(dump))
    assert entry["is_default"] is True
    assert database_dialect({"legacy": {"stack": "php-mysql"}}, entry) == "mysql"


def test_normalize_adds_implicit_primary_and_inherits_defaults(tmp_path):
    cfg = {
        "legacy": {
            "stack": "php-mysql",
            "db_name": "rotacar",
            "schema_dump": "rotacar.sql",
            "db_container": "box",
            "databases": {
                "financeiro": {
                    "db_name": "fin",
                    "schema_dump": "fin.sql",
                    "db_dialect": "postgres",
                }
            },
        }
    }
    entries = normalize_databases(cfg)
    keys = [entry["key"] for entry in entries]

    assert keys == ["rotacar", "financeiro"]
    assert entries[0]["is_default"] is True
    assert entries[1]["db_name"] == "fin"
    assert entries[1]["container"] == "box"
    assert entries[1]["dialect"] == "postgres"
    assert entries[1]["dump"].endswith("fin.sql")
    assert resolve_database(cfg, "fin")["key"] == "financeiro"
    with pytest.raises(ValueError, match="banco desconhecido"):
        resolve_database(cfg, "nao_existe")


def test_snapshot_multi_dumps_writes_per_database_and_index(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)

    result = db.handle_snapshot(ctx, {})

    assert result.success, result.details
    db_dir = tmp_path / "ws" / "knowledge" / "db"
    rotacar = json.loads(
        (db_dir / "rotacar" / "schema-catalog.json").read_text(encoding="utf-8")
    )
    financeiro = json.loads(
        (db_dir / "financeiro" / "schema-catalog.json").read_text(encoding="utf-8")
    )
    assert {table["name"] for table in rotacar["tables"]} == {"tb_shared", "tb_a"}
    assert {table["name"] for table in financeiro["tables"]} == {
        "tb_shared",
        "tb_b",
    }
    assert (db_dir / "rotacar" / "tables" / "tb_a.md").is_file()
    assert (db_dir / "financeiro" / "tables" / "tb_b.md").is_file()
    index = json.loads((db_dir / "schema-catalog.json").read_text(encoding="utf-8"))
    assert index["schema"] == "mapper.db-index.v1"
    assert [item["name"] for item in index["databases"]] == [
        "rotacar",
        "financeiro",
    ]
    assert index["databases"][0]["default"] is True
    assert "2 banco(s)" in result.summary


def test_snapshot_shared_dump_separates_use_schemas(tmp_path):
    dump = _dump(
        tmp_path,
        "shared.sql",
        "USE rotacar;\nCREATE TABLE tb_r (id int PRIMARY KEY);\n"
        "USE financeiro;\nCREATE TABLE tb_f (id int PRIMARY KEY);\n",
    )
    ctx = _ctx(
        tmp_path,
        {
            "stack": "php-mysql",
            "databases": {
                "rotacar": {"db_name": "rotacar", "schema_dump": str(dump)},
                "financeiro": {"db_name": "financeiro", "schema_dump": str(dump)},
            },
        },
    )

    result = db.handle_snapshot(ctx, {})

    assert result.success, result.details
    catalogs = db_store.load_catalogs(ctx)
    assert {t["name"] for t in catalogs["rotacar"]["tables"]} == {"tb_r"}
    assert {t["name"] for t in catalogs["financeiro"]["tables"]} == {"tb_f"}


def test_snapshot_targets_one_database(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)

    result = db.handle_snapshot(ctx, {"database": "financeiro"})

    assert result.success, result.details
    db_dir = tmp_path / "ws" / "knowledge" / "db"
    assert not (db_dir / "rotacar" / "schema-catalog.json").exists()
    assert (db_dir / "financeiro" / "schema-catalog.json").is_file()
    index = json.loads((db_dir / "schema-catalog.json").read_text(encoding="utf-8"))
    assert [item["name"] for item in index["databases"]] == ["financeiro"]


def test_schema_resolves_database_and_reports_ambiguity(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)
    assert db.handle_snapshot(ctx, {}).success

    ambiguous = db.handle_schema(ctx, {"table": "tb_shared"})
    assert ambiguous.success is False
    assert "ambígua" in ambiguous.summary

    by_param = db.handle_schema(ctx, {"table": "tb_shared", "database": "financeiro"})
    assert by_param.success
    assert "# Tabela: financeiro.tb_shared" in by_param.details
    assert "valor" in by_param.details

    by_ref = db.handle_schema(ctx, {"table": "rotacar.tb_shared"})
    assert by_ref.success
    assert "nome" in by_ref.details


def test_links_schema_aware_and_fk_inference_per_database(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)
    assert db.handle_snapshot(ctx, {}).success
    repo = tmp_path / "repo"
    (repo / "app.php").write_text(
        "<?php\n"
        '$a = "SELECT a.id FROM rotacar.tb_shared a '
        "JOIN financeiro.tb_itens i ON i.id_shared = a.id\";\n"
        '$b = "SELECT codigo FROM tb_shared";\n'
        '$c = "SELECT 1 FROM {$this->db}.tb_x";\n'
        '$d = "SELECT valor FROM financeiro.tb_shared";\n',
        encoding="utf-8",
    )

    result = links.handle(ctx, {})

    assert result.success, result.details
    data = json.loads(
        (tmp_path / "ws" / "knowledge" / "links" / "code-db-links.json").read_text(
            encoding="utf-8"
        )
    )
    rotacar_shared = [
        item
        for item in data
        if item["table"] == "tb_shared" and item.get("database") == "rotacar"
    ]
    financeiro_items = [
        item
        for item in data
        if item["table"] == "tb_itens" and item.get("database") == "financeiro"
    ]
    assert rotacar_shared
    assert financeiro_items
    assert any(item["file"] == "app.php" for item in rotacar_shared)
    # unqualified usa o banco padrão (rotacar)
    assert any(
        item.get("schema") is None and item.get("database") == "rotacar"
        for item in data
        if item["table"] == "tb_shared"
    )
    schema_ref = next(item for item in data if item["table"] == "tb_x")
    assert schema_ref["schema_ref"] == "$this->db"
    assert "database" not in schema_ref

    fks = json.loads(
        (tmp_path / "ws" / "knowledge" / "links" / "fk-inferred.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(
        fk["table"] == "tb_itens"
        and fk.get("database") == "financeiro"
        and fk["ref_table"] == "tb_shared"
        and fk.get("ref_database") == "rotacar"
        for fk in fks
    )

    tables_dir = tmp_path / "ws" / "knowledge" / "links" / "tables"
    assert (tables_dir / "rotacar" / "tb_shared.md").is_file()
    # markdown qualificado
    md = (tables_dir / "rotacar" / "tb_shared.md").read_text(encoding="utf-8")
    assert "# Vínculos: rotacar.tb_shared" in md

    # store e brief com identidade (banco, tabela)
    ops_fin = graphdb.impact_by_table(ctx, "tb_shared", database="financeiro")
    assert ops_fin
    assert all(row["database"] == "financeiro" for row in ops_fin)
    packet = briefing.build(ctx, {"table": "financeiro.tb_shared"})
    assert packet["anchor"]["database"] == "financeiro"
    assert packet["impact"]["tables"][0]["name"] == "financeiro.tb_shared"
    unfiltered = briefing.build(ctx, {"table": "tb_shared"})
    assert {item["name"] for item in unfiltered["impact"]["tables"]} == {
        "financeiro.tb_shared",
        "rotacar.tb_shared",
    }


def test_db_schema_links_section_filters_database(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)
    assert db.handle_snapshot(ctx, {}).success
    repo = tmp_path / "repo"
    (repo / "app.php").write_text(
        '<?php\n$sql = "UPDATE financeiro.tb_shared SET valor=1";\n',
        encoding="utf-8",
    )
    assert links.handle(ctx, {}).success

    rotacar_schema = db.handle_schema(ctx, {"table": "rotacar.tb_shared"})
    financeiro_schema = db.handle_schema(ctx, {"table": "financeiro.tb_shared"})
    assert rotacar_schema.success and financeiro_schema.success
    assert "## Vínculos no código" not in rotacar_schema.details
    assert "## Vínculos no código" in financeiro_schema.details
    assert "app.php" in financeiro_schema.details


def test_db_query_selects_database_and_rejects_cross_container(
    tmp_path, monkeypatch
):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)
    assert db.handle_snapshot(ctx, {}).success
    captured = []

    def fake_run(cmd, timeout=60, **kwargs):
        captured.append(cmd)
        return ProcessResult(0, "1\n", "")

    monkeypatch.setattr(db, "run_process", fake_run)

    result = db.handle_query(
        ctx, {"sql": "SELECT codigo FROM tb_shared", "database": "financeiro"}
    )
    assert result.success, result.details
    assert "financeiro" in captured[-1]
    assert "banco: financeiro" in result.summary

    ctx.config["legacy"]["databases"]["financeiro"]["db_container"] = "outro_box"
    denied = db.handle_query(
        ctx, {"sql": "SELECT * FROM financeiro.tb_shared", "database": "rotacar"}
    )
    assert denied.success is False
    assert denied.status == "denied"
    assert "--database financeiro" in denied.summary


def test_ask_context_lists_databases(tmp_path):
    ctx, _dump_a, _dump_b = _multi_ctx(tmp_path)
    assert db.handle_snapshot(ctx, {}).success
    engine = SimpleNamespace(
        workspace=str(tmp_path / "ws"), config=ctx.config
    )

    text = db_context(engine)

    assert "## Banco: rotacar" in text
    assert "## Banco: financeiro" in text
    assert "### rotacar.tb_a" in text
    assert "### financeiro.tb_b" in text


def test_install_database_flags_write_nested_config(tmp_path):
    values = ops._install_overrides(
        database="financeiro",
        db_name="fin",
        db_container="box",
        schema_dump="C:/dumps/fin.sql",
        db_dialect="postgres",
        repo="C:/projetos/app",
    )

    assert values["legacy"]["repo_path"] == os.path.abspath("C:/projetos/app")
    entry = values["legacy"]["databases"]["financeiro"]
    assert entry["db_name"] == "fin"
    assert entry["db_container"] == "box"
    assert entry["db_dialect"] == "postgres"
    assert entry["schema_dump"] == os.path.abspath("C:/dumps/fin.sql")
    assert "db_name" not in values["legacy"]


def test_parse_assignment_normalizes_nested_schema_dump():
    key, value = config.parse_assignment(
        "legacy.databases.financeiro.schema_dump=C:/dumps/fin.sql"
    )

    assert key == "legacy.databases.financeiro.schema_dump"
    assert value == os.path.abspath("C:/dumps/fin.sql")


def test_graph_migration_from_single_db_schema(tmp_path):
    import sqlite3

    ctx = _ctx(tmp_path, {})
    path = graphdb.db_path(ctx)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE tables (name TEXT PRIMARY KEY);"
        "INSERT INTO tables(name) VALUES('tb_old');"
        "CREATE TABLE table_ops (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " table_name TEXT NOT NULL, file_path TEXT NOT NULL, line INTEGER,"
        " op TEXT, access TEXT, sql TEXT, symbol TEXT, confidence TEXT);"
        "INSERT INTO table_ops(table_name, file_path, line, op, access)"
        " VALUES('tb_old', 'a.php', 1, 'read', 'read');"
        "CREATE TABLE fk_inferred (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " from_table TEXT NOT NULL, to_table TEXT NOT NULL, columns_json TEXT,"
        " ref_columns_json TEXT, evidence TEXT, confidence TEXT);"
    )
    conn.commit()
    conn.close()

    migrated = graphdb.connect(ctx)
    try:
        tables = [dict(row) for row in migrated.execute("SELECT * FROM tables")]
        ops_rows = [dict(row) for row in migrated.execute("SELECT * FROM table_ops")]
        fk_cols = {
            row[1] for row in migrated.execute("PRAGMA table_info(fk_inferred)")
        }
    finally:
        migrated.close()

    assert tables == [{"database": "", "name": "tb_old"}]
    assert ops_rows[0]["database"] == ""
    assert "from_database" in fk_cols
    assert "to_database" in fk_cols
