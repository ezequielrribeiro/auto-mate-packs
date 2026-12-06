"""``/dev git``: executa um comando git em um diretório raiz informado."""

import os
import shlex

from rich.markup import escape

from automate.packs.helpers.proc import combine_output, run_capture


def run(pack, parsed):
    root_dir = parsed["root_dir"]
    command = parsed["command"]

    if not os.path.isdir(root_dir):
        print(f"[erro] Diretorio nao encontrado: {root_dir}")
        return False, {"error": f"diretorio nao encontrado: {root_dir}", "root_dir": root_dir}

    try:
        parts = _split_command(command)
    except ValueError as exc:
        print(f"[erro] Comando invalido: {exc}")
        return False, {"error": f"comando invalido: {exc}", "root_dir": root_dir}

    if not parts or parts[0].lower() != "git":
        print("[erro] O comando deve iniciar com 'git' (evita execucao arbitraria)")
        return False, {"error": "o comando deve iniciar com 'git'", "root_dir": root_dir}

    try:
        result = run_capture(parts, cwd=root_dir)
    except FileNotFoundError:
        print("[erro] Executavel 'git' nao encontrado no PATH")
        return False, {"error": "executavel 'git' nao encontrado no PATH", "root_dir": root_dir}
    except Exception as exc:  # noqa: BLE001 - reportar e devolver falha
        print(f"[erro] Falha ao executar git: {exc}")
        return False, {"error": str(exc), "root_dir": root_dir}

    output = combine_output(result)

    print(f"[cyan]$ {escape(' '.join(parts))}[/cyan]")
    print(f"[cyan](em {root_dir})[/cyan]")
    if output:
        print(escape(output))
    else:
        print(f"[yellow](sem saida) exit code {result.returncode}[/yellow]")

    return result.returncode == 0, {
        "root_dir": root_dir,
        "command": " ".join(parts),
        "returncode": result.returncode,
        "output": output,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def _split_command(command: str) -> list:
    """Divide a linha de comando sem interpretar o shell do sistema."""
    lexer = shlex.shlex(command, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    return [_strip_quotes(part) for part in lexer]


def _strip_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token
