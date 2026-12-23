import json

from automate_pack_mapper.tasks import db
from automate_pack_mapper.core.task_types import TaskContext


def test_db_query_rejects_update():
    result = db.handle_query(None, {"sql": "UPDATE tb_alugueis SET st = 2"})
    assert result.success is False
    assert result.status == "denied"


def test_db_query_rejects_delete():
    result = db.handle_query(None, {"sql": "DELETE FROM tb_alugueis"})
    assert result.success is False
    assert result.status == "denied"


def test_db_query_rejects_drop():
    result = db.handle_query(None, {"sql": "DROP TABLE tb_alugueis"})
    assert result.success is False
    assert result.status == "denied"


def test_db_schema_includes_code_links(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "knowledge" / "db").mkdir(parents=True)
    catalog = {
        "tables": [
            {
                "name": "tb_x",
                "engine": "InnoDB",
                "comment": None,
                "approx_rows": None,
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                        "nullable": False,
                        "default": None,
                        "key": "PRI",
                        "comment": None,
                    }
                ],
                "indexes": [],
                "foreign_keys": [],
            }
        ]
    }
    (workspace / "knowledge" / "db" / "schema-catalog.json").write_text(
        json.dumps(catalog), encoding="utf-8"
    )

    links_dir = workspace / "knowledge" / "links"
    links_dir.mkdir(parents=True)
    (links_dir / "code-db-links.json").write_text(
        json.dumps(
            [
                {
                    "file": "app.php",
                    "line": 10,
                    "symbol": "salvar()",
                    "table": "tb_x",
                    "operation": "write",
                    "statement_kind": "UPDATE",
                    "confidence": "parsed",
                    "snippet": "UPDATE tb_x SET id = 1",
                }
            ]
        ),
        encoding="utf-8",
    )
    (links_dir / "fk-inferred.json").write_text(
        json.dumps(
            [
                {
                    "table": "tb_x",
                    "columns": ["id_y"],
                    "ref_table": "tb_y",
                    "ref_columns": ["id"],
                    "origin": "inferred",
                    "evidence": ["app.php:10"],
                }
            ]
        ),
        encoding="utf-8",
    )

    ctx = TaskContext(
        config={}, workspace=str(workspace), run_dir=str(tmp_path / "run")
    )
    result = db.handle_schema(ctx, {"table": "tb_x"})

    assert result.success
    assert "## Vínculos no código" in result.details
    assert "app.php:10" in result.details
    assert "salvar()" in result.details
    assert "tb_x.id_y" in result.details


# ---------------------------------------------------------------------------
# db:query somente leitura (defesa contra bypass do sqlglot)
# ---------------------------------------------------------------------------
def _live_ctx(tmp_path, legacy=None):
    base = {"stack": "php-mysql", "db_container": "mysql", "db_name": "app"}
    base.update(legacy or {})
    return TaskContext(
        config={"legacy": base},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )


def test_db_query_blocks_mysql_executable_comment(tmp_path):
    ctx = _live_ctx(tmp_path)
    result = db.handle_query(ctx, {"sql": "SELECT 1 /*!50000 ; DROP TABLE users */"})

    assert result.success is False
    assert result.status == "denied"
    assert "coment" in result.summary


def test_db_query_blocks_write_inside_cte(tmp_path):
    ctx = _live_ctx(tmp_path, {"stack": "ruby-postgres"})
    result = db.handle_query(
        ctx, {"sql": "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d"}
    )

    assert result.success is False
    assert result.status == "denied"


def test_db_query_blocks_dangerous_functions(tmp_path):
    pg = _live_ctx(tmp_path, {"stack": "ruby-postgres"})
    for sql in (
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT lo_import('/etc/passwd')",
        "SELECT pg_sleep(10)",
    ):
        result = db.handle_query(pg, {"sql": sql})
        assert result.success is False and result.status == "denied", sql

    mysql = _live_ctx(tmp_path)
    for sql in ("SELECT SLEEP(10)", "SELECT LOAD_FILE('/etc/passwd')"):
        result = db.handle_query(mysql, {"sql": sql})
        assert result.success is False and result.status == "denied", sql


def test_db_query_limit_checks_ast_not_substring(tmp_path, monkeypatch):
    from automate_pack_mapper.core.runner import ProcessResult

    ctx = _live_ctx(tmp_path)
    captured = []

    def fake_run(cmd, timeout=60, **kwargs):
        captured.append(cmd)
        return ProcessResult(0, "1\n", "")

    monkeypatch.setattr(db, "run_process", fake_run)

    def script_for(sql, limit=7):
        captured.clear()
        result = db.handle_query(ctx, {"sql": sql, "limit": limit})
        assert result.success, result.details
        return next(part for part in captured[-1] if "START TRANSACTION" in part)

    subquery = "SELECT * FROM t WHERE EXISTS (SELECT 1 FROM u LIMIT 1)"
    assert "LIMIT 7; ROLLBACK;" in script_for(subquery)

    literal = "SELECT 'sem limit' AS x FROM t"
    assert "LIMIT 7; ROLLBACK;" in script_for(literal)

    own = "SELECT * FROM t LIMIT 3"
    script = script_for(own)
    assert "LIMIT 3; ROLLBACK;" in script
    assert "LIMIT 7" not in script

    assert "LIMIT 7; ROLLBACK;" in script_for("SELECT 1; SELECT 2")


def test_db_query_uses_read_only_session(tmp_path, monkeypatch):
    from automate_pack_mapper.core.runner import ProcessResult

    ctx = _live_ctx(tmp_path)
    captured = []

    def fake_run(cmd, timeout=60, **kwargs):
        captured.append(cmd)
        return ProcessResult(0, "1\n", "")

    monkeypatch.setattr(db, "run_process", fake_run)
    result = db.handle_query(ctx, {"sql": "SELECT 1"})

    assert result.success, result.details
    cmd = captured[-1]
    # A flag -e pode ser do docker (MYSQL_PWD) ou do mysql; procura o script.
    assert any("START TRANSACTION READ ONLY" in part and "ROLLBACK" in part for part in cmd)

    pg = _live_ctx(tmp_path, {"stack": "ruby-postgres", "db_container": "pg", "db_name": "legacy"})
    captured.clear()
    result = db.handle_query(pg, {"sql": "SELECT 1"})
    assert result.success, result.details
    assert "PGOPTIONS=-c default_transaction_read_only=on" in captured[-1]
