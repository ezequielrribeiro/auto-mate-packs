"""Testes do envelope de resultado e da cópia para o clipboard."""

from __future__ import annotations

from automate_pack_rag.core import output


def test_emit_writes_automate_result(capsys):
    _truncated, copied = output.emit(
        "/rag test",
        "resumo",
        "linha 1\nlinha 2",
        started=None,
        artifacts=["/tmp/index"],
    )
    text = capsys.readouterr().out
    assert text.startswith("```automate-result")
    assert "status: ok" in text
    assert "summary: \"resumo\"" in text
    assert "details: |" in text
    assert "  linha 1" in text
    assert "artifacts:" in text
    assert "  - /tmp/index" in text
    assert copied is False


def test_emit_truncates(capsys):
    truncated, _copied = output.emit(
        "/rag test",
        "resumo",
        "x" * 200,
        max_chars=120,
    )
    text = capsys.readouterr().out
    assert truncated is True
    assert "[truncado:" in text


def test_emit_copies_block(monkeypatch, capsys):
    captured = {}

    def fake_copy(text):
        captured["text"] = text
        return True

    monkeypatch.setattr(output, "copy_to_clipboard", fake_copy)
    _truncated, copied = output.emit(
        "/rag test",
        "resumo",
        "detalhe",
        clipboard=True,
        print_block=False,
    )
    assert copied is True
    assert capsys.readouterr().out == ""
    assert captured["text"].startswith("```automate-result")
    assert "task: /rag test" in captured["text"]
