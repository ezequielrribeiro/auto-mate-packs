---
name: automate-rag
description: Consultar a base RAG local de documentos do Auto-Mate (/rag) para importar, indexar e recuperar trechos relevantes de manuais, PDFs, wikis e tickets.
---

# RAG local de documentos

Use esta skill quando a tarefa envolver buscar conteúdo já ingerido no
Auto-Mate. O motor roda dentro do próprio CLI; não há backend HTTP nem projeto
externo. O `/rag` é independente do `/mapper` e do `/brain`.

## Execução (CLI, sem MCP)

Execute pelo wrapper da skill principal `automate`
(`python <AUTOMATE_SKILL>/scripts/mate.py /rag ...`, ver `../automate`) ou por
`auto-mate /rag ...` com `AUTOMATE_NO_CLIPBOARD=1`. Com MCP configurado,
`automate_execute({ command: "/rag <sub>", params: {...} })` é equivalente.
O resultado vem em um bloco `automate-result`; o payload está em `details:`.

## Resolver a fonte

1. Precedência: `--source` → `rag.default` → única fonte configurada.
2. Com várias fontes e sem default, rode `/rag list` e **peça** a fonte; não
   adivinhe.
3. Dados em
   `%LOCALAPPDATA%\automate\workspace\rag\sources\<fonte>\data\{raw,processed,vector_db}`
   (ou em `rag.sources.<fonte>.data`).

## Fluxo

1. `/rag list` — fontes, índice, modelo e caminhos.
2. `/rag import --path <dir> --kind manuals|tickets|wiki [--sync]` — copia
   documentos para `raw/<doc_type>/<prefix>/<kind>`; `--sync` remove do destino
   o que não existe mais na origem.
3. `/rag ingest [--source <fonte>]` — incremental por hash; `--full` refaz.
4. `/rag search --query "..." --source <fonte> [--top-k N] [--doc-type auto|user|tech|support]`
   — sem `--json`, devolve o bloco `automate-result` com os trechos
   renderizados; `--json` devolve JSON puro; `--clipboard` copia o bloco.

Formatos aceitos: `.md` e `.pdf`; tickets JSON viram Markdown no `import`
(anexos só são copiados se forem caminhos relativos dentro da pasta de origem).
`--json` imprime somente JSON (sem bloco). `[truncado: ...]` pede refino de
`--top-k`.

## Frescor

- `ingest` é incremental por hash; arquivos removidos saem do índice. Arquivo
  que falha não é marcado como indexado (`failed` no resultado): os chunks
  antigos ficam e ele é tentado de novo no próximo `/rag ingest`.
- O índice é `chunks.json` + `embeddings.npy` (JSON, sem `pickle`); índice
  ausente/corrompido ou antigo (`chunks.pkl`) → `/rag ingest --source <fonte>`
  (ou `--full`).
- Trocar `rag.embedding.model` exige `ingest --full`; o `search` avisa.
- `list --check` mostra o estado do índice.

## Escritas e segurança

- `import`, `ingest` e `reset` são escritas; peça aprovação.
- `reset` exige `--yes` e **não** apaga `raw`; só índice/processed. Use
  `--purge-raw` para remover também os documentos de `raw`.
- `list` e `search` não criam diretórios vazios; `load_sources` só calcula os
  caminhos.
- Não edite `vector_db/` nem `processed/` à mão; use os comandos.

## Exemplos

```text
/rag list --check
/rag import --path C:\docs\manual --kind manuals --source docs
/rag ingest --source docs
/rag search --query "como alterar a senha" --source docs --top-k 5
/rag search --query "como alterar a senha" --source docs --json
/rag search --query "como alterar a senha" --source docs --clipboard
/rag reset --source docs --yes
```
