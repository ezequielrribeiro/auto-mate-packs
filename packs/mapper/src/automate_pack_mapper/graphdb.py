"""Store SQLite consultável do mapeamento (M1)."""

import hashlib
import json
import os
import sqlite3
from datetime import datetime

from automate_pack_mapper.core.config import resolve_path
from automate_pack_mapper.core.databases import qualified_name, split_table_ref
from automate_pack_mapper.core.util import legacy_repo, workspace

SCHEMA_VERSION = 2
DEFAULT_PATH = "knowledge/graph.sqlite"

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
  path TEXT PRIMARY KEY,
  dir TEXT,
  loc INTEGER,
  size INTEGER,
  mtime INTEGER,
  hash TEXT,
  language TEXT,
  generated INTEGER NOT NULL DEFAULT 0,
  surface TEXT
);
CREATE TABLE IF NOT EXISTS symbols (
  id TEXT PRIMARY KEY,
  file_path TEXT NOT NULL,
  name TEXT NOT NULL,
  kind TEXT,
  line_start INTEGER,
  line_end INTEGER,
  exported INTEGER NOT NULL DEFAULT 0,
  confidence TEXT NOT NULL DEFAULT 'parsed'
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_path);
CREATE TABLE IF NOT EXISTS imports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  file_path TEXT NOT NULL,
  target_path TEXT,
  specifier TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'import',
  line INTEGER,
  confidence TEXT NOT NULL DEFAULT 'parsed'
);
CREATE INDEX IF NOT EXISTS idx_imports_file ON imports(file_path);
CREATE TABLE IF NOT EXISTS tables (
  database TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  PRIMARY KEY (database, name)
);
CREATE INDEX IF NOT EXISTS idx_tables_name ON tables(name);
CREATE TABLE IF NOT EXISTS table_ops (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT NOT NULL,
  database TEXT NOT NULL DEFAULT '',
  schema TEXT,
  file_path TEXT NOT NULL,
  line INTEGER,
  op TEXT,
  access TEXT,
  sql TEXT,
  symbol TEXT,
  confidence TEXT
);
CREATE INDEX IF NOT EXISTS idx_ops_table ON table_ops(table_name, access);
CREATE INDEX IF NOT EXISTS idx_ops_file ON table_ops(file_path);
CREATE TABLE IF NOT EXISTS fk_inferred (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  from_table TEXT NOT NULL,
  to_table TEXT NOT NULL,
  from_database TEXT NOT NULL DEFAULT '',
  to_database TEXT NOT NULL DEFAULT '',
  columns_json TEXT,
  ref_columns_json TEXT,
  evidence TEXT,
  confidence TEXT
);
CREATE INDEX IF NOT EXISTS idx_fk_from ON fk_inferred(from_table);
CREATE TABLE IF NOT EXISTS includes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  file_path TEXT NOT NULL,
  target_path TEXT,
  kind TEXT,
  line INTEGER
);
CREATE INDEX IF NOT EXISTS idx_includes_file ON includes(file_path);
CREATE TABLE IF NOT EXISTS index_cache (
  path TEXT PRIMARY KEY,
  hash TEXT NOT NULL,
  parser_version INTEGER NOT NULL,
  facts_hash TEXT,
  indexed_at TEXT NOT NULL
);
"""

_TABLES_DDL = """
CREATE TABLE tables (
  database TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  PRIMARY KEY (database, name)
)
"""


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.Error:
        return set()
    return {str(row[1]) for row in rows}


def _migrate(conn: sqlite3.Connection) -> None:
    """Migra o store single-db (v1) para identidade (database, tabela)."""
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "tables" in existing and "database" not in _columns(conn, "tables"):
        conn.execute("ALTER TABLE tables RENAME TO tables_legacy")
        conn.execute(_TABLES_DDL)
        conn.execute(
            "INSERT OR IGNORE INTO tables(database, name) "
            "SELECT '', name FROM tables_legacy"
        )
        conn.execute("DROP TABLE tables_legacy")
    if "table_ops" in existing:
        cols = _columns(conn, "table_ops")
        if "database" not in cols:
            conn.execute(
                "ALTER TABLE table_ops ADD COLUMN database TEXT NOT NULL DEFAULT ''"
            )
        if "schema" not in cols:
            conn.execute("ALTER TABLE table_ops ADD COLUMN schema TEXT")
    if "fk_inferred" in existing:
        cols = _columns(conn, "fk_inferred")
        if "from_database" not in cols:
            conn.execute(
                "ALTER TABLE fk_inferred ADD COLUMN from_database TEXT NOT NULL DEFAULT ''"
            )
        if "to_database" not in cols:
            conn.execute(
                "ALTER TABLE fk_inferred ADD COLUMN to_database TEXT NOT NULL DEFAULT ''"
            )
    conn.commit()


def db_path(ctx) -> str:
    configured = ((ctx.config or {}).get("graph") or {}).get("path")
    if configured:
        return os.path.abspath(resolve_path(ctx.config, str(configured)))
    return os.path.join(workspace(ctx), "knowledge", "graph.sqlite")


def connect(ctx) -> sqlite3.Connection:
    path = db_path(ctx)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    conn.executescript(DDL)
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
    return conn


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").lstrip("./")


def _hash(path: str) -> str:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return "sha256:" + digest.hexdigest()
    except OSError:
        return ""


def _surface(path: str) -> str:
    parts = _norm(path).split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def _language(path: str, profile) -> str:
    ext = os.path.splitext(path)[1].lower()
    return (getattr(profile, "languages", {}) or {}).get(ext, "")


def sync_skeleton(ctx, files_index: dict, profile, parser_version: int, force: bool = False) -> dict:
    """Sincroniza files/symbols/imports a partir do ``files_index`` do esqueleto."""
    repo = os.path.abspath(legacy_repo(ctx))
    conn = connect(ctx)
    now = datetime.now().isoformat(timespec="seconds")
    parser_version = int(parser_version or 0)
    try:
        with conn:
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS current_paths(path TEXT PRIMARY KEY)")
            conn.execute("DELETE FROM current_paths")
            for rel, entry in files_index.items():
                rel_norm = _norm(rel)
                path = os.path.join(repo, rel)
                digest = _hash(path)
                size = int(entry.get("size") or (os.path.getsize(path) if os.path.isfile(path) else 0))
                mtime = int(entry.get("mtime") or (int(os.path.getmtime(path)) if os.path.isfile(path) else 0))
                conn.execute(
                    "INSERT OR REPLACE INTO files(path, dir, loc, size, mtime, hash, language, generated, surface) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        rel_norm,
                        os.path.dirname(rel_norm),
                        int(entry.get("loc") or 0),
                        size,
                        mtime,
                        digest,
                        _language(rel_norm, profile),
                        0,
                        _surface(rel_norm),
                    ),
                )
                conn.execute("INSERT OR REPLACE INTO current_paths(path) VALUES(?)", (rel_norm,))

                cached = conn.execute(
                    "SELECT hash, parser_version FROM index_cache WHERE path=?", (rel_norm,)
                ).fetchone()
                if cached and cached["hash"] == digest and int(cached["parser_version"]) == parser_version and not force:
                    continue

                conn.execute("DELETE FROM symbols WHERE file_path=?", (rel_norm,))
                conn.execute("DELETE FROM imports WHERE file_path=?", (rel_norm,))
                for symbol in entry.get("symbols") or []:
                    name = str(symbol.get("name") or "").strip()
                    if not name:
                        continue
                    kind = str(symbol.get("kind") or "symbol")
                    line = int(symbol.get("line") or symbol.get("start") or 0)
                    sid = hashlib.sha1(f"{rel_norm}:{name}:{kind}:{line}".encode("utf-8")).hexdigest()
                    conn.execute(
                        "INSERT OR REPLACE INTO symbols(id, file_path, name, kind, line_start, line_end, exported, confidence) "
                        "VALUES(?,?,?,?,?,?,?,?)",
                        (
                            sid,
                            rel_norm,
                            name,
                            kind,
                            line,
                            int(symbol.get("end") or line),
                            int(bool(symbol.get("exported"))),
                            "parsed",
                        ),
                    )
                for specifier in entry.get("imports") or []:
                    conn.execute(
                        "INSERT INTO imports(file_path, target_path, specifier, kind, line, confidence) "
                        "VALUES(?,?,?,?,?,?)",
                        (rel_norm, str(specifier), str(specifier), "import", 0, "heuristic"),
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO index_cache(path, hash, parser_version, facts_hash, indexed_at) "
                    "VALUES(?,?,?,?,?)",
                    (rel_norm, digest, parser_version, "", now),
                )

            conn.execute("DELETE FROM files WHERE path NOT IN (SELECT path FROM current_paths)")
            conn.execute("DELETE FROM symbols WHERE file_path NOT IN (SELECT path FROM files)")
            conn.execute("DELETE FROM imports WHERE file_path NOT IN (SELECT path FROM files)")
            conn.execute("DELETE FROM index_cache WHERE path NOT IN (SELECT path FROM files)")
    finally:
        conn.close()
    return {"files": len(files_index), "db": db_path(ctx)}


def sync_links(ctx, links: list[dict], fks: list[dict], includes: list[dict]) -> dict:
    """Sincroniza tables/table_ops/fk_inferred/includes a partir do db:links."""
    conn = connect(ctx)
    try:
        with conn:
            for table in ("tables", "table_ops", "fk_inferred", "includes"):
                conn.execute(f"DELETE FROM {table}")
            identities: set[tuple[str, str]] = set()
            for link in links:
                name = str(link.get("table") or "")
                if name:
                    identities.add((str(link.get("database") or ""), name))
            for fk in fks:
                to_name = str(fk.get("ref_table") or "")
                if to_name:
                    identities.add(
                        (
                            str(fk.get("ref_database") or fk.get("database") or ""),
                            to_name,
                        )
                    )
                from_name = str(fk.get("table") or "")
                if from_name:
                    identities.add((str(fk.get("database") or ""), from_name))
            for database, name in sorted(identities):
                conn.execute(
                    "INSERT OR IGNORE INTO tables(database, name) VALUES(?,?)",
                    (database, name),
                )
            for link in links:
                table = str(link.get("table") or "")
                if not table:
                    continue
                operation = str(link.get("operation") or "read")
                conn.execute(
                    "INSERT INTO table_ops(table_name, database, schema, file_path, line, op, access, sql, symbol, confidence) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        table,
                        str(link.get("database") or ""),
                        link.get("schema") or link.get("schema_ref"),
                        _norm(link.get("file") or ""),
                        int(link.get("line") or 0),
                        operation,
                        "write" if operation == "write" else "read",
                        str(link.get("snippet") or ""),
                        link.get("symbol"),
                        str(link.get("confidence") or ""),
                    ),
                )
            for fk in fks:
                conn.execute(
                    "INSERT INTO fk_inferred(from_table, to_table, from_database, to_database, columns_json, ref_columns_json, evidence, confidence) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        str(fk.get("table") or ""),
                        str(fk.get("ref_table") or ""),
                        str(fk.get("database") or ""),
                        str(fk.get("ref_database") or fk.get("database") or ""),
                        json.dumps(fk.get("columns") or [], ensure_ascii=False),
                        json.dumps(fk.get("ref_columns") or [], ensure_ascii=False),
                        ", ".join(str(item) for item in (fk.get("evidence") or [])),
                        str(fk.get("confidence") or "inferred"),
                    ),
                )
            for item in includes:
                conn.execute(
                    "INSERT INTO includes(file_path, target_path, kind, line) VALUES(?,?,?,?)",
                    (
                        _norm(item.get("file") or ""),
                        str(item.get("target") or ""),
                        str(item.get("type") or "include"),
                        int(item.get("line") or 0),
                    ),
                )
    finally:
        conn.close()
    return {
        "tables": len(identities),
        "ops": len(links),
        "fks": len(fks),
        "includes": len(includes),
    }


def stats(ctx) -> dict:
    conn = connect(ctx)
    try:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in ("files", "symbols", "imports", "tables", "table_ops", "fk_inferred", "includes")
        }
        counts["db"] = db_path(ctx)
        counts["schema_version"] = SCHEMA_VERSION
        return counts
    finally:
        conn.close()


def impact_by_table(ctx, table: str, database: str | None = None) -> list[dict]:
    if database is None and "." in str(table or ""):
        hint_db, base_table = split_table_ref(table)
        if hint_db:
            database, table = hint_db, base_table
    conn = connect(ctx)
    try:
        if database:
            rows = conn.execute(
                "SELECT * FROM table_ops WHERE table_name=? AND LOWER(database)=LOWER(?) "
                "ORDER BY access DESC, file_path, line",
                (table, database),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM table_ops WHERE table_name=? ORDER BY access DESC, file_path, line",
                (table,),
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def impact_by_symbol(ctx, symbol: str) -> list[dict]:
    conn = connect(ctx)
    try:
        rows = conn.execute(
            "SELECT * FROM table_ops WHERE symbol LIKE ? ORDER BY file_path, line",
            (f"%{symbol}%",),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def files_by_surface(ctx, surface: str) -> list[dict]:
    conn = connect(ctx)
    try:
        rows = conn.execute(
            "SELECT * FROM files WHERE surface=? ORDER BY path", (surface,)
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def symbol_at(ctx, file_path: str, line: int) -> dict | None:
    """Símbolo que contém ``line`` no arquivo (o menor intervalo vence)."""
    path = _norm(file_path)
    line = int(line or 0)
    if not path or line <= 0:
        return None
    conn = connect(ctx)
    try:
        rows = conn.execute(
            "SELECT * FROM symbols WHERE file_path=? AND line_start<=? AND "
            "COALESCE(line_end, line_start)>=? ORDER BY "
            "(COALESCE(line_end, line_start)-line_start), name LIMIT 1",
            (path, line, line),
        ).fetchall()
        return dict(rows[0]) if rows else None
    finally:
        conn.close()


def symbols_intersecting(ctx, file_path: str, ranges: list[tuple[int, int]]) -> list[dict]:
    """Símbolos do arquivo cujo intervalo cruza alguma faixa de linhas."""
    path = _norm(file_path)
    if not path or not ranges:
        return []
    conn = connect(ctx)
    try:
        rows = conn.execute(
            "SELECT * FROM symbols WHERE file_path=? ORDER BY line_start", (path,)
        ).fetchall()
        found = []
        for row in rows:
            start = int(row["line_start"] or 1)
            end = int(row["line_end"] or start)
            for first, last in ranges:
                if start <= last and end >= first:
                    found.append(dict(row))
                    break
        return found
    finally:
        conn.close()


def inbound_by_file(ctx) -> dict[str, int]:
    """Quantos imports/includes apontam para cada arquivo (por basename)."""
    conn = connect(ctx)
    try:
        paths = [row["path"] for row in conn.execute("SELECT path FROM files")]
        by_name: dict[str, list[str]] = {}
        for path in paths:
            by_name.setdefault(os.path.basename(path).lower(), []).append(path)

        counts: dict[str, int] = {}
        seen: set[tuple[str, str]] = set()
        for table, column in (("imports", "target_path"), ("includes", "target_path")):
            for row in conn.execute(f"SELECT file_path, {column} AS target FROM {table}"):
                target = _norm(row["target"] or "")
                if not target:
                    continue
                base = target.replace("\\", "/").rsplit("/", 1)[-1].lower()
                for candidate in by_name.get(base, []):
                    if candidate == row["file_path"]:
                        continue
                    key = (candidate, row["file_path"])
                    if key in seen:
                        continue
                    seen.add(key)
                    counts[candidate] = counts.get(candidate, 0) + 1
        return counts
    finally:
        conn.close()


def tables_for_files(ctx, files: list[str]) -> dict[str, dict]:
    """Resumo das tabelas tocadas por um conjunto de arquivos."""
    paths = sorted({_norm(item) for item in files if item})
    if not paths:
        return {}
    conn = connect(ctx)
    try:
        marks = ",".join("?" * len(paths))
        rows = conn.execute(
            f"SELECT * FROM table_ops WHERE file_path IN ({marks})", tuple(paths)
        ).fetchall()
        result: dict[str, dict] = {}
        for row in rows:
            name = row["table_name"]
            database = row["database"] or ""
            key = qualified_name(database, name) if database else name
            item = result.setdefault(
                key,
                {
                    "name": name,
                    "database": database,
                    "writes": 0,
                    "reads": 0,
                    "files": set(),
                },
            )
            if row["access"] == "write":
                item["writes"] += 1
            else:
                item["reads"] += 1
            item["files"].add(row["file_path"])
        for item in result.values():
            item["files"] = sorted(item["files"])
        return result
    finally:
        conn.close()
