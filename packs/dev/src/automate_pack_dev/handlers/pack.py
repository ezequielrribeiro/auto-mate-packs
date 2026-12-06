"""``/dev pack``: gera o ``.matepack`` de um pack para distribuir/instalar offline."""

from __future__ import annotations

import json
from pathlib import Path

from automate.matepack import build


def _resolve_source(name: str) -> Path | None:
    candidate = Path(name)
    if (candidate / "automate-pack.json").is_file():
        return candidate
    fallback = Path("packs") / name
    if (fallback / "automate-pack.json").is_file():
        return fallback
    return None


def run(pack, parsed):
    name = str(parsed["name"]).strip()
    source = _resolve_source(name)
    if source is None:
        print(
            f"[red]pack não encontrado: {name} "
            "(informe a pasta ou use o nome em packs/)[/red]"
        )
        return False, {"error": "pack não encontrado", "name": name}

    try:
        meta = json.loads(
            (source / "automate-pack.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        print(f"[red]automate-pack.json inválido: {exc}[/red]")
        return False, {"error": str(exc), "path": str(source)}

    command = str(meta.get("command") or source.name)
    version = str(meta.get("version") or "0.0.0")
    out = parsed.get("out") or str(
        source / "dist" / f"{command}-{version}.matepack"
    )
    target = Path(out)

    if target.exists() and not parsed.get("force"):
        print(f"[red]{target} já existe; use --force para sobrescrever[/red]")
        return False, {"error": "arquivo já existe", "path": str(target)}

    try:
        archive = build(source, target)
    except (ValueError, OSError) as exc:
        print(f"[red]falha ao gerar o .matepack: {exc}[/red]")
        return False, {"error": str(exc), "path": str(target)}

    print(f"📦 {archive}")
    print(f"Instale com: /pack install --ref {archive}")
    return True, {
        "command": command,
        "version": version,
        "path": str(archive),
        "source": str(source),
    }
