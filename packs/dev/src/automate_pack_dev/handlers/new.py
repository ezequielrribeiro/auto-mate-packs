"""``/dev new``: gera o esqueleto de um pack (pyproject + entry point)."""

import os
import re

NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
DESCRIPTION = "Descreva o que este pack faz"

PYPROJECT = '''[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "automate-pack-__NAME__"
version = "0.1.0"
description = "__DESC__"
requires-python = ">=3.10"
dependencies = []

[project.entry-points."automate.packs"]
__NAME__ = "__PKG__.pack:PACK"

[tool.setuptools]
package-dir = {"" = "src"}

[tool.setuptools.packages.find]
where = ["src"]

[tool.automate]
command = "__NAME__"
description = "__DESC__"
api = ">=3,<4"
runtime = "__RUNTIME__"
skills = ["automate-__NAME__"]
source_root = "src"
'''

PACK_META = '''{
  "command": "__NAME__",
  "package": "__PKG__",
  "entry": "__PKG__.pack:PACK",
  "api": ">=3,<4",
  "version": "0.1.0",
  "description": "__DESC__",
  "runtime": "__RUNTIME__",
  "requirements": "__REQS__",
  "skills": ["automate-__NAME__"],
  "source_root": "src"
}
'''

PACK = '''"""Pack ``/__NAME__``."""

from automate.packs.args import Option
from automate.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="__NAME__",
    DESCRIPTION="__DESC__",
    SUBS={
        "run": SubCommand(
            "",
            "__PKG__.handlers.main:run",
            "Descreva este subcomando",
            options=(Option("exemplo", metavar="valor"),),
        ),
    },
)
'''

HANDLER = '''"""Handler de ``/__NAME__ run``."""


def run(pack, parsed):
    print("Executando __NAME__")

    # Args vem tipado/validado pelo schema do SubCommand.
    print("Args:", dict(parsed))

    # Contrato: (sucesso: bool, dados: dict | None)
    return True, {"args": dict(parsed)}
'''

INIT = '"""Pacote do plugin ``/__NAME__`` (descoberto por entry point)."""\n'

SKILL = '''---
name: automate-__NAME__
description: >-
  Skill complementar do pack /__NAME__ do Auto-Mate. Use ao operar este pack
  via CLI; carregue também a skill principal automate para descoberta,
  política e diagnóstico.
license: MIT
metadata:
  pack: __NAME__
  version: "0.1.0"
---

# Pack /__NAME__

Skill adicional instalada ao lado da skill principal `automate`.

## Escopo

__DESC__

## Uso

Descubra o CLI com a skill principal (`scripts/discover.py`) e execute o pack:

```text
<cli> /__NAME__ run [--exemplo <valor>]
```

O MCP é opcional: a integração padrão usa o CLI. Para detalhes do contrato do
pack, consulte `references/pack-development.md` da skill principal.

## Regras

- Leia antes de escrever e peça aprovação para operações de escrita.
- Não edite o pacote instalado; o estado vai para `state_dir()`.
- Mantenha o handler devolvendo `(sucesso: bool, dados: dict | None)`.
'''

README = '''# __NAME__

Pack do Auto-Mate. O manifesto fica em `src/__PKG__/pack.py` e o pacote se
registra pelo entry point `automate.packs`.

```powershell
/pack install --ref __DIR__
/pack list
/pack doctor
```

Para distribuir: `/dev pack --name __NAME__` gera o `.matepack` em `dist/`.

A skill adicional fica em `skills/automate-__NAME__/SKILL.md`; ao instalar o
pack ela é anexada à skill principal `automate` nos agentes integrados.

__DEPS_NOTE__
'''

REQS = "# dependências do pack (runtime=uv)\n"


def run(pack, parsed):
    name = str(parsed["name"]).strip()
    root = str(parsed.get("root") or "packs")
    use_deps = bool(parsed.get("deps"))

    if not NAME_RE.match(name):
        print("[red]nome inválido: use [a-z][a-z0-9-]* (kebab-case)[/red]")
        return False, {"error": "nome do comando inválido", "name": name}

    folder = name.replace("-", "_")
    package = f"automate_pack_{folder}"
    base = os.path.join(root, name)
    if os.path.exists(base):
        print(f"[red]pacote já existe: {base}[/red]")
        return False, {"error": "pacote já existe", "path": base}

    deps_note = (
        f"Este pack declara dependências próprias: `/pack install` instala o "
        f"requirements.txt; `/dev deps --name {name}` serve para rodar o pack em "
        f"desenvolvimento fora do store (por exemplo via `AUTOMATE_PACKS`). Use "
        f"`pack_python(\"{name}\")` nos handlers.\n"
        if use_deps
        else ""
    )
    replacements = {
        "__NAME__": name,
        "__PKG__": package,
        "__RUNTIME__": "uv" if use_deps else "",
        "__REQS__": "requirements.txt",
        "__DEPS_NOTE__": deps_note,
    }
    files = {
        "pyproject.toml": PYPROJECT,
        "automate-pack.json": PACK_META,
        "README.md": README,
        os.path.join("src", package, "__init__.py"): INIT,
        os.path.join("src", package, "pack.py"): PACK,
        os.path.join("src", package, "handlers", "__init__.py"): INIT,
        os.path.join("src", package, "handlers", "main.py"): HANDLER,
        os.path.join("skills", f"automate-{name}", "SKILL.md"): SKILL,
    }
    if use_deps:
        files["requirements.txt"] = REQS

    try:
        for rel, template in files.items():
            content = template.replace("__DIR__", base.replace("\\", "/"))
            for key, value in replacements.items():
                content = content.replace(key, value)
            target = os.path.join(base, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
    except OSError as exc:
        print(f"[red]falha ao criar o pacote: {exc}[/red]")
        return False, {"error": str(exc), "path": base}

    skill = os.path.join("skills", f"automate-{name}")
    print(f"✅ Pacote criado: {base}")
    print(f"   skill adicional: {os.path.join(base, skill, 'SKILL.md')}")
    print(f"Instale com: /pack install --ref {base} (instala o requirements.txt)")
    if use_deps:
        print(f"Em desenvolvimento fora do store: /dev deps --name {name}")
    print("Depois: /pack list e /pack doctor")
    return True, {
        "name": name,
        "package": package,
        "path": base,
        "kind": "package",
        "runtime": "uv" if use_deps else "",
        "skill": f"automate-{name}",
        "skills_path": os.path.join(base, skill),
    }
