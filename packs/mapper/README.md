# /mapper

Mapeamento de um sistema legado: código-fonte (busca JIT, sem vetorização),
banco de dados, grafo de chamadas e base de conhecimento. O pack
(`automate_pack_mapper`) aceita perfis de stack e instala as próprias
dependências no interpretador do CLI.

```powershell
/pack install --ref packs/mapper
```

## Store

O workspace padrão é `<state_dir>/workspace/mapper` (`%LOCALAPPDATA%\automate` ou
`AUTOMATE_HOME`); com `mapper.projects`, cada projeto ganha uma pasta pelo slug.

```text
<workspace>/
  knowledge/skeleton/     # project.json, SKELETON.md, MAP.md, dirs/
  knowledge/graph.sqlite  # grafo de chamadas
  knowledge/db/           # snapshot e catálogo do schema
  notes/                  # notas do code:notes
  runs/<id>/              # envelopes e logs de cada execução
```

`workspace` na seção `mapper` (ou `install --workspace`) troca a raiz.

## Comandos

```text
/mapper install [--force] [--skip-docker] [--check-only] [--python <caminho>]
                [--config <caminho>] [--project <nome>] [--workspace <dir>]
                [--repo <dir>] [--stack <perfil>] [--encoding <codec>]
                [--db-name <db>] [--db-container <nome>] [--app-container <nome>]
                [--schema-dump <arquivo>]
/mapper prepare [--full] [--config <caminho>] [--project <nome>]
/mapper config [--config <caminho>] [--project <nome>]
               [--set <chave=valor|json>] [--get <chave>] [--json]
/mapper projects [--config <caminho>]
/mapper ask --question <texto> [--context <lista>] [--budget <tokens>]
            [--no-clipboard] [--config <caminho>] [--project <nome>]
/mapper hooks install [--config <caminho>] [--project <nome>]
/mapper hooks uninstall [--config <caminho>] [--project <nome>]
/mapper hooks [--config <caminho>] [--project <nome>]
/mapper run <tarefa> [--chave valor ...]
/mapper tasks [--config <caminho>] [--project <nome>]
/mapper prompt [--no-clipboard] [--config <caminho>] [--project <nome>]
```

As tarefas do catálogo (`code:*`, `db:*`, `knowledge:*`, `audit:*`, `graph:*`)
aparecem em `/mapper tasks` e rodam por `/mapper run <tarefa>`.

`install` configura o pack sem editar JSON à mão:

| Flag | Grava em |
|---|---|
| `--workspace <dir>` | `mapper.workspace` (ou no bloco do projeto) |
| `--repo <dir>` | `mapper.legacy.repo_path` |
| `--stack <perfil>` | `mapper.legacy.stack` |
| `--encoding <codec>` | `mapper.legacy.encoding` |
| `--db-name <db>` | `mapper.legacy.db_name` |
| `--db-container <nome>` | `mapper.legacy.db_container` |
| `--app-container <nome>` | `mapper.legacy.app_container` |
| `--schema-dump <arquivo>` | `mapper.legacy.schema_dump` |

Caminhos são normalizados para absolutos. Com `--project NOME`, tudo vai para
`mapper.projects.<nome>`; sem ele, para a base da seção. `--check-only` valida as
dependências sem gravar config e `--skip-docker` é aceito por compatibilidade
(Docker só é necessário para `db:*` ao vivo).

## Configuração

```json
{
  "mapper": {
    "default": "locadora",
    "workspace": "C:/mapas",
    "legacy": {"stack": "php-mysql", "encoding": "utf-8"},
    "tools": {"python": "C:/Python312/python.exe", "rg": "rg"},
    "projects": {
      "locadora": {
        "legacy": {"repo_path": "C:/projetos/locadora", "db_name": "rotacar"},
        "workspace": "C:/mapas/locadora"
      }
    }
  }
}
```

Perfis de `--stack`/`legacy.stack`: `php-mysql` (padrão), `python`,
`java-oracle`, `dotnet-sqlserver`, `ruby-postgres`, `node-postgres` e `custom`
(overrides de `extensions`/`sql_extensions`/`languages`/`db_dialect`).

### config --set / --get

`--set` aceita **uma** atribuição por chamada (`chave=valor`) ou um objeto JSON
com a forma da seção; o caminho da chave é sempre relativo à seção `mapper`:

```text
/mapper config --set legacy.repo_path=C:/projetos/locadora
/mapper config --set legacy.stack=dotnet-sqlserver --json
/mapper config --set '{"legacy":{"encoding":"cp1252"},"workspace":"C:/mapas"}'
/mapper config --set projects.demo.legacy.stack=python
/mapper config --get legacy.stack --project demo --json
```

O valor passa por JSON quando possível (`true`, `3`, `[".go"]` viram tipos;
`C:\x` continua string). Sem `--config`, a escrita vai para
`automate.local.json`; com `--config <arquivo>.json`, o próprio arquivo é
atualizado. YAML legado é somente leitura. `--json` imprime JSON puro; sem ele,
linhas `config:`/`set:`/`key:`.

`legacy.repo_path` e o workspace do projeto são **sempre** permitidos por
`allowed_roots`; raízes extras continuam em `policy.allowed_roots`.

## Fluxo com agente

```text
/mapper code:brief --table tb_veiculos
/mapper code:search --pattern "function salvar_veiculo"
/mapper code:read --file app/models/veiculo.php
/mapper knowledge:verify --json
```
