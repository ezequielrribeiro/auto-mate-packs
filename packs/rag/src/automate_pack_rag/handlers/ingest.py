"""``/rag ingest``: indexação local full/incremental com progresso."""

from __future__ import annotations

import json
import time
from dataclasses import asdict

from rich.markup import escape

from automate.packs.progress import publish

from automate_pack_rag.core import index, output
from automate_pack_rag.core.sources import (
    RagConfigError,
    get_source,
    load_sources,
    unavailable_message,
)


def _progress_for(name: str):
    def callback(done: int, total: int, chunks: int) -> None:
        publish(f"/rag {name}: {done}/{total} arquivos, {chunks} chunks")

    return callback


def run(pack, parsed):
    started = time.perf_counter()
    full = bool(parsed.get("full"))
    explicit = parsed.get("source")

    try:
        if explicit:
            targets = [get_source(explicit)]
        else:
            sources = load_sources()
            if not sources:
                raise RagConfigError(unavailable_message())
            targets = list(sources.values())
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        output.emit(
            "/rag ingest",
            "falha ao resolver as fontes",
            str(exc),
            status="error",
            exit_code=1,
            started=started,
        )
        return False, {"error": str(exc)}

    results = []
    failed = []
    for source in targets:
        try:
            result = index.ingest(
                source, full=full, progress=_progress_for(source.name)
            )
        except RagConfigError as exc:
            message = str(exc)
            print(f"[red]{source.name}: {escape(message)}[/red]")
            failed.append(source.name)
            results.append({"source": source.name, "error": message})
            continue
        except (OSError, ValueError) as exc:
            message = f"falha ao indexar: {exc}"
            print(f"[red]{source.name}: {escape(message)}[/red]")
            failed.append(source.name)
            results.append({"source": source.name, "error": message})
            continue

        print(
            f"[green]{source.name}:[/green] modo={result.mode} "
            f"arquivos={result.files} chunks={result.chunks} "
            f"changed={result.changed} removed={result.removed} "
            f"failed={result.failed} {result.seconds:.1f}s"
        )
        results.append(asdict(result))

    data = {"results": results, "failed": failed}
    output.emit(
        "/rag ingest",
        f"{len(targets) - len(failed)} fonte(s) indexada(s)",
        json.dumps(data, ensure_ascii=False, indent=2),
        status="ok" if not failed else "error",
        exit_code=0 if not failed else 1,
        started=started,
    )
    return not failed, data
