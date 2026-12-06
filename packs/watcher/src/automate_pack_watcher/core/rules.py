"""Regras da pasta observada e expansão de placeholders.

A regra escolhe o que fazer com cada arquivo novo: executar os blocos do
arquivo, executar um comando ou ignorar. Placeholders são resolvidos por token,
nunca por shell.
"""

from __future__ import annotations

import fnmatch
import os
import shlex
import subprocess

from automate.parser import CommandParser

from .config import Rule, SourceConfig


def matches(pattern: str, relative: str) -> bool:
    rel = (relative or "").replace("\\", "/")
    name = rel.rsplit("/", 1)[-1]
    if "/" in pattern:
        return fnmatch.fnmatchcase(rel, pattern)
    return fnmatch.fnmatchcase(name, pattern)


def rule_for(source: SourceConfig, relative: str) -> Rule:
    """Primeira regra que casar; sem regra, ``blocks``."""
    if source.command:
        return Rule(match="*", action="command", command=source.command)
    for rule in source.rules:
        if matches(rule.match, relative):
            return rule
    return Rule(match="*", action="blocks")


def _quote(value: str) -> str:
    if not value:
        return '""'
    if os.name == "nt":
        return subprocess.list2cmdline([value])
    return shlex.quote(value)


def _values(path: str, mtime: float) -> dict[str, tuple[str, str]]:
    absolute = os.path.abspath(path)
    directory = os.path.dirname(absolute)
    name = os.path.basename(absolute)
    stem, ext = os.path.splitext(name)
    return {
        "file": (absolute, _quote(absolute)),
        "dir": (directory, _quote(directory)),
        "name": (name, _quote(name)),
        "stem": (stem, _quote(stem)),
        "ext": (ext, _quote(ext)),
        "mtime": (str(int(mtime or 0)), str(int(mtime or 0))),
    }


def _expand_token(token: str, values: dict[str, tuple[str, str]]) -> str:
    for key, (raw, quoted) in values.items():
        if token == "{" + key + "}":
            return raw
        if token == "{" + key + "_q}":
            return quoted
    for key, (raw, quoted) in values.items():
        token = token.replace("{" + key + "_q}", quoted)
        # Placeholder embutido em um token maior precisa de citação para o
        # parser do CLI não quebrar o caminho em vários argumentos.
        token = token.replace("{" + key + "}", quoted)
    return token


def expand_argv(template: str, *, path: str, mtime: float = 0.0) -> list[str]:
    """Converte ``command`` em argv, substituindo placeholders por token."""
    name, argv = CommandParser.parse(template)
    if not name:
        raise ValueError("comando da regra vazio")
    values = _values(path, mtime)
    return [name, *(_expand_token(token, values) for token in argv)]
