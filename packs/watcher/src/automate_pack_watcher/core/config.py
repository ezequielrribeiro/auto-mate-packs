"""Configuração do pack ``/watcher`` (seção ``watcher`` do ``automate.json``).

A seção é opcional: sem ela, existe apenas o preset implícito de clipboard.
Caminhos relativos da config são resolvidos a partir do arquivo de configuração;
paths passados na CLI são resolvidos a partir do diretório atual.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace

from automate import paths
from automate.packs.config import config_path, load_config

def default_workspace() -> str:
    """Workspace padrão no state dir (resolvido a cada chamada)."""
    return str(paths.pack_state_dir("watcher") / "workspace")

DEFAULT_INCLUDE = ("*.md", "*.txt")
DEFAULT_EXCLUDE = ("*.part", "*.crdownload", "*.tmp")
DEFAULT_EXCLUDED_DIRS = (".git", ".venv", "venv", "__pycache__", "node_modules")

KINDS = ("clipboard", "folder")
ACTIONS = ("blocks", "command", "ignore")

DEFAULT_INTERVAL_MS = {"clipboard": 700, "folder": 1000}
DEFAULT_SETTLE_MS = 1200
DEFAULT_SOURCE_MAX_CHARS = 200_000
DEFAULT_MAX_COMMANDS = 20
DEFAULT_TIMEOUT = 120
DEFAULT_MAX_CHARS = 20_000


class WatcherConfigError(Exception):
    """Configuração ausente ou inválida (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class Rule:
    """Regra de pasta: ``match`` decide a ação para um arquivo."""

    match: str
    action: str = "blocks"
    command: str = ""


@dataclass(frozen=True)
class SourceConfig:
    """Uma fonte observada (clipboard ou pasta)."""

    name: str
    type: str
    interval_ms: int = 1000
    max_chars: int = DEFAULT_SOURCE_MAX_CHARS
    max_commands: int = DEFAULT_MAX_COMMANDS
    settle_ms: int = DEFAULT_SETTLE_MS
    include: tuple[str, ...] = DEFAULT_INCLUDE
    exclude: tuple[str, ...] = DEFAULT_EXCLUDE
    include_existing: bool = False
    rules: tuple[Rule, ...] = ()
    command: str = ""
    path: str = ""
    write_result: bool = False
    dedupe_ttl_s: int = 0

    @property
    def is_clipboard(self) -> bool:
        return self.type == "clipboard"

    @property
    def is_folder(self) -> bool:
        return self.type == "folder"

    def describe(self) -> dict:
        return {
            "name": self.name,
            "type": self.type,
            "interval_ms": self.interval_ms,
            "max_chars": self.max_chars,
            "max_commands": self.max_commands,
            "settle_ms": self.settle_ms,
            "include": list(self.include),
            "exclude": list(self.exclude),
            "include_existing": self.include_existing,
            "rules": [
                {"match": rule.match, "action": rule.action, "command": rule.command}
                for rule in self.rules
            ],
            "command": self.command,
            "path": self.path,
            "write_result": self.write_result,
            "dedupe_ttl_s": self.dedupe_ttl_s,
        }


@dataclass(frozen=True)
class Settings:
    """Configuração efetiva do watcher."""

    default: str = "clip"
    workspace: str = field(default_factory=default_workspace)
    allow_write: bool = False
    allow_destructive: bool = False
    allow_commands: tuple[str, ...] = ()
    redact: bool = True
    timeout: float = DEFAULT_TIMEOUT
    max_chars: int = DEFAULT_MAX_CHARS
    deny_patterns: tuple[str, ...] = ()
    sources: dict[str, SourceConfig] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Leitura e resolução
# ---------------------------------------------------------------------------
def section(config: dict | None = None) -> dict:
    config = load_config() if config is None else config
    node = config.get("watcher")
    return node if isinstance(node, dict) else {}


def config_base_dir() -> str:
    return os.path.dirname(os.path.abspath(str(config_path())))


def resolve(value: str | None, base: str) -> str:
    """Expande ``~`` e resolve um caminho relativo a ``base``."""
    if not value:
        return ""
    path = os.path.expanduser(str(value))
    if os.path.isabs(path):
        return os.path.abspath(path)
    return os.path.abspath(os.path.join(base, path))


def safe_name(name: str) -> str:
    cleaned = "".join(
        ch if (ch.isalnum() or ch in "._-") else "-" for ch in str(name or "")
    ).strip("-")
    return cleaned or "watcher"


def _as_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def _as_int(value, default: int, *, minimum: int = 0) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default


def _as_float(value, default: float, *, minimum: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default


def _as_list(value, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    if value is None:
        return default
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return default


def _parse_rules(raw) -> tuple[Rule, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise WatcherConfigError("watcher.sources.<nome>.rules deve ser uma lista")

    result = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise WatcherConfigError(f"regra {index}: objeto esperado")
        match = str(item.get("match") or "").strip()
        if not match:
            raise WatcherConfigError(f"regra {index}: campo 'match' obrigatório")
        action = str(item.get("action") or "blocks").strip().lower()
        if action not in ACTIONS:
            raise WatcherConfigError(
                f"regra {index}: action inválida {action!r} "
                f"(use {', '.join(ACTIONS)})"
            )
        command = str(item.get("command") or "").strip()
        if action == "command" and not command:
            raise WatcherConfigError(
                f"regra {index}: action=command exige o campo 'command'"
            )
        result.append(Rule(match=match, action=action, command=command))
    return tuple(result)


def _build_source(name: str, raw, base: str) -> SourceConfig:
    if isinstance(raw, str):
        raw = {"path": raw}
    if not isinstance(raw, dict):
        raise WatcherConfigError(f"fonte {name!r}: objeto ou caminho esperado")

    kind = str(raw.get("type") or "").strip().lower()
    if not kind:
        kind = "folder" if raw.get("path") else "clipboard"
    if kind not in KINDS:
        raise WatcherConfigError(
            f"fonte {name!r}: type inválido {kind!r} (use {', '.join(KINDS)})"
        )

    defaults = {
        "interval_ms": DEFAULT_INTERVAL_MS[kind],
        "settle_ms": DEFAULT_SETTLE_MS,
        "include": DEFAULT_INCLUDE,
        "exclude": DEFAULT_EXCLUDE,
    }
    path = resolve(raw.get("path"), base) if kind == "folder" else ""
    return SourceConfig(
        name=name,
        type=kind,
        interval_ms=_as_int(
            raw.get("interval_ms"), defaults["interval_ms"], minimum=100
        ),
        max_chars=_as_int(
            raw.get("max_chars"), DEFAULT_SOURCE_MAX_CHARS, minimum=1000
        ),
        max_commands=_as_int(
            raw.get("max_commands"), DEFAULT_MAX_COMMANDS, minimum=0
        ),
        settle_ms=_as_int(raw.get("settle_ms"), defaults["settle_ms"], minimum=0),
        include=_as_list(raw.get("include"), defaults["include"]),
        exclude=_as_list(raw.get("exclude"), defaults["exclude"]),
        include_existing=_as_bool(raw.get("include_existing")),
        rules=_parse_rules(raw.get("rules")),
        command=str(raw.get("command") or "").strip(),
        path=path,
        write_result=_as_bool(raw.get("write_result")),
        dedupe_ttl_s=_as_int(raw.get("dedupe_ttl_s"), 0, minimum=0),
    )


def _load_sources(node: dict, base: str) -> dict[str, SourceConfig]:
    raw_sources = node.get("sources")
    if not isinstance(raw_sources, dict):
        return {}

    result: dict[str, SourceConfig] = {}
    for name, raw in raw_sources.items():
        clean = str(name or "").strip()
        if not clean or clean.startswith("_"):
            continue
        result[clean] = _build_source(clean, raw, base)
    return dict(sorted(result.items()))


def _settings_from_node(
    node: dict, sources: dict[str, SourceConfig]
) -> Settings:
    base = config_base_dir()
    configured_default = str(node.get("default") or "").strip()
    if configured_default:
        default = configured_default
    elif "clip" in sources or not sources:
        default = "clip"
    else:
        default = next(iter(sources))

    configured_workspace = node.get("workspace")
    workspace = (
        resolve(configured_workspace, base)
        if configured_workspace
        else default_workspace()
    )

    return Settings(
        default=default,
        workspace=workspace,
        allow_write=_as_bool(node.get("allow_write")),
        allow_destructive=_as_bool(node.get("allow_destructive")),
        allow_commands=_as_list(node.get("allow_commands")),
        redact=_as_bool(node.get("redact"), True),
        timeout=_as_float(node.get("timeout"), DEFAULT_TIMEOUT, minimum=1.0),
        max_chars=_as_int(node.get("max_chars"), DEFAULT_MAX_CHARS, minimum=1000),
        deny_patterns=_as_list(node.get("deny_patterns")),
        sources=sources,
    )


def load_settings(config: dict | None = None) -> Settings:
    """Configuração efetiva (base + overlay), com defaults e fontes."""
    node = section(config)
    return _settings_from_node(node, _load_sources(node, config_base_dir()))


def load_execution_settings(config: dict | None = None) -> Settings:
    """Flags de execução sem validar as fontes (usado por ``/watcher run``)."""
    node = section(config)
    return _settings_from_node(node, {})


# ---------------------------------------------------------------------------
# Fontes pedidas pela CLI
# ---------------------------------------------------------------------------
def clip_source(
    settings: Settings,
    name: str | None = None,
    *,
    interval_ms: int | None = None,
    max_commands: int | None = None,
) -> SourceConfig:
    wanted = (name or "clip").strip()
    base = settings.sources.get(wanted)
    if base is not None and not base.is_clipboard:
        raise WatcherConfigError(
            f"a fonte {wanted!r} é {base.type}, não clipboard"
        )
    if base is None:
        if name and name != "clip":
            raise WatcherConfigError(
                f"fonte de clipboard desconhecida: {wanted} "
                "(use --name clip ou crie watcher.sources.clip)"
            )
        base = SourceConfig(name=wanted, type="clipboard")

    changes = {}
    if interval_ms is not None:
        changes["interval_ms"] = max(int(interval_ms), 100)
    if max_commands is not None:
        changes["max_commands"] = max(int(max_commands), 0)
    return replace(base, **changes) if changes else base


def folder_source(
    settings: Settings,
    name: str | None = None,
    *,
    path: str | None = None,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    settle_ms: int | None = None,
    interval_ms: int | None = None,
    include_existing: bool | None = None,
    command: str | None = None,
) -> SourceConfig:
    if path:
        clean_path = os.path.abspath(os.path.expanduser(str(path)))
        wanted = (name or "").strip() or safe_name(os.path.basename(clean_path))
        base = settings.sources.get(wanted)
        if base is not None and not base.is_folder:
            raise WatcherConfigError(
                f"a fonte {wanted!r} é {base.type}, não folder"
            )
        if base is None:
            base = SourceConfig(name=wanted, type="folder")
        base = replace(base, path=clean_path)
    else:
        wanted = (name or settings.default).strip()
        base = settings.sources.get(wanted)
        if base is None:
            available = ", ".join(settings.sources) or "(nenhuma)"
            raise WatcherConfigError(
                f"fonte desconhecida: {wanted} "
                f"(disponíveis: {available}); use --path para uma pasta ad hoc"
            )
        if not base.is_folder:
            raise WatcherConfigError(
                f"a fonte {wanted!r} é {base.type}, não folder"
            )

    changes = {}
    if include is not None:
        changes["include"] = tuple(include)
    if exclude is not None:
        changes["exclude"] = tuple(exclude)
    if settle_ms is not None:
        changes["settle_ms"] = max(int(settle_ms), 0)
    if interval_ms is not None:
        changes["interval_ms"] = max(int(interval_ms), 100)
    if include_existing is not None:
        changes["include_existing"] = bool(include_existing)
    if command is not None:
        changes["command"] = str(command).strip()
    if changes:
        base = replace(base, **changes)
    if not base.path:
        raise WatcherConfigError(f"a fonte {base.name!r} não tem `path` configurado")
    return base


# ---------------------------------------------------------------------------
# Serialização (spec do daemon)
# ---------------------------------------------------------------------------
def source_to_dict(source: SourceConfig) -> dict:
    return source.describe()


def source_from_dict(data: dict) -> SourceConfig:
    raw_rules = data.get("rules") or []
    rules = tuple(
        Rule(
            match=str(item.get("match") or ""),
            action=str(item.get("action") or "blocks"),
            command=str(item.get("command") or ""),
        )
        for item in raw_rules
        if isinstance(item, dict)
    )
    return SourceConfig(
        name=str(data.get("name") or "watcher"),
        type=str(data.get("type") or "clipboard"),
        interval_ms=int(data.get("interval_ms") or 1000),
        max_chars=int(data.get("max_chars") or DEFAULT_SOURCE_MAX_CHARS),
        max_commands=int(data.get("max_commands") or 0),
        settle_ms=int(data.get("settle_ms") or 0),
        include=tuple(data.get("include") or DEFAULT_INCLUDE),
        exclude=tuple(data.get("exclude") or DEFAULT_EXCLUDE),
        include_existing=bool(data.get("include_existing")),
        rules=rules,
        command=str(data.get("command") or ""),
        path=str(data.get("path") or ""),
        write_result=bool(data.get("write_result")),
        dedupe_ttl_s=int(data.get("dedupe_ttl_s") or 0),
    )


def settings_to_dict(settings: Settings) -> dict:
    return {
        "default": settings.default,
        "workspace": settings.workspace,
        "allow_write": settings.allow_write,
        "allow_destructive": settings.allow_destructive,
        "allow_commands": list(settings.allow_commands),
        "redact": settings.redact,
        "timeout": settings.timeout,
        "max_chars": settings.max_chars,
        "deny_patterns": list(settings.deny_patterns),
        "sources": {
            name: source_to_dict(source)
            for name, source in settings.sources.items()
        },
    }


def settings_from_dict(data: dict) -> Settings:
    sources = {
        str(name): source_from_dict(raw)
        for name, raw in (data.get("sources") or {}).items()
        if isinstance(raw, dict)
    }
    return Settings(
        default=str(data.get("default") or "clip"),
        workspace=str(data.get("workspace") or default_workspace()),
        allow_write=bool(data.get("allow_write")),
        allow_destructive=bool(data.get("allow_destructive")),
        allow_commands=tuple(data.get("allow_commands") or ()),
        redact=bool(data.get("redact", True)),
        timeout=float(data.get("timeout") or DEFAULT_TIMEOUT),
        max_chars=int(data.get("max_chars") or DEFAULT_MAX_CHARS),
        deny_patterns=tuple(data.get("deny_patterns") or ()),
        sources=sources,
    )


# ---------------------------------------------------------------------------
# Caminhos do workspace
# ---------------------------------------------------------------------------
def ensure_dirs(settings: Settings) -> None:
    for path in (
        settings.workspace,
        os.path.join(settings.workspace, "runs"),
        os.path.join(settings.workspace, "state"),
    ):
        os.makedirs(path, exist_ok=True)


def instance_paths(settings: Settings, name: str) -> dict[str, str]:
    safe = safe_name(name)
    runs = os.path.join(settings.workspace, "runs")
    state = os.path.join(settings.workspace, "state")
    return {
        "runs": runs,
        "state": state,
        "pid": os.path.join(runs, f"{safe}.pid"),
        "stop": os.path.join(runs, f"{safe}.stop"),
        "log": os.path.join(runs, f"{safe}.log"),
        "err": os.path.join(runs, f"{safe}.err.log"),
        "jsonl": os.path.join(runs, f"{safe}.jsonl"),
        "state_file": os.path.join(state, f"{safe}.json"),
        "spec": os.path.join(state, f"{safe}.spec.json"),
        "seen": os.path.join(state, f"{safe}-seen.json"),
    }


def sample() -> dict:
    """Exemplo de seção para o ``automate.local.json``."""
    return {
        "watcher": {
            "default": "clip",
            "sources": {
                "clip": {
                    "type": "clipboard",
                    "interval_ms": 700,
                    "max_commands": 20,
                },
                "downloads": {
                    "type": "folder",
                    "path": "~/Downloads",
                    "include": ["*.md", "*.txt"],
                    "settle_ms": 1200,
                },
            },
        }
    }


def unavailable_message() -> str:
    import json

    return "\n".join(
        [
            "nenhuma fonte de watcher configurada.",
            "",
            "Adicione a seção `watcher` ao automate.local.json:",
            "",
            json.dumps(sample(), indent=2, ensure_ascii=False),
        ]
    )
