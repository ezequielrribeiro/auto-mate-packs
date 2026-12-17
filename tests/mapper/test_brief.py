"""code:brief: âncoras, impacto, budget e omissões (M2)."""

import json

from automate_pack_mapper import briefing
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import brief, links, skeleton


def _ctx(tmp_path):
    repo = tmp_path / "repo"
    (repo / "cadastro").mkdir(parents=True)
    (repo / "cadastro" / "a.php").write_text(
        "<?php\nfunction salvar() {\n"
        '  return "UPDATE tb_veiculos SET st=2 WHERE id=1";\n}\n',
        encoding="utf-8",
    )
    (repo / "cadastro" / "b.php").write_text(
        "<?php\nfunction listar() {\n"
        '  return "SELECT * FROM tb_veiculos";\n}\n',
        encoding="utf-8",
    )
    ctx = TaskContext(
        config={"legacy": {"repo_path": str(repo)}, "pipelines": {"verify": []}},
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    assert links.handle(ctx, {}).success
    return ctx


def test_brief_table_anchor(tmp_path):
    ctx = _ctx(tmp_path)

    packet = briefing.build(ctx, {"table": "tb_veiculos"})

    assert packet["schema"] == "mapper.brief.v1"
    assert packet["anchor"]["type"] == "table"
    paths = [item["path"] for item in packet["read_first"]]
    assert "cadastro/a.php" in paths
    assert "cadastro/b.php" in paths
    assert packet["impact"]["tables"][0]["name"] == "tb_veiculos"
    assert packet["impact"]["tables"][0]["writes"] >= 1
    assert packet["validation"] == ["verify"]


def test_brief_path_and_symbol_anchors(tmp_path):
    ctx = _ctx(tmp_path)

    by_path = briefing.build(ctx, {"path": "cadastro/a.php"})
    by_symbol = briefing.build(ctx, {"symbol": "salvar"})

    assert by_path["anchor"]["resolved"] == ["cadastro/a.php"]
    assert by_path["read_first"][0]["path"] == "cadastro/a.php"
    assert by_symbol["anchor"]["type"] == "symbol"
    assert by_symbol["read_first"][0]["path"] == "cadastro/a.php"


def test_brief_budget_and_omissions(tmp_path):
    ctx = _ctx(tmp_path)

    packet = briefing.build(ctx, {"table": "tb_veiculos", "max_paths": 1, "budget": 500})

    assert len(packet["read_first"]) <= 1
    assert packet["omissions"]


def test_brief_requires_anchor(tmp_path):
    ctx = _ctx(tmp_path)

    packet = briefing.build(ctx, {})

    assert "error" in packet


def test_brief_task_json(tmp_path):
    ctx = _ctx(tmp_path)

    result = brief.handle(ctx, {"table": "tb_veiculos", "json": True})

    assert result.success
    packet = json.loads(result.details.split("\n\n[redact:")[0])
    assert packet["anchor"]["value"] == "tb_veiculos"
    assert "read_first" in packet
    assert result.meta["tokens"] > 0
    assert result.meta["omissions"] >= 0


def test_brief_render_mentions_source_check(tmp_path):
    ctx = _ctx(tmp_path)

    packet = briefing.build(ctx, {"table": "tb_veiculos"})
    text = briefing.render(packet)

    assert "# Brief: table `tb_veiculos`" in text
    assert "Ler primeiro" in text
    assert "Confirme no código" in text


def test_detect_anchor(tmp_path):
    ctx = _ctx(tmp_path)

    assert briefing.detect_anchor(ctx, "onde uso tb_veiculos?") == {"table": "tb_veiculos"}
    assert briefing.detect_anchor(ctx, "o que faz salvar?") == {"symbol": "salvar"}
    assert briefing.detect_anchor(ctx, "assunto sem relação") is None


def test_brief_table_lists_every_line_of_a_file_that_also_writes(tmp_path):
    ctx = _ctx(tmp_path)
    (tmp_path / "repo" / "cadastro" / "relatorio.php").write_text(
        "<?php\n"
        "function total() {\n"
        '  return "SELECT COUNT(*) FROM tb_veiculos";\n'
        "}\n"
        "function listar() {\n"
        '  return "SELECT id FROM tb_veiculos WHERE 1";\n'
        "}\n"
        "function tratar() {\n"
        '  return "UPDATE tb_veiculos SET st=1 WHERE id=1";\n'
        "}\n",
        encoding="utf-8",
    )
    assert links.handle(ctx, {}).success

    packet = briefing.build(ctx, {"table": "tb_veiculos"})

    items = [item for item in packet["read_first"] if item["path"] == "cadastro/relatorio.php"]
    assert len(items) == 1
    item = items[0]
    assert item["reason"] == "escreve em tb_veiculos"
    assert item["line_start"] == 9
    assert [(span["reason"], span["line_start"]) for span in item["also"]] == [
        ("lê tb_veiculos", 3),
        ("lê tb_veiculos", 6),
    ]
    assert "also" not in next(i for i in packet["read_first"] if i["path"] == "cadastro/b.php")

    text = briefing.render(packet)
    assert "`cadastro/relatorio.php:9-9` — escreve em tb_veiculos (+ lê tb_veiculos: L3, L6)" in text


def test_freshness_summary_groups_and_truncates_reasons():
    reasons = [f"tamanho mudou: src/f{i}.py" for i in range(7)]
    reasons += [f"mtime mudou: src/m{i}.py" for i in range(5)]
    reasons += ["commit mudou: aaaaaaaa -> bbbbbbbb"]

    summary = briefing._freshness_summary(reasons)

    assert summary.count("src/") == 10
    assert "tamanho mudou: src/f0.py, src/f1.py" in summary
    assert "commit mudou" not in summary
    assert "+3 outros" in summary
    assert "knowledge:verify --json" in summary

    small = briefing._freshness_summary(["arquivo removido: a.py", "mtime mudou: b.py"])
    assert small == "arquivo removido: a.py; mtime mudou: b.py"
