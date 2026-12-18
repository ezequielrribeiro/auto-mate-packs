"""Operações de ciclo de vida do plugin mapper.

Concentra instalação, preparação da base de conhecimento e diagnóstico.
Tudo fica dentro de ``commands/complements/mapper``:

* ``deps``         - dependências Python do plugin no interpretador do CLI
* ``workspace``    - mapper.yaml (ou harness.yaml legado), knowledge/ e runs/
* ``fixture``      - exemplo-locadora (RotaCar)

O módulo usa apenas a stdlib no import, para que ``/mapper install`` funcione
mesmo antes de as dependências do plugin existirem.
"""

import os
import sys
from pathlib import Path

from automate import paths

from automate_pack_mapper.core.bootstrap import ensure_deps
from .config_template import config_path, write_default_config
from automate_pack_mapper.core.progress import Progress
from automate_pack_mapper.core.runner import run_process
from automate_pack_mapper.core.task_types import TaskResult

PLUGIN_ROOT = Path(__file__).resolve().parent
FIXTURE_ROOT = PLUGIN_ROOT / "fixture" / "exemplo-locadora"


def plugin_root() -> Path:
    return PLUGIN_ROOT


def fixture_root() -> Path:
    return FIXTURE_ROOT


def resolve_config(
    config_path_arg: str | None = None, project: str | None = None
) -> str | None:
    """Arquivo de configuração a usar (o ``--project`` não muda o arquivo)."""
    if config_path_arg:
        return config_path_arg

    for name in ("MAPPER_CONFIG", "HARNESS_CONFIG"):
        env_path = os.environ.get(name)
        if env_path and os.path.isfile(env_path):
            return env_path

    try:
        from automate_pack_mapper.core.config import root_section_exists

        if root_section_exists():
            from automate.packs.config import config_path as root_config_path

            return str(root_config_path())
    except Exception:  # noqa: BLE001 - config raiz é opcional
        pass

    target = config_path(PLUGIN_ROOT)
    if target.is_file():
        return str(target)

    legacy = target.with_name("harness.yaml")
    if legacy.is_file():
        return str(legacy)

    return None


def ensure_config(config_path_arg: str | None = None, force: bool = False) -> str:
    existing = resolve_config(config_path_arg)
    if existing:
        return existing

    return str(write_default_config(PLUGIN_ROOT, force=force))


def _allowed_read_roots() -> list[str]:
    roots: list[str] = []
    try:
        roots.append(os.path.abspath(os.getcwd()))
    except OSError:
        pass
    try:
        roots.append(os.path.abspath(str(paths.state_dir())))
    except Exception:  # noqa: BLE001 - state dir opcional
        pass
    roots.append(os.path.abspath(str(PLUGIN_ROOT)))
    return list(dict.fromkeys(roots))


def _ensure_read_config_path(config_path_arg: str | None) -> None:
    """``--config`` em comandos de leitura: só a config do Auto-Mate ou
    arquivos dentro do diretório atual/state dir/raiz do plugin.

    Evita usar ``/mapper config --config <qualquer JSON/YAML> --get <chave>``
    (comando ``read``) para ler credenciais de outros programas.
    """
    if not config_path_arg:
        return
    from automate_pack_mapper.core.config import ConfigError, _is_root_config

    path = os.path.abspath(os.path.expanduser(str(config_path_arg)))
    try:
        if _is_root_config(path):
            return
    except Exception:  # noqa: BLE001 - config raiz é opcional
        pass
    real = os.path.realpath(path)
    for root in _allowed_read_roots():
        root_real = os.path.realpath(root)
        try:
            if os.path.commonpath([real, root_real]) == root_real:
                return
        except ValueError:
            continue
    raise ConfigError(
        f"--config fora das raízes permitidas para leitura: {config_path_arg} "
        "(use um caminho dentro do diretório atual, do state dir ou a config "
        "do Auto-Mate)"
    )


def config_info(config_path_arg: str | None = None, project: str | None = None) -> dict:
    _ensure_read_config_path(config_path_arg)
    workspace = paths.pack_state_dir("mapper")
    info = {
        "plugin": str(PLUGIN_ROOT),
        "config": resolve_config(config_path_arg) or str(config_path(PLUGIN_ROOT)),
        "workspace": str(workspace),
        "fixture": str(FIXTURE_ROOT),
        "python": sys.executable,
    }
    if project:
        info["project"] = str(project)
    _add_tools_info(info, config_path_arg, project)
    _add_project_info(info, config_path_arg)
    return info


def _add_project_info(info: dict, config_path_arg: str | None = None) -> None:
    """Lista os projetos declarados (e o default) — informativo."""
    try:
        from automate_pack_mapper.core.config import project_overview

        base = config_path_arg or resolve_config(config_path_arg)
        overview = project_overview(base)
    except Exception as exc:  # noqa: BLE001 - config ausente é diagnóstico, não erro
        info.setdefault("project", "default")
        info["projects"] = f"(indisponível: {exc})"
        return

    names = sorted(overview.get("projects") or {})
    info["projects"] = ", ".join(names) or "(seção plana: um projeto)"
    if "default" in overview and overview["default"]:
        info["default_project"] = overview["default"]
    if not info.get("project"):
        info["project"] = overview.get("default") or ("default" if not names else "(omisso)")


def _add_tools_info(
    info: dict, config_path_arg: str | None = None, project: str | None = None
) -> None:
    """Mostra os tools.* resolvidos (best-effort: /mapper config roda sem PyYAML)."""
    try:
        from automate_pack_mapper.core.config import get_tool_path, load_config
    except Exception:  # noqa: BLE001 - dependências do plugin ainda não instaladas
        return

    path = resolve_config(config_path_arg)
    if not path:
        info["tools"] = "(mapper.yaml ainda não gerado)"
        return
    info["config"] = path

    try:
        config = load_config(path, project)
    except Exception as exc:  # noqa: BLE001
        info["tools"] = f"(falha ao ler {path}: {exc})"
        return

    try:
        from types import SimpleNamespace

        from automate_pack_mapper import graphdb
        from automate_pack_mapper.core.config import get_workspace

        info["project"] = str(config.get("_project") or "default")
        info["workspace"] = get_workspace(config)
        ctx = SimpleNamespace(config=config, workspace=get_workspace(config))
        info["graph"] = graphdb.db_path(ctx)
        info["graph_exists"] = os.path.isfile(info["graph"])
    except Exception:  # noqa: BLE001 - informativo
        pass

    for label, keys in (
        ("python", ("python",)),
        ("rg", ("rg",)),
    ):
        value = get_tool_path(config, *keys)
        info[label] = value or "(nao configurado)"
        if value and (
            os.path.isabs(value)
            or "/" in value
            or "\\" in value
            or value.lower().endswith(".exe")
        ):
            info[f"{label}_exists"] = os.path.isfile(value)

    _add_profile_info(info, config)


def _add_profile_info(info: dict, config: dict) -> None:
    """Mostra o perfil de stack efetivo e o estado do esqueleto."""
    import json

    try:
        from .profiles import resolve_profile

        profile = resolve_profile(config)
    except Exception as exc:  # noqa: BLE001
        info["stack"] = f"(falha ao resolver: {exc})"
        return

    info["stack"] = profile.name
    info["stack_label"] = profile.label
    info["db_dialect"] = profile.db_dialect
    info["encoding"] = profile.encoding
    info["extensions"] = ", ".join(sorted(profile.code_extensions)) or "(nenhuma)"
    info["sql_extensions"] = ", ".join(sorted(profile.sql_extensions)) or "(nenhuma)"

    try:
        from .core.databases import database_dialect, normalize_databases

        summaries = []
        for entry in normalize_databases(config):
            parts = [entry["key"]]
            if entry.get("db_name") and entry["db_name"] != entry["key"]:
                parts.append(f"db={entry['db_name']}")
            parts.append(database_dialect(config, entry, profile))
            if entry.get("is_default"):
                parts.append("default")
            summaries.append(" ".join(parts[:1]) + (
                f" ({', '.join(parts[1:])})" if len(parts) > 1 else ""
            ))
        info["databases"] = "; ".join(summaries)
    except Exception:  # noqa: BLE001 - informativo
        pass

    try:
        from automate_pack_mapper.core.config import get_workspace

        workspace = get_workspace(config)
    except Exception:  # noqa: BLE001
        return

    try:
        from .filters import config_excludes

        info["exclude"] = ", ".join(config_excludes(config)) or "(nenhum)"
    except Exception:  # noqa: BLE001 - informativo
        pass

    skeleton = os.path.join(workspace, "knowledge", "skeleton", "project.json")
    if not os.path.isfile(skeleton):
        info["skeleton"] = "(nao gerado)"
        return

    try:
        with open(skeleton, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        info["skeleton"] = f"(falha ao ler: {exc})"
        return

    info["skeleton"] = (
        f"{data.get('files', 0)} arquivo(s), {data.get('symbols', 0)} símbolo(s)"
    )
    info["skeleton_stack"] = data.get("stack") or "(anterior aos perfis)"


def _set_db_env(config_path_arg: str | None, project: str | None = None) -> None:
    for name in ("MAPPER_DB_USER", "HARNESS_DB_USER"):
        os.environ.setdefault(name, "rotacar_read")
    for name in ("MAPPER_DB_PASSWORD", "HARNESS_DB_PASSWORD"):
        os.environ.setdefault(name, "readpass")
    if config_path_arg:
        os.environ["MAPPER_CONFIG"] = str(config_path_arg)
        os.environ["HARNESS_CONFIG"] = str(config_path_arg)
    if project:
        os.environ["MAPPER_PROJECT"] = str(project)


def _powershell(
    script: Path,
    cwd: Path | None = None,
    timeout: float = 900,
    args=(),
    stream=None,
) -> object:
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        *args,
    ]
    return run_process(cmd, cwd=str(cwd) if cwd else None, timeout=timeout, stream=stream)


def _run_task(
    config_path_arg: str,
    task: str,
    params: dict | None = None,
    project: str | None = None,
) -> TaskResult:
    """Executa uma tarefa do catálogo e devolve o resultado dela."""
    if not ensure_deps():
        from automate_pack_mapper.core.bootstrap import hint

        return TaskResult(False, hint(), exit_code=2)

    from automate_pack_mapper.core.catalog import load_tasks
    from automate_pack_mapper.core.engine import MapperEngine

    load_tasks()
    try:
        engine = MapperEngine(
            config_path=config_path_arg,
            interactive=False,
            yes=True,
            sinks=["stdout"],
            project=project,
        )
    except Exception as exc:  # noqa: BLE001 - projeto/config inválidos
        return TaskResult(False, str(exc), exit_code=2)

    _text, status = engine.run(task, params or {}, yes=True)

    return TaskResult(
        success=status == "success",
        summary=f"{task}: {status}",
        details="",
        exit_code=0 if status == "success" else 1,
        status=None if status == "success" else status,
    )


# ---------------------------------------------------------------------------
# install
# ---------------------------------------------------------------------------
def _absolute(value: str) -> str:
    return os.path.abspath(os.path.expanduser(str(value)))


def _section_exists(config_path_arg: str | None = None) -> bool:
    """A seção ``mapper`` já existe (base + overlay)?"""
    from automate_pack_mapper.core.config import _load_section

    try:
        base = config_path_arg or resolve_config(config_path_arg)
        if not base:
            return False
        _load_section(base)
    except Exception:  # noqa: BLE001 - config ausente/incompleta
        return False
    return True


def _write_config(
    config_path_arg: str | None = None,
    force: bool = False,
    project: str | None = None,
    overrides: dict | None = None,
    workspace_abs: str | None = None,
) -> tuple[str, str]:
    """Garante a seção ``mapper`` e aplica ``overrides``, sem apagar ``projects``."""
    from automate_pack_mapper.core.config import project_overview, write_section

    overrides = overrides or {}
    base = config_path_arg or resolve_config(config_path_arg)

    try:
        overview = project_overview(base)
    except Exception:  # noqa: BLE001 - config ausente/incompleta: grava o padrão
        overview = {}

    declared = overview.get("projects") or {}
    exists = bool(overview.get("path")) and _section_exists(config_path_arg)
    if exists and not force and not overrides:
        chosen = f"; projeto: {project}" if project else ""
        return (
            str(overview.get("path")),
            f"seção mapper com {len(declared)} projeto(s) preservada{chosen}",
        )

    path = write_default_config(
        PLUGIN_ROOT,
        force=force,
        workspace=None if project else workspace_abs,
        **({"target_config": config_path_arg} if config_path_arg else {}),
    )

    if overrides:
        values = {"projects": {project: overrides}} if project else overrides
        path = write_section(
            values,
            path=str(path) if config_path_arg else None,
            force=True,
        )

    note = f"projeto: {project}" if project else ""
    if declared:
        note = (
            f"{note}; {len(declared)} projeto(s) preservado(s)"
            if note
            else f"{len(declared)} projeto(s) preservado(s)"
        )
    return str(path), note


def write_config_values(
    text: str,
    config_path_arg: str | None = None,
    project: str | None = None,
) -> dict:
    """``config --set``: grava uma atribuição ou um objeto JSON."""
    from automate_pack_mapper.core.config import parse_values, write_section

    values = parse_values(text)
    if not _section_exists(config_path_arg):
        write_default_config(
            PLUGIN_ROOT,
            **({"target_config": config_path_arg} if config_path_arg else {}),
        )
    target = write_section(
        values,
        path=str(config_path_arg) if config_path_arg else None,
        force=True,
    )
    return {"config": target, "set": values}


def read_config_value(
    key: str,
    config_path_arg: str | None = None,
    project: str | None = None,
) -> dict:
    """``config --get``: valor de um caminho pontuado na config efetiva."""
    from automate_pack_mapper.core.config import get_value, load_config

    _ensure_read_config_path(config_path_arg)
    config = load_config(config_path_arg, project)
    return {"key": key, "value": get_value(config, key)}


def _install_overrides(
    workspace: str | None = None,
    repo: str | None = None,
    stack: str | None = None,
    encoding: str | None = None,
    db_name: str | None = None,
    db_container: str | None = None,
    app_container: str | None = None,
    schema_dump: str | None = None,
    database: str | None = None,
    db_dialect: str | None = None,
) -> dict:
    """Flags do ``install`` -> seção ``mapper`` (só o que foi informado)."""
    legacy: dict = {}
    if repo:
        legacy["repo_path"] = _absolute(repo)
    if stack:
        legacy["stack"] = str(stack)
    if encoding:
        legacy["encoding"] = str(encoding)
    if app_container:
        legacy["app_container"] = str(app_container)

    db_values: dict = {}
    if db_name:
        db_values["db_name"] = str(db_name)
    if db_container:
        db_values["db_container"] = str(db_container)
    if schema_dump:
        db_values["schema_dump"] = _absolute(schema_dump)
    if db_dialect:
        db_values["db_dialect"] = str(db_dialect)

    if database:
        legacy["databases"] = {str(database): db_values}
    else:
        legacy.update(db_values)

    values: dict = {}
    if legacy:
        values["legacy"] = legacy
    if workspace:
        values["workspace"] = _absolute(workspace)
    return values


def install(
    force: bool = False,
    skip_docker: bool = False,
    check_only: bool = False,
    python_exe: str | None = None,
    config_path_arg: str | None = None,
    project: str | None = None,
    workspace: str | None = None,
    repo: str | None = None,
    stack: str | None = None,
    encoding: str | None = None,
    db_name: str | None = None,
    db_container: str | None = None,
    app_container: str | None = None,
    schema_dump: str | None = None,
    database: str | None = None,
    db_dialect: str | None = None,
) -> TaskResult:
    script = PLUGIN_ROOT / "install.ps1"
    if not script.is_file():
        return TaskResult(False, f"instalador não encontrado: {script}", exit_code=2)

    args = ["-HostPython", sys.executable]
    if force:
        args.append("-ForceConfig")
    if skip_docker:
        args.append("-SkipDocker")
    if check_only:
        args.append("-CheckOnly")
    if python_exe:
        args.extend(["-PythonExe", str(python_exe)])

    # O install.ps1 pode demorar (clones + pip); o log fica no workspace e as
    # linhas são publicadas em tempo real (stderr na CLI, RichLog na TUI).
    progress = Progress(
        "install",
        log_path=str(PLUGIN_ROOT / "workspace" / "install.log"),
    )
    progress.start("executando install.ps1")

    result = _powershell(
        script,
        cwd=PLUGIN_ROOT,
        timeout=3600,
        args=args,
        stream=progress.log,
    )
    if getattr(result, "timed_out", False):
        progress.finish("timeout")
        return TaskResult(
            False,
            "instalação: timeout",
            details=getattr(result, "combined", ""),
            exit_code=124,
            status="timeout",
        )

    ok = result.exit_code == 0
    if ok and not check_only:
        overrides = _install_overrides(
            workspace=workspace,
            repo=repo,
            stack=stack,
            encoding=encoding,
            db_name=db_name,
            db_container=db_container,
            app_container=app_container,
            schema_dump=schema_dump,
            database=database,
            db_dialect=db_dialect,
        )
        target, note = _write_config(
            config_path_arg,
            force=force,
            project=project,
            overrides=overrides,
            workspace_abs=_absolute(workspace) if workspace else None,
        )
        details = getattr(result, "combined", "")
        details = (details + f"\nconfig: {target}").strip()
        if note:
            details = f"{details}\n{note}"
    else:
        details = getattr(result, "combined", "")

    if check_only:
        progress.finish("verificação concluída" if ok else "falha na verificação")
        summary = "dependências OK (check-only)" if ok else "falha na verificação das dependências"
    else:
        progress.finish("plugin instalado" if ok else "falha na instalação")
        summary = "plugin instalado" if ok else "falha na instalação do plugin"

    return TaskResult(
        ok,
        summary,
        details=details,
        exit_code=result.exit_code,
    )


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------
def prepare(
    full: bool = False,
    config_path_arg: str | None = None,
    project: str | None = None,
) -> TaskResult:
    config = ensure_config(config_path_arg)
    _set_db_env(config, project)

    # O esqueleto vem antes do db:links: é ele que resolve o símbolo
    # (função/método) de cada ocorrência de SQL.
    tasks = [
        ("db:snapshot", {}),
        ("code:skeleton", {"full": full}),
        ("db:links", {}),
    ]

    details: list[str] = []
    progress = Progress("prepare", log_path=str(PLUGIN_ROOT / "workspace" / "prepare.log"))
    progress.start(f"base de conhecimento: {len(tasks)} etapa(s)")

    warnings = 0
    for task, params in tasks:
        progress.log(f"executando {task}")
        result = _run_task(config, task, params, project)
        if not result.success:
            if task == "db:snapshot" and not params.get("database"):
                warnings += 1
                note = f"{task}: ignorado ({result.summary})"
                details.append(note)
                progress.log(note)
                continue
            details.append(result.summary)
            progress.finish(f"interrompido em {task}")
            return TaskResult(
                False,
                f"preparação interrompida em {task}",
                details="\n".join(details),
                exit_code=result.exit_code,
                status=result.status,
            )
        details.append(result.summary)
        progress.log(f"{task}: {result.summary}")

    progress.finish("base de conhecimento preparada")
    summary = "base de conhecimento preparada"
    if warnings:
        summary += f" ({warnings} aviso(s) de banco)"
    return TaskResult(True, summary, details="\n".join(details))


# ---------------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------------
def projects(config_path_arg: str | None = None) -> TaskResult:
    """Lista os projetos da seção ``mapper.projects`` (ou a seção plana)."""
    from automate_pack_mapper.core.config import ConfigError, project_overview

    try:
        _ensure_read_config_path(config_path_arg)
    except ConfigError as exc:
        return TaskResult(False, str(exc), exit_code=3, status="denied")
    path = config_path_arg or resolve_config(config_path_arg)
    try:
        overview = project_overview(path)
    except Exception as exc:  # noqa: BLE001 - config ausente/incompleta
        return TaskResult(False, str(exc), exit_code=2)

    declared = overview.get("projects") or {}
    if not declared:
        return TaskResult(
            True,
            "seção plana: um projeto (sem mapper.projects)",
            details=f"config: {overview.get('path')}",
        )

    detail = [f"config: {overview.get('path')}", f"default: {overview.get('default') or '(omisso)'}"]
    detail.append("")
    for name, entry in declared.items():
        marker = "*" if overview.get("default") == name else " "
        detail.append(
            f"{marker} {name}: {entry.get('repo_path') or '(sem repo_path)'} | "
            f"stack: {entry.get('stack') or 'php-mysql'} | "
            f"workspace: {entry.get('workspace')}"
        )
    return TaskResult(True, f"{len(declared)} projeto(s)", details="\n".join(detail))



