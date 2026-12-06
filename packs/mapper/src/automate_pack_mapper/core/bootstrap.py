"""Checagem das dependências Python do mapper.

O mapper **não** altera mais o ``sys.path`` do processo. As dependências
(pyperclip, sqlglot e, opcionalmente, ast-grep-py) ficam no
``requirements-mapper.txt`` da raiz e devem estar no interpretador que roda o
CLI; o ``/mapper install`` instala esse arquivo no interpretador do CLI. PyYAML é
opcional e só serve para ler configurações legadas em YAML.
"""

import importlib.util
import sys

DEFAULT_REQUIRED = ("sqlglot", "pyperclip")
REQUIREMENTS = "requirements.txt"


def _available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


def missing(required=DEFAULT_REQUIRED) -> list[str]:
    return [name for name in required if not _available(name)]


def hint(missing_names=None) -> str:
    names = ", ".join(missing_names or missing()) or "dependências do mapper"
    return (
        f"{names} não instaladas no interpretador atual ({sys.executable}). "
        f"Rode `uv pip install --python {sys.executable} -r {REQUIREMENTS}` ou `/mapper install`."
    )


def ensure_deps(required=DEFAULT_REQUIRED) -> bool:
    """``True`` quando as dependências estão importáveis; não mexe no ``sys.path``."""
    return not missing(required)
