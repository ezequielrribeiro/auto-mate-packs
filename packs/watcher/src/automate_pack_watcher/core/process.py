"""Ciclo de vida dos observadores: start, stop, status e foreground."""

from __future__ import annotations

import glob
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass

from automate.packs.config import load_config
from automate.mcp import runner

from . import config as watcher_config
from .config import Settings, SourceConfig, WatcherConfigError, instance_paths
from .executor import Executor
from .logs import EventLogger, now_iso
from .loop import LoopSummary, WatcherLoop
from .sources import build_source, clipboard_available
from .state import ObserverState, read_json, remove, tail, write_json


@dataclass
class StartResult:
    action: str
    success: bool
    message: str
    name: str
    pid: int = 0
    log: str = ""
    running: bool = False
    foreground: bool = False
    summary: LoopSummary | None = None

    def to_dict(self) -> dict:
        data = {
            "action": self.action,
            "name": self.name,
            "pid": self.pid,
            "log": self.log,
            "running": self.running,
            "message": self.message,
        }
        if self.summary is not None:
            data.update(
                {
                    "cycles": self.summary.cycles,
                    "processed": self.summary.processed,
                    "errors": self.summary.errors,
                    "skipped": self.summary.skipped,
                    "stop_reason": self.summary.stop_reason,
                }
            )
        return data


@dataclass
class StopResult:
    name: str
    success: bool
    message: str
    pid: int = 0
    running: bool = False

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "pid": self.pid,
            "running": self.running,
            "message": self.message,
        }


@dataclass
class InstanceStatus:
    name: str
    type: str
    running: bool
    pid: int
    stop_pending: bool
    state: ObserverState
    log: str
    err: str
    tail: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "type": self.type,
            "running": self.running,
            "pid": self.pid,
            "stop_pending": self.stop_pending,
            "state": self.state.to_dict(),
            "log": self.log,
            "err": self.err,
        }


# ---------------------------------------------------------------------------
# PID e processos
# ---------------------------------------------------------------------------
def _python() -> str:
    explicit = os.environ.get("AUTOMATE_PYTHON")
    if explicit:
        return explicit
    if os.name == "nt":
        candidate = os.path.join(runner.ROOT, ".venv", "Scripts", "python.exe")
    else:
        candidate = os.path.join(runner.ROOT, ".venv", "bin", "python")
    return candidate if os.path.isfile(candidate) else sys.executable


def _daemon_env() -> dict[str, str]:
    """Ambiente do daemon com o pacote importável, independente do cwd.

    O descobridor de packs adiciona o ``src`` ao ``sys.path`` do processo pai,
    mas o filho não herda isso. Sem o ``PYTHONPATH``, ``python -m
    automate_pack_watcher.core.daemon`` falha quando o cwd não tem o pacote
    instalado (por exemplo, rodando a skill a partir de outro diretório).
    """
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("AUTOMATE_NO_CLIPBOARD", None)
    source_root = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        os.pathsep.join([source_root, existing]) if existing else source_root
    )
    return env


def read_pid(path: str) -> int:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return 0


def write_pid(path: str, pid: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(int(pid)))


def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        output = completed.stdout or ""
        return f'"{pid}"' in output or f",{pid}," in output
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def pid_command(pid: int) -> str:
    if not pid:
        return ""
    if os.name == "nt":
        try:
            completed = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f'(Get-CimInstance Win32_Process -Filter "ProcessId={pid}").CommandLine',
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return (completed.stdout or "").strip()
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            return handle.read().replace(b"\x00", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


def _is_watcher_process(pid: int) -> bool:
    command = pid_command(pid)
    return any(
        marker in command
        for marker in ("automate_pack_watcher.core.daemon", "watcher_core.daemon")
    )


def _kill(pid: int) -> bool:
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        output = ((completed.stdout or "") + (completed.stderr or "")).lower()
        return completed.returncode == 0 or "not found" in output or "não encontrado" in output
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.time() + 3
    while time.time() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
        return True
    except OSError:
        return False


def _wait_dead(pid: int, timeout: float) -> bool:
    deadline = time.time() + max(0.0, float(timeout))
    while time.time() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.1)
    return not pid_alive(pid)


# ---------------------------------------------------------------------------
# Validação e limpeza
# ---------------------------------------------------------------------------
def check_source(source: SourceConfig) -> str | None:
    if source.is_clipboard:
        ok, error = clipboard_available()
        return None if ok else error
    if source.is_folder:
        if not source.path:
            return "a fonte não tem path configurado"
        if not os.path.isdir(source.path):
            return f"pasta inexistente: {source.path}"
        return None
    return f"tipo de fonte desconhecido: {source.type}"


def _cleanup(name: str, settings: Settings, *, spec: bool = True) -> None:
    paths = instance_paths(settings, name)
    remove(paths["pid"])
    remove(paths["stop"])
    if spec:
        remove(paths["spec"])


def _update_stopped(settings: Settings, name: str, reason: str = "stop") -> None:
    paths = instance_paths(settings, name)
    data = read_json(paths["state_file"], {})
    state = ObserverState.from_dict(data)
    state.name = state.name or name
    state.running = False
    state.finished_at = now_iso()
    state.stop_reason = reason
    write_json(paths["state_file"], state.to_dict())


# ---------------------------------------------------------------------------
# start
# ---------------------------------------------------------------------------
def _spec(source: SourceConfig, settings: Settings, max_cycles: int, dry_run: bool) -> dict:
    return {
        "version": 1,
        "created_at": now_iso(),
        "max_cycles": max(0, int(max_cycles or 0)),
        "dry_run": bool(dry_run),
        "source": watcher_config.source_to_dict(source),
        "settings": watcher_config.settings_to_dict(settings),
    }


def start(
    source: SourceConfig,
    settings: Settings,
    *,
    max_cycles: int = 0,
    dry_run: bool = False,
    timeout: float = 5.0,
) -> StartResult:
    watcher_config.ensure_dirs(settings)
    paths = instance_paths(settings, source.name)
    current = read_pid(paths["pid"])
    if current and pid_alive(current):
        return StartResult(
            action="start",
            success=True,
            message=f"watcher {source.name} já está rodando (PID {current})",
            name=source.name,
            pid=current,
            log=paths["log"],
            running=True,
        )

    error = check_source(source)
    if error:
        return StartResult(
            action="start",
            success=False,
            message=error,
            name=source.name,
            log=paths["log"],
        )

    remove(paths["pid"])
    remove(paths["stop"])
    write_json(
        paths["spec"], _spec(source, settings, max_cycles, dry_run)
    )

    command = [
        _python(),
        "-m",
        "automate_pack_watcher.core.daemon",
        "--spec",
        paths["spec"],
    ]
    env = _daemon_env()
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    else:
        kwargs["start_new_session"] = True

    try:
        stdout = open(paths["log"], "a", encoding="utf-8")
        stderr = open(paths["err"], "a", encoding="utf-8")
    except OSError as exc:
        remove(paths["spec"])
        return StartResult(
            action="start",
            success=False,
            message=f"falha ao abrir os logs: {exc}",
            name=source.name,
            log=paths["log"],
        )

    try:
        process = subprocess.Popen(
            command,
            cwd=runner.ROOT,
            stdout=stdout,
            stderr=stderr,
            env=env,
            **kwargs,
        )
    except OSError as exc:
        remove(paths["spec"])
        return StartResult(
            action="start",
            success=False,
            message=f"falha ao iniciar o watcher: {exc}",
            name=source.name,
            log=paths["log"],
        )
    finally:
        stdout.close()
        stderr.close()

    deadline = time.time() + max(0.5, float(timeout))
    pid = 0
    while time.time() < deadline:
        if process.poll() is not None:
            break
        pid = read_pid(paths["pid"])
        if pid and pid_alive(pid):
            break
        time.sleep(0.05)

    if process.poll() is not None:
        state = ObserverState.from_dict(read_json(paths["state_file"], {}))
        if state.finished_at and not str(state.stop_reason).lower().startswith("erro"):
            summary = LoopSummary(
                name=source.name,
                type=source.type,
                cycles=state.cycles,
                processed=state.processed,
                errors=state.errors,
                skipped=state.skipped,
                stop_reason=state.stop_reason or "finalizado",
                started_at=state.started_at,
                finished_at=state.finished_at,
            )
            _cleanup(source.name, settings)
            return StartResult(
                action="start",
                success=True,
                message=(
                    f"watcher {source.name} encerrou após "
                    f"{summary.cycles} ciclo(s): {summary.stop_reason}"
                ),
                name=source.name,
                pid=state.pid,
                log=paths["log"],
                running=False,
                summary=summary,
            )
        detail = tail(paths["err"], 20) or tail(paths["log"], 20)
        if state.stop_reason:
            detail = f"{state.stop_reason}\n{detail}".strip()
        _cleanup(source.name, settings)
        return StartResult(
            action="start",
            success=False,
            message=(
                f"o watcher encerrou logo após iniciar: {detail or 'sem detalhes'}"
            ),
            name=source.name,
            log=paths["log"],
        )

    pid = read_pid(paths["pid"]) or process.pid
    return StartResult(
        action="start",
        success=True,
        message=f"watcher {source.name} iniciado (PID {pid})",
        name=source.name,
        pid=pid,
        log=paths["log"],
        running=True,
    )


# ---------------------------------------------------------------------------
# foreground
# ---------------------------------------------------------------------------
def run_foreground(
    source: SourceConfig,
    settings: Settings,
    *,
    max_cycles: int = 0,
    dry_run: bool = False,
    publish=None,
    sleep=time.sleep,
    now=time.time,
) -> StartResult:
    watcher_config.ensure_dirs(settings)
    paths = instance_paths(settings, source.name)
    current = read_pid(paths["pid"])
    if current and pid_alive(current):
        return StartResult(
            action="start",
            success=False,
            message=f"watcher {source.name} já está rodando (PID {current})",
            name=source.name,
            pid=current,
            log=paths["log"],
            running=True,
        )

    error = check_source(source)
    if error:
        return StartResult(
            action="start",
            success=False,
            message=error,
            name=source.name,
            log=paths["log"],
        )

    try:
        source_obj = build_source(
            source, exclude_dirs=(settings.workspace,)
        )
    except WatcherConfigError as exc:
        return StartResult(
            action="start",
            success=False,
            message=str(exc),
            name=source.name,
            log=paths["log"],
        )

    remove(paths["stop"])
    write_pid(paths["pid"], os.getpid())
    raw_config = load_config()
    logger = EventLogger(
        source.name,
        paths,
        config=raw_config,
        redact_output=settings.redact,
    )
    logger.info("iniciando em foreground")
    loop = WatcherLoop(
        source,
        settings,
        Executor(settings, raw_config),
        logger,
        paths,
        source_obj=source_obj,
        max_cycles=max_cycles,
        dry_run=dry_run,
        publish=publish,
        sleep=sleep,
        now=now,
    )
    try:
        summary = loop.run()
    finally:
        _cleanup(source.name, settings)
    return StartResult(
        action="start",
        success=summary.stop_reason in ("stop", "max_cycles", "interrompido", "finalizado"),
        message=f"watcher {source.name}: {summary.stop_reason}",
        name=source.name,
        pid=os.getpid(),
        log=paths["log"],
        running=False,
        foreground=True,
        summary=summary,
    )


# ---------------------------------------------------------------------------
# stop / status
# ---------------------------------------------------------------------------
def stop_one(
    name: str, settings: Settings, *, timeout: float = 15.0
) -> StopResult:
    paths = instance_paths(settings, name)
    pid = read_pid(paths["pid"])
    if not pid or not pid_alive(pid):
        _cleanup(name, settings)
        state = ObserverState.from_dict(read_json(paths["state_file"], {}))
        if state.running or not state.finished_at:
            _update_stopped(settings, name, "já parado")
        return StopResult(
            name=name,
            success=True,
            message=f"watcher {name} já está parado",
            pid=0,
            running=False,
        )

    write_json(paths["stop"], {"requested_at": now_iso()})
    if not _wait_dead(pid, timeout):
        if not _is_watcher_process(pid):
            return StopResult(
                name=name,
                success=False,
                message=(
                    f"PID {pid} não é o daemon do watcher; não foi encerrado"
                ),
                pid=pid,
                running=True,
            )
        if not _kill(pid):
            return StopResult(
                name=name,
                success=False,
                message=f"não foi possível encerrar o PID {pid}",
                pid=pid,
                running=True,
            )
        _wait_dead(pid, 3.0)

    _cleanup(name, settings)
    _update_stopped(settings, name, "stop")
    return StopResult(
        name=name,
        success=True,
        message=f"watcher {name} parado",
        pid=pid,
        running=False,
    )


def running_names(settings: Settings) -> list[str]:
    runs = os.path.join(settings.workspace, "runs")
    names: list[str] = []
    for path in glob.glob(os.path.join(runs, "*.pid")):
        name = os.path.splitext(os.path.basename(path))[0]
        pid = read_pid(path)
        if pid and pid_alive(pid):
            names.append(name)
    return sorted(set(names))


def stop(
    settings: Settings, name: str | None = None, *, timeout: float = 15.0
) -> list[StopResult]:
    if name:
        return [stop_one(name, settings, timeout=timeout)]
    return [
        stop_one(item, settings, timeout=timeout)
        for item in running_names(settings)
    ]


def status_one(
    name: str, settings: Settings, *, tail_lines: int = 20
) -> InstanceStatus:
    paths = instance_paths(settings, name)
    pid = read_pid(paths["pid"])
    state = ObserverState.from_dict(read_json(paths["state_file"], {}))
    if not state.name:
        state.name = name
    if not state.type:
        source = settings.sources.get(name)
        state.type = source.type if source else ""
    return InstanceStatus(
        name=name,
        type=state.type,
        running=bool(pid and pid_alive(pid)),
        pid=pid,
        stop_pending=os.path.isfile(paths["stop"]),
        state=state,
        log=paths["log"],
        err=paths["err"],
        tail=tail(paths["log"], tail_lines),
    )


def status(
    settings: Settings, name: str | None = None, *, tail_lines: int = 20
) -> list[InstanceStatus]:
    if name:
        return [status_one(name, settings, tail_lines=tail_lines)]

    runs = os.path.join(settings.workspace, "runs")
    state_dir = os.path.join(settings.workspace, "state")
    names = set()
    for path in glob.glob(os.path.join(runs, "*.pid")):
        names.add(os.path.splitext(os.path.basename(path))[0])
    for path in glob.glob(os.path.join(state_dir, "*.json")):
        base = os.path.basename(path)
        if base.endswith("-seen.json") or base.endswith(".spec.json"):
            continue
        names.add(os.path.splitext(base)[0])
    return [
        status_one(item, settings, tail_lines=tail_lines)
        for item in sorted(names)
    ]
