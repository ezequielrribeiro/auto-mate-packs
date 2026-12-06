"""Implementação dos subcomandos do ``/mapper``.

Sem despacho: cada função executa uma parte do contrato e devolve o
``(sucesso, dados)`` esperado pelos handlers. O despacho é o ``PackCommand``
do core.
"""

from __future__ import annotations

from . import packs


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
def _load_config(config_path: str | None, project: str | None = None) -> dict | None:
    """Config do mapper ou ``None`` quando ainda não foi instalado."""
    try:
        from .config import load_config

        return load_config(config_path, project)
    except Exception:  # noqa: BLE001 - instalação incompleta é tratada adiante
        return None


def enabled(
    pack_id: str, config_path: str | None = None, project: str | None = None
) -> bool:
    """``plugins.mapper.enabled``; ``core`` sempre ligado."""
    if pack_id == packs.CORE:
        return True
    config = _load_config(config_path, project)
    if config is None:
        return True
    return packs.is_enabled(config, pack_id)


def _disabled(pack_id: str) -> tuple[bool, dict]:
    print(f"[{packs.pack_label(pack_id)}] desabilitado em plugins.mapper.enabled=false")
    return False, {"error": "plugin desabilitado"}


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------
def _engine(
    pack_id: str,
    config_path: str | None = None,
    yes: bool = False,
    dry_run: bool = False,
    no_clipboard: bool = False,
    project: str | None = None,
):
    from .engine import MapperEngine

    return MapperEngine(
        config_path=config_path,
        interactive=True,
        yes=yes,
        dry_run=dry_run,
        sinks=["stdout"] if no_clipboard else None,
        pack=pack_id,
        project=project,
    )


def run_task(
    pack_id: str,
    config_path: str | None,
    task: str,
    params: dict | None,
    yes: bool = False,
    dry_run: bool = False,
    no_clipboard: bool = False,
    project: str | None = None,
) -> tuple[bool, dict]:
    """Executa uma tarefa do catálogo pelo engine (sem round-trip de bloco)."""
    if not enabled(pack_id, config_path, project):
        return _disabled(pack_id)

    try:
        engine = _engine(
            pack_id,
            config_path,
            yes=yes,
            dry_run=dry_run,
            no_clipboard=no_clipboard,
            project=project,
        )
    except Exception as exc:  # noqa: BLE001 - projeto/config inválidos
        print(f"[{packs.pack_label(pack_id)}] {exc}")
        return False, {"error": str(exc)}
    _text, status = engine.run(task, params or {}, yes=yes, dry_run=dry_run)
    return status == "success", {"status": status}


# ---------------------------------------------------------------------------
# Relatórios
# ---------------------------------------------------------------------------
def list_tasks(
    pack_id: str,
    config_path: str | None = None,
    project: str | None = None,
) -> tuple[bool, dict]:
    if not enabled(pack_id, config_path, project):
        return _disabled(pack_id)

    from .catalog import all_tasks, load_tasks

    load_tasks()
    count = 0
    for spec in all_tasks():
        marker = " [core]" if spec.pack == packs.CORE else ""
        print(f"{spec.name:<14} [{spec.intent:<5}] {spec.description}{marker}")
        count += 1
    return True, {"count": count}


def render_prompt(
    pack_id: str,
    config_path: str | None,
    no_clipboard: bool = False,
    project: str | None = None,
) -> tuple[bool, dict]:
    if not enabled(pack_id, config_path, project):
        return _disabled(pack_id)
    return run_task(
        pack_id,
        config_path,
        "prompt",
        {},
        no_clipboard=no_clipboard,
        project=project,
    )
