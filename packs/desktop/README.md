# /desktop

Apps, tasks e métricas do desktop no Windows. O pack (`automate_pack_desktop`)
declara `platform: win32` e move janelas entre desktops virtuais pelo
`VirtualDesktop11.exe`, baixado no state dir.

```powershell
/pack install --ref packs/desktop
```

## Store

```text
<state_dir>/workspace/desktop/
  tasks.json                     # tasks iniciadas/retomadas
  bin/VirtualDesktop11.exe       # binário do desktop virtual
```

`<state_dir>` é `%LOCALAPPDATA%\automate` por padrão (`AUTOMATE_HOME` troca).

## Comandos

```text
/desktop apps [--app <nome>] [--desktop <N>] [--params <texto>] [--workspace <nome>]
/desktop task start --code <codigo>
/desktop task resume --code <codigo>
/desktop task report --code <codigo>
/desktop task list
/desktop metrics [--file <caminho>]
```

- `apps --app` aceita um nome de `desktop.apps` ou o caminho do executável;
  `--desktop N` move a janela aberta para o desktop virtual pedido.
- `apps --workspace <nome>` abre todas as entradas de
  `desktop.workspaces.<nome>.apps`.
- `metrics` **grava** o arquivo ao atualizar `goal_days_remaining.days`, mesmo
  quando ele vem de `desktop.metrics_file`.

## Configuração

```json
{
  "desktop": {
    "workspaces": {
      "trabalho": {
        "apps": [
          {"app": "code", "desktop": 1},
          {"app": "chrome", "desktop": 2, "params": "https://github.com"}
        ]
      }
    },
    "apps": {"code": "C:/Program Files/Microsoft VS Code/Code.exe"},
    "metrics_file": "C:/dados/metricas.json"
  }
}
```

`desktop.apps` mapeia nome → executável; `desktop.workspaces.<nome>.apps` é a
lista de entradas com `app`, `desktop` e `params` opcionais.
