"""Montagem do prompt do ``/rag ask`` com orçamento por prioridade."""

from __future__ import annotations

DEFAULT_CHARS_PER_TOKEN = 4
PRIORITY = ("rag", "map", "brief", "skeleton", "db", "code")
MIN_USEFUL_CHARS = 200


def _base(key: str) -> str:
    return key.split(":", 1)[0]


def _priority(key: str) -> int:
    base = _base(key)
    return PRIORITY.index(base) if base in PRIORITY else len(PRIORITY)


def estimate_tokens(text: str, chars_per_token: int = DEFAULT_CHARS_PER_TOKEN) -> int:
    return -(-len(text or "") // max(int(chars_per_token or 1), 1))


def _cut(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    keep = max(limit - 160, 0)
    omitted = len(text) - keep
    return (
        text[:keep].rstrip()
        + f"\n[truncado: {omitted} caractere(s) omitido(s). "
        "Aumente --budget ou peça a parte com /rag search.]",
        True,
    )


def _dedupe(text: str, seen: set[str]) -> str:
    lines = []
    for line in text.split("\n"):
        key = line.strip()
        if len(key) >= 24:
            if key in seen:
                continue
            seen.add(key)
        lines.append(line)
    return "\n".join(lines)


def fit_sections(
    question: str,
    sections: list[tuple[str, str, str]],
    budget_tokens: int | None,
    chars_per_token: int = DEFAULT_CHARS_PER_TOKEN,
) -> tuple[str, list[str]]:
    """Monta o prompt e devolve ``(texto, linhas_de_uso)``."""
    head = f"Pergunta: {question}\n"
    ordered = sorted(sections, key=lambda item: _priority(item[0]))

    seen: set[str] = set()
    prepared = [(key, title, _dedupe(text, seen)) for key, title, text in ordered]

    limit = None if not budget_tokens else int(budget_tokens) * int(chars_per_token or 1)
    reserve = 140 + 48 * len(prepared)
    remaining = None if limit is None else max(limit - len(head) - reserve, 0)
    parts = [head]
    usage: list[str] = []

    for key, title, text in prepared:
        block_head = f"\n## {title}\n\n"
        if remaining is None:
            parts.append(block_head + text + "\n")
            usage.append(f"{key}: {estimate_tokens(text, chars_per_token)} tok")
            continue

        room = remaining - len(block_head)
        if room < MIN_USEFUL_CHARS:
            usage.append(
                f"{key}: omitido (~{estimate_tokens(text, chars_per_token)} tok)"
            )
            continue
        shown, cut = (
            (text, False) if len(text) <= room else _cut(text, max(room - 260, 80))
        )
        parts.append(block_head + shown + "\n")
        remaining -= len(block_head) + len(shown) + 1
        used = estimate_tokens(shown, chars_per_token)
        usage.append(f"{key}: {used} tok" + (" (truncado)" if cut else ""))

    prompt = "".join(parts).rstrip("\n") + "\n"
    if limit is not None or usage:
        total = estimate_tokens(prompt, chars_per_token)
        footer = "\n## Uso do orçamento\n\n" + "\n".join(f"- {line}" for line in usage)
        footer += f"\n- total: ~{total} tok"
        if budget_tokens:
            footer += f" de {budget_tokens}"
        prompt += footer + "\n"
    return prompt, usage
