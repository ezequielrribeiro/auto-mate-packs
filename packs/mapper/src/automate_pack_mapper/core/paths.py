"""Caminhos compartilhados do mapper (workspace e home)."""

import os
from pathlib import Path

from automate import paths

MAPPER_HOME = Path(
    os.environ.get("MAPPER_HOME") or paths.packs_store_dir() / "mapper"
)
WORKSPACE = Path(
    os.environ.get("MAPPER_WORKSPACE")
    or os.environ.get("HARNESS_WORKSPACE")
    or paths.pack_state_dir("mapper")
)
