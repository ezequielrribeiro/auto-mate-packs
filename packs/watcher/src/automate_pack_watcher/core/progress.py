"""Canal de progresso do watcher (TUI e terminal em modo ``--foreground``).

O ``CommandExecutor`` captura o stdout; por isso o loop publica cada evento por
um sink registrado pela TUI (ou por ``stderr`` quando ele é um terminal).
"""

from __future__ import annotations

from automate.packs import progress as host_progress

import sys


def set_sink(callback) -> None:
    host_progress.set_sink(callback)


def clear_sink(callback=None) -> None:
    host_progress.clear_sink(callback)


def publish(line: str) -> None:
    if not line:
        return
    if host_progress.publish(line):
        return
    stream = sys.stderr
    try:
        if stream is not None and stream.isatty():
            print(line, file=stream, flush=True)
    except Exception:  # noqa: BLE001
        pass
