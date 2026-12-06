"""``/docker shell``: terminal PowerShell conectado ao container."""

from automate.packs.helpers.proc import docker_exists, ps_launch


def run(pack, parsed):
    container_name = parsed["container"]

    exists, error = docker_exists(container_name)

    if not exists:
        if error:
            print(f"[ERRO] {error}")
        else:
            print(f"Container '{container_name}' não encontrado")
        return False, {"error": f"container '{container_name}' não encontrado"}

    print(f"Abrindo terminal para o container: {container_name}")

    docker_cmd = (
        f"Set-ExecutionPolicy Bypass -Scope Process; "
        f"docker exec -it {container_name} bash"
    )

    if not ps_launch(docker_cmd):
        return False, {"error": "falha ao abrir o PowerShell"}

    return True, {"container": container_name}
