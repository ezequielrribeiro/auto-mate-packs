"""Ambiente do ``playwright-cli``: resolução, verificação e instalação via npm."""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .proc import ProcResult, combine_output, first_line, run_process, strip_ansi
from .settings import Settings

NODE_MIN_MAJOR = 20
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_VERSION_ARG_RE = re.compile(r"^[A-Za-z0-9._^~*+-]+$")
_LOCATION_RE = re.compile(r"Install location:\s*(.+)")


@dataclass
class CliResolution:
    """Como o ``playwright-cli`` foi localizado."""

    found: bool
    source: str = "missing"
    entry: str | None = None
    prefix: list[str] = field(default_factory=list)
    reason: str = ""


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    match = _VERSION_RE.search(str(text or ""))
    if not match:
        return None
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _version_text(text: str | None) -> str | None:
    parsed = parse_version(text)
    if parsed is None:
        return None
    return ".".join(str(part) for part in parsed)


def _which(name: str) -> str | None:
    return shutil.which(name)


def find_node(settings: Settings) -> str | None:
    if settings.node:
        candidate = Path(settings.node).expanduser()
        if candidate.is_file():
            return str(candidate)
        return _which(settings.node) or settings.node
    return _which("node")


def _entry_for_package(package_dir: Path) -> Path | None:
    candidates: list[Path] = []
    meta = package_dir / "package.json"
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        bin_field = data.get("bin")
        if isinstance(bin_field, str):
            candidates.append(package_dir / bin_field)
        elif isinstance(bin_field, dict):
            value = bin_field.get("playwright-cli") or next(
                iter(bin_field.values()), None
            )
            if isinstance(value, str):
                candidates.append(package_dir / value)
    except (OSError, ValueError):
        pass
    candidates.append(package_dir / "playwright-cli.js")
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            continue
    return None


def _cmd_prefix(path: str) -> list[str]:
    if os.name == "nt" and path.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", path]
    return [path]


def npm_command(
    settings: Settings, args: list[str], *, node_exe: str | None = None
) -> list[str] | None:
    """Monta a linha do npm; no Windows prefere ``node npm-cli.js``."""
    raw = settings.npm or _which("npm")
    if not raw:
        return None
    node = node_exe or find_node(settings)
    path = Path(raw).expanduser()
    if str(raw).lower().endswith(".js"):
        return [node, str(path), *args] if node else [str(path), *args]
    if os.name == "nt":
        sibling = path.parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if not sibling.is_file() and node:
            node_path = Path(node)
            if node_path.suffix:
                node_dir = node_path.parent
            else:
                node_dir = node_path
            sibling = node_dir / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if sibling.is_file() and node:
            return [node, str(sibling), *args]
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(path), *args]
    return [str(path), *args]


def node_info(settings: Settings) -> dict:
    node = find_node(settings)
    if not node:
        return {
            "ok": False,
            "version": None,
            "path": None,
            "detail": "node não encontrado no PATH",
        }
    result = run_process([node, "--version"], timeout_ms=15_000)
    version = _version_text(combine_output(result))
    parsed = parse_version(version)
    ok = (
        result.returncode == 0
        and not result.timed_out
        and parsed is not None
        and parsed[0] >= NODE_MIN_MAJOR
    )
    if ok:
        detail = f"v{version}"
    elif result.returncode != 0 or not version:
        detail = first_line(result.stderr) or "não foi possível executar node --version"
    else:
        detail = f"v{version} (requer Node.js >= {NODE_MIN_MAJOR})"
    return {"ok": ok, "version": version, "path": node, "detail": detail}


def npm_info(settings: Settings) -> dict:
    node = find_node(settings)
    command = npm_command(settings, ["--version"], node_exe=node)
    if command is None:
        return {
            "ok": False,
            "version": None,
            "path": None,
            "detail": "npm não encontrado no PATH",
        }
    result = run_process(command, timeout_ms=15_000)
    version = first_line(result.stdout) or first_line(result.stderr)
    ok = result.returncode == 0 and not result.timed_out and bool(version)
    raw = settings.npm or _which("npm")
    if not ok and parse_version(version):
        detail = first_line(result.stderr) or version
    else:
        detail = version if ok else (first_line(result.stderr) or "falha ao executar npm")
    return {
        "ok": ok,
        "version": version if ok else None,
        "path": raw,
        "detail": detail,
    }


def _npm_global_root(settings: Settings, node_exe: str | None) -> Path | None:
    command = npm_command(settings, ["root", "-g"], node_exe=node_exe)
    if command is None:
        return None
    result = run_process(command, timeout_ms=20_000)
    if result.returncode != 0 or result.timed_out:
        return None
    line = first_line(result.stdout)
    if not line:
        return None
    root = Path(line)
    return root if root.is_dir() else None


def resolve_cli(settings: Settings) -> CliResolution:
    """Localiza o CLI: config explícita > prefixo local > global/PATH > npm -g."""
    node = find_node(settings)

    if settings.cli:
        configured = Path(settings.cli).expanduser()
        if configured.is_file():
            resolved = configured.resolve()
            if resolved.suffix.lower() == ".js":
                if node:
                    return CliResolution(
                        True,
                        source="config",
                        entry=str(resolved),
                        prefix=[node, str(resolved)],
                    )
                return CliResolution(
                    False,
                    reason="node não encontrado para executar o CLI configurado",
                )
            return CliResolution(
                True,
                source="config",
                entry=str(resolved),
                prefix=_cmd_prefix(str(resolved)),
            )
        return CliResolution(
            False,
            reason=f"cli configurado em playwright.cli não existe: {configured}",
        )

    local_pkg = settings.install_dir / "node_modules" / "@playwright" / "cli"
    local_entry = _entry_for_package(local_pkg)
    if local_entry is not None:
        if node:
            return CliResolution(
                True,
                source="local",
                entry=str(local_entry),
                prefix=[node, str(local_entry)],
            )
        return CliResolution(
            False,
            reason="node não encontrado para executar o playwright-cli local",
        )

    launcher = _which("playwright-cli")
    if launcher:
        launcher_path = Path(launcher)
        sibling_pkg = (
            launcher_path.parent / "node_modules" / "@playwright" / "cli"
        )
        entry = _entry_for_package(sibling_pkg)
        if entry is not None and node:
            return CliResolution(
                True,
                source="global",
                entry=str(entry),
                prefix=[node, str(entry)],
            )
        if node:
            resolved = launcher_path.resolve()
            if resolved.suffix.lower() == ".js":
                return CliResolution(
                    True,
                    source="global",
                    entry=str(resolved),
                    prefix=[node, str(resolved)],
                )
            if launcher_path.suffix.lower() == ".js":
                return CliResolution(
                    True,
                    source="path",
                    entry=str(launcher_path),
                    prefix=[node, str(launcher_path)],
                )
        if os.name != "nt":
            return CliResolution(
                True,
                source="path",
                entry=str(launcher_path),
                prefix=[str(launcher_path)],
            )
        return CliResolution(
            True,
            source="path",
            entry=str(launcher_path),
            prefix=_cmd_prefix(str(launcher_path)),
        )

    root = _npm_global_root(settings, node)
    if root is not None:
        entry = _entry_for_package(root / "@playwright" / "cli")
        if entry is not None and node:
            return CliResolution(
                True,
                source="global",
                entry=str(entry),
                prefix=[node, str(entry)],
            )

    return CliResolution(
        False,
        reason="playwright-cli não encontrado (nem local no pack nem global/PATH)",
    )


def cli_info(resolution: CliResolution) -> dict:
    if not resolution.found:
        return {
            "ok": False,
            "version": None,
            "source": resolution.source,
            "entry": None,
            "detail": resolution.reason or "playwright-cli não encontrado",
        }
    result = run_process([*resolution.prefix, "--version"], timeout_ms=15_000)
    version = _version_text(combine_output(result))
    ok = result.returncode == 0 and not result.timed_out and version is not None
    detail = (
        f"v{version}"
        if ok
        else (first_line(result.stderr) or first_line(result.stdout) or "falha ao consultar versão")
    )
    return {
        "ok": ok,
        "version": version,
        "source": resolution.source,
        "entry": resolution.entry,
        "detail": detail,
    }


def dry_run_locations(prefix: list[str], browser: str) -> tuple[bool, list[str], str]:
    result = run_process(
        [*prefix, "install-browser", browser, "--dry-run"], timeout_ms=60_000
    )
    text = strip_ansi(combine_output(result))
    locations: list[str] = []
    for match in _LOCATION_RE.finditer(text):
        location = match.group(1).strip().strip('"')
        if location and location not in locations:
            locations.append(location)
    if result.returncode != 0 or result.timed_out:
        detail = first_line(result.stderr) or first_line(result.stdout) or "falha no --dry-run"
        return False, [], detail
    if not locations:
        return False, [], "não foi possível determinar os caminhos de instalação do browser"
    return True, locations, ""


def browser_status(prefix: list[str], browser: str) -> dict:
    ok, locations, error = dry_run_locations(prefix, browser)
    if not ok:
        return {
            "ok": False,
            "browser": browser,
            "locations": [],
            "missing": [],
            "detail": error,
        }
    missing = [location for location in locations if not Path(location).exists()]
    detail = "instalado" if not missing else f"faltam {len(missing)} diretório(s)"
    return {
        "ok": not missing,
        "browser": browser,
        "locations": locations,
        "missing": missing,
        "detail": detail,
    }


def _dedupe(items) -> list[str]:
    return list(dict.fromkeys(str(item).strip() for item in items if str(item).strip()))


def verify_environment(
    settings: Settings, browsers: list[str] | tuple[str, ...] | None = None
) -> dict:
    """Verifica Node, npm, playwright-cli e browsers sem alterar nada."""
    node = node_info(settings)
    npm = npm_info(settings)
    resolution = resolve_cli(settings)
    cli = cli_info(resolution)

    requested = list(settings.browsers if browsers is None else browsers)
    browser_checks: dict[str, dict] = {}
    for browser in _dedupe(requested):
        if cli.get("ok"):
            browser_checks[browser] = browser_status(resolution.prefix, browser)
        else:
            browser_checks[browser] = {
                "ok": False,
                "browser": browser,
                "locations": [],
                "missing": [],
                "detail": "playwright-cli indisponível",
            }

    ok = bool(
        node.get("ok")
        and npm.get("ok")
        and cli.get("ok")
        and all(check.get("ok") for check in browser_checks.values())
    )
    return {
        "ok": ok,
        "node": node,
        "npm": npm,
        "cli": cli,
        "browsers": browser_checks,
        "paths": {
            "install_dir": str(settings.install_dir),
            "output_dir": str(settings.output_dir),
        },
    }


def validate_version_arg(value: str | None) -> str:
    version = str(value or "latest").strip() or "latest"
    if version.startswith("-") or not _VERSION_ARG_RE.fullmatch(version):
        raise ValueError(f"versão inválida para @playwright/cli: {value!r}")
    return version


def _action(
    name: str,
    result: ProcResult,
    *,
    ok: bool | None = None,
    output: str | None = None,
) -> dict:
    success = (
        (result.returncode == 0 and not result.timed_out) if ok is None else ok
    )
    text = combine_output(result) if output is None else output
    return {
        "name": name,
        "ok": success,
        "returncode": result.returncode,
        "timed_out": result.timed_out,
        "output": strip_ansi(text).strip(),
    }


def _run_npm(settings: Settings, args: list[str]) -> tuple[list[str] | None, ProcResult]:
    command = npm_command(settings, args, node_exe=find_node(settings))
    if command is None:
        return None, ProcResult(127, "", "npm não encontrado no PATH")
    return command, run_process(command, timeout_ms=settings.install_timeout_ms)


def install_environment(
    settings: Settings,
    *,
    version: str | None = None,
    browsers: list[str] | tuple[str, ...] | None = None,
    skip_browsers: bool = False,
    global_install: bool = False,
    with_deps: bool = False,
    force: bool = False,
    check_only: bool = False,
) -> dict:
    """Instala/verifica o ambiente; devolve ``{ok, report, actions, ...}``."""
    target_browsers = [] if skip_browsers else _dedupe(
        settings.browsers if browsers is None else browsers
    )

    if check_only:
        report = verify_environment(settings, browsers=target_browsers)
        return {
            "ok": bool(report.get("ok")),
            "report": report,
            "actions": [],
            "check_only": True,
            "skip_browsers": bool(skip_browsers),
        }

    actions: list[dict] = []
    target_version = validate_version_arg(version or settings.version)
    node = node_info(settings)
    npm = npm_info(settings)
    if not node.get("ok") or not npm.get("ok"):
        report = verify_environment(settings, browsers=target_browsers)
        detail_parts = []
        if not node.get("ok"):
            detail_parts.append(f"Node.js: {node.get('detail')}")
        if not npm.get("ok"):
            detail_parts.append(f"npm: {npm.get('detail')}")
        actions.append(
            {
                "name": "pré-requisitos (node/npm)",
                "ok": False,
                "returncode": 127,
                "timed_out": False,
                "output": "; ".join(detail_parts),
            }
        )
        return {
            "ok": False,
            "report": report,
            "actions": actions,
            "check_only": False,
            "skip_browsers": bool(skip_browsers),
        }

    resolution = resolve_cli(settings)
    existing = cli_info(resolution) if resolution.found else {"ok": False, "version": None}
    need_install = force or not resolution.found or not existing.get("ok")
    if not need_install and target_version != "latest":
        wanted = target_version.lstrip("v")
        need_install = existing.get("version") not in (wanted, target_version)

    if need_install:
        package = f"@playwright/cli@{target_version}"
        if global_install:
            npm_args = ["install", "-g", "--no-fund", "--no-audit", "--loglevel=error", package]
            label = f"npm install -g {package}"
        else:
            try:
                settings.install_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                actions.append(
                    {
                        "name": "criar prefixo npm local",
                        "ok": False,
                        "returncode": 1,
                        "timed_out": False,
                        "output": str(exc),
                    }
                )
                report = verify_environment(settings, browsers=target_browsers)
                return {
                    "ok": False,
                    "report": report,
                    "actions": actions,
                    "check_only": False,
                    "skip_browsers": bool(skip_browsers),
                }
            npm_args = [
                "install",
                "--prefix",
                str(settings.install_dir),
                "--no-fund",
                "--no-audit",
                "--loglevel=error",
                package,
            ]
            label = f"npm install --prefix {settings.install_dir} {package}"
        _command, result = _run_npm(settings, npm_args)
        actions.append(_action(label, result))

    resolution = resolve_cli(settings)
    current = cli_info(resolution) if resolution.found else {"ok": False}
    if not current.get("ok"):
        report = verify_environment(settings, browsers=target_browsers)
        return {
            "ok": False,
            "report": report,
            "actions": actions,
            "check_only": False,
            "skip_browsers": bool(skip_browsers),
        }

    if not skip_browsers:
        for browser in target_browsers:
            status = browser_status(resolution.prefix, browser)
            if status.get("ok"):
                continue
            command = [*resolution.prefix, "install-browser", browser]
            if with_deps:
                command.append("--with-deps")
            result = run_process(command, timeout_ms=settings.install_timeout_ms)
            actions.append(
                _action(
                    f"playwright-cli install-browser {browser}"
                    + (" --with-deps" if with_deps else ""),
                    result,
                )
            )

    report = verify_environment(settings, browsers=target_browsers)
    return {
        "ok": bool(report.get("ok")),
        "report": report,
        "actions": actions,
        "check_only": False,
        "skip_browsers": bool(skip_browsers),
    }
