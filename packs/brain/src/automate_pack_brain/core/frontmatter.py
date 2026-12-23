"""Parser/emissor do subconjunto YAML usado no frontmatter do ``/brain``.

Suporta escalares (texto, inteiro, booleano, ``null``), listas inline
(``[a, b]``), listas em bloco (``- item``) e mapeamentos aninhados por
indentação. Comentários não são preservados; chaves desconhecidas sobrevivem ao
round-trip porque o mapeamento inteiro é mantido na ordem original.

Sem dependência de ``pyyaml``: o pack só usa stdlib.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

_SAFE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./ ,:@+=&()\[\]-]*$")
_RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~", ""}
_INT_RE = re.compile(r"^[-+]?\d+$")


class FrontmatterError(ValueError):
    """Frontmatter fora do subconjunto suportado."""


@dataclass
class Document:
    """Frontmatter (na ordem do arquivo) + corpo."""

    data: dict
    body: str

    def get(self, key: str, default=None):
        return self.data.get(key, default)


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------
def _indent(raw: str) -> int:
    return len(raw) - len(raw.lstrip(" "))


def parse_value(text: str):
    text = (text or "").strip()
    if not text:
        return None
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            return json.loads(text)
        except ValueError as exc:
            raise FrontmatterError(f"texto entre aspas inválido: {text!r}") from exc
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text.startswith("[") and text.endswith("]"):
        return [_forgiving(part) for part in _split_flow(text[1:-1])]
    if text.startswith("{"):
        raise FrontmatterError(f"mapeamento inline não suportado: {text!r}")
    low = text.lower()
    if low in ("null", "~", "none"):
        return None
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if _INT_RE.match(text):
        return int(text)
    return text


def _forgiving(text: str):
    try:
        return parse_value(text)
    except FrontmatterError:
        return text


def _split_flow(text: str) -> list[str]:
    parts: list[str] = []
    buffer: list[str] = []
    quote: str | None = None
    depth = 0
    for char in text:
        if quote:
            buffer.append(char)
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            buffer.append(char)
        elif char == "[":
            depth += 1
            buffer.append(char)
        elif char == "]":
            depth -= 1
            buffer.append(char)
        elif char == "," and depth == 0:
            parts.append("".join(buffer))
            buffer = []
        else:
            buffer.append(char)
    parts.append("".join(buffer))
    return [part.strip() for part in parts if part.strip()]


def _collect_block(lines: list[str], index: int) -> tuple[list[str], int]:
    block: list[str] = []
    cursor = index
    while cursor < len(lines):
        raw = lines[cursor]
        if not raw.strip():
            block.append("")
            cursor += 1
            continue
        if _indent(raw) == 0:
            break
        block.append(raw)
        cursor += 1
    while block and not block[-1].strip():
        block.pop()
    return block, cursor


def _dedent(lines: list[str]) -> list[str]:
    indents = [_indent(raw) for raw in lines if raw.strip()]
    cut = min(indents) if indents else 0
    return [raw[cut:] if raw.strip() else "" for raw in lines]


def _parse_sequence(lines: list[str]) -> list:
    items: list = []
    cursor = 0
    while cursor < len(lines):
        raw = lines[cursor]
        if not raw.strip():
            cursor += 1
            continue
        stripped = raw.strip()
        if not stripped.startswith("-"):
            raise FrontmatterError(f"item de lista inválido: {stripped!r}")
        rest = stripped[1:].strip()
        cursor += 1
        if rest:
            items.append(parse_value(rest))
            continue
        block, cursor = _collect_block(lines, cursor)
        items.append(_parse_block(block) if any(line.strip() for line in block) else None)
    return items


def _parse_block(lines: list[str]):
    lines = _dedent(lines)
    first = next((line for line in lines if line.strip()), "")
    if first.lstrip().startswith("-"):
        return _parse_sequence(lines)
    return _parse_mapping(lines)


def _parse_mapping(lines: list[str]) -> dict:
    data: dict = {}
    cursor = 0
    total = len(lines)
    while cursor < total:
        raw = lines[cursor]
        if not raw.strip() or raw.lstrip().startswith("#"):
            cursor += 1
            continue
        if _indent(raw):
            raise FrontmatterError(
                f"indentação inesperada na linha {cursor + 1}: {raw!r}"
            )
        key, separator, rest = raw.partition(":")
        key = key.strip()
        if not separator or not key:
            raise FrontmatterError(f"linha sem 'chave:' na linha {cursor + 1}: {raw!r}")
        rest = rest.strip()
        cursor += 1
        if rest and not rest.startswith("#"):
            data[key] = parse_value(rest)
            continue
        block, cursor = _collect_block(lines, cursor)
        if any(line.strip() for line in block):
            data[key] = _parse_block(block)
        else:
            data[key] = None
    return data


def parse(text: str) -> Document:
    """Interpreta o documento; sem ``---`` inicial, tudo é corpo."""
    text = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return Document({}, text)

    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            end = index
            break
    if end is None:
        raise FrontmatterError("frontmatter sem fechamento '---'")

    data = _parse_mapping(lines[1:end])
    body = "\n".join(lines[end + 1 :])
    if body.startswith("\n"):
        body = body[1:]
    return Document(data, body)


# ---------------------------------------------------------------------------
# Escrita
# ---------------------------------------------------------------------------
def dump(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    needs_quotes = (
        text != text.strip()
        or text.lower() in _RESERVED
        or bool(_INT_RE.match(text))
        or not _SAFE_RE.match(text)
        or ": " in text
        or " #" in text
        or text.startswith(("-", "?", ":"))
    )
    if needs_quotes:
        return json.dumps(text, ensure_ascii=False)
    return text


def _dump_flow(value) -> str:
    """Item de lista inline: vírgula/colchetes quebrariam o fluxo YAML."""
    if isinstance(value, str) and any(char in value for char in ",[]"):
        return json.dumps(value, ensure_ascii=False)
    return dump(value)


def _emit_mapping(data: dict, indent: int = 0) -> list[str]:
    pad = " " * indent
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, dict):
            if not value:
                lines.append(f"{pad}{key}: {{}}")
                continue
            lines.append(f"{pad}{key}:")
            lines.extend(_emit_mapping(value, indent + 2))
        elif isinstance(value, (list, tuple)):
            lines.append(
                f"{pad}{key}: [{', '.join(_dump_flow(item) for item in value)}]"
            )
        else:
            lines.append(f"{pad}{key}: {dump(value)}")
    return lines


def render(data: dict, body: str = "") -> str:
    """Emite o documento completo (LF, sem BOM)."""
    lines = ["---", *_emit_mapping(data), "---"]
    text = "\n".join(lines) + "\n"
    clean = (body or "").strip("\n")
    if clean:
        text += "\n" + clean + "\n"
    return text
