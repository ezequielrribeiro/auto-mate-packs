"""Testes dos chunkers de documentos (Markdown e PDF)."""

from __future__ import annotations

import os
import tempfile

from automate_pack_rag.core.chunkers import MarkdownChunker, PDFChunker
from automate_pack_rag.core.models import DocType


def _write_temp(content: str, suffix: str) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def test_markdown_heading_splitting():
    chunker = MarkdownChunker()
    tmppath = _write_temp(
        "# Welcome\n\nIntroduction text.\n\n"
        "## Installation\n\nInstall steps.\n\n"
        "### Prerequisites\n\nPrereq details.\n\n"
        "## Usage\n\nUsage instructions.\n",
        ".md",
    )
    try:
        chunks = chunker.chunk(tmppath, DocType.USER)
        assert len(chunks) >= 2
        headers = chunks[0].metadata.headers
        assert headers is None or "Header 1" in str(headers)
        assert all(c.metadata.format.value == "markdown" for c in chunks)
    finally:
        os.unlink(tmppath)


def test_markdown_table_is_kept_whole():
    chunker = MarkdownChunker(table_max_size=4000)
    body = "# Tabela: Clientes\n\n| id | nome |\n|---|---|\n| 1 | Ana |\n"
    tmppath = _write_temp(body, ".md")
    try:
        chunks = chunker.chunk(tmppath, DocType.TECH)
        assert len(chunks) == 1
        assert chunks[0].page_content.startswith("# Tabela: Clientes")
        assert chunks[0].metadata.headers == {"Header 1": "Tabela: Clientes"}
    finally:
        os.unlink(tmppath)


def test_markdown_empty_file_yields_no_chunks():
    chunker = MarkdownChunker()
    tmppath = _write_temp("", ".md")
    try:
        assert chunker.chunk(tmppath, DocType.USER) == []
    finally:
        os.unlink(tmppath)


def test_pdf_corrupt_file_raises():
    chunker = PDFChunker()
    tmppath = _write_temp("isto nao e um pdf", ".pdf")
    try:
        try:
            chunker.chunk(tmppath, DocType.USER)
        except Exception:
            pass
        else:
            raise AssertionError("PDF inválido deveria falhar")
    finally:
        os.unlink(tmppath)
