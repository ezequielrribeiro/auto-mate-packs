---
name: automate-brain
description: Retomar e encerrar sessões de trabalho com o Auto-Mate /brain (handoff, decisões duráveis, busca lexical em Markdown).
license: MIT
compatibility: Requer o pack /brain instalado (`/pack install --ref packs/brain`); sem dependências além do CLI.
metadata:
  version: "1.0"
  homepage: https://github.com/ezequielrribeiro/auto-mate-packs
---

# /brain

Use quando a tarefa envolver **retomar contexto** entre sessões, **encerrar o
trabalho** deixando um handoff, ou **guardar conhecimento** que vale além da
sessão (ADR, decisão, bug, runbook).

O store é Markdown puro (`sessions/` + `knowledge/`), legível por Obsidian,
VS Code e `rg`. O pack funciona sem o `/mapper`, sem `/rag` e sem backend.

## Fluxo

1. **Antes de codar:** `/brain resume --budget 800`. Leia `Estado atual`,
   `Próximos passos` e `Bloqueios`; o índice lista as notas sem corpo.
2. **Conhecimento durável:** `/brain note new --kind adr --title "..." --body "..."`.
3. **Durante:** `/brain search --query "..."` devolve trechos; `note show --id`
   devolve a nota inteira; `note edit --id ...` altera só os campos passados;
   `note delete --id ... --yes` exclui (recusa se referenciada em `related` sem
   `--force`).
4. **Ao encerrar:** `/brain checkpoint --summary "..." --next "..." --blocker "..."`.
   A nota de sessão é gravada com branch/commit/arquivos alterados do git.

## Regras

- Nunca edite `brain.json` à mão; `init`/`verify` mantêm o metadado.
- `checkpoint` e `note new` nunca sobrescrevem: colisão recebe sufixo.
- `note new` com corpo que já tem headings `## ...` não injeta o template.
- `note edit` altera só campos informados; `--body`/`--body-file` substituem o
  corpo; `--tag`/`--touches`/`--related` substituem a lista; título novo mantém
  o nome do arquivo.
- `note delete` exige `--yes`; se outra nota referencia o id em `related`, exige
  `--force`.
- `--body-file` (em `new` e `edit`) só aceita arquivo dentro do diretório atual
  ou do store do brain (até 1 MiB); prefira `--body` para textos curtos.
- `touches` usam a normalização do `/mapper` (`\`→`/`, minúsculas).
- Projeto: `--project` → `BRAIN_PROJECT` → `.automate.json` mais próximo →
  `repo_path` que contém o cwd → `default` → slug do cwd.
- `--json` devolve payload com `schema` (`brain.resume.v1`, `brain.search.v1`, …)
  e caminhos relativos à raiz do store.
- `--storage repo` só em repositório privado: as notas vão para o diff.
- Sem `--budget` o `resume` usa `brain.resume.budget` (padrão 1200 tokens,
  4 caracteres/token) e marca o que foi omitido.
