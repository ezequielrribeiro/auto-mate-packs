"""Fachada de compatibilidade do CLI dos packs do mapper.

O despacho real é o ``PackCommand`` do core; este módulo mantém ``execute()``
para hosts e testes que chamavam o antigo CLI interno e reexporta ``_single``
como sinônimo de ``commands.run_task``.
"""

from __future__ import annotations

from .commands import run_task as _single  # noqa: F401 - compatibilidade


def execute(pack_id: str, argv: list[str]) -> tuple[bool, dict]:
    """Executa ``/<pack> <argv>`` pelo despachante de packs do core."""
    from automate.packs.dispatch import PackCommand

    from .packs import manifests

    manifest = manifests().get(pack_id)
    if manifest is None:
        return False, {"error": f"pack desconhecido: {pack_id}"}
    return PackCommand(manifest).execute(list(argv))
