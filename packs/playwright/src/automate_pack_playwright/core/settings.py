"""Configuração e caminhos do pack ``/playwright``.

Lê a seção ``playwright`` do ``automate.json``/``automate.local.json`` usando o
carregador do core. Tudo tem default seguro e o pack nunca escreve no pacote
instalado: instalação npm e artefatos ficam no state dir.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from automate.api import pack_state_dir

DEFAULT_VERSION = "latest"
DEFAULT_BROWSERS = ("chromium",)
DEFAULT_TIMEOUT_MS = 120_000
DEFAULT_INSTALL_TIMEOUT_MS = 1_800_000
DEFAULT_MAX_CHARS = 12_000


@dataclass(frozen=True)
class Settings:
    """Configuração efetiva do pack."""

    version: str = DEFAULT_VERSION
    browsers: tuple[str, ...] = DEFAULT_BROWSERS
    install_dir: Path = Path()
    output_dir: Path = Path()
    timeout_ms: int = DEFAULT_TIMEOUT_MS
    install_timeout_ms: int = DEFAULT_INSTALL_TIMEOUT_MS
    max_chars: int = DEFAULT_MAX_CHARS
    session: str | None = None
    node: str | None = None
    npm: str | None = None
    cli: str | None = None


def workspace_slug(path: str | os.PathLike | None = None) -> str:
    """Slug estável para o diretório de trabalho atual."""
    target = Path(path or Path.cwd()).resolve()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", target.name or "workspace").strip("-")
    name = name or "workspace"
    digest = hashlib.sha1(str(target).lower().encode("utf-8")).hexdigest()[:10]
    return f"{name}-{digest}"


def _as_int(value, default: int, *, minimum: int = 1) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default


def _as_browsers(value) -> tuple[str, ...]:
    if isinstance(value, str):
        items = [item.strip() for item in value.split(",")]
    elif isinstance(value, (list, tuple)):
        items = [str(item).strip() for item in value]
    else:
        items = []
    result = tuple(dict.fromkeys(item for item in items if item))
    return result or DEFAULT_BROWSERS


def _as_path(value, default: Path) -> Path:
    if isinstance(value, str) and value.strip():
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        return path.resolve()
    return default


def _as_optional_text(value) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _section(config: dict | None) -> dict:
    if not isinstance(config, dict):
        return {}
    node = config.get("playwright")
    return node if isinstance(node, dict) else {}


def load_settings(config: dict | None = None) -> Settings:
    """Configuração efetiva; nunca levanta exceção por config ausente/inválida."""
    if config is None:
        try:
            from automate.packs.config import load_config

            config = load_config()
        except Exception:  # noqa: BLE001 - config é opcional
            config = {}
    node = _section(config)

    state = pack_state_dir("playwright")
    default_install = (state / "npm").resolve()
    default_output = (state / "output" / workspace_slug()).resolve()

    return Settings(
        version=str(node.get("version") or DEFAULT_VERSION).strip() or DEFAULT_VERSION,
        browsers=_as_browsers(node.get("browsers")),
        install_dir=_as_path(node.get("install_dir"), default_install),
        output_dir=_as_path(node.get("output_dir"), default_output),
        timeout_ms=_as_int(node.get("timeout_ms"), DEFAULT_TIMEOUT_MS, minimum=0),
        install_timeout_ms=_as_int(
            node.get("install_timeout_ms"), DEFAULT_INSTALL_TIMEOUT_MS
        ),
        max_chars=_as_int(node.get("max_chars"), DEFAULT_MAX_CHARS),
        session=_as_optional_text(node.get("session")),
        node=_as_optional_text(node.get("node")),
        npm=_as_optional_text(node.get("npm")),
        cli=_as_optional_text(node.get("cli")),
    )
