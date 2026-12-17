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
# Escrita (``install --<flag>`` e ``config --set``)
# ---------------------------------------------------------------------------
# Chaves cujo valor é um caminho: normalizadas para absolutas antes de gravar.
_PATH_KEYS = {
    "workspace",
    "legacy.repo_path",
    "legacy.schema_dump",
}


def _is_path_key(path: str) -> bool:
    """Chaves de caminho, incluindo ``legacy.databases.<nome>.schema_dump``."""
    return path in _PATH_KEYS or (
        path.startswith("legacy.databases.") and path.endswith(".schema_dump")
    )


def _check_key(key: str) -> str:
    """Valida um caminho pontuado (``legacy.repo_path``)."""
    key = str(key or "").strip()
    if not key or any(not part.strip() for part in key.split(".")):
        raise ConfigError(f"chave inválida: {key!r} (use chave.subchave)")
    return key


def merge_values(entries) -> dict:
    """``[(chave, valor)]`` -> dicionário aninhado (a última chave vence)."""
    result: dict = {}
    for key, value in entries:
        parts = _check_key(key).split(".")
        node = result
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
    return result


def parse_assignment(text: str) -> tuple[str, object]:
    """``legacy.stack=python`` -> ``("legacy.stack", "python")``.

    O valor passa por ``json.loads``; o que não for JSON válido continua string
    (assim ``true``/``3``/``[".go"]`` viram tipos e ``C:\\x`` continua caminho).
    """
    key, separator, raw = str(text).partition("=")
    if not separator or not key.strip():
        raise ConfigError(f"use chave=valor em --set (recebido {text!r})")
    key = _check_key(key)
    value = raw.strip()
    if _is_path_key(key) and value:
        value = os.path.abspath(os.path.expanduser(value))
    try:
        return key, json.loads(value)
    except ValueError:
        return key, value


def _normalize_paths(values: dict, prefix: str = "") -> dict:
    """Normaliza as chaves de caminho conhecidas (``workspace``, ``legacy.*``)."""
    result = {}
    for key, value in values.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if _is_path_key(path) and isinstance(value, str) and value:
            result[key] = os.path.abspath(os.path.expanduser(value))
        elif isinstance(value, dict):
            result[key] = _normalize_paths(value, path)
        else:
            result[key] = value
    return result


def parse_values(text: str) -> dict:
    """``--set`` aceita ``chave=valor`` ou um objeto JSON com a forma da seção."""
    raw = str(text or "").strip()
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ConfigError(f"--set com JSON inválido: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError("--set com JSON exige um objeto")
        return _normalize_paths(data)
    key, value = parse_assignment(raw)
    return merge_values([(key, value)])


def write_section(values: dict, path: str | None = None, force: bool = False) -> str:
    """Grava ``values`` na seção ``mapper`` e devolve o arquivo alterado.

    Sem ``path`` (ou com o ``automate.json`` da raiz) a escrita vai para o
    overlay ``automate.local.json``. Com um ``.json`` explícito, o próprio
    arquivo é atualizado. YAML legado é somente leitura. Sem ``force``, uma
    seção já preenchida é preservada.
    """
    target = str(path or _root_config_path())
    if target.lower().endswith((".yaml", ".yml")):
        raise ConfigError(
            "configuração YAML legada é somente leitura; grave a seção 'mapper' "
            f"do automate.json (recebido {target})"
        )

    if _is_root_config(target):
        from automate.packs.config import set_section

        overlay, _written = set_section(
            "mapper", dict(values), path=target, force=force
        )
        return str(overlay)

    data = _read_json(target) or {}
    section = data.get("mapper")
    if isinstance(section, dict):
        if section and not force:
            return os.path.abspath(target)
        data["mapper"] = _deep_merge(section, dict(values))
    elif "workspace" in data or "legacy" in data:
        if not force:
            return os.path.abspath(target)
        data = _deep_merge(data, dict(values))
    else:
        data["mapper"] = _deep_merge({}, dict(values))
    os.makedirs(os.path.dirname(os.path.abspath(target)) or ".", exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return os.path.abspath(target)


def get_value(config: dict, key: str):
    """Valor de um caminho pontuado na config efetiva."""
    node = config
    for part in _check_key(key).split("."):
        if not isinstance(node, dict) or part not in node:
            raise ConfigError(f"chave não encontrada: {key}")
        node = node[part]
    return node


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


def _cwd_child_projects(
    projects: dict, base: str | None = None, start: str | None = None
) -> list[str]:
    """Projetos cujos ``repo_path`` estão dentro do cwd (cwd é o diretório pai)."""
    try:
        cwd = _absolute(start or os.getcwd())
    except OSError:
        return []
    found: list[str] = []
    for name, entry in projects.items():
        if not isinstance(entry, dict):
            continue
        repo = (entry.get("legacy") or {}).get("repo_path")
        if not repo:
            continue
        root = _absolute(repo, base)
        if root != cwd and _is_within(root, cwd):
            found.append(str(name))
    return found


def _apply_project(section: dict, project: str | None = None) -> dict:
    """Config efetiva do projeto.

    ``--project`` → ``MAPPER_PROJECT`` → ``.automate.json`` → ``repo_path`` que
    contém o cwd → ``default``. Quando o cwd é o diretório pai de vários
    projetos cadastrados, exige uma escolha explícita em vez de usar o default.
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
        chosen = _cwd_project(projects, base=base_dir or None)
        if chosen is None:
            children = _cwd_child_projects(projects, base=base_dir or None)
            if len(children) > 1:
                listed = ", ".join(sorted(children))
                raise ConfigError(
                    f"o diretório atual contém vários projetos mapeados ({listed}); "
                    f"informe --project NOME (disponíveis: {available}) ou crie "
                    "um .automate.json"
                )
            if len(children) == 1:
                chosen = children[0]
    if chosen is None:
        chosen = section.get("default")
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
