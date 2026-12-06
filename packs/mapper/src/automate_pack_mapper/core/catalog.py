"""Catálogo fechado de tarefas do mapper."""

from .task_types import TaskSpec

_TASKS: dict[str, TaskSpec] = {}
_loaded = False


def register(spec: TaskSpec) -> None:
    _TASKS[spec.name] = spec


def get_task(name: str) -> TaskSpec | None:
    return _TASKS.get(name)


def all_tasks() -> list[TaskSpec]:
    return sorted(_TASKS.values(), key=lambda spec: spec.name)


def load_tasks() -> None:
    global _loaded
    if _loaded:
        return

    from .packs import load_tasks as _load_packs

    _load_packs()
    _loaded = True


def load_pack(name: str = "mapper") -> None:
    """Carrega sob demanda os handlers do pack (um único loader)."""
    from .packs import manifests

    manifest = manifests().get(name)
    if manifest is not None and manifest.LOAD_TASKS is not None:
        manifest.LOAD_TASKS()


def dispatch(name: str, ctx, params: dict | None = None):
    """Executa uma tarefa carregando o catálogo sob demanda."""
    spec = get_task(name)
    if spec is None:
        load_tasks()
        spec = get_task(name)
    if spec is None:
        raise KeyError(f"tarefa desconhecida: {name}")
    return spec.handler(ctx, params or {})
