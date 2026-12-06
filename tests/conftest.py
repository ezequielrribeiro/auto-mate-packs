"""Setup dos testes dos packs.

O núcleo ``automate`` vem do repositório irmão ``auto-mate`` (editable via
``tool.uv.sources``). Os packs são descobertos pelo mesmo caminho do store.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"

# Os packs do workspace são descobertos por entry point (uv sync
# --all-packages). Não usar AUTOMATE_PACKS aqui para evitar duplicidade
# path + entrypoint.
os.environ.pop("AUTOMATE_PACKS", None)
os.environ.setdefault(
    "AUTOMATE_HOME", tempfile.mkdtemp(prefix="automate-packs-tests-")
)

if PACKS.is_dir():
    for item in sorted(PACKS.iterdir()):
        source = item / "src"
        if (item / "automate-pack.json").is_file() and source.is_dir():
            if str(source) not in sys.path:
                sys.path.insert(0, str(source))
