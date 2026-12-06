"""Monta a release dos packs: ``.matepack`` + ``release.json``.

O núcleo é publicado separadamente em ``auto-mate``. Este manifesto declara
``core_api`` e a lista de packs; o instalador do núcleo lê este arquivo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from automate.matepack import build as build_matepack  # noqa: E402

META = "automate-pack.json"
CORE_API = ">=3,<4"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_packs(dest: Path) -> list[dict]:
    packs: list[dict] = []
    for meta_file in sorted((ROOT / "packs").glob(f"*/{META}")):
        pack = meta_file.parent
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        version = str(meta.get("version") or "0.0.0")
        command = str(meta.get("command") or pack.name)
        archive = dest / f"{command}-{version}.matepack"
        build_matepack(pack, archive)
        packs.append(
            {
                "command": command,
                "version": version,
                "api": str(meta.get("api") or CORE_API),
                "file": archive.name,
                "sha256": _sha256(archive),
            }
        )
        print(f"matepack: {archive.name}", flush=True)
    return packs


def build_manifest(dest: Path, packs: list[dict]) -> Path:
    target = dest / "release.json"
    manifest = {
        "schema": 1,
        "core_api": CORE_API,
        "packs": {item["command"]: item for item in packs},
        "notes": "",
    }
    target.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"release.json: {target.name}", flush=True)
    return target


def checksums(dest: Path) -> Path:
    lines = []
    for path in sorted(dest.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS":
            lines.append(f"{_sha256(path)}  {path.name}")
    target = dest / "SHA256SUMS"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/release.py")
    parser.add_argument("--out", default="dist", help="diretório de artefatos")
    parser.add_argument("--clean", action="store_true", help="limpa o destino antes")
    args = parser.parse_args(argv)

    dest = (ROOT / args.out).resolve()
    if args.clean and dest.is_dir():
        for item in dest.iterdir():
            shutil.rmtree(item) if item.is_dir() else item.unlink()
    dest.mkdir(parents=True, exist_ok=True)

    packs = build_packs(dest)
    build_manifest(dest, packs)
    sums = checksums(dest)
    print(f"checksums: {sums}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
