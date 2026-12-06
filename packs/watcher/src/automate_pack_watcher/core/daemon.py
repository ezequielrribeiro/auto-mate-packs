"""Entrypoint do processo destacado do watcher.

Sobe com ``python -m automate_pack_watcher.core.daemon --spec <arquivo>``.
O spec é um retrato da fonte e das flags no momento do ``start``.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys

from automate.packs.config import load_config

from . import config as watcher_config
from .config import instance_paths, settings_from_dict, source_from_dict
from .executor import Executor
from .logs import EventLogger, now_iso
from .loop import WatcherLoop
from .sources import build_source
from .state import ObserverState, read_json, remove, write_json


def _install_signals() -> None:
    def stop(_signum, _frame):
        raise KeyboardInterrupt

    for name in ("SIGINT", "SIGTERM"):
        value = getattr(signal, name, None)
        if value is None:
            continue
        try:
            signal.signal(value, stop)
        except (OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watcher do Auto-Mate")
    parser.add_argument("--spec", required=True, help="Arquivo de spec do start")
    args = parser.parse_args(argv)

    spec = read_json(args.spec, None)
    if not isinstance(spec, dict):
        print(f"spec inválido: {args.spec}", file=sys.stderr)
        return 2

    try:
        source = source_from_dict(spec.get("source") or {})
        settings = settings_from_dict(spec.get("settings") or {})
    except Exception as exc:  # noqa: BLE001
        print(f"spec inválido: {exc}", file=sys.stderr)
        return 2

    paths = instance_paths(settings, source.name)
    watcher_config.ensure_dirs(settings)
    os.makedirs(os.path.dirname(paths["pid"]), exist_ok=True)

    with open(paths["pid"], "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    remove(paths["stop"])

    state = ObserverState(
        name=source.name,
        type=source.type,
        pid=os.getpid(),
        running=True,
        started_at=now_iso(),
    )
    write_json(paths["state_file"], state.to_dict())

    logger = EventLogger(
        source.name,
        paths,
        config=load_config(),
        redact_output=settings.redact,
    )
    _install_signals()

    try:
        source_obj = build_source(
            source, exclude_dirs=(settings.workspace,)
        )
        loop = WatcherLoop(
            source,
            settings,
            Executor(settings, load_config()),
            logger,
            paths,
            source_obj=source_obj,
            max_cycles=int(spec.get("max_cycles") or 0),
            dry_run=bool(spec.get("dry_run")),
        )
        loop.run()
        return 0
    except KeyboardInterrupt:
        logger.info("interrompido por sinal")
        return 0
    except Exception as exc:  # noqa: BLE001 - daemon registra e encerra
        logger.info(f"erro fatal: {exc}")
        failed = ObserverState.from_dict(read_json(paths["state_file"], {}))
        failed.name = failed.name or source.name
        failed.type = failed.type or source.type
        failed.running = False
        failed.finished_at = now_iso()
        failed.stop_reason = f"erro: {exc}"
        write_json(paths["state_file"], failed.to_dict())
        print(f"[watcher:{source.name}] erro: {exc}", file=sys.stderr)
        return 1
    finally:
        remove(paths["pid"])
        remove(paths["stop"])
        remove(paths["spec"])


if __name__ == "__main__":
    raise SystemExit(main())
