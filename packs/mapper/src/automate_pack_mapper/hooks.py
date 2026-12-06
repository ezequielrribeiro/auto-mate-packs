"""Instalação de git hooks para disparar tarefas do mapper (T4.5)."""

import os
import shutil
import stat
import sys

from automate_pack_mapper.core.config import get_legacy_path, get_workspace
from automate_pack_mapper.core.util import ensure_dir

HOOK_NAMES = ("post-commit", "post-merge")
MARKER = "# mapper-hook"
BACKUP_SUFFIX = ".mapper-bak"


def _hooks_dir(repo_path: str) -> str:
    return os.path.join(repo_path, ".git", "hooks")


def _is_ours(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return MARKER in fh.read(400)
    except OSError:
        return False


def _q(path: str) -> str:
    return str(path).replace("\\", "/")


def _build_script(
    tasks: list[str],
    python_exe: str,
    cli_module: str,
    config_path: str,
    log_path: str,
    project: str | None = None,
    src_root: str | None = None,
    packs_root: str | None = None,
) -> str:
    lines = [
        "#!/bin/sh",
        f"{MARKER}: gerado automaticamente pelo automate; nao edite.",
        f'PYTHON="{_q(python_exe)}"',
        f'AUTOMATE_MODULE="{_q(cli_module)}"',
        f'CONFIG="{_q(config_path)}"',
    ]
    if src_root:
        lines.append(f'export PYTHONPATH="{_q(src_root)}"')
    if packs_root:
        lines.append(f'export AUTOMATE_PACKS="{_q(packs_root)}"')
    # O hook roda fora do MCP/TUI: nunca deve sobrescrever o clipboard.
    lines.append("export AUTOMATE_NO_CLIPBOARD=1")
    if project:
        lines.append(f'PROJECT="{_q(project)}"')
    lines += [
        f'LOG="{_q(log_path)}"',
        'mkdir -p "$(dirname "$LOG")"',
        "(",
    ]
    project_arg = ' --project "$PROJECT"' if project else ""
    for task in tasks:
        lines.append(
            f'  "$PYTHON" -m "$AUTOMATE_MODULE" mapper run "{task}" --config "$CONFIG"'
            f'{project_arg} --no-clipboard >> "$LOG" 2>&1'
        )
    lines.append(") &")
    return "\n".join(lines) + "\n"


def _hook_roots() -> tuple[str, str]:
    """``(src, packs)`` do núcleo para o hook, quando o pacote é um checkout.

    No venv instalado por pip não há ``src/`` nem ``packs/`` ao lado: nesse caso
    o próprio interpretador já importa o pacote e os packs vêm de entry points.
    """
    from automate import paths as core_paths

    app = core_paths.app_dir()
    src_root = ""
    if app.name == "src" or (app / "automate").is_dir():
        src_root = str(app)

    packs_root = os.environ.get("AUTOMATE_PACKS") or ""
    if not packs_root:
        candidate = app.parent / "packs"
        if candidate.is_dir():
            packs_root = str(candidate)
    return src_root, packs_root


def _settings(config: dict) -> tuple[list[str], str, str]:
    hooks_cfg = config.get("hooks") or {}
    tasks = list(hooks_cfg.get("tasks") or ["code:skeleton"])
    # R0.7: notas removidas. Configs antigas com `notes:stale` são migradas ao
    # reinstalar os hooks; se sobrar vazio, mantém o esqueleto.
    tasks = [task for task in tasks if task != "notes:stale"]
    if not tasks:
        tasks = ["code:skeleton"]
    log = hooks_cfg.get("log") or os.path.join(get_workspace(config), "runs", "hooks.log")
    if not os.path.isabs(log):
        log = os.path.join(get_workspace(config), log)

    repo = get_legacy_path(config, "repo_path")
    if not repo:
        raise ValueError("legacy.repo_path ausente no mapper.yaml")

    repo = os.path.abspath(repo)
    if not os.path.isdir(os.path.join(repo, ".git")):
        raise ValueError(f"nao e um repositorio git: {repo}")

    return tasks, log, repo


def install(config: dict) -> list[str]:
    tasks, log, repo = _settings(config)
    hooks_dir = ensure_dir(_hooks_dir(repo))

    python_exe = sys.executable
    cli_module = "automate"
    config_path = config.get("_path") or os.path.join(get_workspace(config), "mapper.yaml")
    src_root, packs_root = _hook_roots()

    script = _build_script(
        tasks,
        python_exe,
        cli_module,
        config_path,
        log,
        project=config.get("_project") or None,
        src_root=src_root or None,
        packs_root=packs_root or None,
    )
    installed = []

    for name in HOOK_NAMES:
        target = os.path.join(hooks_dir, name)
        if os.path.exists(target) and not _is_ours(target):
            shutil.copy2(target, target + BACKUP_SUFFIX)

        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(script)

        os.chmod(target, os.stat(target).st_mode | stat.S_IEXEC)
        installed.append(name)

    return installed


def uninstall(config: dict) -> list[str]:
    _, _, repo = _settings(config)
    hooks_dir = _hooks_dir(repo)
    removed = []

    for name in HOOK_NAMES:
        target = os.path.join(hooks_dir, name)
        if not os.path.exists(target):
            continue
        if _is_ours(target):
            os.remove(target)
            backup = target + BACKUP_SUFFIX
            if os.path.exists(backup):
                shutil.move(backup, target)
            removed.append(name)

    return removed


def status(config: dict) -> dict:
    _, log, repo = _settings(config)
    hooks_dir = _hooks_dir(repo)
    result = {}
    for name in HOOK_NAMES:
        target = os.path.join(hooks_dir, name)
        result[name] = _is_ours(target)
    result["log"] = log
    return result
