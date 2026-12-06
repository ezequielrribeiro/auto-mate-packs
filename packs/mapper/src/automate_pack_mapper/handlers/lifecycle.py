"""Handlers do ciclo de vida do ``/mapper`` (install, start, stop, prepare)."""

from __future__ import annotations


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


def config(pack, args):
    from automate_pack_mapper import ops

    info = ops.config_info(args.get("config"), args.get("project"))
    for key, value in info.items():
        print(f"{key}: {value}")
    return True, info


def projects(pack, args):
    from automate_pack_mapper import ops

    return _op(ops.projects(args.get("config")))
