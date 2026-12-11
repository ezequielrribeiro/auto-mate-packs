"""Configuração do pack ``/brain`` (seção ``brain`` do ``automate.json``).

A seção é opcional: sem configuração, o projeto é o slug da pasta atual e a
raiz é ``<state_dir>/workspace/brain/<slug>``. A precedência do projeto é a
mesma do ``/mapper``: ``--project`` → ``BRAIN_PROJECT`` → ``.automate.json``
mais próximo → projeto cujo ``repo_path`` contém o cwd → ``default`` → slug do
cwd.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from automate import paths
from automate.packs.config import config_path, load_config, set_section

PROJECT_ENV = "BRAIN_PROJECT"
PROJECT_MARKER = ".automate.json"
DEFAULT_PROJECT = "brain"
DEFAULT_BUDGET = 1200
DEFAULT_LAST = 1
DEFAULT_SEARCH_LIMIT = 8
DEFAULT_RECENT_COMMITS = 3
MAX_LAST = 10
STORAGES = ("local", "repo")

_TRUE = {"1", "true", "yes", "on", "y"}


class BrainConfigError(Exception):
    """Configuração ausente ou inválida (mensagem pronta para o usuário)."""


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------
def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def section(config: dict | None = None) -> dict:
    config = load_config() if config is None else config
    node = config.get("brain")
    return node if isinstance(node, dict) else {}


def config_base_dir() -> str:
    """Diretório do ``automate.json`` efetivo (base para caminhos relativos)."""
    return os.path.dirname(os.path.abspath(str(config_path())))


def projects(config: dict | None = None) -> dict:
    node = section(config).get("projects")
    return node if isinstance(node, dict) else {}


def project_node(name: str, config: dict | None = None) -> dict:
    node = projects(config).get(name)
    return node if isinstance(node, dict) else {}


# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------
def resolve(value, base: str) -> str:
    """Expande ``~`` e resolve um caminho relativo a ``base``."""
    text = str(value or "").strip()
    if not text:
        return ""
    expanded = os.path.expanduser(text)
    if os.path.isabs(expanded):
        return os.path.normpath(expanded)
    return os.path.normpath(os.path.join(base, expanded))


def _absolute(value, base: str | None = None) -> str:
    return os.path.normcase(os.path.abspath(resolve(value, base or os.getcwd())))


def _is_within(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # drives diferentes no Windows
        return False


def project_slug(name: str) -> str:
    """``Minha Locadora`` -> ``minha-locadora``."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-_")
    return slug or DEFAULT_PROJECT


# ---------------------------------------------------------------------------
# Resolução do projeto
# ---------------------------------------------------------------------------
def marker_project(start: str | None = None) -> str | None:
    """Projeto declarado no ``.automate.json`` mais próximo (cwd → raiz)."""
    try:
        current = _absolute(start or os.getcwd())
        if os.path.isfile(current):
            current = os.path.dirname(current)
    except OSError:
        return None
    while True:
        data = _read_json(os.path.join(current, PROJECT_MARKER))
        name = str(data.get("project") or "").strip()
        if name:
            return name
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def cwd_project(
    declared: dict, base: str | None = None, start: str | None = None
) -> str | None:
    """Projeto cujo ``repo_path`` contém o cwd (o mais específico vence)."""
    try:
        cwd = _absolute(start or os.getcwd())
    except OSError:
        return None
    chosen = None
    chosen_len = -1
    for name, entry in declared.items():
        if not isinstance(entry, dict):
            continue
        repo = entry.get("repo_path")
        if not repo:
            continue
        root = _absolute(repo, base)
        if _is_within(cwd, root) and len(root) > chosen_len:
            chosen, chosen_len = str(name), len(root)
    return chosen


def project_name(
    explicit: str | None = None,
    config: dict | None = None,
    cwd: str | None = None,
) -> str:
    """Projeto efetivo (seção §6 do plano)."""
    config = load_config() if config is None else config
    node = section(config)
    declared = projects(config)
    base = config_base_dir()

    chosen = str(explicit or "").strip() or os.environ.get(PROJECT_ENV, "").strip()
    if not chosen:
        marker = marker_project(cwd)
        if marker:
            chosen = marker
    if not chosen:
        chosen = cwd_project(declared, base=base, start=cwd) or ""
    if not chosen:
        chosen = str(node.get("default") or "").strip()
    if not chosen:
        start = cwd or os.getcwd()
        chosen = project_slug(os.path.basename(os.path.abspath(start)))
    return chosen


def root_for(name: str, config: dict | None = None) -> Path:
    """Raiz do store: configurada ou ``<state_dir>/workspace/brain/<slug>``."""
    node = project_node(name, config)
    root = node.get("root")
    if root:
        return Path(resolve(root, config_base_dir()))
    return paths.pack_state_dir("brain") / project_slug(name)


def repo_for(name: str, config: dict | None = None) -> Path:
    """Repositório associado: configurado ou o cwd."""
    node = project_node(name, config)
    repo = node.get("repo_path")
    if repo:
        return Path(resolve(repo, config_base_dir()))
    return Path(os.getcwd()).resolve()


def target_root(
    name: str,
    config: dict | None = None,
    *,
    storage: str = "local",
    root: str | None = None,
) -> Path:
    """Raiz pedida por ``brain init`` (``--root`` vence a escolha)."""
    if storage not in STORAGES:
        raise BrainConfigError(
            f"storage inválido: {storage!r} (use {', '.join(STORAGES)})"
        )
    if root:
        return Path(resolve(root, os.getcwd()))
    if storage == "repo":
        return repo_for(name, config) / ".brain"
    return root_for(name, config)


def save_project(
    name: str,
    root: Path,
    repo_path: Path | None,
    *,
    force: bool = False,
    config: dict | None = None,
) -> tuple[Path, bool]:
    """Materializa ``brain.projects.<nome>`` no overlay local."""
    entry: dict[str, str] = {"root": str(root)}
    if repo_path is not None:
        entry["repo_path"] = str(repo_path)
    return set_section("brain", {"projects": {name: entry}}, force=force)


# ---------------------------------------------------------------------------
# Defaults da seção
# ---------------------------------------------------------------------------
def _int(value, default: int, *, minimum: int = 0) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default


def _bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in _TRUE


def _sub(config: dict | None, key: str) -> dict:
    node = section(config).get(key)
    return node if isinstance(node, dict) else {}


def resume_last(config: dict | None = None) -> int:
    value = _int(_sub(config, "resume").get("last"), DEFAULT_LAST, minimum=1)
    return max(1, min(value, MAX_LAST))


def resume_budget(config: dict | None = None) -> int:
    return _int(_sub(config, "resume").get("budget"), DEFAULT_BUDGET, minimum=0)


def search_limit(config: dict | None = None) -> int:
    return max(1, _int(_sub(config, "search").get("limit"), DEFAULT_SEARCH_LIMIT, minimum=1))


def checkpoint_git(config: dict | None = None) -> bool:
    return _bool(_sub(config, "checkpoint").get("git"), True)


def recent_commits(config: dict | None = None) -> int:
    return max(
        0,
        _int(
            _sub(config, "checkpoint").get("recent_commits"),
            DEFAULT_RECENT_COMMITS,
            minimum=0,
        ),
    )
