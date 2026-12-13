import json
import logging

from automate_pack_mapper.tasks import links
from automate_pack_mapper.core.task_types import TaskContext


def _context(tmp_path, extra_files=None, skeleton=None):
    repo = tmp_path / "repo"
    repo.mkdir()
    files = {
        "pedido.php": (
            "<?php\n"
            '$sql = "SELECT * FROM tb_pedidos p JOIN tb_clientes c ON c.id_cli = p.id_cli";\n'
        ),
        "includes.php": "<?php\nrequire_once __DIR__ . '/config.php';\n",
    }
    files.update(extra_files or {})
    for name, content in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    workspace = tmp_path / "ws"
    (workspace / "knowledge" / "db").mkdir(parents=True)
    catalog = {
        "tables": [
            {
                "name": "tb_clientes",
                "columns": [{"name": "id_cli", "key": "PRI"}],
                "indexes": [],
            },
            {
                "name": "tb_pedidos",
                "columns": [{"name": "id_cli", "key": None}],
                "indexes": [],
            },
        ]
    }
    (workspace / "knowledge" / "db" / "schema-catalog.json").write_text(
        json.dumps(catalog), encoding="utf-8"
    )

    if skeleton is not None:
        skeleton_dir = workspace / "knowledge" / "skeleton"
        skeleton_dir.mkdir(parents=True)
        (skeleton_dir / "project.json").write_text(json.dumps(skeleton), encoding="utf-8")

    return TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(workspace),
        run_dir=str(tmp_path / "run"),
    )


def _links(tmp_path):
    return json.loads(
        (tmp_path / "ws" / "knowledge" / "links" / "code-db-links.json").read_text(
            encoding="utf-8"
        )
    )


def _by_table(items, table):
    return [item for item in items if item["table"] == table]


def test_db_links_extracts_tables(tmp_path):
    ctx = _context(tmp_path)
    result = links.handle(ctx, {})

    assert result.success
    tables = {item["table"] for item in _links(tmp_path)}
    assert "tb_pedidos" in tables
    assert "tb_clientes" in tables


def test_db_links_infers_fk_from_join(tmp_path):
    ctx = _context(tmp_path)
    links.handle(ctx, {})

    fks = json.loads(
        (tmp_path / "ws" / "knowledge" / "links" / "fk-inferred.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(
        fk["table"] == "tb_pedidos" and fk["ref_table"] == "tb_clientes"
        for fk in fks
    )


def test_db_links_extracts_includes(tmp_path):
    ctx = _context(tmp_path)
    links.handle(ctx, {})

    includes = json.loads(
        (tmp_path / "ws" / "knowledge" / "links" / "includes.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(item["target"] == "/config.php" for item in includes)


def test_insert_with_column_list_is_write_only(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "insert.php": (
                "<?php\n"
                '$sql = "INSERT INTO tb_nf (id_cli, total) VALUES (1, 2)";\n'
            )
        },
    )
    links.handle(ctx, {})

    entries = {(item["operation"], item["statement_kind"]) for item in _by_table(_links(tmp_path), "tb_nf")}
    assert entries == {("write", "INSERT")}


def test_update_target_is_write_and_join_is_read(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "update.php": (
                "<?php\n"
                '$sql = "UPDATE tb_nf n JOIN tb_extra e ON e.id_cli = n.id_cli '
                'SET n.st = 2";\n'
            )
        },
    )
    links.handle(ctx, {})

    links_data = _links(tmp_path)
    nf = {(item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_nf")}
    extra = {(item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_extra")}
    assert nf == {("write", "UPDATE")}
    assert extra == {("read", "UPDATE")}


def test_delete_target_is_write(tmp_path):
    ctx = _context(
        tmp_path,
        {"delete.php": '<?php\n$sql = "DELETE FROM tb_nf WHERE id = 1";\n'},
    )
    links.handle(ctx, {})

    entries = {(item["operation"], item["statement_kind"]) for item in _by_table(_links(tmp_path), "tb_nf")}
    assert entries == {("write", "DELETE")}


def test_multi_table_delete_marks_target_write_and_join_read(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "delete_join.php": (
                "<?php\n"
                '$sql = "DELETE n FROM tb_nf n JOIN tb_extra e ON e.id_nf = n.id";\n'
            )
        },
    )
    links.handle(ctx, {})

    links_data = _links(tmp_path)
    nf = {(item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_nf")}
    extra = {(item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_extra")}
    assert nf == {("write", "DELETE")}
    assert extra == {("read", "DELETE")}
    assert "n" not in {item["table"] for item in links_data}


def test_replace_into_is_write_and_parsed(tmp_path, caplog):
    # O sqlglot não modela REPLACE: sem a normalização ele loga "unsupported syntax"
    # e devolve exp.Command, caindo na heurística com confidence heuristic.
    links._parse_cached.cache_clear()
    ctx = _context(
        tmp_path,
        {
            "replace.php": (
                "<?php\n"
                '$sql = "REPLACE INTO tb_nf (id_cli, total) VALUES (1, 2)";\n'
            )
        },
    )

    with caplog.at_level(logging.WARNING, logger="sqlglot"):
        links.handle(ctx, {"file": "replace.php"})

    assert not [
        record for record in caplog.records if "unsupported syntax" in record.getMessage()
    ]

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert {
        (item["operation"], item["statement_kind"], item["confidence"]) for item in entries
    } == {("write", "REPLACE", "parsed")}


def test_replace_without_into_is_write(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "replace_set.php": '<?php\n$sql = "REPLACE tb_nf SET total = 2";\n',
            "replace_values.php": (
                '<?php\n$sql = "REPLACE tb_nf (id_cli, total) VALUES (1, 2)";\n'
            ),
        },
    )
    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert {item["file"] for item in entries} == {"replace_set.php", "replace_values.php"}
    assert {
        (item["operation"], item["statement_kind"], item["confidence"]) for item in entries
    } == {("write", "REPLACE", "parsed")}


def test_replace_low_priority_is_write(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "replace_prio.php": (
                "<?php\n"
                '$sql = "REPLACE LOW_PRIORITY INTO tb_nf (id_cli) VALUES (1)";\n'
            )
        },
    )
    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert {
        (item["operation"], item["statement_kind"], item["confidence"]) for item in entries
    } == {("write", "REPLACE", "parsed")}


def test_replace_select_reads_source_tables(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "replace_select.php": (
                "<?php\n"
                '$sql = "REPLACE INTO tb_nf (id_cli) '
                'SELECT p.id_cli FROM tb_pedidos p '
                'JOIN tb_clientes c ON c.id_cli = p.id_cli";\n'
            )
        },
    )
    links.handle(ctx, {"file": "replace_select.php"})

    links_data = _links(tmp_path)
    nf = {(item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_nf")}
    pedidos = {
        (item["operation"], item["statement_kind"]) for item in _by_table(links_data, "tb_pedidos")
    }
    clientes = {
        (item["operation"], item["statement_kind"])
        for item in _by_table(links_data, "tb_clientes")
    }
    assert nf == {("write", "REPLACE")}
    assert pedidos == {("read", "REPLACE")}
    assert clientes == {("read", "REPLACE")}


def test_multi_statement_literal_keeps_each_statement_kind(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "multi.php": (
                "<?php\n"
                '$sql = "SELECT * FROM tb_clientes; '
                'REPLACE INTO tb_nf (id_cli) VALUES (1)";\n'
            )
        },
    )
    links.handle(ctx, {"file": "multi.php"})

    links_data = _links(tmp_path)
    assert {
        (item["operation"], item["statement_kind"], item["confidence"])
        for item in _by_table(links_data, "tb_clientes")
    } == {("read", "SELECT", "parsed")}
    assert {
        (item["operation"], item["statement_kind"], item["confidence"])
        for item in _by_table(links_data, "tb_nf")
    } == {("write", "REPLACE", "parsed")}


def test_replace_inside_string_value_is_not_a_table(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "nota.php": (
                "<?php\n"
                '$sql = "SELECT * FROM tb_clientes WHERE obs = \'replace into tb_falsa\'";\n'
            )
        },
    )
    links.handle(ctx, {"file": "nota.php"})

    assert {item["table"] for item in _links(tmp_path)} == {"tb_clientes"}


def test_split_sql_ignores_semicolons_in_strings_and_comments():
    sql = (
        "SELECT ';' FROM tb_a WHERE nota = \"x;y\"; "
        "-- comentário; com ponto e vírgula\n"
        "UPDATE tb_b SET a = 1; /* outro; */ DELETE FROM tb_c"
    )

    assert [chunk.strip() for chunk in links._split_sql(sql)] == [
        "SELECT ';' FROM tb_a WHERE nota = \"x;y\"",
        "-- comentário; com ponto e vírgula\nUPDATE tb_b SET a = 1",
        "/* outro; */ DELETE FROM tb_c",
    ]


def test_heuristic_kind_follows_leading_keyword():
    entries = links._analyze_heuristic(
        "REPLACE INTO tb_nf (id, obs) VALUES (1, 'update'), (2, 'delete')"
    )
    assert ("tb_nf", "write", "REPLACE", "") in entries

    entries = links._analyze_heuristic(
        "INSERT INTO tb_nf (id, obs) VALUES (1, 'delete') "
        "ON DUPLICATE KEY UPDATE obs = 'x'"
    )
    assert ("tb_nf", "write", "INSERT", "") in entries


def test_unparseable_sql_is_marked_heuristic(tmp_path):
    ctx = _context(
        tmp_path,
        {"invalido.php": '<?php\n$sql = "SELECT * FROM tb_nf WHERE id = === 1";\n'},
    )
    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert entries
    assert {item["confidence"] for item in entries} == {"heuristic"}


def test_heredoc_sql_is_detected(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "heredoc.php": (
                "<?php\n"
                "$sql = <<<SQL\n"
                "SELECT * FROM tb_nf\n"
                "WHERE id = 1\n"
                "SQL;\n"
            )
        },
    )
    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert entries
    assert entries[0]["line"] == 2
    assert entries[0]["confidence"] == "parsed"


def test_concatenation_with_literal_variable_is_resolved(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "concat.php": (
                "<?php\n"
                "$tabela = 'tb_nf';\n"
                '$sql = "SELECT * FROM " . $tabela . " WHERE id = 1";\n'
            )
        },
    )
    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_nf")
    assert entries
    assert entries[0]["operation"] == "read"
    assert entries[0]["confidence"] == "parsed"


def test_unknown_variable_table_is_not_reported(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "dinamico.php": (
                "<?php\n"
                '$sql = "SELECT * FROM " . $tabela;\n'
            )
        },
    )
    links.handle(ctx, {})

    assert "tb_nf" not in {item["table"] for item in _links(tmp_path)}
    assert "$tabela" not in {item["table"] for item in _links(tmp_path)}


def test_symbol_resolved_from_skeleton(tmp_path):
    source = (
        "<?php\n"
        "function salvar_nf() {\n"
        '    $sql = "INSERT INTO tb_nf (id_cli) VALUES (1)";\n'
        "    return $sql;\n"
        "}\n"
        '$sql = "SELECT * FROM tb_fora";\n'
    )
    skeleton = {
        "files_index": {
            "funcoes.php": {
                "symbols": [
                    {"name": "salvar_nf", "line": 2, "end": 5, "kind": "function"}
                ]
            }
        }
    }
    ctx = _context(tmp_path, {"funcoes.php": source}, skeleton=skeleton)
    links.handle(ctx, {})

    links_data = _links(tmp_path)
    inside = _by_table(links_data, "tb_nf")
    outside = _by_table(links_data, "tb_fora")
    assert inside and inside[0]["symbol"] == "salvar_nf"
    assert outside and outside[0]["symbol"] is None


def test_generates_rag_markdown_and_table_views(tmp_path):
    ctx = _context(tmp_path)
    links.handle(ctx, {})

    links_dir = tmp_path / "ws" / "knowledge" / "links"
    assert (links_dir / "code-db-links.md").is_file()
    assert (links_dir / "fk-inferred.md").is_file()
    assert (links_dir / "includes.md").is_file()

    table_md = (links_dir / "tables" / "tb_pedidos.md").read_text(encoding="utf-8")
    assert "# Vínculos: tb_pedidos" in table_md
    assert "## Relações inferidas" in table_md
    assert "tb_pedidos" in (links_dir / "fk-inferred.md").read_text(encoding="utf-8")


def test_removes_stale_table_views(tmp_path):
    ctx = _context(tmp_path)
    stale = tmp_path / "ws" / "knowledge" / "links" / "tables" / "tb_obsoleta.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("# velho\n", encoding="utf-8")

    links.handle(ctx, {})

    assert not stale.exists()


# ---------------------------------------------------------------------------
# Progresso e desempenho
# ---------------------------------------------------------------------------
def test_db_links_writes_progress_log(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPER_PROGRESS", "log")
    ctx = _context(tmp_path)

    links.handle(ctx, {})

    log = tmp_path / "run" / "progress.log"
    assert log.is_file()
    text = log.read_text(encoding="utf-8")
    assert "db:links" in text
    assert "concluído" in text


def test_summary_reports_files_and_duration(tmp_path):
    ctx = _context(tmp_path)
    result = links.handle(ctx, {})

    assert "arquivo(s)" in result.summary
    assert "stack: php-mysql" in result.details


def test_duplicate_sql_is_parsed_once(tmp_path):
    links._parse_cached.cache_clear()
    sql = "SELECT * FROM tb_repetida WHERE id = 1"
    files = {
        f"dup_{index}.php": f"<?php\n$sql = \"{sql}\";\n" for index in range(5)
    }
    ctx = _context(tmp_path, files)

    links.handle(ctx, {})

    assert links._parse_cached.cache_info().hits >= 4
    assert any(item["table"] == "tb_repetida" for item in _links(tmp_path))


def test_minified_bundles_are_ignored(tmp_path):
    ctx = _context(
        tmp_path,
        {"assets/app.min.js": 'var q = "SELECT * FROM tb_minificada";'},
    )

    result = links.handle(ctx, {})

    assert "tb_minificada" not in {item["table"] for item in _links(tmp_path)}
    assert "minificado" in result.details


def test_max_file_mb_skips_large_files(tmp_path):
    ctx = _context(
        tmp_path,
        {"grande.php": '<?php\n$sql = "SELECT * FROM tb_grande";\n' + "// x\n" * 300000},
    )

    result = links.handle(ctx, {"max_file_mb": "0"})
    assert any(item["table"] == "tb_grande" for item in _links(tmp_path))
    assert "stack: php-mysql" in result.details

    result = links.handle(ctx, {"max_file_mb": "1"})
    assert "tb_grande" not in {item["table"] for item in _links(tmp_path)}
    assert "acima de 1 MB" in result.details


def test_line_index_matches_naive_count():
    text = "a\nbb\n\nccc\nd"
    index = links.LineIndex(text)
    for offset in range(len(text) + 1):
        assert index.line(offset) == text.count("\n", 0, offset) + 1


def test_merge_spans_combines_overlaps():
    assert links._merge_spans([(5, 10), (0, 3), (2, 6)]) == [(0, 10)]


def test_concatenated_literal_is_not_reported_twice(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "concat_dup.php": (
                "<?php\n"
                "$tabela = 'tb_unica';\n"
                '$sql = "SELECT * FROM " . $tabela . " WHERE id = 1";\n'
            )
        },
    )

    links.handle(ctx, {})

    entries = _by_table(_links(tmp_path), "tb_unica")
    assert len(entries) == 1


def test_schema_interpolado_pelo_php_nao_esconde_a_tabela(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "modulo/ordens.php": (
                "<?php\n"
                '$a = mysql_query("SELECT o.situacao FROM {$this->db}.tb_ordens d $where");\n'
                '$b = mysql_query("UPDATE {$this->db}.tb_ordens SET situacao=\'x\' WHERE id=1");\n'
                '$c = mysql_query("SELECT id FROM $this->db.tb_itens WHERE id=1");\n'
                '$d = mysql_query("SELECT d.id FROM {$this->db}.tb_ordens d'
                ' LEFT JOIN {$this->db}.tb_itens c ON c.id = d.id_item");\n'
            ),
        },
    )

    links.handle(ctx, {})

    items = _links(tmp_path)
    tb_ordens = _by_table(items, "tb_ordens")
    assert {item["operation"] for item in tb_ordens} == {"read", "write"}
    assert {item["file"] for item in tb_ordens} == {"modulo/ordens.php"}
    assert len(_by_table(items, "tb_itens")) == 2
    assert not [item for item in items if "{" in item["table"] or "$" in item["table"]]
    assert {item["schema_ref"] for item in tb_ordens} == {"$this->db"}
    assert not [item for item in tb_ordens if "schema" in item]


def test_propriedades_da_classe_resolvem_tabela_e_schema(tmp_path):
    ctx = _context(
        tmp_path,
        {
            "modulo.php": (
                "<?php\n"
                "class Modulo {\n"
                "    private $tabela = 'tb_ordens';\n"
                "    private $prefixo = 'tb_';\n"
                "    private $banco = 'schema_a';\n"
                "    private $db = '';\n"
                "    private $mutavel = 'a';\n"
                "    function __construct() {\n"
                "        $this->db = $_SESSION['db'];\n"
                "        $this->mutavel = $_SESSION['t'];\n"
                "    }\n"
                "    function a() {\n"
                '        return mysql_query("SELECT id FROM {$this->db}.{$this->tabela} WHERE 1");\n'
                "    }\n"
                "    function b() {\n"
                '        return mysql_query("SELECT id FROM " . $this->db . "." . $this->tabela . " WHERE 1");\n'
                "    }\n"
                "    function c() {\n"
                '        return mysql_query("UPDATE {$this->banco}.{$this->prefixo}log SET a=1");\n'
                "    }\n"
                "    function d() {\n"
                '        return mysql_query("SELECT id FROM {$this->mutavel} WHERE 1");\n'
                "    }\n"
                "}\n"
            ),
        },
    )

    links.handle(ctx, {})

    items = _links(tmp_path)
    tb_ordens = _by_table(items, "tb_ordens")
    assert len(tb_ordens) == 2
    assert {item["schema_ref"] for item in tb_ordens} == {"$this->db"}

    log = _by_table(items, "tb_log")
    assert len(log) == 1
    assert log[0]["operation"] == "write"
    assert log[0]["schema"] == "schema_a"
    assert "schema_ref" not in log[0]

    # Propriedade reatribuída com valor dinâmico fica ambígua: nenhuma tabela inventada.
    assert not [item for item in items if item["file"] == "modulo.php" and "{" in item["table"]]
    assert not _by_table(items, "a")


def test_schema_literal_aparece_no_markdown(tmp_path):
    ctx = _context(
        tmp_path,
        {"config.php": '<?php\n$r = mysql_query("SELECT chave FROM schema_a.tb_config LIMIT 1");\n'},
    )

    links.handle(ctx, {})

    item = _by_table(_links(tmp_path), "tb_config")[0]
    assert item["schema"] == "schema_a"
    assert "[schema: `schema_a`]" in links._link_bullet(item)
