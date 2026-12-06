"""``/docker logs``: últimas linhas de log de um container."""

from rich.markup import escape

from automate.packs.helpers.proc import combine_output, docker_state, run_capture


def run(pack, parsed):
    container = parsed["container"]
    lines = parsed["lines"]

    state, error = docker_state(container)
    if error:
        print(f"[erro] {error}")
        return False, {"error": error, "container": container}

    try:
        result = run_capture(["docker", "logs", "--tail", str(lines), container])
    except Exception as exc:  # noqa: BLE001 - docker indisponível
        print(f"[erro] Falha ao ler os logs: {exc}")
        return False, {"error": str(exc), "container": container}

    output = combine_output(result)

    print(f"[cyan]$ docker logs --tail {lines} {escape(container)}[/cyan]")
    if output:
        print(escape(output))
    else:
        print("[yellow](sem saída)[/yellow]")

    return result.returncode == 0, {
        "container": container,
        "lines": lines,
        "returncode": result.returncode,
        "output": output,
    }
