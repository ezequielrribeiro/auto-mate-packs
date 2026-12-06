"""Ciclo de vida do processo HTTP do backend de RAG (por fonte)."""

from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import time
import urllib.parse
from dataclasses import dataclass

from .client import health_at, is_healthy_at
from .sources import RagConfigError, Source, existing_backend, runs_dir


@dataclass
class ServeResult:
    action: str
    success: bool
    api: str
    message: str
    details: str = ""
    pid: int | None = None
    log: str = ""
    running: bool = False


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "rag"


def _pid_path(source: Source) -> str:
    return os.path.join(runs_dir(), f"{_safe(source.name)}.pid")


def _log_paths(source: Source) -> tuple[str, str]:
    base = _safe(source.name)
    return (
        os.path.join(runs_dir(), f"{base}.log"),
        os.path.join(runs_dir(), f"{base}.err.log"),
    )


def _read_pid(source: Source) -> int | None:
    try:
        with open(_pid_path(source), "r", encoding="utf-8") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def _write_pid(source: Source, pid: int) -> None:
    path = _pid_path(source)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(pid))


def _remove_pid(source: Source) -> None:
    try:
        os.remove(_pid_path(source))
    except OSError:
        pass


def _tail(path: str, limit: int = 2000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()[-limit:]
    except OSError:
        return ""


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def target(source: Source, host: str | None = None, port: int | None = None):
    if not source.api and not port:
        raise RagConfigError(
            f"a fonte '{source.name}' não tem `api` nem --port configurados"
        )
    parsed = urllib.parse.urlparse(source.api) if source.api else None
    selected_host = host or (parsed.hostname if parsed else None) or "127.0.0.1"
    selected_port = _as_int(port, (parsed.port if parsed else 8000) or 8000)
    client_host = "127.0.0.1" if selected_host in ("0.0.0.0", "::", "[::]") else selected_host
    return selected_host, selected_port, f"http://{client_host}:{selected_port}"


def _port_in_use(host: str, port: int) -> bool:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "[::]") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((probe_host, port)) == 0


def _pids_on_port(port: int) -> list[int]:
    """PIDs escutando em ``port`` (Windows via netstat; POSIX via lsof)."""
    pids: list[int] = []
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            return pids
        for line in (completed.stdout or "").splitlines():
            parts = line.split()
            if len(parts) < 5 or parts[0].upper() != "TCP":
                continue
            if parts[3].upper() != "LISTENING":
                continue
            if not parts[1].endswith(f":{port}"):
                continue
            try:
                pids.append(int(parts[4]))
            except ValueError:
                continue
        return sorted(set(pids))

    try:
        completed = subprocess.run(
            ["lsof", "-ti", f"tcp:{port}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return pids
    for line in (completed.stdout or "").splitlines():
        try:
            pids.append(int(line.strip()))
        except ValueError:
            continue
    return sorted(set(pids))


def _kill_pid(pid: int) -> bool:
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
        return True
    except OSError:
        return False


def _details(api: str, source: Source, data) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2) if isinstance(data, dict) else str(data)
    pid = _read_pid(source)
    text += f"\nAPI: {api}\nPID: {pid or 'não registrado'}"
    stdout_path, stderr_path = _log_paths(source)
    if pid:
        text += f"\nLog: {stdout_path}"
        if _tail(stderr_path):
            text += f"\nErros: {stderr_path}"
    return text


def status(source: Source, host: str | None = None, port: int | None = None) -> ServeResult:
    _host, _port, api = target(source, host, port)
    ok, data = health_at(api)
    running = ok and isinstance(data, dict) and data.get("status") == "ok"
    details = _details(api, source, data)
    problem = existing_backend(source)
    if problem and running:
        details += f"\n\n[aviso] {problem}"
    return ServeResult(
        action="status",
        success=True,
        api=api,
        message=(
            f"API do RAG '{source.name}' rodando em {api}"
            if running
            else f"API do RAG '{source.name}' parada em {api}"
        ),
        details=details,
        pid=_read_pid(source),
        log=_log_paths(source)[0],
        running=running,
    )


def start(
    source: Source,
    host: str | None = None,
    port: int | None = None,
    timeout: int = 60,
) -> ServeResult:
    selected_host, selected_port, api = target(source, host, port)
    if is_healthy_at(api):
        ok, data = health_at(api)
        return ServeResult(
            action="start",
            success=True,
            api=api,
            message=f"API do RAG '{source.name}' já está rodando em {api}",
            details=_details(api, source, data),
            pid=_read_pid(source),
            log=_log_paths(source)[0],
            running=True,
        )

    problem = existing_backend(source)
    if problem:
        raise RagConfigError(problem)

    if _port_in_use(selected_host, selected_port):
        raise RagConfigError(
            f"porta {selected_port} ocupada por outro processo; não iniciando"
        )

    stdout_path, stderr_path = _log_paths(source)
    command = [
        source.python,
        "main.py",
        "serve",
        "--host",
        selected_host,
        "--port",
        str(selected_port),
    ]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        stdout = open(stdout_path, "a", encoding="utf-8")
        stderr = open(stderr_path, "a", encoding="utf-8")
    except OSError as exc:
        raise RagConfigError(f"falha ao abrir os logs da API: {exc}") from exc

    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        else:
            kwargs["start_new_session"] = True

        proc = subprocess.Popen(
            command,
            cwd=source.path,
            stdout=stdout,
            stderr=stderr,
            env=env,
            **kwargs,
        )
    except OSError as exc:
        raise RagConfigError(
            f"falha ao iniciar a API do RAG: {exc}\n"
            f"comando: {' '.join(command)}\ncwd: {source.path}"
        ) from exc
    finally:
        stdout.close()
        stderr.close()

    _write_pid(source, proc.pid)

    deadline = time.time() + int(timeout)
    while time.time() < deadline:
        if is_healthy_at(api, timeout=1.0):
            listening = _pids_on_port(selected_port)
            api_pid = listening[0] if listening else proc.pid
            _write_pid(source, api_pid)
            ok, data = health_at(api)
            return ServeResult(
                action="start",
                success=True,
                api=api,
                message=f"API do RAG '{source.name}' iniciada em {api} (PID {api_pid})",
                details=_details(api, source, data),
                pid=api_pid,
                log=stdout_path,
                running=True,
            )
        if proc.poll() is not None:
            _remove_pid(source)
            return ServeResult(
                action="start",
                success=False,
                api=api,
                message="a API do RAG encerrou durante a inicialização",
                details=_tail(stderr_path),
                log=stdout_path,
            )
        time.sleep(0.5)

    return ServeResult(
        action="start",
        success=False,
        api=api,
        message=f"a API do RAG não respondeu em {int(timeout)}s",
        details=(
            f"PID {proc.pid} ainda em execução.\nLog: {stdout_path}"
            f"\nErros: {_tail(stderr_path)}"
        ),
        pid=proc.pid,
        log=stdout_path,
    )


def stop(source: Source, host: str | None = None, port: int | None = None) -> ServeResult:
    _host, selected_port, api = target(source, host, port)
    registered = _read_pid(source)
    listening = set(_pids_on_port(selected_port))

    if not listening:
        _remove_pid(source)
        return ServeResult(
            action="stop",
            success=True,
            api=api,
            message=f"API do RAG '{source.name}' já estava parada em {api}",
            details=f"PID registrado: {registered or 'nenhum'}",
        )

    if not is_healthy_at(api):
        raise RagConfigError(
            f"porta {selected_port} ocupada por processo desconhecido; "
            "nada foi interrompido "
            f"(PIDs: {', '.join(map(str, sorted(listening)))})"
        )

    killed = [pid for pid in sorted(listening) if _kill_pid(pid)]
    if not killed:
        raise RagConfigError(
            "não foi possível encerrar a API do RAG "
            f"(PID registrado: {registered})"
        )

    deadline = time.time() + 5.0
    while time.time() < deadline:
        if not is_healthy_at(api, timeout=1.0) and not _port_in_use(_host, selected_port):
            break
        time.sleep(0.3)

    _remove_pid(source)
    return ServeResult(
        action="stop",
        success=True,
        api=api,
        message=f"API do RAG '{source.name}' parada em {api}",
        details=f"PID(s) encerrado(s): {', '.join(map(str, sorted(set(killed))))}",
    )
