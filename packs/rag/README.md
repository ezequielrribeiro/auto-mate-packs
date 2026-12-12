# /rag

RAG local de documentos do Auto-Mate: ingestão de `.md`/`.pdf`, chunking,
índice híbrido (BM25 + embeddings) e busca de trechos relevantes. O motor roda
no processo do CLI; não há backend HTTP, `serve`, FastAPI, LLM nem projeto
externo. O pack é independente do `/mapper` e do `/brain`.

Código derivado de [`local-rag-system`](https://github.com/ezequielrribeiro/local-rag-system)
(MIT, `Copyright (c) 2026 ezequielrribeiro`); veja
`src/LICENSE.local-rag-system`.

## Instalação

```powershell
/pack install --ref packs/rag
```

O `/pack install` instala as dependências no interpretador do CLI. O primeiro
`/rag ingest` baixa o modelo de embedding configurado (padrão `BAAI/bge-m3`).

## Configuração

Seção `rag` no `automate.json`/`automate.local.json`; todas as chaves de fonte
são opcionais:

```json
{"rag": {
  "default": "docs",
  "workspace": "C:\\dados\\rag",
  "embedding": {"model": "BAAI/bge-m3", "device": "cpu"},
  "ingestion": {"chunk_size": 512, "chunk_overlap": 64, "table_max_size": 4000},
  "sources": {"docs": {
    "purpose": "manuais e tickets",
    "raw_prefix": "docs",
    "doc_types": {"manuals": "user", "tickets": "support", "wiki": "tech"}
  }}
}}
```

Sem `data`, os dados ficam em
`%LOCALAPPDATA%\automate\workspace\rag\sources\<fonte>\data\{raw,processed,vector_db}`.
Configs antigas com `api`/`path`/`python`/`raw`/`inbox`/`serve` são rejeitadas;
reimporte/reindexe os documentos.

## Comandos

```text
/rag list    [--check]
/rag import  --path <caminho> [--source <fonte>] [--kind manuals|tickets|wiki]
/rag ingest  [--source <fonte>] [--full]
/rag search  --query <texto> [--source <fonte>] [--top-k <n>] [--doc-type auto|user|tech|support] [--json] [--clipboard]
/rag reset   [--source <fonte>] [--yes]
```

- `import` copia para `raw/<doc_type>/<prefix>/<kind>`; tickets JSON viram
  Markdown. Formatos: `.md` e `.pdf`.
- `ingest` é incremental por hash; `--full` refaz. `list`/`reset` funcionam sem
  as dependências do motor.
- `search` usa BM25 + embeddings com RRF e roteamento por domínio. Sem
  `--json`, imprime apenas o bloco `automate-result` com os trechos
  renderizados (mesmo formato do `/mapper`); `--json` imprime JSON puro;
  `--clipboard` copia o bloco para o clipboard.
- `reset --yes` remove índice/processed; **não** apaga `raw`.
- Os demais comandos emitem `automate-result` com `details:`.
