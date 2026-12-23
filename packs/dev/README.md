# /dev

Task runner no estilo gulp.js (`runfile.py` com `task`, `series`, `parallel`,
`watch`), além de scaffold de packs e instalação de dependências. O pack é
`automate_pack_dev`.

```powershell
/pack install --ref packs/dev
```

## Comandos

```text
/dev run [--task <nome>] [--watch] [--watch-background]
         [--watch-pattern <glob>]... [--dry-run] [--continue] [--json]
         [--cwd <dir>] [--runfile <arquivo>] [--workspaces <glob>]
         [--filter <glob>] [--cache-dir <dir>] [--no-cache] [--force]
         [--subprocess] [--option chave=valor]...
/dev run list [--json] [--filter]
/dev run init
/dev new --name <nome> [--root <dir>] [--deps]
/dev pack --name <nome> [--out <arquivo>] [--force]
/dev deps --name <nome> [--force] [--offline]
```

`run init` cria um `runfile.py` no diretório atual; `run --task` executa a task
do runfile mais próximo (`--runfile` força um arquivo) e `--watch` reexecuta a
cada mudança. `--watch-background` (sozinho ou com `--watch`) inicia o watch em
um processo separado, imprime PID e caminho do log (`workspace/dev/watch/`) e
retorna sem esperar; o watch continua depois que o CLI termina. `new`/`pack`
geram o esqueleto de um pack novo.

`/pack install` instala o `requirements.txt` do pack. `/dev deps` serve apenas
para rodar um pack em desenvolvimento fora do store (por exemplo via
`AUTOMATE_PACKS`), instalando as dependências no interpretador do CLI.

## Fluxo com agente

```python
# runfile.py
from automate.run import task, series, cmd

@task
def lint():
    return cmd("uv run ruff check .")

@task
def testes():
    return cmd("uv run pytest -q")
```

```text
/dev run --task testes --watch --json
```
