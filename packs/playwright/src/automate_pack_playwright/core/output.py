"""Envelope ``automate-result`` do pack ``/playwright``."""

from __future__ import annotations

from automate.api import format_result, new_id

DEFAULT_HINT = (
    "Refine com find/--depth/--filename, use --raw/--json ou aumente "
    "playwright.max_chars."
)


def build_block(
    task: str,
    summary: str,
    details: str,
    *,
    status: str = "success",
    exit_code: int = 0,
    duration_ms: int = 0,
    artifacts: list[str] | None = None,
    max_chars: int = 12_000,
    hint: str = DEFAULT_HINT,
) -> tuple[str, bool]:
    return format_result(
        new_id(),
        task,
        status,
        int(exit_code),
        int(duration_ms),
        str(summary),
        str(details or ""),
        list(artifacts or []),
        int(max_chars),
        hint,
    )


def emit_block(
    task: str,
    summary: str,
    details: str,
    *,
    status: str = "success",
    exit_code: int = 0,
    duration_ms: int = 0,
    artifacts: list[str] | None = None,
    max_chars: int = 12_000,
    hint: str = DEFAULT_HINT,
) -> bool:
    """Imprime o bloco e devolve ``truncated``."""
    block, truncated = build_block(
        task,
        summary,
        details,
        status=status,
        exit_code=exit_code,
        duration_ms=duration_ms,
        artifacts=artifacts,
        max_chars=max_chars,
        hint=hint,
    )
    print(block)
    return truncated
