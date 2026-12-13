"""Tarefa prompt: monta o prompt de instrução do LLM com o catálogo vivo."""

from automate_pack_mapper.core import packs
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec

# Tamanho máximo dos parâmetros/descrição em cada linha do catálogo.
MAX_PARAMS = 6
MAX_DESCRIPTION = 100
CATALOG_PLACEHOLDER = "__CATALOGO__"

INSTRUCTIONS = """Você está conectado a um mapper local de mapeamento de um sistema legado (PHP, MySQL, JS).
Você NÃO tem acesso direto a arquivos, terminal ou banco de dados.

Para executar uma tarefa, use a ferramenta MCP `automate_execute` (ou a CLI):

```json
{ "command": "/mapper run <tarefa> --chave=valor" }
```

Use `automate_commands`/`automate_help` para descobrir tarefas e parâmetros.

__CATALOGO__
Regras:
1. Use apenas tarefas do catálogo acima. Tarefas negadas ao MCP serão recusadas.
2. Navegue por busca determinística (JIT), não por resumo. O mapa do código é só um
   índice: comece por ele, depois siga `code:outline` -> `code:symbol`
   -> `code:read` com intervalo de linhas. Nunca peça o repositório inteiro.
   Antes de cada pedido, declare em uma linha a hipótese que ele testa.
3. Faça no máximo 6 chamadas por pergunta. Não repita uma busca com o mesmo pattern;
   se precisar de mais contexto, mude `path`, `glob` ou o pattern.
4. Sempre cite `arquivo:linha` nas conclusões. Baseie-se apenas nas respostas recebidas.
5. Se um resultado vier com `[truncado: ...]` ou `truncated: true`, siga a dica de
   continuação indicada (`path`, `start`/`end`, `max_results`, `level=dir`) em vez de
   supor o que faltou ou repetir a mesma chamada. O esqueleto é só um índice: para
   detalhar um diretório use `code:skeleton level=dir path=<diretório>`.
6. Prefira tarefas de leitura para investigar antes de propor mudanças.
7. Para alterar código fora do mapper, o usuário aplica o patch com `git apply`
   ou uma task do `/dev run`; o mapa não altera arquivos do repositório.
8. Nunca invente resultados. Se o status for failure/error/denied/timeout, leia o
   summary/details antes de tentar de novo.
9. Dados pessoais e segredos aparecem mascarados nos resultados (`[redact: ...]`);
   não tente contorná-los."""


def _short(text: str, limit: int = MAX_DESCRIPTION) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _params(spec) -> str:
    """``(obrigatórios, opcionais?)`` da tarefa, sem estourar a linha."""
    if spec is None:
        return ""
    names = [str(name) for name in (spec.required or [])]
    names += [f"{name}?" for name in (spec.optional or [])]
    if not names:
        return ""
    if len(names) > MAX_PARAMS:
        names = names[:MAX_PARAMS] + ["…"]
    return f" ({', '.join(names)})"


def _task_lines(pack: str, specs: dict) -> list[str]:
    lines = []
    for name in packs.pack_tasks(pack):
        spec = specs.get(name)
        # ``(read)`` em vez de ``[read]``: colchetes são interpretados como markup
        # no TUI (Rich) e sumiriam da saída exibida.
        intent = f" ({spec.intent})" if spec is not None else ""
        description = ""
        if spec is not None and spec.description:
            description = f" — {_short(spec.description)}"
        lines.append(f"- `{name}`{intent}{_params(spec)}{description}")
    return lines


def _denied(config: dict) -> str:
    """Frase com as tarefas que um bloco do LLM não executa (config explícita)."""
    policy = (config or {}).get("policy") or {}
    allowed = policy.get("llm_allowed_tasks")
    if allowed is not None:
        names = ", ".join(f"`{item}`" for item in allowed) or "(nenhuma)"
        return f"Blocos do LLM só executam `policy.llm_allowed_tasks`: {names}"
    denied = policy.get("llm_denied_tasks") or ()
    names = ", ".join(f"`{task}`" for task in sorted(str(item) for item in denied))
    return (
        f"Blocos do LLM NÃO executam: {names or '(nenhuma)'} — "
        "só o usuário, pela linha de comando"
    )


def _catalog(ctx) -> str:
    """Catálogo montado na execução: nunca fica desatualizado em relação aos packs."""
    from automate_pack_mapper.core.catalog import all_tasks

    specs = {spec.name: spec for spec in all_tasks()}
    config = getattr(ctx, "config", None) or {}

    lines = ["## Catálogo (lido do registro a cada execução)", ""]
    lines.append("Tarefas de mapeamento do `/mapper`:")
    lines.extend(_task_lines("mapper", specs))
    lines += [
        "",
        "Tarefas de core, aceitas por qualquer comando: `env:check`, `prompt`.",
        "",
        f"{_denied(config)}.",
        "",
    ]
    return "\n".join(lines)


def handle(ctx, params):
    prompt = INSTRUCTIONS.replace(CATALOG_PLACEHOLDER, _catalog(ctx))
    return TaskResult(True, "prompt do LLM com o catálogo atualizado", details=prompt)


register(
    TaskSpec(
        name="prompt", pack="core",
        intent="read",
        description="Monta o prompt de instrução do LLM com o catálogo vivo",
        required=[],
        optional=[],
        handler=handle,
    )
)
