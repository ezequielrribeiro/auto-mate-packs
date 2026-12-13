# /web

Converte uma página web em Markdown e captura a página aberta em um Chrome
controlado. O pack (`automate_pack_web`) usa `requests`, `beautifulsoup4`,
`markdownify` e `selenium`.

```powershell
/pack install --ref packs/web
```

## Comandos

```text
/web convert --site <url> [--format md]
/web capture start
/web capture [--format md]
/web capture stop
```

- `convert` baixa a URL e grava o Markdown — sem ação, `capture` executa a ação
  `capture`.
- `capture start` abre o Chrome controlado; `capture` salva a página atual e
  `capture stop` encerra o navegador.
- O Markdown é salvo no **diretório atual** como `<titulo>-<timestamp>.md`.
