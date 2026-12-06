"""Compatibilidade: a implementação de redact vive em :mod:`core.security.redact`.

Mantido durante a migração para o MCP nativo; os imports do mapper continuam
funcionando sem duplicar a política.
"""

from automate.security.redact import *  # noqa: F401,F403
from automate.security.redact import (  # noqa: F401
    DEFAULT_APPLY_TO,
    DEFAULT_PATTERNS,
    DEFAULT_SECRET_NAMES,
    MASK_COLUMN,
    MASK_SECRET,
    RedactPolicy,
    applies,
    column_matches,
    format_stats,
    get_policy,
    mask_rows,
    merge_stats,
    redact_personal,
    redact_secrets,
    redact_source,
    redact_text,
)
