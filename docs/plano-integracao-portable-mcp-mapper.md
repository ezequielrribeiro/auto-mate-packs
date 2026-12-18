# Plano — integração do Auto-Mate portátil via MCP + `/mapper`

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

**Status:** aprovado e implementado na v0.2.0 (2026-12-01). O código foi
alterado no repositório e a distribuição testada em
`C:\projetos\automate-0.2.0-portable`. Este documento fica como registro do
diagnóstico e das decisões.

**Alvo:** `C:\projetos\automate-0.1.1-portable` (Auto-Mate 0.1.1), usado
via MCP no OpenCode e com o pack `/mapper` para criar e manter mapas de vários
projetos.

---

## 1. Objetivo

Usar o Auto-Mate portátil como serviço de mapeamento dos projetos, de forma
transparente para o agente:

1. O OpenCode descobre o MCP `automate` em qualquer projeto.
2. O agente resolve o projeto mapeado e navega com `code:brief`,
   `code:search`, `code:read`, `code:symbol`, `db:schema`.
3. Antes de confiar no mapa, o agente verifica o frescor
   (`knowledge:verify`/`freshness` do `code:brief`) e regenera quando preciso.
4. Commits atualizam o mapa automaticamente por git hooks; o agente também
   atualiza o mapa depois de editar arquivos.
5. Mapas e configuração vivem no *state dir* do usuário, nunca dentro da pasta
   da distribuição, para sobreviver a upgrades.

---

## 2. Resumo executivo

O desenho do MCP e do `/mapper` já atende o caso de uso: o MCP classifica
`code:skeleton`, `db:snapshot`, `db:links`, `knowledge:verify` e `code:brief`
como `read`, então o agente consegue **criar e atualizar mapas sem
`mcp.allow_write`**. O que falta é uma camada de integração e alguns consertos
na distribuição 0.1.1.

Bloqueios encontrados na execução real (evidências na seção 3):

| # | Bloqueio | Impacto |
|---|---|---|
| P0-1 | A distribuição portátil não traz `mcp_server.py`; o MCP precisa de `PYTHONPATH`/`AUTOMATE_PACKS` e de um Python com `rich` | OpenCode não inicia o servidor |
| P0-2 | O runtime do CLI não tem `sqlglot`; `tasks/db.py` e `tasks/links.py` importam `sqlglot` no topo | **todo** `/mapper run` falha com `No module named 'sqlglot'` |
| P0-3 | `/mapper install` instala deps só no venv do pack, não no interpretador do CLI; `-HostPython` é aceito e ignorado | CLI continua sem deps do mapper |
| P0-4 | `config_template` grava `workspace` dentro de `packs/.../workspace` | mapas dentro da distribuição; somem ao atualizar |
| P0-5 | Git hooks gerados não exportam `PYTHONPATH`/`AUTOMATE_PACKS` e não passam `--no-clipboard` | hook falha silenciosamente e mexe no clipboard |
| P0-6 | Config atual no state tem caminhos `commands/complements/...` obsoletos e `repo_path: "."` | projetos errados / workspaces inexistentes |

Além disso, recomenda-se uma skill do OpenCode, um arquivo `.automate.json`
por repositório, `mcp.shortcuts` para as tarefas mais usadas e hooks por
projeto. O restante é polimento.

---

## 3. Diagnóstico (evidências)

Executado nesta máquina em 2026-12-01:

1. **Mapper sem `sqlglot` no runtime**
   ```powershell
   cd C:\projetos\automate-0.1.1-portable
   .\auto-mate.cmd mapper tasks
   # Erro ao executar comando: No module named 'sqlglot'
   ```
   Via MCP (mesmo runtime):
   ```text
   execute_argv('/mapper', ['run','code:skeleton', ...]) -> ERROR=True
   No module named 'sqlglot'
   ```

2. **Instalação não coloca deps no interpretador do CLI**
   - `packs/mapper/.../install.ps1` instala `requirements.txt` em
     `state/packs/mapper/.venv` (linhas 604–607) e aceita `-HostPython`
     (linha 47) mas nunca o usa.
   - `ops.install` passa `-HostPython sys.executable` (linha 330).
   - `state/runtime/venv` (interpreter que executa o CLI) não tem `sqlglot`.

3. **Hook gerado falha**
   ```text
   # post-commit gerado:
   PYTHON="...\.venv\Scripts\python.exe"
   "$PYTHON" -m "automate" mapper run "code:skeleton" --config "$CONFIG" >> "$LOG" 2>&1

   # hooks.log após commit:
   ...python.exe: No module named automate
   ```
   Falta `PYTHONPATH` (src) e `AUTOMATE_PACKS` (packs) no script.

4. **Workspace dentro da distribuição**
   ```python
   config_template.render_dict(PLUGIN_ROOT)["workspace"]
   # C:/projetos/auto-mate/packs/mapper/src/automate_pack_mapper/workspace
   ```
   `state/packs/.../workspace/install.log` e `prepare.log` já aparecem lá.

5. **MCP não inicia com Python "pelado"**
   ```text
   py -3 -c "from automate.mcp import server"
   # ModuleNotFoundError: No module named 'rich'
   ```
   Origem: `src/automate/packs/dispatch.py` importa `rich.markup.escape` no
   topo; `catalog` → `plugins.discovery` → `dispatch`.

6. **Config do state desatualizada**
   `%LOCALAPPDATA%\automate\automate.local.json` contém
   `workspace: commands/complements/mapper/workspace`,
   `repo_path: "."` e `cli`/`locadora` com caminhos da estrutura antiga.

7. **`knowledge:verify` sai com código 2 em `stale`/`unknown`**
   Isso chega ao MCP como `isError: true`. O status real está no `details`
   (`"status": "stale|dirty|unknown|fresh"`).

8. **`/mapper prepare` não serve para projeto só de código**
   A ordem é `db:snapshot` → `code:skeleton` → `db:links`; sem banco/dump o
   primeiro passo falha. Para projeto só de código: `code:skeleton` e
   `db:links` direto.

9. **`code:search` não aplica `legacy.exclude`**
   Só ignora `SKIP_DIRS` embutidos (`.git`, `vendor`, `node_modules`, `dist`,
   `build`, `.venv`, ...). Exclusões específicas do projeto valem para
   `code:skeleton`/`db:links`, não para a busca.

### 3.1 Validação de conceito já feita

Em um repositório temporário (git, 2 arquivos Python) foi montada a config
proposta, com `mapper.projects`, `allowed_roots` por tokens e atalhos
`map_projects`/`map_verify`/`map_index`. Com o venv de desenvolvimento (que tem
`sqlglot`), funcionaram ponta a ponta:

- `code:skeleton` incremental (2 arquivos, 4 símbolos, 1 tabela);
- `code:symbol`, `code:read`, `code:search`, `code:brief --json`;
- `knowledge:verify --json` (`unknown` → `fresh` após o skeleton);
- atalhos MCP chamando `/mapper run ... --project ... --no-clipboard` e
  devolvendo o bloco `automate-result`.

Ou seja, o desenho de config + atalhos + skill está correto; o que impede a
portátil de fazer o mesmo hoje são os P0 listados acima.

---

## 4. Arquitetura alvo

```text
OpenCode
  └─ MCP stdio "automate"  (1 processo por workspace, cwd = projeto)
       ├─ automate_commands / help / execute
       ├─ atalhos: map_brief, map_search, map_read, map_verify, map_index, ...
       └─ subprocesso: <python> -m automate <comando>
             └─ /mapper run <task> --project <slug> --no-clipboard

State dir (C:\Users\ezeqr\AppData\Local\automate)
  ├─ automate.json                 # defaults
  ├─ automate.local.json           # mcp + mapper.projects (dados da máquina)
  └─ workspace\mapper\
       ├─ <slug>\knowledge\skeleton   # project.json, SKELETON.md, MAP.md, dirs/, map/
       ├─ <slug>\knowledge\db
       ├─ <slug>\knowledge\links
       ├─ <slug>\knowledge\graph.sqlite
       └─ <slug>\runs\hooks.log

Repositório do projeto
  ├─ .automate.json                # {"project": "<slug>"} (comitável)
  └─ AGENTS.md                        # aponta para a skill mapper
```

Princípios:

- **Código não é copiado nem vetorizado.** O mapa é um índice leve; a
  navegação é JIT (`code:search`/`read`/`outline`/`symbol`).
- **Mapas são regeneráveis.** Nunca editar `knowledge/` à mão.
- **Mapa desatualizado não é fonte de verdade para linhas.** `code:search` e
  `code:read` leem o arquivo atual; o esqueleto é um retrato. O agente deve
  verificar o frescor antes de confiar em posições/símbolos.
- **Atualização é `read` para o MCP**, então `allow_write` pode ficar `false`.
- **Dados de máquina no overlay local**, não no repositório do CLI nem na
  distribuição.

---

## 5. Fase 1 — Correções no Auto-Mate (repo → próxima release)

> Esta fase altera o repositório `auto-mate` e exige gerar uma nova
> portátil. É pré-requisito para a integração "limpa". O caminho mínimo sem
> código está na seção 5.0.

### 5.0 Caminho mínimo, sem alterar código (paliativo)

Dá para validar o fluxo hoje, mas não é durável:

1. Primar o runtime:
   ```powershell
   C:\projetos\automate-0.1.1-portable\auto-mate.cmd --version
   ```
2. Instalar as deps do mapper no interpreter do runtime:
   ```powershell
   & "$env:LOCALAPPDATA\automate\runtime\venv\Scripts\python.exe" `
       -m pip install "sqlglot>=30.0" "pyperclip>=1.8" "ast-grep-py>=0.38"
   ```
3. Apontar o MCP para esse Python, com env explícito e `protocol: legacy`.
4. Instalar os hooks manualmente e **editar os hooks gerados** para exportar
   `PYTHONPATH`/`AUTOMATE_PACKS` e passar `--no-clipboard` (o
   `/mapper hooks install` sobrescreve).
5. Pin do `workspace` no overlay para fora da distribuição.

Limitações: o runtime pode ser recriado em um upgrade; os hooks voltam a
quebrar ao reinstalar; a portátil continua sem entrypoint MCP.

### 5.1 MCP portátil (P0-1)

1. **Adicionar `mcp_server.py` à raiz da portátil** (e ao `scripts/release.py`,
   `build_portable`). O shim deve:
   - inserir `<root>/src` em `sys.path`;
   - **exportar** `PYTHONPATH` (com `<root>/src`) e `AUTOMATE_PACKS`
     (`<root>/packs`) no `os.environ`, para que os subprocessos do runner
     herdem;
   - delegar para `automate.mcp.server.main()`.
2. **Atualizar o `mcp_server.py` de dev** com a mesma exportação quando `src/`
   existir (hoje ele só mexe em `sys.path`).
3. **`dispatch.py`: import tardio de `rich`** (helper `_escape()`), para o
   servidor MCP iniciar em Python sem as deps base. O subprocesso do CLI
   continua usando o venv com deps.
4. **Release**: incluir `mcp_server.py`, `requirements-portable.txt` e
   `setup.ps1` no zip. Teste que garante que `requirements-portable.txt`
   espelha `BASE_REQUIREMENTS` + deps do mapper.
5. **Documentar** no `README.md`/`docs/instalacao.md` o comando MCP da
   portátil (sem depender de `pip install` do núcleo).

**Alternativa mais simples para o OpenCode:** aceitar `--mcp` no
`Auto-Mate.exe`/`auto-mate.cmd` (branch no `_launcher.py` para
`-m automate.mcp`). O launcher já injeta `PYTHONPATH`/`AUTOMATE_PACKS`;
o comando do MCP fica só o exe. O shim `mcp_server.py` continua útil para quem
aponta direto para um Python.

### 5.2 Dependências do mapper (P0-2/P0-3)

1. `tasks/db.py` e `tasks/links.py`: trocar o import de topo por import
   tolerante:
   ```python
   try:
       import sqlglot
       from sqlglot import exp
   except ImportError:  # dependências opcionais de db:*
       sqlglot = None
       exp = None
   ```
   Nos handlers `db:*`, se `sqlglot is None`, devolver
   `TaskResult(False, ..., status="unavailable")` com a dica
   `pip install sqlglot` / `/mapper install`.
   Resultado: `code:*`, `env:check`, `tasks` e `ask` funcionam sem `sqlglot`.
2. `install.ps1`: instalar `requirements.txt` **no `$HostPython`** (o
   `sys.executable` do CLI), mantendo o venv do pack por compatibilidade.
   Pular quando `$HostPython` estiver vazio ou for o próprio `$pluginPip`.
3. `core/bootstrap.py`/`doctor`: avisar quando o interpretador atual não tem
   `sqlglot`/`pyperclip`, com o comando exato para corrigir.
4. Separar `requirements.txt` (runtime: `pyperclip`, `sqlglot`,
   `ast-grep-py`) de `requirements-dev.txt` (`pytest`).

### 5.3 Workspace e configuração (P0-4)

1. `config_template.py`:
   - `workspace` padrão = `paths.pack_state_dir("mapper")`
     (`%LOCALAPPDATA%\automate\workspace\mapper`), não
     `<plugin_root>/workspace`;
   - aceitar `workspace` explícito em `render_dict`/`write_default_config`;
   - manter `{{PLUGIN_ROOT}}` apenas para a fixture.
2. `scripts/write_config.py`: rodar com o **host python** (não com
   `$pluginPip`) e aceitar `--workspace`; `install.ps1` deve chamar
   `$HostPython`.
3. `ops._write_config`: respeitar `--force` mesmo quando já existem
   `mapper.projects` (regenerar a base e **preservar** os projetos).
4. `ops.config_info`: mostrar o workspace efetivo (config), não
   `<plugin>/workspace`.
5. Migrar um eventual `workspace` antigo dentro do pack para o state na
   primeira execução (ou apenas avisar no `install`).

### 5.4 Hooks (P0-5)

Em `hooks.py`, o script gerado deve conter:

```sh
#!/bin/sh
# mapper-hook: ...
# Caminho único: evita misturar o separador ':' do sh com o ';' do Windows.
export PYTHONPATH="<src>"
export AUTOMATE_PACKS="<packs>"
export AUTOMATE_NO_CLIPBOARD=1
PYTHON="<interpretador>"
CONFIG="<config>"
PROJECT="<slug>"
LOG="<workspace>/runs/hooks.log"
...
"$PYTHON" -m "automate" mapper run "code:skeleton" \
    --config "$CONFIG" --project "$PROJECT" --no-clipboard >> "$LOG" 2>&1
```

- `<src>`/`<packs>` derivados de `paths.app_dir()` e
  `os.environ["AUTOMATE_PACKS"]` no momento do install.
- `--no-clipboard` sempre.
- Testes em `tests/mapper/test_hooks.py` para o conteúdo do script.
- Opcional (P2): tarefas distintas para `post-commit` e `post-merge`
  (ex.: `code:skeleton` no commit; `code:skeleton` + `db:links` no merge).

### 5.5 Ajustes P2 (não bloqueiam)

| Item | Motivo |
|---|---|
| `/mapper prepare --skip-db` (ou `--code-only`) | projetos sem banco |
| `code:search` honrar `legacy.exclude` | reduz ruído em `dist/`, `state/` |
| `code:search --path` devolver caminhos relativos ao repo | hoje devolve relativo ao `path`, e o `code:read` não aceita o resultado direto |
| `knowledge:verify --ok-on-stale` (ou exit 0 com `--json`) | evitar `isError` no MCP |
| Saída JSON "crua" no MCP / `--format json` | menos tokens, parsing simples |
| `/mapper project add/list` | cadastro de projeto sem editar JSON |
| `doctor` com seção `mapper` | diagnóstico único |
| `pool`/`cwd` por projeto no MCP | compartilhar conexão sem perder cwd |

---

## 6. Fase 2 — Preparar a distribuição portátil

### 6.1 Venv portátil (recomendado)

Vantagem: interpretador único para CLI, MCP e hooks; deps do mapper não
dependem de `state/runtime` nem são apagadas por um rebuild do bootstrap.

1. Adicionar `requirements-portable.txt` e `setup.ps1` à release:
   ```text
   textual==8.2.7
   rich==15.0.0
   platformdirs==4.10.0
   watchdog==6.0.0
   fastapi==0.116.1
   uvicorn==0.35.0
   pydantic==2.13.5
   pyperclip>=1.8
   sqlglot>=30.0
   ast-grep-py>=0.38
   ```
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements-portable.txt
   .\auto-mate.cmd --version
   .\auto-mate.cmd mapper install --skip-docker
   ```
   O `auto-mate.cmd` e o `Auto-Mate.exe` já preferem `<root>\.venv`.
2. O MCP deve usar `<root>\.venv\Scripts\python.exe`.

Alternativa (sem venv portátil): usar
`%LOCALAPPDATA%\automate\runtime\venv\Scripts\python.exe` e garantir as deps
do mapper nele; repetir após cada rebuild do runtime.

### 6.2 Overlay local (`%LOCALAPPDATA%\automate\automate.local.json`)

Substituir a seção `mapper` obsoleta por caminhos absolutos e projetos reais.
Modelo:

```json
{
  "mapper": {
    "mapper_version": 1,
    "workspace": "C:/Users/ezeqr/AppData/Local/automate/workspace/mapper",
    "tools": {
      "python": "C:/Users/ezeqr/AppData/Local/automate/packs/mapper/.venv/Scripts/python.exe",
      "rg": "rg"
    },
    "output": {
      "default_sinks": ["stdout"],
      "max_chars": { "clipboard": 12000 },
      "ask_context": "map,code",
      "token_chars": 4
    },
    "skeleton": {
      "map_split": true,
      "map_part_chars": 24000,
      "max_symbols": 12,
      "recent_days": 180
    },
    "hooks": {
      "tasks": ["code:skeleton"],
      "log": "runs/hooks.log"
    },
    "policy": {
      "redact": {
        "enabled": true,
        "patterns": ["cpf", "cnpj", "email", "telefone"],
        "columns": ["cpf", "cnpj", "email", "*.senha", "*.telefone"],
        "apply_to": ["ask", "context:pack", "mcp"],
        "keep_raw_log": false
      },
      "allowed_roots": ["${LEGACY_REPO}", "${MAPPER_WORKSPACE}"]
    },
    "projects": {
      "auto-mate": {
        "legacy": {
          "stack": "python",
          "encoding": "utf-8",
          "repo_path": "C:/projetos/auto-mate",
          "extensions": [".py"],
          "exclude": [
            "packs/mapper/src/automate_pack_mapper/workspace",
            "dist",
            "build"
          ]
        }
      },
      "exemplo-locadora": {
        "legacy": {
          "stack": "php-mysql",
          "encoding": "utf-8",
          "repo_path": "C:/projetos/exemplo-locadora",
          "app_container": "rotacar_php",
          "db_container": "rotacar_mysql",
          "db_name": "rotacar",
          "db_user_env": "MAPPER_DB_USER",
          "db_password_env": "MAPPER_DB_PASSWORD",
          "schema_dump": "C:/projetos/exemplo-locadora/banco/dump-estrutura.sql"
        }
      }
    }
  }
}
```

Observações:

- Se você definir `AUTOMATE_HOME`, defina-o **também** no MCP e nos hooks;
  o `install` grava caminhos absolutos no momento em que roda.
- Não definir `graph.path` na base: o padrão é
  `<workspace do projeto>/knowledge/graph.sqlite`.
- `hooks.log` relativo é resolvido dentro do workspace do projeto.
- `default_sinks` só com `stdout` é o ideal para automação; se você usa a TUI
  e quer `ask`/`prompt` no clipboard, use `["stdout", "clipboard"]` (o MCP
  injeta `--no-clipboard` de qualquer forma).
- `tools.python` é diagnóstico (`env:check`); aponte para o interpretador que
  realmente executa o CLI (o `.venv` portátil, se for o caso).
- `allowed_roots` aceita `${LEGACY_REPO}` e `${MAPPER_WORKSPACE}`; se omitido,
  o padrão já é `[repo, workspace]`. **Não use caminhos relativos** ali: eles
  são resolvidos contra o diretório de trabalho do processo, não contra o
  arquivo de config. Use os tokens ou caminhos absolutos.
- **Sem `default`** quando houver vários projetos: assim um comando sem
  `--project` falha alto em vez de mapear o projeto errado. A skill sempre
  passa o projeto.
- Stack: `php-mysql`, `python`, `java-oracle`, `dotnet-sqlserver`,
  `ruby-postgres`, `node-postgres` ou `custom` (com `extensions`,
  `languages`, `db_dialect`).
- Para projeto só de código, não usar `prepare`; rodar
  `code:skeleton` → `db:links`.

### 6.3 Bootstrap de cada projeto

```powershell
$P = "auto-mate"
.\auto-mate.cmd mapper projects
.\auto-mate.cmd mapper run env:check --project $P
.\auto-mate.cmd mapper run code:skeleton --project $P       # incremental
.\auto-mate.cmd mapper run db:links --project $P            # se houver SQL
# com banco:
.\auto-mate.cmd mapper run db:snapshot --project $P
.\auto-mate.cmd mapper run knowledge:verify --project $P --json
```

Depois instalar os hooks (via CLI/TUI; o MCP bloqueia `write`):

```powershell
.\auto-mate.cmd mapper hooks install --project $P
```

---

## 7. Fase 3 — Integração com o OpenCode

### 7.1 Configuração do MCP

Global (`~/.config/opencode/opencode.jsonc`), para valer em todos os projetos:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "automate": {
        "type": "local",
        "command": [
          "C:/projetos/automate-0.1.1-portable/.venv/Scripts/python.exe",
          "C:/projetos/automate-0.1.1-portable/mcp_server.py"
        ],
        "protocol": "legacy",
        "codemode": true
      }
    }
  }
}
```

- Sem `cwd`: o OpenCode usa o workspace do projeto, o que mantém `/dev run` e
  outros comandos relativos corretos. O mapper usa caminhos absolutos.
- `protocol: "legacy"` evita a sondagem do protocolo novo (o servidor 0.1.1 só
  fala o handshake clássico).
- `pool: true` só se você aceitar um processo compartilhado com `cwd` fixo;
  para uso geral, deixe de fora.
- Se usar o runtime do bootstrap em vez do `.venv` portátil, troque o
  `command[0]` por
  `C:/Users/ezeqr/AppData/Local/automate/runtime/venv/Scripts/python.exe`.
- Se a opção `--mcp` do launcher for implementada (5.1), o comando vira
  `["C:/projetos/automate-0.1.1-portable/Auto-Mate.exe", "--mcp"]` e
  dispensa o shim/env no OpenCode.

### 7.2 Atalhos MCP (`mcp.shortcuts`)

No overlay, para o agente chamar ferramentas de primeira classe
(`tools.automate.map_brief`, etc.) em vez de montar linhas:

```json
{
  "mcp": {
    "enabled": true,
    "allow_write": false,
    "allow_destructive": false,
    "timeout": 1800,
    "max_timeout": 3600,
    "max_chars": 80000,
    "default_intent": "write",
    "allowed_roots": ["."],
    "log": "C:/Users/ezeqr/AppData/Local/automate/mcp.log",
    "shortcuts": {
      "map_projects": {
        "command": "/mapper projects",
        "description": "Lista os projetos mapeados e seus repositórios"
      },
      "map_verify": {
        "command": "/mapper run knowledge:verify",
        "params": { "project": "str", "json": "bool", "deep": "bool" },
        "description": "Frescor do mapa (fresh/stale/dirty/unknown)"
      },
      "map_brief": {
        "command": "/mapper run code:brief",
        "params": {
          "project": "str", "path": "str", "table": "str", "symbol": "str",
          "dir": "str", "changed": "bool", "budget": "int", "json": "bool"
        },
        "description": "Pacote de contexto ancorado (path/tabela/símbolo/dir/changed)"
      },
      "map_search": {
        "command": "/mapper run code:search",
        "params": {
          "project": "str", "pattern": "str", "path": "str", "glob": "str",
          "max_results": "int"
        },
        "required": ["pattern"],
        "description": "Busca textual no repositório"
      },
      "map_read": {
        "command": "/mapper run code:read",
        "params": {
          "project": "str", "file": "str", "start": "int", "end": "int",
          "max_lines": "int"
        },
        "required": ["file"],
        "description": "Lê um intervalo de linhas de um arquivo"
      },
      "map_symbol": {
        "command": "/mapper run code:symbol",
        "params": {
          "project": "str", "name": "str", "kind": "str", "max_results": "int"
        },
        "required": ["name"],
        "description": "Definições e chamadas de um símbolo"
      },
      "map_index": {
        "command": "/mapper run code:skeleton",
        "params": {
          "project": "str", "full": "bool", "level": "str", "path": "str",
          "part": "int", "check": "bool"
        },
        "description": "Regenera/consulta o esqueleto do código"
      },
      "map_recall": {
        "command": "/mapper run code:recall",
        "params": {
          "project": "str", "query": "str", "limit": "int", "path": "str",
          "min_score": "int", "json": "bool"
        },
        "required": ["query"],
        "description": "Resolve uma pergunta em linguagem natural para uma âncora"
      },
      "map_callers": {
        "command": "/mapper run code:callers",
        "params": {
          "project": "str", "name": "str", "depth": "int",
          "max_symbols": "int", "json": "bool"
        },
        "required": ["name"],
        "description": "Quem chama um símbolo (BFS sob demanda)"
      },
      "map_blast": {
        "command": "/mapper run code:blast",
        "params": {
          "project": "str", "base": "str", "format": "str", "depth": "int",
          "json": "bool"
        },
        "description": "Blast radius de um diff git"
      }
    }
  }
}
```

`allow_write: false` é intencional: atualizar mapa (`code:skeleton`,
`db:links`, `db:snapshot`) é `read` na política do MCP. `audit:removal`,
`install` e `hooks install` continuam bloqueados; o usuário os roda na CLI.

Depois de alterar `automate.local.json`, reinicie a conexão MCP (o servidor
cacheia a config no primeiro uso); o OpenCode recarrega a config dele sozinho.

### 7.3 Skill `mapper` (global)

Criar `~/.config/opencode/skills/mapper/SKILL.md` (conteúdo completo no
Apêndice A). A skill:

- resolve o projeto (`.automate.json` → nome da pasta → `/mapper projects`);
- define o caminho ideal (`code:brief` → `code:read`/`outline` →
  `code:search` → `code:symbol` → `db:schema`);
- define o protocolo de frescor e de atualização;
- explica o envelope `automate-result` e `[truncado: ...]`;
- lista os parâmetros e limites de token;
- proíbe passos destrutivos/instalação via MCP.

### 7.4 Informação por projeto

Em cada repositório mapeado:

1. `.automate.json` (comitável):
   ```json
   { "project": "auto-mate" }
   ```
2. Uma seção curta no `AGENTS.md`:
   ```md
   ## Mapa de código (Auto-Mate)

   - Projeto mapper: `auto-mate` (ver `.automate.json`).
   - Use a skill `mapper` e o MCP `automate`.
   - Antes de navegar: `map_brief`/`map_verify`; se `stale`, `map_index`.
   - Depois de editar: `map_index` para o projeto (incremental).
   - Nunca edite `knowledge/`; ele é gerado.
   ```

O `.automate.json` é a fonte mais confiável; o `AGENTS.md` ajuda o agente a
lembrar do fluxo. Sem os dois, a skill ainda funciona por correspondência de
`repo_path`, mas com mais passos.

---

## 8. Fase 4 — Manutenção automática

### 8.1 Git hooks (por projeto)

Após as correções da Fase 1:

```powershell
.\auto-mate.cmd mapper hooks install --project <slug>
.\auto-mate.cmd mapper hooks status --project <slug>
```

- `post-commit`/`post-merge` rodam `code:skeleton` em background, com
  `--no-clipboard`, e gravam em `<workspace>/runs/hooks.log`.
- O mapa fica `fresh` após o commit; `knowledge:verify` confirma.
- Não cobre alterações não commitadas. Para isso, o protocolo da skill manda o
  agente rodar `code:skeleton` depois de editar, ou um refresh agendado
  (8.2).

### 8.2 Refresh agendado (opcional)

Se você quiser mapa fresco mesmo sem commits, um script determinístico (sem
LLM) agendado no Task Scheduler:

```powershell
$R = "C:\projetos\automate-0.1.1-portable"
$projects = @("auto-mate", "exemplo-locadora")
foreach ($p in $projects) {
    & "$R\auto-mate.cmd" mapper run code:skeleton --project $p --no-clipboard
}
```

Frequência sugerida: diária ou antes de começar a trabalhar. `db:links` só se
o SQL/schema mudou (é mais caro).

Alternativa: `/watcher folder` com debounce, por projeto. Fica fora do caminho
transparente (o watcher é iniciado pelo usuário e bloqueado no MCP), então é
opcional.

### 8.3 Protocolo do agente

1. Ao começar tarefa em repositório mapeado: resolver projeto e ler
   `freshness` do `code:brief` (ou `map_verify`).
2. Se `stale`: `map_index` (incremental) antes de confiar no mapa.
3. Se `dirty`/`unknown`: usar `code:search`/`code:read` para conteúdo exato;
   regenerar quando fizer sentido.
4. Ao terminar edições: `map_index` para o projeto (ou commit, que dispara o
   hook).
5. Se mudou schema/SQL: `db:snapshot` → `db:links`.

---

## 9. Fase 5 — Validação e critérios de aceite

### 9.1 Testes automatizados (repo)

- `tests/test_mcp_server.py`: shim exporta `PYTHONPATH`/`AUTOMATE_PACKS`;
  servidor inicia sem `rich` (import tardio).
- `tests/mapper/test_bootstrap.py`: `code:*` funciona sem `sqlglot`;
  `db:*` devolve `unavailable` com dica.
- `tests/mapper/test_hooks.py`: script contém exports, `--no-clipboard`,
  `--project`.
- `tests/mapper/test_ops.py` / `test_config_json.py`: workspace padrão no
  state; `--force` preserva `projects`; `write_config` usa host python.
- `tests/test_packaging.py`/release: `requirements-portable.txt` em sincronia;
  zip contém `mcp_server.py`, `setup.ps1`, `requirements-portable.txt`.
- Rodar: `.venv\Scripts\python.exe -m pytest tests tests/mapper -q`.

### 9.2 Teste manual da portátil

```powershell
$R = "C:\projetos\automate-0.1.1-portable"
$env:PYTHONPATH = "$R\src"
$env:AUTOMATE_PACKS = "$R\packs"
& "$R\.venv\Scripts\python.exe" "$R\mcp_server.py" --selftest
& "$R\.venv\Scripts\python.exe" -m auto-mate /mapper tasks
& "$R\.venv\Scripts\python.exe" -m auto-mate /mapper run env:check --project <slug>
& "$R\.venv\Scripts\python.exe" -m auto-mate /mapper run code:skeleton --project <slug>
& "$R\.venv\Scripts\python.exe" -m auto-mate /mapper run code:brief --symbol <x> --project <slug> --json
```

### 9.3 Teste via OpenCode

1. `opencode mcp list` → `automate connected`.
2. Em um projeto, pedir: “use o mapper para me dar o brief de `<símbolo>`”.
3. Conferir que a chamada foi `map_brief`/`execute` e que veio
   `freshness.status`.
4. Editar um arquivo e pedir para o agente atualizar o mapa; conferir
   `knowledge/` e `knowledge:verify`.
5. Commitar e conferir `runs/hooks.log` + `fresh`.
6. Conferir que `git status` do repositório mapeado não ganhou lixo (mapas
   ficam no state).

### 9.4 Critérios de aceite

- [ ] MCP inicia em qualquer projeto, sem `pip install` do núcleo.
- [ ] `/mapper run code:skeleton|code:brief|code:search` funciona sem
      `sqlglot` no interpreter (e `db:*` funciona após instalar).
- [ ] Nenhum arquivo gerado dentro de
      `automate-0.1.1-portable\packs\...`.
- [ ] `mapper.projects` resolvido por `--project`, sem `default` ambíguo.
- [ ] Hook pós-commit atualiza o mapa e não mexe no clipboard.
- [ ] Skill + `.automate.json` fazem o agente acertar o projeto sem
      perguntar em todo prompt.
- [ ] `allow_write` continua `false`; refresh de mapa funciona mesmo assim.

---

## 10. Fase 6 — Backlog (depois do básico)

1. **Worker venv do mapper**: executar as tarefas em subprocesso com
   `tools.python` (isolamento real), em vez de importar `sqlglot` no processo
   do CLI. Elimina a dependência de deps no interpreter do core.
2. **`/mapper project add|remove|list`**: cadastro/remoção de projeto sem
   editar JSON à mão.
3. **Saída JSON nativa**: `--format json` (sem envelope) para o MCP; reduz
   tokens e facilita parsing.
4. **`prepare --code-only`**: pular `db:snapshot`.
5. **`knowledge:verify --ok`**: exit 0 em `stale`/`unknown` quando o consumidor
   quer só o status.
6. **`code:search` com `legacy.exclude`**.
7. **MCP resources/prompts**: expor `MAP.md`/`SKELETON.md` como resources e
   `map-brief` como prompt.
8. **Pool + cwd fixo** para reduzir processos do MCP.
9. **Doctor unificado** com checagem de deps, config, workspace, hooks e
   frescor por projeto.

---

## 11. Decisões (aplicadas na v0.2.0)

1. **Estado**: manter no padrão do usuário
   (`%LOCALAPPDATA%\automate`) — recomendado — ou criar um state dentro da
   pasta portátil (`AUTOMATE_HOME=<portátil>\state`)?
2. **Interpretador**: criar `.venv` dentro da portátil (recomendado) ou usar o
   runtime do bootstrap (`%LOCALAPPDATA%\automate\runtime\venv`)?
3. **Projetos iniciais**: nome/slug, caminho, stack e, se houver, banco/dump
   para cada um.
4. **MCP**: global (recomendado) ou por projeto? `pool` ligado ou não?
5. **Atualização**: só hooks de git, ou também refresh agendado diário?
6. **Escopo da implementação**: aceitar as correções P0/P1 no repositório e
   gerar uma nova portátil (recomendado), ou aplicar só o paliativo da seção
   5.0 nesta cópia 0.1.1?

---

## Apêndice A — rascunho da skill `mapper`

Arquivo: `~/.config/opencode/skills/mapper/SKILL.md`

```md
---
name: Mapper
description: Navegar e manter mapas de código e banco de projetos registrados no Auto-Mate /mapper via MCP (code:brief, code:search, code:read, code:symbol, db:schema, knowledge:verify, code:skeleton).
---

# Mapper

Use esta skill quando a tarefa envolver entender, navegar ou alterar um projeto
mapeado no Auto-Mate (código legado ou atual, SQL, tabelas). Os mapas ficam em
`%LOCALAPPDATA%\automate\workspace\mapper\<projeto>\knowledge\`.

## Ferramentas

- `automate_execute({ command: "/mapper run <task>", params: {...} })`
  (Code Mode: `tools.automate.automate_execute({...})`).
- `automate_commands` e `automate_help` para descobrir.
- Atalhos: `map_projects`, `map_verify`, `map_brief`, `map_search`, `map_read`,
  `map_symbol`, `map_index`.

## Resolver o projeto (sempre antes da tarefa)

1. Leia `<repo>/.automate.json` e use `project`.
2. Se não existir, use o nome da pasta do workspace.
3. Confirme com `map_projects` (compare `repo_path` normalizado).
4. Se não encontrar, peça ao usuário para cadastrar; **não adivinhe**.
5. Passe `project` em todas as chamadas.

## Caminho ideal

- Contexto inicial: `map_brief` com `path`, `table`, `symbol`, `dir` ou
  `changed=true`; `json=true` para leitura estruturada.
- Ver o corpo: `map_read` (`file`, `start`, `end`).
- Assinaturas/imports: `/mapper run code:outline`.
- Localizar: `map_search` (`pattern`, `path`, `glob`, `max_results`).
- Quem chama/define: `map_symbol` (`kind=both`).
- Banco: `/mapper run db:schema --table <t>`; consultas de leitura com
  `/mapper run db:query --sql "SELECT ..."`.
- Mapa: `map_index` (`level=map|dir|part`).

## Frescor

- `code:brief` traz `freshness.status` (`fresh|stale|dirty|unknown`).
- `map_verify` (`json=true`) devolve o mesmo status; exit 2 não é falha de
  transporte — leia o `status`.
- `stale`: rode `map_index` (incremental) antes de confiar no mapa.
- `dirty`/`unknown`: prefira `map_search`/`map_read` para conteúdo exato;
  regenere quando necessário.
- Depois de editar arquivos: `map_index` para o projeto.
- Se mudou schema/SQL: `/mapper run db:snapshot` e `/mapper run db:links`.
- O mapa não é fonte de verdade para linhas; `code:search`/`code:read` são.

## Parâmetros (MCP → CLI)

`params` usa snake_case e vira `--kebab-case=valor`. Principais:

- globais: `project`, `config`, `no_clipboard`.
- `code:brief`: `path|table|symbol|dir|changed`, `budget` (tokens), `mode`,
  `json`.
- `code:search`: `pattern` (obrigatório), `path`, `glob`, `max_results`.
- `code:read`: `file` (obrigatório, relativo ao repo), `start`, `end`,
  `max_lines`.
- `code:symbol`: `name` (obrigatório), `kind` (`def|ref|both`), `max_results`.
- `code:skeleton`: `level` (`index|map|dir|part`), `path`, `part`, `full`,
  `split_map`, `map_part_chars`.
- `knowledge:verify`: `json`, `deep`, `fail_on_dirty`.

## Saída

- O resultado vem em um bloco `automate-result`; o payload está em
  `details:`.
- `[truncado: ...]` significa que há mais conteúdo: refine com `path`, `glob`,
  `max_results`, `max_lines` ou `budget`.
- `status: denied|error` no bloco é bloqueio de política/parâmetro, não bug.

## Regras

- Nunca passe caminho absoluto em `code:read`/`code:search`; use caminho
  relativo ao `legacy.repo_path`. Se usar `code:search path=...`, os caminhos
  retornados são relativos a esse `path`; para reutilizar no `code:read`,
  prefira `code:search` sem `path` ou ajuste o prefixo.
- Não edite `knowledge/`; regenere com `map_index`.
- Não rode `install`, `hooks install`, `audit:removal` nem outros `write` via
  MCP; peça ao usuário.
- `db:query` é somente leitura.
- Se `sqlglot` estiver ausente, `db:*` fica indisponível; `code:*` continua
  funcionando. Informe o usuário com o comando de instalação.
```

---

## Apêndice B — exemplo de `AGENTS.md` por projeto

```md
## Mapa de código (Auto-Mate)

- Projeto mapper: `auto-mate` (ver `.automate.json`).
- Use a skill `mapper` e o MCP `automate`.
- Antes de navegar: `map_brief`/`map_verify`; se `stale`, `map_index`.
- Depois de editar: `map_index` para o projeto (incremental).
- Mudou SQL/schema: `db:snapshot` e `db:links`.
- Nunca edite `knowledge/`; ele é gerado.
```

---

## 12. Execução (2026-12-01)

Decisões aplicadas:

- **Estado:** `%LOCALAPPDATA%\automate` (padrão do usuário).
- **Interpretador:** `.venv` dentro da distribuição portátil.
- **MCP:** global no OpenCode, `protocol: legacy`, sem `cwd` fixo.
- **Projetos iniciais:** `auto-mate` (este repositório) e
  `exemplo-locadora` (fixture da portátil, para testar DB).
- **Atualização:** git hooks (`code:skeleton`) por projeto; refresh agendado
  ficou como opção futura.
- **Permissões:** `mcp.allow_write=false`; refresh de mapa é `read`.

Entregas:

- Núcleo `0.2.0`; pack mapper `0.1.2`.
- `mcp_server.py` exporta `PYTHONPATH`/`AUTOMATE_PACKS`; `dispatch.py` importa
  `rich` sob demanda.
- `/mapper install` instala deps no `HostPython`; `sqlglot` é opcional para
  `code:*`; workspace no state; hooks com env e `--no-clipboard`.
- Portátil `automate-0.2.0-portable` com `setup.ps1`,
  `requirements-portable.txt` e `mcp_server.py`.
- Skill global `mapper`, `.automate.json` no repositório e MCP configurado no
  OpenCode.
- Testes: `639 passed`; validação manual na portátil (CLI + MCP stdio +
  `code:skeleton`/`code:brief`/`code:search`/`knowledge:verify`).
