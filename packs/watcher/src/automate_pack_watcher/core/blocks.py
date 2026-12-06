"""Extração e parsing dos blocos ```automate.

O bloco contém **linhas de comando** do CLI, uma por linha. O contrato YAML
antigo (``harness: 1`` / ``task: ...``) foi retirado com o ``exec`` e não volta:
sem PyYAML, sem shell e sem tarefas nomeadas.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

BLOCK_RE = re.compile(
    r"^[ \t]*```automate[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$",
    re.DOTALL | re.MULTILINE,
)
RESULT_RE = re.compile(r"^[ \t]*```automate-result\b", re.MULTILINE)
RESULT_BLOCK_RE = re.compile(
    r"^[ \t]*```automate-result[ \t]*\r?\n.*?^[ \t]*```[ \t]*\r?$",
    re.DOTALL | re.MULTILINE,
)


@dataclass
class ParsedText:
    """Resultado do parsing de um texto observado."""

    commands: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blocks: int = 0
    truncated: bool = False

    @property
    def empty(self) -> bool:
        return not self.commands


def extract_blocks(text: str) -> list[str]:
    """Conteúdo dos fences ``automate``, na ordem de aparição.

    Blocos ``automate-result`` são removidos antes da extração para que um
    resultado que contenha um fence de comando no detalhe não seja reexecutado.
    """
    clean = RESULT_BLOCK_RE.sub("", text or "")
    return [
        textwrap.dedent(match.group(1)).strip("\r\n")
        for match in BLOCK_RE.finditer(clean)
    ]


def has_blocks(text: str) -> bool:
    return bool(BLOCK_RE.search(text or ""))


def is_result_only(text: str) -> bool:
    """Texto que contém apenas blocos ``automate-result``."""
    return bool(RESULT_RE.search(text or "")) and not has_blocks(text or "")


def _parse_block(raw: str, parsed: ParsedText, *, max_commands: int) -> None:
    for line in (raw or "").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if not text.startswith("/"):
            parsed.warnings.append(f"linha ignorada (não começa com /): {text}")
            continue
        if max_commands and len(parsed.commands) >= max_commands:
            parsed.truncated = True
            return
        parsed.commands.append(text)


def parse_text(
    text: str,
    *,
    max_commands: int = 0,
    allow_bare: bool = False,
) -> ParsedText:
    """Extrai comandos de um texto com fences ``automate``.

    ``allow_bare`` trata o texto inteiro como um bloco quando não há fence (útil
    para ``/watcher run --text`` e ``--file``). Blocos ``automate-result`` são
    ignorados, o que evita executar a própria saída do watcher.
    """
    parsed = ParsedText()
    blocks = extract_blocks(text)
    if (
        not blocks
        and allow_bare
        and str(text or "").strip()
        and not RESULT_RE.search(text or "")
    ):
        blocks = [str(text)]
    parsed.blocks = len(blocks)
    for block in blocks:
        _parse_block(block, parsed, max_commands=max_commands)
        if parsed.truncated:
            break
    return parsed
