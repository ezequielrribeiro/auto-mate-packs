import yaml

from automate_pack_mapper.core.catalog import load_tasks, register
from automate_pack_mapper.core.engine import MapperEngine
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec


def _config(tmp_path):
    workspace = tmp_path / "ws"
    config = {
        "mapper_version": 1,
        "workspace": str(workspace),
        "output": {"default_sinks": ["stdout"], "max_chars": {"clipboard": 1000}},
        "legacy": {"repo_path": str(tmp_path)},
    }
    path = tmp_path / "mapper.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path, workspace


def test_engine_runs_read_task(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:echo",
            intent="read",
            description="",
            required=["value"],
            optional=[],
            handler=lambda ctx, params: TaskResult(True, params["value"], details=params["value"]),
        )
    )
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False, sinks=["stdout"])

    text, status = engine.run("test:echo", {"value": "oi"})

    assert status == "success"
    assert 'summary: "oi"' in text


def test_engine_denies_write_when_not_interactive(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:write",
            intent="write",
            description="",
            required=[],
            optional=[],
            handler=lambda ctx, params: TaskResult(True, "ok"),
        )
    )
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    _text, status = engine.run("test:write", {})

    assert status == "denied"


def test_engine_runs_write_with_yes(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:write2",
            intent="write",
            description="",
            required=[],
            optional=[],
            handler=lambda ctx, params: TaskResult(True, "ok"),
        )
    )
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    _text, status = engine.run("test:write2", {}, yes=True)

    assert status == "success"


def test_engine_reports_unknown_task(tmp_path):
    load_tasks()
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    _text, status = engine.run("nope", {})

    assert status == "denied"


def test_engine_reports_unknown_param(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:echo2",
            intent="read",
            description="",
            required=[],
            optional=["value"],
            handler=lambda ctx, params: TaskResult(True, "ok"),
        )
    )
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    _text, status = engine.run("test:echo2", {"nope": 1})

    assert status == "error"


def test_engine_reports_missing_required_param(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:req",
            intent="read",
            description="",
            required=["value"],
            optional=[],
            handler=lambda ctx, params: TaskResult(True, "ok"),
        )
    )
    config, _ = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    _text, status = engine.run("test:req", {})

    assert status == "error"


def test_engine_creates_run_dir_for_progress(tmp_path):
    load_tasks()
    register(
        TaskSpec(
            name="test:echo3",
            intent="read",
            description="",
            required=[],
            optional=[],
            handler=lambda ctx, params: TaskResult(True, "ok"),
        )
    )
    config, workspace = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False)

    engine.run("test:echo3", {})

    assert (workspace / "runs").is_dir()
    assert not (workspace / "runs" / "runs.jsonl").exists()


def test_engine_error_details_include_path_and_traceback(tmp_path):
    load_tasks()

    def boom(ctx, params):
        raise FileNotFoundError(2, "caminho sumiu", r"C:\nao\existe\arquivo.txt")

    register(
        TaskSpec(
            name="test:boom",
            intent="read",
            description="",
            required=[],
            optional=[],
            handler=boom,
        )
    )
    config, _workspace = _config(tmp_path)
    engine = MapperEngine(config_path=str(config), interactive=False, sinks=["stdout"])

    text, status = engine.run("test:boom", {})

    assert status == "error"
    assert "erro ao executar" in text
    assert "caminho: C:\\nao\\existe\\arquivo.txt" in text
    assert "Traceback" in text
