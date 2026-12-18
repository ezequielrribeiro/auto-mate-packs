# Auto-Mate Packs

Packs oficiais do [Auto-Mate](https://github.com/ezequielrribeiro/auto-mate).
O núcleo da CLI é publicado separadamente; este repositório contém apenas os
packs e o manifesto de release deles.

## Packs

| Pack | Descrição |
|---|---|
| `/brain` | Handoff de sessão e notas de conhecimento em Markdown |
| `/desktop` | Apps, workspaces e métricas no Windows |
| `/dev` | Task runner e scaffold de packs |
| `/docker` | Ambientes e containers Docker |
| `/mapper` | Mapeamento de código-fonte e banco |
| `/playwright` | Interface para o playwright-cli (browser, snapshots, rede e debug) |
| `/rag` | RAG local de documentos (ingestão e busca híbrida) |
| `/watcher` | Observadores de clipboard e pasta |

Cada `packs/<nome>/README.md` documenta os comandos exatos e a configuração do
pack; instale com `/pack install --ref packs/<nome>` ao desenvolver.

`/llm` e `/web` foram retirados do manifesto. O `/pack update --all` não
desinstala pack ausente do manifesto: rode uma vez
`auto-mate /pack remove --name llm` e `auto-mate /pack remove --name web`.

## Instalação

Instale primeiro o núcleo:

```powershell
irm https://github.com/ezequielrribeiro/auto-mate/releases/latest/download/install.ps1 | iex
```

O instalador baixa o `release.json` deste repositório e instala os `.matepack`
com `auto-mate /pack install`. Para instalar manualmente:

```text
auto-mate /pack install --ref <pack>-<versão>.matepack
auto-mate /pack list
auto-mate /pack doctor
```

## Desenvolvimento

Clone os dois repositórios lado a lado:

```text
C:\projetos\auto-mate
C:\projetos\auto-mate-packs
```

O `pyproject.toml` raiz usa `automate` como dependência editable do repositório
irmão.

```powershell
uv sync --all-packages
uv run python -m pytest tests -q
uv run python scripts/release.py --clean
```

## Release

Cada pack é publicado como `.matepack`. O `release.json` deste repositório
declara `core_api` e a lista de packs; o núcleo aponta para ele em
`packs_release`.

```text
dist/
  brain-<versão>.matepack
  mapper-<versão>.matepack
  release.json
  SHA256SUMS
```

A sequência de release é: núcleo primeiro, packs depois.

## Licença

MIT.
