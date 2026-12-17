"""Execução de processos externos com captura e timeout."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass

ANSI_RE = re.compile(
    r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))"
)


@dataclass(frozen=True)
class ProcResult:
    """Resultado de um subprocesso (stdout/stderr já decodificados)."""

    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


def strip_ansi(text: str | None) -> str:
    """Remove sequências ANSI de cor/controle."""
    return ANSI_RE.sub("", text or "")


def first_line(text: str | None) -> str:
    for line in strip_ansi(text).splitlines():
        value = line.strip()
        if value:
            return value
    return ""


def combine_output(result: ProcResult) -> str:
    """Junta stdout e stderr não vazios."""
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if stdout and stderr:
        return f"{stdout}\n{stderr}"
    return stdout or stderr


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
            )
        except Exception:  # noqa: BLE001 - fallback abaixo
            pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001 - processo já encerrado
        pass


def run_process(
    argv: list[str],
    *,
    timeout_ms: int = 0,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
) -> ProcResult:
    """Executa ``argv`` sem shell e captura stdout/stderr.

    ``timeout_ms <= 0`` desabilita o timeout. Em timeout devolve
    ``returncode=124`` e ``timed_out=True``.
    """
    args = [str(item) for item in argv]
    if not args:
        return ProcResult(2, "", "comando vazio")
    try:
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd,
            env=env,
        )
    except FileNotFoundError as exc:
        return ProcResult(127, "", f"executável não encontrado: {args[0]} ({exc})")
    except PermissionError as exc:
        return ProcResult(126, "", f"sem permissão para executar {args[0]}: {exc}")
    except OSError as exc:
        return ProcResult(126, "", f"falha ao executar {args[0]}: {exc}")

    timeout = (timeout_ms / 1000.0) if timeout_ms and timeout_ms > 0 else None
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except Exception:  # noqa: BLE001 - saída best-effort no timeout
            stdout, stderr = "", ""
        return ProcResult(124, stdout or "", stderr or "", timed_out=True)

    return ProcResult(int(proc.returncode or 0), stdout or "", stderr or "")
