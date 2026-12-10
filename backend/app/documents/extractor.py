"""
Document Text Extractor (Phase 1)
===================================
Handles text extraction from PDF, DOCX, PNG and JPG files.

PDF strategy:
  1. Try PyMuPDF native text extraction across all pages.
  2. If total extracted chars < OCR_TEXT_THRESHOLD (page content likely
     image-only), fall back to per-page OCR via pytesseract.

DOCX strategy:
  - Extract all paragraph text and table cell text via python-docx.

Image strategy:
  - Directly run OCR via the ocr module.

All functions return ExtractionResult dataclasses; they never raise
(caller receives a failed status with an explanation string instead).
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.documents.ocr import TESSERACT_AVAILABLE, ocr_image_bytes, ocr_pdf_page_image

logger = logging.getLogger(__name__)

# Minimum meaningful characters from native PDF extraction before we
# assume the page is scanned and fall back to OCR.
OCR_TEXT_THRESHOLD = 100

# Import fitz at module level so tests can patch app.documents.extractor.fitz.
# Guard with try/except so the module still loads if PyMuPDF is absent.
try:
    import fitz as fitz  # PyMuPDF  # noqa: PLC0414
    FITZ_AVAILABLE = True
except ImportError:
    fitz = None  # type: ignore[assignment]
    FITZ_AVAILABLE = False


@dataclass
class ExtractionResult:
    text: str = ""
    ocr_applied: bool = False
    success: bool = True
    error_note: Optional[str] = None

    @property
    def char_count(self) -> int:
        return len(self.text)


# ── PDF ───────────────────────────────────────────────────────────────────────

def extract_pdf(file_path: Path) -> ExtractionResult:
    """
    Extract text from a PDF file.

    Tries PyMuPDF native extraction first. Falls back to OCR if the native
    text across the entire document is below OCR_TEXT_THRESHOLD characters.
    """
    if not FITZ_AVAILABLE or fitz is None:
        return ExtractionResult(
            success=False,
            error_note="PyMuPDF (fitz) is not installed. Cannot extract PDF text.",
        )

    try:
        doc = fitz.open(str(file_path))
    except Exception as exc:
        return ExtractionResult(
            success=False,
            error_note=f"Cannot open PDF: {exc}",
        )

    native_pages: list[str] = []
    try:
        for page in doc:
            native_pages.append(page.get_text("text"))
    except Exception as exc:
        doc.close()
        return ExtractionResult(
            success=False,
            error_note=f"PDF page read failed: {exc}",
        )

    native_text = "\n".join(native_pages).strip()

    # Sufficient native text — no OCR needed
    if len(native_text) >= OCR_TEXT_THRESHOLD:
        doc.close()
        return ExtractionResult(text=native_text, ocr_applied=False)

    # Insufficient text: try OCR page by page
    if not TESSERACT_AVAILABLE:
        doc.close()
        note = (
            f"Native PDF extraction yielded only {len(native_text)} chars "
            f"(threshold: {OCR_TEXT_THRESHOLD}). "
            "This PDF appears to be scanned, but Tesseract OCR is unavailable. "
            "Install Tesseract to enable full text extraction."
        )
        return ExtractionResult(
            text=native_text,
            ocr_applied=False,
            success=True,
            error_note=note,
        )

    ocr_pages: list[str] = []
    ocr_errors: list[str] = []
    try:
        for page_index, page in enumerate(doc):
            mat = fitz.Matrix(150 / 72, 150 / 72)
            pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB)
            png_bytes = pix.tobytes("png")
            page_text, err = ocr_pdf_page_image(png_bytes)
            ocr_pages.append(page_text)
            if err:
                ocr_errors.append(f"Page {page_index + 1}: {err}")
    except Exception as exc:
        ocr_errors.append(f"OCR rendering failed: {exc}")
    finally:
        doc.close()

    ocr_text = "\n".join(ocr_pages).strip()
    combined_note = "; ".join(ocr_errors) if ocr_errors else None

    if not ocr_text and native_text:
        return ExtractionResult(
            text=native_text,
            ocr_applied=True,
            success=True,
            error_note=f"OCR ran but produced no text. {combined_note or ''}".strip(),
        )

    return ExtractionResult(
        text=ocr_text or native_text,
        ocr_applied=True,
        success=True,
        error_note=combined_note,
    )


# ── DOCX ──────────────────────────────────────────────────────────────────────

def extract_docx(file_path: Path) -> ExtractionResult:
    """Extract text from a DOCX file (paragraphs + table cells)."""
    try:
        from docx import Document as DocxDocument
    except ImportError:
        return ExtractionResult(
            success=False,
            error_note="python-docx is not installed. Cannot extract DOCX text.",
        )

    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        return ExtractionResult(
            success=False,
            error_note=f"Cannot open DOCX: {exc}",
        )

    parts: list[str] = []

    # Paragraphs
    for para in doc.paragraphs:
        stripped = para.text.strip()
        if stripped:
            parts.append(stripped)

    # Tables
    for table in doc.tables:
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_cells:
                parts.append(" | ".join(row_cells))

    text = "\n".join(parts).strip()
    if not text:
        return ExtractionResult(
            text="",
            success=True,
            error_note="DOCX file appears to have no extractable text content.",
        )

    return ExtractionResult(text=text, ocr_applied=False)


# ── Images ────────────────────────────────────────────────────────────────────

def extract_image(file_path: Path) -> ExtractionResult:
    """Extract text from an image file (PNG, JPEG) via OCR."""
    try:
        image_bytes = file_path.read_bytes()
    except Exception as exc:
        return ExtractionResult(
            success=False,
            error_note=f"Cannot read image file: {exc}",
        )

    text, error_note = ocr_image_bytes(image_bytes)

    if not text and error_note:
        return ExtractionResult(
            text="",
            ocr_applied=True,
            success=False,
            error_note=error_note,
        )

    if not text:
        return ExtractionResult(
            text="",
            ocr_applied=True,
            success=True,
            error_note="OCR produced no text. The image may contain no readable characters.",
        )

    return ExtractionResult(text=text, ocr_applied=True)


# ── Dispatch ──────────────────────────────────────────────────────────────────

def extract_text(file_path: Path, file_type: str) -> ExtractionResult:
    """
    Route to the correct extractor based on file_type.
    file_type is lowercase: 'pdf', 'docx', 'png', 'jpg', 'jpeg'.
    """
    ft = file_type.lower().lstrip(".")
    if ft == "pdf":
        return extract_pdf(file_path)
    if ft == "docx":
        return extract_docx(file_path)
    if ft in ("png", "jpg", "jpeg"):
        return extract_image(file_path)

    return ExtractionResult(
        success=False,
        error_note=f"Unsupported file type for extraction: {file_type}",
    )
