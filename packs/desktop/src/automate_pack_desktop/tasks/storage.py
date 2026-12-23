import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from automate import paths

DB_PATH = paths.pack_state_dir("desktop") / "tasks.json"
_LOCK = threading.RLock()


@contextmanager
def _file_lock():
    """Lock entre processos: cada janela de task roda no seu próprio processo."""
    path = DB_PATH.with_name(DB_PATH.name + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    time.sleep(0.05)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            locked = True
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


class StorageError(RuntimeError):
    """tasks.json ausente/ilegível ou com estrutura inválida."""


def _load_db() -> dict:
    if not DB_PATH.exists():
        return {}
    try:
        data = json.loads(DB_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StorageError(
            f"não foi possível ler {DB_PATH}: {exc}; corrija/remova o arquivo"
        ) from exc
    if not isinstance(data, dict):
        raise StorageError(f"{DB_PATH} inválido: esperado um objeto JSON")
    return data


def _save_db(data: dict):
    """Grava de forma atômica (tmp no mesmo diretório + os.replace)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        prefix="tasks.", suffix=".tmp", dir=str(DB_PATH.parent)
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(temp_name, DB_PATH)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def load(codigo: str) -> dict:
    db = _load_db()
    task = db.get(codigo)
    if not isinstance(task, dict):
        raise StorageError("Task não encontrada")
    if not isinstance(task.get("events"), list):
        task = dict(task, events=[])
    return task


def save(codigo: str, data: dict):
    with _LOCK, _file_lock():
        db = _load_db()
        db[codigo] = data
        _save_db(db)


def append_event(codigo: str, event: dict):
    with _LOCK, _file_lock():
        data = load(codigo)
        events = data.get("events")
        if not isinstance(events, list):
            events = []
            data["events"] = events
        events.append(event)
        db = _load_db()
        db[codigo] = data
        _save_db(db)


def list_all() -> dict:
    return _load_db()


def exists(codigo: str) -> bool:
    return codigo in _load_db()


def create(codigo: str):
    with _LOCK, _file_lock():
        db = _load_db()
        if codigo in db:
            raise StorageError("Task já existe")
        db[codigo] = {
            "codigo": codigo,
            "events": []
        }
        _save_db(db)
