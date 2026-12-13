# /llm

Envia um prompt em texto plano para a API do CapoeiraHost e imprime a resposta.
O pack é `automate_pack_llm` e depende de `requests`.

```powershell
/pack install --ref packs/llm
```

## Comandos

```text
/llm send --prompt <texto> [--host <host>] [--port <porta>] [--model <modelo>]
          [--system <texto>] [--new-chat] [--timeout <segundos>]
```

## Configuração

O pack não lê seção do `automate.json`; os padrões vêm das flags: host
`127.0.0.1`, porta `8765`, modelo `gemini-pro` e timeout de `180` segundos.

`--new-chat` é tri-state: omisso não envia o campo (o servidor decide),
`--new-chat` envia `true` e `--no-new-chat` envia `false`.
