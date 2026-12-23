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
  knowledge/db/           # snapshot/catálogo do schema (ou índice + <banco>/ no multi)
  notes/                  # notas do code:notes
  runs/<id>/              # envelopes e logs de cada execução
```

`workspace` na seção `mapper` (ou `install --workspace`) troca a raiz.

## Comandos

```text
/mapper install [--force] [--skip-docker] [--check-only] [--python <caminho>]
                [--config <caminho>] [--project <nome>] [--workspace <dir>]
                [--repo <dir>] [--stack <perfil>] [--encoding <codec>]
                [--database <nome>] [--db-name <db>] [--db-container <nome>]
                [--db-dialect <dialeto>] [--app-container <nome>]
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
| `--database <nome>` | grava as flags `db-*` em `mapper.legacy.databases.<nome>` |
| `--db-name <db>` | `mapper.legacy.db_name` (ou `databases.<nome>.db_name`) |
| `--db-container <nome>` | `mapper.legacy.db_container` (ou `databases.<nome>.db_container`) |
| `--db-dialect <dialeto>` | `mapper.legacy.db_dialect` (ou `databases.<nome>.db_dialect`) |
| `--app-container <nome>` | `mapper.legacy.app_container` |
| `--schema-dump <arquivo>` | `mapper.legacy.schema_dump` (ou `databases.<nome>.schema_dump`) |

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

### Vários bancos/schemas

O formato de banco único continua igual. Para mapear mais de um banco, declare
`legacy.databases`; o bloco `legacy` serve de padrão herdado
(`db_container`, `db_user_env`, `db_password_env`, `db_dialect`, `stack`). O
`legacy.db_name`/`schema_dump` continuam sendo o banco principal (ele vira uma
entrada implícita se não estiver repetido em `databases`):

```jsonc
"legacy": {
  "stack": "php-mysql",
  "db_container": "mysql_box",
  "db_name": "rotacar",
  "schema_dump": "C:/dumps/rotacar.sql",
  "default_database": "rotacar",
  "databases": {
    "financeiro": {
      "db_name": "financeiro",
      "schema_dump": "C:/dumps/financeiro.sql"
      // db_container herdado; use db_dialect/schema_dump próprios se precisar
    }
  }
}
```

Cada banco pode ter `db_name`, `db_container`, `schema_dump`, `db_dialect`,
`schema` e variáveis de credencial próprias. `legacy.default_database` escolhe o
padrão; sem ele vence a entrada que casa com `legacy.db_name` e depois a
primeira. As tarefas de banco aceitam `--database <nome>` (chave lógica,
`db_name` ou schema) e nomes qualificados `banco.tabela`:

```text
/mapper run db:snapshot --database financeiro
/mapper run db:schema --table financeiro.tb_titulos
/mapper run db:query --sql "SELECT * FROM tb_titulos LIMIT 5" --database financeiro
/mapper run db:links --database financeiro
```

No modo multi os catálogos ficam em `knowledge/db/<slug>/schema-catalog.json`
(mais `tables/*.md`) e `knowledge/db/schema-catalog.json` vira um índice; no
banco único o layout antigo é preservado. SQL sem qualificador é atribuído ao
banco padrão; `schema_ref` dinâmico (ex.: `{$this->db}.tabela`) continua sendo
preservado sem chute. O `graph.sqlite` e as visões (`code:brief`, `code:recall`,
`audit:*`, `graph:viz`) identificam a tabela por `(banco, tabela)` e aceitam
`--database`/`banco.tabela`.

### `db:query` somente leitura

`db:query` só aceita `SELECT`/`SHOW`/`DESCRIBE`/`EXPLAIN` e reforça a leitura:
roda em transação `READ ONLY` (MySQL e PostgreSQL), recusa comentários
executáveis `/*!...*/` do MySQL, DML/DDL escondidos em CTE (ex.:
`WITH d AS (DELETE ... RETURNING *) SELECT ...`) e funções de arquivo/lock/espera
(`pg_read_file`, `lo_import`, `LOAD_FILE`, `SLEEP`, `dblink*`…). `--limit N`
(padrão 50) limita cada `SELECT` sem `LIMIT` no topo do AST (um `LIMIT` dentro de
subconsulta ou a palavra dentro de string não conta).

### Segurança de caminhos e flags

- `code:read`, `code:outline`, `context:pack` e `code:search --path` resolvem
  symlinks (`realpath`) e recusam caminhos fora de `allowed_roots` (repo,
  workspace e `policy.allowed_roots`).
- Em `code:search`, o `--pattern` vem depois de `--`: um padrão iniciado por `-`
  é literal, nunca flag do ripgrep.
- Em `code:blast`, `--base` precisa ser uma ref git e não pode começar por `-`.

### config --set / --get

`--set` aceita **uma** atribuição por chamada (`chave=valor`) ou um objeto JSON
com a forma da seção; o caminho da chave é sempre relativo à seção `mapper`:

```text
/mapper config --set legacy.repo_path=C:/projetos/locadora
/mapper config --set legacy.stack=dotnet-sqlserver --json
/mapper config --set '{"legacy":{"encoding":"cp1252"},"workspace":"C:/mapas"}'
/mapper config --set projects.demo.legacy.stack=python
/mapper config --set legacy.databases.financeiro.db_name=financeiro
/mapper config --set legacy.databases.financeiro.schema_dump=C:/dumps/financeiro.sql
/mapper config --get legacy.databases.financeiro.schema_dump --json
```

O valor passa por JSON quando possível (`true`, `3`, `[".go"]` viram tipos;
`C:\x` continua string). Sem `--config`, a escrita vai para
`automate.local.json`; com `--config <arquivo>.json`, o próprio arquivo é
atualizado. YAML legado é somente leitura. `--json` imprime JSON puro; sem ele,
linhas `config:`/`set:`/`key:`.

Em comandos de **leitura** (`config --get`, `config`, `projects`), `--config` só
é aceito para a config do Auto-Mate ou arquivos dentro do diretório atual, do
state dir ou da raiz do plugin; fora disso o comando responde `denied`
(`--config fora das raízes permitidas para leitura`). Na escrita (`--set`,
`install`) e nas tarefas (`run`) pelo CLI, `--config` continua livre. Pelo MCP,
`--config` em `/mapper` é classificado como `destructive`, porque trocaria o
`repo_path`/workspace e escaparia das raízes permitidas; libere `/mapper` em
`mcp.commands` se precisar usar essa opção via agente.

`legacy.repo_path` e o workspace do projeto são **sempre** permitidos por
`allowed_roots`; raízes extras continuam em `policy.allowed_roots`.

## Fluxo com agente

```text
/mapper run code:brief --table tb_veiculos
/mapper run code:brief --table financeiro.tb_titulos
/mapper run code:search --pattern "function salvar_veiculo"
/mapper run code:read --file app/models/veiculo.php
/mapper run knowledge:verify --json
```
