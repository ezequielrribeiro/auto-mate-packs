# /rag — RAG local de documentos

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: **implementado** (motor in-process; testes sem rede com embedder fake).

## Objetivo

O pack `/rag` é o próprio motor de busca documental: ingestão de `.md`/`.pdf`,
chunking Markdown/PDF, índice híbrido BM25 + embeddings, roteamento por domínio
e retorno dos trechos relevantes. Não há geração LLM, `serve`, FastAPI,
backend externo nem dependência de `/mapper`/`/brain`. O código deriva de
[`local-rag-system`](https://github.com/ezequielrribeiro/local-rag-system)
(commit `8155b780`, MIT).

## Estrutura

```text
packs/rag/
  automate-pack.json      # runtime uv, requirements, skill automate-rag
  src/requirements.txt    # deps instaladas por /pack install
  src/automate_pack_rag/
    pack.py               # list/import/ingest/search/reset
    core/                 # sources, chunkers, pipeline, incremental, index,
                          # lock, embedding, vector_store, service, search,
                          # router, output, render
    handlers/             # um handler por subcomando
  skills/automate-rag/    # skill publicada pelo pack
```

## Configuração

Seção `rag` em `automate.json` (`rag.default`, `workspace`, `top_k`,
`embedding`, `ingestion`, `sources`). Cada fonte tem `purpose`, `data`
(opcional), `raw_prefix` e `doc_types`; os defaults de `doc_types` são
`manuals→user`, `tickets→support`, `wiki→tech`. Dados e índice ficam no state
dir do pack (`workspace/sources/<fonte>/data`).

## Comportamento

- `import` copia para `raw/<doc_type>/<prefix>/<kind>` e converte tickets JSON.
  Apenas `.md` e `.pdf` são indexáveis.
- `ingest` varre `raw/{user,tech,support}`, chunkifica, gera embeddings e
  persiste `chunks.pkl`, `embeddings.npy`, `tokenized_corpus.pkl`,
  `metadata.json` e `ingest-manifest.json`; incremental por SHA-256, com lock
  por fonte.
- `search` carrega o índice (cache por processo, recarga por mtime), aplica
  filtro de domínio antes do corte e RRF (`k=60`, `alpha=0.5`). Sem `--json`
  imprime apenas o bloco `automate-result` com os trechos renderizados (formato
  do `/mapper`); `--json` imprime JSON puro; `--clipboard` copia o bloco para o
  clipboard.
- `list`/`reset` são stdlib-only e funcionam sem o motor instalado.
- `--json` é JSON puro; os demais comandos emitem `automate-result` com
  `details:`.

## Dependências

`langchain-text-splitters`, `pypdf`, `sentence-transformers`, `rank-bm25`,
`numpy`; nenhuma dependência de FastAPI/uvicorn/requests/LLM. O lockfile é
atualizado por `uv lock`.

## Verificação

```powershell
uv sync --all-packages
uv run python -m pytest tests/rag tests/test_packs_rag.py -q
uv run python -m pytest tests -q
```

No core: `uv run python -m pytest tests/test_mcp_policy.py -q`. Os testes usam
`FakeEmbedder` e não baixam modelo nem acessam rede.
