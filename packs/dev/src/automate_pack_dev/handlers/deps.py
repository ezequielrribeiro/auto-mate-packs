"""``/dev deps``: instala as dependências de um pack em desenvolvimento.

Serve ao pack descoberto por diretório (fora do store, por exemplo via
``AUTOMATE_PACKS``); no fluxo instalado, ``/pack install`` e ``/pack update``
já instalam o ``requirements.txt``.
"""

from __future__ import annotations

import json

from automate.bootstrap.runtime import BootstrapError
from automate.packs import runtime as pack_runtime

from .pack import _resolve_source


def run(pack, parsed):
    source = _resolve_source(str(parsed["name"]))
    if source is None:
        print(f"[red]pack não encontrado: {parsed['name']}[/red]")
        return False, {"error": "pack não encontrado", "name": parsed["name"]}

    try:
        meta = json.loads(
            (source / "automate-pack.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        print(f"[red]automate-pack.json inválido: {exc}[/red]")
        return False, {"error": str(exc), "path": str(source)}

    if meta.get("runtime") != "uv":
        print(
            "[red]este pack não declara dependências próprias; adicione "
            '"runtime": "uv" ao automate-pack.json (ou instale-o com '
            "/pack install, que já resolve o requirements.txt)[/red]"
        )
        return False, {"error": "pack sem runtime=uv", "command": meta.get("command")}

    command = str(meta.get("command") or source.name)
    requirements = source / str(meta.get("requirements") or "requirements.txt")
    if not requirements.is_file():
        print(f"[red]requirements não encontrado: {requirements}[/red]")
        return False, {"error": "requirements ausente", "path": str(requirements)}

    try:
        target = pack_runtime.ensure_deps(
            command,
            requirements,
            force=bool(parsed.get("force")),
            offline=bool(parsed.get("offline")),
        )
    except (BootstrapError, OSError) as exc:
        print(f"[red]falha ao instalar as dependências: {exc}[/red]")
        return False, {"error": str(exc), "command": command}

    python = pack_runtime.pack_python(command)
    print(f"📦 dependências do /{command}: {target}")
    print(f"python: {python}")
    return True, {
        "command": command,
        "deps": str(target),
        "python": str(python),
        "requirements": str(requirements),
    }
