"""code:recall: pergunta NL -> âncora (heurística determinística)."""

import json

from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import brief, links, recall, skeleton


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    (repo / "cadastro").mkdir(parents=True)
    (repo / "aluguel").mkdir(parents=True)
    (repo / "cadastro" / "veiculo.php").write_text(
        "<?php\nfunction salvar_veiculo() {\n"
        '  return "INSERT INTO tb_veiculos (placa) VALUES (1)";\n}\n',
        encoding="utf-8",
    )
    (repo / "aluguel" / "devolver.php").write_text(
        "<?php\nfunction devolver_aluguel() {\n"
        '  return "UPDATE tb_alugueis SET st=2";\n}\n',
        encoding="utf-8",
    )
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    assert links.handle(ctx, {}).success
    return ctx


def test_recall_finds_symbol_and_path(tmp_path):
    ctx = _ctx(tmp_path)

    result = recall.handle(ctx, {"query": "salvar_veiculo", "json": True})

    assert result.success
    payload = json.loads(result.details)
    assert payload["schema"] == "mapper.recall.v1"
    assert payload["matched"] is True
    assert payload["best"]["anchor"]["type"] == "symbol"
    assert payload["best"]["anchor"]["value"] == "salvar_veiculo"
    assert payload["best"]["next"].startswith("`code:brief")


def test_recall_ranks_exact_before_prefix(tmp_path):
    ctx = _ctx(tmp_path)
    (tmp_path / "repo" / "aluguel" / "extra.php").write_text(
        "<?php\nfunction salvar_veiculo_extra() {}\n", encoding="utf-8"
    )
    assert skeleton.handle(ctx, {}).success

    result = recall.handle(ctx, {"query": "salvar_veiculo", "json": True})
    payload = json.loads(result.details)

    assert payload["candidates"][0]["anchor"]["value"] == "salvar_veiculo"
    assert payload["candidates"][0]["score"] > payload["candidates"][1]["score"]


def test_recall_returns_hint_when_map_is_missing(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )

    result = recall.handle(ctx, {"query": "onde fica o aluguel?"})
    payload = json.loads(recall.handle(ctx, {"query": "aluguel", "json": True}).details)

    assert result.success
    assert payload["matched"] is False
    assert payload["map"] is False
    assert "code:skeleton" in payload["hint"]


def test_recall_min_score_can_hide_weak_matches(tmp_path):
    ctx = _ctx(tmp_path)

    payload = json.loads(
        recall.handle(ctx, {"query": "zzz", "json": True, "min_score": 1}).details
    )

    assert payload["matched"] is False
    assert payload["candidates"] == []


def test_brief_query_uses_recall(tmp_path):
    ctx = _ctx(tmp_path)

    result = brief.handle(ctx, {"query": "salvar_veiculo", "json": True})

    assert result.success
    packet = json.loads(result.details.split("\n\n[redact:")[0])
    assert packet["anchor"]["type"] == "symbol"
    assert packet["anchor"]["value"] == "salvar_veiculo"
    assert any(item["path"] == "cadastro/veiculo.php" for item in packet["read_first"])


def test_brief_query_without_match_returns_clean_error(tmp_path):
    ctx = _ctx(tmp_path)

    result = brief.handle(ctx, {"query": "assunto sem relacao"})

    assert result.success is False
    assert "nenhuma âncora" in result.summary
