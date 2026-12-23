# /rag

RAG local de documentos `.md`/`.pdf`: ingestão, chunking, índice híbrido (BM25 +
embeddings) e busca de trechos relevantes. O motor (`automate_pack_rag`) roda no
processo do CLI — sem backend HTTP, `serve`, FastAPI ou LLM externo.

```powershell
/pack install --ref packs/rag
```

O `/pack install` instala as dependências no interpretador do CLI; o primeiro
`/rag ingest` baixa o modelo de embedding configurado (padrão `BAAI/bge-m3`).

Código derivado de [`local-rag-system`](https://github.com/ezequielrribeiro/local-rag-system)
(MIT, `Copyright (c) 2026 ezequielrribeiro`); veja `src/LICENSE.local-rag-system`.

## Store

```text
<state_dir>/workspace/rag/sources/<fonte>/data/
  raw/          # cópias dos documentos importados
  processed/    # Markdown convertido e chunkado
  vector_db/    # índice híbrido (chunks.json, embeddings.npy, metadata.json)
```

O índice é persistido em **JSON** (`chunks.json`), sem `pickle`; o corpus
tokenizado do BM25 é derivado dos chunks ao carregar. Índices antigos (com
`chunks.pkl`) são tratados como ausentes e pedem `/rag ingest --full`.

`<state_dir>` é `%LOCALAPPDATA%\automate` por padrão (`AUTOMATE_HOME` troca).

## Comandos

```text
/rag list [--check]
/rag import --path <caminho> [--source <fonte>] [--kind manuals|tickets|wiki] [--sync]
/rag ingest [--source <fonte>] [--full]
/rag search --query <texto> [--source <fonte>] [--top-k <n>]
            [--doc-type auto|user|tech|support] [--json] [--clipboard]
/rag reset [--source <fonte>] [--yes] [--purge-raw]
```

- `import` copia para `raw/<doc_type>/<prefix>/<kind>`; tickets JSON viram
  Markdown. Formatos aceitos: `.md` e `.pdf`. `--sync` remove do destino o que
  não existe mais na origem. Anexos de tickets só são copiados se forem
  caminhos relativos dentro da pasta de origem (caminhos absolutos e `..` são
  ignorados).
- `ingest` é incremental por hash; `--full` refaz. Arquivo que falha ao ler ou
  chunkar não entra no manifesto (`failed` no resultado), mantém os chunks
  antigos e é tentado de novo no próximo ingest. `list`/`reset` funcionam sem
  as dependências do motor. `list`/`search` não criam diretórios.
- `search` usa BM25 + embeddings com RRF e roteamento por domínio. Sem `--json`,
  imprime só o bloco `automate-result` com os trechos renderizados; `--json`
  imprime JSON puro; `--clipboard` copia o bloco.
- `reset --yes` remove índice e `processed`; **não** apaga `raw` — com
  `--purge-raw` remove também os documentos de `raw`.

## Configuração

Seção `rag` no `automate.json`/`automate.local.json`; as chaves de fonte são
opcionais:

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

Sem `workspace`, os dados ficam em
`<state_dir>/workspace/rag/sources/<fonte>/data/{raw,processed,vector_db}`.
Configs antigas com `api`/`path`/`python`/`raw`/`inbox`/`serve` são rejeitadas;
reimporte/reindexe os documentos.

## Fluxo com agente

```text
/rag import --path C:/docs/manuais --source docs --kind manuals
/rag ingest --source docs
/rag search --query "regra de devolução" --source docs --top-k 5 --json
```
