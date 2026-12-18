# Mapper → Mapper — enxugamento de escopo e promoção do MCP a núcleo

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: **concluído** (M0–M6)
Branch: `feat/mapper-split`
Substitui: parte de `docs/plano-mapper-pack.md` (F4/F5) no que toca ao escopo do pack
Baseline: `612 passed` (`python -m pytest tests -q`, 2026-11-29)

---

## 1. Objetivo

Reduzir o `/mapper` ao escopo de **mapeamento de código-fonte e banco de dados** de um
sistema legado e, depois da poda, renomeá-lo para **`/mapper`**.

Fora do pack (por decisão do usuário):

| # | Item | Destino |
|---|---|---|
| 1 | Servidor MCP | vira funcionalidade **nativa do Auto-Mate**, expondo **todos** os comandos, com restrições **globais** |
| 2 | `patch:apply` / `patch-apply` | `/dev git` (`git apply`) |
| 3 | `watch:clip` / `watch:downloads` | removido; plugin `watcher` genérico no futuro |
| 4 | `exec` (blocos) | removido; execução coberta por `/docker` e `/dev` (plugin separado só se houver necessidade real) |
| 5 | RAG (`rag:*`, `docs:import`, contexto `rag`/`docs` do `ask`) | removido; plugin `/rag` genérico e multi-fonte no futuro |

Critério de sucesso do enxugamento: o pack **só** contém capacidades que produzem,
consultam ou mantêm o mapa do código e do banco.

---

## 2. Diagnóstico do acoplamento atual

### 2.1 Inventário

| Área | Hoje | Acoplamento |
|---|---|---|
| Comando | `commands/packs/mapper/pack.py` | 1 pack, 24 subcomandos + `capability_subs()` (`run`, `exec`, `tasks`, `prompt`) |
| Catálogo | `mapper_core/catalog.py` | 41 tarefas registradas por 10 módulos (`mapper/tasks/*`, `mapper_*/tasks/*`) |
| Capacidades | `mapper_core/capabilities.py` | 7 metadados (`exec`, `patch`, `validate`, `state`, `watch`, `clean`, `cli`) usados em política, ownership e prompt |
| Execução | `mapper_core/engine.py` + `contract.py` | `run` serializa a tarefa em bloco YAML (`harness: 1`) e o engine reparseia — round-trip desnecessário |
| Política | `mapper_core/policy.py` | `DEFAULT_LLM_DENIED`, `llm_denied_tasks`, `deny_patterns`, confirmação de escrita: tudo acoplado a blocos do LLM |
| Redact | `mapper_core/redact.py` | usado por `exec`, `ask`, `context:pack` |
| MCP | `mcp_server.py` (raiz, 656 linhas) | 10 tools fixas do mapper; importa `mapper_core.bootstrap/catalog/packs`; `_command_for` sempre resolve `mapper` |
| Classificação | `mapper_cli/classify.py` | tabela de intents (`read/write/destructive/denied`) da CLI, hoje só para `cli:run` |
| Instalação | `install.ps1` + `ops.py` | clona `local-rag-system` (`-WithRag`), cria venv do RAG, exige Docker (salvo `-SkipDocker`), sobe fixture MySQL/PHP |
| Config | seção `mapper` (`automate.json`) + `workspace/harness.yaml` legado | `--config`/`HARNESS_CONFIG` com semântica própria; `AUTOMATE_CONFIG` do core é outra coisa |
| Fixture | `commands/complements/mapper/fixture/exemplo-locadora` + `start`/`stop` | ciclo `docker compose` dentro do pack de mapeamento |
| Testes | 70 arquivos em `tests/mapper/` | cobrem todas as capacidades, inclusive as que serão removidas |

### 2.2 Sintoma

O pack hoje responde por **quatro domínios** (mapeamento, execução, continuidade de
tarefa e integração semântica). Isso contamina:

- o catálogo e o prompt (`prompting.py`, `packs.py`, `capabilities.py`);
- a política (`llm_denied_tasks` por pack, `check_policy` por bloco);
- o MCP (tools fixas + `ALLOW_WRITE` binário);
- a instalação (RAG, Docker, fixture);
- o rename: não dá para renomear sem antes saber o que fica.

---

## 3. Escopo alvo

### 3.1 Fica (mapeamento)

| Tarefa | Papel |
|---|---|
| `code:skeleton` | esqueleto/MAPA por diretório (`index`, `map`, `dir`, `part`) |
| `code:search` / `code:read` / `code:outline` / `code:symbol` | navegação JIT |
| `code:brief` | pacote de contexto ancorado (path/tabela/símbolo/dir) |
| `db:snapshot` / `db:schema` / `db:query` / `db:links` | banco e SQL embutido |
| `graph:stats` | contagens do store SQLite |
| `knowledge:verify` | frescor mapa/vínculos |
| `audit:removal` / `audit:verify` | completude de remoção/migração (usa o grafo) |
| `context:pack` | empacotamento de arquivos por orçamento |
| `env:check` | diagnóstico reescrito (sem RAG/Docker obrigatório) |
| `prompt` | catálogo vivo para o LLM |

Subcomandos: `run`, `tasks`, `prompt`, `ask` (contextos `map,brief,skeleton,db,code`),
`install`, `prepare`, `config`, `hooks` e, se aprovado, `clean-map`.

Total: **17 tarefas** (eram 41).

### 3.2 Sai (com destino)

| Peça | Tarefas/arquivos | Destino |
|---|---|---|
| Execução | `mapper_exec/` (`shell:run`, `py:run`, `docker:exec`, `logs:tail`, `git:run`) | `/docker` (exec/logs), `/dev run`, `/dev git`; plugin novo só se houver lacuna real |
| Patch | `mapper_patch/` (`patch:apply`, `patching.py`) | `/dev git --command "git apply ..."` |
| Watch | `mapper_watch/` (`watch:clip`, `watch:downloads`, `watch.py`) | plugin `watcher` genérico futuro |
| Estado | `mapper_state/` (`state:save/load/list`, `state_contract.py`) | plugin `/state` futuro (continuidade de tarefa não é mapeamento) |
| CLI | `mapper_cli/` (`cli:run`, `cli:list`, `classify.py`) | MCP nativo (execução genérica) e TUI; classificação é promovida ao core |
| Validação | `mapper_validate/` (`test:run`, `verify`, `lint`) | `/dev run` (runfile) |
| Limpeza | `mapper_clean/` (`clean:artifacts`, `clean:runs`) | `/dev`/plugin `clean` futuro; no mapper só limpeza de artefatos do mapa, se aprovado |
| RAG | `mapper/tasks/rag.py`, `rag_serve.py`, `docs:import`, `vendor/`, `-WithRag` | plugin `/rag` genérico (seção 7) |
| Blocos | `contract.py`, `exec`, `state_contract.py`, `policy.check_policy`, `DEFAULT_LLM_DENIED` | removido com o `exec`; sobra só o envelope `automate-result` do core (`/help`) |
| Capacidades | `capabilities.py`, `--capability`, `plugins.*.enabled` | removido (um pack, sem sub-capacidades) |

> Observação: `core/result_block.py` **fica**. O envelope de resultado do `/help` é core e
> não depende do mapper.

---

## 4. Lista inicial + itens complementares propostos

### 4.1 Lista do usuário (mantida)

1. MCP nativo (todos os comandos; restrições globais).
2. `patch-apply` fora do escopo.
3. `watch-clip` / `watch-downloads` fora.
4. `exec` fora.
5. RAG fora (com desenho de plugin genérico).

### 4.2 Complementares (para consolidar)

| # | Item | Por quê | Recomendação |
|---|---|---|---|
| C1 | `file:read` é duplicata de `code:read` | mesmo contrato, dois nomes no catálogo | remover `file:read` |
| C2 | `ask` e `context:pack` se sobrepõem | ambos montam contexto por orçamento | manter `ask` restrito a `map,brief,skeleton,db,code`; manter `context:pack` como primitivo |
| C3 | Política e redact são do mapper | o MCP nativo precisa dos dois, sem depender do pack | promover para `core/security/` (redact) e `core/mcp/policy.py` (intents/deny) |
| C4 | `run` faz round-trip YAML | `commands.run_task` serializa e `engine` reparseia | `run` chama `catalog.dispatch(spec.handler)` direto; apaga `contract.py` |
| C5 | `runs`/histórico | é observabilidade do engine, não mapeamento | remover do mapper; MCP nativo registra chamadas próprias (C10) |
| C6 | PyYAML no `requirements-mapper.txt` | só serve a blocos, estado e config YAML legado | depois de C4 + remoção de estado + config JSON: remover a dependência |
| C7 | `start`/`stop` e fixture no pack | ciclo Docker não é mapeamento | mover para `/docker env` (compose da fixture em `docker.environments`) + task de runfile para o `setup.ps1`; `prepare` fica só com `db:snapshot → code:skeleton → db:links` |
| C8 | `hooks` (post-commit/post-merge) | mantém o mapa fresco — é mapeamento | fica no mapper; opcionalmente `/dev hooks` genérico no futuro |
| C9 | Credenciais `db:*` | `HARNESS_DB_USER/PASSWORD` e `legacy.db_*` | manter no mapper; documentar; não globalizar (é específico do alvo) |
| C10 | Observabilidade e ergonomia do MCP | execução genérica precisa de rastro e atalhos | log JSONL opcional (`mcp.log`) e `mcp.shortcuts` declarativos (`brief → /mapper run code:brief`) |
| C11 | Recursos MCP | o LLM pode ler o mapa/schema sem rodar tarefa | opcional: `resources` `mapper://map`, `mapper://schema`, `mapper://brief?path=` |
| C12 | `graph:export` | debug pontual | remover; `graph:stats --json` cobre inspeção |
| C13 | `docs:import` + contexto `docs` do `ask` | sem RAG vira cópia de arquivos sem uso | mover para `/rag import` |
| C14 | Pasta de testes | `tests/mapper/` deixa de refletir o escopo | renomear para `tests/mapper/` na fase final |
| C15 | `mapper.example.yaml` | template YAML num projeto que já usa JSON | converter para `mapper.example.json` |
| C16 | README/AGENTS | hoje descrevem 41 tarefas e 7 capacidades | atualizar junto de cada fase (não no fim) |

---

## 5. Desenho: MCP nativo (item 1)

### 5.1 Estrutura

```text
core/mcp/
  __init__.py
  server.py      # JSON-RPC/MCP stdio (sem dependências externas)
  catalog.py     # registry -> comandos, subcomandos, options/actions
  policy.py      # intents e restrições globais (ex-mapper_cli/classify.py)
  runner.py      # executa a linha via build_executor() ou subprocesso
  __main__.py

mcp_server.py    # shim de 5 linhas: from core.mcp.server import serve; serve()
```

`mcp_server.py` permanece na raiz para não quebrar a config do OpenCode; passa a ser
apenas fachada. O servidor **não importa** `mapper`/`mapper` no boot.

### 5.2 Ferramentas expostas

| Tool | Contrato |
|---|---|
| `automate_commands` | lista todos os packs, subcomandos, ações, opções e intent efetivo (do registry) |
| `automate_help` | detalhe de um comando/subcomando (`usage` + descrição) |
| `automate_execute` | executa uma linha (`/docker env list`) ou forma estruturada (`{command, args, params, yes, timeout, dry_run}`) |
| `automate_resources` (opcional) | recursos de leitura (C11) |

As 10 tools atuais (`tasks`, `run`, `exec`, `ask`, `plugins`, `brief`, `verify`,
`impact`, `audit_removal`, `audit_verify`) **deixam de existir**. Atalhos equivalentes
podem ser recriados por configuração (`mcp.shortcuts`), sem código.

### 5.3 Restrições globais

Seção nova no `automate.json` (com overlay em `automate.local.json`):

```json
"mcp": {
  "enabled": true,
  "allow_write": false,
  "allow_destructive": false,
  "timeout": 900,
  "max_chars": 60000,
  "cwd": ".",
  "default_intent": "write",
  "commands": {
    "/help": "read",
    "/docker": {"default": "write", "read_when": ["env list", "logs"]},
    "/dev": {"default": "write", "read_when": ["run list"], "denied_when": ["run watch"]},
    "/mapper": {"default": "write", "read_when": ["run code:search", "run code:read", "tasks", "config"]}
  },
  "deny_patterns": ["(?i)\\brm\\s+-rf\\s+/"],
  "allowed_roots": ["."],
  "redact": {"enabled": true, "patterns": ["cpf", "cnpj", "email", "telefone"]},
  "shortcuts": {},
  "log": ""
}
```

Regras:

1. classificação por comando/subcomando **primeiro** a regra fixa, depois `mcp.commands`,
   depois tabela embutida (comandos versionados), depois `default_intent`;
2. comando desconhecido **nunca** é `read`;
3. `write` só executa com `allow_write`; `destructive` exige `allow_destructive`;
4. `denied` e blocos fixos (`/docker shell`, `/dev run --watch`, `/llm`) não são
   liberáveis por configuração de pack — só por `mcp.commands` global;
5. `--yes` só é injetado quando a política já autorizou;
6. `allowed_roots` restringe `cwd`/paths;
7. saída passa pelo redact antes de voltar;
8. variáveis de ambiente continuam como override (`AUTOMATE_ALLOW_WRITE`,
   `AUTOMATE_ALLOW_DESTRUCTIVE`, `AUTOMATE_TIMEOUT`, `AUTOMATE_MAX_CHARS`).

### 5.4 Execução

Duas opções, decisão D9:

- **A (recomendada):** subprocesso `python automate.py <cmd> ... --no-clipboard`,
  como hoje — isola crash e mantém o contrato do CLI. O catálogo é lido in-process
  (stdlib) e a política é aplicada antes do subprocesso.
- **B:** in-process com `build_executor()` — mais rápido, mas estado global e
  stdout/stderr precisam de captura extra.

### 5.5 Migração

- `AUTOMATE_CONFIG` deixa de ser injetado como `--config` de mapper; vira apenas
  caminho da config global (semântica do core).
- `AUTOMATE_MCP_DEBUG` continua.
- `--selftest` continua (agora imprime o catálogo genérico).
- Sem aliases para os nomes antigos de tools (regra do projeto); README e
  `AGENTS.md` atualizados na mesma fase.

---

## 6. Desenho: `/rag` genérico (item 5)

### 6.1 Estrutura

```text
commands/packs/rag/          # pack /rag
commands/complements/rag_core/
  sources.py                 # leitura da seção rag.sources
  client.py                  # HTTP para o local-rag-system (ou outro backend)
  ingest.py                  # docs/tickets/schema -> workspace/staging
  tasks/                     # rag:list, rag:sync, rag:search, rag:serve, rag:import
```

### 6.2 Configuração multi-fonte

```json
"rag": {
  "default": "docs",
  "sources": {
    "docs":   {"purpose": "manuais e tickets", "api": "http://127.0.0.1:8001", "path": "...", "python": "..."},
    "code":   {"purpose": "semântica de código",  "api": "http://127.0.0.1:8002", "path": "...", "python": "..."},
    "legacy": {"purpose": "wiki antiga",          "api": "http://127.0.0.1:8003", "path": "...", "python": "..."}
  }
}
```

Cada fonte tem `purpose` (documentação), `api` (endpoint), `path`/`python`
(quando o próprio pack sobe o backend) e `doc_types`.

### 6.3 Contrato

```text
/rag list
/rag import --source docs --path <dir> [--kind manuals|tickets]
/rag sync   [--source docs] [--full]
/rag search --query "..." [--source docs] [--top-k 5]
/rag serve  start|stop|status [--source docs]
/rag ask    --question "..." [--source docs] [--context map,db]
```

- O `local-rag-system` continua sendo o backend padrão; o pack é o **cliente**.
- Várias RAGs = várias fontes, cada uma com seu endpoint e propósito.
- `mapper ask` só consulta RAG se o pack `/rag` estiver registrado e a fonte for pedida
  explicitamente (`--context rag:docs`); sem import direto (interface por registry).
- `docs:import` vira `rag import`; `docs` sai do `ask` do mapper.
- `install.ps1` do mapper perde `-WithRag`, o clone de `vendor/` e o venv do RAG.
- Requisitos do RAG saem de `requirements-mapper.txt` e passam a
  `requirements-rag.txt`.

---

## 7. Desenho: rename `/mapper` → `/mapper`

Executado **depois** da poda (senão renomeia arquivos que serão apagados).

| Item | De | Para |
|---|---|---|
| Pack | `commands/packs/mapper/` | `commands/packs/mapper/` |
| Biblioteca | `commands/complements/mapper/` | `commands/complements/mapper/` |
| Infra | `commands/complements/mapper_core/` | `commands/complements/mapper_core/` |
| Comando | `/mapper` | `/mapper` |
| Config | seção `mapper` | seção `mapper` |
| Env | `MAPPER_*` | `MAPPER_*` |
| Workspace | `mapper/workspace/` | `mapper/workspace/` |
| Testes | `tests/mapper/` | `tests/mapper/` |
| Requirements | `requirements-mapper.txt` | `requirements-mapper.txt` |
| Template | `mapper.example.yaml` | `mapper.example.json` |

Regras de compatibilidade (sem alias de comando, conforme `AGENTS.md`):

- leitura aceita `mapper` como fallback da seção de config por **uma** versão, com aviso;
- `MAPPER_*` continua lido como fallback de `MAPPER_*`;
- `install` migra `workspace/harness.yaml` para a seção `mapper` (ou apenas avisa);
- o workspace em disco **não** é movido automaticamente (contém artefatos e runs);
  `mapper config` informa o caminho legado e o novo.

---

## 8. Fases

### M0 — Plano (este documento)
- [x] Diagnóstico, escopo, desenhos e itens complementares.
- [x] Consolidação das decisões abertas (seção 11).
- Critério: nenhuma alteração de código.

### M1 — MCP nativo
- [x] `core/mcp/{server,catalog,policy,runner}.py`; `mcp_server.py` como shim.
- [x] Promover `mapper_cli/classify.py` para `core/mcp/policy.py` (tabela global).
- [x] Seção `mcp` no `automate.json` + `automate.local.json`.
- [x] Tools genéricas (`commands`, `help`, `execute`, opcional `resources`).
- [x] Atualizar `tests/test_mcp_server.py`, `README.md`, `AGENTS.md`.
- Critério: servidor lista e executa todos os packs; escrita bloqueada por padrão;
  nenhum import de mapper no boot.

### M2 — Poda de escopo no pack
- [x] Remover `patch-apply`/`patch:apply`, `watch-*`, `exec` e suas capacidades.
- [x] Remover `shell:run`, `py:run`, `docker:exec`, `logs:tail`, `git:run`,
      `cli:run`, `cli:list`, `test:run`, `verify`, `lint`, `state:*`, `clean:*`.
- [x] Remover RAG (`rag:*`, `docs:import`), contextos `rag`/`docs` do `ask` e
      `vendor/` do instalador.
- [x] Ajustar `pack.py`, catálogo, `prompting.py`, `packs.py`, `config` e testes.
- Critério: `/mapper tasks` = 17; nenhuma tarefa fora do escopo; baseline de testes
  verde com os testes removidos.

### M3 — Enxugamento interno
- [x] `run` → `catalog.dispatch` direto; apagar `contract.py` e a política de blocos.
- [x] Mover `redact` para `core/security/`; mover confirmação/negação para o MCP.
- [x] Simplificar `MapperPackManifest` (sem `DEFAULT_LLM_DENIED`, `PROMPT_EXTRA`,
      `capabilities`); `TASKS` como constante do pack.
- [x] `env:check` sem RAG e com Docker opcional.
- [x] `prepare` = `db:snapshot → code:skeleton → db:links`.
- [x] Remover `runs`/histórico do pack.
- [x] Remover PyYAML do runtime (leitura legada vira erro orientado a `mapper install`; testes usam `requirements-dev.txt`).
- Critério: imports sem `yaml` no caminho de execução (se C6 aprovado); testes verdes.

### M4 — Ciclo de vida e fixture
- [x] Remover `start`/`stop` do pack; mover compose da fixture para
      `docker.environments` e `setup.ps1` para a task `fixture_setup` do runfile.
- [x] `install` sem Docker/RAG obrigatórios; `prepare` sem subir fixture.
- [x] `mapper install --check-only` funciona em host sem Docker.
- Critério: `env:check` e `prepare` funcionam com banco via dump e com banco ao vivo.

### M5 — Rename
- [x] Renomear pastas/módulos/comando/config/env conforme seção 7.
- [x] Migração de config e avisos de legado.
- [x] `tests/mapper/`, `requirements-mapper.txt`, `mapper.example.json`.
- Critério: `/help` mostra `/mapper`; `grep -ri harness` só encontra histórico/docs.

### M6 — Documentação e guardas
- [x] `AGENTS.md`, `README.md`, `commands/complements/mapper/README.md`.
- [x] `tests/mapper/test_scope.py`: catálogo fechado, sem imports proibidos.
- [x] `tests/test_mcp_policy.py`: classificação global.
- [x] Smoke: `/mapper --help`, `/mapper tasks`, MCP `commands`/`execute`.
- Critério: `pytest tests -q` verde; MCP selftest OK.

---

## 9. Matriz de destino (resumo)

| Peça atual | Ação | Fase |
|---|---|---|
| `mcp_server.py` | vira shim + `core/mcp/` | M1 |
| `mapper_cli/classify.py` | promovido a `core/mcp/policy.py` | M1 |
| `mapper_exec/`, `mapper_patch/`, `mapper_watch/`, `mapper_state/`, `mapper_validate/`, `mapper_cli/`, `mapper_clean/` | removidos | M2 |
| `mapper/tasks/rag.py`, `rag_serve.py`, `docs.py` | removidos; viram `/rag` | M2/M7 |
| `mapper_core/contract.py`, `policy.py` (blocos) | removidos | M3 |
| `mapper_core/redact.py` | `core/security/redact.py` | M3 |
| `mapper_core/engine.py` (parte de bloco) | simplificado | M3 |
| `mapper_core/runs.py` | removido do pack (C5) | M3 |
| `fixture/` + `start`/`stop` | `/docker` + runfile | M4 |
| pastas `mapper*` | `mapper*` | M5 |
| `/rag` | pack novo | M7 (`docs/plano-rag.md`) |

---

## 10. Riscos

| Risco | Mitigação |
|---|---|
| Perder o fluxo de blocos `automate` usado pelo chat | MCP nativo executa comandos diretamente; `exec` sai por decisão — validar com o usuário antes da M2 |
| `ask` perder contexto útil sem RAG/docs | manter `ask` com `map,brief,skeleton,db,code`; `rag:docs` opcional via plugin |
| Rename quebrar imports e automações | rename só na M5, com `git mv`, `grep` de verificação e testes de layout |
| Config legada (`workspace/harness.yaml`) | fallback de leitura + aviso; migração no `install` |
| `.venv`/`vendor` com caminhos absolutos no rename | recriar venv no `install`; `vendor` só existia para RAG (removido) |
| Perda de histórico de runs | exportar/arquivar `workspace/runs` antes da M3, se desejado |
| MCP genérico executar escrita por engano | default `write`, `allow_write=false`, regra fixa para comandos interativos, auditoria em log |

---

## 11. Decisões consolidadas

| # | Decisão | Escolha |
|---|---|---|
| D1 | `ask` fica no mapper? | **Sim**, contextos `map,brief,skeleton,db,code` |
| D2 | `file:read` fica? | **Não** (duplicata de `code:read`) |
| D3 | `audit:*` fica? | **Sim** (impacto/completude usa o grafo) |
| D4 | `graph:export` fica? | **Não**; `graph:stats --json` basta |
| D5 | `start`/`stop` ficam? | **Não**; ciclo vai para `/docker` + runfile |
| D6 | `clean:*` fica? | **Não**; remover de vez |
| D7 | Criar `/rag` agora? | **Depois** da M6, em plano próprio (`docs/plano-rag.md`, concluído) |
| D8 | Rename de pastas completo? | **Sim**, na M5 |
| D9 | Execução do MCP | **Subprocesso** (A) |
| D10 | `mcp.shortcuts` | **Sim**, declarativo |
| D11 | Recursos MCP (C11) | **Não** nesta rodada |
| D12 | PyYAML sai? | **Sim**; só testes de config legada usam (dev) |
| D13 | Log de chamadas MCP | **Sim**, opcional via `mcp.log` |
| D14 | Tasks `code:*`/`db:*` | **Manter** (genéricos e reutilizáveis) |

---

## 12. Aceitação final

- [x] `/mapper` só contém tarefas de mapeamento (lista fechada em `test_scope`).
- [x] Nenhum import de `harness_exec/patch/watch/state/cli/validate/clean` no pack.
- [x] Nenhuma referência a RAG no código, config ou instalador do pack, exceto o
      contexto opcional `rag:<fonte>` do `ask` (seção 6.3), resolvido pelo registry.
- [x] MCP nativo lista **todos** os comandos do registry e executa conforme a seção
      `mcp` global; escrita bloqueada por padrão.
- [x] `pytest tests -q` verde (444 testes).
- [x] `/mapper tasks` e `/mapper prompt` sem tarefas fora do escopo.
- [x] `install --check-only` em host sem Docker.
- [x] README/AGENTS sem menção a exec/patch/watch/RAG no pack (só histórico/legado).
