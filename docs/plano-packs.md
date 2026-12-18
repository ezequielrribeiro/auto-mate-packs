# Plano — Agrupamento de plugins em packs

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

**Status:** W0–W6 concluídas (26/11/2026; packaging adiado por decisão do dono)
**Objetivo:** reduzir os 22 comandos individuais a ~7 packs de domínio, eliminar
duplicação e tornar o CLI portátil (deps opcionais por pack, sem caminho absoluto,
sem JSON de plugin na raiz).
**Fora do escopo:** reescrever a lógica de negócio de qualquer comando, distribuir
via pip, mexer no plugin do harness além do necessário para o roteamento.

**Progresso:** `/docker`, `/db`, `/web`, `/dev`, `/llm` e `/desktop`; `/help` mostra
15 comandos (6 packs + `/help` + 8 do harness). Aliases antigos removidos,
`runfile.local.py` migrado e config única (`automate.json`) sem fallback legado.

---

## 1. Estado atual

| Fato | Evidência |
|---|---|
| 22 comandos registrados | `/help` (14 soltos + 8 do harness + `/help`) |
| Loader descobre 1 arquivo = 1 comando | `core/loader.py` importa todo `.py` de `commands/` e registra cada classe `Command` |
| Configuração espalhada | `environment_conf.json`, `workspace_conf.json`, `metrics_report_conf.json` (cada plugin com seu parser) |
| Launcher PowerShell duplicado | `container_terminal.py:40`, `environment.py:215`, `db_tools.py:107`, `task.py:88` |
| Checagem de container duplicada | `docker_container_run.py:79`, `container_terminal.py:21`, `environment.py` |
| HTML→Markdown duplicado | `convert_site.py:4`, `site_capture.py:5` |
| Deps pesadas obrigatórias | `selenium`, `beautifulsoup4`, `markdownify` no `requirements.txt` base |
| Windows acoplado | `/load-app` + `VirtualDesktop11.exe`, `/task`, `/metrics-report` |
| Agrupamento já existe fora do código | `runfile.local.py` (`day_start`, `day_end`, `week_end` chamam `cmd("/environment …")`) |

O harness já implementa o modelo desejado: **1 comando por domínio + subcomandos
+ handlers lazy + manifesto** (`commands/complements/harness_core/packs.py`,
`harness_core/cli.py`). Este plano generaliza esse padrão para o restante do CLI.

---

## 2. Arquitetura alvo

```
core/
  packs/
    __init__.py
    manifest.py     # PackManifest, SubCommand
    dispatch.py     # PackCommand (1 Command por pack)
    registry.py     # descoberta de commands/packs/*/pack.py
    config.py       # automate.json + overlay local (sem fallback legado)
    helpers/
      proc.py       # ps_launch(), run_capture(), docker_inspect(), docker_exec()
      markdown.py   # html_to_markdown() com import lazy de bs4/markdownify
      platform.py   # guardas win32 e resolução de binários do pack
commands/
  help.py           # continua; passa a listar ~7 comandos
  packs/
    docker/   pack.py  handlers/{env,exec,shell,logs}.py
    db/       pack.py  handlers/{tools,query}.py
    web/      pack.py  handlers/{convert,capture}.py
    desktop/  pack.py  handlers/{apps,task,metrics}.py   # PLATFORM = win32
    dev/      pack.py  handlers/{run,git,plugin}.py
    llm/      pack.py  handlers/{send}.py
    harness/  (opcional — ver §9, decisão D1)
```

Regras:

- **Um comando por pack.** Handlers só são importados quando o subcomando é
  chamado (`SubCommand.load()`), então `/help` e o dropdown da TUI continuam leves.
- **Nenhum arquivo solto em `commands/`** exceto `help.py` e os 8 comandos do
  harness (decisão D1).
- **Helpers compartilhados** em `core/packs/helpers/` — nada de `start powershell`
  ou `docker inspect` copiado em handler.
- **Pack declara plataforma e extras.** Fora do Windows, `desktop` responde com
  mensagem clara (`PLATFORM="win32"`).
- **Sem janela de compatibilidade.** Os nomes antigos foram removidos depois da
  migração do `runfile.local.py`; scripts e runfiles usam a forma de pack.

---

## 3. Contratos

### 3.1 Manifesto do pack

```python
# core/packs/manifest.py
from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class SubCommand:
    usage: str                      # "start <env> [env2 ...]"
    target: str                     # "docker.handlers.env:run"
    description: str = ""

    def load(self) -> Callable:
        import importlib
        module_path, _, attr = self.target.partition(":")
        return getattr(importlib.import_module(f"commands.packs.{module_path}"), attr)


@dataclass(frozen=True)
class PackManifest:
    COMMAND: str                             # "docker"
    DESCRIPTION: str
    SUBS: dict[str, SubCommand]              # "env" -> SubCommand(...)
    PLATFORM: str | None = None              # None = qualquer; "win32"
    EXTRAS: tuple[str, ...] = ()             # ("selenium",) apenas documental
    CONFIG_SECTION: str | None = None        # "docker" em automate.json
```

Exemplo:

```python
# commands/packs/docker/pack.py
from core.packs.manifest import PackManifest, SubCommand

PACK = PackManifest(
    COMMAND="docker",
    DESCRIPTION="Ambientes e contêineres Docker",
    CONFIG_SECTION="docker",
    SUBS={
        "env": SubCommand("list [--running] | start <env...> | stop <env...> | init [--force]",
                          "docker.handlers.env:run"),
        "exec": SubCommand("--container <nome> --command \"<cmd>\"",
                           "docker.handlers.exec:run"),
        "shell": SubCommand("<container>", "docker.handlers.shell:run"),
    },
)
```

### 3.2 Dispatcher (um `Command` por pack)

```python
# core/packs/dispatch.py
from core.command import Command


class PackCommand(Command):
    owns_help = True  # o executor não intercepta --help antes do handler

    def __init__(self, manifest):
        super().__init__()
        self.manifest = manifest
        self.name = manifest.COMMAND
        self.description = manifest.DESCRIPTION

    def get_usage(self) -> str:
        lines = [f"/{self.name} - {self.description}", "", "Uso:"]
        for sub, spec in self.manifest.SUBS.items():
            lines.append(f"  /{self.name} {sub} {spec.usage}".rstrip())
        return "\n".join(lines)

    def execute(self, args):
        if not args:
            print(self.get_usage())
            return False, {"error": "informe um subcomando"}
        sub, rest = args[0], args[1:]
        if sub in ("--help", "-h", "help"):
            print(self.get_usage())
            return True, {"help": True}
        spec = self.manifest.SUBS.get(sub)
        if spec is None:
            print(f"[red]subcomando desconhecido: {sub}[/red]")
            print(self.get_usage())
            return False, {"error": f"subcomando desconhecido: {sub}"}
        return spec.load()(self, rest)
```

Contrato de retorno preservado: `(bool, dict | None)` — nenhum caminho devolve `None`.

### 3.3 Loader

`core/loader.py` ganha uma etapa nova (o caminho antigo continua valendo):

```python
def load_packs(registry, context, root="commands.packs"):
    for name in sorted(os.listdir(pack_path)):
        if not os.path.isfile(os.path.join(pack_path, name, "pack.py")):
            continue
        manifest = importlib.import_module(f"{root}.{name}.pack").PACK
        command = PackCommand(manifest)
        command.context = context
        registry.register(f"/{command.name}", command)
```

### 3.4 Configuração única

`automate.json` na raiz (JSON puro, **stdlib** — não adicionar PyYAML ao CLI base;
o `harness.yaml` continua isolado no venv do harness):

```json
{
  "version": 1,
  "docker":   { "environments": { "php5": "C:/AmbienteDev/docker-compose.yml" } },
  "desktop":  {
    "workspaces": { "sgg": { "apps": [{ "app": "chrome", "desktop": 2 }] } },
    "metrics_file": "C:/metricas.json",
    "apps": { "editor": "C:/editor.exe" }
  },
  "llm":      { "host": "127.0.0.1", "port": 8080 }
}
```

Precedência: `--config CAMINHO` → `AUTOMATE_CONFIG` → `./automate.json`.
Sobreposição `automate.local.json` (gitignored) é aplicada por merge profundo.
**Sem fallback legado** (W6): `environment_conf.json`, `workspace_conf.json`,
`metrics_report_conf.json` e `load_apps.json` foram migrados e removidos;
`docker env init` grava a seção preservando as demais.

### 3.5 Compatibilidade e help

- `owns_help = True` nos packs → `core/executor.py` deixa de interceptar
  `--help`/`-h` em qualquer posição; `/docker env --help` mostra o help do
  subcomando, e `/docker --help` mostra o do pack.
- `/help` continua iterando o registry (15 comandos: 6 packs + `/help` + 8 do harness).
- `api_server /commands` devolve `{name, description}`.
- `mcp_server._command_for(task)` não muda (os 8 comandos do harness ficam, D1).
- Nomes antigos removidos: `/environment`, `/docker-container-run`,
  `/container-terminal`, `/db-tools`, `/convert-site`, `/site-capture`, `/run`,
  `/run-git-cmd`, `/generate-plugin`, `/send-capoeira-host`, `/load-app`, `/task`,
  `/metrics-report`.

---

## 4. Mapa de agrupamento (22 → 7)

| Atual | Novo | Subcomando | Nome antigo (removido) |
|---|---|---|---|
| `/environment` | `/docker` | `env list\|start\|stop\|init` | `environment → env` |
| `/docker-container-run` | `/docker` | `exec --container --command` | `docker-container-run → exec` |
| `/container-terminal` | `/docker` | `shell <container>` | `container-terminal → shell` |
| `/db-tools` | `/db` | `tools --optimize\|--install` | `db-tools → tools` |
| `/convert-site` | `/web` | `convert --site <url>` | `convert-site → convert` |
| `/site-capture` | `/web` | `capture start\|run\|stop` | `site-capture → capture` |
| `/load-app` | `/desktop` | `apps --app\|--workspace` | `load-app → apps` |
| `/task` | `/desktop` | `task start\|resume\|report\|list` | `task → task` |
| `/metrics-report` | `/desktop` | `metrics [--file]` | `metrics-report → metrics` |
| `/run` | `/dev` | `run <task>\|watch\|list\|init` | `run → run` |
| `/run-git-cmd` | `/dev` | `git --root-dir --command` | `run-git-cmd → git` |
| `/generate-plugin` | `/dev` | `plugin --name` | `generate-plugin → plugin` |
| `/send-capoeira-host` | `/llm` | `send --prompt` | `send-capoeira-host → send` |
| `/help` | `/help` | — | — |
| `/harness` + 7 `/harness-*` | decisão D1 (manter) | — | os 8 nomes |

**Status do mapa:** `/docker`, `/db`, `/web`, `/dev`, `/llm` e `/desktop` concluídos
(W2–W4). O harness segue como 8 comandos (D1).

Efeito nos runfiles (não versionado — migrar na W6):

```python
@task
def day_start():
    return series(cmd("/docker env start --env php5"), cmd("/desktop apps --workspace sgg"))
```

---

## 5. Ondas

Cada onda = 1 PR. Nada avança sem `pytest` verde e smoke test manual.

### W0 — Fundação (sem mudança de comportamento) · ~0,5 dia · ✅ CONCLUÍDA
- [x] `core/packs/{manifest,dispatch,registry,config}.py` + `commands/packs/__init__.py`.
- [x] `tests/test_packs_dispatch.py` (despacho, subcomando inexistente, retorno `(bool, dict)`)
      e `tests/test_packs_loader.py` (descoberta + registro).
- [x] `core/command.py`: `owns_help = False`; `core/executor.py` respeita a flag.
- [x] Congelar plugins novos em `commands/` (regra no `AGENTS.md`).
- [x] Documentar decisões D1–D3 abertas.
- **Aceite:** `pytest tests -q` verde; `/help` idêntico (22 comandos, nada registrado ainda).
- **Nota:** a suíte já tinha 5 falhas pré-existentes em `tests/test_mcp_server.py`
  (fakes de `_invoke` sem `command=`); não foram introduzidas por esta onda.

### W1 — Helpers compartilhados (refactor puro) · ~1 dia · ✅ CONCLUÍDA
- [x] `helpers/proc.py`: `ps_launch()`, `run_capture()`, `docker_inspect()`, `docker_exec()`.
- [x] `helpers/markdown.py`: `html_to_markdown()` com mensagem clara se o extra faltar.
- [x] Migrar `container_terminal`, `docker_container_run`, `environment`, `db_tools`,
      `task`, `convert_site`, `site_capture` para os helpers (nomes e saídas iguais).
- **Aceite:** `tests/test_environment.py` verde; `rg "start powershell"` só acha
      `core/packs/helpers/proc.py`; diff de linhas negativo.
- **Nota:** `ps_launch` devolve falha explícita fora do Windows (antes estourava
  `FileNotFoundError`); `site_capture` importa selenium sob demanda.

### W2 — Packs de baixo risco · ~1 dia · ✅ CONCLUÍDA
- [x] `/web` (`convert`, `capture`), `/dev` (`run`, `git`, `plugin`), `/llm` (`send`).
- [x] Remover os 7 arquivos antigos; nomes antigos viraram aliases (removidos depois).
- [x] `/help` e dropdown da TUI refletindo os novos nomes; atualizar `tests/test_help.py`,
      `tests/test_tui.py` e `/commands` do `api_server`.
- **Aceite:** subcomando novo executa; contagem de comandos em `/help` cai de 22
      para 19 (com os aliases ainda ocultos; eles foram removidos na sequência).
- **Notas:** `/dev run` mantém a gramática antiga (`run`, `watch`, `list`, `init`);
  `/dev plugin` passa a gerar pack por padrão (`--kind plugin` mantém o formato
  solto). A janela de aliases/`deprecated` foi descartada depois (ver W6).

### W3 — Docker/DB + config única · ~1,5 dia · ✅ CONCLUÍDA
- [x] `/docker` (`env`, `exec`, `shell`, `logs`) e `/db` (`tools`).
- [x] `automate.json` + `load_config()` com fallback `legacy.environment_conf`.
- [x] `/docker env init` gera a seção nova; `/docker env list --running` mantém formato.
- **Aceite:** `tests/test_environment.py` cobre JSON novo e antigo; nenhuma leitura
      direta de `environment_conf.json` fora do fallback central.
- **Notas:** `docker.environments` aceita `"nome": "C:/...yml"` ou
  `{"compose": "..."}`; `docker env init` **migrou** o JSON antigo (o fallback foi
  removido na W6). `start`/`stop` mantêm a janela do PowerShell no Windows e usam
  execução capturada fora dele. `db query` foi deixado de fora (o harness já expõe
  `db:query`).

### W4 — Pack desktop (Windows) · ~1 dia · ✅ CONCLUÍDA
- [x] `/desktop` (`apps`, `task`, `metrics`) com `PLATFORM="win32"`.
- [x] `VirtualDesktop11.exe` → `commands/packs/desktop/bin/`, resolvido relativo ao pack.
- [x] `workspace_conf.json` e `metrics_report_conf.json` → seções do config único
      (migrados na W6; fallback removido).
- **Aceite:** importar o pack em Linux/macOS não falha; `/desktop` responde
      “indisponível nesta plataforma”; `/load-app` e `/task` continuam iguais no Windows.
- **Notas:** o binário **não está no repositório** (não versionado); o pack traz
  `bin/README.md` e aceita o caminho legado como fallback. `desktop.apps` cobre também
  o antigo `load_apps.json`. `apps` mantém o app posicional (`/desktop apps chrome`),
  `metrics` preserva o relatório Rich, e `task` mantém a janela PowerShell com
  resize. A guarda de plataforma é testada com `sys.platform` monkeypatched.

### W5 — Decisão do harness · ~0,5 dia · ✅ CONCLUÍDA
- [x] D1: manter os 8 comandos do harness (`/harness` + `/harness-*`); são packs sobre
      `harness_core` e colapsar mexeria no MCP, em `policy.llm_denied_tasks` e em ~15
      testes sem ganho de portabilidade.
- [x] Registrar a decisão no `AGENTS.md` (seção de convenções) e na §8.
- **Aceite:** nenhuma mudança de código no harness; MCP e testes verdes.

### W6 — Limpeza e portabilidade · ~0,5 dia · 🟡 EM ANDAMENTO
- [x] Remover os aliases e a infraestrutura (`ALIASES`, `AliasCommand`, `hidden`,
      `deprecated`) — sem janela de compatibilidade, a pedido do dono.
- [x] Migrar `runfile.local.py` para `/docker env` e `/desktop apps` e o template
      do `/dev run init`.
- [x] Remover os fallbacks de config: `environment_conf.json` e `workspace_conf.json`
      migrados para `automate.json` e apagados; `legacy.*` removido do código;
      `automate.local.json` no `.gitignore`.
- [x] Atualizar `AGENTS.md`, `README.md` e `/help`.
- [ ] (opcional) Ledger fail-closed do harness para cada plugin removido
      (`audit:removal` → `audit:verify --fail_on_leftovers`); a cobertura equivalente
      já existe em `test_packs_commands` (`test_old_plugin_names_are_gone` e
      `test_removed_plugin_files_are_gone`).
- [x] `requirements.txt` base (textual, rich, platformdirs, watchdog, fastapi, uvicorn,
      pydantic) + extras `requirements-web.txt`, `requirements-llm.txt`,
      `requirements-all.txt` e `requirements-dev.txt`; packaging fica para depois.
- [x] Mensagem clara quando o extra falta (`/web`, `/llm`).
- [x] Remover `--kind plugin` do `/dev plugin` (scaffold solto) — só gera packs.
- **Aceite:** `pytest tests -q` verde; smoke test de cada pack;
      instalação base sem selenium/bs4/markdownify roda `/docker`, `/db`, `/dev`.

---

## 6. Riscos

| Risco | Mitigação |
|---|---|
| Quebrar `runfile.local.py` e hábitos | runfile migrado para a forma de pack; aliases removidos sem janela (decisão do dono) |
| `--help` interceptado antes do pack | `owns_help` na W0 |
| Duas fontes de config durante a migração | migração feita (`docker env init`) antes de remover o fallback; arquivos antigos apagados |
| MCP/API com lista de comandos divergente | `/commands` lê o registry; `tests/test_mcp_server.py` cobre |
| PyYAML no CLI base | config nova em JSON; harness mantém YAML |
| Escopo crescer | 1 onda = 1 PR; sem reescrever lógica de negócio |

---

## 7. Definition of Done

- `/help` com 15 comandos: 6 packs + `/help` + 8 do harness (D1).
- 1 config versionada (`automate.json`) + 1 overlay local; zero `*_conf.json` de plugin.
- Helpers únicos para PowerShell/Docker/Markdown; nenhuma cópia fora de `core/packs/helpers`.
- Imports pesados só no handler; pack com `PLATFORM` e `EXTRAS` explícitos.
- `runfile.local.py` migrado; nomes antigos removidos (`test_packs_commands` garante).
- `pytest tests -q` verde + smoke test de cada subcomando.

---

## 8. Decisões (fechadas)

- **D1 — Harness:** ~~manter os 8 comandos (`/harness` + `/harness-*`) como comandos soltos.~~
  **Substituída por `docs/plano-harness-pack.md`:** os 8 nomes continuam, mas agora são
  packs em `commands/packs/harness*/`, descobertos por `core.packs.registry.discover()`.
  A preocupação original (mexer em `owner_of`/MCP/policy/testes) foi resolvida mantendo
  os nomes e trocando o mapa de donos para o registry, com o catálogo e a política
  intactos.
- **D2 — Nomes dos packs:** `desktop` e `dev`, como na tabela da §4.
- **D3 — Aliases:** removidos. O dono dispensou a janela de compatibilidade após
  migrar o `runfile.local.py`; `/help`, TUI e API listam apenas os packs. A infra
  (`ALIASES`/`AliasCommand`/`hidden`/`deprecated`) foi descartada junto.

---

## 9. Rascunho do núcleo (para a W0)

```python
# commands/packs/docker/handlers/env.py
def run(pack, args):
    parsed = pack_parse(args)          # reuso do parse_args de Command
    action = parsed.pop("action", "list")
    config = load_config()             # core/packs/config.py
    environments = config["docker"]["environments"]
    ...
    return True, {"environments": sorted(environments)}
```

```python
# core/packs/config.py
def load_config(path: str | None = None) -> dict:
    base_path = path or os.environ.get("AUTOMATE_CONFIG") or "automate.json"
    data = _read_json(base_path, default={"version": 1})
    local = _read_json(_local_name(base_path), default=None)
    if local:
        data = _merge(data, local)      # merge raso por seção
    return data
```
