"""``/desktop metrics``: relatório trimestral de métricas."""

import json
from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from automate_pack_desktop.work_analysis import WorkAnalysis
from automate.packs.config import desktop_metrics_file


def run(pack, parsed):
    metrics_file = parsed["file"]

    if not metrics_file:
        metrics_file = desktop_metrics_file()

    if not metrics_file:
        _console().print(
            "[bold red]Erro:[/] Informe --file ou configure o campo "
            "[yellow]\"desktop.metrics_file\"[/] em automate.json"
        )
        return False, {"error": "informe --file ou configure desktop.metrics_file"}

    return load_metrics(metrics_file)


def _console() -> Console:
    return Console(color_system=None, markup=False)


def load_metrics(metrics_file_path):
    try:
        with open(metrics_file_path, "r", encoding="utf-8") as metrics_file:
            daily_metrics = json.load(metrics_file)

        # Atualiza dias restantes
        goal_info = daily_metrics.get("goal_days_remaining", {})
        today_str = goal_info.get("today")
        days_remaining = goal_info.get("days", 0)
        current_date = datetime.now().strftime("%Y-%m-%d")

        if today_str != current_date:
            if days_remaining > 1:
                goal_info["days"] = days_remaining - 1
            goal_info["today"] = current_date

        daily_metrics["goal_days_remaining"] = goal_info

        # Persiste
        with open(metrics_file_path, "w", encoding="utf-8") as fh:
            json.dump(daily_metrics, fh, indent=4, ensure_ascii=False)

        work_analysis = WorkAnalysis(
            daily_metrics=daily_metrics, logging_file="log.txt"
        )

        metrics_information = work_analysis.get_trimester_metrics()
        report = _get_metrics_report_info(metrics_information)

        _print_report(report)

        return True, {"metrics": report, "file": metrics_file_path}

    except FileNotFoundError:
        _console().print("[bold red]Arquivo não encontrado.[/]")
        return False, {"error": f"arquivo não encontrado: {metrics_file_path}"}
    except Exception as exc:  # noqa: BLE001 - reportar e devolver falha
        _console().print(f"[bold red]Erro ao processar métricas:[/] {exc}")
        return False, {"error": str(exc)}


def _get_metrics_report_info(metrics_information):
    remaining_hours = metrics_information.get("trimester_goal") - (
        metrics_information.get("trimester_hours_done")
        + metrics_information.get("trimester_hours_adjust")
    )

    return {
        "goal": metrics_information.get("trimester_goal"),
        "done": metrics_information.get("trimester_hours_done"),
        "adjust": metrics_information.get("trimester_hours_adjust"),
        "total": (
            metrics_information.get("trimester_hours_done")
            + metrics_information.get("trimester_hours_adjust")
        ),
        "remaining_hours": remaining_hours if remaining_hours > 0 else 0,
        "remaining_days": metrics_information.get("trimester_remaining_days"),
        "hours_per_day": max(
            0, metrics_information.get("trimester_hours_per_day")
        ),
        "percent": metrics_information.get("trimester_percent"),
    }


def _print_report(report):
    def clean(value):
        if isinstance(value, str):
            return value.replace("|", "").strip()
        return value

    table = Table(title="📊 Relatório do Trimestre", show_lines=True)

    table.add_column("Métrica", style="cyan", no_wrap=True)
    table.add_column("Valor", justify="right")

    table.add_row("Meta total", str(clean(report["goal"])))
    table.add_row("Horas trabalhadas", str(clean(report["done"])))
    table.add_row("Ajustes", str(clean(report["adjust"])))
    table.add_row("Total realizado", str(clean(report["total"])))
    table.add_row("Progresso", f"{clean(report['percent'])}%")
    table.add_row("Horas restantes", str(clean(report["remaining_hours"])))
    table.add_row("Dias restantes", str(clean(report["remaining_days"])))
    table.add_row("Horas/dia necessárias", str(clean(report["hours_per_day"])))

    _console().print(Panel(table, expand=False))
