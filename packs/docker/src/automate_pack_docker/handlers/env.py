"""``/docker env``: ambientes Docker via docker compose."""

import json
import os
import sys

from rich.markup import escape

from automate.packs.config import (
    config_path,
    docker_environments,
    local_path,
    set_docker_environments,
)
from automate.packs.helpers.proc import combine_output, ps_launch, run_capture

SAMPLE_ENVIRONMENTS = {"meu-projeto": "C:/caminho/para/o/docker-compose.yml"}


def run(pack, parsed):
    environments = docker_environments()
    action = parsed.action

    if action == "list":
        data = _list_environments(environments, only_running=parsed["running"])
        return True, {"environments": data}

    if action == "init":
        return _init(force=parsed["force"])

    lookup = {str(name).lower(): path for name, path in environments.items()}
    envs = [name.lower() for name in parsed["env"]]
    invalid_envs = [env for env in envs if env not in lookup]

    if invalid_envs:
        print(f"[red]Ambientes inválidos: {', '.join(invalid_envs)}[/red]")
        _print_available_envs(environments)
        return False, {"invalid_envs": invalid_envs}

    ok = []
    failed = []
    for env in envs:
        compose_file = lookup[env]

        if not os.path.exists(compose_file):
            print(f"[ERRO] Arquivo não encontrado: {compose_file}")
            failed.append(env)
            continue

        if action == "start":
            argv = ["docker", "compose", "-f", compose_file, "up", "--build", "-d"]
        else:
            argv = ["docker", "compose", "-f", compose_file, "down", "-v"]

        if _run_compose(argv):
            verb = "iniciado" if action == "start" else "encerrado"
            print(f"[OK] Ambiente '{env}' {verb}")
            ok.append(env)
        else:
            failed.append(env)

    return (len(failed) == 0), {"ok": ok, "failed": failed}


def _ps_quote(value) -> str:
    """Literal single-quoted do PowerShell (``'`` vira ``''``)."""
    return "'" + str(value).replace("'", "''") + "'"


def _run_compose(argv: list[str]) -> bool:
    """No Windows mantém a janela do PowerShell; fora dele executa e captura.

    Sem ``shell=True``: o caminho do compose vem da config e nunca é
    interpretado por cmd/sh.
    """
    if sys.platform == "win32":
        script = "& " + " ".join(_ps_quote(item) for item in argv)
        return ps_launch(script)

    result = run_capture(argv)
    output = combine_output(result)
    if output:
        print(escape(output))
    return result.returncode == 0


def _init(force: bool):
    environments = docker_environments()
    target = local_path(config_path())

    if environments and not force:
        print(
            f"[yellow]{target.name} já tem docker.environments: {target}[/yellow]"
        )
        print("Use [bold]/docker env init --force[/bold] para sobrescrever.")
        return False, {
            "error": "docker.environments já existe",
            "path": str(target),
        }

    path, _created = set_docker_environments(SAMPLE_ENVIRONMENTS, force=True)

    print(f"[green]docker.environments criado em {path}[/green]")
    print()
    print(
        'Preencha "docker.environments" com nome -> caminho absoluto do '
        "docker-compose.yml:"
    )
    print()
    print(
        json.dumps(
            {"docker": {"environments": SAMPLE_ENVIRONMENTS}},
            indent=2,
            ensure_ascii=False,
        )
    )
    print()
    print("Use barras normais (C:/...) ou escape as invertidas (C:\\...).")
    print()
    _print_next_steps()

    return True, {"path": str(path), "created": True}


def _print_next_steps() -> None:
    print("Depois:")
    print("  /docker env list")
    print("  /docker env start --env meu-projeto")
    print("  /docker env stop --env meu-projeto")


def _list_environments(environments, only_running=False):
    data = {}
    print("Ambientes disponíveis:\n")

    if not environments:
        print("  (nenhum ambiente configurado)")
        print("  Crie a seção com: /docker env init")
        return data

    for name, path in environments.items():
        if not os.path.exists(path):
            print(f"  - {name}")
            print("    status: MISSING\n")
            data[name] = "MISSING"
            continue

        containers = _get_containers(path)
        status = _get_env_status_from_containers(containers)

        if only_running and status != "RUNNING":
            continue

        print(f"  - {name}")
        print(f"    status: {status}")
        data[name] = status

        print("    containers:")
        if not containers:
            print("      (nenhum)")
        else:
            for container in containers:
                print(f"      - {container['name']} ({container['state']})")

        print()

    return data


def _get_containers(compose_file):
    try:
        result = run_capture(
            ["docker", "compose", "-f", compose_file, "ps", "--format", "json"]
        )

        output = result.stdout.strip()

        if not output:
            return []

        containers = []

        for line in output.splitlines():
            data = json.loads(line)

            containers.append(
                {"name": data.get("Name"), "state": (data.get("State") or "").lower()}
            )

        return containers

    except Exception:  # noqa: BLE001 - compose ausente/arquivo inválido
        return []


def _get_env_status_from_containers(containers):
    if not containers:
        return "STOPPED"

    for container in containers:
        if container["state"] == "running":
            return "RUNNING"

    return "STOPPED"


def _print_available_envs(environments) -> None:
    print("\nAmbientes disponíveis:")
    for name in environments:
        print(f"  - {name}")
