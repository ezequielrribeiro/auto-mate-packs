"""Gera a seção ``mapper`` no ``automate.local.json``.

Chamado pelo ``install.ps1`` depois de criar o depend?ncias do plugin, para que a
seção fique com caminhos absolutos (independentes do diretório atual). O
``mapper.yaml`` legado continua sendo aceito na leitura.

Roda no interpretador do CLI (não no venv do pack), porque importa
``automate`` para gravar no overlay local.
"""

import argparse
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
# O pai do pacote (packs/mapper no instalado, packs/mapper/src no checkout) é
# quem torna `automate_pack_mapper` importável no Python do CLI.
_PACK_ROOT = Path(__file__).resolve().parents[2]
if str(_PACK_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACK_ROOT))

# Checkout/portátil: o núcleo fica em <root>/src. No pip o pacote já importa.
for _parent in Path(__file__).resolve().parents:
    _candidate = _parent / "src"
    if (_candidate / "automate").is_dir():
        if str(_candidate) not in sys.path:
            sys.path.insert(0, str(_candidate))
        break

from automate_pack_mapper.config_template import write_default_config  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="sobrescreve o config")
    parser.add_argument(
        "--workspace",
        default=None,
        help="workspace do mapper (padrão: state dir do usuário)",
    )
    args = parser.parse_args()

    target = write_default_config(
        PLUGIN_ROOT, force=args.force, workspace=args.workspace
    )
    print(f"config: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
