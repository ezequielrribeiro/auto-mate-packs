"""Destinos de saída: stdout, clipboard e arquivo."""

import os


def join_results(results: list[dict]) -> str:
    """Junta vários blocos ``automate-result`` num único texto.

    Cada item é ``{"text": bloco, "status": ...}``. O texto combinado mantém um
    bloco por resultado, separados por uma linha em branco, para que o clipboard
    devolva tudo o que veio de uma mensagem com vários comandos.
    """
    texts = [item.get("text") or "" for item in results]
    return "\n\n".join(text for text in texts if text)


def _no_clipboard() -> bool:
    return os.environ.get("AUTOMATE_NO_CLIPBOARD", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def emit(text: str, sinks: list[str], file_path: str | None = None) -> None:
    for sink in sinks:
        if sink == "stdout":
            print(text)
        elif sink == "clipboard":
            if _no_clipboard():
                continue
            try:
                import pyperclip

                pyperclip.copy(text)
            except Exception:
                pass
        elif sink == "file" and file_path:
            os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as fh:
                fh.write(text)
