"""``/rag sync``: publica o staging e roda a ingestão do backend."""

from rich.markup import escape

from automate_pack_rag.core import ingest
from automate_pack_rag.core.sources import (
    RagConfigError,
    existing_backend,
    get_source,
    load_sources,
)


def run(pack, parsed):
    explicit = parsed.get("source")
    full = bool(parsed.get("full"))

    try:
        if explicit:
            targets = [get_source(explicit)]
        else:
            sources = load_sources()
            if not sources:
                get_source(None)  # mensagem padrão de "nenhuma fonte"
            targets = list(sources.values())
    except RagConfigError as exc:
        print(f"[red]{escape(str(exc))}[/red]")
        return False, {"error": str(exc)}

    results = []
    failed = []
    skipped = []
    for source in targets:
        problem = existing_backend(source)
        if problem and not explicit:
            skipped.append(source.name)
            print(f"[yellow]{source.name}: ignorada — {escape(problem)}[/yellow]")
            continue
        if problem:
            print(f"[red]{source.name}: {escape(problem)}[/red]")
            failed.append(source.name)
            results.append({"source": source.name, "error": problem})
            continue

        try:
            result = ingest.sync(source, full=full)
        except RagConfigError as exc:
            print(f"[red]{source.name}: {escape(str(exc))}[/red]")
            failed.append(source.name)
            results.append({"source": source.name, "error": str(exc)})
            continue

        if result.success:
            print(
                f"[green]{source.name}:[/green] {result.published} arquivo(s) "
                "publicado(s); ingestão concluída"
            )
        else:
            print(
                f"[red]{source.name}: ingestão falhou (exit {result.exit_code})[/red]"
            )
            failed.append(source.name)
        for kind, destination in result.destinations.items():
            print(f"  {kind} -> {escape(destination)}")
        if result.output:
            print(escape(result.output))
        results.append(
            {
                "source": result.source,
                "published": result.published,
                "destinations": result.destinations,
                "exit_code": result.exit_code,
                "success": result.success,
            }
        )

    attempted = [
        item for item in results if "exit_code" in item or "error" in item
    ]
    if not attempted:
        print("[yellow]nenhuma fonte com backend local para sincronizar[/yellow]")
        return False, {
            "error": "nenhuma fonte com backend local",
            "skipped": skipped,
            "results": results,
        }

    return not failed, {
        "results": results,
        "failed": failed,
        "skipped": skipped,
    }
