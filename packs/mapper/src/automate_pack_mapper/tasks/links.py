"""Tarefa db:links — extrai SQL embutido no código e vínculos com tabelas.

O recorte de arquivos e o dialeto vêm do perfil de stack (`legacy.stack`), então
o mesmo extrator atende PHP, Java, C#, Ruby, JS/TS etc. A tarefa resolve o
símbolo (função/método) que contém cada ocorrência a partir do esqueleto
(`code:skeleton`) e gera visões em Markdown:

* ``code-db-links.json`` — vínculos código ↔ tabela;
* ``fk-inferred.json`` — FKs sugeridas a partir de JOINs e convenções de nome;
* ``includes.json`` — ``include``/``require``/``import``/``using``;
* ``code-db-links.md``, ``fk-inferred.md``, ``includes.md`` e ``tables/<tabela>.md``.
"""

import ast
import json
import os
import re
import shutil
from bisect import bisect_right
from functools import lru_cache

try:  # sqlglot é opcional: sem ele a extração cai no modo heurístico.
    import sqlglot
    from sqlglot import exp
except ImportError:  # pragma: no cover - exercitado em ambiente sem sqlglot
    sqlglot = None
    exp = None

from automate_pack_mapper import db_store
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.databases import (
    database_for_schema,
    qualified_name,
    resolve_database,
    split_table_ref,
)
from ..filters import config_excludes, iter_files
from ..profiles import resolve_profile
from automate_pack_mapper.core.progress import for_context, format_duration
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_int, legacy_repo, read_text, workspace, write_json, write_text

# Recorte histórico (usado quando nenhum perfil é resolvido nos testes).
EXTENSIONS = {".php", ".js", ".ts", ".jsx", ".tsx"}

# Acima disso o sqlglot pode demorar demais em uma única instrução; nesse caso
# caímos na análise heurística (que continua extraindo as tabelas).
MAX_SQL_CHARS = 32000

STRING_RE = re.compile(r"""(['"])((?:\\.|(?!\1).)*)\1""", re.S)
# ``REPLACE`` aceita as formas do MySQL: ``REPLACE INTO t ...``, ``REPLACE t SET ...``
# e ``REPLACE t (cols) VALUES ...``. O alvo só entra quando vem uma tabela seguida de
# uma cláusula, para não confundir a função ``REPLACE(...)`` nem prosa com SQL.
SQL_KEYWORDS = re.compile(
    r"(?:\b(?:SELECT|INSERT\s+INTO|UPDATE|DELETE)\b)"
    r"|\bREPLACE\s+(?:(?:LOW_PRIORITY|DELAYED)\s+)?"
    r"(?:INTO\b|`?[A-Za-z_]\w*`?\s*(?=SET\b|VALUES?\b|SELECT\b|PARTITION\b|\())",
    re.I,
)

# Cláusula que indica estrutura de consulta. Junto com ``SQL_KEYWORDS`` separa
# SQL de texto comum (``"update.php"``, ``"Update the docs"``), que o parser
# aceitaria como ``UPDATE php``/``UPDATE the``.
SQL_CLAUSE = re.compile(
    r"\b(?:FROM|JOIN|INTO|SET|VALUES|WHERE|USING|GROUP\s+BY|ORDER\s+BY|LIMIT|UNION|RETURNING)\b",
    re.I,
)

INCLUDE_RE = re.compile(
    r"\b(include|include_once|require|require_once)\b\s*\(?\s*([^;]+);",
    re.I,
)

# PHP heredoc/nowdoc: <<<SQL ... SQL; e <<<'SQL' ... SQL;
HEREDOC_RE = re.compile(
    r"<<<[ \t]*(['\"]?)([A-Za-z_]\w*)\1\r?\n(.*?)\r?\n[ \t]*\2\b",
    re.S,
)

# Parte de uma concatenação PHP: string literal, $var, $this->prop, {$var} ou {$this->prop}.
_PHP_VAR = r"(?:this->\w+|[A-Za-z_]\w*)"
_PHP_PART = rf"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|\${_PHP_VAR}|\{{\${_PHP_VAR}\}})"""
CONCAT_RE = re.compile(rf"{_PHP_PART}(?:\s*\.\s*{_PHP_PART})+", re.S)
PART_RE = re.compile(_PHP_PART, re.S)

# Atribuição simples de literal: $tabela = 'tb_x';
ASSIGN_RE = re.compile(
    r"""\$([A-Za-z_]\w*)\s*=\s*(['"])((?:\\.|(?!\2).)*)\2\s*;""",
    re.S,
)

# Propriedade com literal: ``$this->tabela = 'tb_x';`` ou ``private $tabela = 'tb_x';``.
PROP_ASSIGN_RE = re.compile(
    r"(?:\$this->|\b(?:private|protected|public|var)\s+(?:static\s+)?\$)(\w+)\s*=(?!=)\s*([^;]*);",
)
PROP_LITERAL_RE = re.compile(r"""^(['"])((?:\\.|(?!\1).)*)\1$""", re.S)

# Grupos: palavra-chave, schema (opcional) e tabela.
_TABLE_REF_RE = re.compile(
    r"\b(FROM|JOIN|INTO|UPDATE|USING)\s+(?:`?([A-Za-z_]\w*)`?\s*\.\s*)?`?([A-Za-z_]\w*)`?",
    re.I,
)

# Schema interpolado pelo PHP antes da tabela (``{$this->db}.tabela``,
# ``$this->db.tabela``, ``$base.tabela``). Antes da análise vira um
# identificador sentinela (o parser e a heurística o reconhecem como schema) e
# depois da análise volta para a expressão PHP original.
_SCHEMA_PREFIX_RE = re.compile(
    r"\b(FROM|JOIN|INTO|UPDATE|USING)(\s+)(\{\$[^{}]*\}|\$[A-Za-z_]\w*(?:->\w+)*)\s*\.\s*(?=[`\"']?[A-Za-z_])",
    re.I,
)


# ---------------------------------------------------------------------------
# Helpers de arquivo
# ---------------------------------------------------------------------------
def _iter_files(
    root: str,
    skipped: dict | None = None,
    max_bytes: int = 0,
    extensions: set[str] | frozenset[str] | None = None,
    exclude: list[str] | None = None,
):
    """Percorre as fontes analisáveis, acumulando estatísticas em ``skipped``."""
    yield from iter_files(
        root,
        extensions or EXTENSIONS,
        max_bytes=max_bytes,
        skipped=skipped,
        exclude=exclude,
    )


class LineIndex:
    """Converte offsets em números de linha em O(log n).

    ``text.count("\\n", 0, index)`` é O(n) por chamada; em arquivos grandes com
    muitos candidatos isso dominava o tempo da tarefa.
    """

    __slots__ = ("starts",)

    def __init__(self, text: str):
        starts = [0]
        find = text.find
        index = find("\n")
        while index != -1:
            starts.append(index + 1)
            index = find("\n", index + 1)
        self.starts = starts

    def line(self, offset: int) -> int:
        return bisect_right(self.starts, offset)


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _load_pk_map(ctx) -> dict[str, dict[str, set[str]]]:
    """PKs por banco (chave lógica) e tabela (minúsculas)."""
    catalogs = db_store.load_catalogs(ctx)
    pk_by_db: dict[str, dict[str, set[str]]] = {}
    for key, catalog in catalogs.items():
        pk_map: dict[str, set[str]] = {}
        for table in catalog.get("tables") or []:
            pks = {
                col["name"]
                for col in table.get("columns") or []
                if col.get("key") == "PRI"
            }
            for index in table.get("indexes") or []:
                if index.get("name") == "PRIMARY":
                    pks.update(index.get("columns") or [])
            pk_map[str(table["name"]).lower()] = pks
        pk_by_db[str(key).lower()] = pk_map
    return pk_by_db


def _lookup_pk(
    pk_map: dict[str, dict[str, set[str]]], database: str, table: str
) -> set[str]:
    if not pk_map:
        return set()
    key = str(database or "").lower()
    table_key = str(table or "").lower()
    db_map = pk_map.get(key)
    if db_map is not None:
        return db_map.get(table_key, set())
    if len(pk_map) == 1:
        only = next(iter(pk_map.values()))
        return only.get(table_key, set())
    return set()


# ---------------------------------------------------------------------------
# Extração de candidatos a SQL (literais, heredocs e concatenações)
# ---------------------------------------------------------------------------
def _constant_strings(text: str) -> dict[str, str]:
    """Propaga atribuições simples ($var = 'literal';) sem ambiguidade."""
    values: dict[str, str | None] = {}
    for match in ASSIGN_RE.finditer(text):
        name, _quote, body = match.group(1), match.group(2), match.group(3)
        if "$" in body:
            continue
        if name in values and values[name] != body:
            values[name] = None
        else:
            values.setdefault(name, body)

    # Propriedades de classe: só valem com um único literal não vazio; qualquer
    # outra atribuição (ex.: ``$this->db = $_SESSION[...]``) torna ambígua.
    for match in PROP_ASSIGN_RE.finditer(text):
        name = "this->" + match.group(1)
        literal = PROP_LITERAL_RE.match(match.group(2).strip())
        body = literal.group(2) if literal else None
        if not body or "$" in body:
            values[name] = None
        elif name in values and values[name] != body:
            values[name] = None
        else:
            values.setdefault(name, body)
    return {name: value for name, value in values.items() if value is not None}


def _expand_vars(sql: str, constants: dict[str, str]) -> str:
    if not constants:
        return sql

    def replace(match):
        name = match.group(1)
        return constants.get(name, match.group(0))

    sql = re.sub(rf"\{{\$({_PHP_VAR})\}}", replace, sql)
    return re.sub(rf"\$({_PHP_VAR})", replace, sql)


def _part_value(part: str, constants: dict[str, str]) -> str:
    if part.startswith("{"):
        name = part[2:-1]
        return constants.get(name, part)
    if part.startswith("$"):
        return constants.get(part[1:], part)
    return part[1:-1]


def _overlaps(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < other_end and end > other_start for other_start, other_end in spans)


def _iter_sql(text: str, index: LineIndex | None = None):
    """Devolve (linha, sql) dos candidatos, sem duplicar literais consumidos."""
    index = index or LineIndex(text)
    constants = _constant_strings(text)
    consumed: list[tuple[int, int]] = []
    candidates: list[tuple[int, str]] = []

    for match in HEREDOC_RE.finditer(text):
        consumed.append(match.span())
        sql = _expand_vars(match.group(3), constants)
        if SQL_KEYWORDS.search(sql):
            candidates.append((index.line(match.start()), sql))

    for match in CONCAT_RE.finditer(text):
        if _overlaps(match.span(), consumed):
            continue
        parts = PART_RE.findall(match.group(0))
        if not any(part[0] in "'\"" for part in parts):
            # Só variáveis (ex.: "{$a}.{$b}" dentro de uma string): não é SQL e não
            # deve bloquear a string que a contém.
            continue
        consumed.append(match.span())
        sql = "".join(_part_value(part, constants) for part in parts)
        if SQL_KEYWORDS.search(sql):
            candidates.append((index.line(match.start()), sql))

    # Os spans já consumidos são mesclados uma única vez: a checagem por
    # literal de string passa a ser um ponteiro linear (antes era O(n²)).
    blocked = _merge_spans(consumed)
    pointer = 0
    for match in STRING_RE.finditer(text):
        start, end = match.span()
        while pointer < len(blocked) and blocked[pointer][1] <= start:
            pointer += 1
        if pointer < len(blocked) and blocked[pointer][0] < end:
            continue

        sql = _expand_vars(match.group(2), constants)
        if SQL_KEYWORDS.search(sql):
            candidates.append((index.line(start), sql))

    return sorted(candidates, key=lambda item: item[0])


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _mask_python_comments(text: str) -> str:
    """Troca comentários ``#`` por espaços, preservando linhas (fora de strings).

    Usado apenas no fallback de arquivos que não compilam: sem isso um apóstrofo
    em ``# don't`` abre uma "string" pelo casamento textual de aspas.
    """
    out: list[str] = []
    index = 0
    length = len(text)
    quote = ""
    while index < length:
        char = text[index]
        if quote:
            if text.startswith(quote, index):
                out.append(quote)
                index += len(quote)
                quote = ""
            elif char == "\\" and index + 1 < length:
                out.append(text[index : index + 2])
                index += 2
            else:
                out.append(char)
                index += 1
        elif char in "'\"":
            quote = char * 3 if text.startswith(char * 3, index) else char
            out.append(quote)
            index += len(quote)
        elif char == "#":
            while index < length and text[index] != "\n":
                out.append(" ")
                index += 1
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _python_string_text(node) -> str | None:
    """Reconstrói o texto de uma expressão de string Python.

    Cobre literal, f-string (cada valor interpolado vira ``{}``), concatenação
    (``+``), formatação ``%`` e ``str.format``. Devolve ``None`` quando a
    expressão não é (só) texto.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                parts.append("{}")
        return "".join(parts)
    if isinstance(node, ast.BinOp):
        left = _python_string_text(node.left)
        if isinstance(node.op, ast.Mod):
            return left
        if isinstance(node.op, ast.Add):
            right = _python_string_text(node.right)
            if left is not None or right is not None:
                return (left or "") + (right or "")
        return None
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "format":
            return _python_string_text(func.value)
    return None


def _python_looks_like_sql(text: str) -> bool:
    """Exige palavra-chave **e** cláusula para evitar texto comum virar tabela."""
    return bool(SQL_KEYWORDS.search(text) and SQL_CLAUSE.search(text))


def _iter_sql_python(text: str):
    """Candidatos a SQL em um arquivo Python, a partir do AST.

    O casamento textual de aspas de ``_iter_sql`` confunde a léxica do Python:
    um apóstrofo em ``# don't``/docstring abre uma "string" que atravessa linhas
    e engole instruções como ``from datetime import datetime`` — que a
    heurística então lê como ``FROM datetime`` (tabela). O AST respeita
    comentários, strings triplas, prefixos (``r``/``b``/``f``) e concatenação
    implícita. Arquivos que não compilam caem no extrator textual com os
    comentários mascarados.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        candidates = _iter_sql(_mask_python_comments(text))
        return [(line, sql) for line, sql in candidates if _python_looks_like_sql(sql)]

    found: list[tuple[int, str]] = []

    def walk(node) -> None:
        sql = _python_string_text(node)
        if sql is not None and SQL_KEYWORDS.search(sql):
            # Consumido como string: não desce nos filhos para não duplicar
            # partes da concatenação/f-string.
            found.append((getattr(node, "lineno", 1), sql))
            return
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(tree)
    return sorted(
        ((line, sql) for line, sql in found if _python_looks_like_sql(sql)),
        key=lambda item: item[0],
    )


# ---------------------------------------------------------------------------
# Análise do SQL
# ---------------------------------------------------------------------------
def _valid_table(name: str) -> bool:
    return bool(name) and not name.startswith("$") and "{" not in name and "}" not in name


def _target_table(stmt):
    target = stmt.this
    if isinstance(target, exp.Schema):
        target = target.this
    return target if isinstance(target, exp.Table) else None


def _write_entries(stmt, kind: str) -> set[tuple[str, str, str, str]]:
    """Alvo recebe write; demais tabelas (JOINs, USING, subqueries) recebem read.

    Cada entrada é ``(tabela, operação, tipo, schema)``; ``schema`` vem vazio quando
    a tabela não é qualificada.
    """
    target = _target_table(stmt)
    tables = list(stmt.find_all(exp.Table))
    entries: set[tuple[str, str, str, str]] = set()

    if target is None:
        for table in tables:
            entries.add((table.name, "read", kind, table.db))
        return entries

    target_name = target.name
    alias_matches = [
        table
        for table in tables
        if table.name != target_name and table.alias_or_name == target_name
    ]

    for table in tables:
        if table is not target and table.name == table.alias_or_name and any(
            other is not table
            and other.name != table.name
            and other.alias_or_name == table.name
            for other in tables
        ):
            # Referência ao alias em DELETE/UPDATE multi-tabela (ex.: "DELETE a FROM tb_a a").
            continue
        if table is target:
            entries.add((table.name, "write", kind, table.db))
        elif alias_matches:
            # DELETE/UPDATE multi-tabela apontando para um alias.
            if table in alias_matches:
                entries.add((table.name, "write", kind, table.db))
            elif not (table.name == target_name and table.alias_or_name == target_name):
                entries.add((table.name, "read", kind, table.db))
        else:
            entries.add((table.name, "read", kind, table.db))

    if not alias_matches:
        entries.add((target_name, "write", kind, target.db))
    return entries


# ``REPLACE`` do MySQL não é modelado pelo sqlglot: ele loga um warning
# ("contains unsupported syntax. Falling back to parsing as a 'Command'.") e devolve
# ``exp.Command``. Normalizamos para ``INSERT INTO`` antes do parse — o alvo continua
# sendo write — e devolvemos o tipo original no vínculo. O modificador opcional
# (``LOW_PRIORITY``/``DELAYED``) é descartado porque o ``INSERT`` do sqlglot não o aceita.
_REPLACE_PREFIX_RE = re.compile(
    r"(?is)^(\s*(?:(?:--[^\n]*\n|#[^\n]*\n|/\*.*?\*/)\s*)*)"
    r"REPLACE\s+(?:(?:LOW_PRIORITY|DELAYED)\s+)?(?:INTO\s+)?"
)

# Alvo do ``REPLACE`` (``REPLACE INTO t``, ``REPLACE t SET ...``), com schema e
# backticks opcionais. Usado pela heurística quando não há AST.
_REPLACE_TARGET_RE = re.compile(
    r"(?is)^\s*(?:(?:--[^\n]*\n|#[^\n]*\n|/\*.*?\*/)\s*)*"
    r"REPLACE\s+(?:(?:LOW_PRIORITY|DELAYED)\s+)?(?:INTO\s+)?"
    r"(?:`?([A-Za-z_]\w*)`?\s*\.\s*)?`?([A-Za-z_]\w*)`?"
)

# Palavra-chave que abre a instrução. A heurística usa isto antes de procurar
# palavras-chave no texto inteiro, para um valor como ``'update'`` não trocar o tipo.
_LEADING_KEYWORD_RE = re.compile(
    r"(?is)^\s*(?:(?:--[^\n]*\n|#[^\n]*\n|/\*.*?\*/)\s*)*"
    r"(SELECT|INSERT|UPDATE|DELETE|REPLACE|WITH|CALL)\b"
)


def _split_sql(sql: str) -> list[str]:
    """Divide instruções por ``;`` fora de strings e comentários.

    O sqlglot parseia o literal inteiro, mas a heurística precisa do recorte de cada
    instrução para não herdar o tipo (``SELECT``/``UPDATE``/...) de outra. Respeita
    aspas escapadas (``\\'``), aspas dobradas (``''``), backticks e os comentários
    ``--``, ``#`` e ``/* */``.
    """
    chunks: list[str] = []
    start = index = 0
    length = len(sql)
    quote = ""

    while index < length:
        char = sql[index]
        if quote:
            if char == "\\" and quote in "'\"":
                index += 2
                continue
            if char == quote:
                if index + 1 < length and sql[index + 1] == quote:
                    index += 2
                    continue
                quote = ""
            index += 1
            continue
        if char in "'\"`":
            quote = char
            index += 1
            continue
        if char == "-" and sql.startswith("--", index):
            end = sql.find("\n", index)
            index = length if end == -1 else end + 1
            continue
        if char == "#":
            end = sql.find("\n", index)
            index = length if end == -1 else end + 1
            continue
        if char == "/" and sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue
        if char == ";":
            chunks.append(sql[start:index])
            start = index + 1
        index += 1

    chunks.append(sql[start:])
    return [chunk for chunk in chunks if chunk.strip()]


def _prepare_statement(sql: str) -> tuple[str, str | None]:
    """Normaliza ``REPLACE`` para ``INSERT INTO`` e devolve o tipo original."""
    match = _REPLACE_PREFIX_RE.match(sql)
    if match is None:
        return sql, None
    return f"{match.group(1)}INSERT INTO {sql[match.end():]}", "REPLACE"


def _analyze_heuristic(sql: str) -> set[tuple[str, str, str, str]]:
    upper = sql.upper()
    leading = _LEADING_KEYWORD_RE.match(sql)
    keyword = leading.group(1).upper() if leading else ""
    if keyword in ("SELECT", "INSERT", "UPDATE", "DELETE", "REPLACE"):
        kind = keyword
    elif "DELETE" in upper:
        kind = "DELETE"
    elif "UPDATE" in upper:
        kind = "UPDATE"
    elif "REPLACE" in upper:
        kind = "REPLACE"
    elif "INSERT" in upper:
        kind = "INSERT"
    else:
        kind = "SELECT"

    entries: set[tuple[str, str, str, str]] = set()
    for match in _TABLE_REF_RE.finditer(sql):
        keyword = match.group(1).upper()
        schema, table = match.group(2) or "", match.group(3)
        if keyword == "FROM" and re.match(r"\s+import\b", sql[match.end() :], re.I):
            # ``from datetime import datetime`` (Python, Ruby etc.) não é SQL.
            continue
        if keyword in ("INTO", "UPDATE"):
            operation = "write"
        elif keyword == "FROM" and kind == "DELETE":
            operation = "write"
        else:
            operation = "read"
        entries.add((table, operation, kind, schema))

    if kind == "REPLACE":
        # ``REPLACE`` sem ``INTO`` (``REPLACE tb SET ...``) não é visto por
        # ``_TABLE_REF_RE``: o alvo vem logo depois da palavra-chave.
        target = _REPLACE_TARGET_RE.match(sql)
        if target is not None:
            entries.add((target.group(2), "write", kind, target.group(1) or ""))
    return entries


def _mask_schema_refs(sql: str) -> tuple[str, dict[str, str]]:
    """Troca o schema interpolado por um identificador sentinela.

    Devolve o SQL mascarado e o mapa ``sentinela -> expressão PHP`` (sem chaves).
    """
    refs: dict[str, str] = {}

    def replace(match):
        expression = match.group(3)
        if expression.startswith("{"):
            expression = expression[1:-1]
        expression = expression.strip()
        sentinel = "__php_" + re.sub(r"\W+", "_", expression).strip("_") + "__"
        refs[sentinel] = expression
        return f"{match.group(1)}{match.group(2)}{sentinel}."

    return _SCHEMA_PREFIX_RE.sub(replace, sql), refs


def _unmask_schema(entries, refs: dict[str, str]) -> list[tuple[str, str, str, str]]:
    return sorted((table, op, kind, refs.get(schema, schema)) for table, op, kind, schema in entries)


@lru_cache(maxsize=1024)
def _parse_cached(sql: str, dialect: str):
    """Parse do sqlglot memoizado: o mesmo SQL costuma se repetir no legado."""
    if len(sql) > MAX_SQL_CHARS:
        return None
    try:
        return tuple(sqlglot.parse(sql, read=dialect))
    except Exception:  # noqa: BLE001
        return None


def _analyze_sql(
    sql: str, dialect: str = "mysql"
) -> tuple[list[tuple[str, str, str, str]], str, list | None]:
    """Devolve (entradas, confiança, statements), com confiança parsed | heuristic.

    Cada entrada é ``(tabela, operação, tipo, schema)``. O schema é o nome literal
    (``db.tabela``), a expressão PHP que começa com ``$`` (``{$this->db}.tabela``
    → ``$this->db``) ou vazio quando a tabela não é qualificada.

    As instruções são recortadas por ``;`` (fora de strings/comentários) para que cada
    uma tenha o seu próprio ``statement_kind``. ``REPLACE`` é normalizado para
    ``INSERT`` antes do parse: o sqlglot não o modela e cairia em ``exp.Command``
    com warning, tratando o alvo como leitura.
    """
    sql, refs = _mask_schema_refs(sql)

    entries: set[tuple[str, str, str, str]] = set()
    statements: list = []
    confidence = "parsed"

    for chunk in _split_sql(sql):
        prepared, replace_kind = _prepare_statement(chunk)
        parsed = _parse_cached(prepared, dialect)
        if not parsed:
            found = _analyze_heuristic(chunk)
            entries |= found
            if found:
                confidence = "heuristic"
            continue

        for stmt in parsed:
            if stmt is None:
                continue
            statements.append(stmt)

            if isinstance(stmt, exp.Command):
                # sqlglot não modela tudo; a heurística lê só esta instrução.
                entries |= _analyze_heuristic(chunk)
                confidence = "heuristic"
            elif isinstance(stmt, exp.Select):
                for table in stmt.find_all(exp.Table):
                    entries.add((table.name, "read", "SELECT", table.db))
            elif isinstance(stmt, exp.Insert):
                entries |= _write_entries(stmt, replace_kind or "INSERT")
            elif isinstance(stmt, exp.Update):
                entries |= _write_entries(stmt, "UPDATE")
            elif isinstance(stmt, exp.Delete):
                entries |= _write_entries(stmt, "DELETE")
            else:
                for table in stmt.find_all(exp.Table):
                    entries.add((table.name, "read", "OTHER", table.db))

    if not entries:
        entries |= _analyze_heuristic(sql)
        if entries:
            confidence = "heuristic"

    return _unmask_schema(entries, refs), confidence, (statements or None)


def python_tables(text: str, dialect: str = "mysql") -> list[str]:
    """Tabelas citadas em SQL de um arquivo Python (mesma extração do db:links).

    O ``code:skeleton`` usa isto no lugar do regex sobre o texto bruto, que lia
    ``from pacote.modulo import`` como ``FROM pacote.modulo``.
    """
    if not SQL_KEYWORDS.search(text):
        return []
    found: set[str] = set()
    for _line, sql in _iter_sql_python(text):
        entries, _confidence, _statements = _analyze_sql(sql, dialect)
        found.update(table for table, *_rest in entries if _valid_table(table))
    return sorted(found)


# ---------------------------------------------------------------------------
# FKs inferidas
# ---------------------------------------------------------------------------
def _is_fk_like(name: str) -> bool:
    return name.endswith("_id") or (name.startswith("id_") and name != "id")


def _suffix(name: str) -> str:
    if name.startswith("id_"):
        return name[3:]
    if name.endswith("_id"):
        return name[:-3]
    return ""


def _infer_fks(
    statements,
    pk_map: dict[str, dict[str, set[str]]],
    db_resolver=None,
) -> list[dict]:
    if not statements:
        return []

    db_resolver = db_resolver or (lambda _schema: "")

    def table_database(table) -> str:
        if not getattr(table, "db", ""):
            return db_resolver(None)
        if isinstance(table.db, str):
            return db_resolver(table.db)
        node = table.args.get("db")
        name = getattr(node, "name", None) or getattr(node, "this", None)
        return db_resolver(str(name) if name else None)

    suggestions = []
    for stmt in statements:
        if stmt is None:
            continue

        alias_map = {
            table.alias_or_name: (table.name, table_database(table))
            for table in stmt.find_all(exp.Table)
        }

        for eq in stmt.find_all(exp.EQ):
            left, right = eq.this, eq.expression
            if not (isinstance(left, exp.Column) and isinstance(right, exp.Column)):
                continue

            left_ref = alias_map.get(left.table)
            right_ref = alias_map.get(right.table)
            if not left_ref or not right_ref:
                continue
            left_table, left_db = left_ref
            right_table, right_db = right_ref
            if left_table == right_table and left_db == right_db:
                continue

            left_pk = left.name in _lookup_pk(pk_map, left_db, left_table)
            right_pk = right.name in _lookup_pk(pk_map, right_db, right_table)

            if left_pk and not right_pk:
                suggestions.append(
                    _fk(right_table, right.name, left_table, left.name, right_db, left_db)
                )
            elif right_pk and not left_pk:
                suggestions.append(
                    _fk(left_table, left.name, right_table, right.name, left_db, right_db)
                )
            elif _is_fk_like(left.name) and not _is_fk_like(right.name):
                suggestions.append(
                    _fk(left_table, left.name, right_table, right.name, left_db, right_db)
                )
            elif _is_fk_like(right.name) and not _is_fk_like(left.name):
                suggestions.append(
                    _fk(right_table, right.name, left_table, left.name, right_db, left_db)
                )
            elif _is_fk_like(left.name) and _is_fk_like(right.name):
                left_suffix = _suffix(left.name)
                right_suffix = _suffix(right.name)
                if left_suffix and left_suffix in left_table.lower():
                    suggestions.append(
                        _fk(
                            right_table,
                            right.name,
                            left_table,
                            left.name,
                            right_db,
                            left_db,
                        )
                    )
                elif right_suffix and right_suffix in right_table.lower():
                    suggestions.append(
                        _fk(
                            left_table,
                            left.name,
                            right_table,
                            right.name,
                            left_db,
                            right_db,
                        )
                    )

    return suggestions


def _fk(
    table: str,
    column: str,
    ref_table: str,
    ref_column: str,
    database: str = "",
    ref_database: str = "",
) -> dict:
    item = {
        "table": table,
        "columns": [column],
        "ref_table": ref_table,
        "ref_columns": [ref_column],
        "origin": "inferred",
    }
    if database:
        item["database"] = database
    if ref_database:
        item["ref_database"] = ref_database
    return item


# ---------------------------------------------------------------------------
# Símbolos (função/método) via esqueleto do código
# ---------------------------------------------------------------------------
def _load_symbols(ctx, repo: str) -> dict[str, list[tuple[int, int, str]]]:
    """Intervalos de linha por arquivo, lidos de ``skeleton/project.json``.

    O ``code:skeleton`` roda antes do ``db:links`` no ``prepare``. Sem o
    esqueleto o campo ``symbol`` fica vazio — os vínculos código ↔ tabela em si
    não dependem dele.
    """
    path = os.path.join(workspace(ctx), "knowledge", "skeleton", "project.json")
    if not os.path.isfile(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}

    ranges: dict[str, list[tuple[int, int, str]]] = {}
    for relative_path, entry in (data.get("files_index") or {}).items():
        for symbol in entry.get("symbols") or []:
            try:
                start = int(symbol.get("line"))
                end = int(symbol.get("end") or start)
            except (TypeError, ValueError):
                continue
            label = str(symbol.get("name") or "")
            if not label:
                continue
            key = str(relative_path).replace("\\", "/")
            ranges.setdefault(key, []).append((start, end, label))

    for items in ranges.values():
        items.sort(key=lambda item: item[0])

    return ranges


def _resolve_symbol(
    ranges: dict[str, list[tuple[int, int, str]]], rel: str, line: int
) -> str | None:
    # Os intervalos estão ordenados por início: percorrendo de trás para frente,
    # o primeiro que contém a linha é o símbolo mais interno (o mais específico).
    for start, end, label in reversed(ranges.get(rel, ())):
        if start > line:
            continue
        if line <= end:
            return label
    return None


# ---------------------------------------------------------------------------
# Markdown dos vínculos (visões tables/*.md)
# ---------------------------------------------------------------------------
def _flat(text: str | None, limit: int = 160) -> str:
    flat = " ".join((text or "").split())
    if len(flat) > limit:
        flat = flat[:limit].rstrip() + "..."
    return flat.replace("`", "'")


def _link_bullet(link: dict) -> str:
    symbol = f" em `{link['symbol']}`" if link.get("symbol") else ""
    schema = link.get("schema") or link.get("schema_ref")
    schema_text = f" [schema: `{schema}`]" if schema else ""
    database = link.get("database")
    database_text = f" [banco: `{database}`]" if database else ""
    snippet = _flat(link.get("snippet"))
    suffix = f" — {snippet}" if snippet else ""
    return (
        f"- `{link['file']}:{link['line']}` — **{link['statement_kind']}** "
        f"({link['operation']}){symbol}{database_text}{schema_text}{suffix}"
    )


def _table_key(item: dict, ref: bool = False) -> tuple[str, str]:
    if ref:
        database = item.get("ref_database") or item.get("database") or ""
        table = item.get("ref_table") or ""
    else:
        database = item.get("database") or ""
        table = item.get("table") or ""
    return str(database), str(table)


def _links_markdown(links: list[dict]) -> str:
    parts = ["# Vínculos código↔tabela", ""]
    if not links:
        parts.append("Nenhum vínculo encontrado.")
        return "\n".join(parts) + "\n"

    by_table: dict[tuple[str, str], list[dict]] = {}
    for link in links:
        by_table.setdefault(_table_key(link), []).append(link)

    for database, table in sorted(by_table):
        label = qualified_name(database, table)
        parts.append(f"## Tabela: {label}")
        parts.append("")
        for link in sorted(
            by_table[(database, table)],
            key=lambda item: (item["operation"] != "write", item["file"], item["line"]),
        ):
            parts.append(_link_bullet(link))
        parts.append("")

    return "\n".join(parts)


def _table_markdown(table: str, table_links: list[dict], table_fks: list[dict]) -> str:
    writes = [link for link in table_links if link["operation"] == "write"]
    reads = [link for link in table_links if link["operation"] != "write"]

    parts = [f"# Vínculos: {table}", ""]
    parts.append(
        f"- **Escritas:** {len(writes)} · **Leituras:** {len(reads)} · "
        f"**FKs inferidas:** {len(table_fks)}"
    )
    parts.append("")

    for title, group in (("Escritas (write)", writes), ("Leituras (read)", reads)):
        if not group:
            continue
        parts.append(f"## {title}")
        parts.append("")
        for link in sorted(group, key=lambda item: (item["file"], item["line"])):
            parts.append(_link_bullet(link))
        parts.append("")

    if table_fks:
        parts.append("## Relações inferidas")
        parts.append("")
        for fk in sorted(
            table_fks, key=lambda item: (_table_key(item, True), item["columns"])
        ):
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


def _fk_markdown(fks: list[dict]) -> str:
    parts = ["# FKs inferidas", ""]
    if not fks:
        parts.append("Nenhuma FK inferida.")
        return "\n".join(parts) + "\n"

    parts.append(
        "Relações sugeridas a partir de JOINs e convenções de nome "
        "(não declaradas no schema)."
    )
    parts.append("")
    for fk in sorted(
        fks,
        key=lambda item: (
            _table_key(item),
            _table_key(item, True),
            item["columns"],
        ),
    ):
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


def _includes_markdown(includes: list[dict]) -> str:
    parts = ["# Includes e requires (PHP)", ""]
    if not includes:
        parts.append("Nenhum include/require encontrado.")
        return "\n".join(parts) + "\n"

    by_file: dict[str, list[dict]] = {}
    for include in includes:
        by_file.setdefault(include["file"], []).append(include)

    for filename in sorted(by_file):
        parts.append(f"## {filename}")
        parts.append("")
        for include in sorted(by_file[filename], key=lambda item: item["line"]):
            parts.append(
                f"- `{include['file']}:{include['line']}` — {include['type']} → "
                f"`{include['target']}`"
            )
        parts.append("")

    return "\n".join(parts)


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)


def _extract_includes(text: str, rel: str, index_lines: LineIndex, profile, extension: str):
    """``include``/``require`` (PHP) ou imports da linguagem do perfil."""
    if extension == ".php":
        items = []
        for match in INCLUDE_RE.finditer(text):
            expression = match.group(2).strip()
            quoted = re.search(r"""['"]([^'"]+)['"]""", expression)
            items.append(
                {
                    "file": rel,
                    "line": index_lines.line(match.start()),
                    "type": match.group(1).lower(),
                    "target": quoted.group(1) if quoted else expression,
                }
            )
        return items

    language = profile.languages.get(extension)
    pattern = profile.import_patterns.get(language or "")
    if not pattern:
        return []

    items = []
    for match in re.finditer(pattern, text, re.MULTILINE):
        line_text = match.group(0).strip()
        keyword = re.match(r"^\s*#?\s*(\w+)", line_text)
        rest = re.sub(r"^\s*#?\s*\w+\s*", "", line_text)
        quoted = re.search(r"""['"]([^'"]+)['"]""", rest)
        angle = re.search(r"<([^>]+)>", rest)
        if quoted:
            target = quoted.group(1)
        elif angle:
            target = angle.group(1)
        elif rest.strip():
            target = rest.strip().rstrip(";").strip().split()[0]
        else:
            target = line_text[:200]
        items.append(
            {
                "file": rel,
                "line": index_lines.line(match.start()),
                "type": keyword.group(1).lower() if keyword else "import",
                "target": target,
            }
        )
    return items


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------
def handle(ctx, params):
    try:
        profile = resolve_profile(ctx.config)
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)

    root = legacy_repo(ctx)
    if not os.path.isdir(root):
        return TaskResult(False, f"repositório não encontrado: {root}", exit_code=2)

    config = getattr(ctx, "config", None) or {}
    multi = db_store.is_multi(config)
    default_entry = db_store.spec(ctx) if multi else None
    default_key = default_entry["key"] if default_entry else ""

    def db_resolver(schema):
        if not multi:
            return ""
        if not schema:
            return default_key
        if str(schema).startswith("__php_"):
            # schema_ref dinâmico mascarado: não atribui a banco nenhum.
            return ""
        entry = database_for_schema(config, schema)
        return entry["key"] if entry else str(schema)

    only_file = params.get("file")
    raw_only_table = params.get("table")
    hint_db, only_table = (
        split_table_ref(raw_only_table) if raw_only_table else (None, None)
    )
    param_db = params.get("database")
    if hint_db and param_db and str(hint_db).lower() != str(param_db).lower():
        return TaskResult(
            False,
            f"banco divergente: tabela '{raw_only_table}' e --database {param_db}",
            exit_code=2,
        )
    only_database = param_db or hint_db
    try:
        only_entry = resolve_database(config, only_database) if only_database else None
    except ValueError as exc:
        return TaskResult(False, str(exc), exit_code=2)
    only_db_key = only_entry["key"] if only_entry and multi else ""

    def link_db_matches(item: dict) -> bool:
        if not only_db_key:
            return True
        value = item.get("database")
        return bool(value) and str(value).lower() == str(only_db_key).lower()

    max_file_mb = as_int(params.get("max_file_mb"), 0)
    max_bytes = max_file_mb * 1024 * 1024

    pk_map = _load_pk_map(ctx)
    symbols = _load_symbols(ctx, root)

    skipped: dict = {}
    files = list(
        _iter_files(
            root,
            skipped,
            max_bytes=max_bytes,
            extensions=profile.sql_extensions,
            exclude=config_excludes(ctx.config),
        )
    )
    if only_file:
        wanted = str(only_file).replace("\\", "/")
        files = [path for path in files if os.path.relpath(path, root).replace("\\", "/") == wanted]

    progress = for_context(ctx, "db:links", total=len(files))
    progress.start(f"{len(files)} arquivo(s) para analisar em {root}")

    links = []
    includes = []
    fk_suggestions: dict[tuple, dict] = {}
    bytes_read = 0

    for index, path in enumerate(files, 1):
        rel = os.path.relpath(path, root).replace("\\", "/")
        extension = os.path.splitext(path)[1].lower()

        text = read_text(path, profile.encoding)
        bytes_read += len(text)
        progress.bytes_read = bytes_read
        index_lines = LineIndex(text)

        includes.extend(
            _extract_includes(
                text,
                rel,
                index_lines,
                profile,
                extension,
            )
        )

        if SQL_KEYWORDS.search(text):
            is_python = extension == ".py" or profile.languages.get(extension) == "python"
            candidates = (
                _iter_sql_python(text)
                if is_python
                else _iter_sql(text, index_lines)
            )
            for line, sql in candidates:
                entries, confidence, statements = _analyze_sql(sql, profile.db_dialect)
                symbol = _resolve_symbol(symbols, rel, line)

                for table, operation, kind, schema in entries:
                    if not _valid_table(table):
                        continue
                    if only_table and table != only_table:
                        continue
                    link = {
                        "file": rel,
                        "line": line,
                        "symbol": symbol,
                        "table": table,
                        "operation": operation,
                        "statement_kind": kind,
                        "confidence": confidence,
                        "snippet": sql.strip()[:200],
                    }
                    link_db = ""
                    if multi and not (schema and schema.startswith("$")):
                        link_db = db_resolver(schema) if schema else default_key
                    if schema and schema.startswith("$"):
                        link["schema_ref"] = schema
                    elif schema:
                        link["schema"] = schema
                        if link_db:
                            link["database"] = link_db
                    elif link_db:
                        link["database"] = link_db
                    if not link_db_matches(link):
                        continue
                    links.append(link)

                for suggestion in _infer_fks(statements, pk_map, db_resolver):
                    if not _valid_table(suggestion["table"]):
                        continue
                    if only_table and suggestion["table"] != only_table:
                        continue
                    if only_db_key:
                        suggestion_db = suggestion.get("database") or default_key
                        if str(suggestion_db).lower() != str(only_db_key).lower():
                            continue
                    key = (
                        suggestion.get("database", ""),
                        suggestion["table"],
                        tuple(suggestion["columns"]),
                        suggestion.get("ref_database", ""),
                        suggestion["ref_table"],
                        tuple(suggestion["ref_columns"]),
                    )
                    entry = fk_suggestions.setdefault(
                        key,
                        {
                            "table": suggestion["table"],
                            "columns": suggestion["columns"],
                            "ref_table": suggestion["ref_table"],
                            "ref_columns": suggestion["ref_columns"],
                            "origin": "inferred",
                            "evidence": [],
                            **(
                                {"database": suggestion["database"]}
                                if suggestion.get("database")
                                else {}
                            ),
                            **(
                                {"ref_database": suggestion["ref_database"]}
                                if suggestion.get("ref_database")
                                else {}
                            ),
                        },
                    )
                    evidence = f"{rel}:{line}"
                    if evidence not in entry["evidence"]:
                        entry["evidence"].append(evidence)

        progress.update(index, len(files), note=f"{len(links)} vínculo(s)")

    fks = sorted(
        fk_suggestions.values(),
        key=lambda item: (
            item.get("database", ""),
            item["table"],
            item["columns"],
            item.get("ref_database", ""),
            item["ref_table"],
        ),
    )

    out_dir = os.path.join(workspace(ctx), "knowledge", "links")
    write_json(os.path.join(out_dir, "code-db-links.json"), links)
    write_json(os.path.join(out_dir, "includes.json"), includes)
    write_json(os.path.join(out_dir, "fk-inferred.json"), fks)

    try:
        from .. import manifest as manifest_mod

        manifest_mod.update(
            ctx,
            "knowledge/links/code-db-links.json",
            os.path.join(out_dir, "code-db-links.json"),
            tables=len({link["table"] for link in links}),
            ops=len(links),
            fks=len(fks),
        )
    except Exception:  # noqa: BLE001 - manifesto é complementar
        pass

    write_text(os.path.join(out_dir, "code-db-links.md"), _links_markdown(links))
    write_text(os.path.join(out_dir, "fk-inferred.md"), _fk_markdown(fks))
    write_text(os.path.join(out_dir, "includes.md"), _includes_markdown(includes))

    tables_dir = os.path.join(out_dir, "tables")
    if os.path.isdir(tables_dir):
        shutil.rmtree(tables_dir)
    os.makedirs(tables_dir, exist_ok=True)

    # Uma única passada agrupa os vínculos por (banco, tabela).
    links_by_table: dict[tuple[str, str], list[dict]] = {}
    for link in links:
        links_by_table.setdefault(_table_key(link), []).append(link)

    fks_by_table: dict[tuple[str, str], list[dict]] = {}
    for fk in fks:
        own_key = _table_key(fk)
        fks_by_table.setdefault(own_key, []).append(fk)
        ref_key = _table_key(fk, True)
        if ref_key != own_key:
            fks_by_table.setdefault(ref_key, []).append(fk)

    for database, table in sorted(links_by_table):
        label = qualified_name(database, table) if database else table
        if multi:
            target_dir = os.path.join(tables_dir, _safe_filename(database or "_sem_banco"))
            os.makedirs(target_dir, exist_ok=True)
            target = os.path.join(target_dir, f"{_safe_filename(table)}.md")
            fks_for_table = fks_by_table.get((database, table), [])
        else:
            target = os.path.join(tables_dir, f"{_safe_filename(table)}.md")
            fks_for_table = fks_by_table.get((database, table), [])
        write_text(
            target,
            _table_markdown(label, links_by_table[(database, table)], fks_for_table),
        )

    elapsed = progress.elapsed()
    progress.finish(
        f"{len(links)} vínculo(s), {len(fks)} FK(s), {len(includes)} include/import"
    )

    store_note = ""
    try:
        from .. import graphdb

        store = graphdb.sync_links(ctx, links, fks, includes)
        store_note = f"store: {store['ops']} operação(ões), {store['fks']} FK(s)"
    except Exception as exc:  # noqa: BLE001 - store é complementar
        store_note = f"store: falha ({exc})"

    summary = (
        f"{len(links)} vínculo(s) código↔tabela, {len(fks)} FK(s) inferida(s), "
        f"{len(includes)} include/require/import em {len(files)} arquivo(s) "
        f"({format_duration(elapsed)})"
    )
    notes = [f"stack: {profile.name} | dialeto SQL: {profile.db_dialect}"]
    if multi:
        used = sorted(
            {link.get("database") for link in links if link.get("database")}
        )
        notes.append("bancos nos vínculos: " + ", ".join(used))
    if sqlglot is None:
        notes.append(
            "sqlglot ausente: análise heurística (instale `sqlglot` ou rode "
            "`/mapper install` para o parse completo)"
        )
    if store_note:
        notes.append(store_note)
    if skipped.get("build_artifacts"):
        notes.append(f"{skipped['build_artifacts']} bundle(s) minificado(s) ignorado(s)")
    if skipped.get("large_files"):
        notes.append(f"{skipped['large_files']} arquivo(s) acima de {max_file_mb} MB ignorado(s)")
    return TaskResult(
        True,
        summary,
        details="\n".join(notes),
        artifacts=[
            os.path.join(out_dir, "code-db-links.json"),
            os.path.join(out_dir, "includes.json"),
            os.path.join(out_dir, "fk-inferred.json"),
            tables_dir,
        ],
    )


register(
    TaskSpec(
        name="db:links",
        intent="read",
        description="Extrai SQL embutido em PHP/JS e vínculos com tabelas",
        required=[],
        optional=["file", "table", "database", "max_file_mb"],
        handler=handle,
    )
)
