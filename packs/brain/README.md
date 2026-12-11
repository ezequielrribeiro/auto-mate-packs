# /brain

Pack de plugin do Auto-Mate (``automate_pack_brain``): handoff de sessão e notas
de conhecimento em **Markdown + frontmatter**, sem backend e sem dependência
nova (só stdlib).

```powershell
/pack install --ref packs/brain
```

## Store

Por padrão a raiz fica no state dir do usuário:
`<state_dir>/workspace/brain/<projeto>/`.

```text
<root>/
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
/brain init       [--project NOME] [--storage local|repo] [--root DIR] [--force] [--json]
/brain projects   [--json]
/brain checkpoint --summary "..." [--status in-progress|done|blocked]
                  [--next "..."]... [--decision "..."]... [--blocker "..."]...
                  [--tag a,b] [--touches ...] [--project NOME] [--from-git|--no-git] [--json]
/brain resume     [--project NOME] [--last N] [--budget TOKENS] [--full] [--json]
/brain note new   --title "..." [--kind adr|decision|concept|bug|runbook]
                  [--body "..."] [--body-file CAMINHO] [--tag ...] [--touches ...]
                  [--related kn-0001]... [--pin] [--suggest-touches] [--json]
/brain note list  [--kind ...] [--tag ...] [--touches ...] [--since AAAA-MM-DD]
                  [--limit N] [--json]
/brain note show  --id kn-0001 | --title "..." [--full] [--json]
/brain search     --query "..." [--kind ...] [--tag ...] [--touches ...]
                  [--since AAAA-MM-DD] [--limit N] [--json]
/brain links      --id kn-0001 [--json]
/brain verify     [--json]
```

Projeto efetivo: `--project` → `BRAIN_PROJECT` → `.automate.json` mais próximo
→ projeto cujo `repo_path` contém o cwd → `default` → slug do cwd.

## Configuração

Seção opcional `brain` no `automate.json` (o overlay local guarda os dados da
máquina):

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
