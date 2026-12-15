"""Tarefa ``code:recall``: pergunta em linguagem natural -> âncora de código.

O ranking é determinístico e transparente (sem embeddings, stemming ou
stopwords). A saída é ``mapper.recall.v1`` com os candidatos, o motivo de cada
um e o próximo comando. Quando o mapa não existe, devolve um ``hint`` explícito
em vez de inventar uma âncora.
"""

from __future__ import annotations

import json
import os
import re

from .. import graphdb, metrics
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.databases import qualified_name
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_bool, as_int, legacy_repo, workspace

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
DEFAULT_LIMIT = 5
MAX_LIMIT = 20
DEFAULT_MIN_SCORE = 30


def _tokens(query: str) -> list[str]:
    seen: set[str] = set()
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(query or ""):
        token = raw.lower()
        if not token or token in seen:
            continue
        seen.add(token)
        tokens.append(token)
    # Identificadores maiores primeiro: "devolver" vale mais que "de".
    return sorted(tokens, key=lambda item: (-len(item), item))


def _short_penalty(token: str) -> float:
    if len(token) <= 2:
        return 0.25
    if len(token) == 3:
        return 0.6
    return 1.0


def _score_name(name: str, tokens: list[str]) -> tuple[float, str]:
    """Pontua um identificador contra os tokens (exato > prefixo > contém)."""
    value = (name or "").lower()
    if not value:
        return 0.0, ""
    best = (0.0, "")
    for token in tokens:
        weight = _short_penalty(token)
        if value == token:
            score = 120 * weight
            reason = f"nome exato: {name}"
        elif value.startswith(token):
            score = 70 * weight
            reason = f"nome com prefixo: {name}"
        elif token in value:
            score = 35 * weight
            reason = f"nome contém: {name}"
        else:
            continue
        if score > best[0]:
            best = (score, reason)
    return best


def _score_path(path: str, tokens: list[str]) -> tuple[float, str]:
    value = (path or "").replace("\\", "/").lower()
    if not value:
        return 0.0, ""
    segments = [part for part in value.split("/") if part]
    basename = segments[-1] if segments else value
    best = (0.0, "")
    for token in tokens:
        weight = _short_penalty(token)
        score = 0.0
        reason = ""
        if basename == token or basename.rsplit(".", 1)[0] == token:
            score = 75 * weight
            reason = f"arquivo: {path}"
        elif token in segments:
            score = 55 * weight
            reason = f"segmento do caminho: {path}"
        elif any(segment.startswith(token) for segment in segments):
            score = 35 * weight
            reason = f"prefixo do caminho: {path}"
        elif token in value:
            score = 15 * weight
            reason = f"caminho contém: {path}"
        if score > best[0]:
            best = (score, reason)
    return best


def _map_available(ctx) -> bool:
    skeleton = os.path.join(workspace(ctx), "knowledge", "skeleton", "project.json")
    return os.path.isfile(skeleton) or os.path.isfile(graphdb.db_path(ctx))


def _candidate_key(kind: str, value: str, file: str = "") -> tuple[str, str, str]:
    return kind, (value or "").lower(), (file or "").replace("\\", "/").lower()


def _add(candidates: dict, key, anchor: dict, score: float, reason: str) -> None:
    if score <= 0:
        return
    current = candidates.get(key)
    if current is None or score > current["score"]:
        candidates[key] = {
            "anchor": anchor,
            "score": round(float(score), 2),
            "reason": reason,
        }


def _collect(ctx, tokens: list[str], path_filter: str) -> tuple[list[dict], bool]:
    repo = legacy_repo(ctx)
    candidates: dict = {}
    inbound = graphdb.inbound_by_file(ctx)
    conn = graphdb.connect(ctx)
    try:
        symbol_rows = conn.execute(
            "SELECT name, file_path, line_start, line_end, kind FROM symbols"
        ).fetchall()
        for row in symbol_rows:
            score, reason = _score_name(str(row["name"]), tokens)
            if not score and path_filter:
                # O filtro de path também pode trazer símbolos pelo arquivo.
                pass
            if path_filter and not str(row["file_path"]).lower().startswith(path_filter):
                continue
            if score:
                file_path = str(row["file_path"])
                anchor = {
                    "type": "symbol",
                    "value": str(row["name"]),
                    "file": file_path,
                    "line": int(row["line_start"] or 0),
                    "kind": row["kind"] or "symbol",
                }
                score += min(inbound.get(file_path, 0), 20) * 0.5
                _add(
                    candidates,
                    _candidate_key("symbol", str(row["name"]), file_path),
                    anchor,
                    score,
                    reason,
                )

        table_refs: set[tuple[str, str]] = set()
        for row in conn.execute("SELECT database, name FROM tables"):
            table_refs.add((str(row["database"] or ""), str(row["name"])))
        for row in conn.execute("SELECT DISTINCT database, table_name FROM table_ops"):
            table_refs.add((str(row["database"] or ""), str(row["table_name"])))
        for database, name in sorted(table_refs):
            score, reason = _score_name(name, tokens)
            if not score:
                continue
            value = qualified_name(database, name) if database else name
            anchor = {"type": "table", "value": value}
            if database:
                anchor["database"] = database
            _add(
                candidates,
                _candidate_key("table", value),
                anchor,
                score,
                reason,
            )

        file_rows = conn.execute("SELECT path, loc FROM files").fetchall()
        for row in file_rows:
            file_path = str(row["path"])
            if path_filter and not file_path.lower().startswith(path_filter):
                continue
            score, reason = _score_path(file_path, tokens)
            if not score:
                continue
            score += min(inbound.get(file_path, 0), 20) * 0.25
            score += min(int(row["loc"] or 0), 2000) / 1000
            _add(
                candidates,
                _candidate_key("path", file_path),
                {"type": "path", "value": file_path},
                score,
                reason,
            )
    finally:
        conn.close()

    ordered = sorted(
        candidates.values(),
        key=lambda item: (
            -item["score"],
            -int(bool(item["anchor"].get("file"))),
            item["anchor"].get("value", ""),
            item["anchor"].get("file", ""),
        ),
    )
    return ordered, bool(ordered)


def _next_command(anchor: dict) -> str:
    kind = anchor.get("type")
    value = anchor.get("value")
    if kind == "path":
        return f"`code:brief --path {value}`"
    if kind == "table":
        return f"`code:brief --table {value}`"
    if kind == "symbol":
        if anchor.get("file"):
            return f"`code:brief --path {anchor['file']}` (símbolo `{value}`)"
        return f"`code:brief --symbol {value}`"
    return "`code:brief`"


def _render(payload: dict) -> str:
    lines = [
        f"# Recall: {payload['query']}",
        "",
        f"- correspondência: {'sim' if payload['matched'] else 'não'}",
        f"- store: {'disponível' if payload['map'] else 'ausente'}",
        "",
    ]
    if payload.get("hint"):
        lines.extend([f"> {payload['hint']}", ""])
    for index, item in enumerate(payload.get("candidates") or [], 1):
        anchor = item["anchor"]
        label = anchor.get("value")
        extra = f" ({anchor['file']}:{anchor.get('line')})" if anchor.get("file") else ""
        lines.append(
            f"{index}. [{anchor['type']}] `{label}`{extra} — {item['score']:.0f} — "
            f"{item['reason']} — próximo: {item['next']}"
        )
    if not payload.get("candidates"):
        lines.append("- (nenhum candidato)")
    return "\n".join(lines)


def best_anchor(ctx, query: str, *, path: str | None = None, min_score: float = DEFAULT_MIN_SCORE):
    """Melhor âncora para ``query`` ou ``None`` (usada pelo ``code:brief --query``)."""
    tokens = _tokens(query)
    if not tokens or not _map_available(ctx):
        return None
    normalized = str(path or "").replace("\\", "/").lower().lstrip("./")
    ordered, _matched = _collect(ctx, tokens, normalized)
    for item in ordered:
        if item["score"] >= min_score:
            return item
    return None


def anchor_params(item: dict) -> dict:
    """Converte um candidato do recall em parâmetros do ``code:brief``."""
    anchor = item.get("anchor") or {}
    kind = anchor.get("type")
    if kind == "path":
        return {"path": anchor["value"]}
    if kind == "table":
        return {"table": anchor["value"]}
    if kind == "symbol":
        return {"symbol": anchor["value"]}
    return {}


def handle(ctx, params):
    query = str(params.get("query") or "").strip()
    if not query:
        return TaskResult(False, "parâmetro 'query' obrigatório", exit_code=2)

    map_available = _map_available(ctx)
    tokens = _tokens(query)
    if not map_available:
        payload = {
            "schema": "mapper.recall.v1",
            "query": query,
            "matched": False,
            "map": False,
            "candidates": [],
            "best": None,
            "hint": "mapa ausente: rode `code:skeleton` (e `db:links` para tabelas)",
        }
    elif not tokens:
        payload = {
            "schema": "mapper.recall.v1",
            "query": query,
            "matched": False,
            "map": True,
            "candidates": [],
            "best": None,
            "hint": "a pergunta não tem identificadores pesquisáveis",
        }
    else:
        limit = max(1, min(as_int(params.get("limit"), DEFAULT_LIMIT), MAX_LIMIT))
        min_score = float(as_int(params.get("min_score"), DEFAULT_MIN_SCORE))
        path_filter = str(params.get("path") or "").replace("\\", "/").lower().lstrip("./")
        ordered, _matched = _collect(ctx, tokens, path_filter)
        selected = [item for item in ordered if item["score"] >= min_score][:limit]
        for item in selected:
            item["next"] = _next_command(item["anchor"])
        payload = {
            "schema": "mapper.recall.v1",
            "query": query,
            "matched": bool(selected),
            "map": True,
            "candidates": selected,
            "best": selected[0] if selected else None,
            "hint": (
                ""
                if selected
                else "nenhum candidato acima do corte; reduza `min_score` ou refine a pergunta"
            ),
        }

    if as_bool(params.get("json")):
        details = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        details = _render(payload)

    total = len(payload.get("candidates") or [])
    metrics.record(
        ctx,
        "code:recall",
        {
            "query": query,
            "matched": bool(payload.get("matched")),
            "candidates": total,
            "map": bool(payload.get("map")),
        },
    )
    return TaskResult(
        True,
        f"recall: {total} candidato(s) para {query!r}",
        details=details,
        meta={
            "matched": bool(payload.get("matched")),
            "candidates": total,
            "map": bool(payload.get("map")),
        },
    )


register(
    TaskSpec(
        name="code:recall",
        pack="mapper",
        intent="read",
        description="Resolve uma pergunta em linguagem natural para uma âncora de código",
        required=["query"],
        optional=["limit", "path", "json", "min_score"],
        handler=handle,
    )
)
