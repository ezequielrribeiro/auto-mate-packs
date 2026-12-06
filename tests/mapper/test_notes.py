"""F4 mínima: notas Markdown com ``touches`` no brief."""

import json
import os

from automate_pack_mapper import briefing
from automate_pack_mapper import notes as notes_mod
from automate_pack_mapper.core.task_types import TaskContext
from automate_pack_mapper.tasks import links, notes as task_notes, skeleton


def _ctx(tmp_path, extra=None):
    repo = tmp_path / "repo"
    (repo / "cadastro").mkdir(parents=True)
    (repo / "cadastro" / "a.php").write_text(
        "<?php\nfunction salvar() {\n"
        '  return "UPDATE tb_veiculos SET st=2";\n}\n',
        encoding="utf-8",
    )
    config = {"legacy": {"repo_path": str(repo)}, **(extra or {})}
    ctx = TaskContext(
        config=config,
        workspace=str(tmp_path / "ws"),
        run_dir=str(tmp_path / "run"),
    )
    assert skeleton.handle(ctx, {}).success
    assert links.handle(ctx, {}).success
    return ctx


def _note(ctx, text, name="nota.md"):
    folder = os.path.join(ctx.workspace, "notes")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def test_note_appears_only_for_matching_anchor(tmp_path):
    ctx = _ctx(tmp_path)
    _note(
        ctx,
        "---\n"
        "title: Manter retry em 4\n"
        "touches: [tb_veiculos, cadastro/a.php, salvar]\n"
        "---\n"
        "Decidido: manter o retry.\n",
    )

    veiculos = briefing.build(ctx, {"table": "tb_veiculos"})
    outra = briefing.build(ctx, {"table": "tb_clientes"})

    assert [item["title"] for item in veiculos["notes"]] == ["Manter retry em 4"]
    assert outra["notes"] == []
    assert "## Notas" in briefing.render(veiculos)


def test_notes_task_lists_and_filters(tmp_path):
    ctx = _ctx(tmp_path)
    _note(ctx, "---\ntitle: A\ntouches: [tb_veiculos]\n---\n", "a.md")
    _note(ctx, "---\ntitle: B\ntouches: [tb_clientes]\n---\n", "b.md")

    all_notes = json.loads(task_notes.handle(ctx, {"json": True}).details)
    filtered = json.loads(
        task_notes.handle(ctx, {"touches": "tb_veiculos", "json": True}).details
    )

    assert all_notes["total"] == 2
    assert filtered["total"] == 1
    assert filtered["notes"][0]["title"] == "A"


def test_notes_path_inside_knowledge_falls_back(tmp_path):
    ctx = _ctx(tmp_path, {"notes": {"path": "{{workspace}}/knowledge/notes"}})
    # Placeholder não é resolvido pelo config; use caminho absoluto para o teste.
    ctx.config["notes"] = {"path": os.path.join(ctx.workspace, "knowledge", "notes")}

    folder = notes_mod.notes_dir(ctx)

    knowledge = os.path.join(ctx.workspace, "knowledge")
    assert os.path.commonpath([folder, knowledge]) != knowledge
    assert folder == os.path.join(ctx.workspace, "notes")


def test_brief_notes_max_zero_disables_notes(tmp_path):
    ctx = _ctx(tmp_path, {"brief": {"notes_max": 0}})
    _note(ctx, "---\ntitle: A\ntouches: [tb_veiculos]\n---\n")

    packet = briefing.build(ctx, {"table": "tb_veiculos"})

    assert packet["notes"] == []
