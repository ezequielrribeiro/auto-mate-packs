"""Geração da seção ``mapper`` no ``automate.local.json``.

O ``mapper.example.json`` é a fonte única do template (com os marcadores
``{{PLUGIN_ROOT}}``, ``{{WORKSPACE}}`` e ``{{PYTHON}}``); o instalador substitui
os marcadores e grava a seção ``mapper`` no overlay local da config única.

O workspace padrão fica no *state dir* do usuário
(``paths.pack_state_dir("mapper")``), nunca dentro do pacote/da distribuição:
assim os mapas sobrevivem a upgrades. ``workspace`` permite apontar outro
diretório (máquina/CI).
"""

import json
import os
import sys
from pathlib import Path

from automate import paths

PLUGIN_ROOT = Path(__file__).resolve().parent
TEMPLATE_NAME = "mapper.example.json"
TOKEN = "{{PLUGIN_ROOT}}"
WORKSPACE_TOKEN = "{{WORKSPACE}}"
PYTHON_TOKEN = "{{PYTHON}}"
STATE_WORKSPACE = paths.pack_state_dir("mapper")


def workspace_dir(workspace=None, create: bool = True) -> Path:
    """Workspace do mapper (state por padrão; ``workspace`` explícito vence)."""
    target = Path(workspace).expanduser() if workspace else STATE_WORKSPACE
    if create:
        target.mkdir(parents=True, exist_ok=True)
    return target


def config_path(plugin_root=None, workspace=None) -> Path:
    """Caminho do ``mapper.yaml`` legado (leitura/migração).

    Com ``plugin_root`` e sem ``workspace``, mantém o layout antigo
    (``<plugin>/workspace/mapper.yaml``) para que instalações legadas continuem
    sendo encontradas por :func:`ops.resolve_config`.
    """
    if workspace is None and plugin_root:
        workspace = Path(plugin_root) / "workspace"
    return workspace_dir(workspace, create=False) / "mapper.yaml"


def render(plugin_root=None, workspace=None) -> str:
    """Template JSON com os marcadores substituídos (compatibilidade/documentação)."""
    root = Path(plugin_root or PLUGIN_ROOT).resolve()
    target_workspace = workspace_dir(workspace, create=False)
    template = (root / TEMPLATE_NAME).read_text(encoding="utf-8")
    return (
        template.replace(TOKEN, root.as_posix())
        .replace(WORKSPACE_TOKEN, target_workspace.as_posix())
        .replace(PYTHON_TOKEN, Path(sys.executable).as_posix())
    )


def render_dict(plugin_root=None, workspace=None) -> dict:
    """Template convertido em objeto, com caminhos absolutos do plugin/state."""
    root = Path(plugin_root or PLUGIN_ROOT).resolve()
    data = json.loads(render(root, workspace))
    if not isinstance(data, dict):
        raise ValueError(
            f"{TEMPLATE_NAME} deve render um objeto (recebido {type(data).__name__})"
        )
    return data


def write_default_config(
    plugin_root=None,
    force: bool = False,
    target_config=None,
    workspace=None,
) -> Path:
    """Grava a seção ``mapper`` e devolve a config base.

    ``target_config`` aponta outro arquivo: o ``automate.json`` da raiz recebe
    a seção no overlay local; um ``.json`` explícito é atualizado nele mesmo.
    ``workspace`` troca o workspace padrão (state). Sem ``force``, uma seção já
    preenchida é preservada.
    """
    from automate.packs.config import config_path as root_config_path

    from automate_pack_mapper.core.config import write_section

    root = Path(plugin_root or PLUGIN_ROOT).resolve()
    data = render_dict(root, workspace)

    base = Path(target_config) if target_config else Path(root_config_path())
    write_section(data, path=str(base), force=force)
    return base


def resolve(plugin_root=None, path: str | None = None) -> str:
    """Resolve um caminho relativo ao plugin (útil para paths do template)."""
    root = Path(plugin_root or PLUGIN_ROOT).resolve()
    if not path:
        return str(root)
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    return os.path.abspath(root / candidate)
