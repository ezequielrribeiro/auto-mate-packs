"""Tarefas de banco de dados: db:snapshot, db:schema e db:query."""

import json
import os
import re

try:  # sqlglot é opcional: code:* funciona sem ele; db:* avisa quando falta.
    import sqlglot
    from sqlglot import exp
except ImportError:  # pragma: no cover - exercitado em ambiente sem sqlglot
    sqlglot = None
    exp = None

from automate_pack_mapper import db_store
from automate_pack_mapper.core import redact
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.config import get_legacy, get_legacy_path
from automate_pack_mapper.core.databases import (
    database_dialect,
    database_for_schema,
    normalize_databases,
    qualified_name,
    resolve_database,
    split_table_ref,
)
from ..profiles import resolve_profile
from automate_pack_mapper.core.runner import run_process
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import (
    as_int,
    ensure_dir,
    legacy_repo,
    read_text,
    workspace,
    write_json,
    write_text,
)

# Dialetos com coletor ao vivo (via `docker exec`). Os demais usam dump.
LIVE_DIALECTS = {"mysql", "mariadb", "postgres"}

SQLGLOT_HINT = (
    "sqlglot não está instalado no interpretador atual. "
    "Instale com `pip install sqlglot` ou rode `/mapper install` "
    "(as deps do pack vão para o interpretador do CLI)."
)


def _missing_sqlglot(task: str) -> TaskResult | None:
    """Bloqueio explícito das tarefas de banco que exigem sqlglot."""
    if sqlglot is not None:
        return None
    return TaskResult(
        False,
        f"{task}: sqlglot não instalado",
        details=SQLGLOT_HINT,
        exit_code=2,
        status="unavailable",
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _db_dir(ctx) -> str:
    return ensure_dir(db_store.db_dir(ctx))


def _catalog_path(ctx, entry=None) -> str:
    return db_store.catalog_path(ctx, entry)


def _tables_dir(ctx, entry=None) -> str:
    return ensure_dir(db_store.tables_dir(ctx, entry))


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(name or "tabela")) or "tabela"


def _database_name(entry: dict) -> str:
    """Nome físico do banco; vazio quando a config legada não definiu db_name."""
    value = entry.get("db_name")
    if value:
        return str(value)
    if entry.get("declared"):
        return str(entry.get("key") or "")
    return ""


def _resolve_entry(ctx, name=None) -> dict:
    return resolve_database(getattr(ctx, "config", None), name)


def _entry_from(ctx, value) -> dict:
    """Aceita um descritor já resolvido, uma chave ou ``None`` (padrão)."""
    if isinstance(value, dict) and "key" in value:
        return value
    return _resolve_entry(ctx, value)


def _col_names(expressions) -> list[str]:
    names = []
    for item in expressions or []:
        if isinstance(item, exp.Identifier):
            names.append(item.name)
        elif isinstance(item, exp.Ordered):
            names.append(item.this.name)
        else:
            names.append(getattr(item, "name", str(item)))
    return names


def _literal(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, exp.Literal):
        return value.this
    return str(value)


def _parse_index_sql(text: str) -> dict | None:
    match = re.search(r"[`\"]([^`\"]+)[`\"]\s*\(([^)]*)\)", text)
    if not match:
        match = re.search(r"\b(\w+)\s*\(([^)]*)\)", text)
    if not match:
        return None
    columns = [
        part.strip().strip('`"').strip().split()[0]
        for part in match.group(2).split(",")
        if part.strip()
    ]
    return {
        "name": match.group(1),
        "columns": columns,
        "unique": "UNIQUE" in text.upper(),
    }


def _table_comment(ddl: str) -> str | None:
    match = re.search(r"COMMENT\s*=\s*'((?:[^'\\]|\\.)*)'", ddl)
    return match.group(1) if match else None


def _create_table_node(create):
    return create.this.this if isinstance(create.this, exp.Schema) else create.this


def _parse_table(create, dialect: str = "mysql") -> dict:
    name = _create_table_node(create).name
    ddl = create.sql(dialect=dialect)

    columns = []
    for col in create.find_all(exp.ColumnDef):
        dtype = col.args.get("kind")
        nullable = True
        default = None
        comment = None
        key = None

        for constraint in col.args.get("constraints") or []:
            kind = constraint.args.get("kind")
            if isinstance(kind, exp.NotNullColumnConstraint):
                nullable = False
            elif isinstance(kind, exp.DefaultColumnConstraint):
                default = kind.this.sql(dialect=dialect) if kind.this is not None else None
            elif isinstance(kind, exp.CommentColumnConstraint):
                comment = _literal(kind.this)
            elif isinstance(kind, exp.PrimaryKeyColumnConstraint):
                key = "PRI"
            elif isinstance(kind, exp.UniqueColumnConstraint):
                key = "UNI"

        columns.append(
            {
                "name": col.name,
                "type": dtype.sql(dialect=dialect) if dtype is not None else "",
                "nullable": nullable,
                "default": default,
                "key": key,
                "comment": comment,
            }
        )

    indexes = []
    primary_columns: list[str] = []
    for node in create.this.expressions:
        if isinstance(node, exp.PrimaryKey):
            primary_columns = _col_names(node.expressions)
        elif isinstance(node, (exp.UniqueColumnConstraint, exp.IndexColumnConstraint)):
            parsed = _parse_index_sql(node.sql(dialect=dialect))
            if parsed:
                indexes.append(parsed)

    if primary_columns:
        indexes.insert(
            0,
            {"name": "PRIMARY", "columns": primary_columns, "unique": True},
        )

    foreign_keys = []
    for fk in create.find_all(exp.ForeignKey):
        ref = fk.args.get("reference")
        ref_table = None
        ref_columns: list[str] = []

        ref_database = None
        if ref is not None:
            target = ref.this
            ref_node = None
            if isinstance(target, exp.Schema):
                ref_node = target.this
                ref_table = ref_node.name if ref_node is not None else None
                ref_columns = _col_names(target.expressions)
            elif isinstance(target, exp.Table):
                ref_node = target
                ref_table = target.name
                ref_columns = _col_names(ref.expressions)
            if ref_node is not None:
                ref_database = getattr(ref_node, "db", "") or None

        parent = fk.parent
        constraint_name = None
        if isinstance(parent, exp.Constraint) and parent.this is not None:
            constraint_name = parent.this.name

        foreign_keys.append(
            {
                "name": constraint_name,
                "columns": _col_names(fk.args.get("expressions")),
                "ref_table": ref_table,
                "ref_columns": ref_columns,
                "ref_database": ref_database,
                "origin": "declared",
            }
        )

    return {
        "name": name,
        "engine": "InnoDB" if dialect in ("mysql", "mariadb") else None,
        "comment": _table_comment(ddl),
        "approx_rows": None,
        "columns": columns,
        "indexes": indexes,
        "foreign_keys": foreign_keys,
    }


def parse_dump(sql_text: str, database: str | None = None, dialect: str = "mysql") -> dict:
    tables = []
    views = []
    routines = []
    current_db = database
    first_used = None

    for stmt in sqlglot.parse(sql_text, read=dialect):
        if stmt is None:
            continue

        if isinstance(stmt, exp.Use):
            used = stmt.this.name if stmt.this is not None else None
            if used:
                if first_used is None:
                    first_used = used
                current_db = used
        elif isinstance(stmt, exp.Create):
            if stmt.kind == "TABLE":
                table = _parse_table(stmt, dialect=dialect)
                node = _create_table_node(stmt)
                table_db = getattr(node, "db", "") or current_db
                if table_db:
                    table["database"] = table_db
                tables.append(table)
            elif stmt.kind == "VIEW":
                views.append(
                    {
                        "name": stmt.this.this.name if hasattr(stmt.this, "this") else str(stmt.this),
                        "definition": stmt.sql(dialect=dialect),
                    }
                )
            elif stmt.kind in ("PROCEDURE", "FUNCTION"):
                routines.append({"name": str(stmt.this), "type": stmt.kind})

    return {
        "database": database or first_used or "unknown",
        "dialect": dialect,
        "extracted_from": {"container": None, "server_version": "dump", "dialect": dialect},
        "tables": tables,
        "views": views,
        "routines": routines,
    }


# ---------------------------------------------------------------------------
# Snapshot ao vivo (docker exec)
# ---------------------------------------------------------------------------
def _mysql_rows(ctx, sql: str, database=None, *, readonly: bool = False) -> list[list[str]]:
    entry = _entry_from(ctx, database)
    container = entry.get("container") or get_legacy(ctx.config, "db_container")
    database_name = _database_name(entry) if database is not None else get_legacy(ctx.config, "db_name")
    user_env = entry.get("user_env") or get_legacy(ctx.config, "db_user_env")
    pass_env = entry.get("password_env") or get_legacy(ctx.config, "db_password_env")
    user = os.environ.get(user_env, "root") if user_env else "root"
    password = os.environ.get(pass_env, "") if pass_env else ""

    script = sql
    if readonly:
        base = str(sql).strip().rstrip(";")
        script = f"START TRANSACTION READ ONLY; {base}; ROLLBACK;"

    cmd = ["docker", "exec"]
    if password:
        cmd.extend(["-e", f"MYSQL_PWD={password}"])
    cmd.append(str(container))
    cmd.extend(["mysql", f"-u{user}", "-N", "-B", "-e", script])
    if database_name:
        cmd.append(str(database_name))

    res = run_process(cmd, timeout=120)
    if res.exit_code != 0 or res.timed_out:
        raise RuntimeError(res.combined or "falha ao consultar o MySQL")

    rows = []
    for line in res.stdout.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows


def snapshot_live_mysql(ctx, database=None) -> dict:
    explicit = database is not None
    entry = _entry_from(ctx, database)
    database_name = _database_name(entry) or "unknown"
    database = entry.get("key") or database_name or "unknown"
    escaped = database_name.replace("'", "''")

    def rows(sql: str):
        if not explicit:
            return _mysql_rows(ctx, sql)
        return _mysql_rows(ctx, sql, entry)

    tables_rows = rows(
        "SELECT TABLE_NAME, ENGINE, TABLE_COMMENT, TABLE_ROWS FROM information_schema.TABLES "
        f"WHERE TABLE_SCHEMA='{escaped}' AND TABLE_TYPE='BASE TABLE'",
    )
    columns_rows = rows(
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, "
        "COLUMN_KEY, COLUMN_COMMENT FROM information_schema.COLUMNS "
        f"WHERE TABLE_SCHEMA='{escaped}' ORDER BY TABLE_NAME, ORDINAL_POSITION",
    )
    fk_rows = rows(
        "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME, "
        "CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE "
        f"WHERE TABLE_SCHEMA='{escaped}' AND REFERENCED_TABLE_NAME IS NOT NULL",
    )
    index_rows = rows(
        "SELECT TABLE_NAME, INDEX_NAME, COLUMN_NAME, NON_UNIQUE FROM information_schema.STATISTICS "
        f"WHERE TABLE_SCHEMA='{escaped}'",
    )
    view_rows = rows(
        "SELECT TABLE_NAME, VIEW_DEFINITION FROM information_schema.VIEWS "
        f"WHERE TABLE_SCHEMA='{escaped}'",
    )

    tables: dict[str, dict] = {}
    for row in tables_rows:
        row += [""] * (4 - len(row))
        tables[row[0]] = {
            "name": row[0],
            "engine": row[1] or None,
            "comment": row[2] or None,
            "approx_rows": int(row[3]) if row[3].isdigit() else None,
            "columns": [],
            "indexes": [],
            "foreign_keys": [],
        }

    for row in columns_rows:
        row += [""] * (7 - len(row))
        table = tables.get(row[0])
        if table is None:
            continue
        table["columns"].append(
            {
                "name": row[1],
                "type": row[2],
                "nullable": row[3].upper() == "YES",
                "default": row[4] or None,
                "key": row[5] or None,
                "comment": row[6] or None,
            }
        )

    for row in fk_rows:
        row += [""] * (5 - len(row))
        table = tables.get(row[0])
        if table is None:
            continue
        table["foreign_keys"].append(
            {
                "name": row[4] or None,
                "columns": [row[1]],
                "ref_table": row[2],
                "ref_columns": [row[3]],
                "origin": "declared",
            }
        )

    index_map: dict[tuple[str, str], dict] = {}
    for row in index_rows:
        row += [""] * (4 - len(row))
        table_name, index_name, column_name, non_unique = row[:4]
        if table_name not in tables:
            continue
        key = (table_name, index_name)
        entry = index_map.setdefault(
            key,
            {"name": index_name, "columns": [], "unique": non_unique == "0"},
        )
        entry["columns"].append(column_name)

    for (table_name, _), entry in index_map.items():
        tables[table_name]["indexes"].append(entry)

    views = []
    for row in view_rows:
        row += [""] * (2 - len(row))
        views.append({"name": row[0], "definition": row[1]})

    return {
        "name": entry.get("key") or database,
        "database": _database_name(entry) or "unknown",
        "extracted_from": {
            "container": entry.get("container"),
            "server_version": "live",
            "dialect": "mysql",
        },
        "tables": list(tables.values()),
        "views": views,
        "routines": [],
    }


def _postgres_rows(ctx, sql: str, database=None, *, readonly: bool = False) -> list[list[str]]:
    entry = _entry_from(ctx, database)
    container = entry.get("container") or get_legacy(ctx.config, "db_container")
    database_name = _database_name(entry) if database is not None else get_legacy(ctx.config, "db_name")
    user_env = entry.get("user_env") or get_legacy(ctx.config, "db_user_env")
    pass_env = entry.get("password_env") or get_legacy(ctx.config, "db_password_env")
    user = os.environ.get(user_env, "postgres") if user_env else "postgres"
    password = os.environ.get(pass_env, "") if pass_env else ""

    cmd = ["docker", "exec"]
    if readonly:
        # Sessão do psql nasce em transação somente leitura (defesa extra ao AST).
        cmd.extend(["-e", "PGOPTIONS=-c default_transaction_read_only=on"])
    if password:
        cmd.extend(["-e", f"PGPASSWORD={password}"])
    cmd.append(str(container))
    cmd.extend(["psql", f"-U{user}", "-t", "-A", "-F", "\t", "-c", sql])
    if database_name:
        cmd.extend(["-d", str(database_name)])

    res = run_process(cmd, timeout=120)
    if res.exit_code != 0 or res.timed_out:
        raise RuntimeError(res.combined or "falha ao consultar o PostgreSQL")

    rows = []
    for line in res.stdout.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows


def _db_rows(ctx, sql: str, dialect: str, database=None, *, readonly: bool = False) -> list[list[str]]:
    """Executa a consulta no contêiner do banco, conforme o dialeto."""
    if dialect in ("mysql", "mariadb"):
        if readonly:
            return _mysql_rows(ctx, sql, database, readonly=True)
        if database is None:
            return _mysql_rows(ctx, sql)
        return _mysql_rows(ctx, sql, database)
    if dialect == "postgres":
        if readonly:
            return _postgres_rows(ctx, sql, database, readonly=True)
        if database is None:
            return _postgres_rows(ctx, sql)
        return _postgres_rows(ctx, sql, database)
    raise RuntimeError(
        f"consulta ao vivo não suportada para o dialeto {dialect}; "
        "use o cliente do banco ou um dump"
    )


def snapshot_live_postgres(ctx, database=None) -> dict:
    explicit = database is not None
    entry = _entry_from(ctx, database)
    database_name = _database_name(entry)
    database = entry.get("key") or database_name or "unknown"

    def rows(sql: str):
        if not explicit:
            return _postgres_rows(ctx, sql)
        return _postgres_rows(ctx, sql, entry)

    schema = entry.get("schema")
    schema_expr = f"'{str(schema).replace(chr(39), chr(39) * 2)}'" if schema else "current_schema()"
    not_system = f"table_schema = {schema_expr}"

    tables_rows = rows(
        "SELECT c.relname, COALESCE(obj_description(c.oid, 'pg_class'), ''), "
        "GREATEST(c.reltuples::bigint, 0) "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        f"WHERE n.nspname = {schema_expr} AND c.relkind IN ('r', 'p') "
        "ORDER BY c.relname",
    )
    columns_rows = rows(
        "SELECT table_name, column_name, data_type, is_nullable, column_default "
        f"FROM information_schema.columns WHERE {not_system} "
        "ORDER BY table_name, ordinal_position",
    )
    key_rows = rows(
        "SELECT tc.table_name, tc.constraint_name, tc.constraint_type, kcu.column_name "
        "FROM information_schema.table_constraints tc "
        "JOIN information_schema.key_column_usage kcu "
        "  ON kcu.constraint_name = tc.constraint_name "
        " AND kcu.table_schema = tc.table_schema "
        f"WHERE {not_system} AND tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
        "ORDER BY tc.table_name, tc.constraint_name, kcu.ordinal_position",
    )
    fk_rows = rows(
        "SELECT tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name, "
        "tc.constraint_name "
        "FROM information_schema.table_constraints tc "
        "JOIN information_schema.key_column_usage kcu "
        "  ON kcu.constraint_name = tc.constraint_name "
        " AND kcu.table_schema = tc.table_schema "
        "JOIN information_schema.constraint_column_usage ccu "
        "  ON ccu.constraint_name = tc.constraint_name "
        " AND ccu.table_schema = tc.table_schema "
        f"WHERE {not_system} AND tc.constraint_type = 'FOREIGN KEY'",
    )
    view_rows = rows(
        "SELECT table_name, COALESCE(view_definition, '') "
        f"FROM information_schema.views WHERE {not_system}",
    )

    tables: dict[str, dict] = {}
    for row in tables_rows:
        row += [""] * (3 - len(row))
        tables[row[0]] = {
            "name": row[0],
            "engine": None,
            "comment": row[1] or None,
            "approx_rows": int(row[2]) if row[2].isdigit() else None,
            "columns": [],
            "indexes": [],
            "foreign_keys": [],
        }

    for row in columns_rows:
        row += [""] * (5 - len(row))
        table = tables.get(row[0])
        if table is None:
            continue
        dtype = row[2] or ""
        if row[4]:
            dtype = f"{dtype} default {row[4]}"
        table["columns"].append(
            {
                "name": row[1],
                "type": dtype,
                "nullable": row[3].upper() == "YES",
                "default": row[4] or None,
                "key": None,
                "comment": None,
            }
        )

    index_map: dict[tuple[str, str], dict] = {}
    for row in key_rows:
        row += [""] * (4 - len(row))
        table_name, constraint_name, constraint_type, column_name = row[:4]
        table = tables.get(table_name)
        if table is None:
            continue
        if constraint_type == "PRIMARY KEY":
            table["columns"] = [
                {**column, "key": "PRI"} if column["name"] == column_name else column
                for column in table["columns"]
            ]
            entry = index_map.setdefault(
                (table_name, constraint_name or "PRIMARY"),
                {"name": constraint_name or "PRIMARY", "columns": [], "unique": True},
            )
        else:
            entry = index_map.setdefault(
                (table_name, constraint_name),
                {"name": constraint_name, "columns": [], "unique": True},
            )
        entry["columns"].append(column_name)

    for (table_name, _), entry in index_map.items():
        tables[table_name]["indexes"].append(entry)

    for row in fk_rows:
        row += [""] * (5 - len(row))
        table = tables.get(row[0])
        if table is None:
            continue
        table["foreign_keys"].append(
            {
                "name": row[4] or None,
                "columns": [row[1]],
                "ref_table": row[2],
                "ref_columns": [row[3]],
                "origin": "declared",
            }
        )

    views = []
    for row in view_rows:
        row += [""] * (2 - len(row))
        views.append({"name": row[0], "definition": row[1]})

    return {
        "name": entry.get("key") or database,
        "database": _database_name(entry) or "unknown",
        "dialect": "postgres",
        "extracted_from": {
            "container": entry.get("container"),
            "server_version": "live",
            "dialect": "postgres",
        },
        "tables": list(tables.values()),
        "views": views,
        "routines": [],
    }


def snapshot_live(ctx, dialect: str = "mysql", database=None) -> dict:
    if dialect in ("mysql", "mariadb"):
        return snapshot_live_mysql(ctx, database)
    if dialect == "postgres":
        return snapshot_live_postgres(ctx, database)
    raise RuntimeError(f"snapshot ao vivo não suportado para o dialeto {dialect}")


# ---------------------------------------------------------------------------
# Geração de Markdown por tabela
# ---------------------------------------------------------------------------
def _table_markdown(table: dict, database: str | None = None) -> str:
    title = qualified_name(database, table["name"]) if database else table["name"]
    lines = [f"# Tabela: {title}", ""]
    if database:
        lines.append(f"- **Banco:** {database}")
    if table.get("comment"):
        lines.append(f"- **Descrição:** {table['comment']}")
    lines.append(f"- **Engine:** {table.get('engine') or 'n/d'}")
    lines.append("")
    lines.append("## Campos")
    lines.append("")
    lines.append("| Campo | Tipo | Nulo | Default | Chave | Comentário |")
    lines.append("|---|---|---|---|---|---|")
    for col in table.get("columns") or []:
        lines.append(
            f"| `{col['name']}` | {col['type']} | {'sim' if col['nullable'] else 'não'} | "
            f"{col.get('default') or ''} | {col.get('key') or ''} | {col.get('comment') or ''} |"
        )

    if table.get("indexes"):
        lines.extend(["", "## Índices", ""])
        for idx in table["indexes"]:
            kind = "único" if idx.get("unique") else "comum"
            lines.append(f"- `{idx['name']}` ({kind}): {', '.join(idx['columns'])}")

    if table.get("foreign_keys"):
        lines.extend(["", "## Relacionamentos", ""])
        for fk in table["foreign_keys"]:
            ref_db = fk.get("ref_database")
            if ref_db and database and str(ref_db).lower() != str(database).lower():
                ref_name = qualified_name(ref_db, fk["ref_table"])
            else:
                ref_name = fk["ref_table"]
            lines.append(
                f"- ({fk.get('origin', 'declared')}) {', '.join(fk['columns'])} → "
                f"{ref_name}.{', '.join(fk['ref_columns'])}"
            )

    return "\n".join(lines) + "\n"


def _db_matches(value, database_key: str | None, legacy_ok: bool) -> bool:
    if not database_key:
        return True
    if not value:
        return legacy_ok
    return str(value).lower() == str(database_key).lower()


def _links_section(
    ctx, table_name: str, database_key: str | None = None, legacy_ok: bool = True
) -> str:
    """Anexa ao Markdown da tabela o que o db:links encontrou no código."""
    links_dir = os.path.join(workspace(ctx), "knowledge", "links")
    links_path = os.path.join(links_dir, "code-db-links.json")
    fks_path = os.path.join(links_dir, "fk-inferred.json")

    links = []
    if os.path.isfile(links_path):
        with open(links_path, "r", encoding="utf-8") as fh:
            links = [
                item
                for item in json.load(fh)
                if item.get("table") == table_name
                and _db_matches(item.get("database"), database_key, legacy_ok)
            ]

    fks = []
    if os.path.isfile(fks_path):
        with open(fks_path, "r", encoding="utf-8") as fh:
            fks = [
                item
                for item in json.load(fh)
                if (
                    item.get("table") == table_name
                    and _db_matches(item.get("database"), database_key, legacy_ok)
                )
                or (
                    item.get("ref_table") == table_name
                    and _db_matches(
                        item.get("ref_database") or item.get("database"),
                        database_key,
                        legacy_ok,
                    )
                )
            ]

    if not links and not fks:
        return ""

    parts = ["", "## Vínculos no código", ""]

    if links:
        parts.append("### Ocorrências")
        parts.append("")
        for link in sorted(links, key=lambda item: (item["file"], item["line"])):
            symbol = f" em `{link['symbol']}`" if link.get("symbol") else ""
            parts.append(
                f"- `{link['file']}:{link['line']}` — {link['statement_kind']} "
                f"({link['operation']}){symbol}"
            )
        parts.append("")

    if fks:
        parts.append("### Relações inferidas")
        parts.append("")
        for fk in sorted(fks, key=lambda item: (item["table"], item["columns"])):
            columns = ", ".join(fk["columns"])
            ref_columns = ", ".join(fk["ref_columns"])
            table_ref = qualified_name(fk.get("database"), fk["table"])
            ref_ref = qualified_name(
                fk.get("ref_database") or fk.get("database"), fk["ref_table"]
            )
            parts.append(f"- `{table_ref}.{columns}` → `{ref_ref}.{ref_columns}`")
            for evidence in fk.get("evidence") or []:
                parts.append(f"  - evidência: `{evidence}`")
        parts.append("")

    return "\n".join(parts)


def _write_outputs(ctx, entry: dict, catalog: dict) -> list[str]:
    multi = db_store.is_multi(ctx.config)
    catalog["name"] = entry["key"]
    path = db_store.write_catalog(ctx, entry, catalog)
    artifacts = [path]
    tables_dir = _tables_dir(ctx, entry)
    database_label = entry["key"] if multi else None
    for table in catalog.get("tables") or []:
        filename = table["name"] if not multi else _safe_filename(table["name"])
        target = os.path.join(tables_dir, f"{filename}.md")
        write_text(target, _table_markdown(table, database_label))
        artifacts.append(target)
    return artifacts


def _entry_aliases(entry: dict) -> set[str]:
    aliases = {str(entry.get("key") or "").lower()}
    for field in ("db_name", "schema"):
        value = entry.get(field)
        if value:
            aliases.add(str(value).lower())
    aliases.discard("")
    return aliases


def _filter_dump_tables(tables: list[dict], entry: dict, all_specs: list[dict]) -> list[dict]:
    """Separa tabelas de um dump multi-schema; dumps de um banco passam inteiros."""
    tags = {
        str(table.get("database")).lower()
        for table in tables
        if table.get("database")
    }
    known = set()
    for spec in all_specs:
        known |= _entry_aliases(spec)
    if not (tags & known):
        return tables
    wanted = _entry_aliases(entry)
    filtered = [
        table
        for table in tables
        if not table.get("database") or str(table["database"]).lower() in wanted
    ]
    for table in filtered:
        if not table.get("database"):
            table["database"] = entry.get("db_name") or entry["key"]
    return filtered


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------
def handle_snapshot(ctx, params):
    missing = _missing_sqlglot("db:snapshot")
    if missing:
        return missing

    source = str(params.get("source") or "auto").lower()

    try:
        profile = resolve_profile(ctx.config)
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)

    all_specs = normalize_databases(ctx.config)
    try:
        selected = (
            resolve_database(ctx.config, params.get("database"))
            if params.get("database")
            else None
        )
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)
    specs = [selected] if selected else all_specs

    results: list[tuple[dict, dict, str | None]] = []
    errors: list[dict] = []

    for entry in specs:
        dialect = database_dialect(ctx.config, entry, profile)
        dump_path = entry.get("dump")
        live_ready = dialect in LIVE_DIALECTS and bool(entry.get("container"))
        catalog = None
        error = None

        if source in ("auto", "live"):
            if live_ready:
                try:
                    live_entry = entry if db_store.is_multi(ctx.config) else None
                    catalog = snapshot_live(ctx, dialect, live_entry)
                except Exception as exc:  # noqa: BLE001
                    error = str(exc)
                    if source == "live":
                        errors.append(
                            {
                                "database": entry["key"],
                                "error": f"falha no snapshot ao vivo: {error}",
                            }
                        )
                        continue
            elif source == "live":
                errors.append(
                    {
                        "database": entry["key"],
                        "status": "unavailable",
                        "error": (
                            f"snapshot ao vivo não suportado para o dialeto {dialect}"
                            + (
                                " (dialetos ao vivo: mysql, postgres; "
                                "configure schema_dump e use --source dump)"
                                if dialect not in LIVE_DIALECTS
                                else " (configure db_container)"
                            )
                        ),
                    }
                )
                continue

        if catalog is None and dump_path and os.path.isfile(dump_path):
            catalog = parse_dump(
                read_text(dump_path, profile.encoding),
                database=None,
                dialect=dialect,
            )
            catalog["tables"] = _filter_dump_tables(
                catalog.get("tables") or [], entry, all_specs
            )
            catalog["database"] = _database_name(entry)
            catalog.setdefault("extracted_from", {})["source_file"] = dump_path
            catalog["extracted_from"]["container"] = None

        if catalog is None:
            hint = ""
            if not live_ready and dialect not in LIVE_DIALECTS:
                hint = (
                    f"dialeto {dialect} não tem coletor ao vivo; "
                    "configure schema_dump e use --source dump"
                )
            message = (
                f"não foi possível obter o schema de '{entry['key']}' "
                "(Docker indisponível e dump ausente)"
            )
            errors.append(
                {
                    "database": entry["key"],
                    "error": "\n".join(
                        part for part in (message, hint, error or "") if part
                    ),
                }
            )
            continue

        catalog["name"] = entry["key"]
        catalog["database"] = _database_name(entry) or "unknown"
        catalog["dialect"] = dialect
        catalog.setdefault("extracted_from", {})["dialect"] = dialect
        results.append((entry, catalog, error))

    artifacts: list[str] = []
    for entry, catalog, _error in results:
        artifacts.extend(_write_outputs(ctx, entry, catalog))

    if errors:
        if db_store.is_multi(ctx.config):
            db_store.write_index(ctx, errors=errors)
        details = "\n".join(
            f"- {item['database']}: {item['error']}" for item in errors
        )
        status = (
            "unavailable"
            if all(item.get("status") == "unavailable" for item in errors)
            else None
        )
        summary = (
            errors[0]["error"].splitlines()[0]
            if len(errors) == 1
            else f"falha no snapshot de {len(errors)} banco(s)"
        )
        return TaskResult(
            False,
            summary,
            details=details,
            artifacts=artifacts,
            exit_code=2,
            status=status,
        )

    if db_store.is_multi(ctx.config):
        db_store.prune_stale(ctx)
        index_path = db_store.write_index(ctx)
        artifacts.append(index_path)
        lines = []
        for entry, catalog, error in results:
            note = " (via dump; Docker indisponível)" if error else ""
            lines.append(
                f"- {entry['key']}: {len(catalog['tables'])} tabela(s), "
                f"{len(catalog['views'])} view(s) ({catalog['dialect']}){note}"
            )
        return TaskResult(
            True,
            f"schema de {len(results)} banco(s)",
            details="\n".join(lines),
            artifacts=artifacts,
        )

    entry, catalog, error = results[0]
    summary = (
        f"schema de '{catalog['database']}': {len(catalog['tables'])} tabela(s), "
        f"{len(catalog['views'])} view(s) ({profile.name}/{catalog['dialect']})"
    )
    if error:
        summary += " (via dump; Docker indisponível)"
    return TaskResult(True, summary, artifacts=artifacts)


def handle_schema(ctx, params):
    raw_table = params.get("table")
    if not raw_table:
        return TaskResult(False, "parâmetro 'table' obrigatório", exit_code=2)

    hint_db, table_name = split_table_ref(raw_table)
    param_db = params.get("database")
    if hint_db and param_db and str(hint_db).lower() != str(param_db).lower():
        return TaskResult(
            False,
            f"banco divergente: tabela '{raw_table}' e --database {param_db}",
            exit_code=2,
        )
    chosen_db = param_db or hint_db
    try:
        only_entry = _resolve_entry(ctx, chosen_db) if chosen_db else None
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)

    catalogs = db_store.load_catalogs(ctx)
    if not catalogs:
        return TaskResult(
            False, "schema-catalog.json não encontrado; rode db:snapshot", exit_code=2
        )

    matches: list[tuple[str, dict, dict]] = []
    for key, catalog in catalogs.items():
        if only_entry and key != only_entry["key"]:
            continue
        table = next(
            (item for item in catalog.get("tables", []) if item.get("name") == table_name),
            None,
        )
        if table is not None:
            matches.append((key, catalog, table))

    if not matches:
        if only_entry:
            return TaskResult(
                False,
                f"tabela não encontrada: {qualified_name(only_entry['key'], table_name)}",
                exit_code=2,
            )
        return TaskResult(False, f"tabela não encontrada: {table_name}", exit_code=2)
    if len(matches) > 1:
        available = ", ".join(key for key, _catalog, _table in matches)
        return TaskResult(
            False,
            f"tabela ambígua: {table_name} existe em {available}; use --database",
            exit_code=2,
        )

    key, _catalog, table = matches[0]
    all_specs = {entry["key"]: entry for entry in normalize_databases(ctx.config)}
    entry = all_specs.get(key) or {"key": key, "is_default": False}
    multi = db_store.is_multi(ctx.config)
    markdown = _table_markdown(table, key if multi else None)

    dictionary_dirs = [os.path.join(_db_dir(ctx), "dictionary")]
    multi_dir = os.path.join(db_store.paths_for(ctx, entry)["base"], "dictionary")
    if multi_dir not in dictionary_dirs:
        dictionary_dirs.append(multi_dir)
    for dictionary_dir in dictionary_dirs:
        if not os.path.isdir(dictionary_dir):
            continue
        for filename in sorted(os.listdir(dictionary_dir)):
            if filename.lower().endswith((".yaml", ".yml")):
                markdown += f"\n\n## Dicionário ({filename})\n\n```yaml\n"
                markdown += read_text(os.path.join(dictionary_dir, filename))
                markdown += "\n```\n"

    markdown += _links_section(
        ctx,
        table_name,
        database_key=key if multi else None,
        legacy_ok=not multi,
    )

    label = qualified_name(key, table_name) if multi else table_name
    return TaskResult(True, f"schema da tabela {label}", details=markdown)


def _catalog_columns(ctx, database_key: str | None = None) -> dict[str, list[str]]:
    """Colunas por tabela (minúsculas) do banco selecionado/padrão."""
    key = database_key or db_store.spec(ctx)["key"]
    catalog = db_store.load_catalog(ctx, db_store.spec(ctx, key))
    if catalog is None:
        return {}
    return _columns_from_catalog(catalog)


def _columns_from_catalog(catalog: dict) -> dict[str, list[str]]:
    columns: dict[str, list[str]] = {}
    for table in catalog.get("tables") or []:
        name = str(table.get("name") or "").lower()
        if name:
            columns[name] = [str(col.get("name")) for col in table.get("columns") or []]
    return columns


def _column_catalogs(ctx) -> dict[str, dict[str, list[str]]]:
    return {
        str(key).lower(): _columns_from_catalog(catalog)
        for key, catalog in db_store.load_catalogs(ctx).items()
    }


def _masked_columns(
    ctx, select, rules, selected_key: str | None = None
) -> tuple[set[int], int, str | None]:
    """Índices das colunas de saída que casam com ``policy.redact.columns``.

    O ``mysql -N`` não devolve cabeçalho, então o mapeamento vem do próprio
    SELECT (e do catálogo, para ``*``). Devolve ``(índices, largura, problema)``;
    com ``problema`` a consulta deve ser negada (falha fechada).
    """
    selected = str(selected_key or db_store.spec(ctx)["key"]).lower()
    catalogs = _column_catalogs(ctx)
    aliases: dict[str, tuple[str, str]] = {}
    order: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def db_for(hint, default):
        if not hint:
            return default
        entry = database_for_schema(getattr(ctx, "config", None), hint)
        return str(entry["key"]).lower() if entry else str(hint).lower()

    for table in select.find_all(exp.Table):
        name = table.name
        db_key = db_for(table.db or None, selected)
        aliases[table.alias_or_name.lower()] = (db_key, name)
        aliases.setdefault(name.lower(), (db_key, name))
        key = (db_key, name.lower())
        if key not in seen:
            seen.add(key)
            order.append((db_key, name))

    masked: set[int] = set()
    index = 0

    for expression in select.expressions:
        inner = expression.this if isinstance(expression, exp.Alias) else expression
        is_star = isinstance(inner, exp.Star) or (
            isinstance(inner, exp.Column) and isinstance(inner.this, exp.Star)
        )
        if is_star:
            qualifier = inner.table if isinstance(inner, exp.Column) else ""
            if qualifier:
                targets = [aliases.get(qualifier.lower(), (selected, qualifier))]
            else:
                targets = order
            if not targets:
                return (
                    set(),
                    0,
                    "não foi possível expandir '*' sem uma tabela no FROM; "
                    "liste as colunas explicitamente",
                )
            for db_key, table_name in targets:
                columns = catalogs.get(db_key, {}).get(table_name.lower())
                if columns is None:
                    return (
                        set(),
                        0,
                        f"não foi possível expandir '*' para a tabela {table_name} "
                        "(rode `db:snapshot`) ou liste as colunas explicitamente; "
                        "a máscara de colunas (policy.redact.columns) exige isso",
                    )
                for column in columns:
                    if redact.column_matches(rules, table_name, column):
                        masked.add(index)
                    index += 1
            continue

        candidates: list[str | None] = [name for _db, name in order] or [None]
        hit = False
        for column in expression.find_all(exp.Column):
            if column.table:
                resolved = aliases.get(column.table.lower())
                tables = [resolved[1] if resolved else column.table]
            else:
                tables = candidates
            if any(redact.column_matches(rules, t, column.name) for t in tables):
                hit = True
        if isinstance(expression, exp.Alias) and expression.alias:
            if any(redact.column_matches(rules, t, expression.alias) for t in candidates):
                hit = True
        if hit:
            masked.add(index)
        index += 1

    return masked, index, None


def _validate_query_databases(ctx, statements, entry, dialect) -> str | None:
    """Impede qualificar um banco que vive em outra conexão/dialeto."""
    config = getattr(ctx, "config", None) or {}
    for stmt in statements:
        for table in stmt.find_all(exp.Table):
            hint = table.db or None
            if not hint:
                continue
            other = database_for_schema(config, hint)
            if other is None or other["key"] == entry["key"]:
                continue
            other_dialect = database_dialect(config, other)
            same_container = (
                str(other.get("container") or "").lower()
                == str(entry.get("container") or "").lower()
            )
            same_db = _database_name(other).lower() == _database_name(entry).lower()
            if other_dialect != dialect or not same_container:
                return (
                    f"a consulta referencia o banco '{other['key']}', que usa outra "
                    f"conexão/dialeto; execute com --database {other['key']}"
                )
            if dialect == "postgres" and not same_db:
                return (
                    f"no PostgreSQL o banco '{other['key']}' exige outra conexão; "
                    f"execute com --database {other['key']}"
                )
    return None


# Nós que caracterizam escrita/DDL/execução (não podem aparecer numa consulta).
_WRITE_NODE_NAMES = (
    "Delete", "Update", "Insert", "Drop", "Alter", "Create", "Command", "Merge",
    "TruncateTable", "Grant", "Revoke", "Set", "Use", "Transaction", "Commit",
    "Rollback", "Copy", "LoadData", "Execute",
)
_WRITE_NODES = tuple(
    node
    for node in (getattr(exp, name, None) for name in _WRITE_NODE_NAMES)
    if isinstance(node, type)
) if exp is not None else ()

# Funções com efeito colateral, leitura de arquivo, lock ou espera (DoS).
_DANGEROUS_FUNCTIONS = frozenset(
    {
        "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
        "pg_terminate_backend", "pg_cancel_backend", "pg_reload_conf",
        "pg_rotate_logfile", "pg_switch_wal", "pg_create_restore_point",
        "pg_sleep", "pg_sleep_for", "pg_sleep_until",
        "lo_import", "lo_export", "lo_unlink", "lo_create", "lo_put",
        "dblink", "dblink_exec", "dblink_connect", "dblink_connect_u",
        "dblink_send_query",
        "load_file", "sleep", "benchmark", "get_lock", "release_lock",
        "sys_exec", "sys_eval",
    }
)

# Comentários versionados do MySQL (`/*!50000 ... */`) são executados pelo
# servidor, mas o sqlglot os trata como comentário comum.
_EXEC_COMMENT_RE = re.compile(r"/\*!")
_OUTFILE_RE = re.compile(r"\binto\s+(?:outfile|dumpfile)\b", re.IGNORECASE)


def _function_name(node) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name or "").lower()
    if isinstance(node, exp.Func):
        try:
            return str(node.sql_name() or "").lower()
        except Exception:  # noqa: BLE001 - dialetos exóticos
            return type(node).__name__.lower()
    return ""


def _readonly_problem(text: str, statements) -> str | None:
    """Motivo pelo qual a consulta não é somente leitura (``None`` se for)."""
    if _EXEC_COMMENT_RE.search(text):
        return "comentários executáveis (/*!) não são permitidos em db:query"
    if _OUTFILE_RE.search(text):
        return "INTO OUTFILE/DUMPFILE não é permitido em db:query"
    for stmt in statements:
        for node in stmt.walk():
            if _WRITE_NODES and isinstance(node, _WRITE_NODES):
                return (
                    "db:query aceita apenas consultas somente leitura "
                    f"(encontrado: {type(node).__name__})"
                )
            name = _function_name(node)
            if name and name in _DANGEROUS_FUNCTIONS:
                return f"função não permitida em db:query: {name}"
    return None


def handle_query(ctx, params):
    missing = _missing_sqlglot("db:query")
    if missing:
        return missing

    sql = params.get("sql")
    if not sql:
        return TaskResult(False, "parâmetro 'sql' obrigatório", exit_code=2)

    config = getattr(ctx, "config", None) or {}
    try:
        profile = resolve_profile(config)
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)

    try:
        entry = _resolve_entry(ctx, params.get("database"))
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)

    dialect = database_dialect(config, entry, profile)
    try:
        statements = sqlglot.parse(str(sql), read=dialect)
    except Exception as exc:  # noqa: BLE001
        return TaskResult(False, f"SQL inválido para o dialeto {dialect}: {exc}", exit_code=2)

    allowed = (exp.Select, exp.Show, exp.Describe)
    if not statements or any(not isinstance(stmt, allowed) for stmt in statements):
        return TaskResult(
            False,
            "db:query aceita apenas SELECT/SHOW/DESCRIBE/EXPLAIN",
            exit_code=3,
            status="denied",
        )

    problem = _readonly_problem(str(sql), statements)
    if problem:
        return TaskResult(False, problem, exit_code=3, status="denied")

    if dialect not in LIVE_DIALECTS:
        return TaskResult(
            False,
            f"db:query ao vivo não suportado para o dialeto {dialect}",
            details=(
                "Use o cliente do banco ou um dump. "
                f"Dialetos com consulta ao vivo: {', '.join(sorted(LIVE_DIALECTS))}."
            ),
            exit_code=2,
            status="unavailable",
        )

    problem = _validate_query_databases(ctx, statements, entry, dialect)
    if problem:
        return TaskResult(False, problem, exit_code=2, status="denied")

    limit = as_int(params.get("limit"), 50)
    if limit <= 0:
        limit = 50
    query = str(sql).strip().rstrip(";")
    if dialect in ("mysql", "mariadb", "postgres"):
        parts = []
        for stmt in statements:
            text = (
                query
                if len(statements) == 1
                else stmt.sql(dialect=dialect).strip().rstrip(";")
            )
            if isinstance(stmt, exp.Select) and stmt.args.get("limit") is None:
                text = f"{text} LIMIT {limit}"
            parts.append(text)
        query = "; ".join(parts)

    try:
        rows_entry = (
            entry
            if (db_store.is_multi(config) or params.get("database"))
            else None
        )
        rows = _db_rows(ctx, query, dialect, rows_entry, readonly=True)
    except Exception as exc:  # noqa: BLE001
        return TaskResult(False, "falha ao executar a consulta", details=str(exc), exit_code=2)

    summary = f"{len(rows)} linha(s) retornada(s)"
    if db_store.is_multi(config) or params.get("database"):
        summary += f" (banco: {entry['key']})"
    policy = redact.get_policy(config)
    if (
        policy.columns
        and redact.applies(policy, "exec")
        and isinstance(statements[0], exp.Select)
    ):
        masked, width, problem = _masked_columns(
            ctx, statements[0], policy.columns, selected_key=entry["key"]
        )
        if not problem and any(len(row) != width for row in rows):
            problem = (
                "o número de colunas retornadas não bate com o SELECT; "
                "liste as colunas explicitamente"
            )
        if problem:
            return TaskResult(
                False,
                "db:query bloqueado pela máscara de colunas",
                details=problem,
                exit_code=3,
                status="denied",
            )
        rows, masked_count = redact.mask_rows(rows, masked)
        if masked_count:
            summary += f", {masked_count} valor(es) mascarado(s) por coluna"

    details = "\n".join("\t".join(row) for row in rows)
    return TaskResult(
        True,
        summary,
        details=details,
        hint="Use `limit` menor ou um WHERE mais restrito.",
    )


register(
    TaskSpec(
        name="db:snapshot",
        intent="read",
        description="Extrai o schema dos bancos configurados (ao vivo ou do dump)",
        required=[],
        optional=["source", "database"],
        handler=handle_snapshot,
    )
)

register(
    TaskSpec(
        name="db:schema",
        intent="read",
        description="Gera o Markdown de uma tabela a partir do schema-catalog",
        required=["table"],
        optional=["database"],
        handler=handle_schema,
    )
)

register(
    TaskSpec(
        name="db:query",
        intent="read",
        description="Executa uma consulta somente leitura no banco selecionado",
        required=["sql"],
        optional=["limit", "database"],
        handler=handle_query,
    )
)
