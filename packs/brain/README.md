# /brain

Handoff de sessão e notas de conhecimento em **Markdown + frontmatter** para um
projeto. O pack (`automate_pack_brain`) não tem backend nem dependência nova: só
stdlib.

```powershell
/pack install --ref packs/brain
```

## Store

A raiz padrão é o state dir do usuário (`<state_dir>`, por padrão
`%LOCALAPPDATA%\automate` ou `AUTOMATE_HOME`):

```text
<state_dir>/workspace/brain/<projeto>/
  brain.json              # metadados (conveniência; ids vêm da varredura)
  sessions/
    s-20261208-221503-fechamento.md
  knowledge/
    kn-0001-adr-cache.md
```

`/brain init --storage repo` grava `<repo>/.brain` — só use em repositório
privado, porque as notas ficam versionadas.

## Comandos

```text
/brain init [--project NOME] [--storage local|repo] [--root DIR] [--force] [--json]
/brain projects [--project NOME] [--json]
/brain checkpoint --summary "..." [--status in-progress|done|blocked]
                  [--next "..."]... [--decision "..."]... [--blocker "..."]...
                  [--tag a,b] [--touches ...]... [--project NOME]
                  [--from-git|--no-git] [--json]
/brain resume [--project NOME] [--last N] [--budget TOKENS] [--full] [--json]
/brain note new --title "..." [--project NOME] [--kind adr|decision|concept|bug|runbook]
                [--body "..."] [--body-file CAMINHO] [--tag ...] [--touches ...]...
                [--related kn-0001]... [--pin] [--suggest-touches] [--json]
/brain note list [--project NOME] [--kind ...] [--tag ...] [--touches ...]...
                 [--since AAAA-MM-DD] [--limit N] [--json]
/brain note show [--project NOME] [--id kn-0001] [--title "..."] [--full] [--json]
/brain note edit --id kn-0001 [--project NOME] [--title "..."] [--kind ...]
                 [--status active|superseded|archived] [--body "..."] [--body-file CAMINHO]
                 [--tag ...]... [--touches ...]... [--related kn-0001]...
                 [--pin|--no-pin] [--json]
/brain note delete --id kn-0001 [--project NOME] [--yes] [--force] [--json]
/brain search --query "..." [--project NOME] [--kind ...] [--tag ...]
              [--touches ...]... [--since AAAA-MM-DD] [--limit N] [--json]
/brain links --id kn-0001 [--project NOME] [--json]
/brain verify [--project NOME] [--json]
```

Projeto efetivo: `--project` → `BRAIN_PROJECT` → `.automate.json` mais próximo
→ projeto cujo `repo_path` contém o cwd → `default` → slug do cwd.

`note new`/`note edit --body-file` só leem arquivos dentro do diretório atual ou
do store do brain (com `realpath`) e até 1 MiB; fora dessas raízes o comando
recusa.

`note new` com corpo já contendo headings `## ...` grava o corpo como veio, sem
injetar o template (evita cabeçalhos repetidos).

`note edit` altera só os campos informados (atualiza `updated`, preserva
`created` e chaves desconhecidas); `--body`/`--body-file` substituem o corpo
literalmente; `--tag`, `--touches` e `--related` substituem a lista; título novo
não renomeia o arquivo. `note delete` exige `--yes` e recusa nota referenciada
em `related` de outra nota, a menos que use `--force`.

## Configuração

Seção opcional `brain` no `automate.json`; o overlay local guarda os dados da
máquina:

```json
"brain": {
  "default": "auto-mate-packs",
  "projects": {
    "auto-mate-packs": {
      "root": "%LOCALAPPDATA%/automate/workspace/brain/auto-mate-packs",
      "repo_path": "C:/projetos/auto-mate-packs"
    }
  },
  "resume": { "last": 1, "budget": 1200 },
  "search": { "limit": 8 },
  "checkpoint": { "git": true, "recent_commits": 3 }
}
```

## Fluxo com agente

```text
# início
/brain resume --json --budget 800

# durante
/brain note new --kind adr --title "..." --body "..."
/brain search --query "..."

# fim
/brain checkpoint --summary "..." --next "..." --blocker "..."
```
