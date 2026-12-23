# /brain — handoff de sessão e notas de conhecimento

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: **implementado** (B1–B4; decisões valem como contrato)
Relacionado: `docs/plano-mapper-evolucao.md` (§F4) e `docs/plano-packs.md` (§3,
contrato de packs)
Fora do escopo nesta fase: integração com o `/rag` (§4.3)
Baseline: `python -m pytest tests -q` verde antes da implementação
Origem: conversa "Segundo Cérebro Automatizado"
(https://share.gemini.google/Ath7o94zZpRN)

---

## 1. Objetivo

Criar o pack `/brain` para guardar, entre sessões de trabalho:

1. **handoff** — o que foi feito, o que está travado e qual é o próximo passo;
2. **conhecimento** — decisões, ADRs, regras de negócio e descobertas técnicas que
   valem além da sessão atual.

O pack é a fonte de verdade em **Markdown + frontmatter YAML**, com comandos
declarativos para criar, listar, buscar e retomar. Ele funciona **sem** aplicativo
externo, **sem** backend e **sem** dependência nova no CLI.

Critérios de sucesso:

- um agente retoma o contexto com **um comando** (`/brain resume`), dentro de um
  orçamento de tokens;
- o encerramento de uma sessão cabe em **um comando**
  (`/brain checkpoint --from-git`);
- as notas são legíveis e editáveis fora do Auto-Mate (Obsidian, VS Code, `rg`);
- nada quebra quando o `/mapper` não está instalado.

---

## 2. Escopo

### 2.1 Entra

| Item | Papel |
|---|---|
| `packs/brain/` | Pack `/brain` (subcomandos declarativos, sem `passthrough`) |
| `packs/brain/src/automate_pack_brain/core/` | Config, store Markdown, frontmatter, busca, git, render |
| `packs/brain/skills/automate-brain/` | Skill extra para agentes (fluxo resume → checkpoint) |
| `automate.json` / overlay local | Seção `brain` (estrutura versionada + dados da máquina) |
| `automate/mcp/policy.py` (**repo do núcleo**) | Classificação `/brain` (`read` para consultas) |
| `tests/test_packs_brain.py` | Contrato, store, busca, sessões |
| `README.md`, `spec.md`, `AGENTS.md` | Lista de packs e convenções |

### 2.2 Não entra

| Item | Motivo |
|---|---|
| Integração com o `/rag` (publicação e busca semântica) | Fora do escopo por decisão do dono nesta fase; o formato Markdown mantém a publicação futura possível sem migração |
| Embeddings/LLM próprios | Fora do escopo; resumo por LLM é `/llm` (negado por padrão) |
| Banco como fonte de verdade | SQLite/FTS5 só como índice derivado, e apenas no gatilho da §4.4 |
| App de notas embutido | O pack é CLI; Obsidian/Logseq leem os mesmos `.md` se o usuário quiser |
| `brain:brief` dentro do `/mapper` | Um pack não altera o catálogo de outro; integração só por registry |
| Hook automático de sessão | Captura implícita gera nota vazia e ruído; o gatilho é explícito |
| Redação de PII no corpo da nota | Ver riscos (§13); mascarar na escrita é fase posterior |
| Alias de nomes antigos | `/brain` nasce no formato de pack |

---

## 3. Armazenamento

### 3.1 Opções avaliadas

| Opção | A favor | Contra |
|---|---|---|
| **A. Markdown no repositório** (`<repo>/.brain/`) | versionado, compartilhável, revisável em PR | notas podem conter PII/segredo (este repo é público); polui diff; exige acesso ao repo |
| **B. Markdown no state dir** (`%LOCALAPPDATA%\automate\workspace\brain\<projeto>\`) | zero poluição no repo, padrão do ecossistema (`pack_state_dir`), sobrevive a clone/limpeza | não versionado; backup é responsabilidade do usuário |
| **C. SQLite como store** | consultas rápidas, FTS5 nativo | lock-in, diff ilegível, edição externa impraticável |
| **D. Depender de Obsidian/zk/Logseq** | UI pronta, grafo | binário extra, lock-in e um conceito a mais para o agente |

### 3.2 Decisão

**Markdown canônico, raiz por projeto, padrão no state dir (confirmado).**

- O store é uma árvore de `.md` com frontmatter; qualquer editor e `rg` funcionam.
- Em runtime a raiz vem de `brain.projects.<nome>.root` (gravada pelo
  `brain init --root`) ou, sem configuração, de
  `<state_dir>/workspace/brain/<slug>`.
- `brain init --storage repo` grava `root = <repo_path>/.brain` — o usuário escolhe
  versionar quando o repositório é privado. O código é o mesmo.
- Índice persistente não existe na v1; qualquer índice futuro será **derivado e
  descartável**, nunca fonte de verdade (§4.2).

### 3.3 Layout

```text
<root>/
  brain.json                  # metadados do store (schema, projeto, criado_em)
  sessions/
    s-20261208-221503.md      # handoff (ordem cronológica pelo nome)
  knowledge/
    kn-0001-adr-cache.md
    kn-0002-regras-de-aluguel.md
```

`brain.json` é o único artefato não-Markdown; guarda `schema: brain.store.v1`,
`project`, `created`, `next_note_id`. Se ele sumir, ids continuam sendo alocados
por varredura de `kn-*.md` (o arquivo é conveniência, não requisito).

### 3.4 Formatos

Sessão (`sessions/s-YYYYMMDD-HHMMSS-<slug>.md`):

```markdown
---
schema: brain.session.v1
id: s-20261208-221503
type: session
project: auto-mate-packs
date: 2026-12-08T22:15:03-03:00
status: in-progress          # in-progress | done | blocked
branch: feat/plugin-brain
commit: 1a2b3c4
dirty: 3                     # arquivos modificados no momento do checkpoint
tags: [brain, cli]
touches: [packs/brain, docs/plano-brain.md]
---

## Estado atual

Estrutura do store e parser de frontmatter finalizados.

## Decisões

- Frontmatter em subconjunto YAML; sem dependência `pyyaml`.

## Bloqueios

- Nenhum.

## Próximos passos

1. Implementar `resume --budget`.
2. Testar colisão de nome no mesmo segundo.
```

Conhecimento (`knowledge/kn-NNNN-<slug>.md`):

```markdown
---
schema: brain.note.v1
id: kn-0007
type: knowledge
kind: adr                   # adr | decision | concept | bug | runbook
title: Estratégia de cache de contexto
status: active              # active | superseded | archived
project: auto-mate-packs
created: 2026-12-08
updated: 2026-12-08
tags: [cache, performance]
touches: [src/cache.py, build_context]
related: [kn-0002]
pinned: false
---

## Contexto
...
```

Regras:

1. Chaves desconhecidas do frontmatter são **preservadas** na leitura/escrita
   (round-trip), para não quebrar notas editadas à mão ou por outro app.
2. Datas são strings ISO-8601 (sem conversão de fuso na leitura).
3. `id` é estável e independente do nome do arquivo; renomear o `.md` não muda o id.
4. `touches` usa a mesma normalização do `/mapper`
   (`barra invertida → /`, minúsculas, sem `./`) para permitir reuso futuro.
5. `[[wikilinks]]` no corpo são atalhos de relação; `related` é a relação explícita.

### 3.5 Regras de escrita

- UTF-8 sem BOM, quebras `\n` (independente da plataforma), escrita atômica
  (`tmp` + `os.replace`).
- `checkpoint` e `note new` **nunca sobrescrevem**: nome existente recebe sufixo
  `-2`, `-3`… e o `id` acompanha o nome final.
- `note new` aloca `kn-NNNN` como `max(existente) + 1`, com 4 dígitos.
- Caminhos rejeitados fora da raiz do projeto (mesma postura de `allowed_roots` do
  mapper) para `--body-file` e `--root`.
- Nenhuma escrita em `knowledge/` do mapper (regenerado).

---

## 4. Busca

### 4.1 Opções avaliadas

| Opção | A favor | Contra |
|---|---|---|
| **Varredura determinística** (tokens, sem stemming) | zero infra, ranking explicável, sempre fresca | O(n) leitura de arquivos; não acha sinônimo/frase vaga |
| **SQLite FTS5** | rápido e ranqueado (BM25) | índice derivado pode ficar stale; mais código e testes |
| **Embeddings locais** | semântica offline | dependência/GPU, resultado não determinístico, fora do padrão dos packs |

FTS5 está disponível no Python do CLI nesta máquina (SQLite 3.54.1), então a
decisão é de **momento**, não de viabilidade.

### 4.2 Decisão

**v1 lexical por varredura, com ranking transparente; sem índice persistente.**

- Corpus alvo: centenas de notas. O `/mapper` já usa exatamente essa postura para
  `code:notes` (scan linear, sem FTS) e reservou a evolução para ~500 notas.
- Ranking determinístico (estilo `code:recall`), com pesos por campo:
  `title` 5 · `tags` 3 · `touches` 2 · `id` 4 · corpo 1, bônus para match exato e
  para título iniciado pelo termo. Empate resolvido por `updated` desc, depois `id`.
- Tokenização: minúsculas, remoção de acentos (NFKD), split em
  `[a-z0-9_]+`; termos com 1–2 caracteres têm peso reduzido. Sem stemming e sem
  stopword agressiva (mesma filosofia do `recall`).
- Filtros **antes** do score: `--kind`, `--tag`, `--touches`, `--since`.
- Snippet: 2 linhas ao redor do primeiro match, com `…` e caminho relativo.
- `resume`/`list` não dependem de índice: sessões ordenam pelo nome
  (`s-YYYYMMDD-HHMMSS`), notas por `updated` + `id` lidos do frontmatter.

### 4.3 Por que o `/rag` fica fora (nesta fase)

A integração com o `/rag` foi retirada do escopo por decisão do dono. As notas
continuam em Markdown, então uma publicação futura não exige migração de schema.
Os motivos técnicos para **não acoplar agora**:

1. o `/rag` indexaria uma **cópia** publicada em `data/raw`; atualizar a nota
   exigiria `publish` + `ingest`, e a cópia poderia ficar velha;
2. a API atual filtra por `doc_type` (`user|tech|support`) e `top_k`; não há filtro
   por projeto, tag, tipo de nota ou `touches`;
3. o backend pode estar desligado — `resume` e `search` precisam funcionar sempre;
4. o `/rag` é single-tenant por fonte: notas de projetos diferentes caem no mesmo
   índice, sem separação semântica.

**Quando reavaliar** (fase futura, não este plano):

- o corpus passar do gatilho de FTS5 (§4.4) e a busca lexical não resolver
  paráfrases;
- existir um projeto com backend RAG já operante;
- a fase futura precisará de: publicação idempotente, prefixo por projeto e
  mapeamento dos resultados de volta para a nota. Nada disso muda o store.

### 4.4 Gatilhos de evolução (não implementar antes)

| Sinal medido | Evolução |
|---|---|
| > 1.000 notas ou `search` > 1,5 s no corpus real | Índice SQLite FTS5 derivado (`index --rebuild`), com `verify` detectando staleness |
| Uso real de `touches` | Alimentar `code:brief` do mapper com as notas do brain (via registry) |
| Necessidade de contexto semanal | `resume --compact` / `digest` |

---

## 5. Estrutura do pack

```text
packs/brain/
  automate-pack.json           # command=brain, api=">=3,<4", skills=[automate-brain]
  pyproject.toml               # entry point automate.packs: brain
  README.md
  skills/automate-brain/SKILL.md
  src/automate_pack_brain/
    pack.py                    # PACK = PackManifest(COMMAND="brain", ...)
    handlers/
      init.py                  # /brain init
      checkpoint.py            # /brain checkpoint
      resume.py                # /brain resume
      note.py                  # /brain note new|list|show
      search.py                # /brain search
      links.py                 # /brain links
      verify.py                # /brain verify
      projects.py              # /brain projects
    core/
      config.py                # seção brain + resolução de projeto + raiz
      store.py                 # layout, ids, escrita atômica, slugs
      frontmatter.py           # parser/emissor do subconjunto YAML
      notes.py                 # load/scan, filtros, relações
      search.py                # tokens, score, snippets
      gitinfo.py               # branch/commit/dirty (subprocess, best-effort)
      render.py                # Markdown/JSON de resume, listas e hits
```

Sem `requirements.txt` e sem `runtime: "uv"`: só stdlib (`json`, `os`, `re`,
`subprocess`, `unicodedata`, `datetime`). `automate` continua sendo a única
dependência.

---

## 6. Configuração

Seção `brain` no `automate.json` (estrutura) + overlay local (dados da máquina):

```json
"brain": {
  "default": "auto-mate-packs",
  "projects": {
    "auto-mate-packs": {
      "root": "C:/Users/ezeqr/AppData/Local/automate/workspace/brain/auto-mate-packs",
      "repo_path": "C:/projetos/auto-mate-packs"
    },
    "cli-automate": {
      "root": "C:/projetos/auto-mate/.brain",
      "repo_path": "C:/projetos/auto-mate"
    }
  },
  "resume": { "last": 1, "budget": 1200 },
  "search": { "limit": 8 },
  "checkpoint": { "git": true, "recent_commits": 3 }
}
```

Regras:

1. **Projeto efetivo**: `--project` → `BRAIN_PROJECT` → `project` do
   `.automate.json` mais próximo → projeto cujo `repo_path` contém o cwd →
   `default`.
2. **Sem configuração**, o pack funciona: projeto = slug da pasta atual, raiz =
   `<state_dir>/workspace/brain/<slug>`. `brain init` materializa a seção no
   overlay; não é pré-requisito para `checkpoint`/`resume`.
3. `root` relativo é resolvido a partir do diretório do `automate.json`; absoluto é
   mantido. `--storage repo` grava `<repo_path>/.brain`.
4. `repo_path` é usado por `--from-git`, por `--touches` (caminhos relativos) e por
   `--storage repo` (`<repo_path>/.brain`).
5. `AUTOMATE_CONFIG` continua sendo o override de caminho do núcleo.

---

## 7. Contrato

```text
/brain init       [--project NOME] [--storage local|repo] [--root DIR] [--force] [--json]
/brain projects   [--json]
/brain checkpoint --summary "..." [--status in-progress|done|blocked]
                  [--next "..."]... [--decision "..."]... [--blocker "..."]...
                  [--tag a,b] [--touches ...] [--project NOME] [--no-git] [--json]
/brain resume     [--project NOME] [--last N] [--budget TOKENS] [--full] [--json]
/brain note       new --title "..." [--kind adr|decision|concept|bug|runbook]
                      [--body "..."] [--body-file CAMINHO] [--tag ...] [--touches ...]
                      [--related kn-0001] [--pin] [--suggest-touches]
                      [--project NOME] [--json]
                  list [--kind ...] [--tag ...] [--touches ...] [--since AAAA-MM-DD]
                      [--limit N] [--project NOME] [--json]
                  show --id kn-0001 | --title "..."
                      [--full] [--project NOME] [--json]
                  edit --id kn-0001 [--title "..."] [--kind ...]
                      [--status active|superseded|archived] [--body "..."]
                      [--body-file CAMINHO] [--tag ...] [--touches ...]
                      [--related kn-0001] [--pin|--no-pin] [--project NOME] [--json]
                  delete --id kn-0001 [--yes] [--force] [--project NOME] [--json]
/brain search     --query "..." [--kind ...] [--tag ...] [--touches ...]
                  [--since AAAA-MM-DD] [--limit N] [--project NOME] [--json]
/brain links      --id kn-0001 [--project NOME] [--json]
/brain verify     [--project NOME] [--json]
```

Regras do manifesto:

- Tudo é parâmetro nomeado (kebab-case na CLI, snake_case no handler); não há
  argumento posicional — o parser do núcleo rejeita.
- Todo subcomando tem ao menos uma opção ou ação (exigência do `SubCommand`).
- `note` usa `Action` para `new|list|show|edit|delete`; `--project` é opção geral do subcomando.
- Handlers devolvem `(sucesso, dict | None)`; nada de `parse_args` local; Rich é
  escapado em toda saída interpolada.
- `--json` devolve payload com `schema` (`brain.resume.v1`, `brain.search.v1`, …),
  caminhos relativos e nenhum markup.

### 7.1 Payloads (resumo)

| Comando | Campos principais |
|---|---|
| `resume` | `schema`, `project`, `root`, `sessions[]`, `knowledge[]`, `pinned[]`, `omitted`, `chars`, `tokens_est` |
| `checkpoint` | `id`, `file`, `status`, `git{branch,commit,dirty}`, `touches` |
| `note new` | `id`, `file`, `kind`, `tags` |
| `note list` | `total`, `notes[{id,title,kind,updated,tags,path}]` |
| `note show` | `id`, `frontmatter`, `body`, `related`, `backlinks` |
| `search` | `query`, `total`, `hits[{id,title,path,score,reason,snippet}]` |
| `links` | `id`, `outbound[]`, `inbound[]`, `dangling[]` |
| `verify` | `ok`, `errors[]`, `warnings[]`, `stats{notes,sessions,bytes,scan_ms}` |
| `projects` | `default`, `project`, `projects[{name,root,repo_path,effective}]` |

---

## 8. Comportamento

### 8.1 `init`

1. Resolve o projeto e a raiz (§6).
2. Cria `sessions/`, `knowledge/` e `brain.json` (se ausente).
3. Grava/atualiza a seção `brain` no overlay local com `set_section`; sem `--force`,
   não toca em seção existente (devolve `saved: false`).
4. `--storage repo` exige `repo_path`; `--root` vence a escolha.
5. Nunca cria nota; `--json` devolve `root`, `created[]`, `saved`.

### 8.2 `checkpoint`

1. Exige `--summary` (handoff vazio não ajuda ninguém).
2. Se `--git` (padrão): `git -C <repo> rev-parse --abbrev-ref HEAD`,
   `rev-parse --short HEAD`, `status --porcelain` (contagem) e
   `log -<recent_commits> --oneline`; qualquer falha vira `git: null` com aviso no
   texto, nunca erro.
3. Monta a nota com as seções `Estado atual` (summary), `Decisões`, `Bloqueios`,
   `Próximos passos` (numeração), omitindo seções vazias.
4. Nome `s-YYYYMMDD-HHMMSS-<slug do summary>`; colisão recebe sufixo.
5. `--touches` é gravado normalizado; sem `--touches`, usa os arquivos alterados do
   `git status` (até 20).
6. Escreve e devolve `id`/`file`. Nenhuma ação externa.

### 8.3 `resume`

1. Sessões = glob `sessions/s-*.md` ordenado desc pelo nome; `--last N` (1–10).
2. Monta, nesta ordem: cabeçalho (projeto, branch/commit, data), `Estado atual`,
   `Próximos passos`, `Bloqueios`, `Decisões`, `Conhecimento fixado` (`pinned` e
   notas com `updated` recente), `Índice` (títulos + ids, sem corpo).
3. `--full` inclui o corpo completo das sessões selecionadas; `--budget` corta por
   seção com marcador `[omitido: …]` e informa `tokens_est` (4 caracteres/token,
   mesma regra dos demais contextos do CLI).
4. Sem sessão anterior: mensagem explícita e `sessions: []` — não é erro.
5. Sempre texto puro (sem clipboard), pensado para injeção em prompt.

### 8.4 `note`

- `new`: template por `kind` (`adr`, `decision`, `concept`, `bug`, `runbook`) com
  seções fixas; `--body`/`--body-file` preenchem o corpo; `--pin` marca
  `pinned: true`; `--related` valida ids existentes (id desconhecido = erro com
  dica); `--suggest-touches` (B4) consulta o `/mapper` e propõe `touches`.
- `list`: filtros combináveis, `--limit` padrão 20, ordena por `updated` desc.
- `show`: exige exatamente um de `--id`/`--title` (erro claro se ambos/nenhum);
  mostra frontmatter e corpo; `--full` acrescenta backlinks e relações resolvidas.
- `kind` não muda o `type: knowledge`; é metadado de template.

### 8.5 `search`

Implementa §4.2. Saída em texto:

```text
# Busca: cache de contexto (lexical)
- projeto: auto-mate-packs — 42 notas, 6 sessões

1. kn-0007 — Estratégia de cache de contexto — 128 — título contém "cache"
   knowledge/kn-0007-estrategia-de-cache.md
   …cache de contexto com orçamento fixo…
```

Sem `--query`, validação local (`missing_required`) antes de varrer o store.

### 8.6 `links`

Lista `related`, wikilinks do corpo (outbound) e notas que citam o id ou o título
(inbound), além de `dangling`. `--json` devolve o grafo local da nota; não existe
`graph` global na v1.

### 8.7 `verify`

Read-only. Erros: id duplicado, frontmatter inválido, arquivo fora do padrão de
nome, `related` apontando para id inexistente, `brain.json` inconsistente com o
diretório. Avisos: nota sem `kind`/`tags`, sessão sem `status`, corpo vazio,
`pinned` inexistente. Devolve `ok` e `stats` (notas, sessões, bytes, tempo de
varredura) — base para o gatilho da §4.4.

### 8.8 `projects`

Lista projetos declarados com `root`, `repo_path` e qual é o efetivo. Serve para
diagnosticar ambiguidade de `.automate.json`/cwd, como `/mapper projects`.

---

## 9. Integrações

### 9.1 `/mapper`

- Fronteira: o mapper guarda **decisões ancoradas** (`touches`) consumidas pelo
  `code:brief`; o brain guarda **tempo** (sessões) e **conhecimento navegável**.
  Não há migração de notas do mapper nem mudança no `code:brief` na v1.
- Reuso de vocabulário: `touches` normalizado igual, para uma evolução futura
  (`code:brief` incluir notas do brain) ser só um registry call.
- `note new --suggest-touches --title "..."` (opcional, B4) chama
  `/mapper run code:recall --query <título> --json` e propõe `touches`; falha do
  mapper não impede a criação.
- Nenhum import de `automate_pack_mapper`; só `registry.get("/mapper")`.

### 9.2 `/dev`

Receita documentada para o runfile do projeto:

```python
@task
def encerrar():
    return cmd('/brain checkpoint --from-git --summary "encerramento do dia"')
```

Nada é instalado automaticamente; `runfile.py` não é alterado pelo pack.

### 9.3 MCP

No repo do núcleo (`automate/mcp/policy.py`):

```python
"/brain": {
    "default": "write",
    "read_when": [
        "resume", "search", "note list", "note show",
        "links", "verify", "projects",
    ],
},
```

`checkpoint`, `note new` e `init` continuam `write` (exigem `mcp.allow_write`).
Sem a entrada, o comando cai em `mcp.default_intent` (`write`) e toda leitura via
MCP é negada — por isso a mudança de núcleo é parte da entrega B4, com teste em
`tests/test_mcp_policy.py` do núcleo.

### 9.4 Skill

`skills/automate-brain/SKILL.md` (publicada pelo manifesto e instalada por
`/pack install`), com:

- quando usar (início/fim de sessão, decisão durável);
- `resume` antes de codar; `checkpoint` ao encerrar; `note new` para conhecimento;
- nunca editar `brain.json` à mão; regenerar com `init`/`verify`;
- projeto: mesma precedência do `/mapper`, mas com `BRAIN_PROJECT`.

---

## 10. Uso com agente (contrato de contexto)

```text
# início
/brain resume --json --budget 800
/mapper run code:brief --changed          # opcional, contexto de código

# durante
/brain note new --kind adr --title "..." --body "..."
/brain search --query "..."

# fim
/brain checkpoint --from-git --summary "..." --next "..." --blocker "..."
```

O agente nunca precisa ler todos os `.md`: `resume` entrega o handoff e o índice;
`search` entrega trechos; `note show` entrega uma nota inteira.

---

## 11. Fases

Cada fase = 1 PR, com `pytest` verde e smoke manual.

### B0 — Plano (este documento)

- [x] Escopo, armazenamento, busca, contrato, fases e riscos.
- [x] Decisões do dono: store local por padrão; `/rag` fora do escopo nesta fase.
- Critério: nenhuma alteração de código.

### B1 — Store, frontmatter e configuração · ~1 dia

- [x] `core/config.py` (seção `brain`, projetos, precedência, raiz, storage).
- [x] `core/frontmatter.py` (subconjunto YAML, round-trip, listas inline/bloco).
- [x] `core/store.py` (layout, slug, ids, escrita atômica, colisão).
- [x] `handlers/init.py` e `handlers/projects.py`.
- [x] `tests/test_packs_brain.py`: config, zero-config, round-trip, ids.
- Critério: `init` cria a árvore; duas notas no mesmo segundo não se sobrescrevem;
  chave desconhecida sobrevive a `show`.

### B2 — Sessões · ~1 dia

- [x] `core/gitinfo.py` (branch, commit, dirty, log; best-effort).
- [x] `handlers/checkpoint.py` e `handlers/resume.py` + `core/render.py`.
- [x] Testes: git fake, sem git, colisão, `--last`, `--budget`, sem sessão.
- Critério: `checkpoint` → `resume` devolve o resumo e os próximos passos em < 1 s
  para 500 sessões.

### B3 — Conhecimento e busca · ~1,5 dia

- [x] `handlers/note.py` (new/list/show), `handlers/search.py`,
      `handlers/links.py`, `handlers/verify.py`.
- [x] `core/notes.py` + `core/search.py` (filtros, score, snippets, backlinks).
- [x] Golden set de ~30 notas no teste: top-5 contém o id esperado para 8 consultas.
- Critério: acentos e maiúsculas não mudam o resultado; `verify` acha id duplicado,
  link órfão e frontmatter inválido.

### B4 — Integrações e distribuição · ~1 dia

- [x] `--suggest-touches` via registry do `/mapper` (opcional, degrada).
- [x] Política MCP no núcleo + teste (`read_when` da §9.3).
- [x] Skill `automate-brain`, `automate-pack.json`, `pyproject.toml`.
- [x] `README.md` (tabela), `spec.md`, `AGENTS.md`, versão `0.1.0`.
- Critério: `/pack install --ref packs/brain` instala e `/brain --help` lista os
  subcomandos; o pack funciona sozinho, sem backend; `release.py` gera
  `brain-0.1.0.matepack`.

### B5 — Evolução (somente com gatilho medido)

- [ ] Índice FTS5 (gatilho §4.4) com `verify` de staleness.
- [ ] `code:brief` do mapper incluindo notas do brain (gatilho §4.4).
- [ ] `resume --compact` / `digest` semanal.
- [ ] Mascaramento de PII na escrita (`automate.security.redact`).

---

## 12. Decisões

| # | Decisão | Escolha |
|---|---|---|
| D1 | Nome do comando | `/brain` (livre; curto; alinhado ao "segundo cérebro") |
| D2 | Formato canônico | Markdown + frontmatter YAML (subconjunto) |
| D3 | Local do store | raiz por projeto; **padrão no state dir**; repo via `init --storage repo` |
| D4 | Índice | nenhum persistente na v1; nome do arquivo ordena sessões; ids por varredura |
| D5 | Busca | lexical determinística (sem embeddings); filtros antes do score |
| D6 | `/rag` | **fora do escopo nesta fase**; notas compatíveis para publicação futura |
| D7 | Relação com o mapper | domínios separados; integração futura via `touches`/registry |
| D8 | Projeto | `--project` → `BRAIN_PROJECT` → `.automate.json` → `repo_path` → `default` → slug do cwd |
| D9 | Escrita | atômica, nunca sobrescreve, UTF-8/LF |
| D10 | Sessão | um arquivo por checkpoint, seções fixas, `status` explícito |
| D11 | Automação | sem hook/daemon; captura explícita (runfile documentado) |
| D12 | Dependências | zero novas; stdlib apenas |
| D13 | MCP | `read` para consultas; escrita exige `allow_write` (mudança no núcleo) |
| D14 | Alias | nenhum nome antigo; `/brain` nasce no formato de pack |

---

## 13. Riscos

| Risco | Mitigação |
|---|---|
| Notas apodrecem (decisão superada) | `status: superseded` + `verify`; `updated` visível em `list`/`search` |
| Duplicar o `code:notes` do mapper | Fronteira explícita (§9.1): ancorado vs temporal; sem migração automática |
| PII/segredo em nota | padrão state dir (não vai para repo); `verify` avisa; mascarar na escrita é B5 |
| Repo público recebendo `.brain/` | `--storage repo` é opt-in e exige `repo_path`; README avisa sobre repositório privado |
| Busca lexical não acha paráfrase | gatilho §4.4; semântica via `/rag` é reavaliação futura (§4.3) |
| Índice stale | não há índice na v1; `brain.json` é só conveniência e `verify` detecta inconsistência |
| Colisão de nome no mesmo segundo | sufixo `-2`… e id derivado do nome final |
| Windows/encoding | UTF-8, escrita atômica, normalização de path igual ao mapper |
| Corpus crescer e `search` ficar lento | `verify` mede tempo/bytes; gatilho FTS5 em §4.4 |
| Mudança de núcleo esquecida | B4 inclui `mcp/policy.py` + teste no repo do núcleo; sem ela, leitura via MCP é negada |
| Custo de contexto no `resume` | `--budget` com corte por seção e marcador de omissão |

---

## 14. Aceitação

- [x] `/brain --help` lista `init`, `projects`, `checkpoint`, `resume`, `note`,
      `search`, `links` e `verify`.
- [x] `/brain checkpoint --summary "x"` cria `sessions/s-*.md` com git preenchido.
- [x] `/brain resume` devolve estado atual, próximos passos e bloqueios; `--json`
      devolve `brain.resume.v1` sem markup.
- [x] `/brain note new` aloca `kn-NNNN`, escreve o template e preserva
      frontmatter desconhecido em edições manuais.
- [x] `/brain search` ranqueia por título/tag/touches e devolve snippets.
- [x] `/brain links` mostra outbound, inbound e órfãos.
- [x] `/brain verify` acusa id duplicado, frontmatter inválido e `related` órfão.
- [x] Zero dependência nova, zero backend: só Markdown local e stdlib.
- [x] `pytest tests -q` verde; `release.py` gera o `.matepack`; `/pack list` mostra
      `brain`.
- [ ] Skill `automate-brain` instalada por `/pack install`.

---

## 15. Decisões confirmadas

| # | Decisão | Status |
|---|---|---|
| Q1 | Store padrão local (state dir) | **confirmado** |
| Q2 | `/rag` fora do escopo nesta fase | **confirmado** |
| Q3 | `resume` sem clipboard (texto puro e `--json`) | mantido no plano |
| Q4 | Nome do comando `/brain` | mantido no plano |

Sem pontos bloqueantes para a B1.
