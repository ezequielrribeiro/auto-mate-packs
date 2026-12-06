"""Refresh opt-in do mapa (F3b).

Nada é reindexado implicitamente: ``--refresh`` (ou ``refresh.mode`` diferente
de ``off``) roda o ``code:skeleton`` incremental, que reindexa só os arquivos
com mtime/tamanho diferentes. ``--no-refresh`` e ``MAPPER_NO_REFRESH=1``
desligam mesmo quando o modo está configurado.
"""

from __future__ import annotations

import os

from automate_pack_mapper.core.util import as_bool

VALID_MODES = ("off", "stat", "hash")


def mode(ctx) -> str:
    value = str(((ctx.config or {}).get("refresh") or {}).get("mode") or "off").lower()
    return value if value in VALID_MODES else "off"


def requested(ctx, params) -> bool:
    if as_bool(params.get("no_refresh")):
        return False
    if os.environ.get("MAPPER_NO_REFRESH", "").strip().lower() in {"1", "true", "yes"}:
        return False
    if as_bool(params.get("refresh")):
        return True
    return mode(ctx) in ("stat", "hash")


def maybe(ctx, params):
    """Executa o refresh quando pedido; ``None`` quando não há nada a fazer."""
    if not requested(ctx, params):
        return None
    from .tasks import skeleton

    return skeleton.handle(ctx, {"full": False})
