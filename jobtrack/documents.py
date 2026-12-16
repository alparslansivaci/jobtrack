"""Local text extraction for CVs and job descriptions."""

from pathlib import Path
from typing import BinaryIO


class DocumentError(ValueError):
    """A file could not provide usable text. Safe to display at the CLI."""


def _pdf_text(stream: BinaryIO) -> str:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError, PyPdfError

    try:
        pdf = PdfReader(stream)
        if not pdf.is_encrypted:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    except DependencyError as exc:
        raise DocumentError("Cannot decrypt PDF. Export an unlocked copy.") from exc
    except (PyPdfError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise DocumentError(
            "Cannot read PDF. Export a new PDF or UTF-8 text file."
        ) from exc
    raise DocumentError("PDF is encrypted. Export an unlocked copy.")


def read_document(path: Path, label: str = "CV") -> str:
    """Read text in memory. Use a PDF header or extension to identify PDFs."""
    try:
        with path.open("rb") as stream:
            header = stream.read(5)
            if not header:
                raise DocumentError(f"{label} file is empty: {path}")
            stream.seek(0)
            if header == b"%PDF-" or path.suffix.lower() == ".pdf":
                text = _pdf_text(stream)
                if not text.strip():
                    raise DocumentError(
                        f"No extractable text in {label} PDF. "
                        "Run OCR on the scan or supply a UTF-8 text file."
                    )
            else:
                text = stream.read().decode("utf-8-sig")
    except FileNotFoundError as exc:
        raise DocumentError(f"{label} file not found: {path}") from exc
    except OSError as exc:
        raise DocumentError(f"Cannot read {label} file {path}: {exc.strerror}") from exc
    except UnicodeDecodeError as exc:
        raise DocumentError(f"Use a UTF-8 text file or PDF for the {label}.") from exc

    if not text.strip():
        raise DocumentError(f"{label} file is empty: {path}")
    if "\x00" in text:
        raise DocumentError(f"Use a UTF-8 text file or PDF for the {label}.")
    return text.strip()
