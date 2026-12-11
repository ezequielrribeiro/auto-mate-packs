"""Helpers compartilhados dos handlers do ``/brain``."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from rich.markup import escape

from automate_pack_brain.core import config
from automate_pack_brain.core.store import Store


@dataclass(frozen=True)
class Context:
    project: str
    root: Path
    store: Store
    config: dict

    @property
    def repo(self) -> Path:
        return config.repo_for(self.project, self.config)


def context(parsed) -> Context:
    """Projeto, raiz e store efetivos (sem criar diretórios)."""
    data = config.load_config()
    project = config.project_name(parsed.get("project"), data)
    root = config.root_for(project, data)
    return Context(project=project, root=root, store=Store(root, project), config=data)


def fail(message, **extra) -> tuple[bool, dict]:
    text = str(message)
    print(f"[red]{escape(text)}[/red]")
    return False, {"error": text, **extra}


def emit(parsed, payload: dict, text: str) -> tuple[bool, dict]:
    """Imprime JSON (sem markup) ou texto escapado; devolve o payload."""
    if parsed.get("json"):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(escape(text))
    return True, payload


def line(text: str) -> None:
    print(escape(text))


def parse_positive(value, default: int, *, minimum: int = 1) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default
