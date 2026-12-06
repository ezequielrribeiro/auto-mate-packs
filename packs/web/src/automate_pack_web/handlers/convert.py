"""``/web convert``: scraping de uma URL para Markdown."""

from automate.packs.helpers.markdown import page_to_markdown, save_markdown


def run(pack, parsed):
    url = parsed["site"]
    fmt = parsed["format"]

    try:
        import requests
    except ImportError as exc:
        print(
            "[erro] 'requests' ausente; instale com: "
            "pip install -r requirements-web.txt"
        )
        return False, {"error": str(exc), "extra": "web"}

    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        response.encoding = response.apparent_encoding
    except requests.exceptions.Timeout:
        print(f"[erro] Timeout ao acessar {url}")
        return False, {"error": f"timeout ao acessar {url}"}
    except requests.exceptions.ConnectionError:
        print(f"[erro] Nao foi possivel conectar em {url}")
        return False, {"error": f"não foi possível conectar em {url}"}
    except requests.exceptions.HTTPError as exc:
        print(f"[erro] Servidor retornou status {exc.response.status_code}")
        return False, {"error": f"servidor retornou status {exc.response.status_code}"}
    except requests.exceptions.RequestException as exc:
        print(f"[erro] Erro ao acessar {url}: {exc}")
        return False, {"error": str(exc)}

    page = page_to_markdown(response.text, fallback_title=url)

    if page is None:
        print("[erro] Pagina nao possui conteudo no body")
        return False, {"error": "página sem conteúdo no body"}

    title, markdown_content = page
    filepath = save_markdown(title, markdown_content, fmt)

    print(f"Pagina convertida: {filepath}")
    return True, {"file": filepath, "title": title, "url": url}
