---
name: automate-mapper
description: Navegar e manter mapas de código e banco de projetos registrados no Auto-Mate /mapper via CLI (code:brief, code:search, code:read, code:symbol, db:schema, knowledge:verify, code:skeleton).
---

# Mapper

Use esta skill quando a tarefa envolver entender, navegar ou alterar um projeto
mapeado no Auto-Mate (código legado ou atual, SQL, tabelas). Os mapas ficam em
`%LOCALAPPDATA%\automate\workspace\mapper\<projeto>\knowledge\`; o código
nunca é copiado nem vetorizado.

## Execução (CLI, sem MCP)

Execute sempre pelo wrapper da skill principal `automate`:

```powershell
python <AUTOMATE_SKILL>/scripts/mate.py /mapper run code:brief --path src/app.py --json
python <AUTOMATE_SKILL>/scripts/mate.py /mapper projects
```

`<AUTOMATE_SKILL>` é a base da skill `automate` (normalmente `../automate` a
partir desta skill). Se o wrapper não existir, use `auto-mate` do PATH com
`AUTOMATE_NO_CLIPBOARD=1`. O wrapper nunca copia para o clipboard.

## Resolver o projeto

O motor resolve o projeto automaticamente; passe `--project <nome>` para
forçar outro ou quando o diretório atual contiver vários repositórios
mapeados (nesse caso ele retorna erro de ambiguidade).

1. Precedência: `--project` → `MAPPER_PROJECT` → `.automate.json` mais próximo
   → `repo_path` que contém o cwd (ou único filho dele) → `default`.
2. Em dúvida, rode `/mapper projects` e compare `repo_path` normalizado.
   Em workspace com mais de um repo mapeado, **sempre** passe `--project`.
3. Se o repo não estiver cadastrado, peça ao usuário para cadastrar; **não
   adivinhe**.

## Caminho ideal

- Contexto inicial: `/mapper run code:brief --path <arquivo>|--dir <dir>|--symbol <nome>|--table <t>|--changed --json`
  (ou `--query "<pergunta>"` para resolver a âncora). Sem âncora o brief falha
  — escolha uma. Use `--budget` (tokens) para limitar.
- Ver o corpo: `/mapper run code:read --file <rel> --start N --end N`.
- Assinaturas/imports: `/mapper run code:outline --file <rel>`.
- Localizar: `/mapper run code:search --pattern <regex> [--path <dir>] [--glob <padrão>] [--max-results N]`.
- Quem chama/define: `/mapper run code:symbol --name <nome> --kind both [--max-results N]`;
  chamadores: `code:callers --name <nome> [--depth N] [--max-symbols N] [--json]`;
  impacto de diff: `code:blast [--base <ref>] [--json]`.
- Banco (somente em projeto com banco configurado; em projeto sem banco os
  `db:*` retornam aviso/erro): `/mapper run db:schema --table <t>`;
  `/mapper run db:query --sql "SELECT ..." [--limit N]`; `db:links`.
  Em projetos com vários bancos (`legacy.databases`), passe `--database <nome>`
  ou use `banco.tabela` (`db:schema`, `db:query`, `db:links`, `db:snapshot`,
  `code:brief`, `audit:removal`); tabela ambígua sem qualificação retorna erro.
- Mapa: `/mapper run code:skeleton --level map|dir|part [--path <dir>]`
  (incremental; `--full` força coleta completa).

## Frescor

- `code:brief` traz `freshness.status` (`fresh|stale|dirty|unknown`).
- `/mapper run knowledge:verify --json` devolve o mesmo status; leia `status`
  no bloco `automate-result` mesmo quando o comando sair com código diferente de 0.
- `stale`: rode `code:skeleton` (incremental) antes de confiar no mapa.
- `dirty`/`unknown`: prefira `code:search`/`code:read` para conteúdo exato;
  regenere quando necessário.
- Depois de editar arquivos: `code:skeleton` para o projeto.
- Se mudou schema/SQL: `/mapper run db:snapshot` e `/mapper run db:links`.
- O mapa não é fonte de verdade para linhas; `code:search`/`code:read` são.

## Saída e parâmetros

- O resultado vem em um bloco `automate-result`; o payload está em `details:`.
- `[truncado: ...]` significa que há mais conteúdo: refine com `--path`,
  `--glob`, `--max-results`, `--max-lines` ou `--budget`.
- `status: denied|error|failure|unavailable` no bloco explica a falha; exit code
  diferente de 0 não é problema de transporte.
- Parâmetros são as flags CLI (`--kebab-case`); `--project` e `--config` valem
  para todas as tarefas. Em comandos de leitura (`config --get`, `config`,
  `projects`), `--config` só é aceito dentro do cwd, do state dir, da raiz do
  plugin ou para a config do Auto-Mate. Pelo MCP, `--config` em `/mapper` é
  `destructive` (troca `repo_path`/workspace); não use em leitura sem liberação
  explícita em `mcp.commands`.

## Regras

- Nunca passe caminho absoluto em `code:read`/`code:search`; use caminho
  relativo ao `legacy.repo_path`. Se usar `code:search --path X`, os caminhos
  retornados são relativos a `X`; recomponha o prefixo antes do `code:read`
  (ou busque sem `--path`).
- Peça confirmação ao usuário antes de tarefas que gravam ou alteram estado:
  `/mapper install`, `/mapper prepare`, `/mapper hooks install`,
  `audit:removal`, `graph:viz` e comandos de outros packs que escrevem arquivos.
- Não edite `knowledge/`; regenere com `code:skeleton`/`db:snapshot`/`db:links`.
- `db:query` é somente leitura: só `SELECT`/`SHOW`/`DESCRIBE`/`EXPLAIN`, em
  transação `READ ONLY`; recusa `/*!...*/`, DML/DDL em CTE e funções de
  arquivo/lock/espera (`pg_read_file`, `LOAD_FILE`, `SLEEP`…).
- Em `code:search`, `--pattern` iniciado por `-` é literal (use `--glob` para
  filtros); em `code:blast`, `--base` não pode começar por `-`.
- O mapper não altera arquivos; para aplicar patch, o usuário usa `git apply` ou
  uma task do `/dev run`.
- Se `sqlglot` estiver ausente, `db:*` fica indisponível; `code:*` continua
  funcionando. Informe o usuário com o comando de instalação.
