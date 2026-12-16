"""Use a real selectable-text PDF, including for multi-page and encrypted cases."""

from pathlib import Path

import pytest
from pypdf import PdfWriter

from jobtrack.documents import DocumentError, read_document

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_pdf_preserves_skill_punctuation_and_text():
    pdf = read_document(EXAMPLES / "cv.pdf")
    text = read_document(EXAMPLES / "cv.txt")
    assert "C++" in pdf
    assert pdf.split() == text.split()


def test_reads_every_page_and_recognizes_pdf_without_extension(tmp_path):
    file = tmp_path / "resume"
    with PdfWriter() as writer:
        writer.append(str(EXAMPLES / "cv.pdf"))
        writer.append(str(EXAMPLES / "cv.pdf"))
        writer.write(str(file))
    assert read_document(file).count("Mira Vale") == 2


def test_text_allows_utf8_bom_and_unicode(tmp_path):
    file = tmp_path / "özgeçmiş.txt"
    file.write_text("  Türkçe • Python, SQL, C#  \n", encoding="utf-8-sig")
    assert read_document(file) == "Türkçe • Python, SQL, C#"


@pytest.mark.parametrize(
    ("name", "data", "error"),
    [
        ("cv.txt", b"", "empty"),
        ("cv.txt", b"\n \t", "empty"),
        ("cv.txt", b"\xff\xfe", "UTF-8"),
        ("cv.docx", b"PK\x00\x00", "UTF-8"),
        ("broken.PDF", b"%PDF-1.7\ntruncated", "Cannot read PDF"),
    ],
)
def test_invalid_documents_have_actionable_errors(tmp_path, name, data, error):
    file = tmp_path / name
    file.write_bytes(data)
    with pytest.raises(DocumentError, match=error):
        read_document(file)


def test_directory_is_not_a_cv(tmp_path):
    with pytest.raises(DocumentError, match="Cannot read CV file"):
        read_document(tmp_path)


@pytest.mark.parametrize(("locked", "error"), [(True, "encrypted"), (False, "OCR")])
def test_locked_and_textless_pdfs_explain_the_next_step(tmp_path, locked, error):
    file = tmp_path / "cv.PDF"
    with PdfWriter() as writer:
        writer.add_blank_page(width=72, height=72)
        if locked:
            writer.encrypt("example-only")
        writer.write(str(file))
    with pytest.raises(DocumentError, match=error):
        read_document(file)
