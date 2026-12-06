"""Tarefa ``knowledge:evals``: evals do brief/blast e gate de regressão (F0)."""

from __future__ import annotations

import json

from .. import evals
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_bool, as_int


def handle(ctx, params):
    budget = max(as_int(params.get("budget"), 6000), 500)
    max_paths = max(as_int(params.get("max_paths"), 5), 1)
    data, path = evals.run(
        ctx,
        write=as_bool(params.get("write"), False),
        blast=as_bool(params.get("blast"), True),
        depth=max(as_int(params.get("depth"), 1), 1),
        budget=budget,
        max_paths=max_paths,
    )
    aggregate = data["aggregate"]
    min_recall = float(as_int(params.get("min_recall"), 0))
    fail_on_regression = as_bool(params.get("fail_on_regression"), True)
    failures = []
    if aggregate["recall_at_5"] < min_recall:
        failures.append(
            f"recall@5 {aggregate['recall_at_5']} abaixo do mínimo {min_recall}"
        )
    if (
        fail_on_regression
        and aggregate["tasks"]
        and aggregate["recall_at_5"] < aggregate["baseline_recall_at_5"]
    ):
        failures.append(
            f"recall@5 {aggregate['recall_at_5']} abaixo do baseline "
            f"{aggregate['baseline_recall_at_5']}"
        )

    if as_bool(params.get("json")):
        details = json.dumps(data, ensure_ascii=False, indent=2)
    else:
        details = evals.describe(data)
    if path:
        details += f"\n\nresultado gravado em: {path}"
    if failures:
        details += "\n\n" + "\n".join(f"- FALHA: {item}" for item in failures)

    return TaskResult(
        not failures,
        f"evals: recall@5 {aggregate['recall_at_5']} em {aggregate['tasks']} tarefa(s)"
        + (" — regressão" if failures else ""),
        details=details,
        exit_code=0 if not failures else 2,
        status="success" if not failures else "failure",
        meta={
            "recall_at_5": aggregate["recall_at_5"],
            "baseline_recall_at_5": aggregate["baseline_recall_at_5"],
            "tasks": aggregate["tasks"],
        },
    )


register(
    TaskSpec(
        name="knowledge:evals",
        pack="mapper",
        intent="read",
        description="Executa as evals do brief/blast e falha em regressão",
        required=[],
        optional=[
            "budget",
            "max_paths",
            "blast",
            "depth",
            "json",
            "write",
            "min_recall",
            "fail_on_regression",
        ],
        handler=handle,
    )
)
