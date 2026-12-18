"""Tarefa ``code:blast``: blast radius de um diff git (sob demanda).

Fluxo determinístico, sem arestas persistidas:

``git diff -U0 <base>...HEAD`` -> arquivos/faixas -> símbolos que cruzam as
faixas (``graph.sqlite``) -> chamadores ``in`` (``code:callers``) -> tabelas
tocadas pelos arquivos -> áreas afetadas.
"""

from __future__ import annotations

import json
import os
import re

from .. import graphdb, metrics
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.runner import run_process
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_bool, as_int, legacy_repo

HUNK_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")


def _git(repo: str, *args, timeout: float = 60):
    return run_process(["git", *args], cwd=repo, timeout=timeout)


def _repo_root(repo: str) -> tuple[str, str]:
    """Devolve ``(git_root, repo_relativo)`` ou ``("", "")`` fora de git."""
    result = _git(repo, "rev-parse", "--show-toplevel")
    if result.exit_code != 0:
        return "", ""
    root = os.path.abspath(result.stdout.strip())
    try:
        prefix = os.path.relpath(os.path.abspath(repo), root).replace("\\", "/")
    except ValueError:
        return "", ""
    return root, "" if prefix == "." else prefix


def _legacy_path(path: str, prefix: str) -> str:
    path = path.replace("\\", "/").lstrip("./")
    if prefix and (path == prefix or path.startswith(prefix + "/")):
        path = path[len(prefix) :].lstrip("/")
    return path


def _parse_diff(stdout: str, prefix: str) -> dict[str, list[tuple[int, int]]]:
    files: dict[str, list[tuple[int, int]]] = {}
    current = ""
    previous = ""
    for line in stdout.splitlines():
        if line.startswith("+++ "):
            value = line[4:].strip()
            if value == "/dev/null":
                current = previous
            else:
                current = _legacy_path(value[2:] if value.startswith("b/") else value, prefix)
            if current:
                files.setdefault(current, [])
            continue
        if line.startswith("--- "):
            value = line[4:].strip()
            if value != "/dev/null":
                previous = _legacy_path(value[2:] if value.startswith("a/") else value, prefix)
            continue
        match = HUNK_RE.match(line)
        if not match or not current:
            continue
        old_start, old_count = int(match.group(1)), int(match.group(2) or 1)
        new_start, new_count = int(match.group(3)), int(match.group(4) or 1)
        start = new_start if new_count else old_start
        count = new_count if new_count else old_count
        if count <= 0:
            start = max(start, 1)
            count = 1
        files.setdefault(current, []).append((start, start + count - 1))
    return files


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    ordered = sorted(ranges)
    merged: list[tuple[int, int]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _collect(ctx, files: dict[str, list[tuple[int, int]]], depth: int, max_symbols: int) -> dict:
    from . import jit

    symbols: list[dict] = []
    seen_symbols: set[tuple[str, str, int]] = set()
    for path in sorted(files):
        for symbol in graphdb.symbols_intersecting(ctx, path, _merge_ranges(files[path])):
            key = (path, str(symbol["name"]), int(symbol["line_start"] or 0))
            if key in seen_symbols:
                continue
            seen_symbols.add(key)
            symbols.append(
                {
                    "name": symbol["name"],
                    "kind": symbol.get("kind") or "symbol",
                    "file": path,
                    "line": int(symbol["line_start"] or 0),
                    "end": int(symbol["line_end"] or symbol["line_start"] or 0),
                }
            )

    callers: list[dict] = []
    seen_callers: set[tuple[str, str, int]] = set()
    for symbol in symbols:
        payload = jit.callers_data(
            ctx,
            symbol["name"],
            depth=depth,
            max_symbols=max_symbols,
        )
        for item in payload["callers"]:
            key = (item["file"], str(item["symbol"]), int(item["line"] or 0))
            if key in seen_callers:
                continue
            seen_callers.add(key)
            callers.append(item)
            if len(callers) >= max_symbols:
                break
        if len(callers) >= max_symbols:
            break

    table_ops = graphdb.tables_for_files(ctx, list(files))
    tables = sorted(
        (
            {
                "name": name,
                "database": item.get("database") or "",
                "writes": item["writes"],
                "reads": item["reads"],
                "files": item["files"],
            }
            for name, item in table_ops.items()
        ),
        key=lambda item: (-item["writes"], item["name"]),
    )
    return {"symbols": symbols, "callers": callers, "tables": tables}


def _affected_files(files, collect) -> list[dict]:
    merged: dict[str, dict] = {}
    for path, ranges in files.items():
        merged.setdefault(path, {"path": path, "score": 100, "reasons": []})
        merged[path]["reasons"].append(f"alterado ({len(ranges)} faixa(s))")
    for symbol in collect["symbols"]:
        item = merged.setdefault(symbol["file"], {"path": symbol["file"], "score": 90, "reasons": []})
        item["reasons"].append(f"símbolo alterado: {symbol['name']}")
    for caller in collect["callers"]:
        item = merged.setdefault(
            caller["file"],
            {"path": caller["file"], "score": 60 - min(int(caller["depth"]), 5) * 5, "reasons": []},
        )
        item["reasons"].append(f"chama {caller['called']}")
    for table in collect["tables"]:
        for path in table["files"]:
            item = merged.setdefault(path, {"path": path, "score": 50, "reasons": []})
            item["reasons"].append(f"opera em {table['name']}")
    ordered = sorted(merged.values(), key=lambda item: (-item["score"], item["path"]))
    for item in ordered:
        item["reasons"] = sorted(set(item["reasons"]))
    return ordered


def _render(payload: dict, markdown: bool = False) -> str:
    head = []
    if markdown:
        head = [
            "### Blast radius",
            "",
            f"- base: `{payload['base']}`",
            f"- confiança: {payload['confidence']}",
            f"- {len(payload['files'])} arquivo(s) afetado(s), "
            f"{len(payload['symbols'])} símbolo(s), {len(payload['tables'])} tabela(s)",
            "",
            "#### Arquivos",
            "",
        ]
    else:
        head = [
            f"# Blast: {payload['base']}",
            "",
            f"- confiança: {payload['confidence']}",
            f"- {len(payload['files'])} arquivo(s) afetado(s)",
            "",
            "## Arquivos",
            "",
        ]
    lines = list(head)
    for item in payload["files"]:
        lines.append(f"- `{item['path']}` — {', '.join(item['reasons'])}")
    if not payload["files"]:
        lines.append("- (nenhum arquivo no diff)")
    lines += ["", "## Símbolos alterados" if not markdown else "#### Símbolos alterados", ""]
    if payload["symbols"]:
        for item in payload["symbols"]:
            lines.append(
                f"- `{item['name']}` em `{item['file']}:{item['line']}-{item['end']}`"
            )
    else:
        lines.append("- (nenhum símbolo indexado nas faixas)")
    lines += ["", "## Chamadores" if not markdown else "#### Chamadores", ""]
    if payload["callers"]:
        for item in payload["callers"]:
            lines.append(
                f"- `{item['symbol']}` (`{item['file']}:{item['line']}`) chama "
                f"{item['called']} (d{item['depth']})"
            )
    else:
        lines.append("- (nenhum chamador encontrado)")
    lines += ["", "## Tabelas" if not markdown else "#### Tabelas", ""]
    if payload["tables"]:
        for item in payload["tables"]:
            lines.append(
                f"- `{item['name']}` — {item['writes']} escrita(s), {item['reads']} leitura(s)"
            )
    else:
        lines.append("- (nenhuma tabela relacionada)")
    if payload.get("truncated"):
        lines += ["", "> [truncado: limite de símbolos/chamadores atingido.]"]
    return "\n".join(lines)


def handle(ctx, params):
    repo = legacy_repo(ctx)
    root, prefix = _repo_root(repo)
    if not root:
        return TaskResult(
            False,
            "code:blast exige um repositório git",
            details=f"repositório: {repo}",
            exit_code=2,
            status="unavailable",
        )

    base = str(params.get("base") or "HEAD~1").strip()
    if not base or base.startswith("-"):
        return TaskResult(
            False,
            f"base inválida: {base!r} (informe uma ref git, sem começar por '-')",
            exit_code=2,
            status="denied",
        )
    check = _git(
        repo, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"
    )
    if check.exit_code != 0:
        return TaskResult(
            False,
            f"base/git inválido: {base}",
            details=(check.stderr or check.stdout or "").strip()[-2000:],
            exit_code=2,
        )

    diff = _git(repo, "diff", "-U0", "--no-color", f"{base}...HEAD", "--")
    if diff.timed_out:
        return TaskResult(False, "git diff: timeout", exit_code=124, status="timeout")
    if diff.exit_code != 0:
        return TaskResult(
            False,
            f"git diff falhou (exit {diff.exit_code})",
            details=(diff.stderr or "").strip()[-2000:],
            exit_code=diff.exit_code,
        )

    files = _parse_diff(diff.stdout, prefix)
    depth = max(1, min(as_int(params.get("depth"), 1), 10))
    max_symbols = max(1, min(as_int(params.get("max_symbols"), 100), 500))
    collected = _collect(ctx, files, depth, max_symbols)
    affected = _affected_files(files, collected)
    areas: dict[str, int] = {}
    for item in affected:
        directory = os.path.dirname(item["path"]) or "."
        areas[directory] = areas.get(directory, 0) + 1

    payload = {
        "schema": "mapper.blast.v1",
        "base": base,
        "depth": depth,
        "confidence": "heuristic",
        "changed_files": [
            {"path": path, "ranges": [list(item) for item in ranges]}
            for path, ranges in sorted(files.items())
        ],
        "symbols": collected["symbols"],
        "callers": collected["callers"],
        "tables": collected["tables"],
        "files": affected,
        "areas": [
            {"path": path, "files": count}
            for path, count in sorted(areas.items(), key=lambda item: (-item[1], item[0]))
        ],
        "truncated": len(collected["callers"]) >= max_symbols,
    }

    metrics.record(
        ctx,
        "code:blast",
        {
            "base": base,
            "files": len(payload["files"]),
            "callers": len(payload["callers"]),
            "tables": len(payload["tables"]),
        },
    )
    if as_bool(params.get("json")):
        details = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        details = _render(payload, markdown=str(params.get("format") or "").lower() == "markdown")
    return TaskResult(
        True,
        f"blast: {len(payload['files'])} arquivo(s), {len(payload['callers'])} chamador(es)",
        details=details,
        meta={
            "files": len(payload["files"]),
            "callers": len(payload["callers"]),
            "tables": len(payload["tables"]),
        },
    )


register(
    TaskSpec(
        name="code:blast",
        pack="mapper",
        intent="read",
        description="Blast radius de um diff git (arquivos, símbolos, chamadores e tabelas)",
        required=[],
        optional=["base", "format", "depth", "json", "max_symbols"],
        handler=handle,
    )
)
