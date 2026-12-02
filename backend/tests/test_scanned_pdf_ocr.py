"""PDF OCR regression: preserve searchable PDFs; bound local scanned-page extraction."""
import io
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter

from app import jobs


def blank_pdf(pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def small_png():
    # The page renderer is mocked; validate_png checks the dimensions and magic.
    return (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" +
            (32).to_bytes(4, "big") + (32).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00")


def test_scanned_pdf_ocr_stays_local_and_cleans_temporary_files(monkeypatch):
    calls = []
    rendered_files = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if args[0] == "pdftoppm":
            target = Path(args[-1] + ".png")
            target.write_bytes(small_png())
            rendered_files.append(target)
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if args[0] == "tesseract":
            return SimpleNamespace(returncode=0, stdout=b"Reviewed invoice 42", stderr=b"")
        pytest.fail("Unexpected external process")

    monkeypatch.setattr(jobs.subprocess, "run", fake_run)
    monkeypatch.setattr(jobs, "settings", lambda: SimpleNamespace(capture_max_chars=400))
    assert jobs.extract_text("scan.pdf", blank_pdf(2)) == "Reviewed invoice 42\n\nReviewed invoice 42"
    assert [entry[0][0] for entry in calls] == ["pdftoppm", "tesseract", "pdftoppm", "tesseract"]
    assert all(entry[1]["timeout"] == 30 for entry in calls)
    assert all(not path.exists() for path in rendered_files)


def test_text_pdfs_do_not_run_ocr(monkeypatch):
    class Reader:
        is_encrypted = False
        pages = [SimpleNamespace(extract_text=lambda: "Existing selectable text")]

    monkeypatch.setattr(jobs, "PdfReader", lambda _stream: Reader())
    monkeypatch.setattr(jobs.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("Never OCR a searchable PDF"))
    assert jobs.extract_text("paper.pdf", b"%PDF-fake") == "Existing selectable text"


def test_mixed_pdf_preserves_text_pages_and_ocr_pages(monkeypatch):
    calls = []

    class Reader:
        is_encrypted = False
        pages = [
            SimpleNamespace(extract_text=lambda: "Selectable page"),
            SimpleNamespace(extract_text=lambda: ""),
        ]

    def fake_run(args, **kwargs):
        calls.append(args[0])
        if args[0] == "pdftoppm":
            Path(args[-1] + ".png").write_bytes(small_png())
            return SimpleNamespace(returncode=0, stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b"Scanned page", stderr=b"")

    monkeypatch.setattr(jobs, "PdfReader", lambda _stream: Reader())
    monkeypatch.setattr(jobs.subprocess, "run", fake_run)
    monkeypatch.setattr(jobs, "settings", lambda: SimpleNamespace(capture_max_chars=400))

    assert jobs.extract_text("mixed.pdf", b"%PDF-fake") == "Selectable page\n\nScanned page"
    assert calls == ["pdftoppm", "tesseract"]


def test_scanned_pdf_page_limit_fails_explicitly_before_render(monkeypatch):
    monkeypatch.setattr(jobs.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("Never render over limit"))
    with pytest.raises(ValueError, match="8-page"):
        jobs.extract_pdf_text(blank_pdf(9))


def test_scanned_pdf_rejects_render_failure_without_publishing_content(monkeypatch):
    monkeypatch.setattr(jobs.subprocess, "run",
                        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stderr=b"render failed"))
    with pytest.raises(ValueError, match="Local PDF rendering failed"):
        jobs.extract_pdf_text(blank_pdf())


def test_scanned_pdf_requires_recognisable_text(monkeypatch):
    def fake_run(args, **kwargs):
        if args[0] == "pdftoppm":
            Path(args[-1] + ".png").write_bytes(small_png())
            return SimpleNamespace(returncode=0, stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b" \n ", stderr=b"")

    monkeypatch.setattr(jobs.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="no recognisable text"):
        jobs.extract_pdf_text(blank_pdf())


def test_scanned_pdf_input_header_and_encryption(monkeypatch):
    class FakeReader:
        is_encrypted = False
        pages = [SimpleNamespace(extract_text=lambda: "")]

    monkeypatch.setattr(jobs, "PdfReader", lambda _stream: FakeReader())
    with pytest.raises(ValueError, match="Invalid PDF header"):
        jobs.extract_pdf_text(b"not a PDF")

    FakeReader.is_encrypted = True
    with pytest.raises(ValueError, match="Encrypted PDFs"):
        jobs.extract_pdf_text(b"%PDF-sample")
