---
name: automate-mapper
description: Navegar e manter mapas de código e banco de projetos registrados no Auto-Mate /mapper via MCP (code:brief, code:search, code:read, code:symbol, db:schema, knowledge:verify, code:skeleton).
---

# Mapper

Use esta skill quando a tarefa envolver entender, navegar ou alterar um projeto
mapeado no Auto-Mate (código legado ou atual, SQL, tabelas). Os mapas ficam em
`%LOCALAPPDATA%\automate\workspace\mapper\<projeto>\knowledge\`; o código
nunca é copiado nem vetorizado.

## Ferramentas

- `automate_execute({ command: "/mapper run <task>", params: {...} })`
  (Code Mode: `tools.automate.automate_execute({...})`).
- `automate_commands` e `automate_help` para descobrir.
- Atalhos: `automate_map_projects`, `automate_map_verify`,
  `automate_map_brief`, `automate_map_search`, `automate_map_read`,
  `automate_map_symbol`, `automate_map_index` (Code Mode:
  `tools.automate.automate_map_brief`, etc.).

## Resolver o projeto

O motor resolve o projeto automaticamente; só passe `project` para forçar
outro projeto.

1. Precedência: `--project` → `MAPPER_PROJECT` → `.automate.json` mais próximo
   → `repo_path` que contém o cwd → `default`.
2. Em dúvida, rode `map_projects` e compare `repo_path` normalizado.
3. Se o repo não estiver cadastrado, peça ao usuário para cadastrar; **não
   adivinhe**.

## Caminho ideal

- Contexto inicial: `map_brief` com `path`, `table`, `symbol`, `dir` ou
  `changed=true`; `json=true` para leitura estruturada. Sem âncora o brief
  falha — escolha uma.
- Ver o corpo: `map_read` (`file`, `start`, `end`).
- Assinaturas/imports: `/mapper run code:outline`.
- Localizar: `map_search` (`pattern`, `path`, `glob`, `max_results`).
- Quem chama/define: `map_symbol` (`kind=both`).
- Banco: `/mapper run db:schema --table <t>`; consultas de leitura com
  `/mapper run db:query --sql "SELECT ..."`. Em projetos com vários bancos
  (`legacy.databases`), passe `--database <nome>` ou use `banco.tabela`
  (`db:schema`, `db:query`, `db:links`, `db:snapshot`, `code:brief`,
  `audit:removal`); tabela ambígua sem qualificação retorna erro. `ask` com
  contexto `db` lista os bancos configurados.
- Mapa: `map_index` (`level=map|dir|part`).

## Frescor

- `code:brief` traz `freshness.status` (`fresh|stale|dirty|unknown`).
- `map_verify` (`json=true`) devolve o mesmo status; exit 2 não é falha de
  transporte — leia o `status`.
- `stale`: rode `map_index` (incremental) antes de confiar no mapa.
- `dirty`/`unknown`: prefira `map_search`/`map_read` para conteúdo exato;
  regenere quando necessário.
- Depois de editar arquivos: `map_index` para o projeto.
- Se mudou schema/SQL: `/mapper run db:snapshot` e `/mapper run db:links`.
- O mapa não é fonte de verdade para linhas; `code:search`/`code:read` são.
- `map_index` é `read` na política do MCP: funciona mesmo com
  `allow_write=false`. Não use `/mapper prepare` via MCP (é `write`).

## Parâmetros (MCP → CLI)

`params` usa snake_case e vira `--kebab-case=valor`. Principais:

- globais: `project`, `config`, `no_clipboard`.
- `code:brief`: `path|table|symbol|dir|changed`, `budget` (tokens), `mode`,
  `json`.
- `code:search`: `pattern` (obrigatório), `path`, `glob`, `max_results`.
- `code:read`: `file` (obrigatório, relativo ao repo), `start`, `end`,
  `max_lines`.
- `code:symbol`: `name` (obrigatório), `kind` (`def|ref|both`), `max_results`.
- `code:skeleton`: `level` (`index|map|dir|part`), `path`, `part`, `full`,
  `split_map`, `map_part_chars`.
- `db:snapshot`/`db:schema`/`db:query`/`db:links`: `database` (chave lógica ou
  `db_name`); `db:schema --table banco.tabela` também resolve.
- `code:brief`: `database` junto de `table` quando houver tabelas homônimas.
- `knowledge:verify`: `json`, `deep`, `fail_on_dirty`.

## Saída

- O resultado vem em um bloco `automate-result`; o payload está em
  `details:`.
- `[truncado: ...]` significa que há mais conteúdo: refine com `path`, `glob`,
  `max_results`, `max_lines` ou `budget`.
- `status: denied|error` no bloco é bloqueio de política/parâmetro, não bug.

## Regras

- Nunca passe caminho absoluto em `code:read`/`code:search`; use caminho
  relativo ao `legacy.repo_path`. Se usar `code:search path=...`, os caminhos
  retornados são relativos a esse `path`; para reutilizar no `code:read`,
  prefira `code:search` sem `path` ou ajuste o prefixo.
- Não edite `knowledge/`; regenere com `map_index`.
- Não rode `install`, `hooks install`, `audit:removal` nem outros `write` via
  MCP; peça ao usuário.
- `db:query` é somente leitura.
- O mapper não altera arquivos; para aplicar patch, o usuário usa `git apply` ou
  uma task do `/dev run`.
- Se `sqlglot` estiver ausente, `db:*` fica indisponível; `code:*` continua
  funcionando. Informe o usuário com o comando de instalação.
