"""Carregamento e acesso à configuração do mapper.

Precedência: ``--config`` → ``MAPPER_CONFIG`` → seção ``mapper`` (ou ``harness``
legada) do ``automate.json`` + overlay → ``workspace/mapper.yaml`` (ou
``mapper.yaml`` legado). O ``--config`` continua aceitando YAML para instalações
antigas.

**Vários projetos**: a seção pode declarar ``projects`` (nome → bloco) e
``default``. O projeto efetivo vem de ``--project`` → ``MAPPER_PROJECT`` →
``.automate.json`` do diretório atual → projeto cujo ``legacy.repo_path``
contém o diretório atual → ``default``; o bloco do projeto é mesclado sobre a
base da seção e o workspace padrão vira ``<workspace base>/<slug do projeto>``.
Sem ``projects``, a seção plana continua valendo (um único projeto).
"""

import copy
import json
import os
import re

from .paths import MAPPER_HOME, WORKSPACE

# Variável de ambiente com o projeto efetivo (os hooks gravam ``--project``).
PROJECT_ENV = "MAPPER_PROJECT"
DEFAULT_PROJECT = "default"

# Raiz do plugin (commands/complements/mapper), onde vivem venv/workspace.
PLUGIN_ROOT = str(MAPPER_HOME)

# Configuração legada gerada pelo instalador antigo.
DEFAULT_WORKSPACE = (
    os.environ.get("MAPPER_WORKSPACE")
    or os.environ.get("HARNESS_WORKSPACE")
    or str(WORKSPACE)
)
LEGACY_CONFIG = os.path.join(DEFAULT_WORKSPACE, "mapper.yaml")
LEGACY_HARNESS_CONFIG = os.path.join(DEFAULT_WORKSPACE, "harness.yaml")


class ConfigError(Exception):
    pass


def _env(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return None


def default_config_path() -> str:
    """Arquivo de configuração padrão (``automate.json`` da raiz)."""
    return _env("MAPPER_CONFIG", "MAPPER_CONFIG") or _root_config_path()


def _root_config_path() -> str:
    from automate.packs.config import config_path

    return str(config_path())


def _read_yaml(path: str) -> dict:
    """Leitura legada de YAML (só existe se PyYAML estiver instalado)."""
    try:
        import yaml
    except ModuleNotFoundError as exc:  # noqa: BLE001 - dependência opcional
        raise ConfigError(
            f"configuração YAML legada em {path} requer PyYAML; rode "
            "`/mapper install --force` para gerar a seção em automate.local.json"
        ) from exc
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"configuração inválida em {path}")
    return data


def _read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _json_section(path: str) -> dict | None:
    """Seção ``mapper`` (ou ``mapper`` legada) de um JSON."""
    data = _read_json(path)
    if data is None:
        return None
    for key in ("mapper", "mapper"):
        section = data.get(key)
        if isinstance(section, dict):
            return section
    if "workspace" in data:
        return data
    return None


def _from_file(path: str) -> dict:
    if path.lower().endswith((".yaml", ".yml")):
        data = _read_yaml(path)
    else:
        data = _json_section(path)
        if data is None:
            # JSON sem a seção ``mapper``/``mapper`` ou sem extensão: tenta YAML.
            try:
                data = _read_yaml(path)
            except Exception as exc:  # noqa: BLE001 - mensagem única abaixo
                raise ConfigError(
                    f"configuração do mapper não encontrada em {path}"
                ) from exc
    data = dict(data)
    data["_path"] = os.path.abspath(path)
    return data


def _from_root_config() -> dict | None:
    """Seção ``mapper`` (ou ``harness`` legada) já com o overlay local."""
    from automate.packs.config import config_path, load_config as load_root

    path = str(config_path())
    root = load_root()
    section = root.get("mapper")
    if not isinstance(section, dict):
        section = root.get("harness")
    if not isinstance(section, dict):
        return None
    section = dict(section)
    section["_path"] = os.path.abspath(path)
    return section


def root_section_exists() -> bool:
    """Há uma seção ``mapper``/``mapper`` na config raiz (base + overlay)?"""
    try:
        return _from_root_config() is not None
    except Exception:  # noqa: BLE001 - config raiz é opcional
        return False


def _is_root_config(path: str) -> bool:
    """``path`` é o ``automate.json`` da raiz (que tem overlay local)?"""
    try:
        return os.path.abspath(path) == os.path.abspath(_root_config_path())
    except Exception:  # noqa: BLE001 - config raiz é opcional
        return False


def _load_section(path: str | None = None) -> dict:
    """Seção ``mapper`` crua (sem resolver o projeto)."""
    if path:
        if not os.path.isfile(path):
            raise ConfigError(f"configuração não encontrada: {path}")
        # O caminho explícito da config raiz também precisa do overlay local
        # (``automate.local.json``), onde a seção ``mapper`` costuma ficar.
        if _is_root_config(path):
            data = _from_root_config()
            if data is not None:
                return data
        return _from_file(path)

    env = _env("MAPPER_CONFIG", "MAPPER_CONFIG")
    if env:
        if not os.path.isfile(env):
            raise ConfigError(f"configuração não encontrada: {env}")
        return _from_file(env)

    data = _from_root_config()
    if data is not None:
        return data

    for legacy in (LEGACY_CONFIG, LEGACY_HARNESS_CONFIG):
        if os.path.isfile(legacy):
            return _from_file(legacy)

    raise ConfigError(
        "configuração do mapper não encontrada. Rode '/mapper install' ou "
        "defina a seção 'mapper' no automate.json (ou MAPPER_CONFIG)."
    )


# ---------------------------------------------------------------------------
# Projetos
# ---------------------------------------------------------------------------
def _deep_merge(base: dict, overlay: dict) -> dict:
    """Merge profundo; escalares/listas do ``overlay`` vencem."""
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def project_slug(name: str) -> str:
    """Nome do projeto como pasta (``Minha Locadora`` -> ``minha-locadora``)."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-_")
    return slug or DEFAULT_PROJECT


def project_names(config: dict | None) -> list[str]:
    """Nomes declarados em ``projects`` (seção crua; vazia na config efetiva)."""
    projects = (config or {}).get("projects")
    return sorted(str(name) for name in projects) if isinstance(projects, dict) else []


def _default_project_workspace(section: dict, name: str) -> str:
    base = section.get("workspace") or str(WORKSPACE)
    return f"{str(base).rstrip('/\\')}/{project_slug(name)}"


PROJECT_MARKER = ".automate.json"


def _absolute(value: str, base: str | None = None) -> str:
    path = os.path.expanduser(str(value))
    if base and not os.path.isabs(path):
        path = os.path.join(base, path)
    return os.path.normcase(os.path.abspath(path))


def _is_within(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # drives diferentes no Windows
        return False


def _marker_project(start: str | None = None) -> str | None:
    """Projeto declarado no ``.automate.json`` mais próximo (cwd → raiz).

    O marcador é opcional e não precisa ser versionado; serve para apontar o
    projeto explicitamente quando o ``repo_path`` não basta.
    """
    try:
        current = _absolute(start or os.getcwd())
    except OSError:
        return None
    while True:
        data = _read_json(os.path.join(current, PROJECT_MARKER))
        project = data.get("project") if isinstance(data, dict) else None
        if project:
            return str(project).strip() or None
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _cwd_project(
    projects: dict, base: str | None = None, start: str | None = None
) -> str | None:
    """Projeto cujo ``legacy.repo_path`` contém o diretório atual (mais específico vence)."""
    try:
        cwd = _absolute(start or os.getcwd())
    except OSError:
        return None
    chosen = None
    chosen_len = -1
    for name, entry in projects.items():
        if not isinstance(entry, dict):
            continue
        repo = (entry.get("legacy") or {}).get("repo_path")
        if not repo:
            continue
        root = _absolute(repo, base)
        if _is_within(cwd, root) and len(root) > chosen_len:
            chosen, chosen_len = str(name), len(root)
    return chosen


def _apply_project(section: dict, project: str | None = None) -> dict:
    """Config efetiva do projeto.

    ``--project`` → ``MAPPER_PROJECT`` → ``.automate.json`` → ``repo_path`` que
    contém o cwd → ``default``.
    """
    projects = section.get("projects")
    if not isinstance(projects, dict) or not projects:
        data = dict(section)
        data.pop("default", None)
        return data

    names = project_names(section)
    available = ", ".join(names)
    chosen = project or _env(PROJECT_ENV)
    if chosen is None:
        marker = _marker_project()
        chosen = marker if marker in projects else None
    if chosen is None:
        base_dir = os.path.dirname(os.path.abspath(section.get("_path") or ""))
        chosen = _cwd_project(projects, base=base_dir or None) or section.get("default")
    if not chosen:
        raise ConfigError(
            "a seção 'mapper' declara vários projetos; informe --project NOME "
            f"(disponíveis: {available}) ou defina 'default'"
        )
    chosen = str(chosen)
    if chosen not in projects:
        raise ConfigError(f"projeto desconhecido: {chosen} (disponíveis: {available})")

    entry = projects[chosen] if isinstance(projects[chosen], dict) else {}
    base = {key: value for key, value in section.items() if key != "projects"}
    base.pop("default", None)
    data = _deep_merge(base, entry)
    data["_project"] = chosen
    # Sem workspace explícito, cada projeto ganha <workspace base>/<slug>.
    if not entry.get("workspace"):
        data["workspace"] = _default_project_workspace(section, chosen)
    return data


def project_overview(path: str | None = None) -> dict:
    """Resumo dos projetos declarados (base + overlay), sem escolher um."""
    section = _load_section(path)
    projects = section.get("projects")
    projects = projects if isinstance(projects, dict) else {}
    default = section.get("default") or (DEFAULT_PROJECT if not projects else "")
    return {
        "path": section.get("_path"),
        "default": str(default),
        "projects": {
            name: {
                "workspace": entry.get("workspace")
                or _default_project_workspace(section, name),
                "repo_path": (entry.get("legacy") or {}).get("repo_path"),
                "stack": (entry.get("legacy") or {}).get("stack"),
            }
            for name, entry in sorted(projects.items())
            if isinstance(entry, dict)
        },
    }


def load_config(path: str | None = None, project: str | None = None) -> dict:
    """Config efetiva: seção carregada + projeto resolvido (se houver)."""
    return _apply_project(_load_section(path), project)


def _base_dir(config: dict) -> str:
    return os.path.dirname(os.path.abspath(config.get("_path") or default_config_path()))


def resolve_path(config: dict, value: str | None) -> str | None:
    """Resolve caminhos relativos ao diretório do arquivo de configuração."""
    if not value:
        return value
    if os.path.isabs(value):
        return os.path.abspath(value)
    return os.path.abspath(os.path.join(_base_dir(config), value))


def get_workspace(config: dict) -> str:
    workspace = config.get("workspace")
    if not workspace:
        raise ConfigError("campo 'workspace' ausente na configuração do mapper")
    workspace = resolve_path(config, workspace)
    os.makedirs(workspace, exist_ok=True)
    return workspace


def get_output(config: dict) -> dict:
    return config.get("output") or {}


def get_tool(config: dict, *keys: str) -> str | None:
    node = config.get("tools") or {}
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
        if node is None:
            return None
    return node


def get_tool_path(config: dict, *keys: str) -> str | None:
    """Como get_tool, mas resolve caminhos relativos ao arquivo de config."""
    value = get_tool(config, *keys)
    if not value:
        return value
    if os.path.isabs(value) or "/" in value or "\\" in value or value.lower().endswith(".exe"):
        return resolve_path(config, value)
    return value


def get_legacy(config: dict, key: str, default=None):
    return (config.get("legacy") or {}).get(key, default)


def get_legacy_path(config: dict, key: str, default=None):
    return resolve_path(config, get_legacy(config, key, default))
