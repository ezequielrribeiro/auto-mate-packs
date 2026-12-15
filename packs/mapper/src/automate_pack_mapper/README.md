# Mapper — pack de mapeamento de código e banco

Ponto de entrada único do mapeamento de um sistema legado (PHP/MySQL/JS). Recebe blocos
`automate` (colados do LLM), executa tarefas do catálogo e devolve um bloco
`automate-result` (no terminal e no clipboard).

A troca com o LLM é **manual**: você copia o bloco do chat e cola na TUI; o resultado
volta no clipboard. A execução genérica de comandos fica no MCP nativo (`core/mcp/`).

> **Escopo:** apenas mapeamento de código-fonte e banco. Execução (`shell`/`py`/`docker`),
> patch, monitores, estado, validação, limpeza e RAG **não** pertencem a este pack.
> Use `/docker` e `/dev`; para aplicar um patch, use `git apply` ou uma task do
> `/dev run`. RAG é o pack `/rag` (o `ask` só consulta RAG com
> `--context rag:<fonte>`, via registry).

## Estratégia: busca JIT, não ingestão vetorial

Código-fonte **não** é vetorizado. O LLM navega pelo repositório com busca
determinística, guiada por um mapa leve:

```text
code:skeleton  ->  project.json + SKELETON.md (símbolos, tabelas, imports)
code:search    ->  ripgrep no repositório
code:read      ->  leitura fatiada por linha
code:outline   ->  assinaturas + imports de um arquivo
code:symbol    ->  definições (ast-grep) e chamadas (ripgrep)
```

## Perfis de stack

O recorte de arquivos, as linguagens do parser, os imports e o dialeto SQL vêm de um
**perfil de stack** resolvido de `legacy.stack` (padrão `php-mysql`):

| Perfil | Extensões | Linguagens (ast-grep) | Dialeto |
|---|---|---|---|
| `php-mysql` (padrão) | php, js, jsx, ts, tsx, py | php, javascript, typescript, tsx, python | mysql |
| `java-oracle` | java, jsp | java | oracle |
| `dotnet-sqlserver` | cs | csharp | tsql |
| `ruby-postgres` | rb, erb | ruby | postgres |
| `node-postgres` | js, jsx, ts, tsx, mjs, cjs | javascript, typescript, tsx | postgres |
| `custom` | overrides | overrides | overrides |

Overrides na configuração (vencem o perfil):

```yaml
legacy:
  stack: custom
  extensions: [".go", ".tmpl"]
  sql_extensions: [".go"]
  languages: { ".go": "go" }
  db_dialect: postgres
  encoding: cp1252
```

Dialetos com snapshot/consulta **ao vivo**: `mysql`, `postgres`. Os demais usam
`legacy.schema_dump`. Encoding: UTF-8 → `legacy.encoding` → cp1252/latin-1.

Para adicionar uma linguagem: registre extensão/kinds em `profiles.py`
(`EXTENSION_LANGUAGES`, `DEFINITION_KINDS`, `IMPORT_PATTERNS`), o fallback regex em
`astsym.py` e, se for uma stack recorrente, um perfil novo. Linguagem fora da allowlist
**nunca** chega ao ast-grep (ele derruba o processo com linguagem inválida).

## Estrutura

```text
commands/
├── packs/
│   └── mapper/                 # única entrada /mapper (pack.py + handlers/)
└── complements/
    ├── mapper/                 # biblioteca de mapeamento + lifecycle/workspace/fixture
    │   ├── install.ps1          # instalador (depend?ncias + config)
    │   ├── requirements.txt     # deps Python do plugin
    │   ├── mapper.example.yaml # template da configuração
    │   ├── fixture/exemplo-locadora/  # fixture RotaCar (versionada)
    │   ├── workspace/           # mapper.yaml + knowledge/ + runs/ (gitignored)
    │   └── requirements.txt     # dependências instaladas no CLI
    └── mapper_core/            # engine, config, formatter, commands.py,
                                 # pack_manifest.py e packs.py
```

O único comando é descoberto por `core.packs.registry.discover()`: o
`commands/packs/mapper/pack.py` expõe um `MapperPackManifest` (subclasse de
`PackManifest`) com `NAME`, `TASKS` e `LOAD_TASKS`. O `run` usa
`SubCommand(passthrough=True)` porque o catálogo de 23 tarefas é dinâmico; lifecycle,
`ask`, `tasks` e `prompt` têm schema tipado.

O `install.ps1` instala `requirements.txt` no interpretador do CLI, instala
`requirements-mapper.txt` (raiz) no interpretador do CLI e grava a seção `mapper` no
`automate.local.json` com caminhos absolutos. O `mapper_core/bootstrap.py` apenas
verifica as dependências (PyYAML, pyperclip, sqlglot) e devolve a dica de `pip`; ele não
altera o `sys.path` do processo.

> **Módulos do plugin não podem ter nome de módulo da stdlib.** O plugin já teve um
> `types.py`, que sombreava o `types` da biblioteca padrão quando a pasta do mapper
> entrava no `sys.path` (subprocessos do pip, execução a partir da pasta) e quebrava
> a instalação. O arquivo hoje é `mapper_core/task_types.py` e
> `tests/mapper/test_package_layout.py` impede a reincidência.

## Instalação

```powershell
auto-mate /mapper install
auto-mate /mapper install --check-only
auto-mate /mapper install --force
auto-mate /mapper install --repo C:/projetos/locadora --stack php-mysql --workspace C:/mapas
auto-mate /mapper install --project locadora --repo C:/projetos/locadora --db-name rotacar
```

O instalador é idempotente e retomável: cada etapa que toca o disco tem retry, depend?ncias
pela metade é refeito e rodar de novo após uma falha retoma do ponto problemático.

O **core** exige Python **3.10+**. O instalador procura por `-PythonExe`,
`MAPPER_PYTHON` (`HARNESS_PYTHON` legado), `py -0p`, `C:\Python3*`, `%LOCALAPPDATA%`,
registro e `PATH`
(ignorando o atalho da Microsoft Store).

| Flag | Efeito |
|---|---|
| `--check-only` | Só valida pré-requisitos, caminhos e permissão de escrita; não grava config |
| `--skip-docker` | Aceito por compatibilidade; Docker só é exigido por `db:*` ao vivo |
| `--force` | Regenera a configuração mesmo se já existir (preserva `projects`) |
| `--python CAMINHO` | Força o interpretador do CLI |
| `--config CAMINHO` | Grava em outro arquivo (JSON) em vez do overlay local |
| `--project NOME` | Grava as flags em `mapper.projects.<NOME>` |
| `--workspace DIR` | Workspace do projeto (absoluto) |
| `--repo DIR` | `legacy.repo_path` do sistema legado (absoluto) |
| `--stack PERFIL` | `legacy.stack`: `php-mysql`, `python`, `java-oracle`, `dotnet-sqlserver`, `ruby-postgres`, `node-postgres`, `custom` |
| `--encoding CODEC` | `legacy.encoding` |
| `--database NOME` | grava as flags `--db-*` em `legacy.databases.<NOME>` |
| `--db-name DB` | `legacy.db_name` (ou `databases.<NOME>.db_name`) |
| `--db-container NOME` | `legacy.db_container` (ou `databases.<NOME>.db_container`) |
| `--db-dialect DIALETO` | `legacy.db_dialect` (ou `databases.<NOME>.db_dialect`) |
| `--app-container NOME` | `legacy.app_container` |
| `--schema-dump ARQUIVO` | `legacy.schema_dump` (ou `databases.<NOME>.schema_dump`, absoluto) |

Para reinstalar as depend?ncias, rode `/mapper install --force`.

## Operação

| Subcomando | O que faz | Flags |
|---|---|---|
| `prepare` | Coleta o banco + esqueleto + vínculos | `--full` |
| `config` | Mostra caminhos do plugin/workspace, `tools.*` e o perfil efetivo | — |

```text
/mapper prepare                  # db:snapshot, code:skeleton, db:links
/mapper prepare --full           # esqueleto completo
/mapper config                   # mostra caminhos usados
```

O pack **não** sobe/derruba contêineres. O banco vem de `legacy.schema_dump` ou de um
MySQL já no ar. A fixture versionada sobe com `/dev run --task fixture_setup`
(`setup.ps1`) e para com `/docker env stop --env exemplo-locadora` (compose em
`docker.environments`).

**`prepare`** para no primeiro erro e informa em qual tarefa parou. A ordem é fixa:
`db:snapshot` → `code:skeleton` → `db:links`. O esqueleto vem **antes** do `db:links`
porque é ele que resolve o símbolo (função/método) de cada ocorrência de SQL.

O `prepare` define `MAPPER_DB_USER=rotacar_read` / `MAPPER_DB_PASSWORD=readpass` se
não existirem (credenciais da fixture).

## Vários bancos/schemas

O formato de **banco único** continua igual. Para incluir outros bancos, declare
`legacy.databases` (mapa `chave lógica -> configuração`). O bloco `legacy` é o
padrão herdado (`db_container`, `db_user_env`, `db_password_env`, `db_dialect`,
`stack`, `encoding`); o `db_name`/`schema_dump` da base continuam sendo o banco
principal e viram uma entrada implícita se não aparecerem em `databases`:

```jsonc
legacy: {
  stack: php-mysql,
  db_container: mysql_box,
  db_name: rotacar,
  schema_dump: C:/dumps/rotacar.sql,
  default_database: rotacar,          // opcional
  databases: {
    financeiro: {
      db_name: financeiro,
      schema_dump: C:/dumps/financeiro.sql,
      db_dialect: mysql               // opcional (herda o perfil)
    }
  }
}
```

- Chave lógica, `db_name` e `schema` (opcional, ex. Postgres/SQL Server) são aliases
  aceitos por `--database` e por `banco.tabela`.
- `schema_dump` e credenciais podem ser por banco; um mesmo dump com vários `USE`
  pode ser compartilhado por entradas — as tabelas são separadas por schema.
- **Banco padrão**: `legacy.default_database` → entrada que casa com
  `legacy.db_name` → primeira. `db:snapshot` sem `--database` percorre todos;
  falha em um banco retorna erro com o detalhe por banco.
- **Artefatos**: com um banco, o layout antigo é preservado
  (`knowledge/db/schema-catalog.json` + `tables/*.md`). Com dois ou mais:
  `knowledge/db/<slug>/schema-catalog.json` + `<slug>/tables/*.md`, e o arquivo
  raiz vira o índice `mapper.db-index.v1`.
- **`db:schema`/`db:query`/`db:links`/`db:snapshot`** aceitam `--database`; tabela
  ambígua sem qualificação gera erro pedindo `--database`/`banco.tabela`.
- **`db:query`** escolhe contêiner/banco/dialeto da entrada e valida qualificadores:
  referenciar um banco em outra conexão/dialeto é negado com a dica de usar
  `--database`. A máscara de colunas consulta o catálogo correto.
- **`db:links`**: SQL qualificado (`rotacar.tb_x`, `financeiro.tb_y`) e não
  qualificado (atribuído ao banco padrão) geram vínculos com `database` resolvido;
  `schema_ref` dinâmico continua preservado. PKs/FKs inferidas são por
  `(banco, tabela)`, incluindo FKs entre schemas; visões vão para
  `links/tables/<banco>/<tabela>.md` no modo multi.
- **Store e consumidores**: `graph.sqlite` (schema v2, migração automática) guarda
  `database` em `tables`/`table_ops`/`fk_inferred`; `code:brief`, `code:recall`,
  `audit:*`, `graph:viz` e `code:blast` distinguem tabelas homônimas e aceitam
  `--database`/`banco.tabela`. `ask` (`context db`) mostra uma seção por banco.

```text
/mapper install --database financeiro --db-name financeiro \
  --db-container mysql_box --schema-dump C:/dumps/financeiro.sql
/mapper run db:snapshot --database financeiro
/mapper run db:schema --table financeiro.tb_titulos
/mapper run db:query --sql "SELECT * FROM tb_titulos LIMIT 5" --database financeiro
/mapper run db:links --database financeiro
/mapper run code:brief --table financeiro.tb_titulos
```

## Vários projetos

A seção `mapper` pode declarar **vários projetos**. O bloco de cada projeto é
mesclado sobre a base da seção (o que não for sobrescrito é herdado: `tools`,
`output`, `policy`, `hooks`, ...) e o workspace padrão passa a ser
`<workspace base>/<slug do projeto>`.

```jsonc
"mapper": {
  "default": "locadora",
  "workspace": "commands/complements/mapper/workspace",   // base dos projetos
  "tools": { "python": "<sys.executable>", "rg": "rg" },
  "projects": {
    "locadora": { "legacy": { "stack": "php-mysql", "repo_path": "C:/sistemas/locadora" } },
    "cli":      { "workspace": "workspace/cli",
                  "legacy": { "stack": "python", "repo_path": "C:/projetos/auto-mate" } }
  }
}
```

Resolução do projeto efetivo: `--project NOME` → `MAPPER_PROJECT` → `default`. Sem
`projects`, a seção plana continua valendo como um projeto só (compatibilidade).
Workspace explícito no projeto vence a derivação por slug; o slug remove
pontuação e barras (`Minha Locadora` → `minha-locadora`), então o nome nunca
escapa do workspace base.

```text
/mapper projects                          # lista nome, repo, stack e workspace
/mapper config --project cli              # caminhos/perfil do projeto
/mapper prepare --project locadora        # cada projeto tem seu knowledge/
/mapper run code:search --pattern "x" --project cli
/mapper hooks install --project cli       # hook grava --project no script
```

O que é **global** (herdado pela base): `tools`, `output`, `policy`, `graph`,
`hooks` (exceto `log`, que segue o workspace do projeto). O que é **por projeto**:
`legacy.*` (`repo_path`, banco, `schema_dump`, `exclude`), `workspace` e
`plugins.mapper.enabled`. `knowledge/`, `runs/` e `graph.sqlite` ficam sob o
workspace do projeto, então frescor (`knowledge:verify`) e store não se
misturam.

## Uso do contrato

```text
/mapper run <task> [--chave valor ...] [--yes] [--dry-run]
/mapper ask --question "<pergunta>" [--context map,brief,skeleton,db,code[,rag:<fonte>]
/mapper prompt
/mapper tasks
/mapper projects
/mapper hooks install|uninstall|status
/mapper run env:check
```

Opções globais: `--config CAMINHO` (ou a variável `MAPPER_CONFIG`; `HARNESS_CONFIG`
continua aceita como fallback legado) e `--project NOME` (ou `MAPPER_PROJECT`).

### `run`

Executa uma tarefa do catálogo diretamente. Parâmetros usam `--chave valor` ou
`--chave=valor` (kebab-case na CLI, snake_case no bloco):

```text
/mapper run code:search --pattern "UPDATE.*tb_veiculos" --path cadastro
/mapper run code:read --file cadastro/veiculo.php --start 10 --end 40
/mapper run db:schema --table tb_veiculos
/mapper run db:schema --table financeiro.tb_titulos
/mapper run db:query --sql "SELECT * FROM tb_titulos" --database financeiro
```

Tarefas de leitura rodam sem confirmação. Tarefas de escrita pedem `y/N`; `--yes` pula a
confirmação somente na linha de comando.

### `ask` / `prompt`

`ask` monta um prompt com a pergunta e, conforme `--context`, inclui:

- `brief`: pacote ancorado quando a pergunta cita path/tabela/símbolo;
- `map` (padrão): `workspace/knowledge/skeleton/MAP.md`;
- `skeleton`: `workspace/knowledge/skeleton/SKELETON.md`;
- `db` (padrão): resumo de tabelas/colunas dos catálogos (uma seção por banco no multi);
- `code`: ocorrências do identificador mais provável da pergunta (via `code:search`);
- `rag:<fonte>`: trechos do pack `/rag` (opcional; exige o pack registrado e a fonte
  configurada em `rag.sources`). Sem `/rag`, entra como nota e o prompt continua.

O texto é impresso e copiado para o clipboard. `prompt` monta o prompt de instrução na
execução, a partir do registro de tarefas: catálogo com parâmetros, intent e descrição.
Nada fica fixo no código, então tarefas novas entram no prompt automaticamente. A saída
segue o mesmo pipeline das demais tarefas (bloco `automate-result` impresso e copiado;
`--no-clipboard` desliga a cópia).

### `tasks` / `hooks`

- `tasks`: lista `tarefa`, `intent` (`read`/`write`) e descrição.
- `hooks install|uninstall|status`: instala/remove hooks `post-commit` e `post-merge` no
  repositório legado. O padrão é `code:skeleton` (incremental); ajuste `hooks.tasks`.
  Com `mapper.projects`, o script gerado carrega o `--project` do projeto efetivo.
- `run env:check`: verifica git, Docker, workspace e `tools.*`. Docker é aviso, não falha:
  o mapeamento funciona sem ele.

## Flags comuns

| Flag | Aplicação | Efeito |
|---|---|---|
| `--config CAMINHO` | qualquer subcomando | Usa outra configuração |
| `--yes` | `run` | Pula confirmação de escrita (não vale para blocos do LLM) |
| `--dry-run` | `run` | Valida tarefa e política, sem executar |
| `--chave valor` | `run` | Parâmetro da tarefa (`--split-map=true` etc.) |
| `--database NOME` | `db:*`, `code:brief`, `audit:removal` | Seleciona banco lógico/schema no multi-banco |
| `--context ...` | `ask` | Contextos do prompt |
| `--full` | `prepare`, `code:skeleton` | Reindexação completa |
| `--split-map` / `--map-part-chars N` | `code:skeleton` | Mapa completo em `map/part-NNN.md` + índice |
| `--part N` | `code:skeleton` (`level=part`) | Devolve uma parte do mapa dividido |
| `--no-clipboard` | `run`, `ask`, `prompt` | Não copia a saída para o clipboard (usado pelo MCP) |
| `--force` | `install`, `code:skeleton` | Regenera config / reconstrói índice |
| `--skip-docker` | `install` | Não exige Docker |
| `--check-only` | `install` | Só valida |

## Status e artefatos

| Status | Significado |
|---|---|
| `success` | Tarefa concluída; exit code 0 |
| `failure` | Rodou, mas o resultado foi negativo |
| `error` | Erro de bloco, parâmetro ou do mapper |
| `denied` | Barrado pela política ou pelo usuário |
| `timeout` | O prazo expirou; o processo foi encerrado |

Cada execução usa `workspace/runs/<id>/` apenas para logs de progresso (sem histórico
indexado). O clipboard recebe o bloco truncado por `output.max_chars.clipboard`
(padrão 12.000 caracteres).

O workspace de conhecimento:

```text
workspace/knowledge/
├── skeleton/   project.json + SKELETON.md + MAP.md + dirs/ (+ map/ com split_map)
├── db/         schema-catalog.json + tables/*.md (multi: índice + <slug>/schema-catalog.json + <slug>/tables/*.md)
└── links/      code-db-links + fk-inferred + includes + tables/*.md
```

## Tarefas

| Tarefa | Intent | Descrição |
|---|---|---|
| `code:skeleton` | read | Esqueleto em níveis (índice, `level=map`, `level=dir path=`); `split_map` gera o mapa completo em partes + índice; incremental |
| `code:search` | read | Busca textual (ripgrep) no repositório |
| `code:read` | read | Lê um intervalo de linhas |
| `code:outline` | read | Imports + assinaturas de um arquivo |
| `code:symbol` | read | Definições e chamadas de um símbolo |
| `code:brief` | read | Pacote limitado para path/tabela/símbolo/dir, com impacto, budget e omissões |
| `code:recall` | read | Resolve pergunta em linguagem natural para uma âncora (determinístico) |
| `code:callers` | read | Quem chama um símbolo (BFS `in` sob demanda, heurístico) |
| `code:blast` | read | Blast radius de um diff git (arquivos, símbolos, chamadores, tabelas) |
| `code:notes` | read | Lista/casa notas Markdown de decisão por `touches` |
| `context:pack` | read | Empacota arquivos em Markdown |
| `knowledge:verify` | read | Frescor do mapa/vínculos vs. commit e fontes (`path`, `deep`, `fail_on_dirty`, `json`) |
| `knowledge:evals` | read | Evals do brief/blast com gate de regressão (`recall@5`) |
| `audit:removal` | write | Cria ledger de completude para remoção/migração |
| `audit:verify` | read | Reexecuta o ledger e falha se sobrarem referências ativas |
| `graph:stats` | read | Contagens do store SQLite (arquivos, símbolos, operações, FKs) |
| `graph:viz` | write | Exporta um `index.html` estático (Contexto/Código/Outline) |
| `db:snapshot` | read | Schema dos bancos configurados (live MySQL/Postgres ou dump; `--database`) |
| `db:schema` | read | Markdown de uma tabela (`--database`/`banco.tabela`) |
| `db:query` | read | SELECT/SHOW/DESCRIBE/EXPLAIN (`--database`) |
| `db:links` | read | SQL embutido + FKs inferidas + includes/imports + visões `tables/*.md` (por banco no multi) |
| `env:check` | read | Git, Docker (opcional), workspace e perfil |
| `prompt` | read | Prompt do LLM com o catálogo vivo |

## Donos das tarefas

Há um único pack (`mapper`) e duas tarefas de core (`env:check`, `prompt`). O mapa
`tarefa -> dono` fica em `mapper_core/packs.py` e é validado por
`tests/mapper/test_packs.py`.

Tarefas `write` pedem confirmação. Blocos vindos do LLM nunca aceitam `--yes`; a
confirmação na TUI abre um modal (`y`/`n`) com a prévia da tarefa; no terminal continua
`y/N`.

## Esqueleto em níveis

`code:skeleton` grava em `workspace/knowledge/skeleton/`:

| Arquivo | Conteúdo |
|---|---|
| `project.json` | índice completo (símbolos, tabelas, imports) |
| `SKELETON.md` | repo pequeno: símbolos inline; repo grande: índice (diretórios + tabelas), dentro de 16.000 caracteres |
| `MAP.md` | por diretório, os 5 arquivos mais relevantes |
| `map/part-NNN.md` | mapa completo em partes (com `split_map`), dentro de `map_part_chars` cada |
| `dirs/<dir>.md` | símbolos de cada diretório, lidos sob demanda |

```text
code:skeleton                              # gera tudo (incremental)
code:skeleton --level map                  # devolve o MAP.md (ou o índice das partes)
code:skeleton --level dir --path cadastro  # símbolos de cadastro/ (e subpastas)
code:skeleton --split-map=true --map-part-chars=24000
code:skeleton --level part --part 2        # uma parte do mapa
code:skeleton --exclude "relatorios,*_old.php"
```

**Mapa completo em partes.** Com `split_map=true` (ou `skeleton.map_split: true`) o
`MAP.md` deixa de listar só os 5 arquivos mais relevantes por diretório: ele traz todos
os arquivos e, se passar de `map_part_chars` (padrão 24.000), é gravado como
`map/part-001.md`, `map/part-002.md`… e o `MAP.md` vira um índice. O LLM lê só a parte
necessária com `code:skeleton level=part part=<N>`.

Exclusões permanentes em `legacy.exclude` (globs de diretório, caminho ou nome); valem
para `code:skeleton` e `db:links`. Toda saída cortada traz `[truncado: N … — dica]`.

**PHP com HTML misto.** O `code:skeleton` mascara os trechos HTML antes de parsear PHP
(`<?php … ?>`), preservando as linhas. Assim símbolos e SQL que vêm depois de `<script>`,
comentários HTML ou blocos de template não são mais perdidos.

## SQL embutido (`db:links`)

Cada ocorrência vira um vínculo com arquivo, linha, `table`, `operation`
(`read`/`write`), `statement_kind`, `confidence` (`parsed`/`heuristic`) e o `symbol` que
contém a linha (resolvido pelo esqueleto). Regras de resolução relevantes:

- **Schema qualificado.** Aceita literal (`schema_a.tb_config`) e interpolado pelo PHP
  (`{$this->db}.tb_ordens`, `$this->db.tb_itens`, `$base.tb_x`). Antes do parse o
  qualificador é trocado por um identificador sentinela e, depois, devolvido no vínculo
  como `schema` (nome literal) ou `schema_ref` (expressão PHP, ex. `$this->db`).
- **Propriedades de classe.** `private $tabela = 'tb_ordens';` resolve
  `{$this->tabela}`; prefixo também vale (`private $prefixo = 'tb_';` +
  `{$this->prefixo}log` → `tb_log`). Propriedade reatribuída em runtime
  (`$this->db = $_SESSION['db']`) fica ambígua e nada é inventado.
- **Concatenação.** Heredoc/nowdoc e concatenações com literal são analisadas; uma
  concatenação só de variáveis (`"{$a}.{$b}"`) não é SQL e não bloqueia a string que a
  contém.
- **`REPLACE`.** O sqlglot não modela `REPLACE` e cairia em `exp.Command` (com warning
  `unsupported syntax`), deixando o vínculo para a heurística. As formas `REPLACE INTO t
  ...`, `REPLACE t SET ...` e `REPLACE t (cols) VALUES ...` (inclusive
  `LOW_PRIORITY`/`DELAYED`) são normalizadas para `INSERT INTO` antes do parse: o alvo
  sai como `write` com `statement_kind: REPLACE` e `confidence: parsed`; `FROM`/`JOIN`/
  subselect saem como `read`. Instruções separadas por `;` no mesmo literal mantêm o
  tipo de cada uma.
- **Python.** A extração usa o AST: comentários, strings triplas, prefixos (`r`/`b`/`f`),
  concatenação implícita e f-strings são respeitados, então `from datetime import
  datetime` (ou um apóstrofo em `# don't`) não vira vínculo com tabela. Candidatos que
  só citam a palavra-chave (`update.php`, `Update the docs`) são descartados. O
  `code:skeleton` reutiliza essa extração para o campo `tables` (o `tab:` do `MAP.md`),
  em vez de varrer o texto bruto. Arquivos que não compilam caem no extrator textual
  com os comentários mascarados.
- **Esqueleto.** O `code:skeleton` usa a mesma regra: o `project.json` lista a tabela
  **sem** o qualificador.

O Markdown mostra o qualificador como ``[schema: `schema_a`]``. `db:links` precisa ser
reexecutado para preencher `schema`/`schema_ref` em mapas antigos.

**Múltiplos bancos.** Com `legacy.databases`, cada vínculo ganha `database` resolvido:
schema literal que casa com a configuração → chave lógica; SQL sem qualificador → banco
padrão; `schema_ref` dinâmico fica sem banco atribuído. PKs e FKs inferidas são
indexadas por `(banco, tabela)` e podem cruzar schemas qualificados; as visões vão para
`links/tables/<banco>/<tabela>.md` e o JSON mantém `database`/`ref_database`.

## Frescor do mapa

`code:skeleton` e `db:links` gravam `workspace/knowledge/manifest.json` com commit,
branch, dirty state, hash dos artefatos e das fontes. `knowledge:verify` compara o
manifesto com o estado atual:

```text
code:skeleton                          # atualiza o manifesto
run knowledge:verify                   # fresh | stale | dirty | unknown
run knowledge:verify --deep            # recalcula hash das fontes
run knowledge:verify --fail_on_dirty   # falha se o worktree estiver sujo
run knowledge:verify --json            # saída estruturada
```

- `fresh`: commit, fontes e artefatos batem.
- `stale`: commit/arquivo/artefato mudou; rode `code:skeleton` (e `db:links`).
- `dirty`: mesmo commit, worktree sujo; o mapa pode estar desatualizado.
- `unknown`: sem manifesto ou sem git.

`env:check` mostra o frescor e `ask` prefixa um aviso quando o mapa está `stale`/`dirty`.

## Store SQLite

Além do manifesto, `code:skeleton` e `db:links` alimentam
`workspace/knowledge/graph.sqlite` (`graph.path`):

| Tabela | Conteúdo |
|---|---|
| `files` / `symbols` / `imports` | arquivos, símbolos e imports do esqueleto |
| `tables` / `table_ops` | tabelas e operações SQL (banco, read/write, arquivo, linha, símbolo) |
| `fk_inferred` / `includes` | FKs inferidas (com `from_database`/`to_database`) e `include`/`require`/`import` |
| `index_cache` | hash + versão do parser por arquivo (reuso incremental) |

O schema v2 do store identifica tabela por `(database, name)`; um store v1 é migrado
automaticamente no `connect` (linhas antigas ficam com `database=''`; rode `db:links`
para popular os novos campos).

O store é consultável por `graphdb.impact_by_table`, `impact_by_symbol` e
`files_by_surface`; o `code:brief` usa essas consultas. `mapper config` mostra
`graph` e `graph_exists`.

## Brief ancorado (`code:brief`)

```text
code:brief --table tb_alugueis
code:brief --table financeiro.tb_titulos
code:brief --database financeiro --table tb_titulos
code:brief --path codigo-fonte/aluguel/devolver.php
code:brief --symbol salvar_veiculo
code:brief --dir cadastro --mode planning --budget 4000
code:brief --changed --json
```

O pacote (`mapper.brief.v1`) traz frescor, âncora resolvida, arquivos para ler
primeiro, impacto (tabelas/escritas/leituras/FKs), achados, omissões e o próximo comando.
O budget (padrão 6.000 tokens, teto 12.000) corta a lista e registra o que ficou de fora.

**Um item por arquivo.** "Ler primeiro" mostra cada arquivo uma única vez, com o trecho
de maior prioridade (escritas antes de leituras). As demais ocorrências ficam em `also`
e o render resume na própria linha, até `ALSO_MAX` (10) trechos; o excedente vira
`also_omitted`.

### Recall (`code:recall`)

```text
code:recall --query "onde o aluguel é devolvido?" --limit 5
code:brief --query "onde o aluguel é devolvido?"   # atalho para o recall + brief
```

O ranking é determinístico: identificador exato > prefixo > substring; segmento de
path > path completo; símbolo/tabela exato > parcial; empate por in-degree e tamanho.
A saída `mapper.recall.v1` traz `matched`, `candidates` (com `score`, `reason` e `next`)
e `best`. Mapa ausente devolve `hint` para rodar `code:skeleton`, nunca uma âncora
inventada. Âncora explícita no `code:brief` sempre vence `--query`.

### Callers e blast (`code:callers`, `code:blast`)

```text
code:callers --name salvar_veiculo --depth 2
code:blast --base origin/main --format markdown --depth 2
```

Não há arestas persistidas: `code:callers` usa o ripgrep e resolve o símbolo que contém
cada referência pelas faixas do `graph.sqlite`; o resultado declara
`confidence: heuristic`. `code:blast` roda `git diff -U0 <base>...HEAD`, cruza as faixas
com símbolos, chama `code:callers(in)` e soma tabelas/áreas afetadas. Fora de um
repositório git, o erro é limpo.

### Frescor por arquivo e refresh

```text
knowledge:verify --path codigo-fonte/aluguel/devolver.php
code:skeleton --check                 # CI: falha se o mapa divergiu
code:brief --path ... --refresh       # reindexa só o que mudou, opt-in
```

`code:brief` marca `[stale]` no span quando size/mtime do arquivo mudou desde o mapa.
O refresh é opt-in (`--refresh`, `refresh.mode=stat|hash`); `--no-refresh` e
`MAPPER_NO_REFRESH=1` desligam.

### Notas de decisão

Notas são arquivos `.md` em `notes.path` (padrão `<workspace>/notes`, fora de
`knowledge/`) com frontmatter simples:

```yaml
---
title: Manter retry em 4
touches: [codigo-fonte/aluguel/devolver.php, tb_alugueis, salvar_veiculo]
---
```

O `code:brief` faz scan linear e inclui até `brief.notes_max` notas cujo `touches` casa
com a âncora. `code:notes` lista e filtra por `--touches`. Não há escrita, tabela nova
nem FTS.

### Evals e viewer

```text
knowledge:evals                       # recall@5 + gold de blast
knowledge:evals --json --write        # grava em runs/evals/
graph:viz --export site/              # index.html offline (Contexto/Código/Outline)
```

`knowledge:evals` usa `evals.GOLD` (fixture) ou `evals.gold`/`evals.blast` na config e
falha em regressão de `recall@5` (`--fail-on-regression`). Métricas são opt-in
(`metrics.enabled=false`) e vão para `runs/metrics/` já redigidas.

## Auditoria de remoção

```text
run audit:removal --target tb_veiculos --yes
run audit:removal --target financeiro.tb_titulos --yes
run audit:removal --target tb_titulos --database financeiro --yes
run audit:verify --fail_on_leftovers
run audit:verify --ledger caminho/ledger.json --json
```

O ledger (`mapper.audit-ledger.v1`) cobre oito classes: `schema-object`,
`embedded-sql`, `include-entrypoint`, `php-reference`, `config-deploy`, `docs`,
`tests` e `unknown-hit`. `audit:removal` grava em `workspace/knowledge/audits/`
(`audit.ledgers_path`); `audit:verify` reexecuta as buscas e falha fechado com
`--fail_on_leftovers` enquanto houver referência ativa ou desconhecida.

## Integração com o OpenCode (MCP)

O MCP é **nativo do CLI** (`core/mcp/`), não do pack: expõe todos os comandos por
`automate_commands`, `automate_help` e `automate_execute`, com restrições
globais na seção `mcp`. O `mcp_server.py` na raiz é só a fachada. Para uma chamada de
mapeamento:

```jsonc
// automate_execute
{ "command": "/mapper run code:brief --table=tb_veiculos --json" }
```

O MCP adiciona `--no-clipboard` quando o subcomando aceita, então não sobrescreve a área
de transferência. Detalhes em `README.md` (seção MCP).

## Privacidade (`policy.redact`)

Antes de ir para o clipboard/stdout (`ask`, `context:pack` e saída do MCP), o mapper
mascara CPF/CNPJ (com dígitos verificadores), e-mail, telefone e segredos (`senha`,
`token`, `mysql_connect(..., 'senha')`, `.env`, chaves privadas). Em `db:query`, colunas
listadas em `policy.redact.columns` saem como `[MASCARADO]` (se não for possível
identificar a coluna, a consulta é negada). O resumo informa `[redact: cpf=2, …]`; o log
bruto só é guardado com `policy.redact.keep_raw_log: true`. A implementação canônica é
`core/security/redact.py`.

## Progresso das tarefas longas

`db:links`, `code:skeleton` e `install` publicam o andamento em tempo real:

- **TUI:** as linhas aparecem no painel de saída enquanto a tarefa roda;
- **CLI:** as linhas vão para o `stderr` quando ele é um terminal;
- **log:** sempre gravado em `<run_dir>/progress.log` (ou
  `workspace/install.log`/`workspace/prepare.log`).

`MAPPER_PROGRESS` controla o canal: `auto` (padrão), `log`, `stderr` ou `off`.
O `db:links` parseia cada SQL uma única vez (memoizado) e ignora bundles
`*.min.js`/`*.bundle.js`/`*.pack.js`. Para limitar o custo em arquivos gigantes, use
`--max_file_mb N`.

## Configuração

Gerada pelo `/mapper install` como a seção **`mapper`** do `automate.local.json`
(overlay local da config única; o `automate.json` versionado pode trazer defaults).
O template (`mapper.example.json`) usa caminhos relativos ao plugin; o instalador troca
os marcadores `{{PLUGIN_ROOT}}`, `{{WORKSPACE}}` e `{{PYTHON}}` pelos caminhos absolutos.
Precedência: `--config` → `MAPPER_CONFIG`/`HARNESS_CONFIG` → seção `mapper` (ou
`harness` legada) do `automate.json` → `workspace/mapper.yaml`/`harness.yaml` legado
(YAML é somente leitura).

### Escrita pontual (`config --set`/`--get`)

`--set` aceita **uma** atribuição por chamada (`chave=valor`) ou um objeto JSON com a
forma da seção; para vários campos de uma vez, use o objeto JSON. O caminho é sempre
relativo à seção `mapper` (`projects.<nome>.legacy.stack` para um projeto).

```text
auto-mate /mapper config --set legacy.repo_path=C:/projetos/locadora
auto-mate /mapper config --set '{"legacy":{"stack":"php-mysql"},"workspace":"C:/mapas"}'
auto-mate /mapper config --get legacy.repo_path --json
auto-mate /mapper config --project locadora --get legacy.stack --json
auto-mate /mapper config --set legacy.databases.financeiro.db_name=financeiro
auto-mate /mapper config --set legacy.databases.financeiro.schema_dump=C:/dumps/financeiro.sql
auto-mate /mapper config --get legacy.databases.financeiro.schema_dump --json
```

O valor passa por `json.loads` quando possível (`true`, `3`, `[".go"]` viram tipos;
`C:\x` continua string) e `workspace`/`legacy.repo_path`/`legacy.schema_dump` (inclusive
`legacy.databases.<nome>.schema_dump`) são gravados como caminhos absolutos. Sem `--config`, a escrita vai para o overlay
`automate.local.json`; com `--config <arquivo>.json`, o próprio arquivo é atualizado.
`--json` imprime JSON puro; sem ele, saem as linhas `config:`/`set:`/`key:`.

`legacy.repo_path` e o workspace do projeto entram **sempre** em `allowed_roots`
(independentemente de `policy.allowed_roots`), para que `install --repo/--workspace`
funcione sem editar a política.

Campos relevantes:

| Campo | Usado por | Observação |
|---|---|---|
| `legacy.stack` | `code:*`, `db:*` | Perfil de stack: `php-mysql` (padrão), `java-oracle`, `dotnet-sqlserver`, `ruby-postgres`, `node-postgres`, `custom` |
| `legacy.encoding` | leitura de fontes | `utf-8` (padrão); legado Windows: `cp1252`/`latin-1` |
| `legacy.extensions` | `code:skeleton`, `db:links` | Sobrepõe as extensões do perfil |
| `legacy.languages` | `code:skeleton`, `code:outline` | Extensão → linguagem do ast-grep (ex.: `".phtml": "php"`) |
| `legacy.db_dialect` | `db:snapshot`, `db:links` | Sobrepõe o dialeto do perfil |
| `legacy.databases` | `db:*`, `code:brief`, `ask` | Mapa `chave -> {db_name, db_container, schema_dump, db_dialect, schema, ...}`; herda o bloco `legacy` |
| `legacy.default_database` | `db:*` | Banco padrão quando há vários (fallback: `db_name`/primeiro) |
| `legacy.repo_path` | `code:*`, `db:links`, hooks | Repositório legado |
| `legacy.exclude` / `skeleton.exclude` | `code:skeleton`, `db:links` | Globs excluídos da varredura |
| `skeleton.max_symbols` / `recent_days` | `code:skeleton` | Símbolos por arquivo no SKELETON.md; janela de commits do ranking |
| `skeleton.map_split` / `map_part_chars` | `code:skeleton` | Mapa completo em `map/part-NNN.md` + índice |
| `graph.path` / `graph.parser_version` | `code:skeleton`, `db:links` | Store SQLite e versão do parser |
| `brief.default_budget` / `max_budget` / `max_paths` / `max_tables` | `code:brief` | Orçamento em tokens e caps do pacote |
| `brief.notes_max` / `notes.path` | `code:brief`, `code:notes` | Notas de decisão (fora de `knowledge/`) |
| `refresh.mode` | `code:brief`, `code:search` | `off` (padrão), `stat` ou `hash`; refresh opt-in |
| `metrics.enabled` | `code:brief`, `code:recall`, `code:blast` | Métricas opt-in em `runs/metrics/` |
| `evals.gold` / `evals.blast` | `knowledge:evals` | Gold próprio por projeto |
| `audit.ledgers_path` | `audit:removal` | Pasta dos ledgers |
| `output.ask_context` / `ask_budget` / `token_chars` | `ask` | Contextos padrão (`map,db`), orçamento e caracteres por token |
| `policy.redact.*` | `ask`, `context:pack`, MCP | `enabled`, `patterns`, `columns`, `secrets`, `apply_to`, `keep_raw_log` |
| `legacy.app_container` | `db:snapshot` (live) | Contêiner da aplicação |
| `legacy.db_container` | `db:snapshot` live, `db:query` | Contêiner MySQL (herdado pelas entradas de `databases`) |
| `legacy.db_name` | `db:snapshot`, `db:query` | Banco principal/consultado (entrada implícita no multi) |
| `legacy.schema_dump` | `db:snapshot` fallback | Estrutura sem dados do banco principal; cada banco pode ter o seu |
| `tools.rg` | `code:search`, `code:symbol` | Padrão: `rg` do PATH |
| `policy.allowed_roots` | leitura/escrita | Raízes extras; o repo e o workspace do projeto são sempre permitidos |

## Adicionar um projeto real

A fixture `exemplo-locadora` é só referência. Para usar o mapper com um projeto real,
aponte a configuração para ele. Durante a coleta, o mapper **não escreve** no
repositório legado.

```yaml
mapper_version: 1
workspace: C:/projetos/mapper-configs/meu-legado/workspace

legacy:
  stack: php-mysql
  encoding: utf-8
  repo_path: C:/projetos/meu-legado
  app_container: meu_php
  db_container: meu_mysql
  db_name: meu_banco
  db_user_env: MAPPER_DB_USER
  db_password_env: MAPPER_DB_PASSWORD
  schema_dump: C:/projetos/meu-legado/banco/dump-estrutura.sql

tools:
  python: <sys.executable>
  rg: rg

policy:
  allowed_roots:
    - C:/projetos/meu-legado
    - C:/projetos/mapper-configs/meu-legado/workspace
```

### Coleta e indexação

```powershell
python automate.py mapper run db:snapshot      # live ou fallback do dump
python automate.py mapper run code:skeleton    # mapa do código (segundos)
python automate.py mapper run db:links         # SQL embutido + FKs + includes
```

### Validação

```powershell
python automate.py mapper run env:check
python automate.py mapper run code:search --pattern "tb_clientes" --max_results 5
python automate.py mapper run db:schema --table tb_clientes
python automate.py mapper run code:symbol --name salvar_cliente --kind ref
```

Confira `workspace/knowledge/{skeleton,db,links}` e se `SKELETON.md` cita as tabelas e
os diretórios do seu projeto.

### Checklist

- [ ] `repo_path` existe e aponta para o projeto;
- [ ] `MAPPER_DB_USER`/`MAPPER_DB_PASSWORD` definidos (para `db:*` ao vivo);
- [ ] `schema_dump` contém só estrutura;
- [ ] `allowed_roots` inclui repo e workspace;
- [ ] `rg` no PATH (ou `tools.rg` configurado);
- [ ] `env:check`, `db:snapshot`, `code:skeleton` e `db:links` concluíram;
- [ ] `ask` com `--context skeleton,db` devolve conteúdo do projeto.

## Testes

```powershell
# de dentro de auto-mate
uv run python -m pytest tests/mapper -q
```

## Troubleshooting

| Sintoma | Causa provável | Ação |
|---|---|---|
| `Python 3.10+ (nao encontrado)` com Python instalado | `python` do `PATH` é o atalho da Store | `mapper install --python C:\caminho\python.exe` ou `MAPPER_PYTHON` |
| `code:search` retorna `ripgrep (rg) não encontrado` | `rg` fora do PATH | instale o ripgrep ou aponte `tools.rg` |
| `code:symbol` sem definições | esqueleto ausente/desatualizado | rode `mapper run code:skeleton` |
| `db:links` sem o campo `symbol` | esqueleto não gerado | rode `code:skeleton` antes de `db:links` |
| `docker exec ... container not found` | MySQL não está no ar | `/dev run --task fixture_setup` ou suba o banco do projeto |
| `db:snapshot` cai no modo dump | Docker/contêiner indisponível | configure `legacy.schema_dump` ou use `--source dump` |
