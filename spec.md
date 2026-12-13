# Spec — Auto-Mate Packs

## Objetivo

Distribuir os packs oficiais do Auto-Mate separadamente do núcleo da CLI.

## Escopo

- Packs `brain`, `desktop`, `dev`, `docker`, `mapper`, `rag` e `watcher`
- Skills extras dos packs
- Manifesto `release.json` com `core_api` e artefatos `.matepack`

## Fora do escopo

- TUI, task runner, MCP e empacotador do núcleo (repositório `auto-mate`)
- Instalador do núcleo
- Configuração de agentes

## Contrato de release

Cada pack é um `.matepack` (zip com `pack.json` + package). O `release.json`
lista `command`, `version`, `api`, `file` e `sha256`. O núcleo lê esse manifesto
em `packs_release`.
