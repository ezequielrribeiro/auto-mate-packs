"""Armazenamento dos catálogos de banco do mapper (single e multi-banco).

No modo de um banco os caminhos históricos são preservados:
``knowledge/db/schema-catalog.json`` e ``knowledge/db/tables/*.md``.

Com dois ou mais bancos configurados cada um ganha uma pasta pelo slug:
``knowledge/db/<slug>/schema-catalog.json`` + ``tables/*.md``; o arquivo
``knowledge/db/schema-catalog.json`` vira um índice agregado.
"""

from __future__ import annotations

import json
import os

from .core.databases import normalize_databases, resolve_database
from .core.util import ensure_dir, workspace, write_json


def db_dir(ctx) -> str:
    return os.path.join(workspace(ctx), "knowledge", "db")


def is_multi(config: dict | None) -> bool:
    return len(normalize_databases(config)) > 1


def specs(ctx) -> list[dict]:
    return normalize_databases(getattr(ctx, "config", None))


def spec(ctx, name: str | None = None) -> dict:
    return resolve_database(getattr(ctx, "config", None), name)


def paths_for(ctx, entry: dict) -> dict:
    root = db_dir(ctx)
    if is_multi(getattr(ctx, "config", None)):
        base = os.path.join(root, str(entry["slug"]))
    else:
        base = root
    return {
        "base": base,
        "catalog": os.path.join(base, "schema-catalog.json"),
        "tables": os.path.join(base, "tables"),
    }


def catalog_path(ctx, entry: dict | None = None) -> str:
    entry = entry or spec(ctx)
    return paths_for(ctx, entry)["catalog"]


def tables_dir(ctx, entry: dict | None = None) -> str:
    entry = entry or spec(ctx)
    return paths_for(ctx, entry)["tables"]


def _read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_catalog(ctx, entry: dict) -> dict | None:
    path = paths_for(ctx, entry)["catalog"]
    data = _read_json(path)
    if data is not None:
        return data
    # Workspace antigo (single) lido com config multi antes do próximo snapshot:
    # o catálogo raiz ainda pode pertencer ao banco padrão.
    if is_multi(getattr(ctx, "config", None)) and entry.get("is_default"):
        legacy = _read_json(os.path.join(db_dir(ctx), "schema-catalog.json"))
        if legacy is not None and "databases" not in legacy:
            return legacy
    return None


def load_catalogs(ctx) -> dict[str, dict]:
    """Catálogos existentes indexados pela chave lógica do banco."""
    result: dict[str, dict] = {}
    for entry in specs(ctx):
        data = load_catalog(ctx, entry)
        if data is not None:
            result[entry["key"]] = data
    return result


def write_catalog(ctx, entry: dict, catalog: dict) -> str:
    path = paths_for(ctx, entry)["catalog"]
    ensure_dir(os.path.dirname(path))
    write_json(path, catalog)
    return path


def write_index(ctx, errors: list[dict] | None = None) -> str:
    """Grava o índice agregado (usado no modo multi-banco)."""
    root = db_dir(ctx)
    ensure_dir(root)
    path = os.path.join(root, "schema-catalog.json")
    entries = []
    for entry in specs(ctx):
        catalog = load_catalog(ctx, entry)
        if catalog is None:
            continue
        item = {
            "name": entry["key"],
            "db_name": catalog.get("database") or entry.get("db_name"),
            "dialect": catalog.get("dialect") or entry.get("dialect"),
            "schema": entry.get("schema"),
            "catalog": f"{entry['slug']}/schema-catalog.json",
            "default": bool(entry.get("is_default")),
            "tables": len(catalog.get("tables") or []),
            "views": len(catalog.get("views") or []),
            "extracted_from": catalog.get("extracted_from") or {},
        }
        entries.append(item)
    data = {"schema": "mapper.db-index.v1", "databases": entries}
    if errors:
        data["errors"] = errors
    write_json(path, data)
    return path


def prune_stale(ctx) -> None:
    """Remove artefatos gerados de bancos/dirs que não existem mais.

    Só apaga diretórios que contenham um ``schema-catalog.json`` (ou a pasta
    legada ``tables`` no modo single->multi). ``dictionary/`` e arquivos
    manuais são preservados.
    """
    root = db_dir(ctx)
    if not os.path.isdir(root):
        return
    active = {str(entry["slug"]) for entry in specs(ctx)}
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if not os.path.isdir(path) or name in active or name == "dictionary":
            continue
        if os.path.isfile(os.path.join(path, "schema-catalog.json")):
            _rmtree(path)
    if is_multi(getattr(ctx, "config", None)):
        legacy_tables = os.path.join(root, "tables")
        if os.path.isdir(legacy_tables):
            _rmtree(legacy_tables)


def _rmtree(path: str) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)
