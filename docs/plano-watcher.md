# Watcher — plugin genérico de observação (clipboard e pasta)

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: **implementado** (W0–W5; `pytest tests -q` verde com 533 testes em 2026-11-30)
Relacionado: `docs/plano-mapper.md` (seção 3.2: `watch:clip`/`watch:downloads` → plugin
`watcher` genérico)
Substitui: `commands/complements/mapper_watch/` (`watch:clip`, `watch:downloads`,
removido na M2 do plano do mapper; à época, `harness_watch/`)
Baseline: `python -m pytest tests -q` verde antes da implementação

---

## 1. Objetivo

Criar o pack `/watcher` como um **observador genérico de eventos** que executa
comandos do Auto-Mate a partir de blocos `automate`. A entrega inicial cobre
duas fontes:

1. **clipboard** — observa o clipboard e executa um ou mais blocos
   `automate` novos;
2. **pasta** — observa uma pasta especificada e aplica regras aos arquivos novos
   (executar blocos do arquivo, executar um comando ou ignorar).

Critérios de sucesso:

- `/watcher` funciona sozinho: sem `/mapper`, sem Docker e sem PyYAML;
- blocos são executados com a **mesma classificação global** do MCP, sem
  autoexecução de escrita e sem shell;
- os observadores são puros (I/O injetado) e testáveis sem relógio, clipboard ou
  desktop;
- observadores de longa duração podem ser iniciados/parados sem travar a TUI;
- nenhuma dependência nova além de `pyperclip` (clipboard), isolada em
  `requirements-watcher.txt`.

---

## 2. Escopo

### 2.1 Entra

| Item | Papel |
|---|---|
| `commands/packs/watcher/` | Pack `/watcher` (um comando, subcomandos declarativos) |
| `commands/complements/watcher_core/` | Biblioteca: config, blocos, fontes, regras, executor, loop, estado e daemon |
| `commands/complements/watcher/workspace/` | Logs, PIDs, stop files e estado (gitignored) |
| `automate.json` | Seção `watcher` (estrutura) + dados da máquina no overlay local |
| `core/mcp/policy.py` | Classificação global do `/watcher` (leitura para `list`/`status`) |
| `core/result_block.py`, `mapper_core/sinks.py` | Respeitam `AUTOMATE_NO_CLIPBOARD` nos comandos filhos |
| `tui_app.py` | Registrar o sink de progresso do watcher em `_run_command` (try/except, como o mapper) |
| `requirements-watcher.txt` | `pyperclip` (somente para o observador de clipboard) |
| `tests/test_packs_watcher.py`, `tests/test_watcher_core.py` | Contrato, fontes, regras, executor, daemon |
| `.gitignore` | `commands/complements/watcher/workspace/` |

### 2.2 Não entra

| Item | Motivo |
|---|---|
| Shell, Python ou Docker arbitrários | Execução genérica é `/docker`, `/dev run` e `/dev git` |
| Patch automático, estado de tarefa, validação e lint | Pertencem a `/dev`; o watcher só dispara comandos |
| Formato YAML `harness: 1 / task:` | O contrato de blocos foi retirado com o `exec` na M3 do plano do mapper |
| Reescrita do clipboard por padrão | Todo resultado é logado; copiar de volta é opt-in e pode causar loop |
| Mover/apagar arquivos da pasta observada | Observador nunca destrói conteúdo; apenas lê e registra |
| UI nova na TUI | Usa um canal de progresso próprio (`watcher_core/progress.py`) e um hook pequeno em `_run_command`, no mesmo padrão do mapper |
| Webhooks, banco, HTTP e outras fontes | Ficam para uma fase futura; a interface de fonte já nasce extensível |
| Aliases `watch:clip` / `watch:downloads` | Regra do projeto: sem janela de alias |

---

## 3. Nome, estrutura e fronteiras

Nome do comando: **`/watcher`** (o plano do mapper já o nomeia assim). Não há
conflito com `/dev run --watch`, que é um flag do task runner.

```text
commands/packs/watcher/
  pack.py                    # PACK = PackManifest(COMMAND="watcher", ...)
  handlers/
    sources.py               # /watcher list
    clip.py                  # /watcher clip start|stop|status
    folder.py                # /watcher folder start|stop|status
    run.py                   # /watcher run (execução única)

commands/complements/watcher_core/
  config.py                  # seção watcher -> Settings/Source (sem PyYAML)
  blocks.py                  # extração e parsing dos blocos ```automate
  sources.py                 # ClipboardSource e FolderSource (poll puro)
  rules.py                   # regras da pasta: match -> action/command
  executor.py                # política + execução via CLI (subprocesso)
  loop.py                    # poll loop, stop, ciclos, dedupe, métricas
  logs.py                    # log humano + JSONL, rotação e redact
  state.py                   # estado do observador e seen.json (atômico)
  daemon.py                  # entrypoint do processo destacado
  process.py                 # start/stop/status, PID, stop file, logs
  progress.py                # sink de progresso (TUI) e stderr (foreground)
  render.py                  # mensagens e resumo

commands/complements/watcher/          # runtime do plugin
  README.md
  __init__.py
  workspace/                           # gitignored
    runs/<instancia>.{log,err.log,jsonl,pid,stop}
    state/<instancia>.json
    state/<instancia>-seen.json
```

Fronteira: `watcher_core` não importa handlers de packs nem o engine do mapper.
Para classificar e executar comandos usa apenas `core.mcp.policy`,
`core.mcp.runner` e, quando precisar de metadados de opções, `core.mcp.catalog`
(que lê manifestos, sem importar dependências pesadas). O `pack.py` importa só
`core.packs.*`; `pyperclip` e o runner são importados dentro dos handlers/fontes,
para o boot do CLI continuar leve.

Fluxo:

```text
clipboard ─┐
           ├─> Source.poll() ─> Event ─> rules ─> policy ─> CLI (subprocesso) ─> log/JSONL
pasta ─────┘
```

---

## 4. Configuração

Seção `watcher` em `automate.json` (estrutura versionada); caminhos e dados
da máquina no overlay `automate.local.json`:

```json
"watcher": {
  "default": "clip",
  "workspace": "commands/complements/watcher/workspace",
  "allow_write": false,
  "allow_destructive": false,
  "allow_commands": [],
  "redact": true,
  "timeout": 120,
  "max_chars": 20000,
  "deny_patterns": [],
  "sources": {
    "clip": {
      "type": "clipboard",
      "interval_ms": 700,
      "max_commands": 20,
      "max_chars": 200000,
      "dedupe_ttl_s": 0,
      "write_result": false
    },
    "downloads": {
      "type": "folder",
      "path": "~/Downloads",
      "interval_ms": 1000,
      "settle_ms": 1200,
      "max_chars": 200000,
      "max_commands": 20,
      "include": ["*.md", "*.txt", "*.patch", "*.diff"],
      "exclude": ["*.part", "*.crdownload", "*.tmp"],
      "include_existing": false,
      "rules": [
        {"match": "*.md", "action": "blocks"},
        {"match": "*.txt", "action": "blocks"},
        {
          "match": "*.patch",
          "action": "command",
          "command": "/dev git --root-dir . --command \"git apply {file_q}\""
        }
      ]
    }
  }
}
```

Regras:

1. `sources` é opcional. `clip` é implícito quando não há configuração; `folder`
   pode ser usado ad hoc com `--path`.
2. `sources.<nome>` é um preset; `--name <nome>` seleciona o preset e define o
   nome da instância (PID, stop file, log e estado).
3. `type` é `clipboard` ou `folder`. Novos tipos entram em `sources.py` sem
   mudar o pack.
4. `interval_ms` é o intervalo de polling (mínimo 100 ms). O observador de pasta
   usa polling com `os.scandir`/`os.walk` — sem `watchdog`, para funcionar
   também em shares de rede e ser testável sem threads.
5. `settle_ms` é o tempo mínimo de estabilidade de tamanho/mtime antes de ler um
   arquivo (evita download parcial).
6. `include`/`exclude` são globs relativos à pasta, comparados com
   `fnmatch`/`pathlib.PurePath.match`; `exclude` vence `include`.
7. `rules` é avaliado em ordem; vence a primeira regra cujo `match` casar. Sem
   regra, o padrão é `blocks`.
8. `action`: `blocks` (procura blocos no arquivo), `command` (executa `command`)
   ou `ignore`.
9. Placeholders em `command`:
   `{file}`, `{name}`, `{dir}`, `{stem}`, `{ext}`, `{mtime}` (valor bruto, para
   token inteiro) e `{file_q}`, `{dir_q}` (valor citado para embutir em um token
   maior, ex.: `git apply {file_q}`). Caminhos são absolutos.
10. `allow_write`/`allow_destructive` são os únicos interruptores de escrita.
    `false` é o padrão, mesmo que `mcp.allow_write` esteja ligado.
    `allow_commands`, quando preenchido, é uma allowlist extra de comandos/
    subcomandos.
11. `max_chars` na fonte limita a **leitura** do texto observado (clipboard ou
    arquivo); `watcher.max_chars` limita a **saída** registrada por comando.
12. `redact` é o interruptor do watcher: `true` aplica a política de
    `mcp.redact` (padrões/segredos) aos logs e ao JSONL; `false` não redige no
    watcher, mesmo que o MCP redija.
13. Caminhos de máquina (`path`) pertencem ao `automate.local.json`; o
    exemplo usa `~/Downloads`, resolvido por `os.path.expanduser`.
14. `AUTOMATE_CONFIG` continua sendo o override de caminho da config (core).

---

## 5. Formato dos blocos `automate`

````text
```automate
# comentário
/docker env list
/mapper run code:search --pattern=foo
```
````

Regras:

- só fences cujo identificador é exatamente `automate` são considerados;
- fences `automate-result` são **resultados**, não comandos, e são ignorados
  (isso evita o loop de o watcher executar a própria saída);
- uma linha por comando; linhas vazias e iniciadas por `#` são ignoradas;
- a linha precisa começar com `/`; texto solto é registrado como aviso e não
  executado (evita executar prosa colada por engano);
- não há shell: pipes, `&&`, redirecionamento e expansão de variáveis não são
  interpretados; cada linha é parseada pelo `CommandParser` do CLI;
- vários blocos no mesmo texto são concatenados na ordem de aparição;
- `max_commands` da fonte (clipboard/pasta) e `--max-commands` (run) limitam a
  quantidade por evento;
- o formato YAML antigo (`harness: 1`, `task: ...`) **não** volta; blocos agora
  são linhas de comando.

---

## 6. Contrato

```text
/watcher list [--check]

/watcher clip   start|stop|status
                [--name clip] [--interval-ms N] [--max-commands N]
                [--max-cycles N] [--foreground] [--dry-run]
                [--timeout N] [--tail N]

/watcher folder start|stop|status
                [--name <id>] [--path <dir>] [--include a,b] [--exclude a,b]
                [--settle-ms N] [--interval-ms N] [--include-existing]
                [--command "<linha>"] [--max-cycles N] [--foreground] [--dry-run]
                [--timeout N] [--tail N]

/watcher run    (--text "..." | --file <caminho> | --clipboard)
                [--dry-run] [--max-commands N]
```

Notas:

- todos os parâmetros são nomeados (kebab-case na CLI, snake_case no handler),
  conforme `docs/plano-parametros.md`;
- `--max-cycles` existe para automação e testes; `0` (padrão) significa sem
  limite;
- `--foreground` executa o loop no processo atual (TUI/terminal) e publica
  eventos pelo canal de progresso; sem ele, `start` sobe um processo destacado e
  retorna;
- `stop` sem `--name` para todas as instâncias em execução; com `--timeout`
  (padrão 15s) controla a espera antes do encerramento forçado;
- `status` sem `--name` lista todas as instâncias; com `--name`, detalha uma e
  aceita `--tail N` (padrão 20) para o fim do log;
- `folder --command` é um atalho ad hoc aplicado a todos os arquivos incluídos
  (tem precedência sobre `rules`); sem ele, valem as regras da config;
- `folder start` sem `--path` exige um preset `sources.<name>` com `path`;
  `clip start` sem preset usa os padrões;
- `run --text` sem fence trata o texto inteiro como um bloco (um comando por
  linha); `--file` faz o mesmo quando o arquivo não tem fence;
- `--dry-run` mostra cada comando, a classificação efetiva (read/write/
  destructive/denied) e o motivo, sem executar nada; no loop, combina com
  `--max-cycles 1` para uma inspeção única.

Todos os handlers devolvem `(sucesso, dados)`; `dados` inclui, conforme o
subcomando, `name`, `type`, `running`, `pid`, `log`, `processed`, `errors`,
`skipped` e `commands`.

Exemplo:

```text
/watcher list --check
/watcher clip start
/watcher folder start --name downloads --path ~/Downloads
/watcher status
/watcher folder status --name downloads --tail 50
/watcher stop
```

---

## 7. Comportamento

### 7.1 `list`

Sem rede, mostra os presets de `watcher.sources`: nome, tipo, caminho (pasta) ou
intervalo (clipboard), `allow_write`/`allow_destructive`, existência da pasta e
disponibilidade do `pyperclip`. `--check` acrescenta o estado de execução de
cada instância (PID/stop pendente) e valida os caminhos. Sem configuração, mostra
o preset implícito de clipboard e um exemplo de seção.

### 7.2 Clipboard

1. Lê o clipboard no início e guarda o hash; o conteúdo já existente **não**
   dispara execução.
2. A cada `interval_ms`, relê e compara o hash.
3. Mudou: extrai os blocos. Sem blocos, apenas atualiza o baseline.
4. Executa os comandos em ordem, um a um, com a política da seção 8.
5. Atualiza o baseline com o hash do texto **processado** (não com o clipboard
   atual): se algo novo foi copiado durante a execução, o próximo ciclo o
   processa; o CLI não escreve no clipboard durante a execução (ver seção 8).
6. Opcionalmente (`write_result: true`) copia um bloco `automate-result` com
   o resumo; esse bloco é ignorado na próxima leitura.
7. Erros de um comando não interrompem a observação; entram no log e no JSONL.
8. Falha transitória de leitura do clipboard (outro processo segurando o
   clipboard) é registrada uma vez e tentada de novo no próximo ciclo; não
   derruba o observador.

Dedupe: além do hash do clipboard, guarda hashes de blocos já executados por
`dedupe_ttl_s` (padrão `0` = desligado). Com TTL > 0, o mesmo bloco copiado de
novo dentro da janela é ignorado.

### 7.3 Pasta

1. Valida a pasta (`--path` ou preset); pasta inexistente = erro na hora de
   iniciar, não no meio do loop.
2. A cada `interval_ms`, percorre a pasta recursivamente e filtra por
   `include`/`exclude`, ignorando diretórios e extensões temporárias.
3. Ignora arquivos com `mtime` anterior ao início, salvo `--include-existing`.
4. Espera estabilidade (`settle_ms`) antes de ler; arquivo que ainda muda
   continua na fila.
5. Dedupe persistente por `path|mtime|size` em
   `state/<instancia>-seen.json`; o arquivo não é apagado nem movido.
6. Aplica a primeira regra que casar:
   - `blocks` — lê até `max_chars` e executa os blocos encontrados;
   - `command` — substitui os placeholders e executa a linha;
   - `ignore` — registra e segue.
7. Sem regra: `blocks`. Arquivo sem blocos é registrado como ignorado.
8. O workspace do próprio watcher, `.git`, `.venv`, `__pycache__` e
   `node_modules` ficam excluídos por padrão quando a pasta observada é a raiz
   do projeto.

### 7.4 `run`

Execução única, sem processo destacado:

- fonte do texto: `--text`, `--file` ou `--clipboard` (mutuamente exclusivos);
- extrai os blocos e executa com a mesma política;
- imprime um resumo por comando (status, duração e saída truncada);
- `--dry-run` não executa;
- código de saída: sucesso se todos os comandos executados tiveram sucesso;
  falha se algum falhou; nenhum bloco encontrado é sucesso com aviso.

### 7.5 Ciclo de vida (`start`/`stop`/`status`)

Modelo: **processo destacado por padrão**, `--foreground` para depuração.

- `start`:
  - valida a fonte antes de destacar (pasta existe; `pyperclip` disponível);
  - recusa se já existe PID vivo para o mesmo `--name` (idempotente: mostra o
    status atual);
  - limpa PID/stop file órfãos;
  - abre `runs/<instancia>.log` e `runs/<instancia>.err.log` em modo append;
  - sobe `python -m commands.complements.watcher_core.daemon --name <id>` com
    `cwd` na raiz do projeto, `PYTHONIOENCODING=utf-8` e, no Windows,
    `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`; no POSIX,
    `start_new_session=True` (mesmo padrão de `/rag serve start`);
  - grava o PID e o início no estado; imprime PID, tipo e caminho do log;
  - espera o daemon gravar o estado por ~1s; se ele morrer nesse intervalo,
    mostra o fim do `.err.log` e devolve falha (evita "start" que não iniciou).
- `stop`:
  - cria `runs/<instancia>.stop` (o loop checa a cada ciclo) e espera
    `--timeout`;
  - se o processo não sair, verifica se o PID ainda é o daemon do watcher
    (linha de comando contém `watcher_core.daemon`) e só então força o
    encerramento;
  - remove PID, stop file e marca o estado; parar instância já parada é sucesso.
- `status`:
  - mostra nome, tipo, estado (rodando/parado), PID, início, último evento,
    contadores (processados/erros/ignorados), stop pendente, caminhos de log e
    trecho final do log.
- `--foreground`:
  - o loop roda no processo atual e publica cada evento via
    `watcher_core.progress.set_sink` (a TUI registra um sink em `_run_command`,
    como faz com o mapper; o terminal usa `stderr`);
  - é o modo de depuração: no terminal, `Ctrl+C` encerra e limpa o estado; na
    TUI ele ocupa o worker exclusivo, então o caminho normal é o modo destacado
    + `/watcher stop`.

### 7.6 Estado e logs

- `state/<instancia>.json`: nome, tipo, PID, início, último evento, contadores e
  hash do clipboard (clipboard) ou configuração efetiva (sem segredos).
- `state/<instancia>-seen.json`: lista de chaves `path|mtime|size` (pasta),
  limitada às últimas 10.000 entradas.
- `runs/<instancia>.log`: linha humana por evento
  (`[watcher:clip] /docker env list -> ok (120 ms)`).
- `runs/<instancia>.jsonl`: um evento JSON por comando com
  `ts`, `source`, `file|hash`, `command`, `intent`, `status`, `exit_code`,
  `duration_ms`, `output` (truncado e redigido).
- Rotação simples ao passar de 5 MB: `.log`/`.jsonl` viram `.1` (mantém uma
  geração).

---

## 8. Política e segurança

Conteúdo de clipboard e de pasta é **não confiável**. O watcher não inventa uma
política nova: usa `core.mcp.policy.classify` e o mesmo fluxo de preparação de
argv do MCP.

| Intent | Comportamento |
|---|---|
| `read` | executa |
| `write` | só com `watcher.allow_write=true` |
| `destructive` | só com `watcher.allow_write=true` **e** `watcher.allow_destructive=true` |
| `denied` | nunca executa; registra o motivo |

Regras adicionais:

1. **Sem shell.** A linha é tokenizada e enviada como argv ao CLI; pipes,
   `&&`, `>` e `$VAR` não têm efeito.
2. **`--yes` não vem do bloco.** O executor remove `--yes`/`--yes=...` do argv
   do bloco e só o injeta quando a política autorizou a escrita; usa
   `core.mcp.catalog.supports` (ou `passthrough`) para não injetar em packs que
   não aceitam o flag.
3. **`--no-clipboard` é injetado** quando o subcomando aceita (ou é
   `passthrough`), para o comando filho não sobrescrever o clipboard que está
   sendo observado. Como reforço, o processo filho recebe
   `AUTOMATE_NO_CLIPBOARD=1`; `core/result_block.py` e
   `mapper_core/sinks.py` passam a respeitar essa variável.
4. **Bloqueios fixos valem para blocos**: `/docker shell`, `/dev run watch`,
   `/llm`, `/desktop` e o próprio `/watcher` não executam, mesmo com
   `allow_write`, porque são interativos, bloqueantes, recursivos ou enviam
   conteúdo para fora.
5. **Allowlist opcional.** `watcher.allow_commands` (lista de comandos/
   subcomandos) restringe ainda mais; vazio = todos os classificados.
6. **Deny patterns.** `mcp.deny_patterns` + `watcher.deny_patterns` são
   aplicados à linha completa.
7. **Timeout.** Cada comando tem `watcher.timeout` (padrão 120s); estourou,
   registra erro e segue.
8. **Redact.** Saída e logs passam por `core.security.redact.redact_text`
   (segredos + dados pessoais) quando `watcher.redact=true` (padrão).
9. **Sem escrita de volta** no clipboard por padrão (`write_result=false`).
10. **Execução isolada.** Cada comando roda em subprocesso (como no MCP), com
    `cwd` na raiz do projeto; um crash de pack não derruba o watcher.

Reaproveitamento: a preparação de argv (classificação, `--yes`,
`--no-clipboard`, deny patterns) foi replicada em `watcher_core/executor.py` com
testes de paridade. A extração para `core/mcp/execution.py` fica para quando
houver um terceiro consumidor; o comportamento observável é o mesmo do MCP.

---

## 9. Integração com o MCP

Classificação em `core/mcp/policy.py`:

```python
"/watcher": {
    "default": "denied",
    "read_when": ["list", "clip status", "folder status"],
    "write_when": ["clip stop", "folder stop"],
    "reason": "observa clipboard/pasta e executa blocos; só o usuário inicia",
}
```

- `list` e `status` são `read`;
- `stop` é `write` (exige `mcp.allow_write`);
- `start` e `run` entram em `FIXED_REASONS` (bloqueio fixo), pois um agente não
  deve iniciar um observador que executa conteúdo do clipboard/pasta sem um
  humano no loop; o bloqueio cobre `clip start`, `folder start` e `run`;
- o watcher em si não consulta o MCP: usa as funções puras de política.

---

## 10. Dependências

| Dependência | Onde | Motivo |
|---|---|---|
| `pyperclip>=1.8` | `requirements-watcher.txt` | Ler o clipboard no Windows/macOS/Linux |
| stdlib (`os`, `json`, `hashlib`, `fnmatch`, `subprocess`) | `watcher_core` | Polling, estado, dedupe e execução |

- `requirements-watcher.txt` entra em `requirements-all.txt`.
- `watchdog` já é dependência base, mas **não** é usado no observador (polling é
  mais simples, cross-platform e testável).
- Sem PyYAML/sqlglot.
- Em host sem clipboard (SSH/headless), `clip` falha com mensagem clara e dica
  de instalação; `folder` continua funcionando.

---

## 11. Testes

`tests/test_watcher_core.py`:

- `blocks.py`: fences válidos/inválidos, `automate-result` ignorado,
  comentários, linha sem `/`, múltiplos blocos e limite de comandos;
- `sources.py`: `ClipboardSource` com leitor injetado (sem clipboard real);
  `FolderSource` com `listdir`/`stat` injetados, settle, exclude, include,
  `include_existing` e dedupe;
- `rules.py`: primeira regra vence, `blocks`/`command`/`ignore`, placeholders e
  `{file_q}`;
- `state.py`: gravação atômica, leitura de seen e limite de entradas;
- `loop.py`: stop file, `max_cycles`, erro não derruba o loop;
- `process.py`: start/stop/status com `Popen`/PID falsos, PID órfão e stop
  idempotente.

`tests/test_packs_watcher.py`:

- `/watcher --help` lista os quatro subcomandos;
- validação de parâmetros (`missing_required`, opções desconhecidas);
- `list` sem config e com config;
- `run --text`/`--file`/`--clipboard` com `pyperclip` falso;
- `--dry-run` não executa;
- política: read executa; write bloqueado; write liberado injeta `--yes`;
  destructive exige os dois flags; denied nunca executa;
- injeção de `--no-clipboard` e `AUTOMATE_NO_CLIPBOARD`;
- `folder start` com caminho inexistente falha na hora;
- `stop` de instância inexistente é sucesso.

`tests/test_mcp_policy.py` e `tests/test_packs_commands.py`:

- intents do `/watcher` (`list`/`status` read, `stop` write, `start`/`run`
  denied por bloqueio fixo);
- `/help` inclui o `/watcher` e `PACKS` ganha `/watcher`.

Nenhum teste depende de clipboard real, relógio real ou thread: as fontes
recebem `read`, `now`, `sleep` e `scandir` injetados.

---

## 12. Fases

### W0 — Plano (este documento)

- [x] Escopo, estrutura, config, formato de bloco, contrato, comportamento,
  política e fases.
- Critério: nenhuma alteração de código.

### W1 — Núcleo

- [x] `watcher_core/config.py`, `blocks.py`, `state.py`, `sources.py`.
- [x] `requirements-watcher.txt` e `.gitignore` do workspace.
- [x] Testes unitários das fontes e dos blocos.
- Critério: `FolderSource` e `ClipboardSource` funcionam com I/O injetado; sem
  clipboard real nos testes.

### W2 — Execução e política

- [x] `watcher_core/executor.py` com classificação, `--yes`/`--no-clipboard`,
  deny patterns, timeout e redact.
- [x] Fluxo equivalente ao MCP com teste de paridade (a extração de
  `core/mcp/execution.py` ficou para depois; não foi necessária).
- [x] Classificação do `/watcher` em `core/mcp/policy.py` + bloqueios fixos de
  `start`/`run`.
- [x] `AUTOMATE_NO_CLIPBOARD` em `core/result_block.py` e
  `mapper_core/sinks.py`.
- [x] Handler `/watcher run` + `--dry-run`.
- Critério: `run --text` executa blocos de leitura, bloqueia escrita por padrão e
  nunca chama shell.

### W3 — Ciclo de vida e handlers

- [x] `watcher_core/loop.py`, `process.py`, `daemon.py`.
- [x] Handlers `list`, `clip`, `folder` (`start|stop|status`).
- [x] `watcher_core/progress.py` + hook em `tui_app._run_command` para
  `--foreground`.
- Critério: `start` sobe processo destacado, `status` mostra PID/log e `stop`
  encerra de forma limpa; a TUI permanece utilizável.

### W4 — Integração e documentação

- [x] Seção `watcher` no `automate.json` + exemplo no README.
- [x] `requirements-all.txt`.
- [x] `AGENTS.md`, `README.md` e `commands/complements/watcher/README.md`.
- Critério: `/help` lista `/watcher`; MCP classifica corretamente; `pytest
  tests -q` verde.

### W5 — Endurecimento e smoke

- [x] Settle, exclusões padrão, dedupe com TTL, rotação de log.
- [x] Teste manual: copiar um bloco `/help` e ver o evento no log; criar um
  `.md` na pasta observada e ver a execução.
- [x] Teste manual: `--dry-run`, `stop`, `status`, instância duplicada e PID
  órfão.
- Critério: nenhum auto-disparo, nenhum arquivo apagado/movido, logs redigidos.

---

## 13. Riscos

| Risco | Mitigação |
|---|---|
| Loop de auto-execução no clipboard | Hash do conteúdo, `automate-result` ignorado, `--no-clipboard`/`AUTOMATE_NO_CLIPBOARD` e `write_result=false` por padrão |
| Bloco não confiável executar escrita/destrutivo | Política global com `allow_write`/`allow_destructive=false`; `--yes` removido do bloco; allowlist e deny patterns |
| Bloco conter shell ou comando interativo | Sem shell; bloqueios fixos para `/docker shell`, `/dev run watch`, `/llm`, `/desktop` e `/watcher` |
| TUI travada por observador infinito | Processo destacado por padrão; `--foreground` só para depuração; `stop` por arquivo |
| `stop` matar processo errado (PID reaproveitado) | Stop file primeiro; só força após validar a linha de comando do PID (`watcher_core.daemon`) |
| Arquivo parcial de download | `settle_ms`, exclusão de `.part`/`.crdownload`/`.tmp` |
| Executar o mesmo arquivo duas vezes | Chave `path+mtime+size` persistida; dedupe opcional por TTL para blocos |
| Logs crescerem sem limite | Rotação em 5 MB, saída truncada e `status --tail` |
| Dados pessoais nos logs | `redact_text` por padrão |
| `pyperclip` ausente/headless | Erro claro no `start` de `clip`; `folder` independente |
| Placeholders injetarem argumentos | Substituição por token; `{file_q}` para contextos embutidos; sem shell |
| Config com caminho de máquina versionado | Caminhos só no `automate.local.json` |
| Divergência entre política do MCP e do watcher | `core/mcp/execution.py` compartilhado ou teste de paridade |
| Código alterado com daemon rodando | Estado/log registram versão; `stop`/`start` após mudanças |

---

## 14. Decisões

| # | Decisão | Escolha |
|---|---|---|
| D1 | Nome do pack | `/watcher` (genérico), não `/watch` nem `watch-*` |
| D2 | Formato dos blocos | Linhas de comando do CLI dentro de fence `automate`; sem YAML |
| D3 | Modelo de execução | Processo destacado por padrão; `--foreground` para depuração |
| D4 | Observação de pasta | Polling stdlib; regras `blocks`/`command`/`ignore`; padrão `blocks` |
| D5 | Escrita | Desligada por padrão; `--yes` só injetado após autorização |
| D6 | Reuso da política | Fluxo replicado no executor com testes de paridade; extração de `core/mcp/execution.py` adiada |
| D7 | Resultado no clipboard | Desligado por padrão; `write_result` opt-in |
| D8 | Dedupe | Clipboard por hash/TTL; pasta por `path+mtime+size` |
| D9 | Dependências | `pyperclip` só no requirements do watcher; polling sem `watchdog` |
| D10 | MCP | `list`/`status` read; `stop` write; `start`/`run` denied fixo |
| D11 | Múltiplas pastas | `--name` por instância, com presets em `watcher.sources` |
| D12 | Aliases | Nenhum (`watch:clip`/`watch:downloads` não voltam) |
| D13 | Arquivos observados | Nunca mover/apagar; apenas ler e registrar |

---

## 15. Aceitação

- [x] `/watcher --help` lista `list`, `clip`, `folder` e `run`.
- [x] `/watcher list` funciona sem config (clip implícito) e com presets.
- [x] `clip start` observa o clipboard, ignora o conteúdo inicial e executa
  apenas blocos `automate` novos.
- [x] Um texto com dois blocos executa os dois comandos, em ordem, com limite.
- [x] `automate-result` no clipboard não é executado.
- [x] `folder start --path <dir>` detecta arquivo novo após `settle_ms`, aplica
  a regra e não apaga/move o arquivo.
- [x] Arquivo já existente só é processado com `--include-existing`.
- [x] Regra `command` substitui placeholders e passa pela política.
- [x] Bloco de escrita é bloqueado sem `watcher.allow_write`; liberado, recebe
  `--yes` apenas quando suportado.
- [x] `/docker shell`, `/dev run watch`, `/llm`, `/desktop` e `/watcher` nunca
  executam em blocos.
- [x] Nenhum comando filho sobrescreve o clipboard observado.
- [x] `start` retorna com PID/log; `status` mostra o estado; `stop` encerra.
- [x] `--foreground` publica no `RichLog` da TUI; no terminal, `Ctrl+C` encerra
  e limpa o estado.
- [x] `run --text`, `--file`, `--clipboard` e `--dry-run` funcionam.
- [x] MCP: `list`/`status` read, `stop` write, `start`/`run` denied fixo.
- [x] `python -m pytest tests -q` verde (533 testes).
- [x] `AGENTS.md`, `README.md` e `commands/complements/watcher/README.md`
  atualizados.
