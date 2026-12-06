"""``/web capture``: sessão Chrome controlada e captura da página atual."""

from automate.packs.helpers.markdown import page_to_markdown, save_markdown

_driver = None


def run(pack, parsed):
    global _driver

    action = parsed.action

    if action == "start":
        return _start()
    if action == "stop":
        return _stop()
    return _capture(pack, parsed)


def _start():
    global _driver
    if _driver is not None:
        print("[erro] Chrome ja esta em execucao")
        return False, {"error": "chrome já em execução"}
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
    except ImportError as exc:
        print(
            "[erro] 'selenium' ausente; instale com: "
            "pip install -r requirements-web.txt"
        )
        return False, {"error": str(exc), "extra": "web"}

    try:
        opts = Options()
        opts.add_argument("--start-maximized")
        _driver = webdriver.Chrome(options=opts)
        print(
            "Chrome iniciado. Navegue ate a pagina desejada "
            "e execute o comando novamente para capturar."
        )
        return True, {"started": True}
    except Exception as exc:  # noqa: BLE001 - selenium/driver indisponível
        print(f"[erro] Falha ao iniciar Chrome: {exc}")
        return False, {"error": str(exc)}


def _stop():
    global _driver
    if _driver is None:
        print("[erro] Chrome nao esta em execucao")
        return False, {"error": "chrome não está em execução"}
    try:
        _driver.quit()
    except Exception:  # noqa: BLE001 - fechar nunca deve falhar o comando
        pass
    _driver = None
    print("Chrome encerrado")
    return True, {"stopped": True}


def _capture(pack, parsed):
    global _driver
    if _driver is None:
        print(
            "[erro] Chrome nao esta em execucao. "
            "Execute '/web capture start' primeiro para iniciar."
        )
        return False, {"error": "chrome não está em execução"}

    fmt = parsed["format"]

    try:
        url = _driver.current_url
        html = _driver.page_source
    except Exception as exc:  # noqa: BLE001 - driver encerrado/sem página
        print(f"[erro] Falha ao capturar pagina: {exc}")
        return False, {"error": str(exc)}

    page = page_to_markdown(html, fallback_title=url)

    if page is None:
        print("[erro] Pagina nao possui conteudo no body")
        return False, {"error": "página sem conteúdo no body"}

    title, markdown_content = page
    filepath = save_markdown(title, markdown_content, fmt)

    print(f"Pagina capturada: {filepath}")
    return True, {"file": filepath, "title": title, "url": url}
