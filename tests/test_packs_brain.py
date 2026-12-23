"""Testes do pack ``/brain``: contrato, store, frontmatter, sessões e busca."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from automate.factory import build_executor
from automate_pack_brain.core import frontmatter, gitinfo, notes
from automate_pack_brain.core.store import Store, slugify


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Config isolada (arquivo inexistente), state dir e cwd temporários."""
    monkeypatch.setenv("AUTOMATE_CONFIG", str(tmp_path / "automate.json"))
    monkeypatch.setenv("AUTOMATE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("BRAIN_PROJECT", raising=False)
    cwd = tmp_path / "repo"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    return SimpleNamespace(
        executor=build_executor(),
        tmp=tmp_path,
        cwd=cwd,
        config_file=tmp_path / "automate.json",
    )


def _run(env, *args):
    output = env.executor.execute_args(["brain", *args])
    ok, data = env.executor.last_result
    return ok, data, output


def _json(env, *args) -> dict:
    ok, data, _ = _run(env, *args, "--json")
    assert ok is True, data
    return data


# ---------------------------------------------------------------------------
# Contrato
# ---------------------------------------------------------------------------
def test_pack_registers_the_contract_subcommands(env):
    commands = env.executor.registry.all()
    assert "/brain" in commands

    manifest = commands["/brain"].manifest
    assert manifest.CONFIG_SECTION == "brain"
    assert set(manifest.SUBS) == {
        "init",
        "projects",
        "checkpoint",
        "resume",
        "note",
        "search",
        "links",
        "verify",
    }

    usage = env.executor.execute("/brain --help")
    for sub in ("init", "projects", "checkpoint", "resume", "note", "search", "links", "verify"):
        assert f"/brain {sub}" in usage


def test_note_exposes_actions(env):
    usage = env.executor.execute("/brain note --help")
    for action in ("new", "list", "show", "edit", "delete"):
        assert f"/brain note {action}" in usage


# ---------------------------------------------------------------------------
# Frontmatter e store
# ---------------------------------------------------------------------------
def test_frontmatter_round_trip_preserves_unknown_keys():
    text = (
        "---\n"
        "schema: brain.note.v1\n"
        "id: kn-0007\n"
        "tags: [cache, performance]\n"
        "custom_key: valor\n"
        "nested:\n"
        "  alpha: 1\n"
        "  beta: [x, y]\n"
        "block:\n"
        "  - um\n"
        "  - dois\n"
        "---\n"
        "\n"
        "## Contexto\n"
        "\n"
        "corpo\n"
    )

    document = frontmatter.parse(text)
    assert document.data["custom_key"] == "valor"
    assert document.data["nested"] == {"alpha": 1, "beta": ["x", "y"]}
    assert document.data["block"] == ["um", "dois"]

    again = frontmatter.parse(frontmatter.render(document.data, document.body))
    assert again.data == document.data
    assert again.body.strip() == "## Contexto\n\ncorpo"


def test_frontmatter_quotes_numeric_strings_and_list_commas():
    data = {
        "title": "123",
        "tags": ["a,b", "x", "com]colchete"],
        "id": "kn-1",
    }

    again = frontmatter.parse(frontmatter.render(data, "corpo"))

    assert again.data == data


def test_store_ids_and_collisions(tmp_path):
    store = Store(tmp_path / "store", "demo")
    store.ensure()

    first, number = store.next_note_id()
    assert (first, number) == ("kn-0001", 1)
    store.note_path(first, "Uma nota").write_text("x", encoding="utf-8")
    second, number = store.next_note_id()
    assert (second, number) == ("kn-0002", 2)

    once = store.session_identity()
    store.session_path(once, "primeira").write_text("x", encoding="utf-8")
    twice = store.session_identity()
    assert twice != once
    assert twice.endswith("-2")


# ---------------------------------------------------------------------------
# init / projects
# ---------------------------------------------------------------------------
def test_init_zero_config_creates_the_tree(env):
    payload = _json(env, "init", "--project", "demo")

    root = Path(payload["root"])
    assert root == env.tmp / "home" / "workspace" / "brain" / "demo"
    assert (root / "sessions").is_dir()
    assert (root / "knowledge").is_dir()
    assert (root / "brain.json").is_file()
    assert payload["saved"] is True
    assert payload["schema"] == "brain.init.v1"


def test_init_does_not_touch_existing_section_without_force(env):
    assert _json(env, "init", "--project", "demo")["saved"] is True
    assert _json(env, "init", "--project", "demo")["saved"] is False
    assert _json(env, "init", "--project", "demo", "--force")["saved"] is True


def test_init_storage_repo_uses_dot_brain(env):
    payload = _json(env, "init", "--project", "demo", "--storage", "repo")
    assert Path(payload["root"]) == env.cwd / ".brain"
    assert (env.cwd / ".brain" / "sessions").is_dir()


def test_projects_reports_the_effective_project(env):
    _json(env, "init", "--project", "demo")

    payload = _json(env, "projects")
    assert payload["schema"] == "brain.projects.v1"
    assert payload["project"] == "demo"
    assert any(row["name"] == "demo" and row["effective"] for row in payload["projects"])


# ---------------------------------------------------------------------------
# checkpoint / resume
# ---------------------------------------------------------------------------
def test_checkpoint_requires_summary(env):
    ok, data, _ = _run(env, "checkpoint")
    assert ok is False
    assert data["kind"] == "missing_required"
    assert data["missing"] == ["summary"]


def test_checkpoint_never_overwrites_same_second(env):
    first = _json(
        env, "checkpoint", "--summary", "fechamento do dia", "--next", "passo 1", "--no-git"
    )
    second = _json(
        env, "checkpoint", "--summary", "fechamento do dia", "--next", "passo 2", "--no-git"
    )

    assert first["id"] != second["id"]
    assert first["file"] != second["file"]
    sessions = env.tmp / "home" / "workspace" / "brain" / "repo" / "sessions"
    assert len(list(sessions.glob("s-*.md"))) == 2

    document = frontmatter.parse((env.tmp / "home" / "workspace" / "brain" / "repo" / first["file"]).read_text(encoding="utf-8"))
    assert document.data["status"] == "in-progress"
    assert "fechamento do dia" in document.body
    assert "1. passo 1" in document.body


def test_resume_returns_state_steps_with_json_schema(env):
    _json(
        env,
        "checkpoint",
        "--summary",
        "estrutura pronta",
        "--decision",
        "store no state dir",
        "--blocker",
        "sem tempo",
        "--next",
        "implementar busca",
        "--no-git",
    )

    payload = _json(env, "resume")
    assert payload["schema"] == "brain.resume.v1"
    assert payload["sessions"][0]["status"] == "in-progress"

    _, _, output = _run(env, "resume")
    assert "estrutura pronta" in output
    assert "1. implementar busca" in output
    assert "sem tempo" in output


def test_resume_budget_marks_omitted_content(env):
    _json(env, "checkpoint", "--summary", "resumo grande " * 40, "--no-git")

    ok, data, output = _run(env, "resume", "--budget", "60")
    assert ok is True
    assert data["omitted"] > 0
    assert "omitido:" in output
    assert data["tokens_est"] <= 120


def test_resume_without_sessions_is_not_an_error(env):
    ok, data, _ = _run(env, "resume", "--json")
    assert ok is True
    assert data["sessions"] == []

    ok, _, output = _run(env, "resume")
    assert ok is True
    assert "nenhuma sessão registrada" in output


# ---------------------------------------------------------------------------
# note
# ---------------------------------------------------------------------------
def test_note_new_allocates_ids_and_keeps_unknown_frontmatter(env):
    first = _json(env, "note", "new", "--title", "Estratégia de cache", "--body", "corpo")
    second = _json(env, "note", "new", "--title", "Outra nota", "--tag", "cli")
    assert (first["id"], second["id"]) == ("kn-0001", "kn-0002")

    path = env.tmp / "home" / "workspace" / "brain" / "repo" / first["file"]
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("pinned:", "custom_key: mantido\npinned:"), encoding="utf-8")

    payload = _json(env, "note", "show", "--id", "kn-0001")
    assert payload["frontmatter"]["custom_key"] == "mantido"
    assert payload["frontmatter"]["kind"] == "decision"


def test_note_new_validates_related(env):
    ok, data, _ = _run(env, "note", "new", "--title", "x", "--related", "kn-9999")
    assert ok is False
    assert "kn-9999" in data["error"]


def test_note_show_requires_exactly_one_selector(env):
    _, data, _ = _run(env, "note", "show")
    assert data["kind"] == "invalid_value"

    _, data, _ = _run(env, "note", "show", "--id", "kn-0001", "--title", "x")
    assert data["kind"] == "invalid_value"


def test_note_list_filters_and_orders(env):
    _json(env, "note", "new", "--title", "ADRs", "--kind", "adr", "--tag", "arquitetura")
    _json(env, "note", "new", "--title", "Bug de cache", "--kind", "bug")

    payload = _json(env, "note", "list", "--kind", "adr")
    assert payload["total"] == 1
    assert payload["notes"][0]["title"] == "ADRs"


def test_note_new_with_headings_does_not_duplicate_template(env):
    body = "## Contexto\n\ntexto\n\n## Decisão\n\n- sim"
    created = _json(
        env, "note", "new", "--title", "Com headings", "--kind", "adr", "--body", body
    )
    path = env.tmp / "home" / "workspace" / "brain" / "repo" / created["file"]
    document = frontmatter.parse(path.read_text(encoding="utf-8"))
    assert document.body.strip("\n") == body

    plain = _json(
        env, "note", "new", "--title", "Sem headings", "--kind", "runbook", "--body", "texto"
    )
    path = env.tmp / "home" / "workspace" / "brain" / "repo" / plain["file"]
    document = frontmatter.parse(path.read_text(encoding="utf-8"))
    assert document.body.startswith("## Quando usar\n\ntexto")
    assert "## Contexto" not in document.body


def test_note_edit_updates_fields_and_preserves_unknown_frontmatter(env):
    first = _json(
        env,
        "note",
        "new",
        "--title",
        "Original",
        "--body",
        "corpo antigo",
        "--tag",
        "a",
        "--touches",
        "src/a.py",
    )
    second = _json(env, "note", "new", "--title", "Outra")
    path = env.tmp / "home" / "workspace" / "brain" / "repo" / first["file"]
    path.write_text(
        path.read_text(encoding="utf-8").replace("pinned:", "custom_key: mantido\npinned:"),
        encoding="utf-8",
    )

    payload = _json(
        env,
        "note",
        "edit",
        "--id",
        first["id"],
        "--title",
        "Novo título",
        "--kind",
        "bug",
        "--status",
        "superseded",
        "--body",
        "## Contexto\n\nnovo corpo",
        "--tag",
        "x,y",
        "--touches",
        r"SRC\B.py",
        "--related",
        second["id"],
        "--pin",
    )
    assert payload["schema"] == "brain.note.edit.v1"
    assert set(payload["fields"]) == {
        "title", "kind", "status", "body", "tags", "touches", "related", "pinned",
    }

    shown = _json(env, "note", "show", "--id", first["id"])
    fm = shown["frontmatter"]
    assert shown["file"] == first["file"]
    assert path.is_file()
    assert fm["title"] == "Novo título"
    assert fm["kind"] == "bug"
    assert fm["status"] == "superseded"
    assert fm["tags"] == ["x", "y"]
    assert fm["touches"] == ["src/b.py"]
    assert fm["related"] == [second["id"]]
    assert fm["pinned"] is True
    assert fm["custom_key"] == "mantido"
    assert fm["updated"]
    assert shown["body"] == "## Contexto\n\nnovo corpo"

    unpin = _json(env, "note", "edit", "--id", first["id"], "--no-pin")
    assert unpin["fields"] == ["pinned"]
    shown = _json(env, "note", "show", "--id", first["id"])
    assert shown["frontmatter"]["pinned"] is False
    assert shown["body"] == "## Contexto\n\nnovo corpo"


def test_note_edit_validates_fields_body_file_and_related(env):
    first = _json(env, "note", "new", "--title", "Base")
    second = _json(env, "note", "new", "--title", "Outra")

    ok, data, _ = _run(env, "note", "edit", "--title", "x")
    assert ok is False
    assert data["kind"] == "missing_required"

    ok, data, _ = _run(env, "note", "edit", "--id", first["id"])
    assert ok is False
    assert data["kind"] == "missing_value"

    ok, data, _ = _run(env, "note", "edit", "--id", "kn-9999", "--title", "x")
    assert ok is False
    assert "não encontrada" in data["error"]

    ok, data, _ = _run(env, "note", "edit", "--id", first["id"], "--related", "kn-9999")
    assert ok is False
    assert "kn-9999" in data["error"]

    ok, data, _ = _run(env, "note", "edit", "--id", first["id"], "--related", first["id"])
    assert ok is False
    assert "própria" in data["error"]

    outside = env.tmp / "fora.txt"
    outside.write_text("segredo", encoding="utf-8")
    ok, data, _ = _run(env, "note", "edit", "--id", first["id"], "--body-file", str(outside))
    assert ok is False
    assert "fora das ra" in data["error"]

    inside = env.cwd / "novo.md"
    inside.write_text("corpo via file", encoding="utf-8")
    _json(env, "note", "edit", "--id", first["id"], "--body-file", str(inside))
    shown = _json(env, "note", "show", "--id", first["id"])
    assert shown["body"] == "corpo via file"

    ok, data, _ = _run(
        env, "note", "edit", "--id", first["id"], "--body", "a", "--body-file", str(inside)
    )
    assert ok is False
    assert "exclusivos" in data["error"]

    _json(env, "note", "edit", "--id", first["id"], "--related", second["id"])
    shown = _json(env, "note", "show", "--id", first["id"])
    assert shown["frontmatter"]["related"] == [second["id"]]


def test_note_delete_requires_yes_and_checks_referrers(env):
    first = _json(env, "note", "new", "--title", "Base", "--body", "ok")
    second = _json(env, "note", "new", "--title", "Derivada", "--related", first["id"])

    ok, data, _ = _run(env, "note", "delete", "--id", first["id"])
    assert ok is False
    assert data["requires"] == "--yes"

    ok, data, _ = _run(env, "note", "delete", "--id", first["id"], "--yes")
    assert ok is False
    assert data["referrers"] == [second["id"]]

    payload = _json(env, "note", "delete", "--id", first["id"], "--yes", "--force")
    assert payload["schema"] == "brain.note.delete.v1"
    assert payload["deleted"] is True
    assert payload["referrers"] == [second["id"]]
    path = env.tmp / "home" / "workspace" / "brain" / "repo" / first["file"]
    assert not path.exists()

    report = _json(env, "verify")
    assert report["ok"] is False
    assert any("related aponta para id inexistente" in item for item in report["errors"])

    ok, data, _ = _run(env, "note", "delete", "--id", "kn-9999", "--yes")
    assert ok is False
    assert "não encontrada" in data["error"]

    _json(env, "note", "delete", "--id", second["id"], "--yes")
    report = _json(env, "verify")
    assert report["ok"] is True
    assert report["stats"]["notes"] == 0





# ---------------------------------------------------------------------------
# search / links / verify
# ---------------------------------------------------------------------------
def test_search_ranks_title_and_ignores_accents(env):
    _json(env, "note", "new", "--title", "Cache de contexto", "--body", "detalhes")
    _json(env, "note", "new", "--title", "Orçamento do build", "--body", "cache lateral")
    _json(env, "note", "new", "--title", "Semanticamente perto", "--body", "nada a ver")

    payload = _json(env, "search", "--query", "cache")
    ids = [hit["id"] for hit in payload["hits"]]
    assert ids[0] == "kn-0001"

    accented = _json(env, "search", "--query", "ORCAMENTO")
    assert accented["hits"][0]["id"] == "kn-0002"


def _write_note(directory, number, title, body, *, tags=("x",)):
    data = {
        "schema": notes.NOTE_SCHEMA,
        "id": f"kn-{number:04d}",
        "type": "knowledge",
        "kind": "concept",
        "title": title,
        "status": "active",
        "project": "demo",
        "created": "2026-01-01",
        "updated": "2026-01-01",
        "tags": list(tags),
        "pinned": False,
    }
    path = directory / f"kn-{number:04d}-{slugify(title)}.md"
    path.write_text(frontmatter.render(data, body), encoding="utf-8")


def test_golden_set_ranks_titles_above_body_mentions(env):
    payload = _json(env, "init", "--project", "demo")
    knowledge = Path(payload["root"]) / "knowledge"
    terms = [
        "cache",
        "aluguel",
        "daemon",
        "politica",
        "indice",
        "frontmatter",
        "atomica",
        "colisao",
    ]

    expected: dict[str, str] = {}
    number = 1
    for term in terms:
        expected[term] = f"kn-{number:04d}"
        _write_note(knowledge, number, f"Decisão sobre {term}", "corpo")
        number += 1
        for _ in range(3):
            _write_note(
                knowledge, number, f"Nota auxiliar {number}", f"menciona {term} no texto"
            )
            number += 1

    for term, note_id in expected.items():
        hits = _json(
            env, "search", "--query", term, "--project", "demo", "--limit", "5"
        )["hits"]
        ids = [hit["id"] for hit in hits]
        assert note_id in ids, term
        assert ids[0] == note_id, term


def test_search_filters_before_score(env):
    _json(env, "note", "new", "--title", "Cache A", "--kind", "adr")
    _json(env, "note", "new", "--title", "Cache B", "--kind", "bug")

    payload = _json(env, "search", "--query", "cache", "--kind", "bug")
    assert [hit["id"] for hit in payload["hits"]] == ["kn-0002"]
    assert payload["total"] == 1


def test_links_reports_outbound_inbound_and_dangling(env):
    first = _json(env, "note", "new", "--title", "Nota base")
    second = _json(env, "note", "new", "--title", "Nota derivada", "--related", first["id"])
    third = _json(env, "note", "new", "--title", "Citadora", "--body", f"ver [[{first['id']}]]")
    _json(env, "note", "new", "--title", "Com órfão", "--body", "[[kn-9999]]")

    payload = _json(env, "links", "--id", first["id"])
    assert [item["id"] for item in payload["inbound"]] == sorted(
        [second["id"], third["id"]]
    )

    orphan = _json(env, "search", "--query", "órfão")["hits"][0]["id"]
    dangling = _json(env, "links", "--id", orphan)
    assert dangling["dangling"] == ["kn-9999"]


def test_verify_detects_duplicate_invalid_and_orphan(env):
    payload = _json(env, "init", "--project", "demo")
    knowledge = Path(payload["root"]) / "knowledge"

    (knowledge / "kn-0001-um.md").write_text(
        "---\nid: kn-0001\nkind: adr\ntags: [x]\n---\n\ncorpo\n", encoding="utf-8"
    )
    (knowledge / "kn-0001-dois.md").write_text(
        "---\nid: kn-0001\nkind: adr\ntags: [x]\n---\n\ncorpo\n", encoding="utf-8"
    )
    (knowledge / "kn-0002-quebrada.md").write_text("---\nid: kn-0002\n", encoding="utf-8")
    (knowledge / "kn-0003-orfa.md").write_text(
        "---\nid: kn-0003\nkind: adr\ntags: [x]\nrelated: [kn-9999]\n---\n\ncorpo\n",
        encoding="utf-8",
    )
    (knowledge / "nome-errado.md").write_text(
        "---\nid: kn-0004\nkind: adr\ntags: [x]\n---\n\ncorpo\n", encoding="utf-8"
    )

    report = _json(env, "verify", "--project", "demo")
    assert report["ok"] is False
    joined = "\n".join(report["errors"])
    assert "id duplicado kn-0001" in joined
    assert "frontmatter inválido" in joined
    assert "related aponta para id inexistente: kn-9999" in joined
    assert "nome fora do padrão" in joined


def test_verify_clean_store_is_ok(env):
    _json(env, "init", "--project", "demo")
    _json(env, "note", "new", "--title", "Nota limpa", "--body", "ok", "--tag", "x")

    report = _json(env, "verify", "--project", "demo")
    assert report["ok"] is True
    assert report["stats"]["notes"] == 1


def test_verify_warns_duplicate_headings(env):
    _json(
        env,
        "note",
        "new",
        "--title",
        "Duplicada",
        "--body",
        "## Contexto\n\na\n\n## Contexto\n\nb",
        "--project",
        "demo",
    )

    report = _json(env, "verify", "--project", "demo")
    assert report["ok"] is True
    assert any("cabeçalho repetido: Contexto" in item for item in report["warnings"])


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------
pytestmark_git = pytest.mark.skipif(shutil.which("git") is None, reason="git ausente")


@pytestmark_git
def test_git_info_reads_branch_commit_and_dirty(tmp_path):
    repo = tmp_path / "repo-git"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-m",
            "inicial",
            "-q",
        ],
        cwd=repo,
        check=True,
    )
    (repo / "novo.txt").write_text("x", encoding="utf-8")

    info = gitinfo.git_info(repo)
    assert info is not None
    assert info["commit"]
    assert info["branch"]
    assert info["dirty"] == 1
    assert "novo.txt" in info["changed"]
    assert info["commits"]


@pytestmark_git
def test_checkpoint_uses_git_when_available(env):
    subprocess.run(["git", "init", "-q"], cwd=env.cwd, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-m",
            "inicial",
            "-q",
        ],
        cwd=env.cwd,
        check=True,
    )
    (env.cwd / "alterado.txt").write_text("x", encoding="utf-8")

    payload = _json(env, "checkpoint", "--summary", "com git", "--from-git")
    assert payload["git"]["commit"]
    assert "alterado.txt" in payload["touches"]

def test_note_body_file_confina_ao_cwd_e_store(env):
    outside = env.tmp / "fora.txt"
    outside.write_text("segredo", encoding="utf-8")
    ok, data, _ = _run(env, "note", "new", "--title", "x", "--body-file", str(outside))
    assert ok is False
    assert "fora das ra" in data["error"]

    inside = env.cwd / "corpo.md"
    inside.write_text("corpo valido", encoding="utf-8")
    created = _json(env, "note", "new", "--title", "ok", "--body-file", str(inside))
    ok, data, _ = _run(env, "note", "show", "--id", created["id"], "--json")
    assert ok is True
    assert "corpo valido" in json.dumps(data, ensure_ascii=False)
