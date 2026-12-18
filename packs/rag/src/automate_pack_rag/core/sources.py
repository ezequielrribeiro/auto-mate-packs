"""Configuração e estado local do pack ``/rag``.

Lê a seção ``rag`` do ``automate.json`` (com o overlay local) e resolve os
caminhos de dados relativos ao arquivo de configuração. O pack é o próprio
motor: não há backend HTTP, ``path``/``python`` nem staging.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from automate import paths
from automate.packs.config import config_path, load_config

DEFAULT_MODEL = "BAAI/bge-m3"
DEFAULT_DEVICE = "cpu"
DEFAULT_TOP_K = 5
DEFAULT_CHUNK_SIZE = 512
DEFAULT_CHUNK_OVERLAP = 64
DEFAULT_TABLE_MAX_SIZE = 4000

IMPORT_KINDS = ("manuals", "tickets", "wiki")
IMPORT_EXTENSIONS = (".md", ".pdf")

DEFAULT_DOC_TYPES = {
    "manuals": "user",
    "tickets": "support",
    "wiki": "tech",
}

DOC_TYPES = ("user", "tech", "support")
_LEGACY_KEYS = ("api", "path", "python", "raw", "inbox", "serve", "llm")

_SAMPLE = {
    "rag": {
        "default": "docs",
        "sources": {
            "docs": {
                "purpose": "manuais e tickets",
                "raw_prefix": "docs",
            }
        },
    }
}


class RagConfigError(Exception):
    """Configuração ausente ou inválida (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class Source:
    """Uma base de RAG local configurada."""

    name: str
    purpose: str = ""
    data: str = ""
    raw_prefix: str = ""
    doc_types: dict[str, str] = field(default_factory=dict)
    top_k: int = DEFAULT_TOP_K
    embedding_model: str = DEFAULT_MODEL
    device: str = DEFAULT_DEVICE
    chunk_size: int = DEFAULT_CHUNK_SIZE
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP
    table_max_size: int = DEFAULT_TABLE_MAX_SIZE

    @property
    def prefix(self) -> str:
        return self.raw_prefix or self.name

    @property
    def raw_dir(self) -> str:
        return os.path.join(self.data, "raw")

    @property
    def processed_dir(self) -> str:
        return os.path.join(self.data, "processed")

    @property
    def vector_db_dir(self) -> str:
        return os.path.join(self.data, "vector_db")

    @property
    def has_index(self) -> bool:
        return os.path.isfile(
            os.path.join(self.vector_db_dir, "chunks.json")
        ) and os.path.isfile(os.path.join(self.vector_db_dir, "embeddings.npy"))

    def index_metadata(self) -> dict:
        path = os.path.join(self.vector_db_dir, "metadata.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def doc_type(self, kind: str) -> str:
        return self.doc_types.get(kind) or DEFAULT_DOC_TYPES.get(kind, "tech")

    def describe(self) -> dict:
        return {
            "name": self.name,
            "purpose": self.purpose,
            "data": self.data,
            "raw_dir": self.raw_dir,
            "processed_dir": self.processed_dir,
            "vector_db_dir": self.vector_db_dir,
            "raw_prefix": self.prefix,
            "doc_types": dict(self.doc_types),
            "top_k": self.top_k,
            "embedding_model": self.embedding_model,
            "device": self.device,
            "has_index": self.has_index,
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


def _int(value, default: int, label: str, *, minimum: int = 1) -> int:
    if value is None:
        return default
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise RagConfigError(f"{label} inválido: {value!r}") from exc
    if number < minimum:
        raise RagConfigError(f"{label} inválido: {number} (mínimo {minimum})")
    return number


def _str(value, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _merged(node, raw) -> dict:
    result: dict = {}
    if isinstance(node, dict):
        result.update(node)
    if isinstance(raw, dict):
        result.update(raw)
    return result


def _doc_types(raw, defaults: dict[str, str]) -> dict[str, str]:
    result = dict(defaults)
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue
            kind = key.strip().lower()
            doc_type = value.strip().lower()
            if not kind:
                continue
            if doc_type not in DOC_TYPES:
                raise RagConfigError(
                    f"doc_type inválido para {kind}: {value} "
                    "(use user|tech|support)"
                )
            result[kind] = doc_type
    return result


def _reject_legacy(name: str, raw: dict) -> None:
    present = [key for key in _LEGACY_KEYS if key in raw]
    if not present:
        return
    keys = "/".join(f"`{key}`" for key in present)
    raise RagConfigError(
        f"config antiga em rag.sources.{name}: remova {keys}.\n"
        "O /rag agora é local; use `data` (opcional) e rode "
        f"/rag ingest --source {name}."
    )


def _build(
    name: str,
    raw: dict,
    base: str,
    defaults: dict[str, str],
    node: dict,
    config: dict | None,
) -> Source:
    _reject_legacy(name, raw)

    data_value = raw.get("data")
    if isinstance(data_value, str) and data_value.strip():
        data = resolve(data_value.strip(), base)
    else:
        # Não cria diretórios aqui: `load_sources` também roda em comandos read
        # (`/rag list`, `/rag search`). Quem escreve cria o diretório ao gravar.
        data = os.path.join(workspace(config, create=False), "sources", name, "data")

    embedding = _merged(node.get("embedding"), raw.get("embedding"))
    ingestion = _merged(node.get("ingestion"), raw.get("ingestion"))

    chunk_size = _int(
        ingestion.get("chunk_size"),
        DEFAULT_CHUNK_SIZE,
        f"ingestion.chunk_size de {name}",
    )
    chunk_overlap = _int(
        ingestion.get("chunk_overlap"),
        DEFAULT_CHUNK_OVERLAP,
        f"ingestion.chunk_overlap de {name}",
        minimum=0,
    )
    if chunk_overlap >= chunk_size:
        raise RagConfigError(
            f"ingestion.chunk_overlap de {name} ({chunk_overlap}) precisa ser "
            f"menor que chunk_size ({chunk_size})"
        )

    top_k_value = raw.get("top_k", node.get("top_k"))
    top_k = _int(top_k_value, DEFAULT_TOP_K, f"top_k de {name}")

    return Source(
        name=name,
        purpose=str(raw.get("purpose") or ""),
        data=data,
        raw_prefix=str(raw.get("raw_prefix") or ""),
        doc_types=_doc_types(raw.get("doc_types"), defaults),
        top_k=top_k,
        embedding_model=_str(embedding.get("model"), DEFAULT_MODEL),
        device=_str(embedding.get("device"), DEFAULT_DEVICE),
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        table_max_size=_int(
            ingestion.get("table_max_size"),
            DEFAULT_TABLE_MAX_SIZE,
            f"ingestion.table_max_size de {name}",
        ),
    )


def load_sources(config: dict | None = None) -> dict[str, Source]:
    """Todas as fontes configuradas, em ordem estável de nome."""
    node = section(config)
    if "llm" in node:
        raise RagConfigError(
            "config antiga: remova `rag.llm`; o /rag não gera respostas via "
            "LLM, apenas busca e retorna trechos."
        )
    raw_sources = node.get("sources")
    if not isinstance(raw_sources, dict):
        return {}

    defaults = _doc_types(node.get("doc_types"), DEFAULT_DOC_TYPES)
    base = config_base_dir()
    result: dict[str, Source] = {}
    for name, value in raw_sources.items():
        if not isinstance(name, str) or not name.strip() or name.startswith("_"):
            continue
        clean_name = name.strip()
        if isinstance(value, str):
            raise RagConfigError(
                f"config antiga em rag.sources.{clean_name}: remova `api`/`path`/"
                "`python`.\nO /rag agora é local; use `data` (opcional) e rode "
                f"/rag ingest --source {clean_name}."
            )
        if not isinstance(value, dict):
            raise RagConfigError(
                f"rag.sources.{clean_name} inválido: use um objeto JSON"
            )
        result[clean_name] = _build(
            clean_name, value, base, defaults, node, config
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
    return "\n".join(
        [
            "nenhuma fonte de RAG configurada.",
            "",
            "Adicione a seção `rag` ao automate.local.json (ou ao "
            "automate.json) e preencha `sources`; `data` é opcional e fica no "
            "state dir do pack:",
            "",
            json.dumps(sample(), indent=2, ensure_ascii=False),
            "",
            "Depois rode /rag import --kind manuals --path <dir> e "
            "/rag ingest.",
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
