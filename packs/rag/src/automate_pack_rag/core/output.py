"""Envelope ``automate-result`` e cópia opcional para o clipboard."""

from __future__ import annotations

import time

from automate.result_block import copy_to_clipboard, format_result, new_id


def build(
    task: str,
    summary: str,
    details: str,
    *,
    status: str = "ok",
    exit_code: int = 0,
    started: float | None = None,
    artifacts: list[str] | None = None,
    max_chars: int = 12000,
) -> tuple[str, bool]:
    duration_ms = (
        int((time.perf_counter() - started) * 1000) if started else 0
    )
    return format_result(
        new_id(),
        task,
        status,
        int(exit_code),
        duration_ms,
        str(summary),
        str(details or ""),
        list(artifacts or []),
        max_chars,
    )


def emit(
    task: str,
    summary: str,
    details: str,
    *,
    status: str = "ok",
    exit_code: int = 0,
    started: float | None = None,
    artifacts: list[str] | None = None,
    max_chars: int = 12000,
    clipboard: bool = False,
    print_block: bool = True,
) -> tuple[bool, bool]:
    """Imprime e, opcionalmente, copia o bloco; devolve ``(truncated, copied)``."""
    block, truncated = build(
        task,
        summary,
        details,
        status=status,
        exit_code=exit_code,
        started=started,
        artifacts=artifacts,
        max_chars=max_chars,
    )
    if print_block:
        print(block)
    copied = bool(clipboard) and copy_to_clipboard(block)
    return truncated, copied
