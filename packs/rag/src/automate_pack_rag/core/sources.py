"""Configuração multi-fonte do pack ``/rag``.

Lê a seção ``rag`` do ``automate.json`` (com o overlay local) e resolve
caminhos relativos ao arquivo de configuração. Nenhuma dependência externa: o
pack é cliente do backend, não importa o backend.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from automate import paths
from automate.packs.config import config_path, load_config

DEFAULT_RAW = "data/raw"
DEFAULT_TOP_K = 5
DEFAULT_TIMEOUT = 60
DEFAULT_SYNC_TIMEOUT = 7200

IMPORT_KINDS = ("manuals", "tickets", "wiki", "schema", "code")

DEFAULT_DOC_TYPES = {
    "manuals": "user",
    "tickets": "support",
    "wiki": "tech",
    "schema": "tech",
    "code": "tech",
}

IMPORT_EXTENSIONS = (".md", ".txt", ".pdf", ".json")

_SAMPLE = {
    "rag": {
        "default": "docs",
        "sources": {
            "docs": {
                "purpose": "manuais e tickets",
                "api": "http://127.0.0.1:8001",
                "path": "commands/complements/rag/vendor/local-rag-system",
                "python": ".venv/Scripts/python.exe",
            }
        },
    }
}


class RagConfigError(Exception):
    """Configuração ausente ou inválida (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class Source:
    """Uma fonte de RAG configurada."""

    name: str
    purpose: str = ""
    api: str = ""
    path: str = ""
    python: str = ""
    raw: str = DEFAULT_RAW
    raw_prefix: str = ""
    inbox: str = ""
    doc_types: dict[str, str] = field(default_factory=dict)
    timeout: int = DEFAULT_TIMEOUT
    sync_timeout: int = DEFAULT_SYNC_TIMEOUT

    def doc_type(self, kind: str) -> str:
        return self.doc_types.get(kind) or DEFAULT_DOC_TYPES.get(kind, "tech")

    @property
    def prefix(self) -> str:
        return self.raw_prefix or self.name

    @property
    def raw_root(self) -> str:
        """Diretório ``data/raw`` do backend (vazio quando não há ``path``)."""
        if not self.path:
            return ""
        return os.path.abspath(os.path.join(self.path, self.raw or DEFAULT_RAW))

    @property
    def backend_ready(self) -> bool:
        """Backend local completo o bastante para ``sync``/``serve start``."""
        return bool(self.path and self.python and os.path.isdir(self.path))

    def describe(self) -> dict:
        return {
            "name": self.name,
            "purpose": self.purpose,
            "api": self.api,
            "path": self.path,
            "python": self.python,
            "inbox": self.inbox,
            "raw": self.raw,
            "raw_prefix": self.prefix,
            "doc_types": dict(self.doc_types),
        }


def section(config: dict | None = None) -> dict:
    config = load_config() if config is None else config
    node = config.get("rag")
    return node if isinstance(node, dict) else {}


def config_base_dir() -> str:
    return os.path.dirname(os.path.abspath(str(config_path())))


def resolve(value: str | None, base: str) -> str:
    if not value:
        return ""
    if os.path.isabs(value):
        return os.path.abspath(value)
    return os.path.abspath(os.path.join(base, value))


def workspace(config: dict | None = None, *, create: bool = True) -> str:
    node = section(config)
    configured = node.get("workspace")
    path = resolve(configured, config_base_dir()) if configured else str(
        paths.pack_state_dir("rag")
    )
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def runs_dir(config: dict | None = None) -> str:
    path = os.path.join(workspace(config), "runs")
    os.makedirs(path, exist_ok=True)
    return path


def _int(value, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _doc_types(raw, defaults: dict[str, str]) -> dict[str, str]:
    result = dict(defaults)
    if isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(key, str) and isinstance(value, str) and value.strip():
                result[key.strip().lower()] = value.strip().lower()
    return result


def _build(
    name: str,
    raw: dict,
    base: str,
    defaults: dict[str, str],
    node: dict,
    config: dict | None,
) -> Source:
    path = resolve(raw.get("path"), base) if isinstance(raw.get("path"), str) else ""
    python = raw.get("python") if isinstance(raw.get("python"), str) else ""

    # ``python`` relativo com separador é relativo ao backend; sem separador é
    # interpretado como um executável do PATH (ex.: "python").
    if python and not os.path.isabs(python) and ("/" in python or "\\" in python):
        python = resolve(python, path or base)
    elif python and os.path.isabs(python):
        python = os.path.abspath(python)

    inbox = raw.get("inbox")
    if isinstance(inbox, str) and inbox:
        inbox = resolve(inbox, base)
    else:
        inbox = os.path.join(workspace(config), "sources", name, "inbox")

    return Source(
        name=name,
        purpose=str(raw.get("purpose") or ""),
        api=str(raw.get("api") or "").rstrip("/"),
        path=path,
        python=python,
        raw=str(raw.get("raw") or DEFAULT_RAW),
        raw_prefix=str(raw.get("raw_prefix") or ""),
        inbox=inbox,
        doc_types=_doc_types(raw.get("doc_types"), defaults),
        timeout=_int(raw.get("timeout"), _int(node.get("timeout"), DEFAULT_TIMEOUT)),
        sync_timeout=_int(raw.get("sync_timeout"), DEFAULT_SYNC_TIMEOUT),
    )


def load_sources(config: dict | None = None) -> dict[str, Source]:
    """Todas as fontes configuradas, em ordem estável de nome."""
    node = section(config)
    raw_sources = node.get("sources")
    if not isinstance(raw_sources, dict):
        return {}

    defaults = _doc_types(node.get("doc_types"), DEFAULT_DOC_TYPES)
    base = config_base_dir()
    result: dict[str, Source] = {}
    for name, value in raw_sources.items():
        if not isinstance(name, str) or not name.strip() or name.startswith("_"):
            continue
        if isinstance(value, str):
            value = {"api": value}
        if not isinstance(value, dict):
            continue
        result[name.strip()] = _build(
            name.strip(), value, base, defaults, node, config
        )
    return dict(sorted(result.items()))


def default_name(config: dict | None = None) -> str:
    node = section(config)
    name = node.get("default")
    return name.strip() if isinstance(name, str) else ""


def sample() -> dict:
    """Exemplo pronto para colar no ``automate.local.json``."""
    return _SAMPLE


def unavailable_message() -> str:
    import json

    return "\n".join(
        [
            "nenhuma fonte de RAG configurada.",
            "",
            "Adicione a seção `rag` ao automate.local.json (ou ao "
            "automate.json) e preencha `sources` com o endpoint do backend:",
            "",
            json.dumps(sample(), indent=2, ensure_ascii=False),
        ]
    )


def get_source(name: str | None = None, config: dict | None = None) -> Source:
    """Fonte pedida (ou a padrão). Erro orientado quando não existe."""
    sources = load_sources(config)
    if not sources:
        raise RagConfigError(unavailable_message())

    wanted = (name or default_name(config) or "").strip()
    if not wanted and len(sources) == 1:
        wanted = next(iter(sources))
    if not wanted:
        raise RagConfigError(
            "informe --source; fontes disponíveis: " + ", ".join(sources)
        )
    if wanted not in sources:
        raise RagConfigError(
            f"fonte desconhecida: {wanted} "
            f"(disponíveis: {', '.join(sources)})"
        )
    return sources[wanted]


def existing_backend(source: Source) -> str | None:
    """Motivo pelo qual ``sync``/``serve start`` não podem rodar (ou ``None``)."""
    if not source.path:
        return f"a fonte '{source.name}' não tem backend local (`path` ausente)"
    if not os.path.isdir(source.path):
        return f"diretório do backend não encontrado: {source.path}"
    if not source.python:
        return f"o interpretador do backend não foi configurado para '{source.name}'"
    if not os.path.isfile(os.path.join(source.path, "main.py")):
        return f"main.py não encontrado em {source.path}"
    return None
