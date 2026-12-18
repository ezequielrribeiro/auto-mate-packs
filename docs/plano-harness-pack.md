# Harness como pack — plano de promoção ao contrato dos packs

> **Documento hist?rico (planejamento).** Pode citar comandos, flags e caminhos antigos; a refer?ncia atual s?o os READMEs dos packs, `auto-mate-packs/README.md` e as skills.

Status: F0–F5 concluídos
Branch: `feat/harness-split`
Substitui: decisão **D1** de `docs/plano-packs.md` (§8)

---

## 1. Diagnóstico

O `/harness` é autocontido em **duas dimensões** diferentes:

| Dimensão | O que é | Veredito |
|---|---|---|
| **Runtime** | `.venv` próprio (PyYAML, sqlglot, ast-grep), `vendor/` (RAG opcional), `workspace/` (knowledge, runs, state), `fixture/`, `install.ps1` | Legítimo: é o que permite o plugin existir sem engordar o `requirements.txt` raiz e sem exigir o RAG de todos |
| **Contrato de comando** | 8 `Command` soltos em `commands/*.py`, `TaskSpec` paralelo ao `PackManifest`, `harness_core/cli.py` reimplementando o despacho, `parse_run_args` manual, `KNOWN_PACKS` hardcoded | Acidental: o plugin é anterior aos packs; a extração do `harness_core` (D1) separou a biblioteca, mas não a porta de entrada |

O sintoma objetivo: `core/packs/registry.discover()` não enxerga nenhum dos 8 comandos.
Eles não têm `PACK = PackManifest(...)`, então ficam fora de:

- `check_duplicates()` (dois packs podem reivindicar o mesmo nome sem erro);
- validação de `--help` por subcomando;
- coerção/validação tipada de opções (`missing_value`, `unknown_option`, `invalid_value`);
- `tests/test_packs_contract.py` (parcialmente);
- `/help` como packs.

### 1.1 Custos concretos

| # | Onde | Problema |
|---|---|---|
| 1 | `harness_core/packs.py:27-30` | deriva o módulo dono de `__package__`; mover pastas quebra o mapa de donos em silêncio |
| 2 | `harness_core/packs.py:13-22` | `KNOWN_PACKS` é a terceira cópia da verdade (manifestos, testes, README) |
| 3 | `harness_core/cli.py` (214 linhas) | despachante paralelo: sem schema, sem tipos, sem validação |
| 4 | `commands/harness.py` (497 linhas) | ciclo de vida + `ask` + `hooks` + 4 leitores de contexto + heurística de identificador |
| 5 | `commands/complements/harness/__init__.py:8` | `ensure_deps()` roda no import e insere `site-packages` no início do `sys.path` do processo inteiro |
| 6 | `mcp_server.py:64` × `core/packs/config.py:26` | `AUTOMATE_CONFIG` significa `automate.json` nos packs e `harness.yaml` no MCP/`--config` |
| 7 | `core/result_block.py:3` | admite espelhar `harness_core/formatter` (envelope duplicado) |

---

## 2. Alvo

Regra: **`commands/packs/` = contrato de entrada; `commands/complements/` = implementação.**
O runtime privado (venv, vendor, workspace, fixture, instalador) continua em `complements/`.

```text
commands/
  packs/
    harness/           pack.py (PACK) + handlers/{lifecycle,ask,hooks,common,shortcuts}.py
    harness_exec/      pack.py (PACK) + handler compartilhado
    harness_patch/     ...
    harness_validate/  ...
    harness_state/     ...
    harness_watch/     ...
    harness_clean/     ...
    harness_cli/       ...
  complements/
    harness/           biblioteca de mapeamento (tasks/ intactas)
    harness_core/      engine, policy, catalog, config, commands.py, pack_manifest.py
    harness_exec/ ...  tasks/ intactas
```

Contrato resultante para cada pack:

- `PACK = HarnessPackManifest(...)` (subclasse de `PackManifest`) descoberto por `core.packs.registry.discover()`;
- subcomandos tipados (`install`, `start`, `ask`, `exec`, `tasks`, `runs`, `prompt`, `env-check`, atalhos);
- `run <tarefa>` como `SubCommand(passthrough=True)`: o catálogo de 41 tarefas continua dinâmico, mas o parsing é único;
- erros no formato `(False, {"error", "kind", "usage"})`;
- `--help` por subcomando;
- `check_duplicates()` cobre os 8 nomes.

### 2.1 As duas extensões genéricas no core

1. `SubCommand.passthrough` (`core/packs/manifest.py` + `dispatch.py`): subcomando que recebe a `argv` crua. Exige `usage` livre; não combina com `options`/`actions`. É o escape hatch para packs de catálogo dinâmico.
2. `HarnessPackManifest` (`commands/complements/harness_core/pack_manifest.py`): acrescenta `NAME`, `TASKS`, `DEFAULT_LLM_DENIED`, `LOAD_TASKS`, `PROMPT_EXTRA`. Não mexe no core.

`usage_lines()` já respeita `usage` livre, então o `--help` do `run` funciona sem mais mudanças.

---

## 3. Fases

### F0 — Contrato e rede de segurança
- [x] Documento do plano.
- [x] Baseline: `pytest tests -q` (586 testes) e comportamento de `/harness`/`/harness-*`.
- Critério: nenhuma mudança de código.

### F1 — `passthrough` no core
- [ ] Campo `passthrough` em `SubCommand` + validação.
- [ ] Ramo no `PackCommand.execute` (handler recebe `list[str]`).
- [ ] Testes do core para o novo modo.
- Critério: pacotes existentes intactos; `pytest tests -q` verde.

### F2 — Entradas viram packs reais
- [x] `harness_core/pack_manifest.py` (`HarnessPackManifest`, opções comuns, `capability_subs`).
- [x] `commands/packs/harness*/pack.py` com `PACK` + `TASKS` + `DEFAULT_LLM_DENIED`.
- [x] Handlers finos: `lifecycle`, `ask`, `hooks`, `common`, `shortcuts`.
- [x] `harness_core/commands.py`: funções de execução (sem despacho).
- [x] `harness_core/cli.py` reduzido a fachada de compatibilidade (`execute` → `PackCommand`).
- [x] `harness_core/packs.py` via `discover()`; fim do `KNOWN_PACKS`/`__package__`.
- [x] Remoção de `commands/harness*.py`.
- [x] `prompting.py`, `ops.py` e testes ajustados ao manifesto-objeto.
- Critério: mesmos 8 nomes, 41 tarefas, `harness tasks` com as mesmas contagens, `/help` inalterado em nomes.

### F3 — Guardas e documentação
- [x] Testes de layout: nenhum `commands/harness*.py`, 8 packs descobertos, `run` passthrough.
- [x] `AGENTS.md`, `README.md` e `commands/complements/harness/README.md` atualizados.
- [x] D1 marcada como substituída em `docs/plano-packs.md`.
- Critério: `pytest tests -q` verde + smoke `/help`, `/harness --help`.

### E — Extração de subcomandos (pré-requisito do F4)
- [x] `runs` e `env-check` removidos dos 7 packs de capacidade (saída idêntica; `runs` só no `/harness`).
- [x] `preprocess` e `env-check` removidos do `/harness` (usar `run code:skeleton` e `run env:check`).
- [x] `history` removido do `/harness-clean` (só existia para evitar colisão com o atalho `runs`).
- [x] Referências mortas corrigidas (TUI, parser e docs).
- Resultado: 50 entradas; nenhum subcomando movido para outro pack (os candidatos dependem do runtime do harness).

### F4 — Um único `/harness` (colapso lógico)
- [x] Capacidades movidas para `harness_core/capabilities.py` (dados puros).
- [x] Apenas `commands/packs/harness/` é registrado; os 7 packs de capacidade foram removidos.
- [x] `--capability` escopa `exec`, `tasks` e `prompt`; `run` aceita qualquer tarefa.
- [x] `engine` valida ownership pela família (`packs.allows`) e a negação do LLM é por tarefa.
- [x] `plugins.<chave>.enabled` e `plugins.harness.capabilities.<chave>.enabled` preservados.
- [x] Atalhos viraram subcomandos do `/harness` (`state-save`, `clean-runs`, ...).
- Critério: `pytest tests -q` verde; `/help` com 8 comandos; `/harness tasks --capability exec` = 7.

### F5 — Unificar runtime
**F5a (config única) executado:** a configuração do harness passou a viver na seção
`harness` do `automate.json`/`automate.local.json`; `--config` e
`HARNESS_CONFIG` aceitam JSON (seção ou standalone) e `workspace/harness.yaml` continua
como fallback legado. O `install.ps1` converte `harness.example.yaml` em JSON e grava no
overlay local. O protocolo de blocos continua YAML (PyYAML permanece).

**F5b (deps) executado:** `bootstrap.ensure_deps()` deixou de mutar o `sys.path` e agora
só verifica/instrui (`requirements-harness.txt` na raiz). O `install.ps1` instala esse
arquivo no interpretador do CLI (novo `-HostPython`, passado por `ops.install`); o venv
do plugin continua como `tools.python` (`py:run`), mas não é mais necessário para os
imports do CLI.

Fixture, vendor, workspace e `install.ps1` permanecem: são dados do pack, como `desktop/bin/`.

---

## 4. Decisões

| # | Decisão | Escolha |
|---|---|---|
| A | 8 packs ou 1? | **8 packs** na F2; colapso opcional na F4 |
| B | 41 schemas estáticos ou `passthrough`? | **`passthrough`** + subcomandos tipados no que é estável |
| C | Venv/config continuam privados? | **Sim** na F2; unificar só na F5, config antes das deps |
| D | Onde mora a tabela de tarefas? | **No `pack.py`** de cada pack (`TASKS` do `HarnessPackManifest`) |
| E | Atalhos (`state list`, `clean runs`) | Viram subcomandos reais (passthrough com tarefa fixa), preservando o comportamento |

---

## 5. O que não fazer

- Não mover `harness_core/` nem `tasks/` para `packs/`: quebra ~60 imports absolutos sem ganho.
- Não levar PyYAML/sqlglot/ast-grep ao `requirements.txt` raiz junto com a mudança de contrato.
- Não colapsar 8→1 antes de a F2 estar verde.

---

## 6. Aceitação final

- [x] `python -m pytest tests -q` verde (597 testes).
- [x] `discover()` devolve exatamente 8 packs do harness.
- [x] `commands/` sem `harness*.py` soltos (exceto `help.py`).
- [x] `/harness tasks` = 41; `/harness tasks --capability exec` = 7.
- [x] `/harness run <tarefa>` inalterado; `--help` por subcomando.
- [x] `harness install --check-only` funciona sem PyYAML no host.
- [x] `bootstrap.ensure_deps()` não altera o `sys.path`; `requirements-harness.txt` documenta o extra.
- [x] `mcp_server._command_for` continua roteando para o comando dono.

---

## 7. Execução

| Fase | Commit | Resumo |
|---|---|---|
| F0 | `docs(harness): plano de promocao a pack` | Diagnóstico, decisões e fases |
| F1 | `feat(packs): subcomando passthrough` | `SubCommand.passthrough` + validação + testes |
| F2 | `refactor(harness): 8 comandos viram packs do registry` | Manifestos, handlers, `commands.py`, `packs.py` via `discover()`; remoção dos comandos soltos |
| F3 | `test(harness): guardas e docs da promocao a pack` | Testes de layout, AGENTS/READMEs e D1 substituída |
| E | `refactor(harness): poda de subcomandos duplicados` | `runs`/`env-check` fora dos packs de capacidade; `preprocess`/`env-check`/`history` removidos |
| F4 | `refactor(harness): colapso logico em um unico pack` | Capacidades viram metadados; `--capability`; atalhos no `/harness` |
| F5a | `refactor(harness): config unica em JSON` | Seção `harness` no `automate.json`; YAML legado como fallback |
| F5b | `refactor(harness): deps explicitas sem sys.path` | `requirements-harness.txt`; `ensure_deps` só verifica; install no host |

F4 (colapsar 8→1) e F5 (config/deps) **não executadas** — ficam registradas como
próximos passos opcionais, na ordem config antes de deps.
