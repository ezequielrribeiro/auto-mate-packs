"""``/desktop task``: controle de tarefas em uma nova janela."""

import subprocess
import sys

from automate.packs.helpers.proc import ps_launch

from automate_pack_desktop.tasks.domain import TaskState
from automate_pack_desktop.tasks.services import TaskService


def run(pack, parsed):
    action = parsed.action

    if action == "list":
        try:
            service = TaskService()
            tasks = service.list_all()
        except Exception as exc:  # noqa: BLE001 - tasks.json corrompido etc.
            print(f"[ERRO] {exc}")
            return False, {"error": str(exc)}

        if not tasks:
            print("Nenhuma task cadastrada.")
            return True, {"tasks": []}

        print("📋 TASKS CADASTRADAS\n")
        for task in tasks:
            status = _format_status(task["status"])
            print(f"  • {task['codigo']}    {status}    {_fmt(task['total'])}")

        return True, {"tasks": tasks}

    if action == "report":
        codigo = parsed["code"]
        try:
            service = TaskService()
            report = service.report(codigo)
        except Exception as exc:  # noqa: BLE001 - task ausente/arquivo inválido
            print(f"[ERRO] {exc}")
            return False, {"error": str(exc)}
        _print_report(report)
        return True, {"report": report}

    # Monta comando da tool
    codigo = parsed["code"]
    cmd = [
        sys.executable,
        "-m",
        "automate_pack_desktop.tasks.cli",
        action,
        codigo,
    ]

    # Monta comando PowerShell
    ps_command = (
        "(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; "
        + subprocess.list2cmdline(cmd)
    )

    # Abre nova janela do PowerShell
    if not ps_launch(ps_command, width=70, height=20):
        return False, {"error": "falha ao abrir o PowerShell"}
    print("Task iniciada em nova janela.")
    return True, {"action": action, "code": codigo, "opened": True}


def _fmt(td):
    s = int(td.total_seconds())
    return f"{s//3600:02}:{(s%3600)//60:02}:{s%60:02}"


def _format_status(state):
    if state == TaskState.RUNNING:
        return "▶ running"
    if state == TaskState.PAUSED:
        return "⏸ paused"
    if state == TaskState.FINISHED:
        return "✔ finished"
    return "○ idle"


def _print_report(report):
    def fmt(td):
        s = int(td.total_seconds())
        return f"{s//3600:02}:{(s%3600)//60:02}:{s%60:02}"

    print("\n📊 RELATÓRIO\n")

    print(f"⏱ Total: {fmt(report['total_time'])}")
    print(f"📦 Sessões: {report['session_count']}")
    print(f"⏸ Pausas: {report['pause_count']}")

    print("\n📈 Sessões:")
    for index, session in enumerate(report["sessions"], 1):
        print(f"  {index}. {fmt(session)}")

    print("\n📝 Pausas:")
    for pause in report["pauses"]:
        print(f"  - {pause['at']} → {pause.get('note','')}")
