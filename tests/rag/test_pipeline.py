"""Testes da varredura de ingestão e da serialização de documentos."""

from __future__ import annotations

import json
import os

from automate_pack_rag.core.pipeline import run_ingestion, serialize_chunks


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_run_ingestion_reads_documents_and_skips_others(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    _write(str(raw / "user" / "manual.md"), "# Manual\n\nComo usar.\n")
    _write(str(raw / "tech" / "wiki.md"), "# Wiki\n\nArquitetura.\n")
    _write(str(raw / "support" / "ticket.md"), "# Ticket\n\nResolvido.\n")
    _write(str(raw / "tech" / "notes.txt"), "texto ignorado")
    _write(str(raw / "tech" / "broken.pdf"), "isto nao e um pdf")
    _write(str(raw / "root.md"), "# ignorado\n\nfora de doc_type.\n")
    _write(str(raw / "outros" / "x.md"), "# ignorado\n\nfora.\n")

    progress = []
    chunks = run_ingestion(
        raw_dir=str(raw),
        processed_dir=str(processed),
        progress=lambda done, total, count: progress.append((done, total, count)),
    )

    filenames = sorted(chunk.metadata.filename for chunk in chunks)
    assert filenames == ["manual.md", "ticket.md", "wiki.md"]
    assert all(chunk.metadata.format.value == "markdown" for chunk in chunks)
    assert {chunk.metadata.doc_type.value for chunk in chunks} == {
        "user",
        "tech",
        "support",
    }
    assert (processed / "chunks.json").is_file()
    assert json.loads((processed / "chunks.json").read_text(encoding="utf-8"))
    assert progress and progress[-1][1] == len(progress)


def test_serialize_chunks_converts_enums(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    _write(str(raw / "user" / "manual.md"), "# Manual\n\nComo usar.\n")
    chunks = run_ingestion(raw_dir=str(raw), processed_dir=str(processed))
    data = serialize_chunks(chunks)
    assert data[0]["metadata"]["doc_type"] == "user"
    assert data[0]["metadata"]["format"] == "markdown"
    assert "detected_classes" not in data[0]["metadata"]


def test_run_ingestion_empty_raw_clears_chunks_json(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    raw.mkdir()
    chunks = run_ingestion(raw_dir=str(raw), processed_dir=str(processed))
    assert chunks == []
    assert json.loads((processed / "chunks.json").read_text(encoding="utf-8")) == []
