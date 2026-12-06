"""``/db tools``: otimização e instalação de dumps MySQL."""

import os
import shutil
import sys
from pathlib import Path

from automate import paths
from automate.packs.helpers.proc import ps_launch

STATE = paths.pack_state_dir("db")


def run(pack, parsed):
    if parsed.action == "optimize":
        return _handle_optimize(parsed["file"])

    return _handle_install(parsed)


def _handle_optimize(dump_path: str):
    if not os.path.exists(dump_path):
        print(f"[ERRO] Arquivo não encontrado: {dump_path}")
        return False, {"error": f"arquivo não encontrado: {dump_path}"}

    command = (
        f'"{sys.executable}" -m automate_pack_db.tools.dump_insert_optimizer '
        f'--input_file "{dump_path}"'
    )

    if not _run_in_powershell(command):
        return False, {"error": "falha ao abrir o PowerShell"}

    return True, {"action": "optimize", "dump": dump_path, "command": command}


def _handle_install(parsed):
    dump_path = parsed["file"]

    if not os.path.exists(dump_path):
        print(f"[ERRO] Arquivo não encontrado: {dump_path}")
        return False, {"error": f"arquivo não encontrado: {dump_path}"}

    mysql_bin = _resolve_mysql_binary()
    if not mysql_bin:
        print("[ERRO] mysql não encontrado.")
        return False, {"error": "mysql não encontrado"}

    host = parsed["host"]
    user = parsed["user"]
    password = parsed["password"]
    database = parsed["database"]
    port = parsed["port"]

    port_part = f"-P {port}" if port else ""
    password_part = f"-p{password}" if password else "-p"

    command = (
        f'"{mysql_bin}" '
        f"-h {host} {port_part} "
        f"-u {user} {password_part} "
        f'{database} < "{dump_path}"'
    )

    if not _run_in_powershell(command):
        return False, {"error": "falha ao abrir o PowerShell"}

    return True, {
        "action": "install",
        "dump": dump_path,
        "database": database,
        "command": command,
    }


def _run_in_powershell(command: str, no_exit: bool = False):
    inner = (
        "(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; "
        f"{command}"
    )
    return ps_launch(inner, no_exit=no_exit)


def _resolve_mysql_binary():
    local_path = os.path.join(
        str(STATE), "bin", "mysql", "bin", "mysql.exe"
    )

    if os.path.exists(local_path):
        return local_path

    mysql_path = shutil.which("mysql")
    if mysql_path:
        return mysql_path

    return None
