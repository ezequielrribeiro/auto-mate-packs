"""Chunkers de documentos: Markdown por headings e PDF por página."""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from .models import ChunkMetadata, DocType, DocumentChunk, FileFormat


class BaseChunker(ABC):
    @abstractmethod
    def chunk(self, file_path: str, doc_type: DocType) -> list[DocumentChunk]:
        ...


class MarkdownChunker(BaseChunker):
    _HEADER_RE = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)
    _HEADER_LEVELS = {"#": "Header 1", "##": "Header 2", "###": "Header 3"}
    _HEADER_DEPTH = {"#": 1, "##": 2, "###": 3}
    _LEVEL_MAP = {"Header 1": 1, "Header 2": 2, "Header 3": 3}

    def __init__(
        self,
        chunk_size: int = 512,
        chunk_overlap: int = 64,
        table_max_size: int = 4000,
    ):
        self._chunk_size = chunk_size
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        self._table_max_size = table_max_size

    @staticmethod
    def _parse_sections(text: str) -> list[tuple[dict[str, str], str]]:
        lines = text.splitlines(keepends=True)
        sections: list[tuple[dict[str, str], str]] = []
        active_headers: dict[str, str] = {}
        current_lines: list[str] = []

        def flush():
            if current_lines:
                content = "".join(current_lines).strip()
                if content:
                    sections.append((dict(active_headers), content))
                current_lines.clear()

        for line in lines:
            match = MarkdownChunker._HEADER_RE.match(line)
            if match:
                flush()
                hashes = match.group(1)
                title = match.group(2).strip()
                depth = MarkdownChunker._HEADER_DEPTH[hashes]
                for header in list(active_headers.keys()):
                    if MarkdownChunker._LEVEL_MAP[header] >= depth:
                        del active_headers[header]
                active_headers[MarkdownChunker._HEADER_LEVELS[hashes]] = title
            else:
                current_lines.append(line)

        flush()
        return sections

    def chunk(self, file_path: str, doc_type: DocType) -> list[DocumentChunk]:
        with open(file_path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()

        stripped = text.lstrip()

        # Mantém cada documento "# Tabela:" como um chunk inteiro quando couber,
        # evitando quebrar a definição da tabela no meio.
        if stripped.startswith("# Tabela:") and len(text) <= self._table_max_size:
            title = stripped.splitlines()[0][len("# Tabela:") :].strip()
            metadata = ChunkMetadata(
                source=file_path,
                filename=os.path.basename(file_path),
                doc_type=doc_type,
                format=FileFormat.MARKDOWN,
                chunk_index=0,
                headers={"Header 1": f"Tabela: {title}"},
            )
            return [
                DocumentChunk(
                    chunk_id=DocumentChunk.generate_id(file_path, 0),
                    page_content=stripped.strip(),
                    metadata=metadata,
                )
            ]

        chunks: list[DocumentChunk] = []
        chunk_index = 0
        for headers, content in self._parse_sections(text):
            if len(content) <= self._chunk_size:
                pieces = [content]
            else:
                pieces = self._splitter.split_text(content)
            for piece in pieces:
                if not piece.strip():
                    continue
                metadata = ChunkMetadata(
                    source=file_path,
                    filename=os.path.basename(file_path),
                    doc_type=doc_type,
                    format=FileFormat.MARKDOWN,
                    chunk_index=chunk_index,
                    headers=headers or None,
                )
                chunks.append(
                    DocumentChunk(
                        chunk_id=DocumentChunk.generate_id(
                            file_path, chunk_index
                        ),
                        page_content=piece,
                        metadata=metadata,
                    )
                )
                chunk_index += 1
        return chunks


class PDFChunker(BaseChunker):
    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 64):
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def chunk(self, file_path: str, doc_type: DocType) -> list[DocumentChunk]:
        reader = PdfReader(file_path)
        chunks: list[DocumentChunk] = []
        chunk_index = 0
        for page_num, page in enumerate(reader.pages, start=1):
            text = page.extract_text()
            if not text.strip():
                continue

            for page_chunk in self.splitter.split_text(text):
                metadata = ChunkMetadata(
                    source=file_path,
                    filename=os.path.basename(file_path),
                    doc_type=doc_type,
                    format=FileFormat.PDF,
                    chunk_index=chunk_index,
                    page_number=page_num,
                )
                chunks.append(
                    DocumentChunk(
                        chunk_id=DocumentChunk.generate_id(
                            file_path, chunk_index
                        ),
                        page_content=page_chunk,
                        metadata=metadata,
                    )
                )
                chunk_index += 1
        return chunks
