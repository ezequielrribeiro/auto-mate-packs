# Mapper → evolução do `/mapper` (referência: Trail-Code)

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: **implementado (F0–F6)**
Branch: `main` (implementação desenvolvida a partir de `dev@063766d`)
Baseline: `dev@77cd3c5` (análise feita com o mapa em `main@524f5d7`)
Referência: comparação `/mapper` × Trail-Code (`trailhq/Trail-Code`, antigo `nanonets/graft`)
Escopo: plano de melhorias + implementação e testes

---

## 1. Objetivo

Evoluir o pack `/mapper` para fechar os principais gaps identificados na comparação com o
Trail-Code, **sem perder** o que hoje é diferencial do mapper:

- mapeamento de **banco/SQL** (tabelas, operações, FKs, SQL embutido em PHP);
- foco em **legado** (`php-mysql`, `java-oracle`, `dotnet-sqlserver`, `ruby-postgres`,
  `node-postgres`, `custom`);
- **auditoria de remoção** fail-closed;
- **redaction** (LGPD/segredos);
- **determinismo** (sem embeddings no código, sem LLM no caminho principal).

O alvo não é “virar o Trail-Code”. É incorporar os quatro pilares que ele tem e o mapper
não tem — **recall em linguagem natural, grafo de chamadas/blast radius, frescor
automático e memória de decisões** — mantendo o domínio de banco e a governança.

---

## 2. Princípios

1. **Determinismo primeiro.** Nenhuma fase depende de modelo/embedding. LLM só como
   opt-in explícito (via `/llm`, `/rag` ou `--deep`), nunca no caminho de leitura.
2. **Aditivo, não destrutivo.** O mapa atual (`code:skeleton` + `db:links` + `graph.sqlite`)
   continua sendo a base; as novidades são novas tabelas/tarefas/comandos.
3. **Contrato estável.** Toda tarefa segue `TaskSpec` + `TaskResult`; todo comando segue
   `SubCommand`/`Args`; MCP usa `mcp.shortcuts` (config), não código ad-hoc.
4. **Escopo do pack.** Continua sendo mapeamento (código + banco + contexto). Execução,
   patch, RAG e watcher seguem fora (`/docker`, `/dev`, `/dev git`, `/rag`, `/watcher`).
5. **Policy-aware.** Novas tarefas declaram `intent` (`read`/`write`); escrita exige
   `allow_write` e confirmação; redaction aplicada antes de stdout/clipboard/MCP.
6. **Medir antes de otimizar.** Fase 0 cria baseline e métricas para provar ganho.

---

## 3. Diagnóstico (gaps frente ao Trail-Code)

| Gap | Hoje no `/mapper` | No Trail-Code |
|---|---|---|
| NL → código | `code:brief` exige âncora explícita (`path/table/symbol/dir/changed`) | `trail ask` resolve a tarefa em nós rankeados |
| Chamadas transitivas | `code:symbol` acha def/ref; `graph.sqlite` **não tem arestas de chamada** | `callers -d N` + LSP opcional |
| Blast radius de diff | impacto só por âncora (`impact_by_table`/`impact_by_symbol`) | `trail blast --base origin/main` |
| Frescor | `knowledge:verify` detecta `stale`, mas exige `code:skeleton` manual | re-stat + rebuild por query (working tree) |
| Memória de decisões | inexistente | `learnings` em `.trail/` + `trail check` |
| Busca agrupada | `code:search` é ripgrep cru | `trail grep` agrupado por símbolo + coupling |
| Orientação | `level=map` lista arquivos | `trail map` com hubs/hotspots por in-degree |
| Integração | MCP sob demanda | hooks + statusline + injeção por prompt |
| Visualização | `MAP.md` | `trail viz` (context/code/outline) |
| Benchmark | 5 evals-ouro (`evals.py`) | SWE-bench + custo/tokens |

Base de código consultada (via MCP `automate_map_*`):

- `packs/mapper/src/automate_pack_mapper/graphdb.py:15-89` — DDL atual (sem call edges);
- `graphdb.py:295-327` — `impact_by_table`, `impact_by_symbol`, `files_by_surface`;
- `briefing.py:14-76` — settings do brief, `_anchor`, frescor;
- `tasks/brief.py:12-67` — contrato do `code:brief`;
- `tasks/jit.py:572-614` — registro de `code:search/read/outline/symbol`;
- `tasks/jit.py:481-528` — `code:symbol` já resolve referências via ripgrep;
- `manifest.py:78-94` — `inputs_from_index` já tem hash/size/mtime por arquivo;
- `evals.py:115-183` — `recall_at_5`, baseline e gravação em `runs/evals/`;
- `astsym.py:1-100` — extração de símbolos (ast-grep + fallback regex);
- `evals.py:10-54` — 5 casos-ouro;
- `pack.py:16-57` — `TASKS` e `LOAD_TASKS`;
- `docs/plano-integracao-portable-mcp-mapper.md:509-585` — atalhos `mcp.shortcuts`.

---

## 4. Não-objetivos

- Vetorizar código-fonte ou trocar a navegação JIT por embeddings.
- Criar servidor/daemon obrigatório; o frescor é local e o refresh é opt-in (F3b).
- Substituir `/rag` (docs) ou `/llm` (geração) — apenas **consumir** quando o usuário pedir.
- Reescrever o parser em tree-sitter (pode ser avaliado depois para linguagens específicas).
- Time server / workspace compartilhado (o Trail-Code tem como “soon”; aqui fica fora).
- Construir um subsistema de learnings na v1 (schema/FTS/lifecycle/`code:check`);
  a F4 é convenção mínima, opcional e sem escrita.
- Persistir grafo de chamadas ou análise AST cross-file na v1; a F2 é sob demanda.
- Auto-refresh implícito em toda query; o refresh é opt-in (F3b).
- Auto-update/telemetria.

---

## 5. Arquitetura alvo

```text
                       ┌─────────────────────────────────────────────┐
  pergunta NL ───────► │ code:recall  (novo)  NL → âncora            │
                       └───────────────┬─────────────────────────────┘
                                       ▼
  âncora ─────────────► code:brief  ───────────────────────────────┐
                       │  frescor (manifest + files.hash/mtime)     │
                       │  impacto (table_ops / symbols + refs)      │
                       │  notas Markdown (scan no brief)  (novo)    │
                       └─────────────────────────────────────────────┘
                                       ▲
  código ─────────────► code:skeleton / db:links ──► graph.sqlite
                       │  files, symbols, imports, tables,         │
                       │  table_ops, fk_inferred, includes,        │
                       │  index_cache                              │
                       │  (chamadas calculadas sob demanda)         │
                       │  (notas Markdown ficam fora do graph)      │
                       └─────────────────────────────────────────────┘
                                       ▲
  diff git ───────────► code:blast / code:callers (novos)
```

O mapa continua em `workspace/knowledge/` (gitignored), com `graph.path` configurável;
notas ficam em `notes.path` (fora de `knowledge/`).

---

## 6. Fases

### F0 — Baseline e evals (reuso)

**Problema.** Já existe avaliação (`evals.py` com `recall_at_5`, `first_correct_at_1` e
baseline; `scripts/eval_brief.py` já executa), mas o gold cobre só 5 âncoras de tabela e
não há gold de diff para blast.

**Proposta.**
- **Reutilizar `evals.py`** (`evaluate`/`run`/`describe`), sem framework novo.
- Ampliar `evals.GOLD` para ≥ 20 casos, cobrindo `table`, `symbol`, `path`, `dir` e
  `changed`.
- Criar um **gold de blast separado** (poucos casos): base commit + arquivos-irmãos
  esperados. Não misturar no `GOLD` existente.
- Expor como tarefa `knowledge:evals` (`read`), chamando `evals.run`/`describe` — sem
  subcomando novo em `pack.py`.
- Métricas **opt-in** (`metrics.enabled=false` por padrão): só para
  `code:brief`/`code:recall`/`code:blast`, em `runs/metrics/`, passando por `redact`.
- Alinhar a métrica a `recall@5` (já medida), não `recall@3`.

**Arquivos.** `evals.py` (GOLD + gold de blast), novo `tasks/evals.py`,
`core/config.py` (`metrics.enabled`), `tests/mapper/test_evals.py`.

**Aceite.**
- `knowledge:evals` roda em CI e falha se `recall@5` cair abaixo do baseline.
- O gold de blast tem base + arquivos esperados e roda no mesmo comando.
- Métricas são opt-in e não vazam PII.
- Baseline registrado (números no plano).

**Riscos.** Custo de montar gold de projeto real; mitigar começando pela fixture e
depois um repositório legado pequeno.

---

### F1 — `code:recall`: NL → âncora

**Problema.** O agente precisa saber onde olhar para pedir `code:brief`. O Trail-Code
resolve isso com `trail ask`.

**Proposta.**
- Nova tarefa `code:recall` (`intent=read`), `required=["query"]`,
  `optional=["limit","path","json","min_score"]`. **Sem `scope`**: `code:search` hoje só
  aceita `scope=repo` (`jit.py:188-194`); para restringir, usar `path`, que já existe.
- Ranking determinístico e transparente (sem embedding, sem stemming/stopwords):
  1. identificador exato > prefixo > substring (`symbols.name`);
  2. segmento de path > path completo (`files.path`);
  3. símbolo/tabela exato > parcial (`table_ops.table_name`, `tables.name`);
  4. desempate por in-degree (F2) ou tamanho do arquivo.
- Saída `mapper.recall.v1`: `matched` (bool), `candidates[]`
  (`anchor`, `score`, `reason`, `next`) e `best`; se o mapa não existir, `hint` com
  “rode `code:skeleton`” (mapa ausente ≠ sem match).
- `code:brief` ganha `--query` como conveniência: resolve via `code:recall` e segue para
  o brief; âncora explícita sempre vence.
- `/rag` só como opt-in (`--rag <fonte>`), nunca no caminho padrão.

**Contrato CLI/MCP.**
```text
/mapper run code:recall --query "onde o aluguel é devolvido?" [--limit 5] [--path ...] [--json]
```
Atalho MCP `map_recall` em `mcp.shortcuts` (config, sem código novo).

**Arquivos.** Novo `tasks/recall.py`; `pack.py` (`TASKS` + `_load_tasks`);
`briefing.py` (`--query` → `_anchor`); `docs/plano-integracao-portable-mcp-mapper.md`;
`README.md`/`AGENTS.md`; `tests/mapper/test_recall.py`.

**Aceite.**
- Em ≥ 80% dos casos-ouro, a âncora correta aparece no top-5 (alinhado ao `evals`).
- Quando não há match, devolve `matched=false` (nunca âncora inventada).
- Mapa ausente devolve hint explícito, não `miss`.
- `code:brief --query` encadeia sem regressão nos testes atuais.

**Riscos.** Falsos positivos por nomes genéricos (`get`, `save`); mitigar com
`min_score`, penalização de identificadores muito curtos e `reason` visível.

---

### F2 — `code:callers` e `code:blast` (sob demanda)

**Problema.** `graph.sqlite` tem `symbols`/`imports`/`includes`, mas **não tem arestas de
chamada**; não há blast radius transitivo nem impacto por diff.

**Proposta.**
- **Sem `call_edges` persistido na v1.** Sem DDL novo, sem migração, sem scan global,
  sem AST cross-file.
- `code:callers` (`read`), `required=["name"]`, `optional=["depth","max_symbols","json"]`:
  - usa `_reference_hits` (ripgrep), que `code:symbol` já usa (`jit.py:481-528`);
  - mapeia cada hit para o símbolo que o contém via `symbols.line_start/line_end`;
  - `depth` = BFS com limite de `max_symbols`; **somente `in`** (quem referencia X);
  - `--direction out` (o que X chama) exige analisar o corpo → fica para F2b.
- `code:blast` (`read`), `optional=["base","format","depth","json"]`:
  - `git diff -U0 <base>...HEAD` → faixas de linha → símbolos que intersectam
    (`symbols`) → `code:callers(in, depth)` → `table_ops` dos arquivos → áreas;
  - `--format markdown` para PR; fora de git, erro limpo.
- Não popular edges no `db:links` (SQL ≠ chamadas). Persistir edges/AST/`out`, se
  necessário, vira F2b.

**Contrato CLI.**
```text
/mapper run code:callers --name salvar_veiculo --depth 2
/mapper run code:blast --base origin/main --format markdown --depth 2
```

**Arquivos.** `tasks/jit.py` (`code:callers`), novo `tasks/blast.py`, `graphdb.py`
(helper de símbolo por faixa, sem DDL), `pack.py`, `tests/mapper/test_callers.py`,
`test_blast.py`.

**Aceite.**
- Em um diff de gold, `code:blast` lista ≥ 80% dos arquivos-irmãos que o PR real tocou.
- `code:callers --depth` respeita `max_symbols` e não entra em ciclo.
- `confidence: heuristic` exposto no resultado (refs por nome podem colidir).
- `code:blast --format markdown` é estável para comentário de PR.
- **Zero** mudança de schema/migração.

**Riscos.** Refs por nome geram falso positivo em colisões (`save` em várias classes);
mitigar com `max_symbols`, `confidence` e `reason` por hit. Extração AST de qualidade
só na F2b.

---

### F3 — Frescor por arquivo (F3a) e refresh opt-in (F3b)

**Problema.** O manifesto é do projeto inteiro e o mapa só atualiza quando alguém roda
`code:skeleton`; o Trail-Code revalida a working tree a cada query. Mas `manifest.py` já
produz `hash/size/mtime` por arquivo (`inputs_from_index`, `manifest.py:78-94`), então a
detecção barata já está a um passo.

**Proposta.**
- **F3a (v1, baixo custo):**
  - `knowledge:verify --path <arquivo>` devolve status por arquivo;
  - `code:brief` marca spans `stale` comparando `manifest.inputs_from_index` com
    `files.hash/mtime`;
  - `code:skeleton --check` para CI (falha se o mapa divergiu).
- **F3b (opcional):**
  - `--refresh` explícito em `code:brief`/`code:search`; `code:skeleton` já é incremental
    via `index_cache`, então o refresh reindexa só o que mudou;
  - **nada automático em toda query** — evita efeito colateral pesado em `code:read`.
- `--no-refresh` e `MAPPER_NO_REFRESH=1` para desligar; config `refresh.mode=off|stat|hash`
  (default `off` na v1).

**Arquivos.** `manifest.py` (status por path), `briefing.py` (spans stale),
`tasks/knowledge.py`, `tasks/brief.py`, `tasks/skeleton.py` (flag `--check` se não
existir), `config.py`, `tests/mapper/test_manifest.py`, `test_freshness.py`.

**Aceite.**
- F3a: editar um arquivo e rodar `code:brief` marca o span como `stale` sem
  `code:skeleton` manual.
- F3b: `--refresh` reindexa só o arquivo alterado e não altera o comportamento padrão.
- `code:skeleton --check` falha em CI quando o mapa divergiu.

**Riscos.** Repositórios gigantes; F3b limitado por `max_files`/`max_file_mb` e
`refresh.mode=off` por padrão.

---

### F4 — Notas de decisão (opcional, pós-F3): convenção + brief

**Problema.** O mapper não guarda “por que”, “o que foi descartado”, “cuidado com X”.
É um gap de valor frente ao Trail-Code, mas **não é mapeamento** — é conhecimento.
Um subsistema completo (schema, FTS, lifecycle, `code:check`) adicionaria complexidade
desproporcional ao pack e duplicaria o que Graft/Trail-Code já fazem melhor.

**Proposta (v1 mínima).**
- Notas são **arquivos Markdown** em `notes.path` (default `<workspace>/notes/`,
  configurável; opcionalmente `<repo>/.mapper/notes/` para versionar). Ficam **fora** de
  `workspace/knowledge/`, que é regenerado por `code:skeleton`/`db:links`.
- Frontmatter mínimo:
  ```yaml
  title: Manter retry em 4
  touches: [codigo-fonte/aluguel/devolver.php, tb_alugueis, salvar_veiculo]
  ```
  Corpo livre (sugestão: `Decidido` / `Testado e descartado` / `Cuidado`).
- `code:brief` faz um **scan linear** dos `.md`, casa `touches` com a âncora
  (path normalizado, símbolo ou tabela) e inclui até `brief.notes_max` notas dentro do
  orçamento existente, registrando omissões.
- **Sem** tabela nova no `graph.sqlite`, **sem** FTS, **sem** tarefa de escrita, **sem**
  `code:check`, **sem** lifecycle. O usuário/agente cria as notas com as ferramentas de
  arquivo que já existem.

**Contrato CLI.** Nenhum comando novo obrigatório; o consumo é automático no brief:
```text
/mapper run code:brief --table tb_alugueis   # inclui notas cujo touches casa
```
Opcional (conveniência): `code:notes [--touches ...]` apenas lista/casa notas — sem escrita.

**Arquivos.** Novo `notes.py` (frontmatter + match); `briefing.py` (seção Notas);
`config.py` (`notes.path`, `brief.notes_max`); `tests/mapper/test_notes.py`.

**Aceite.**
- Uma nota em `notes/` aparece no brief da âncora correspondente e **não** aparece em
  âncora não relacionada.
- Zero mudança de schema (`graph.sqlite` intacto) e zero tarefa `write` nova.
- `pytest tests/mapper -q` verde.

**Gatilho para evoluir (F4b).** Só com uso real: > ~500 notas, necessidade de gate em PR
ou pedido de time. Aí sim avaliar índice/FTS, lifecycle e `code:check` — como otimização,
não como requisito.

**Riscos.** Notas desatualizadas sem aviso (aceitável no v1; `notes --stale` fica para a
F4b). Garantir que `notes.path` não caia dentro de `knowledge/`.

---

### F5 — Busca agrupada e orientação por coupling

**Problema.** `code:search` é ripgrep cru; `level=map` lista arquivos sem hubs/hotspots.

**Proposta.**
- `code:search --group symbol --rank coupling`: agrupa hits por símbolo (via
  `symbols.line_start/line_end`) e ordena por in-degree (F2; fallback para a ordem dos
  `symbols` quando não houver consulta).
- `code:skeleton level=map` inclui bloco **hubs/hotspots** por in-degree, além dos
  diretórios.
- Restringir por `path` (já existe); **não** criar `--in`. `--fixed`/`--ignore-case` são
  passthrough do ripgrep.

**Arquivos.** `tasks/jit.py`, `tasks/skeleton.py`, `graphdb.py` (consulta in-degree),
`tests/mapper/test_jit.py`, `test_skeleton_rank.py`.

**Aceite.**
- Agrupamento e ordering determinísticos.
- Hubs do mapa batem com os símbolos mais referenciados da fixture.

---

### F6 — Viewer estático e atalhos MCP (opcional)

**Problema.** Não há visualização; MCP é sob demanda. Mas viewer/servidor é o item mais
pesado e o menos alinhado ao escopo de mapeamento — fica **opcional**.

**Proposta.**
- `graph:viz --export <dir>` (somente export): gera um `index.html` autocontido com abas
  **Contexto** (nós do mapa), **Código** (símbolos/`imports`, já que chamadas são sob
  demanda) e **Outline** (arquivo → classe → método). Sem servidor.
- Atalhos MCP para as tarefas estáveis: `map_recall`, `map_callers`, `map_blast`
  (config + doc). Notas ficam na F4 e não entram aqui.
- Statusline/hooks: **follow-up fora do pack**, não faz parte da v1.

**Arquivos.** `viewer/` (template), `tasks/graph.py` (`graph:viz`),
`docs/plano-integracao-portable-mcp-mapper.md`, `tests/mapper/test_viz.py`.

**Aceite.**
- `graph:viz --export site/` produz HTML abrível offline.
- Atalhos MCP respondem e respeitam `read`/`write`.
- Nenhum servidor/processo persistente é iniciado.

---

## 7. Roadmap (impacto × esforço)

| Fase | Entrega | Impacto | Esforço | Depende de |
|---|---|---|---|---|
| F0 | Reuso de `evals.py` + gold (brief e blast) + métricas opt-in | alto (mede tudo) | baixo | — |
| F1 | `code:recall` com ranking heurístico | **muito alto** | baixo/médio | F0 |
| F2 | `code:callers`/`code:blast` sob demanda (`in`) | **muito alto** | médio | F0 |
| F3a | Frescor por arquivo + `code:brief` `stale` | alto | baixo | — |
| F3b | `--refresh` opt-in | médio | baixo/médio | F3a |
| F4 | Notas (Markdown + brief), opcional | baixo | baixo | F1 (opcional) |
| F5 | Busca agrupada + hubs | médio | baixo | F2 |
| F6 | Viewer estático + atalhos MCP, opcional | baixo/médio | médio | F2 |

Ordem sugerida: **F0 → F1 → F2 → F3a → F5 → F6**. F3b e F4 são opcionais e não bloqueiam
nada; F1 e F2 podem correr em paralelo depois da F0.

---

## 8. Métricas de sucesso

- **Recall@5** do `code:recall` ≥ 80% nos casos-ouro (mesma métrica de `evals.py`).
- **Blast recall**: nos diffs de gold, `code:blast` cobre ≥ 80% dos arquivos-irmãos que o
  PR real tocou.
- **Frescor**: `code:brief` marca o span como `stale` após edição, sem `code:skeleton`.
- **Eficiência do agente**: reduzir tool calls por tarefa (baseline F0 → pós-F1/F2).
- **Notas (opcional)**: uma nota em `notes/` aparece no brief da âncora correspondente;
  nenhum falso match em âncora não relacionada.
- **Sem regressão**: `pytest tests/mapper -q` verde; determinismo preservado (sem rede/LLM
  no caminho `read`).

---

## 9. Riscos transversais

| Risco | Mitigação |
|---|---|
| Scope creep (virar Trail-Code) | checklist de não-objetivos; manter DB/SQL/audit/redact como diferencial |
| Política de escrita | F4 v1 não cria tarefa `write` (notas são arquivos); `code:note`/`code:check` só na F4b |
| Performance em repo grande | `refresh.mode=off` (F3b opt-in), `max_file_mb`, reindex só do que mudou |
| Falso positivo em `code:callers` | refs por nome têm colisão; expor `confidence: heuristic` e limitar com `max_symbols` |
| Migração de schema | F2 v1 não persiste edges; se F2b persistir, bumpar `SCHEMA_VERSION` e migrar |
| Determinismo | nenhum embedding/LLM no `read`; `--deep`/RAG só opt-in |
| Compatibilidade do catálogo | atualizar `TASKS` + `_load_tasks` + `pack.py` + docs + testes |
| PII/segredos nas notas | `redact` obrigatório; `keep_raw_log=false` |

---

## 10. Definição de pronto (por fase)

- Tarefa registrada em `tasks/*.py` e `pack.py` (`TASKS` + `_load_tasks`).
- `TaskSpec` com `intent`, `required`/`optional` e `handler`.
- Testes em `tests/mapper/` cobrindo sucesso, erro e truncamento.
- `README.md` (seção de tarefas) e `AGENTS.md` atualizados.
- Atalho MCP em `docs/plano-integracao-portable-mcp-mapper.md` quando aplicável.
- `pytest tests/mapper -q` verde.
- Métrica da fase registrada nos evals (e em `runs/metrics/` quando habilitado).

---

## 11. Apêndice — mapa Trail-Code → `/mapper`

| Trail-Code | Proposta no `/mapper` |
|---|---|
| `trail ask` | `code:recall` + `code:brief --query` |
| `trail callers -d N` | `code:callers --depth N` (`in`, sob demanda) |
| `trail blast` | `code:blast --base --format markdown` (`git diff -U0`) |
| `trail grep` agrupado | `code:search --group symbol --rank coupling` |
| `trail map` hubs/hotspots | `code:skeleton level=map` + bloco hubs |
| `trail skeleton` / `file_api` | `code:outline` (já existe) |
| auto-refresh working tree | F3a (stale por arquivo) + F3b (`--refresh` opt-in) |
| `.trail/learnings` + `trail check` | F4 v1: Markdown + `touches` no brief; `trail check` só na F4b |
| `trail viz` | `graph:viz --export` (opcional) |
| `trail init` hooks/statusline | fora da v1 (follow-up) |
| MCP `trail_*` | atalhos `map_*` (já existe o padrão; adicionar os novos) |
| SWE-bench/bench | F0 (evals + gold de blast) |

---

## 12. Status de implementação

| Fase | Entrega | Onde |
|---|---|---|
| F0 | `knowledge:evals`, gold ≥ 20 casos + gold de blast, métricas opt-in | `evals.py`, `tasks/evals.py`, `metrics.py`, `tests/mapper/test_evals.py` |
| F1 | `code:recall` + `code:brief --query` | `tasks/recall.py`, `briefing.py` |
| F2 | `code:callers` (`in`, BFS) + `code:blast` (`git diff -U0`) | `tasks/jit.py`, `tasks/blast.py` |
| F3a | `knowledge:verify --path`, spans `stale` no brief, `code:skeleton --check` | `manifest.py`, `briefing.py`, `skeleton.py` |
| F3b | `--refresh` opt-in (`stat`/`hash`) e `MAPPER_NO_REFRESH` | `refresh.py` |
| F4 | Notas Markdown + `touches` no brief + `code:notes` | `notes.py`, `tasks/notes.py` |
| F5 | `code:search --group symbol --rank coupling` + hubs no `level=map` | `tasks/jit.py`, `skeleton.py` |
| F6 | `graph:viz --export` e atalhos MCP `map_recall`/`map_callers`/`map_blast` | `tasks/viz.py`, docs |

Baseline medido na fixture `exemplo-locadora` (18 casos válidos, 2 opcionais
ignorados): `recall@5 = 1.0`, `first_correct@1 = 18/18`, baseline
`recall@5 = 0.692` e `first_correct@1 = 6/18`. `pytest tests/mapper -q` verde
(320 testes; suíte completa 669).

