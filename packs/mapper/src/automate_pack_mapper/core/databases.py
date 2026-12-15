"""Bancos configurados no mapper (um ou vários schemas/bancos).

O formato legado continua valendo: ``legacy.db_name``, ``legacy.db_container``,
``legacy.schema_dump`` e ``legacy.db_dialect`` descrevem um único banco. Para
mapear vários bancos, ``legacy.databases`` declara entradas adicionais (ou
sobrescreve a principal) e os campos do bloco ``legacy`` servem de padrão
herdado. O ``db_name`` de uma entrada também é aceito como chave lógica quando
o usuário usa ``--database``/``--table db.tabela``.
"""

from __future__ import annotations

import re
import unicodedata

from .config import resolve_path

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(value: str) -> str:
    plain = re.sub(
        r"[^\x00-\x7f]",
        lambda m: unicodedata.normalize("NFKD", m.group(0))
        .encode("ascii", "ignore")
        .decode("ascii"),
        str(value or "").lower(),
    )
    return _SLUG_RE.sub("-", plain).strip("-") or "db"


def _resolve_dump(config: dict, value) -> str | None:
    if not value:
        return None
    return resolve_path(config, str(value))


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_databases(config: dict | None) -> list[dict]:
    """Lista normalizada de bancos/schemas configurados.

    Sempre devolve pelo menos uma entrada (sintetizada do bloco ``legacy``)
    para manter compatibilidade com instalações de banco único.
    """
    config = config or {}
    legacy = config.get("legacy") or {}
    raw = legacy.get("databases")
    raw_entries = raw if isinstance(raw, dict) else {}

    base_db_name = _clean(legacy.get("db_name"))
    base_dump = _resolve_dump(config, legacy.get("schema_dump"))
    base_container = _clean(legacy.get("db_container"))
    base_user_env = _clean(legacy.get("db_user_env"))
    base_password_env = _clean(legacy.get("db_password_env"))
    base_dialect = _clean(legacy.get("db_dialect"))
    base_schema = _clean(legacy.get("schema"))

    entries: list[dict] = []
    seen_keys: set[str] = set()

    def add_entry(key, entry, declared: bool) -> None:
        key = str(key)
        if key.lower() in seen_keys:
            return
        seen_keys.add(key.lower())
        entry = entry if isinstance(entry, dict) else {}
        db_name = _clean(entry.get("db_name")) or (key if declared else base_db_name)
        dialect = _clean(entry.get("db_dialect")) or base_dialect
        container = (
            _clean(entry.get("db_container"))
            if "db_container" in entry
            else base_container
        )
        user_env = (
            _clean(entry.get("db_user_env"))
            if "db_user_env" in entry
            else base_user_env
        )
        password_env = (
            _clean(entry.get("db_password_env"))
            if "db_password_env" in entry
            else base_password_env
        )
        schema = _clean(entry.get("schema"))
        if schema is None and "schema" not in entry:
            schema = base_schema
        if "schema_dump" in entry:
            dump = _resolve_dump(config, entry.get("schema_dump"))
        elif base_db_name and db_name and base_db_name.lower() == db_name.lower():
            dump = base_dump
        elif not declared:
            dump = base_dump
        else:
            dump = None
        entries.append(
            {
                "key": key,
                "slug": _slug(key),
                "db_name": db_name,
                "dialect": dialect,
                "container": container,
                "schema": schema,
                "dump": dump,
                "user_env": user_env,
                "password_env": password_env,
                "declared": declared,
            }
        )

    # A base legada continua sendo o banco principal quando `databases` só
    # acrescenta outros bancos e não repete a chave/banco principal.
    if raw_entries:
        if base_db_name or base_dump:
            matches = any(
                str(key).lower() == (base_db_name or "").lower()
                or (
                    isinstance(entry, dict)
                    and (
                        _clean(entry.get("db_name")) or str(key)
                    ).lower()
                    == (base_db_name or "").lower()
                )
                for key, entry in raw_entries.items()
            )
            if not matches:
                implicit_key = base_db_name or "default"
                add_entry(implicit_key, {}, declared=False)
        for key, entry in raw_entries.items():
            add_entry(key, entry, declared=True)
    else:
        add_entry(base_db_name or "default", {}, declared=False)

    # Slug único para os diretórios de artefatos.
    used_slugs: dict[str, int] = {}
    for entry in entries:
        base = entry["slug"]
        count = used_slugs.get(base, 0) + 1
        used_slugs[base] = count
        if count > 1:
            entry["slug"] = f"{base}-{count}"

    # Banco padrão: default_database -> match com legacy.db_name -> primeiro.
    default_key = None
    explicit = _clean(legacy.get("default_database"))
    if explicit:
        for entry in entries:
            if explicit.lower() in _aliases(entry):
                default_key = entry["key"]
                break
    if default_key is None and base_db_name:
        for entry in entries:
            if base_db_name.lower() in _aliases(entry):
                default_key = entry["key"]
                break
    if default_key is None:
        default_key = entries[0]["key"]

    for entry in entries:
        entry["is_default"] = entry["key"] == default_key
    return entries


def _aliases(entry: dict) -> set[str]:
    aliases = {str(entry.get("key") or "").lower()}
    for field in ("db_name", "schema"):
        value = entry.get(field)
        if value:
            aliases.add(str(value).lower())
    aliases.discard("")
    return aliases


def default_database_key(config: dict | None) -> str:
    for entry in normalize_databases(config):
        if entry.get("is_default"):
            return str(entry["key"])
    return "default"


def resolve_database(config: dict | None, name: str | None = None) -> dict:
    """Resolve uma entrada por chave lógica, ``db_name`` ou schema.

    Sem ``name`` devolve o banco padrão. Nome desconhecido gera ``ValueError``
    com a lista de bancos disponíveis.
    """
    entries = normalize_databases(config)
    if not name:
        return next((entry for entry in entries if entry.get("is_default")), entries[0])
    wanted = str(name).strip().lower()
    for entry in entries:
        if wanted in _aliases(entry):
            return entry
    available = ", ".join(entry["key"] for entry in entries)
    raise ValueError(f"banco desconhecido: {name!r} (disponíveis: {available})")


def database_for_schema(config: dict | None, schema: str | None) -> dict | None:
    """Entrada configurada que corresponde a um schema/banco literal, ou None."""
    if not schema:
        return None
    wanted = str(schema).strip().lower()
    for entry in normalize_databases(config):
        if wanted in _aliases(entry):
            return entry
    return None


def database_dialect(config: dict | None, entry: dict, profile=None) -> str:
    """Dialeto da entrada: override próprio/base -> perfil de stack."""
    if entry.get("dialect"):
        return str(entry["dialect"])
    legacy = (config or {}).get("legacy") or {}
    if legacy.get("db_dialect"):
        return str(legacy["db_dialect"])
    if profile is None:
        from ..profiles import resolve_profile

        profile = resolve_profile(config)
    return str(profile.db_dialect)


def split_table_ref(value: str | None) -> tuple[str | None, str]:
    """``db.tabela`` -> ``("db", "tabela")``; sem ponto -> ``(None, valor)``."""
    raw = str(value or "").strip().replace("`", "").replace('"', "")
    if "." not in raw:
        return None, raw
    parts = [part for part in raw.split(".") if part]
    if len(parts) < 2:
        return None, raw
    return parts[-2], parts[-1]


def qualified_name(database: str | None, table: str) -> str:
    database = str(database or "").strip()
    table = str(table or "").strip()
    if database and table:
        return f"{database}.{table}"
    return table or database
