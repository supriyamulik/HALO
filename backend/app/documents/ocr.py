"""
OCR Module (Phase 1)
====================
Wraps pytesseract + Pillow for image-based text extraction.

Design rules:
- Tesseract availability is checked once at import time.
- All public functions return (text, error_note) tuples — they never raise.
- Callers decide whether to treat an empty result as a hard failure.
- The module is intentionally stateless; no singletons needed.
"""

import logging
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# ── Availability probe ────────────────────────────────────────────────────────

def _check_tesseract_available() -> Tuple[bool, str]:
    """
    Returns (available, note).
    Importing pytesseract is safe even when the binary is missing; the import
    only fails at call time, so we probe explicitly.
    """
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True, ""
    except Exception as exc:
        return False, (
            f"Tesseract OCR binary not found or not accessible: {exc}. "
            "Install Tesseract and ensure it is on PATH to enable OCR."
        )


TESSERACT_AVAILABLE, TESSERACT_UNAVAILABLE_NOTE = _check_tesseract_available()


# ── Public OCR helpers ────────────────────────────────────────────────────────

def ocr_image_bytes(image_bytes: bytes) -> Tuple[str, Optional[str]]:
    """
    Run OCR on raw image bytes (PNG, JPEG, TIFF …).

    Returns:
        (extracted_text, error_note)
        error_note is None on full success, a human-readable string on
        partial or complete failure.
    """
    if not TESSERACT_AVAILABLE:
        return "", TESSERACT_UNAVAILABLE_NOTE

    try:
        from PIL import Image
        import pytesseract
        import io

        image = Image.open(io.BytesIO(image_bytes))
        # Convert to RGB so Tesseract handles all colour modes
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        text = pytesseract.image_to_string(image, lang="eng")
        return text.strip(), None

    except Exception as exc:
        note = f"OCR failed for image: {exc}"
        logger.warning(note)
        return "", note


def ocr_pdf_page_image(page_pixmap_bytes: bytes) -> Tuple[str, Optional[str]]:
    """
    Run OCR on a rasterized PDF page (provided as PNG bytes from PyMuPDF pixmap).

    Returns:
        (extracted_text, error_note)
    """
    return ocr_image_bytes(page_pixmap_bytes)
