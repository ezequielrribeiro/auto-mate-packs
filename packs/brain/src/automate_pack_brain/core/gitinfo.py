"""Informações de git para o ``checkpoint`` (best-effort, nunca falha o comando)."""

from __future__ import annotations

import subprocess
from pathlib import Path

TIMEOUT_S = 10.0


def _flags() -> dict:
    if hasattr(subprocess, "CREATE_NO_WINDOW"):  # Windows
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _run(args: list[str], cwd: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            **_flags(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def git_info(
    repo: Path | str | None,
    *,
    recent_commits: int = 3,
    changed_limit: int = 20,
) -> dict | None:
    """``{branch, commit, dirty, commits, changed}`` ou ``None`` fora de um repo."""
    if not repo:
        return None
    path = Path(repo)
    if not path.is_dir():
        return None

    commit = _run(["rev-parse", "--short", "HEAD"], path)
    if not commit:
        return None
    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"], path) or ""
    status = _run(["status", "--porcelain"], path) or ""

    changed: list[str] = []
    for line in status.splitlines():
        raw = line[3:] if len(line) > 3 else ""
        raw = raw.strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        if " -> " in raw:  # rename
            raw = raw.split(" -> ", 1)[1]
        if raw:
            changed.append(raw.replace("\\", "/"))
    dirty = len(changed)

    commits: list[str] = []
    if recent_commits > 0:
        log = _run(["log", f"-{int(recent_commits)}", "--pretty=%h %s"], path) or ""
        commits = [line for line in log.splitlines() if line.strip()]

    return {
        "branch": branch,
        "commit": commit,
        "dirty": dirty,
        "commits": commits,
        "changed": changed[: max(changed_limit, 0)],
    }
