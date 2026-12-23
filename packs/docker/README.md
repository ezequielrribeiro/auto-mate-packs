# /docker

Ambientes Docker Compose por nome, execução de comandos em contêineres e leitura
de logs. O pack é `automate_pack_docker` e exige o Docker Desktop em execução.

```powershell
/pack install --ref packs/docker
```

## Comandos

```text
/docker env list [--running]
/docker env start --env <nome>
/docker env stop --env <nome>
/docker env init [--force]
/docker exec --container <nome> --command <cmd>
/docker shell --container <nome>
/docker logs --container <nome> [--lines <N>]
```

`env start` roda `docker compose -f <arquivo> up --build -d`; `env stop` roda
`docker compose -f <arquivo> down -v` e **remove os volumes** do ambiente.

## Configuração

```json
{
  "docker": {
    "environments": {
      "locadora": "C:/projetos/locadora/docker-compose.yml"
    }
  }
}
```

`docker.environments` mapeia nome → caminho absoluto do `docker-compose.yml`.
`/docker env init` grava um exemplo em `automate.local.json`. Os nomes de
ambiente em `--env` não diferenciam maiúsculas/minúsculas (`Meu-Projeto` e
`meu-projeto` encontram a mesma entrada).
