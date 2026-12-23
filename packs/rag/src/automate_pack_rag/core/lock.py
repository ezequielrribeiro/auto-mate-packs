"""Lock de escrita (ingestão/reset) por fonte do RAG."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from contextlib import contextmanager

from .sources import RagConfigError, Source

LOCK_NAME = ".ingest.lock"
STALE_SECONDS = 3600.0


def _read_pid(lock_dir: str) -> int | None:
    try:
        with open(os.path.join(lock_dir, "pid"), "r", encoding="utf-8") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return True
        return str(pid) in (completed.stdout or "")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _stale(lock_dir: str) -> bool:
    try:
        age = time.time() - os.path.getmtime(lock_dir)
    except OSError:
        return False
    if age > STALE_SECONDS:
        return True
    pid = _read_pid(lock_dir)
    if pid is None:
        return False
    return not _pid_alive(pid)


def _write_pid(lock_dir: str) -> None:
    with open(os.path.join(lock_dir, "pid"), "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))


def _recover_stale(lock_dir: str) -> None:
    """Remove um lock comprovadamente stale, serializando a limpeza.

    Sem o guard, dois waiters poderiam remover o lock antigo, um criar o novo
    e o outro apagar esse novo lock antes de criar o seu.
    """
    guard = lock_dir + ".guard"
    try:
        os.mkdir(guard)
    except FileExistsError:
        if _stale(guard):
            shutil.rmtree(guard, ignore_errors=True)
        return
    try:
        _write_pid(guard)
        if _stale(lock_dir):
            shutil.rmtree(lock_dir, ignore_errors=True)
    finally:
        shutil.rmtree(guard, ignore_errors=True)


@contextmanager
def index_lock(source: Source, timeout: float = 30.0):
    os.makedirs(source.data, exist_ok=True)
    lock_dir = os.path.join(source.data, LOCK_NAME)
    deadline = time.monotonic() + float(timeout)

    while True:
        try:
            os.mkdir(lock_dir)
            break
        except FileExistsError:
            if _stale(lock_dir):
                _recover_stale(lock_dir)
                continue
            if time.monotonic() >= deadline:
                raise RagConfigError(
                    f"outra ingestão do /rag está em andamento para "
                    f"{source.name} ({lock_dir})"
                )
            time.sleep(0.2)

    try:
        _write_pid(lock_dir)
        yield
    finally:
        shutil.rmtree(lock_dir, ignore_errors=True)
