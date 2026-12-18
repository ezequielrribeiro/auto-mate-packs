# /watcher

Observadores de clipboard e de pasta que executam comandos quando um bloco
`automate` aparece. O pack é `automate_pack_watcher`; sem `--foreground` o
observador roda em daemon.

```powershell
/pack install --ref packs/watcher
```

## Store

```text
<state_dir>/workspace/watcher/workspace/
  runs/<nome>.pid        # PID do daemon
  runs/<nome>.log        # saída (+ <nome>.err.log e <nome>.jsonl)
  state/<nome>.json      # estado e <nome>-seen.json
```

`<state_dir>` é `%LOCALAPPDATA%\automate` por padrão (`AUTOMATE_HOME` troca); o
workspace pode ser trocado em `watcher.workspace`.

## Comandos

```text
/watcher list [--check]
/watcher clip start [--name <nome>] [--interval-ms <ms>] [--max-commands <n>]
                    [--max-cycles <n>] [--foreground] [--dry-run]
/watcher clip stop [--name <nome>] [--timeout <segundos>]
/watcher clip status [--name <nome>] [--tail <linhas>]
/watcher folder start [--name <nome>] [--path <dir>] [--include <globs>]...
                      [--exclude <globs>]... [--settle-ms <ms>] [--interval-ms <ms>]
                      [--include-existing] [--command <linha>] [--max-cycles <n>]
                      [--foreground] [--dry-run]
/watcher folder stop [--name <nome>] [--timeout <segundos>]
/watcher folder status [--name <nome>] [--tail <linhas>]
/watcher run [--text <texto>] [--file <caminho>] [--clipboard] [--dry-run]
             [--max-commands <n>]
```

`start` sem `--foreground` sobe em daemon (imprime PID e caminho do log) e
`--dry-run` observa e classifica os blocos sem executar nada. `run` executa um
bloco avulso, de texto, arquivo ou clipboard.

## Configuração

```json
{
  "watcher": {
    "default": "downloads",
    "workspace": "C:/dados/watcher",
    "allow_write": true,
    "allow_destructive": false,
    "redact": true,
    "timeout": 120,
    "sources": {
      "clip": {
        "type": "clipboard",
        "interval_ms": 700,
        "max_commands": 20
      },
      "downloads": {
        "type": "folder",
        "path": "~/Downloads",
        "interval_ms": 1000,
        "include": ["*.md", "*.txt"],
        "exclude": ["*.tmp"],
        "rules": [{"match": "deploy", "action": "run", "command": "/docker env start --env dev"}]
      }
    }
  }
}
```

Cada fonte aceita `type` (`clipboard` ou `folder`), `path`, `interval_ms`,
`include`, `exclude` e `rules` (`match`/`action`/`command`); o núcleo ainda lê
`default`, `workspace`, `allow_write`, `allow_destructive`, `redact` e
`timeout`.

## Fluxo com agente

O agente publica no clipboard um fence `automate` com um comando por linha:

````text
```automate
/mapper run code:brief --table tb_veiculos
/mapper run code:read --file app/models/veiculo.php
```
````

O watcher executa cada comando do bloco e grava o desfecho no log da instância.
Cada linha passa pela mesma política global do MCP (`read` direto; `write` só
com `watcher.allow_write`; `destructive` com `watcher.allow_write` **e**
`watcher.allow_destructive`; `denied` nunca). Se o redact falhar, a saída é
omitida em vez de devolvida crua.
