"""Handlers de ciclo de vida: install, doctor, version, commands e help-command."""

from __future__ import annotations

import time
from pathlib import Path

from automate_pack_playwright.core import env, output, runner
from automate_pack_playwright.core.proc import (
    combine_output,
    first_line,
    run_process,
    strip_ansi,
)
from automate_pack_playwright.core.settings import load_settings

_MISSING = "FALTA"
_OK = "ok   "


def _status_line(ok: bool, text: str) -> str:
    return f"{_OK if ok else _MISSING} {text}"


def _render_report(
    report: dict,
    *,
    actions: list[dict] | None = None,
    skip_browsers: bool = False,
    check_only: bool = False,
    verbose: bool = False,
) -> str:
    lines: list[str] = []
    header = "Verificação do ambiente" if check_only else "Ambiente"
    lines.append(f"{header}: {'OK' if report.get('ok') else 'FALHAS'}")

    node = report.get("node") or {}
    node_text = f"Node.js {node.get('version') or '-'} (requer >= {env.NODE_MIN_MAJOR})"
    if node.get("ok"):
        lines.append(_status_line(True, node_text))
    else:
        lines.append(_status_line(False, f"{node_text} — {node.get('detail')}"))
    if verbose and node.get("path"):
        lines.append(f"      path: {node.get('path')}")

    npm = report.get("npm") or {}
    npm_text = f"npm {npm.get('version') or '-'}"
    if npm.get("ok"):
        lines.append(_status_line(True, npm_text))
    else:
        lines.append(_status_line(False, f"{npm_text} — {npm.get('detail')}"))
    if verbose and npm.get("path"):
        lines.append(f"      path: {npm.get('path')}")

    cli = report.get("cli") or {}
    if cli.get("ok"):
        lines.append(
            _status_line(
                True,
                f"playwright-cli {cli.get('version')} (origem: {cli.get('source')})",
            )
        )
    else:
        lines.append(
            _status_line(False, f"playwright-cli — {cli.get('detail')}")
        )
    if verbose and cli.get("entry"):
        lines.append(f"      entry: {cli.get('entry')}")

    browsers = report.get("browsers") or {}
    for name, check in browsers.items():
        if check.get("ok"):
            lines.append(_status_line(True, f"browser {name}: instalado"))
        else:
            detail = check.get("detail") or "indisponível"
            lines.append(_status_line(False, f"browser {name}: {detail}"))
            for missing in check.get("missing") or []:
                lines.append(f"      falta: {missing}")
        if verbose:
            for location in check.get("locations") or []:
                lines.append(f"      dir: {location}")

    if skip_browsers:
        lines.append("aviso browsers não verificados (--skip-browsers)")

    if verbose:
        paths = report.get("paths") or {}
        if paths.get("install_dir"):
            lines.append(f"install_dir: {paths.get('install_dir')}")
        if paths.get("output_dir"):
            lines.append(f"output_dir: {paths.get('output_dir')}")

    if actions:
        lines.append("")
        lines.append("Ações:")
        for action in actions:
            name = action.get("name") or "(ação)"
            ok = bool(action.get("ok"))
            lines.append(f"{_OK if ok else 'FALHA'} {name}")
            if not ok and action.get("output"):
                for line in str(action.get("output")).splitlines():
                    lines.append(f"      {line}")
    return "\n".join(lines)


def _failed_items(report: dict) -> list[str]:
    failed: list[str] = []
    if not (report.get("node") or {}).get("ok"):
        failed.append("node")
    if not (report.get("npm") or {}).get("ok"):
        failed.append("npm")
    if not (report.get("cli") or {}).get("ok"):
        failed.append("playwright-cli")
    for name, check in (report.get("browsers") or {}).items():
        if not check.get("ok"):
            failed.append(f"browser {name}")
    return failed


def _summary(report: dict, *, skip_browsers: bool = False) -> str:
    failed = _failed_items(report)
    if failed:
        return "pendências: " + ", ".join(failed)
    cli = report.get("cli") or {}
    parts = [f"playwright-cli {cli.get('version') or '-'}"]
    if not skip_browsers:
        browsers = list((report.get("browsers") or {}).keys())
        if browsers:
            parts.append("browsers: " + ", ".join(browsers))
    else:
        parts.append("browsers não verificados")
    return "ambiente OK: " + "; ".join(parts)


def install(pack, args):
    started = time.perf_counter()
    cfg = load_settings()
    try:
        result = env.install_environment(
            cfg,
            version=args.get("version"),
            browsers=args.get("browser") or None,
            skip_browsers=bool(args.get("skip_browsers")),
            global_install=bool(args.get("global")),
            with_deps=bool(args.get("with_deps")),
            force=bool(args.get("force")),
            check_only=bool(args.get("check_only")),
        )
    except ValueError as exc:
        return runner.fail_block(
            "playwright:install",
            "opções inválidas",
            str(exc),
            settings=cfg,
            exit_code=2,
            started=started,
        )
    except OSError as exc:
        return runner.fail_block(
            "playwright:install",
            "falha ao instalar o ambiente",
            f"{type(exc).__name__}: {exc}",
            settings=cfg,
            exit_code=1,
            started=started,
        )

    report = result["report"]
    actions = result["actions"]
    ok = bool(result["ok"])
    details = _render_report(
        report,
        actions=actions,
        skip_browsers=bool(result.get("skip_browsers")),
        check_only=bool(result.get("check_only")),
    )
    summary = _summary(report, skip_browsers=bool(result.get("skip_browsers")))
    duration_ms = int((time.perf_counter() - started) * 1000)
    truncated = output.emit_block(
        "playwright:install",
        summary,
        details,
        status="success" if ok else "error",
        exit_code=0 if ok else 1,
        duration_ms=duration_ms,
        artifacts=[],
        max_chars=cfg.max_chars,
    )
    return ok, {
        "status": "success" if ok else "error",
        "ok": ok,
        "summary": summary,
        "truncated": truncated,
        "actions": [
            {"name": action.get("name"), "ok": action.get("ok")}
            for action in actions
        ],
    }


def doctor(pack, args):
    started = time.perf_counter()
    cfg = load_settings()
    browsers = args.get("browser") or None
    verbose = bool(args.get("verbose"))
    report = env.verify_environment(cfg, browsers=browsers)
    ok = bool(report.get("ok"))
    details = _render_report(report, verbose=verbose)
    summary = _summary(report)
    duration_ms = int((time.perf_counter() - started) * 1000)
    truncated = output.emit_block(
        "playwright:doctor",
        summary,
        details,
        status="success" if ok else "error",
        exit_code=0 if ok else 1,
        duration_ms=duration_ms,
        artifacts=[],
        max_chars=cfg.max_chars,
    )
    return ok, {
        "status": "success" if ok else "error",
        "ok": ok,
        "summary": summary,
        "truncated": truncated,
    }


def version(pack, args):
    started = time.perf_counter()
    cfg = load_settings()
    verbose = bool(args.get("verbose"))
    resolution = env.resolve_cli(cfg)
    if not resolution.found:
        return runner.missing_cli_block(
            "playwright:version",
            "version",
            cfg,
            started=started,
            reason=resolution.reason,
        )

    result = run_process(
        [*resolution.prefix, "--version"], timeout_ms=15_000, cwd=str(Path.cwd())
    )
    duration_ms = int((time.perf_counter() - started) * 1000)
    exit_code = 124 if result.timed_out else result.returncode
    ok = not result.timed_out and result.returncode == 0
    details = strip_ansi(combine_output(result)).strip() or "(sem saída)"
    parsed = env.parse_version(details)
    cli_version = ".".join(str(part) for part in parsed) if parsed else None
    summary = (
        f"playwright-cli {cli_version}" if ok and cli_version else (
            f"version: ok" if ok else f"version: erro ({first_line(result.stderr) or exit_code})"
        )
    )
    if verbose:
        node = env.node_info(cfg)
        npm = env.npm_info(cfg)
        extra = [
            "",
            "Detalhes:",
            f"origem: {resolution.source}",
            f"entry: {resolution.entry or '-'}",
            f"node: {node.get('version') or '-'} ({node.get('path') or '-'})",
            f"npm: {npm.get('version') or '-'} ({npm.get('path') or '-'})",
            f"install_dir: {cfg.install_dir}",
            f"output_dir: {cfg.output_dir}",
        ]
        details = details + "\n" + "\n".join(extra)

    truncated = output.emit_block(
        "playwright:version",
        summary,
        details,
        status="success" if ok else "error",
        exit_code=exit_code,
        duration_ms=duration_ms,
        artifacts=[],
        max_chars=cfg.max_chars,
    )
    return ok, {
        "status": "success" if ok else "error",
        "version": cli_version,
        "source": resolution.source,
        "summary": summary,
        "truncated": truncated,
    }


def commands(pack, args):
    command = args.get("command")
    argv = ["--help"]
    if command:
        argv.append(str(command))
    return runner.run_playwright(
        argv,
        task="playwright:commands",
        command_name="help" if not command else str(command),
    )


def help_command(pack, argv):
    options = [str(item) for item in argv]
    if not options:
        return runner.fail_block(
            "playwright:help-command",
            "informe o comando do playwright-cli",
            "Uso: /playwright help-command <comando>\n"
            "Exemplo: /playwright help-command click",
        )
    return runner.run_playwright(
        ["--help", *options],
        task="playwright:help-command",
        command_name="help",
    )
