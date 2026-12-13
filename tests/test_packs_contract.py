"""Guardas do contrato de parâmetros (DoD do plano-parametros).

(a) toda opção declarada aparece no usage gerado;
(b) handler de pack não chama ``parse_args``;
(c) pack não define parser local;
(d) todo parâmetro do catálogo do mapper é aceito na CLI (kebab -> snake) e
    ``--param`` não voltou ao código/documentação.
"""

import re
from pathlib import Path

import pytest

from automate_pack_mapper.core.args import parse_run_args
from automate_pack_mapper.core.catalog import all_tasks, load_tasks
from automate.packs.args import usage_line, usage_lines
from automate.plugins import discover_packs

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"


def _pack_files(pattern: str) -> list[Path]:
    return sorted(PACKS.glob(pattern))


def test_every_option_appears_in_the_generated_usage():
    for entry in discover_packs():
        manifest = entry.manifest
        for sub, spec in manifest.SUBS.items():
            lines = usage_lines(manifest.COMMAND, sub, spec)
            for option in spec.options:
                assert any(
                    f"--{option.name}" in line for line in lines
                ), f"/{manifest.COMMAND} {sub}: --{option.name} fora do usage"
            for action in spec.actions:
                line = usage_line(manifest.COMMAND, sub, spec, action.name)
                for option in action.options:
                    assert (
                        f"--{option.name}" in line
                    ), f"/{manifest.COMMAND} {sub} {action.name}: --{option.name} fora do usage"


def test_pack_handlers_do_not_parse_args():
    offenders = []
    for path in _pack_files("*/handlers/*.py"):
        text = path.read_text(encoding="utf-8")
        if "parse_args(" in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_packs_do_not_define_local_parsers():
    offenders = []
    for path in _pack_files("**/*.py"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"def _?parse_args\(", text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_no_param_alias_in_code_or_docs():
    import automate

    core = __import__("pathlib").Path(automate.__file__).resolve().parent
    sources = (
        [p for p in core.rglob("*.py")]
        + [
            p
            for p in PACKS.rglob("*.py")
            if "vendor" not in p.parts and ".venv" not in p.parts
        ]
        + [ROOT / "README.md", ROOT / "AGENTS.md", ROOT / "spec.md"]
        + [p for p in PACKS.glob("*/README.md")]
    )
    offenders = []
    for path in sources:
        if path.name == "args.py" and path.parent.name == "core":
            continue  # mensagem de migração intencional
        text = path.read_text(encoding="utf-8")
        if re.search(r"--param\b", text):
            offenders.append(str(path))
    assert offenders == []


def test_task_params_are_reachable_as_kebab_flags():
    load_tasks()
    for spec in all_tasks():
        for name in list(spec.required) + list(spec.optional):
            flag = "--" + name.replace("_", "-")
            value = "x"
            task, params, _ = parse_run_args([spec.name, f"{flag}={value}"])
            assert task == spec.name
            assert params == {name: value}, f"{spec.name}: {flag} não volta em {name}"


def test_mapper_help_does_not_advertise_param():
    from automate_pack_mapper.core.packs import mapper_manifest

    manifest = mapper_manifest()
    text = "\n".join(
        line
        for sub, spec in manifest.SUBS.items()
        for line in usage_lines(manifest.COMMAND, sub, spec)
    )

    assert "--param" not in text
