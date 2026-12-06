"""Cliente HTTP do backend de RAG (``local-rag-system`` ou compatível).

Somente recuperação: ``GET /health`` e ``POST /api/search``. Nenhum import do
backend e nenhuma dependência além da stdlib.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from .sources import DEFAULT_TOP_K, Source


class RagClientError(Exception):
    """Falha de configuração, rede ou resposta do backend."""


def _require_api(source: Source) -> str:
    if not source.api:
        raise RagClientError(
            f"a fonte '{source.name}' não tem `api` configurada "
            "(endpoint HTTP do backend de RAG)"
        )
    return source.api.rstrip("/")


def _request_json(
    url: str, payload: dict | None = None, timeout: float = 60.0
) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"

    request = urllib.request.Request(
        url, data=data, headers=headers, method=method
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", "replace")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise RagClientError(
            f"resposta inválida de {url}: {raw[:300]}"
        ) from exc
    if not isinstance(parsed, dict):
        raise RagClientError(f"resposta inesperada de {url}: {type(parsed).__name__}")
    return parsed


def health_at(api_base: str, timeout: float = 2.0) -> tuple[bool, dict | str]:
    """``(ok, payload)`` para um endpoint explícito."""
    try:
        data = _request_json(api_base.rstrip("/") + "/health", timeout=timeout)
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError, RagClientError, ValueError) as exc:
        return False, str(exc)
    return True, data


def health(source: Source, timeout: float = 2.0) -> tuple[bool, dict | str]:
    """``(ok, payload)``; qualquer falha vira ``(False, mensagem)``."""
    try:
        api = _require_api(source)
    except RagClientError as exc:
        return False, str(exc)
    return health_at(api, timeout=timeout)


def is_healthy_at(api_base: str, timeout: float = 2.0) -> bool:
    ok, data = health_at(api_base, timeout=timeout)
    return ok and isinstance(data, dict) and data.get("status") == "ok"


def is_healthy(source: Source, timeout: float = 2.0) -> bool:
    ok, data = health(source, timeout=timeout)
    return ok and isinstance(data, dict) and data.get("status") == "ok"


def search(
    source: Source,
    query: str,
    top_k: int | None = None,
    doc_type: str | None = None,
    timeout: float | None = None,
) -> dict:
    """Consulta ``POST /api/search`` e devolve o payload do backend."""
    text = str(query or "").strip()
    if not text:
        raise RagClientError("consulta vazia: informe --query")

    api = _require_api(source)
    top = int(top_k or DEFAULT_TOP_K)
    payload = {
        "query": text,
        "doc_type": str(doc_type or "auto").strip().lower() or "auto",
        "top_k": top if top > 0 else DEFAULT_TOP_K,
    }
    wait = float(timeout or source.timeout)

    try:
        return _request_json(api + "/api/search", payload, timeout=wait)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001 - corpo é opcional
            body = ""
        hint = ""
        if exc.code == 503:
            hint = (
                f"\nDica: índice ausente; rode /rag sync --source {source.name}."
            )
        elif exc.code == 422:
            hint = "\nDica: a consulta foi rejeitada pelo backend (query vazia?)."
        raise RagClientError(
            f"RAG '{source.name}' respondeu HTTP {exc.code}{hint}"
            + (f"\n{body}" if body else "")
        ) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RagClientError(
            f"falha ao consultar o RAG '{source.name}' em {api}: {exc}"
            f"\nDica: /rag serve status --source {source.name} "
            f"ou /rag serve start --source {source.name}."
        ) from exc
