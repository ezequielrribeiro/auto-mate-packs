"""Execução de comandos do CLI a partir do watcher.

Cada linha é classificada pela política global do MCP e executada em um
subprocesso, como no servidor nativo. A escrita é bloqueada por padrão; o
watcher nunca executa shell.
"""

from __future__ import annotations

import fnmatch
import os
import re
import time
from dataclasses import dataclass

from automate.mcp import catalog, policy, runner
from automate.packs.config import load_config
from automate.parser import CommandParser
from automate.security import redact

from .config import Settings


@dataclass
class ExecutionResult:
    """Resultado de um comando observado."""

    command: str
    intent: str = ""
    status: str = "ok"  # ok | error | blocked | denied | skipped | dry-run
    exit_code: int = 0
    duration_ms: int = 0
    output: str = ""
    reason: str = ""
    prepared: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("ok", "dry-run")

    def to_dict(self) -> dict:
        return {
            "command": self.command,
            "intent": self.intent,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "output": self.output,
            "reason": self.reason,
            "prepared": self.prepared,
        }


def _normalize(name: str) -> str:
    return "/" + str(name or "").strip().lstrip("/").lower()


def _subcommand_of(args: list[str]) -> str | None:
    for token in args:
        if not token.startswith("-"):
            return token.lower()
    return None


def _strip_yes(args: list[str]) -> list[str]:
    return [
        token
        for token in args
        if token not in ("--yes", "--no-yes")
        and not token.startswith("--yes=")
    ]


class Executor:
    """Aplica a política e executa comandos do CLI."""

    def __init__(self, settings: Settings, config: dict | None = None):
        self.settings = settings
        self.config = load_config() if config is None else config

    # ------------------------------------------------------------------ gate
    def _blocked(
        self, command: str, intent: str, status: str, reason: str
    ) -> ExecutionResult:
        return ExecutionResult(
            command=command, intent=intent, status=status, reason=reason
        )

    def _gate(self, decision) -> tuple[str, str] | None:
        reason = decision.reason or "sem motivo informado"
        if decision.intent == "denied":
            return "denied", f"negado pela política: {reason}"
        if decision.intent == "destructive":
            if not self.settings.allow_destructive:
                return (
                    "blocked",
                    "comando destrutivo bloqueado; habilite "
                    "watcher.allow_destructive",
                )
            if not self.settings.allow_write:
                return (
                    "blocked",
                    "comando destrutivo exige watcher.allow_write e "
                    "watcher.allow_destructive",
                )
        elif decision.intent == "write" and not self.settings.allow_write:
            return (
                "blocked",
                "comando de escrita bloqueado; habilite watcher.allow_write",
            )
        return None

    def _allowed_by_list(self, line: str) -> bool:
        patterns = self.settings.allow_commands
        if not patterns:
            return True
        candidates = {line, line.lstrip("/")}
        return any(
            fnmatch.fnmatchcase(candidate, pattern)
            for pattern in patterns
            for candidate in candidates
        )

    def _denied_by_pattern(self, line: str) -> str | None:
        denied = policy.deny_reason(line, self.config)
        if denied:
            return denied
        for pattern in self.settings.deny_patterns:
            try:
                if re.search(pattern, line):
                    return f"padrão proibido: {pattern}"
            except re.error:
                continue
        return None

    def _supports(self, manifest, sub: str | None) -> tuple[bool, bool]:
        if manifest is None or not sub:
            return False, False
        try:
            return (
                catalog.supports(manifest, sub, "yes"),
                catalog.supports(manifest, sub, "no-clipboard"),
            )
        except Exception:  # noqa: BLE001 - catálogo é best-effort
            return False, False

    # ---------------------------------------------------------------- execute
    def execute_argv(
        self, argv: list[str], *, dry_run: bool = False
    ) -> ExecutionResult:
        argv = [str(item) for item in argv if str(item) != ""]
        if not argv:
            return self._blocked("", "", "skipped", "linha vazia")

        name = _normalize(argv[0])
        args = _strip_yes(argv[1:])
        command = " ".join([name, *args]).strip()
        decision = policy.classify(name, args, self.config)

        gate = self._gate(decision)
        if gate:
            return self._blocked(command, decision.intent, *gate)

        if not self._allowed_by_list(command):
            return self._blocked(
                command,
                decision.intent,
                "blocked",
                "fora de watcher.allow_commands",
            )

        denied = self._denied_by_pattern(command)
        if denied:
            return self._blocked(command, decision.intent, "blocked", denied)

        try:
            manifest = catalog.find(name, self.config)
        except Exception:  # noqa: BLE001 - catálogo é best-effort
            manifest = None
        sub = _subcommand_of(args)
        if manifest is not None and sub:
            try:
                if catalog.find_subcommand(manifest, sub) is None:
                    return self._blocked(
                        command,
                        decision.intent,
                        "blocked",
                        f"subcomando desconhecido: {sub}",
                    )
            except Exception:  # noqa: BLE001
                pass

        supports_yes, supports_clip = self._supports(manifest, sub)
        if decision.intent != "read" and supports_yes:
            args = [*args, "--yes"]
        if supports_clip:
            args = [*args, "--no-clipboard"]

        prepared = " ".join([name, *args]).strip()
        if dry_run:
            return ExecutionResult(
                command=command,
                intent=decision.intent,
                status="dry-run",
                output=prepared,
                reason="não executado (--dry-run)",
                prepared=prepared,
            )

        started = time.perf_counter()
        previous = os.environ.get("AUTOMATE_NO_CLIPBOARD")
        os.environ["AUTOMATE_NO_CLIPBOARD"] = "1"
        try:
            text, is_error = runner.invoke(
                [name.lstrip("/"), *args],
                timeout=self.settings.timeout,
                max_chars=self.settings.max_chars,
                cwd=runner.ROOT,
            )
        except Exception as exc:  # noqa: BLE001 - execução nunca derruba o loop
            text, is_error = f"falha ao executar o CLI: {exc}", True
        finally:
            if previous is None:
                os.environ.pop("AUTOMATE_NO_CLIPBOARD", None)
            else:
                os.environ["AUTOMATE_NO_CLIPBOARD"] = previous
        duration_ms = int((time.perf_counter() - started) * 1000)

        output = self._redact(text or "")
        return ExecutionResult(
            command=command,
            intent=decision.intent,
            status="error" if is_error else "ok",
            exit_code=1 if is_error else 0,
            duration_ms=duration_ms,
            output=output,
            prepared=prepared,
        )

    def run_line(self, line: str, *, dry_run: bool = False) -> ExecutionResult:
        """Converte uma linha do bloco em argv e executa."""
        name, args = CommandParser.parse(line)
        if not name:
            return self._blocked(line, "", "skipped", "linha vazia")
        return self.execute_argv([name, *args], dry_run=dry_run)

    def run_many(
        self, lines: list[str], *, dry_run: bool = False
    ) -> list[ExecutionResult]:
        return [self.run_line(line, dry_run=dry_run) for line in lines]

    # ----------------------------------------------------------------- redact
    def _redact(self, text: str) -> str:
        if not self.settings.redact or not text:
            return text
        try:
            node = redact.get_policy(self.config)
            safe, _stats = redact.redact_text(text, node)
            return safe
        except Exception:  # noqa: BLE001 - falha fechada: nunca devolve cru
            try:
                safe, _stats = redact.redact_text(text, redact.RedactPolicy())
                return safe
            except Exception:  # noqa: BLE001
                return "[saída omitida: falha ao aplicar redact]"
