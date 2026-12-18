"""Handlers do ciclo de vida do ``/mapper`` (install, prepare, config)."""

from __future__ import annotations

import json


def _op(result):
    if result.summary:
        print(result.summary)
    details = (result.details or "").strip()
    if details and details != result.summary.strip():
        print(details)
    return result.success, {
        "summary": result.summary,
        "status": result.status,
    }


def install(pack, args):
    from automate_pack_mapper import ops

    return _op(
        ops.install(
            force=args.get("force", False),
            skip_docker=args.get("skip_docker", False),
            check_only=args.get("check_only", False),
            python_exe=args.get("python"),
            config_path_arg=args.get("config"),
            project=args.get("project"),
            workspace=args.get("workspace"),
            repo=args.get("repo"),
            stack=args.get("stack"),
            encoding=args.get("encoding"),
            db_name=args.get("db_name"),
            db_container=args.get("db_container"),
            app_container=args.get("app_container"),
            schema_dump=args.get("schema_dump"),
            database=args.get("database"),
            db_dialect=args.get("db_dialect"),
        )
    )


def prepare(pack, args):
    from automate_pack_mapper import ops

    return _op(
        ops.prepare(
            full=args.get("full", False),
            config_path_arg=args.get("config"),
            project=args.get("project"),
        )
    )


def _fail(message: str, as_json: bool) -> tuple[bool, dict]:
    if as_json:
        print(json.dumps({"error": message}, ensure_ascii=False))
    else:
        print(f"[red]{message}[/red]")
    return False, {"error": message}


def config(pack, args):
    from automate_pack_mapper import ops
    from automate_pack_mapper.core.config import ConfigError

    config_path_arg = args.get("config")
    project = args.get("project")
    as_json = bool(args.get("json", False))
    set_text = args.get("set")
    get_key = args.get("get")

    if set_text is not None and get_key is not None:
        return _fail("informe apenas um de --set/--get", as_json)

    if set_text is not None:
        try:
            payload = ops.write_config_values(set_text, config_path_arg, project)
        except ConfigError as exc:
            return _fail(str(exc), as_json)
        if as_json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"config: {payload['config']}")
            print(f"set: {json.dumps(payload['set'], ensure_ascii=False)}")
        return True, payload

    if get_key is not None:
        try:
            payload = ops.read_config_value(get_key, config_path_arg, project)
        except ConfigError as exc:
            return _fail(str(exc), as_json)
        if as_json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"key: {payload['key']}")
            print(f"value: {json.dumps(payload['value'], ensure_ascii=False)}")
        return True, payload

    try:
        info = ops.config_info(config_path_arg, project)
    except ConfigError as exc:
        return _fail(str(exc), as_json)
    if as_json:
        print(json.dumps(info, ensure_ascii=False))
    else:
        for key, value in info.items():
            print(f"{key}: {value}")
    return True, info


def projects(pack, args):
    from automate_pack_mapper import ops

    return _op(ops.projects(args.get("config")))
