"""Fluxo completo (T25): skeleton → ask → bloco de leitura pelo engine."""

import yaml

from automate_pack_mapper.core.catalog import load_tasks
from automate_pack_mapper.core.engine import MapperEngine
from automate_pack_mapper.core.packs import manifests
from automate.packs.dispatch import PackCommand


def _setup(tmp_path):
    load_tasks()
    repo = tmp_path / "repo" / "cadastro"
    repo.mkdir(parents=True)
    (repo / "veiculo.php").write_bytes(
        "<?php\r\nfunction salvar_veiculo() {\r\n  // Ação\r\n}\r\n".encode("latin-1")
    )
    ws = tmp_path / "ws"
    config = {
        "mapper_version": 1, "workspace": str(ws),
        "output": {"default_sinks": ["stdout"], "max_chars": {"clipboard": 20000}},
        "policy": {"allowed_roots": [str(tmp_path / "repo"), str(ws)]},
        "legacy": {"repo_path": str(tmp_path / "repo"), "encoding": "latin-1"},
    }
    path = tmp_path / "mapper.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return str(path), ws


def test_full_flow(tmp_path, capsys):
    config_path, ws = _setup(tmp_path)
    cmd = PackCommand(manifests()["mapper"])

    # 1. skeleton (gera o mapa) e ask com contexto de mapa
    ok, _ = cmd.execute(["run", "code:skeleton", "--config", config_path])
    assert ok
    ok, _ = cmd.execute(
        [
            "ask",
            "--question",
            "como salva o veiculo?",
            "--context",
            "map",
            "--budget",
            "800",
            "--config",
            config_path,
        ]
    )
    prompt = capsys.readouterr().out
    assert ok and "## Mapa do código" in prompt and "## Uso do orçamento" in prompt

    # 2. leitura de um arquivo do repositório pelo engine
    engine = MapperEngine(config_path=config_path, interactive=False, sinks=["stdout"])
    text, status = engine.run(
        "code:read", {"file": "cadastro/veiculo.php"}, origin="llm"
    )
    assert status == "success" and "Ação" in text
