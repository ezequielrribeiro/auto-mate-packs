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

from automate_pack_mapper.core import redact
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.config import get_legacy, get_legacy_path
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
    return ensure_dir(os.path.join(workspace(ctx), "knowledge", "db"))


def _catalog_path(ctx) -> str:
    return os.path.join(_db_dir(ctx), "schema-catalog.json")


def _tables_dir(ctx) -> str:
    return ensure_dir(os.path.join(_db_dir(ctx), "tables"))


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


def _parse_table(create, dialect: str = "mysql") -> dict:
    name = create.this.this.name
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

        if ref is not None:
            target = ref.this
            if isinstance(target, exp.Schema):
                ref_table = target.this.name if target.this is not None else None
                ref_columns = _col_names(target.expressions)
            elif isinstance(target, exp.Table):
                ref_table = target.name
                ref_columns = _col_names(ref.expressions)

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
    db_name = database

    for stmt in sqlglot.parse(sql_text, read=dialect):
        if stmt is None:
            continue

        if isinstance(stmt, exp.Use):
            db_name = stmt.this.name if stmt.this is not None else db_name
        elif isinstance(stmt, exp.Create):
            if stmt.kind == "TABLE":
                tables.append(_parse_table(stmt, dialect=dialect))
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
        "database": db_name or "unknown",
        "dialect": dialect,
        "extracted_from": {"container": None, "server_version": "dump", "dialect": dialect},
        "tables": tables,
        "views": views,
        "routines": routines,
    }


# ---------------------------------------------------------------------------
# Snapshot ao vivo (docker exec)
# ---------------------------------------------------------------------------
def _mysql_rows(ctx, sql: str) -> list[list[str]]:
    container = get_legacy(ctx.config, "db_container")
    database = get_legacy(ctx.config, "db_name")
    user_env = get_legacy(ctx.config, "db_user_env")
    pass_env = get_legacy(ctx.config, "db_password_env")
    user = os.environ.get(user_env, "root") if user_env else "root"
    password = os.environ.get(pass_env, "") if pass_env else ""

    cmd = ["docker", "exec"]
    if password:
        cmd.extend(["-e", f"MYSQL_PWD={password}"])
    cmd.append(str(container))
    cmd.extend(["mysql", f"-u{user}", "-N", "-B", "-e", sql])
    if database:
        cmd.append(str(database))

    res = run_process(cmd, timeout=120)
    if res.exit_code != 0 or res.timed_out:
        raise RuntimeError(res.combined or "falha ao consultar o MySQL")

    rows = []
    for line in res.stdout.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows


def snapshot_live_mysql(ctx) -> dict:
    database = get_legacy(ctx.config, "db_name") or "unknown"

    tables_rows = _mysql_rows(
        ctx,
        "SELECT TABLE_NAME, ENGINE, TABLE_COMMENT, TABLE_ROWS FROM information_schema.TABLES "
        f"WHERE TABLE_SCHEMA='{database}' AND TABLE_TYPE='BASE TABLE'",
    )
    columns_rows = _mysql_rows(
        ctx,
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, "
        "COLUMN_KEY, COLUMN_COMMENT FROM information_schema.COLUMNS "
        f"WHERE TABLE_SCHEMA='{database}' ORDER BY TABLE_NAME, ORDINAL_POSITION",
    )
    fk_rows = _mysql_rows(
        ctx,
        "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME, "
        "CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE "
        f"WHERE TABLE_SCHEMA='{database}' AND REFERENCED_TABLE_NAME IS NOT NULL",
    )
    index_rows = _mysql_rows(
        ctx,
        "SELECT TABLE_NAME, INDEX_NAME, COLUMN_NAME, NON_UNIQUE FROM information_schema.STATISTICS "
        f"WHERE TABLE_SCHEMA='{database}'",
    )
    view_rows = _mysql_rows(
        ctx,
        "SELECT TABLE_NAME, VIEW_DEFINITION FROM information_schema.VIEWS "
        f"WHERE TABLE_SCHEMA='{database}'",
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
        "database": database,
        "extracted_from": {"container": get_legacy(ctx.config, "db_container"), "server_version": "live", "dialect": "mysql"},
        "tables": list(tables.values()),
        "views": views,
        "routines": [],
    }


def _postgres_rows(ctx, sql: str) -> list[list[str]]:
    container = get_legacy(ctx.config, "db_container")
    database = get_legacy(ctx.config, "db_name")
    user_env = get_legacy(ctx.config, "db_user_env")
    pass_env = get_legacy(ctx.config, "db_password_env")
    user = os.environ.get(user_env, "postgres") if user_env else "postgres"
    password = os.environ.get(pass_env, "") if pass_env else ""

    cmd = ["docker", "exec"]
    if password:
        cmd.extend(["-e", f"PGPASSWORD={password}"])
    cmd.append(str(container))
    cmd.extend(["psql", f"-U{user}", "-t", "-A", "-F", "\t", "-c", sql])
    if database:
        cmd.extend(["-d", str(database)])

    res = run_process(cmd, timeout=120)
    if res.exit_code != 0 or res.timed_out:
        raise RuntimeError(res.combined or "falha ao consultar o PostgreSQL")

    rows = []
    for line in res.stdout.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows


def _db_rows(ctx, sql: str, dialect: str) -> list[list[str]]:
    """Executa a consulta no contêiner do banco, conforme o dialeto."""
    if dialect in ("mysql", "mariadb"):
        return _mysql_rows(ctx, sql)
    if dialect == "postgres":
        return _postgres_rows(ctx, sql)
    raise RuntimeError(
        f"consulta ao vivo não suportada para o dialeto {dialect}; "
        "use o cliente do banco ou um dump"
    )


def snapshot_live_postgres(ctx) -> dict:
    database = get_legacy(ctx.config, "db_name") or "unknown"
    not_system = (
        "table_schema = current_schema()"
    )

    tables_rows = _postgres_rows(
        ctx,
        "SELECT c.relname, COALESCE(obj_description(c.oid, 'pg_class'), ''), "
        "GREATEST(c.reltuples::bigint, 0) "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        f"WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') "
        "ORDER BY c.relname",
    )
    columns_rows = _postgres_rows(
        ctx,
        "SELECT table_name, column_name, data_type, is_nullable, column_default "
        f"FROM information_schema.columns WHERE {not_system} "
        "ORDER BY table_name, ordinal_position",
    )
    key_rows = _postgres_rows(
        ctx,
        "SELECT tc.table_name, tc.constraint_name, tc.constraint_type, kcu.column_name "
        "FROM information_schema.table_constraints tc "
        "JOIN information_schema.key_column_usage kcu "
        "  ON kcu.constraint_name = tc.constraint_name "
        " AND kcu.table_schema = tc.table_schema "
        f"WHERE {not_system} AND tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE') "
        "ORDER BY tc.table_name, tc.constraint_name, kcu.ordinal_position",
    )
    fk_rows = _postgres_rows(
        ctx,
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
    view_rows = _postgres_rows(
        ctx,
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
        "database": database,
        "dialect": "postgres",
        "extracted_from": {
            "container": get_legacy(ctx.config, "db_container"),
            "server_version": "live",
            "dialect": "postgres",
        },
        "tables": list(tables.values()),
        "views": views,
        "routines": [],
    }


def snapshot_live(ctx, dialect: str = "mysql") -> dict:
    if dialect in ("mysql", "mariadb"):
        return snapshot_live_mysql(ctx)
    if dialect == "postgres":
        return snapshot_live_postgres(ctx)
    raise RuntimeError(f"snapshot ao vivo não suportado para o dialeto {dialect}")


# ---------------------------------------------------------------------------
# Geração de Markdown por tabela
# ---------------------------------------------------------------------------
def _table_markdown(table: dict) -> str:
    lines = [f"# Tabela: {table['name']}", ""]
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
            lines.append(
                f"- ({fk.get('origin', 'declared')}) {', '.join(fk['columns'])} → "
                f"{fk['ref_table']}.{', '.join(fk['ref_columns'])}"
            )

    return "\n".join(lines) + "\n"


def _links_section(ctx, table_name: str) -> str:
    """Anexa ao Markdown da tabela o que o db:links encontrou no código."""
    links_dir = os.path.join(workspace(ctx), "knowledge", "links")
    links_path = os.path.join(links_dir, "code-db-links.json")
    fks_path = os.path.join(links_dir, "fk-inferred.json")

    links = []
    if os.path.isfile(links_path):
        with open(links_path, "r", encoding="utf-8") as fh:
            links = [item for item in json.load(fh) if item.get("table") == table_name]

    fks = []
    if os.path.isfile(fks_path):
        with open(fks_path, "r", encoding="utf-8") as fh:
            fks = [
                item
                for item in json.load(fh)
                if item.get("table") == table_name or item.get("ref_table") == table_name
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
            parts.append(
                f"- `{fk['table']}.{columns}` → `{fk['ref_table']}.{ref_columns}`"
            )
            for evidence in fk.get("evidence") or []:
                parts.append(f"  - evidência: `{evidence}`")
        parts.append("")

    return "\n".join(parts)


def _write_outputs(ctx, catalog: dict) -> list[str]:
    write_json(_catalog_path(ctx), catalog)
    artifacts = [_catalog_path(ctx)]
    tables_dir = _tables_dir(ctx)
    for table in catalog.get("tables") or []:
        path = os.path.join(tables_dir, f"{table['name']}.md")
        write_text(path, _table_markdown(table))
        artifacts.append(path)
    return artifacts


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

    dialect = profile.db_dialect
    dump_path = get_legacy_path(ctx.config, "schema_dump")
    live_ready = dialect in LIVE_DIALECTS and bool(get_legacy(ctx.config, "db_container"))

    catalog = None
    error = None

    if source in ("auto", "live"):
        if live_ready:
            try:
                catalog = snapshot_live(ctx, dialect)
            except Exception as exc:  # noqa: BLE001
                error = str(exc)
                if source == "live":
                    return TaskResult(
                        False,
                        "falha no snapshot ao vivo",
                        details=error,
                        exit_code=2,
                    )
        elif source == "live":
            return TaskResult(
                False,
                f"snapshot ao vivo não suportado para o dialeto {dialect}",
                details=(
                    "Dialetos com coletor ao vivo: mysql, postgres. "
                    "Para os demais, aponte legacy.schema_dump e use --source dump."
                ),
                exit_code=2,
                status="unavailable",
            )

    if catalog is None and dump_path and os.path.isfile(dump_path):
        catalog = parse_dump(
            read_text(dump_path, profile.encoding),
            database=get_legacy(ctx.config, "db_name"),
            dialect=dialect,
        )
        catalog["extracted_from"]["source_file"] = dump_path

    if catalog is None:
        hint = ""
        if not live_ready and dialect not in LIVE_DIALECTS:
            hint = (
                f"dialeto {dialect} não tem coletor ao vivo; "
                "configure legacy.schema_dump e use --source dump"
            )
        return TaskResult(
            False,
            "não foi possível obter o schema (Docker indisponível e dump ausente)",
            details="\n".join(part for part in (hint, error or "") if part),
            exit_code=2,
        )

    catalog["dialect"] = dialect
    catalog.setdefault("extracted_from", {})["dialect"] = dialect

    artifacts = _write_outputs(ctx, catalog)
    summary = (
        f"schema de '{catalog['database']}': {len(catalog['tables'])} tabela(s), "
        f"{len(catalog['views'])} view(s) ({profile.name}/{dialect})"
    )
    if error:
        summary += " (via dump; Docker indisponível)"
    return TaskResult(True, summary, artifacts=artifacts)


def handle_schema(ctx, params):
    table_name = params.get("table")
    if not table_name:
        return TaskResult(False, "parâmetro 'table' obrigatório", exit_code=2)

    if not os.path.isfile(_catalog_path(ctx)):
        return TaskResult(False, "schema-catalog.json não encontrado; rode db:snapshot", exit_code=2)

    with open(_catalog_path(ctx), "r", encoding="utf-8") as fh:
        catalog = json.load(fh)

    table = next((t for t in catalog.get("tables", []) if t["name"] == table_name), None)
    if table is None:
        return TaskResult(False, f"tabela não encontrada: {table_name}", exit_code=2)

    markdown = _table_markdown(table)

    dictionary_dir = os.path.join(_db_dir(ctx), "dictionary")
    if os.path.isdir(dictionary_dir):
        for filename in sorted(os.listdir(dictionary_dir)):
            if filename.lower().endswith((".yaml", ".yml")):
                markdown += f"\n\n## Dicionário ({filename})\n\n```yaml\n"
                markdown += read_text(os.path.join(dictionary_dir, filename))
                markdown += "\n```\n"

    markdown += _links_section(ctx, table_name)

    return TaskResult(True, f"schema da tabela {table_name}", details=markdown)


def _catalog_columns(ctx) -> dict[str, list[str]]:
    """Colunas por tabela (minúsculas) do ``schema-catalog.json``."""
    try:
        with open(_catalog_path(ctx), "r", encoding="utf-8") as fh:
            catalog = json.load(fh)
    except (OSError, ValueError):
        return {}

    columns: dict[str, list[str]] = {}
    for table in catalog.get("tables") or []:
        name = str(table.get("name") or "").lower()
        if name:
            columns[name] = [str(col.get("name")) for col in table.get("columns") or []]
    return columns


def _masked_columns(ctx, select, rules) -> tuple[set[int], int, str | None]:
    """Índices das colunas de saída que casam com ``policy.redact.columns``.

    O ``mysql -N`` não devolve cabeçalho, então o mapeamento vem do próprio
    SELECT (e do catálogo, para ``*``). Devolve ``(índices, largura, problema)``;
    com ``problema`` a consulta deve ser negada (falha fechada).
    """
    aliases: dict[str, str] = {}
    order: list[str] = []
    for table in select.find_all(exp.Table):
        name = table.name
        aliases[table.alias_or_name.lower()] = name
        aliases.setdefault(name.lower(), name)
        if name not in order:
            order.append(name)

    catalog = None
    masked: set[int] = set()
    index = 0

    for expression in select.expressions:
        inner = expression.this if isinstance(expression, exp.Alias) else expression
        is_star = isinstance(inner, exp.Star) or (
            isinstance(inner, exp.Column) and isinstance(inner.this, exp.Star)
        )
        if is_star:
            qualifier = inner.table if isinstance(inner, exp.Column) else ""
            targets = [aliases.get(qualifier.lower(), qualifier)] if qualifier else order
            if catalog is None:
                catalog = _catalog_columns(ctx)
            for table_name in targets:
                columns = catalog.get(table_name.lower())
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

        candidates: list[str | None] = list(order) or [None]
        hit = False
        for column in expression.find_all(exp.Column):
            tables = (
                [aliases.get(column.table.lower(), column.table)]
                if column.table
                else candidates
            )
            if any(redact.column_matches(rules, t, column.name) for t in tables):
                hit = True
        if isinstance(expression, exp.Alias) and expression.alias:
            if any(redact.column_matches(rules, t, expression.alias) for t in candidates):
                hit = True
        if hit:
            masked.add(index)
        index += 1

    return masked, index, None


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

    dialect = profile.db_dialect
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

    limit = as_int(params.get("limit"), 50)
    query = str(sql).strip().rstrip(";")
    if (
        isinstance(statements[0], exp.Select)
        and dialect in ("mysql", "mariadb", "postgres")
        and "limit" not in query.lower()
    ):
        query = f"{query} LIMIT {limit}"

    try:
        rows = _db_rows(ctx, query, dialect)
    except Exception as exc:  # noqa: BLE001
        return TaskResult(False, "falha ao executar a consulta", details=str(exc), exit_code=2)

    summary = f"{len(rows)} linha(s) retornada(s)"
    policy = redact.get_policy(config)
    if (
        policy.columns
        and redact.applies(policy, "exec")
        and isinstance(statements[0], exp.Select)
    ):
        masked, width, problem = _masked_columns(ctx, statements[0], policy.columns)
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
        description="Extrai o schema do MySQL (ao vivo via docker exec ou do dump)",
        required=[],
        optional=["source"],
        handler=handle_snapshot,
    )
)

register(
    TaskSpec(
        name="db:schema",
        intent="read",
        description="Gera o Markdown de uma tabela a partir do schema-catalog",
        required=["table"],
        optional=[],
        handler=handle_schema,
    )
)

register(
    TaskSpec(
        name="db:query",
        intent="read",
        description="Executa uma consulta somente leitura no MySQL",
        required=["sql"],
        optional=["limit"],
        handler=handle_query,
    )
)
