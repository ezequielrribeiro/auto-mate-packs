# AGENTS.md — Auto-Mate Packs

Repositório dos packs oficiais do Auto-Mate. O núcleo da CLI fica em
`../auto-mate` (repositório separado) e é consumido como dependência editable
pelo workspace uv.

## Estrutura

- `packs/<nome>/` — um projeto independente por pack
  - `pyproject.toml` — distribuição e entry point `automate.packs`
  - `automate-pack.json` — manifesto lido pelo `/pack` e pelo `.matepack`
  - `src/automate_pack_<nome>/` — implementação
  - `skills/` — skills extras publicadas pelo pack (opcional)
- `tests/` — testes dos packs, incluindo `tests/mapper/`
- `scripts/release.py` — gera `.matepack` e `release.json`
- `packs/mapper/skills/automate-mapper/` — skill do pack `/mapper`
- `packs/brain/skills/automate-brain/` — skill do pack `/brain`
- `packs/playwright/skills/automate-playwright/` — skill do pack `/playwright`
- `packs/rag/skills/automate-rag/` — skill do pack `/rag`

Skills extras precisam do prefixo `automate-` (validado em `automate.plugins.schema`)
para serem removidas junto com o pack.

## Contrato

- `api = ">=3,<4"` em todos os manifestos.
- `runtime = "uv"` quando o pack tem `requirements.txt`; as dependências são
  instaladas por `/pack install` com `uv pip install --python <CLI>`.
- Handlers recebem `(pack, parsed)` e devolvem `(sucesso, dados | None)`.
- Não edite o pacote instalado; estado em `state_dir()`.

## Desenvolvimento

```powershell
uv sync --all-packages
uv run python -m pytest tests -q
```

Os packs são descobertos por entry point (não use `AUTOMATE_PACKS` junto com
`uv sync`, para evitar duplicidade).
