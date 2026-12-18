---
name: automate-playwright
description: Automatizar e inspecionar uma aplicação no browser com o playwright-cli através do pack /playwright do Auto-Mate (open, snapshot, click, fill, screenshots, rede, console, sessões e artefatos no bloco automate-result).
---

# Playwright via Auto-Mate

Use quando a tarefa envolver abrir uma aplicação no browser, reproduzir um
fluxo de UI, capturar screenshots/snapshots, investigar console/rede ou gravar
trace/vídeo. O motor é o `playwright-cli` (npm), encapsulado pelo `/playwright`.

## Antes de começar

1. Verifique o ambiente: `/playwright doctor` (somente leitura).
2. Se faltar CLI ou browser, rode `/playwright install` (pede confirmação em
   contexto de escrita; instala Node/npm via prefixo local do pack).
3. Use o `/mapper` para localizar rotas, telas, componentes e endpoints da
   aplicação antes de navegar: `/mapper run code:search --pattern <regex>`,
   `/mapper run code:brief --path <arquivo>`.

## Execução

```text
/playwright open <url>                    # headless por padrão; --headed abre janela
/playwright snapshot [--depth=N]          # gera refs e1, e2... para interagir
/playwright find <texto>                  # busca no snapshot sem baixar tudo
/playwright click <ref> | fill <ref> <texto> | press <tecla>
/playwright goto <url> | go-back | reload
/playwright screenshot [--filename=<arq>] [--full-page]
/playwright console error                 # console da página
/playwright requests --filter=<regex>     # rede desde o load
/playwright close                         # encerra o browser
```

- Todo comando conhecido funciona direto: `/playwright <comando> [args]`.
- Para opções globais antes do comando ou comandos futuros:
  `/playwright run [-s=<sessao>] [--raw|--json] <comando> [args]`.
- Sessões: `-s=<nome>` / `--session <nome>` (ou `PLAYWRIGHT_CLI_SESSION`);
  `/playwright list` lista as sessões do workspace.
- Ajuda do CLI: `/playwright commands [--command <nome>]` ou
  `/playwright help-command <comando>` (`--help` direto é interceptado pelo
  Auto-Mate).
- O `cwd` atual é o workspace: rode do diretório do projeto.

## Política (MCP opcional)

No CLI os comandos rodam direto (com a aprovação de escrita da skill). Com MCP
configurado, a política `mcp` classifica pelo comando efetivo, inclusive após
`run` ou opções globais (`-s`, `--session`, `--config`):

- `read`: `list`, `snapshot`, `find`, `console`, `requests`, `route-list`,
  `tab-list`, `doctor`, `version`, `commands`, `help-command` (com
  `--filename` viram `write`).
- `denied`: `request*`, `response-*`, `cookie-list/get`, `localstorage-list/get`,
  `sessionstorage-list/get`, `state-save`, `state-load`, `run-code`.
- `destructive`: `eval`, `delete-data`, `close-all`, `kill-all`, `install`,
  `install-browser`, mutações de cookies/storage e de rede (`route`, `unroute`).

Se um comando for negado, não tente contornar com `run`: peça ao usuário para
liberar em `mcp.commands` ou execute o fluxo pelo CLI com aprovação.

## Resultado

O retorno vem em bloco `automate-result` (`details:` tem a saída do
`playwright-cli`, mesmo com `--json`/`--raw`; `artifacts:` lista snapshots,
screenshots/PDFs/traces/vídeos gerados). `[truncado: ...]` pede refino com
`find`, `--depth`, `--filename` ou aumentar `playwright.max_chars`.

Fluxo típico: `open` → `snapshot`/`find` → ação com `ref` → conferir o snapshot
de retorno → `screenshot` para evidência → `close` ao terminar.
