# /rag — plugin genérico e multi-fonte

Status: **implementado** (testes com backend simulado; o smoke com um
`local-rag-system` real depende da instalação do backend)
Relacionado: `docs/plano-mapper.md` (seção 6, M7)
Substitui: `mapper/tasks/rag.py`, `rag_serve.py`, `docs:import` e o contexto
`rag`/`docs` do `mapper ask` (removidos na M2)
Baseline: `python -m pytest tests -q` verde antes da implementação

---

## 1. Objetivo

Criar o pack `/rag` como **cliente** de uma ou mais instâncias de RAG, sem
trazer de volta para o `/mapper` nenhuma responsabilidade de recuperação
semântica. O backend padrão continua sendo o
[`local-rag-system`](https://github.com/ezequielrribeiro/local-rag-system), mas
o pack fala HTTP e não importa o backend.

Critérios:

- `/mapper` continua só com mapeamento (código + banco);
- o pack `/rag` funciona sozinho (sem `/mapper`, sem Docker, sem PyYAML);
- várias RAGs convivem como **fontes** independentes (endpoint, propósito,
  staging e backend próprios);
- `mapper ask` só consulta RAG quando a fonte é pedida explicitamente
  (`--context rag:<fonte>`) e via registry, sem import direto.

---

## 2. Escopo

### 2.1 Entra

| Item | Papel |
|---|---|
| `commands/packs/rag/` | Pack `/rag` (um comando, subcomandos declarativos) |
| `commands/complements/rag_core/` | Biblioteca: config, cliente HTTP, importação, publicação, serviço e prompt |
| `requirements-rag.txt` | Dependências do pack (hoje: nenhuma obrigatória — só stdlib) |
| `automate.json` | Seção `rag` (estrutura) + dados da máquina no overlay local |
| `core/mcp/policy.py` | Classificação global do `/rag` (leitura para `list`/`search`) |
| `mapper ask` | Contexto opcional `rag:<fonte>` via registry |
| `tests/test_packs_rag.py` | Contrato, config, import, sync, search, serve e ask |

### 2.2 Não entra

| Item | Motivo |
|---|---|
| Ingestão de código-fonte | Navegação em código é JIT no `/mapper` (`code:*`) |
| Geração de resposta (LLM) | A API do backend é só recuperação; `/llm` cobre envio |
| Subir/baixar Docker do backend | O backend roda com o venv dele; o pack só inicia o processo `main.py serve` |
| Vetorização própria | O pack nunca calcula embedding |
| Alias dos nomes antigos (`rag:sync`, `docs:import`) | Regra do projeto: sem janela de alias |

---

## 3. Estrutura

```text
commands/packs/rag/
  pack.py                 # PACK = PackManifest(COMMAND="rag", ...)
  handlers/
    list.py               # /rag list
    import.py             # /rag import
    sync.py               # /rag sync
    search.py             # /rag search
    serve.py              # /rag serve start|stop|status
    ask.py                # /rag ask

commands/complements/rag_core/
  sources.py              # seção rag.sources -> Source (paths, doc_types, inbox)
  client.py               # POST /api/search + GET /health
  ingest.py               # importação para o staging + publicação + ingest
  serve.py                # start/stop/status do processo do backend
  prompt.py               # montagem do prompt do ask (orçamento)
  render.py               # trechos e listas em texto/Markdown

commands/complements/rag/workspace/   # staging, logs e pids (gitignored)
```

O workspace fica dentro do plugin, como no mapper: `sources/<fonte>/inbox/` para
staging e `runs/` para logs/pids. `rag.workspace` pode apontar para outro
diretório.

---

## 4. Configuração

Seção `rag` em `automate.json` (estrutura versionada) com os dados da máquina
no overlay `automate.local.json`:

```json
"rag": {
  "default": "docs",
  "top_k": 5,
  "timeout": 60,
  "workspace": "commands/complements/rag/workspace",
  "sources": {
    "docs": {
      "purpose": "manuais e tickets",
      "api": "http://127.0.0.1:8001",
      "path": "commands/complements/rag/vendor/local-rag-system",
      "python": ".venv/Scripts/python.exe",
      "raw": "data/raw",
      "raw_prefix": "docs",
      "sync_timeout": 7200,
      "doc_types": {
        "manuals": "user",
        "tickets": "support",
        "wiki": "tech"
      }
    },
    "legacy": {
      "purpose": "wiki antiga",
      "api": "http://127.0.0.1:8002"
    }
  }
}
```

Regras:

1. `rag.default` é a fonte usada quando `--source` é omitido; com uma única
   fonte, ela é o padrão mesmo sem `default`.
2. `api` é o endpoint HTTP do backend (`/health` e `/api/search`). É obrigatório
   para `search`, `ask` e `serve`.
3. `path` + `python` só são necessários para `sync` e `serve start` (backend
   gerenciado localmente). Uma fonte só com `api` é válida para consulta.
4. `path` é relativo ao diretório do `automate.json`; `python` relativo é
   resolvido dentro de `path` (ex.: `.venv/Scripts/python.exe`).
5. `raw` é relativo a `path` e `raw_prefix` evita colisão com documentos que já
   estejam em `data/raw`.
6. `doc_types` mapeia `kind` de importação para `doc_type` do backend; os
   padrões são `manuals→user`, `tickets→support`, `wiki→tech`, `schema→tech`,
   `code→tech`.
7. Sem `sources`, `list` mostra um exemplo de seção e explica onde gravá-la.
8. `AUTOMATE_CONFIG` continua sendo o override de caminho da config (core).

---

## 5. Contrato

```text
/rag list [--check]
/rag import --path <dir> [--source docs] [--kind manuals|tickets|wiki|schema|code]
/rag sync   [--source docs] [--full]
/rag search --query "..." [--source docs] [--top-k 5] [--doc-type auto|user|tech|support] [--json]
/rag serve  start|stop|status [--source docs] [--host H] [--port N] [--timeout S]
/rag ask    --question "..." [--source docs] [--context map,db,brief,skeleton,code] [--budget TOKENS] [--no-clipboard]
```

Todos os parâmetros são nomeados (kebab-case na CLI, snake_case no handler),
conforme `docs/plano-parametros.md`. `list`, `import`, `sync`, `search` e `ask`
não usam `passthrough`; só `serve` tem ações.

---

## 6. Comportamento

### 6.1 `list`

Mostra, sem rede (por padrão), a fonte padrão, `purpose`, `api`, `path`/`python` (e se
existem), staging e mapa de `doc_types`. `--check` consulta o `/health` de cada fonte.
Serve de diagnóstico da configuração.

### 6.2 `import`

Copia arquivos para o staging da fonte:

- `--path` aceita arquivo ou diretório; diretórios são percorridos
  recursivamente preservando a estrutura relativa.
- Extensões aceitas: `.md`, `.txt`, `.pdf` e `.json`.
- `--kind tickets` com `tickets.json` (arquivo ou dentro do diretório) converte
  cada ticket em Markdown (`<id>.md`), preservando descrição, tags, anexos e
  comentários — comportamento herdado de `docs:import`.
- Recusa copiar um diretório para dentro dele mesmo (evita recursão).
- O staging é `sources/<fonte>/inbox/<kind>/`; não sobrescreve a árvore inteira
  (importação é aditiva).

### 6.3 `sync`

1. Publica cada `kind` do staging no backend:
   `<path>/<raw>/<doc_type>/<raw_prefix>/<kind>/...`, espelhando (remove o
   destino antes de copiar para não deixar resíduo).
2. Executa `python main.py ingest [--full]` com `cwd=<path>` e
   `PYTHONIOENCODING=utf-8`.
3. Mostra contagem publicada e o final da saída da ingestão.

Sem `--source`, sincroniza todas as fontes; fontes só-cliente (sem `path`) são
ignoradas com aviso. Com `--source`, a ausência de backend é erro com dica.

### 6.4 `search`

`POST <api>/api/search` com `{query, doc_type, top_k}` e renderização dos
trechos (fonte, arquivo, domínio e score quando houver). `--json` devolve o
payload cru no `output` e em `data`.

Erros:

- endpoint fora do ar → mensagem com `/rag serve start --source <fonte>`;
- HTTP 503 (índice ausente) → mensagem com `/rag sync --source <fonte>`;
- HTTP 422 (query vazia) → validação local antes da chamada.

### 6.5 `serve`

- `status`: consulta `/health`, mostra índice e PID registrado.
- `start`: se já responde, não duplica; senão inicia
  `python main.py serve --host --port` destacado, grava PID em
  `workspace/runs/<fonte>.pid` e espera o `/health` até `--timeout` (padrão 60s).
  Logs em `workspace/runs/<fonte>.log` e `<fonte>.err.log`.
- `stop`: só encerra PIDs escutando na porta **se** o `/health` confirmar que é
  o RAG; porta ocupada por outro processo não é tocada.

### 6.6 `ask`

Monta um prompt com:

1. trechos recuperados da fonte (`search` com a pergunta);
2. contexto opcional do mapper (`map`, `brief`, `skeleton`, `db`, `code`),
   obtido pelo **registry** executando `/mapper ask --no-clipboard`;
3. rodapé de uso do orçamento (`--budget`, 4 caracteres/token).

Falha de RAG não impede o prompt: entra como seção de aviso. O prompt é
impresso e copiado (best-effort, `--no-clipboard` desliga).

### 6.7 Integração com o `/mapper`

`mapper ask --context rag:docs`:

- separa os contextos `rag:<fonte>` dos demais;
- consulta `/rag search` pelo registry (`pack.context.registry`), sem importar
  `rag_core`;
- se o pack `/rag` não estiver registrado, adiciona uma nota e segue;
- a prioridade de corte inclui `rag` no fim (o mapper continua privilegiando
  mapa/banco).

---

## 7. MCP

Classificação global em `core/mcp/policy.py`:

```python
"/rag": {
    "default": "write",
    "read_when": ["list", "search", "ask", "serve status"],
}
```

`sync`, `import` e `serve start|stop` exigem `mcp.allow_write`. Nada de escrita
por engano: o default continua `write` e `allow_write=false`.

---

## 8. Dependências

O pack usa apenas a stdlib (`urllib`, `subprocess`, `json`). O backend
`local-rag-system` mantém o próprio `requirements.txt` e venv (Python 3.13+).
`requirements-rag.txt` documenta a fronteira e é incluído em
`requirements-all.txt`; nenhum pacote do backend entra no interpretador do CLI.

---

## 9. Fases

### R0 — Plano (este documento)

- [x] Escopo, estrutura, config, contrato, comportamento e decisões.
- Critério: nenhuma alteração de código.

### R1 — Núcleo e configuração

- [x] `rag_core/sources.py` (seção `rag`, merge de `doc_types`, paths, staging).
- [x] `rag_core/client.py` (`/health`, `/api/search`, erros com dica).
- [x] `rag_core/render.py`.
- [x] Seção `rag` em `automate.json` + `.gitignore` do workspace.

### R2 — Pack e handlers

- [x] `commands/packs/rag/pack.py` + handlers `list`, `import`, `sync`,
      `search`, `serve`, `ask`.
- [x] `rag_core/ingest.py` (import + publicação + ingest).
- [x] `rag_core/serve.py` (start/stop/status multi-fonte).
- [x] `rag_core/prompt.py` (orçamento).
- Critério: `/rag --help` lista os seis subcomandos; `list` funciona sem rede.

### R3 — Integrações

- [x] `mapper ask --context rag:<fonte>` via registry.
- [x] `PRIORITY` do mapper com prioridade base por contexto.
- [x] `core/mcp/policy.py`: `/rag` como `read` para `list`/`search`/`serve status`.
- [x] `requirements-rag.txt` + `requirements-all.txt`.

### R4 — Testes e documentação

- [x] `tests/test_packs_rag.py` (config, import, sync, search, serve, ask,
      contrato do pack e integração com o mapper).
- [x] `tests/test_packs_commands.py` e `tests/test_mcp_policy.py` atualizados.
- [x] `README.md`, `AGENTS.md` e `commands/complements/mapper/README.md`.
- Critério: `python -m pytest tests -q` verde.

---

## 10. Decisões

| # | Decisão | Escolha |
|---|---|---|
| D1 | Forma do pack | Subcomandos declarativos (`import`, `sync`, ...), não catálogo `run <tarefa>` |
| D2 | Backend padrão | `local-rag-system` via HTTP; o pack não importa o backend |
| D3 | Multi-fonte | Uma seção `rag.sources`; cada fonte com `api`, `purpose`, staging e backend próprios |
| D4 | Staging | Dentro do plugin (`workspace/sources/<fonte>/inbox`), nunca no workspace do mapper |
| D5 | Publicação | `<raw>/<doc_type>/<raw_prefix>/<kind>` espelhado por fonte |
| D6 | `ask` do mapper | Só com `--context rag:<fonte>`, resolvido pelo registry |
| D7 | Contextos do `/rag ask` | RAG + `map,brief,skeleton,db,code` (repassados ao `/mapper ask`) |
| D8 | Dependências | Nenhuma no CLI; backend tem venv próprio |
| D9 | `--kind` | `manuals`, `tickets`, `wiki`, `schema`, `code` (estáticos no schema) |
| D10 | `serve` | Processo destacado, PID/log por fonte, stop só com `/health` confirmando |
| D11 | Alias | Nenhum (`rag:sync`, `docs:import` não voltam) |

---

## 11. Riscos

| Risco | Mitigação |
|---|---|
| RAG fora do ar quebrar `mapper ask` | Contexto `rag:<fonte>` é opcional e falha vira nota, não exceção |
| Staging crescer sem controle | `sync` espelha o destino; limpeza manual de `workspace/sources` documentada |
| Publicar em `data/raw` de um backend compartilhado | `raw_prefix` por fonte + subpasta `<kind>`; nada é removido fora do prefixo |
| `serve stop` matar processo errado | Só encerra porta cujo `/health` responde no formato do RAG |
| Config com caminho de máquina versionado | Dados da máquina só no `automate.local.json`; config versionada fica estrutural |
| Ingestão longa parecer travada | `sync_timeout` (padrão 7200s) e saída final da ingestão no resultado |
| Regressão no escopo do mapper | Testes existentes de `test_scope.py` continuam valendo; `/rag` é pack separado |

---

## 12. Aceitação

- [x] `/rag --help` lista `list`, `import`, `sync`, `search`, `serve` e `ask`.
- [x] `/rag list` funciona sem rede e mostra a fonte padrão.
- [x] `import` copia `.md`/`.txt`/`.pdf` e converte `tickets.json`.
- [x] `sync` publica no backend e dispara `main.py ingest`.
- [x] `search` consulta `/api/search` e renderiza os trechos.
- [x] `serve start|stop|status` controla o processo por fonte.
- [x] `/rag ask` combina RAG + contexto do mapper.
- [x] `mapper ask --context rag:docs` consulta o `/rag` pelo registry.
- [x] `/rag` é `read` para `list`/`search`/`ask`/`serve status` no MCP.
- [x] `python -m pytest tests -q` verde (471 testes).
- [x] README/AGENTS/plano atualizados.
