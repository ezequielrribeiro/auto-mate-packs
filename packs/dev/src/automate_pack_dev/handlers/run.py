"""``/dev run``: executa tasks do ``runfile.py``."""

from __future__ import annotations

import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

from automate.run.api import get_registry
from automate.run.context import RunContext
from automate.run.loader import load_runfile

INIT_TEMPLATE = '''from automate.run import task, src, dest, series, parallel, watch, cmd


@task
def clean():
    """Remove artefatos de build"""
    import shutil
    for d in ["dist", "build"]:
        shutil.rmtree(d, ignore_errors=True)


@task
def build():
    """Compila arquivos para dist"""
    return src("src/**/*").pipe(dest("dist"))


@task(deps=["clean"])
def rebuild():
    """Clean + build em sequencia"""
    return series(clean, build)


@task
def dev():
    """Watch mode"""
    watch("src/**/*", build)


@task
def up():
    """Sobe ambiente via CLI"""
    cmd("/docker env start --env dev")


@task
def down():
    """Desce ambiente via CLI"""
    cmd("/docker env stop --env dev")


@task
def default():
    """Task padrao (executada com /dev run)"""
    return build()
'''

_USAGE = (
    "[run] [--task <nome>] [--watch] [--watch-background] [--watch-pattern <glob>]...\n"
    "       [--dry-run] [--continue] [--json] [--cwd <dir>] [--runfile <arquivo>]\n"
    "       [--no-cache] [--force] [--subprocess] [--option chave=valor]...\n"
    "       list [--json]\n"
    "       init"
)

_FLAGS = {
    "watch",
    "watch-background",
    "dry-run",
    "continue",
    "json",
    "no-cache",
    "force",
    "subprocess",
}
_VALUES = {
    "task",
    "watch-pattern",
    "cwd",
    "runfile",
    "option",
    "param",
    "workspaces",
    "filter",
    "cache-dir",
}


class _ArgError(ValueError):
    def __init__(self, message: str, kind: str = "invalid_value"):
        super().__init__(message)
        self.kind = kind


def run(pack, argv):
    try:
        options = _parse(argv)
    except _ArgError as exc:
        print(f"[red]{exc}[/red]")
        return False, {"error": str(exc), "kind": exc.kind}

    previous = Path.cwd()
    cwd = options["cwd"]
    if cwd:
        target = Path(cwd)
        if not target.is_absolute():
            target = previous / target
        if not target.is_dir():
            return False, {"error": f"diretório inexistente: {cwd}", "kind": "invalid_value"}
        os.chdir(target)

    try:
        if options["action"] == "init":
            return _init_runfile()

        if options["action"] == "run" and options["workspaces"]:
            if options["watch"]:
                return False, {
                    "error": "--workspaces não combina com --watch",
                    "kind": "invalid_value",
                }
            return _run_workspaces(argv, options)

        if (
            options["action"] == "run"
            and options["watch_background"]
            and os.environ.get("AUTOMATE_WATCH_CHILD") != "1"
        ):
            return _run_watch_background(argv, options)

        if options["action"] == "run" and options["subprocess"]:
            if os.environ.get("AUTOMATE_RUN_CHILD") != "1":
                return _run_subprocess(argv, options)

        if options["action"] == "list":
            return _list_tasks(
                getattr(pack.context, "executor", None),
                options["runfile"],
                json_output=options["json"],
                filter_pattern=options["filter"],
            )

        return _run_task(
            getattr(pack.context, "executor", None),
            options["task"],
            options=options["task_options"],
            runfile=options["runfile"],
            watch=options["watch"],
            watch_background=options["watch_background"],
            watch_patterns=options["watch_patterns"],
            dry_run=options["dry_run"],
            continue_on_error=options["continue"],
            json_output=options["json"],
            no_cache=options["no_cache"],
            force=options["force"],
            cache_dir=options["cache_dir"],
        )
    finally:
        if cwd:
            os.chdir(previous)


def _parse(argv: list[str]) -> dict:
    args = list(argv)
    action = "run"

    if args and not args[0].startswith("-"):
        first = args.pop(0)
        if first in ("run", "list", "init"):
            action = first
        else:
            raise _ArgError(
                f"argumento inesperado: {first} (use --task {first})",
                kind="invalid_action",
            )

    values = {
        "action": action,
        "task": "default",
        "watch": False,
        "watch_background": False,
        "watch_patterns": [],
        "dry_run": False,
        "continue": False,
        "json": False,
        "cwd": None,
        "runfile": None,
        "workspaces": None,
        "filter": None,
        "cache_dir": None,
        "no_cache": False,
        "force": False,
        "subprocess": False,
        "task_options": {},
    }

    index = 0
    while index < len(args):
        token = args[index]
        if token == "--":
            rest = args[index + 1 :]
            if rest:
                raise _ArgError(f"argumento inesperado: {rest[0]}", kind="unexpected_argument")
            break
        if not token.startswith("--"):
            raise _ArgError(f"argumento inesperado: {token}", kind="unexpected_argument")
        if token == "--":
            break

        name, equals, inline = token[2:].partition("=")
        negative = False
        if name.startswith("no-") and name[3:] in _FLAGS:
            name = name[3:]
            negative = True

        if name in _FLAGS:
            if equals:
                value = inline.strip().lower() in ("1", "true", "yes", "on", "y")
            else:
                value = not negative
            key = name.replace("-", "_")
            values[key] = value
            index += 1
            continue

        if name in _VALUES:
            if equals:
                value = inline
            else:
                index += 1
                if index >= len(args) or args[index].startswith("--"):
                    raise _ArgError(f"valor ausente para --{name}", kind="missing_value")
                value = args[index]
            if name == "task":
                values["task"] = value
            elif name == "watch-pattern":
                values["watch_patterns"].append(value)
            elif name == "cwd":
                values["cwd"] = value
            elif name == "runfile":
                values["runfile"] = value
            elif name == "workspaces":
                values["workspaces"] = value
            elif name == "filter":
                values["filter"] = value
            elif name == "cache-dir":
                values["cache_dir"] = value
            elif name in ("option", "param"):
                key, sep, val = str(value).partition("=")
                if not sep or not key:
                    raise _ArgError(
                        f"--{name} espera chave=valor: {value!r}", kind="invalid_value"
                    )
                values["task_options"][key] = val
            index += 1
            continue

        # Opção específica da task: --env prod, --env=prod, --force=false.
        key = name.replace("-", "_")
        if equals:
            values["task_options"][key] = inline
        elif index + 1 < len(args) and not args[index + 1].startswith("--"):
            index += 1
            values["task_options"][key] = args[index]
        else:
            values["task_options"][key] = not negative
        index += 1

    if values["watch_background"]:
        values["watch"] = True
    return values


def _watch_argv(argv: list[str]) -> list[str]:
    """Argumentos do filho de watch: sem watch/cwd/subprocess, com --watch."""
    clean: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--cwd":
            index += 2
            continue
        if token.startswith("--cwd="):
            index += 1
            continue
        name = token[2:].partition("=")[0] if token.startswith("--") else ""
        if name in (
            "watch",
            "no-watch",
            "watch-background",
            "no-watch-background",
            "subprocess",
            "no-subprocess",
        ):
            index += 1
            continue
        clean.append(token)
        index += 1
    clean.append("--watch")
    return clean


def _spawn_watch_process(argv: list[str], options: dict) -> dict:
    """Inicia o watch em processo destacado (sobrevive ao fim do CLI)."""
    import re
    import time

    from automate.api import pack_state_dir

    clean = _watch_argv(argv)
    command = [sys.executable, "-m", "automate", "dev", "run", *clean]
    task = str(options.get("task") or "task")
    safe_task = re.sub(r"[^A-Za-z0-9_.-]+", "_", task).strip("._") or "task"
    log_dir = pack_state_dir("dev") / "watch"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{safe_task}-{os.getpid()}-{int(time.time() * 1000)}.log"
    env = os.environ.copy()
    env["AUTOMATE_WATCH_CHILD"] = "1"
    env.pop("AUTOMATE_RUN_CHILD", None)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kwargs["start_new_session"] = True
    with log_path.open("ab") as handle:
        process = subprocess.Popen(
            command,
            cwd=str(Path.cwd()),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            close_fds=True,
            **kwargs,
        )
    return {
        "running": True,
        "background": True,
        "pid": process.pid,
        "log": str(log_path),
        "tasks": [task],
    }


def _run_watch_background(argv: list[str], options: dict):
    try:
        info = _spawn_watch_process(argv, options)
    except OSError as exc:
        print(f"[red]falha ao iniciar watch em segundo plano: {exc}[/red]")
        return False, {"error": str(exc), "task": options["task"]}
    data = {"task": options["task"], "watch": info}
    if options["json"]:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(
            f"[cyan]watch em segundo plano:[/cyan] PID {info['pid']} "
            f"(log: {info['log']})"
        )
    return True, data


def _list_tasks(
    executor, runfile=None, *, json_output: bool = False, filter_pattern: str | None = None
):
    loaded = load_runfile(executor, runfile)
    if not loaded:
        print("[yellow]Nenhum runfile.py encontrado[/yellow]")
        print("Crie um com: /dev run init")
        return False, {"error": "runfile não encontrado"}

    registry = get_registry()
    tasks = registry.all()

    details = []
    for name, task_def in sorted(tasks.items()):
        details.append(
            {
                "name": name,
                "description": task_def.description,
                "deps": list(task_def.deps),
                "options": {
                    key: {
                        "type": option.type,
                        "required": option.required,
                        "default": option.default_value() if option.has_default else None,
                    }
                    for key, option in task_def.options.items()
                },
                "inputs": list(task_def.inputs),
                "outputs": list(task_def.outputs),
                "retries": task_def.retries,
                "timeout": task_def.timeout,
            }
        )

    if filter_pattern:
        details = [
            item for item in details if fnmatch.fnmatch(item["name"], filter_pattern)
        ]

    names = sorted(item["name"] for item in details)
    if json_output:
        print(json.dumps({"tasks": details}, indent=2, ensure_ascii=False))
        return True, {"tasks": names, "details": details}

    if not details:
        print("[yellow]Nenhuma task registrada no runfile.py[/yellow]")
        return True, {"tasks": [], "details": []}

    print("[green]Tasks disponiveis:[/green]")
    for item in details:
        deps = f" [deps: {', '.join(item['deps'])}]" if item["deps"] else ""
        desc = f" — {item['description']}" if item["description"] else ""
        print(f"  {item['name']}{deps}{desc}")

    return True, {"tasks": names, "details": details}


def _run_task(
    executor,
    task_name,
    *,
    options=None,
    runfile=None,
    watch=False,
    watch_background=False,
    watch_patterns=None,
    dry_run=False,
    continue_on_error=False,
    json_output=False,
    no_cache=False,
    force=False,
    cache_dir=None,
):
    loaded = load_runfile(executor, runfile)
    if not loaded:
        print("[red]Arquivo runfile.py nao encontrado[/red]")
        print("Crie um com: /dev run init")
        return False, {"error": "runfile não encontrado"}

    registry = get_registry()
    task_def = registry.get(task_name)
    if task_def is None:
        print(f"[red]Task '{task_name}' nao encontrada[/red]")
        print()
        _list_tasks(executor, runfile)
        return False, {"error": f"task '{task_name}' não encontrada"}

    allowed, reason = _task_allowed(task_name)
    if not allowed:
        message = f"task '{task_name}' bloqueada pela configuração: {reason}"
        print(f"[red]{message}[/red]")
        return False, {"error": message, "kind": "task_denied", "task": task_name}

    try:
        resolved_options = task_def.coerce_options(options or {})
    except ValueError as exc:
        print(f"[red]{exc}[/red]")
        return False, {"error": str(exc), "kind": "invalid_value"}

    cache = None
    if not no_cache:
        from automate.run.cache import TaskCache

        cache_path = (
            Path(cache_dir).expanduser() / "run-cache.json"
            if cache_dir
            else None
        )
        cache = TaskCache(path=cache_path)
        if force:
            cache.invalidate(task_name)

    if not json_output:
        label = "Executando task com watch:" if watch else "Executando task:"
        print(f"[cyan]{label}[/cyan] {task_name}")

    from automate.run.events import CompositeSink, JsonlEventLogger

    logger = JsonlEventLogger()
    event_sink = CompositeSink(logger, _event_sink(json_output))

    context = RunContext(
        registry,
        dry_run=dry_run,
        continue_on_error=continue_on_error,
        options=resolved_options,
        cache=cache,
        event_sink=event_sink,
    )

    from automate.run.context import (
        clear_cancel,
        reset_active_context,
        set_active_context,
    )

    clear_cancel()
    token = set_active_context(context)
    try:
        ok = task_def.run(context)
    except Exception as exc:  # noqa: BLE001 - reportar e devolver falha
        if not json_output:
            print(f"[red]Erro na task '{task_name}': {exc}[/red]")
        return False, {
            "task": task_name,
            "error": str(exc),
            "events": [event.as_dict() for event in context.events],
        }
    finally:
        reset_active_context(token)

    result = {"task": task_name, "run_log": str(logger.path)}
    if json_output:
        result.update(
            {
                "success": bool(ok),
                "events": [event.as_dict() for event in context.events],
                "duration_ms": round(context.elapsed * 1000, 1),
            }
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif not ok:
        print(f"[red]Task '{task_name}' falhou[/red]")

    if not ok:
        return False, result

    if watch:
        from automate.run.watcher import WatchHandle

        patterns = watch_patterns or task_def.inputs or ["**/*"]
        handle = WatchHandle(
            patterns,
            (task_name,),
            ignore=None,
            initial=False,
            registry=registry,
            event_sink=event_sink,
        )
        handle.start(block=not watch_background)
        result["watch"] = handle.status()

    return True, result


def _task_allowed(task_name: str) -> tuple[bool, str]:
    """Aplica ``dev.tasks.allow``/``dev.tasks.deny`` (opt-in)."""
    try:
        from automate.api import pack_config

        node = pack_config("dev")
    except Exception:  # noqa: BLE001 - sem config, não bloqueia
        return True, ""
    tasks = node.get("tasks") if isinstance(node, dict) else None
    if not isinstance(tasks, dict):
        return True, ""

    denied = tasks.get("deny") or []
    if isinstance(denied, str):
        denied = [denied]
    for pattern in denied:
        if fnmatch.fnmatch(task_name, str(pattern)):
            return False, f"deny:{pattern}"

    allowed = tasks.get("allow") or []
    if isinstance(allowed, str):
        allowed = [allowed]
    if allowed and not any(fnmatch.fnmatch(task_name, str(pattern)) for pattern in allowed):
        return False, "fora de allow"

    return True, ""


def _event_sink(json_output: bool):
    if json_output:
        return None

    def sink(event):
        if event.status not in ("failed", "retry", "skipped"):
            return
        line = f"[run] {event.task}: {event.status}"
        if event.error:
            line += f" ({event.error})"
        try:
            from automate.packs.progress import publish

            if publish(line):
                return
        except Exception:  # noqa: BLE001
            pass
        print(line)

    return sink


def _strip_args(argv: list[str], names: set[str]) -> list[str]:
    result: list[str] = []
    skip = False
    for token in argv:
        if skip:
            skip = False
            continue
        if token in names:
            skip = True
            continue
        if any(token.startswith(f"{name}=") for name in names):
            continue
        result.append(token)
    return result


def _run_workspaces(argv: list[str], options: dict):
    from automate.run.globs import resolve_files

    cwd = Path.cwd()
    directories = [
        path
        for path in resolve_files(
            options["workspaces"], cwd=cwd, include_dirs=True
        )
        if path.is_dir()
    ]
    if options["filter"]:
        pattern = options["filter"]
        directories = [
            path
            for path in directories
            if fnmatch.fnmatch(path.name, pattern)
            or fnmatch.fnmatch(path.relative_to(cwd).as_posix(), pattern)
        ]

    if not directories:
        return False, {
            "error": f"nenhum workspace encontrado: {options['workspaces']}",
            "kind": "invalid_value",
        }

    clean = _strip_args(
        argv,
        {"--workspaces", "--filter", "--cwd", "--subprocess"},
    )
    results = []
    all_ok = True
    for directory in sorted(directories):
        if not (directory / "runfile.py").is_file():
            continue
        if not options["json"]:
            print(f"[cyan]workspace:[/cyan] {directory.relative_to(cwd)}")
        ok, data = _run_subprocess(
            [*clean, "--cwd", str(directory)],
            {**options, "task": options["task"]},
            quiet=options["json"],
        )
        all_ok = all_ok and ok
        results.append(
            {
                "workspace": directory.relative_to(cwd).as_posix(),
                "success": bool(ok),
                "returncode": data.get("returncode"),
            }
        )

    if not results:
        return False, {
            "error": "nenhum workspace com runfile.py",
            "kind": "invalid_value",
        }

    if options["json"]:
        print(json.dumps({"workspaces": results}, indent=2, ensure_ascii=False))
    return all_ok, {"workspaces": results}


def _run_subprocess(argv: list[str], options: dict, *, quiet: bool = False):
    clean = [item for item in argv if item != "--subprocess"]
    command = [sys.executable, "-m", "automate", "dev", "run", *clean]
    env = os.environ.copy()
    env["AUTOMATE_RUN_CHILD"] = "1"
    try:
        process = subprocess.run(
            command,
            cwd=str(Path.cwd()),
            env=env,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return False, {"error": str(exc), "task": options["task"], "subprocess": True}

    if not quiet:
        if process.stdout:
            print(process.stdout, end="")
        if process.stderr:
            print(process.stderr, end="")
    return process.returncode == 0, {
        "task": options["task"],
        "subprocess": True,
        "returncode": process.returncode,
        "output": process.stdout if quiet else "",
    }


def _init_runfile():
    path = Path.cwd() / "runfile.py"
    if path.exists():
        print(f"[red]runfile.py ja existe em {path}[/red]")
        return False, {"error": "runfile.py já existe", "path": str(path)}

    try:
        path.write_text(INIT_TEMPLATE, encoding="utf-8")
        print(f"[green]runfile.py criado em {path}[/green]")
        return True, {"path": str(path)}
    except Exception as exc:  # noqa: BLE001 - reportar e devolver falha
        print(f"[red]Erro ao criar runfile.py: {exc}[/red]")
        return False, {"error": str(exc)}


__all__ = ["run", "_parse", "_run_task", "_list_tasks", "_USAGE"]
