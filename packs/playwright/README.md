# /playwright

Interface para o [`playwright-cli`](https://github.com/microsoft/playwright-cli):
abre browser, tira snapshots com refs, interage com a página, inspeciona rede e
console, grava trace/vídeo e devolve tudo em bloco `automate-result`.

```powershell
/pack install --ref packs/playwright
/playwright install
/playwright doctor
```

O `playwright-cli` é instalado via **npm** (`@playwright/cli`). O pack não tem
dependências Python extras; Node.js >= 20 e npm são pré-requisitos.

## Instalação e verificação

```text
/playwright install [--check-only] [--force] [--version <semver>]
                    [--browser <nome>]... [--skip-browsers] [--global]
                    [--with-deps]
/playwright doctor [--browser <nome>]... [--verbose]
/playwright version [--verbose]
```

- Por padrão o npm instala em um prefixo local do pack:
  `<state_dir>/workspace/playwright/npm`. Nada é alterado no npm global.
- `--global` usa `npm install -g @playwright/cli@<versão>`. Uma instalação
  local existente no prefixo do pack tem precedência sobre a global.
- `--force` reinstala/atualiza; `--version` fixa uma versão (padrão `latest`).
- Browsers ausentes são instalados com `playwright-cli install-browser`
  (padrão `chromium`, ou `playwright.browsers`).
- `doctor` é somente leitura e valida Node >= 20, npm, CLI ativo (local/global),
  versão e diretórios dos browsers (via `install-browser --dry-run`).
- `--check-only` valida o ambiente sem instalar nada.

## Executar comandos do playwright-cli

Todos os comandos conhecidos podem ser chamados direto:

```text
/playwright open https://exemplo.com --headed
/playwright snapshot
/playwright find "Entrar"
/playwright click e15
/playwright fill e8 "meu@email.com" --submit
/playwright screenshot --full-page --filename=home.png
/playwright console error
/playwright requests --filter="/api/.*"
/playwright close
```

O escape `run` encaminha argumentos crus (incluindo opções globais antes do
comando e comandos ainda não catalogados):

```text
/playwright run -s=demo --raw goto https://exemplo.com
/playwright run install --skills
/playwright commands
/playwright commands --command click
/playwright help-command click
/playwright list --json
```

> `/playwright install` é o bootstrap do pack (npm + ambiente). Para o comando
> `install` do próprio playwright-cli use `/playwright run install ...`.

O dispatcher do Auto-Mate intercepta `--help`/`-h`/`help`; use
`/playwright commands` ou `/playwright help-command <comando>` para ver a ajuda
do playwright-cli.

## Retorno (`automate-result`)

Toda execução imprime um bloco `automate-result`:

- `task: playwright:<comando>` (ex.: `playwright:goto`, `playwright:snapshot`)
- `status: success|error`, `exit_code` do playwright-cli (124 em timeout, 127 sem CLI)
- `summary` curto (`goto: ok` ou o primeiro erro)
- `details`: saída completa do playwright-cli (snapshots, diffs, JSON/raw quando pedido)
- `artifacts`: caminhos absolutos de arquivos criados/alterados (snapshots,
  screenshots, PDFs, traces, vídeos)
- `truncated`/`[truncado: ...]` quando a saída passa de `playwright.max_chars`

O output continua dentro do bloco mesmo com `--json` ou `--raw` no CLI.

## Sessões e artefatos

- As sessões são as do playwright-cli: `-s=<nome>`, `--session <nome>` ou
  `PLAYWRIGHT_CLI_SESSION`; `list`, `close-all`, `kill-all` funcionam direto.
- O `cwd` atual é preservado, então as sessões são as do workspace corrente.
- Saídas automáticas vão para `<state_dir>/workspace/playwright/output/<slug>/`
  via `PLAYWRIGHT_MCP_OUTPUT_DIR` (evita `.playwright-cli/` no repositório).
  Um `PLAYWRIGHT_MCP_OUTPUT_DIR` já definido no ambiente ou
  `playwright.output_dir` no config tem precedência.
- `--filename=<arquivo>` explícito continua sendo resolvido no diretório atual.

## Política MCP (opcional)

Quando o MCP está configurado, a política global (`mcp`) classifica o
`/playwright` pelo **comando efetivo** — mesmo quando ele vem depois de `run`
ou de opções globais (`-s`, `--session`, `--config`):

- `read` (executa direto): `list`, `snapshot`, `find`, `console`, `requests`,
  `route-list`, `tab-list`, `config-print`, `doctor`, `version`, `commands`,
  `help-command`. Se houver `--filename`, o comando vira `write` (grava arquivo).
- `denied` (nunca executa): `request`, `request-headers`, `request-body`,
  `response-headers`, `response-body`, `cookie-list`, `cookie-get`,
  `localstorage-list`, `localstorage-get`, `sessionstorage-list`,
  `sessionstorage-get`, `state-save`, `state-load`, `run-code`.
- `destructive` (exige `mcp.allow_destructive`): `eval`, `delete-data`,
  `close-all`, `kill-all`, `install`, `install-browser`, `cookie-set`,
  `cookie-delete`, `cookie-clear`, `localstorage-set/delete/clear`,
  `sessionstorage-set/delete/clear`, `route`, `unroute`, `network-state-set`.
- Demais comandos (`open`, `goto`, `click`, `fill`, `screenshot`…) são `write`.

Exemplos: `/playwright run eval "1+1"` é `destructive` e
`/playwright run cookie-list` é `denied` — o prefixo `run` não esconde o
comando. Para liberar algo, use `mcp.commands` no `automate.json`.

## Configuração

Seção `playwright` opcional no `automate.json`/`automate.local.json`:

```json
{
  "playwright": {
    "version": "latest",
    "browsers": ["chromium"],
    "install_dir": null,
    "output_dir": null,
    "timeout_ms": 120000,
    "install_timeout_ms": 1800000,
    "max_chars": 12000,
    "session": null,
    "node": null,
    "npm": null,
    "cli": null
  }
}
```

- `timeout_ms`: timeout por comando (`0` desabilita).
- `install_timeout_ms`: timeout de `npm install`/`install-browser`.
- `max_chars`: orçamento de `details` no bloco.
- `session`: valor padrão de `PLAYWRIGHT_CLI_SESSION` (se não houver no ambiente).
- `node`, `npm`, `cli`: caminhos explícitos para diagnóstico/override.

## Store

```text
<state_dir>/workspace/playwright/
  npm/                 # @playwright/cli instalado via npm (prefixo local)
  output/<slug>/       # snapshots/screenshots/vídeos/traces automáticos
```

`<state_dir>` é `%LOCALAPPDATA%\automate` (`AUTOMATE_HOME` troca).
