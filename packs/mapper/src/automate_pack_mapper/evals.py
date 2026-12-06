"""Evals determinísticos do brief e do blast (F0)."""

import json
import os
from datetime import datetime

from . import briefing, graphdb, manifest
from automate_pack_mapper.core.util import legacy_repo, workspace

# Casos-ouro do brief na fixture ``exemplo-locadora``. Projetos reais podem
# fornecer um gold próprio (``evals.gold`` na config ou no teste).
GOLD = (
    {
        "id": "aluguel-status",
        "anchor": "table",
        "value": "tb_alugueis",
        "expected": [
            "codigo-fonte/aluguel/alugar.php",
            "codigo-fonte/aluguel/devolver.php",
        ],
    },
    {
        "id": "veiculos-writes",
        "anchor": "table",
        "value": "tb_veiculos",
        "expected": [
            "codigo-fonte/aluguel/alugar.php",
            "codigo-fonte/aluguel/devolver.php",
            "codigo-fonte/cadastro/veiculo.php",
        ],
    },
    {
        "id": "clientes",
        "anchor": "table",
        "value": "tb_clientes",
        "expected": [
            "codigo-fonte/cadastro/cliente.php",
            "codigo-fonte/aluguel/alugar.php",
        ],
    },
    {
        "id": "categorias",
        "anchor": "table",
        "value": "tb_categorias",
        "expected": [
            "codigo-fonte/aluguel/alugar.php",
            "codigo-fonte/cadastro/veiculo.php",
        ],
    },
    {
        "id": "pagamentos",
        "anchor": "table",
        "value": "tb_pagamentos",
        "expected": ["codigo-fonte/aluguel/devolver.php"],
    },
    {
        "id": "symbol-conectar",
        "anchor": "symbol",
        "value": "conectar",
        "expected": ["codigo-fonte/includes/conexao.php"],
    },
    {
        "id": "symbol-calcular-total",
        "anchor": "symbol",
        "value": "calcular_total",
        "expected": ["codigo-fonte/includes/funcoes.php"],
    },
    {
        "id": "symbol-limpar",
        "anchor": "symbol",
        "value": "limpar",
        "expected": ["codigo-fonte/includes/funcoes.php"],
    },
    {
        "id": "symbol-indice",
        "anchor": "symbol",
        "value": "fetch_assoc",
        "expected": [],
        "optional": True,
    },
    {
        "id": "path-devolver",
        "anchor": "path",
        "value": "codigo-fonte/aluguel/devolver.php",
        "expected": ["codigo-fonte/aluguel/devolver.php"],
    },
    {
        "id": "path-alugar",
        "anchor": "path",
        "value": "codigo-fonte/aluguel/alugar.php",
        "expected": ["codigo-fonte/aluguel/alugar.php"],
    },
    {
        "id": "path-veiculo",
        "anchor": "path",
        "value": "codigo-fonte/cadastro/veiculo.php",
        "expected": ["codigo-fonte/cadastro/veiculo.php"],
    },
    {
        "id": "path-cliente",
        "anchor": "path",
        "value": "codigo-fonte/cadastro/cliente.php",
        "expected": ["codigo-fonte/cadastro/cliente.php"],
    },
    {
        "id": "path-funcoes",
        "anchor": "path",
        "value": "codigo-fonte/includes/funcoes.php",
        "expected": ["codigo-fonte/includes/funcoes.php"],
    },
    {
        "id": "path-conexao",
        "anchor": "path",
        "value": "codigo-fonte/includes/conexao.php",
        "expected": ["codigo-fonte/includes/conexao.php"],
    },
    {
        "id": "path-index",
        "anchor": "path",
        "value": "codigo-fonte/index.php",
        "expected": ["codigo-fonte/index.php"],
    },
    {
        "id": "dir-aluguel",
        "anchor": "dir",
        "value": "codigo-fonte/aluguel",
        "expected": [
            "codigo-fonte/aluguel/alugar.php",
            "codigo-fonte/aluguel/devolver.php",
        ],
    },
    {
        "id": "dir-cadastro",
        "anchor": "dir",
        "value": "codigo-fonte/cadastro",
        "expected": [
            "codigo-fonte/cadastro/cliente.php",
            "codigo-fonte/cadastro/veiculo.php",
        ],
    },
    {
        "id": "dir-includes",
        "anchor": "dir",
        "value": "codigo-fonte/includes",
        "expected": [
            "codigo-fonte/includes/conexao.php",
            "codigo-fonte/includes/funcoes.php",
        ],
    },
    {
        "id": "changed-git",
        "anchor": "changed",
        "value": True,
        "expected": [],
        "requires_git": True,
        "optional": True,
    },
)

# Gold de blast separado (base + arquivos-irmãos esperados). O caso da fixture
# só roda quando o repositório é o próprio git root e coincide com ``repo``.
FIXTURE_REPO = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "fixture", "exemplo-locadora")
)
BLAST_GOLD = (
    {
        "id": "exemplo-locadora-blast",
        "repo": FIXTURE_REPO,
        "base": "HEAD~1",
        "expected": [
            "codigo-fonte/aluguel/alugar.php",
            "codigo-fonte/aluguel/devolver.php",
        ],
    },
)


def _configured_gold(ctx, key: str):
    value = (((ctx.config or {}).get("evals") or {}).get(key))
    if isinstance(value, (list, tuple)):
        return list(value)
    return None


def _is_git_root(repo: str) -> bool:
    state = manifest.git_state(repo)
    if not state.get("available"):
        return False
    return os.path.abspath(str(state.get("git_root") or "")) == os.path.abspath(repo)


def evaluate(ctx, gold=None, budget: int = 6000, max_paths: int = 5) -> dict:
    cases = []
    conn = graphdb.connect(ctx)
    try:
        baseline_paths = [row["path"] for row in conn.execute(
            "SELECT path FROM files ORDER BY path LIMIT ?", (max_paths,)
        ).fetchall()]
    finally:
        conn.close()
    repo = legacy_repo(ctx)
    for case in gold or _configured_gold(ctx, "gold") or GOLD:
        if case.get("requires_git") and not _is_git_root(repo):
            cases.append({"id": case["id"], "skipped": "repositório não é git root"})
            continue
        if case.get("optional") and not case.get("expected"):
            cases.append({"id": case["id"], "skipped": "caso opcional sem gold"})
            continue
        params = {case["anchor"]: case["value"], "budget": budget, "max_paths": max_paths}
        packet = briefing.build(ctx, params)
        if packet.get("error"):
            cases.append({"id": case["id"], "error": packet["error"]})
            continue
        paths = [item["path"] for item in packet.get("read_first") or []]
        expected = list(case.get("expected") or [])
        found = [path for path in paths if path in expected]
        baseline_found = [path for path in baseline_paths if path in expected]
        cases.append(
            {
                "id": case["id"],
                "anchor": f"{case['anchor']}:{case['value']}",
                "expected": expected,
                "read_first": paths,
                "first_correct_file_at_1": bool(paths and paths[0] in expected),
                "recall_at_5": round(len(found) / len(expected), 3) if expected else 0.0,
                "irrelevant_reads": len([path for path in paths if path not in expected]),
                "missed_validation": 0 if packet.get("validation") else 1,
                "brief_tokens": int((packet.get("budget") or {}).get("estimated") or 0),
                "truncated": bool((packet.get("budget") or {}).get("truncated")),
                "baseline": {
                    "read_first": baseline_paths,
                    "first_correct_file_at_1": bool(
                        baseline_paths and baseline_paths[0] in expected
                    ),
                    "recall_at_5": round(len(baseline_found) / len(expected), 3)
                    if expected
                    else 0.0,
                    "irrelevant_reads": len(
                        [path for path in baseline_paths if path not in expected]
                    ),
                },
            }
        )

    valid = [case for case in cases if "error" not in case and "skipped" not in case]
    total_expected = sum(len(case["expected"]) for case in valid)
    total_found = sum(
        len([path for path in case["read_first"] if path in case["expected"]])
        for case in valid
    )
    baseline_found = sum(
        len([path for path in case["baseline"]["read_first"] if path in case["expected"]])
        for case in valid
    )
    aggregate = {
        "tasks": len(valid),
        "skipped": len(cases) - len(valid),
        "first_correct_at_1": sum(1 for case in valid if case["first_correct_file_at_1"]),
        "recall_at_5": round(total_found / total_expected, 3) if total_expected else 0.0,
        "irrelevant_reads": sum(case["irrelevant_reads"] for case in valid),
        "missed_validation": sum(case["missed_validation"] for case in valid),
        "brief_tokens_total": sum(case["brief_tokens"] for case in valid),
        "truncated": sum(1 for case in valid if case["truncated"]),
        "baseline_first_correct_at_1": sum(
            1 for case in valid if case["baseline"]["first_correct_file_at_1"]
        ),
        "baseline_recall_at_5": round(baseline_found / total_expected, 3)
        if total_expected
        else 0.0,
        "baseline_irrelevant_reads": sum(
            case["baseline"]["irrelevant_reads"] for case in valid
        ),
    }
    return {
        "schema": "mapper.evals.v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "budget": budget,
        "max_paths": max_paths,
        "cases": cases,
        "aggregate": aggregate,
    }


def evaluate_blast(ctx, gold=None, depth: int = 1) -> dict:
    from .tasks import blast

    repo = os.path.abspath(legacy_repo(ctx))
    cases = []
    for case in gold or _configured_gold(ctx, "blast") or BLAST_GOLD:
        expected_repo = case.get("repo")
        if expected_repo and os.path.abspath(str(expected_repo)) != repo:
            cases.append({"id": case["id"], "skipped": "gold de outro repositório"})
            continue
        if not _is_git_root(repo):
            cases.append({"id": case["id"], "skipped": "repositório não é git root"})
            continue
        result = blast.handle(
            ctx,
            {
                "base": case.get("base") or "HEAD~1",
                "depth": depth,
                "json": True,
            },
        )
        if not result.success:
            cases.append({"id": case["id"], "skipped": result.summary})
            continue
        packet = json.loads(result.details)
        paths = [item["path"] for item in packet.get("files") or []]
        expected = list(case.get("expected") or [])
        changed = [item["path"] for item in packet.get("changed_files") or []]
        found = [path for path in paths if path in expected]
        baseline_found = [path for path in changed if path in expected]
        cases.append(
            {
                "id": case["id"],
                "base": case.get("base"),
                "expected": expected,
                "files": paths,
                "baseline_files": changed,
                "recall_at_5": round(len(found) / len(expected), 3) if expected else 0.0,
                "baseline_recall_at_5": round(len(baseline_found) / len(expected), 3)
                if expected
                else 0.0,
                "callers": len(packet.get("callers") or []),
                "tables": len(packet.get("tables") or []),
            }
        )
    valid = [case for case in cases if "skipped" not in case]
    total_expected = sum(len(case["expected"]) for case in valid)
    total_found = sum(
        len([path for path in case["files"] if path in case["expected"]])
        for case in valid
    )
    # baseline = arquivos alterados no diff (o que um PR "sem blast" vê).
    baseline_found = sum(
        len([path for path in case.get("baseline_files", []) if path in case["expected"]])
        for case in valid
    )
    return {
        "schema": "mapper.evals.blast.v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "depth": depth,
        "cases": cases,
        "aggregate": {
            "tasks": len(valid),
            "skipped": len(cases) - len(valid),
            "recall_at_5": round(total_found / total_expected, 3)
            if total_expected
            else 0.0,
            "baseline_recall_at_5": round(baseline_found / total_expected, 3)
            if total_expected
            else 0.0,
        },
    }


def run(
    ctx,
    gold=None,
    write: bool = True,
    blast: bool = True,
    depth: int = 1,
    budget: int = 6000,
    max_paths: int = 5,
) -> tuple[dict, str | None]:
    data = evaluate(ctx, gold, budget=budget, max_paths=max_paths)
    if blast:
        data["blast"] = evaluate_blast(ctx, depth=depth)
    path = None
    if write:
        folder = os.path.join(workspace(ctx), "runs", "evals")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"brief-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    return data, path


def describe(data: dict) -> str:
    agg = data["aggregate"]
    lines = [
        f"evals: {agg['tasks']} tarefa(s)"
        + (f" ({agg['skipped']} ignorada(s))" if agg.get("skipped") else ""),
        f"- first_correct@1: {agg['first_correct_at_1']}/{agg['tasks']}",
        f"- recall@5: {agg['recall_at_5']}",
        f"- leituras irrelevantes: {agg['irrelevant_reads']}",
        f"- validação perdida: {agg['missed_validation']}",
        f"- tokens de brief: {agg['brief_tokens_total']}",
        f"- truncados: {agg['truncated']}",
        f"- baseline: first@1 {agg['baseline_first_correct_at_1']}/{agg['tasks']}, "
        f"recall@5 {agg['baseline_recall_at_5']}, "
        f"irrelevantes {agg['baseline_irrelevant_reads']}",
    ]
    blast = data.get("blast")
    if blast:
        bagg = blast["aggregate"]
        lines.append(
            f"- blast: recall@5 {bagg['recall_at_5']} "
            f"({bagg['tasks']} tarefa(s), {bagg.get('skipped', 0)} ignorada(s))"
        )
    lines.append("")
    for case in data["cases"]:
        if "error" in case:
            lines.append(f"- {case['id']}: erro ({case['error']})")
            continue
        if "skipped" in case:
            lines.append(f"- {case['id']}: ignorado ({case['skipped']})")
            continue
        lines.append(
            f"- {case['id']}: first={case['first_correct_file_at_1']} "
            f"recall={case['recall_at_5']} tokens={case['brief_tokens']}"
        )
    for case in (blast or {}).get("cases") or []:
        if "skipped" in case:
            lines.append(f"- blast/{case['id']}: ignorado ({case['skipped']})")
        else:
            lines.append(
                f"- blast/{case['id']}: recall={case['recall_at_5']} "
                f"callers={case['callers']} tabelas={case['tables']}"
            )
    return "\n".join(lines)
