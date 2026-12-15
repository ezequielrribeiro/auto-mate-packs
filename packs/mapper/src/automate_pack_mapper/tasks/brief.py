"""Tarefa code:brief — pacote de contexto ancorado (M2)."""

import json

from .. import briefing, metrics, refresh
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import as_bool
from automate_pack_mapper.core import redact


def handle(ctx, params):
    refreshed = refresh.maybe(ctx, params)
    if refreshed is not None and not refreshed.success:
        return refreshed
    packet = briefing.build(ctx, params)
    if packet.get("error"):
        return TaskResult(
            False,
            packet["error"],
            details=packet.get("hint") or "",
            exit_code=2,
        )

    if as_bool(params.get("json")):
        text = json.dumps(packet, ensure_ascii=False, indent=2)
    else:
        text = briefing.render(packet)

    policy = redact.get_policy(ctx.config)
    text, stats = redact.redact_text(text, policy)
    if stats:
        text += f"\n\n[redact: {redact.format_stats(stats)}]\n"

    anchor = packet["anchor"]
    metrics.record(
        ctx,
        "code:brief",
        {
            "anchor": f"{anchor['type']}:{anchor['value']}",
            "tokens": int(packet["budget"]["estimated"]),
            "read_first": len(packet.get("read_first") or []),
            "notes": len(packet.get("notes") or []),
            "truncated": bool(packet["budget"]["truncated"]),
        },
    )
    return TaskResult(
        True,
        f"brief: {anchor['type']} {anchor['value']} "
        f"({packet['budget']['estimated']} tok)",
        details=text,
        meta={
            "tokens": int(packet["budget"]["estimated"]),
            "omissions": len(packet.get("omissions") or []),
            "truncated": bool(packet["budget"]["truncated"]),
        },
    )


register(
    TaskSpec(
        name="code:brief",
        pack="mapper",
        intent="read",
        description="Pacote limitado de contexto para um path, tabela, símbolo ou diretório",
        required=[],
        optional=[
            "path",
            "table",
            "database",
            "symbol",
            "dir",
            "changed",
            "query",
            "mode",
            "budget",
            "max_paths",
            "max_tables",
            "json",
            "refresh",
            "no_refresh",
        ],
        handler=handle,
    )
)
