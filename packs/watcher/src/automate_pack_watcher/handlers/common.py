"""Saída compartilhada dos handlers do watcher."""

from __future__ import annotations

from rich.markup import escape


def print_start(result) -> None:
    color = "green" if result.success else "red"
    print(f"[{color}]{escape(result.message)}[/{color}]")
    if result.log:
        print(f"log: {escape(result.log)}")
    if result.summary is not None:
        summary = result.summary
        print(
            f"ciclos: {summary.cycles} • comandos: {summary.processed} "
            f"• erros: {summary.errors} • ignorados: {summary.skipped}"
        )
        print(f"motivo: {escape(summary.stop_reason)}")


def print_stop(results) -> bool:
    if not results:
        print("[yellow]nenhum watcher em execução.[/yellow]")
        return True
    success = True
    for result in results:
        color = "green" if result.success else "red"
        print(f"[{color}]{escape(result.message)}[/{color}]")
        success = success and result.success
    return success


def print_status(instances, *, tail: bool = True) -> None:
    if not instances:
        print("[yellow]nenhum watcher registrado.[/yellow]")
        return
    for item in instances:
        state = "rodando" if item.running else "parado"
        kind = f" [{item.type}]" if item.type else ""
        pid = f" PID {item.pid}" if item.pid else ""
        print(f"{escape(item.name)}{escape(kind)}: {state}{pid}")
        if item.stop_pending:
            print("  stop pendente")
        if item.state.last_event:
            print(
                f"  último evento: {escape(item.state.last_event)} "
                f"(ciclos {item.state.cycles}, comandos {item.state.processed}, "
                f"erros {item.state.errors}, ignorados {item.state.skipped})"
            )
        if item.state.stop_reason:
            print(f"  motivo: {escape(item.state.stop_reason)}")
        if tail and item.tail:
            print("  --- log ---")
            for line in item.tail.splitlines():
                print(f"  {escape(line)}")
        print()
