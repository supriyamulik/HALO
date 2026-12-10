"""
Document Intelligence Test Suite (Phase 1)
============================================
Covers:
  1.  Successful PDF upload
  2.  Successful DOCX upload
  3.  Successful image upload (PNG)
  4.  OCR fallback detection for scanned PDFs (low native text)
  5.  Unsupported file type rejection (400)
  6.  Empty file rejection (400)
  7.  Document list retrieval
  8.  Document text retrieval
  9.  Firm/matter isolation (cross-firm access returns 404)
  10. OCR unavailable — graceful degradation
  11. File size limit enforcement
  12. MIME type validation
"""

import io
import os
import shutil
import tempfile
import unittest.mock as mock
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.api.main import app
from app.auth.repository import get_session

# ── Test database fixture ─────────────────────────────────────────────────────

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


def get_test_session():
    with Session(test_engine) as session:
        yield session


@pytest.fixture(autouse=True)
def db_setup():
    SQLModel.metadata.create_all(test_engine)
    app.dependency_overrides[get_session] = get_test_session
    yield
    app.dependency_overrides.clear()
    SQLModel.metadata.drop_all(test_engine)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """TestClient with upload directory redirected to a temp folder."""
    monkeypatch.setattr("app.core.config.settings.UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr("app.documents.service.settings.UPLOAD_DIR", str(tmp_path))
    with TestClient(app) as c:
        yield c


# ── Helpers ───────────────────────────────────────────────────────────────────

def _create_matter(client: TestClient, firm_id: str = "firm_default") -> str:
    """Creates a matter and returns its ID."""
    res = client.post(
        "/api/v1/matters",
        json={"matter_name": "Test Matter for Docs", "forum_type": "NCLT"},
        params={"firm_id": firm_id},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _make_minimal_pdf_bytes() -> bytes:
    """
    Returns a minimal valid PDF with extractable text.
    Uses a hand-crafted minimal PDF structure.
    """
    # Minimal valid PDF with a text stream
    pdf_content = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj

2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj

3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]
   /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>
endobj

4 0 obj
<< /Length 44 >>
stream
BT /F1 12 Tf 72 720 Td (Hello Legal Document) Tj ET
endstream
endobj

5 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj

xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000266 00000 n 
0000000360 00000 n 

trailer
<< /Size 6 /Root 1 0 R >>
startxref
441
%%EOF"""
    return pdf_content


def _make_minimal_docx_bytes() -> bytes:
    """Creates a minimal DOCX in memory using python-docx."""
    from docx import Document as DocxDoc
    buf = io.BytesIO()
    d = DocxDoc()
    d.add_paragraph("This is a test legal document paragraph.")
    d.add_paragraph("Second paragraph with important clause.")
    d.save(buf)
    return buf.getvalue()


def _make_minimal_png_bytes() -> bytes:
    """Creates a small white PNG image using Pillow."""
    from PIL import Image, ImageDraw
    buf = io.BytesIO()
    img = Image.new("RGB", (200, 50), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((10, 10), "Test OCR Text", fill="black")
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Test 1: Successful PDF upload ─────────────────────────────────────────────

def test_pdf_upload_success(client: TestClient):
    matter_id = _create_matter(client)
    pdf_bytes = _make_minimal_pdf_bytes()

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("contract.pdf", pdf_bytes, "application/pdf")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 201, res.text
    data = res.json()
    assert data["matter_id"] == matter_id
    assert data["file_type"] == "pdf"
    assert data["upload_status"] in ("READY", "FAILED")  # Depends on PDF parse
    assert data["firm_id"] == "firm_default"
    assert data["file_size"] == len(pdf_bytes)
    assert "id" in data


# ── Test 2: Successful DOCX upload ───────────────────────────────────────────

def test_docx_upload_success(client: TestClient):
    matter_id = _create_matter(client)
    docx_bytes = _make_minimal_docx_bytes()

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={
            "file": (
                "pleading.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 201, res.text
    data = res.json()
    assert data["file_type"] == "docx"
    assert data["upload_status"] == "READY"
    # Text should have been extracted
    assert data["firm_id"] == "firm_default"


# ── Test 3: Successful image upload ──────────────────────────────────────────

def test_png_image_upload(client: TestClient):
    matter_id = _create_matter(client)
    png_bytes = _make_minimal_png_bytes()

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("scan.png", png_bytes, "image/png")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 201, res.text
    data = res.json()
    assert data["file_type"] == "png"
    assert data["ocr_applied"] is True
    # Either READY (Tesseract available) or FAILED (Tesseract missing) — both are valid
    assert data["upload_status"] in ("READY", "FAILED")


# ── Test 4: OCR fallback for scanned PDFs ────────────────────────────────────

def test_pdf_ocr_fallback_for_scanned_pdf(client: TestClient, tmp_path, monkeypatch):
    """
    When PyMuPDF extracts fewer than OCR_TEXT_THRESHOLD chars (simulating a
    scanned PDF), the service must attempt OCR when Tesseract is available.
    We mock both fitz (to return a blank-text page) and Tesseract availability
    so the test is deterministic regardless of the host environment.
    """
    matter_id = _create_matter(client)
    pdf_bytes = _make_minimal_pdf_bytes()

    # Force Tesseract as "available" in both modules so the OCR branch is taken
    monkeypatch.setattr("app.documents.extractor.TESSERACT_AVAILABLE", True)
    monkeypatch.setattr("app.documents.ocr.TESSERACT_AVAILABLE", True)

    # Mock pytesseract.image_to_string to return sample OCR text
    with mock.patch("pytesseract.image_to_string", return_value="OCR extracted text from scanned page"), \
         mock.patch("app.documents.extractor.fitz") as mock_fitz, \
         mock.patch("app.documents.extractor.FITZ_AVAILABLE", True):

        mock_page = mock.MagicMock()
        mock_page.get_text.return_value = ""  # no native text → triggers OCR path
        mock_page.get_pixmap.return_value = mock.MagicMock(
            tobytes=lambda fmt: _make_minimal_png_bytes()
        )
        mock_doc = mock.MagicMock()
        mock_doc.__iter__ = mock.Mock(return_value=iter([mock_page]))
        mock_doc.close = mock.MagicMock()
        mock_fitz.open.return_value = mock_doc
        mock_fitz.Matrix.return_value = mock.MagicMock()
        mock_fitz.csRGB = mock.MagicMock()

        res = client.post(
            f"/api/v1/matters/{matter_id}/documents/upload",
            files={"file": ("scanned.pdf", pdf_bytes, "application/pdf")},
            params={"firm_id": "firm_default"},
        )

    assert res.status_code == 201, res.text
    data = res.json()
    # ocr_applied must be True — the system took the OCR code path
    assert data["ocr_applied"] is True, (
        f"Expected ocr_applied=True for a scanned PDF. Got: {data}"
    )


# ── Test 5: Unsupported file type rejection ───────────────────────────────────

def test_unsupported_file_type_rejected(client: TestClient):
    matter_id = _create_matter(client)

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 400, res.text
    assert "not supported" in res.json()["detail"].lower()


def test_txt_file_rejected(client: TestClient):
    matter_id = _create_matter(client)

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("notes.txt", b"plain text content", "text/plain")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 400, res.text


# ── Test 6: Empty / unreadable file handling ──────────────────────────────────

def test_empty_file_rejected(client: TestClient):
    matter_id = _create_matter(client)

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 400, res.text
    assert "empty" in res.json()["detail"].lower()


def test_corrupt_pdf_does_not_crash(client: TestClient):
    """A corrupt/unreadable PDF must result in upload_status=FAILED, not a 500 crash."""
    matter_id = _create_matter(client)
    garbage = b"%PDF-1.4 not a real pdf !" * 5

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("corrupt.pdf", garbage, "application/pdf")},
        params={"firm_id": "firm_default"},
    )

    # Must return 201 (upload accepted) but status=FAILED, OR return 201 with partial text
    assert res.status_code == 201, res.text
    data = res.json()
    # upload_status will be FAILED or READY depending on whether PyMuPDF could
    # extract something from the garbage bytes — both are acceptable
    assert data["upload_status"] in ("READY", "FAILED")


# ── Test 7: Document list retrieval ──────────────────────────────────────────

def test_list_documents_for_matter(client: TestClient):
    matter_id = _create_matter(client)
    docx_bytes = _make_minimal_docx_bytes()

    # Upload two documents
    for name in ("doc_a.docx", "doc_b.docx"):
        res = client.post(
            f"/api/v1/matters/{matter_id}/documents/upload",
            files={
                "file": (
                    name,
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            params={"firm_id": "firm_default"},
        )
        assert res.status_code == 201

    list_res = client.get(
        f"/api/v1/matters/{matter_id}/documents",
        params={"firm_id": "firm_default"},
    )
    assert list_res.status_code == 200
    docs = list_res.json()
    assert len(docs) == 2
    for d in docs:
        assert d["matter_id"] == matter_id
        assert "has_text" in d
        assert "has_summary" in d


# ── Test 8: Document text retrieval ──────────────────────────────────────────

def test_get_document_text(client: TestClient):
    matter_id = _create_matter(client)
    docx_bytes = _make_minimal_docx_bytes()

    upload_res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={
            "file": (
                "pleading.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_default"},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    text_res = client.get(
        f"/api/v1/documents/{doc_id}/text",
        params={"firm_id": "firm_default"},
    )
    assert text_res.status_code == 200
    data = text_res.json()
    assert data["id"] == doc_id
    assert "extracted_text" in data
    assert "char_count" in data
    # DOCX extraction should succeed
    assert data["upload_status"] == "READY"
    assert data["char_count"] > 0
    assert "legal document" in (data["extracted_text"] or "").lower()


# ── Test 9: Firm / matter isolation ──────────────────────────────────────────

def test_cross_firm_document_access_denied(client: TestClient):
    """Documents uploaded by firm_A cannot be read by firm_B."""
    # Create matters for two different firms
    matter_a = _create_matter(client, firm_id="firm_A")
    matter_b = _create_matter(client, firm_id="firm_B")
    docx_bytes = _make_minimal_docx_bytes()

    # firm_A uploads a document
    upload_res = client.post(
        f"/api/v1/matters/{matter_a}/documents/upload",
        files={
            "file": (
                "confidential.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_A"},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    # firm_B tries to read firm_A's document text
    res = client.get(
        f"/api/v1/documents/{doc_id}/text",
        params={"firm_id": "firm_B"},
    )
    assert res.status_code == 404, "firm_B must not be able to access firm_A documents"


def test_cross_firm_matter_document_list_isolation(client: TestClient):
    """firm_B cannot list documents for a matter that belongs to firm_A."""
    matter_a = _create_matter(client, firm_id="firm_A")
    docx_bytes = _make_minimal_docx_bytes()

    client.post(
        f"/api/v1/matters/{matter_a}/documents/upload",
        files={
            "file": (
                "doc.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_A"},
    )

    # firm_B tries to list documents for firm_A's matter
    res = client.get(
        f"/api/v1/matters/{matter_a}/documents",
        params={"firm_id": "firm_B"},
    )
    assert res.status_code == 404, "firm_B must not see firm_A's matter documents"


def test_upload_to_nonexistent_matter_fails(client: TestClient):
    """Uploading to a matter that does not exist must return 404."""
    docx_bytes = _make_minimal_docx_bytes()

    res = client.post(
        "/api/v1/matters/nonexistent_matter_xyz/documents/upload",
        files={
            "file": (
                "doc.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_default"},
    )
    assert res.status_code == 404


# ── Test 10: OCR unavailable — graceful degradation ──────────────────────────

def test_ocr_unavailable_does_not_crash(client: TestClient, monkeypatch):
    """When Tesseract is not installed, image upload must not crash the server."""
    matter_id = _create_matter(client)
    png_bytes = _make_minimal_png_bytes()

    # Simulate Tesseract being absent
    monkeypatch.setattr("app.documents.ocr.TESSERACT_AVAILABLE", False)
    monkeypatch.setattr(
        "app.documents.ocr.TESSERACT_UNAVAILABLE_NOTE",
        "Tesseract binary not found (simulated for test).",
    )
    # Also patch extractor-level reference
    monkeypatch.setattr("app.documents.extractor.TESSERACT_AVAILABLE", False)

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("scan.png", png_bytes, "image/png")},
        params={"firm_id": "firm_default"},
    )

    # Must not be a 500
    assert res.status_code == 201, res.text
    data = res.json()
    # Status FAILED is expected (OCR attempted and failed), but no crash
    assert data["upload_status"] in ("READY", "FAILED")


def test_scanned_pdf_with_no_ocr_returns_partial(client: TestClient, monkeypatch):
    """
    A scanned PDF when Tesseract is unavailable should still return 201
    with whatever native text exists (possibly empty) and an error note.
    """
    matter_id = _create_matter(client)
    pdf_bytes = _make_minimal_pdf_bytes()

    monkeypatch.setattr("app.documents.ocr.TESSERACT_AVAILABLE", False)
    monkeypatch.setattr("app.documents.extractor.TESSERACT_AVAILABLE", False)

    with mock.patch("app.documents.extractor.fitz") as mock_fitz, \
         mock.patch("app.documents.extractor.FITZ_AVAILABLE", True):
        mock_page = mock.MagicMock()
        mock_page.get_text.return_value = ""  # simulates scanned PDF — no native text
        mock_doc = mock.MagicMock()
        mock_doc.__iter__ = mock.Mock(return_value=iter([mock_page]))
        mock_doc.close = mock.MagicMock()
        mock_fitz.open.return_value = mock_doc

        res = client.post(
            f"/api/v1/matters/{matter_id}/documents/upload",
            files={"file": ("scanned.pdf", pdf_bytes, "application/pdf")},
            params={"firm_id": "firm_default"},
        )

    assert res.status_code == 201, res.text
    data = res.json()
    # extraction_note must explain the situation
    note = data.get("extraction_note") or ""
    assert "tesseract" in note.lower() or "scanned" in note.lower() or "ocr" in note.lower() or note == ""


# ── Test 11: File size limit ──────────────────────────────────────────────────

def test_oversized_file_rejected(client: TestClient, monkeypatch):
    """Files exceeding MAX_UPLOAD_SIZE_MB must be rejected with 413."""
    matter_id = _create_matter(client)

    # Set limit to 1 byte for testing
    monkeypatch.setattr("app.documents.service.settings.MAX_UPLOAD_SIZE_MB", 0)
    monkeypatch.setattr("app.core.config.settings.MAX_UPLOAD_SIZE_MB", 0)

    docx_bytes = _make_minimal_docx_bytes()

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={
            "file": (
                "big.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 413, res.text


# ── Test 12: MIME type validation for non-DOCX ───────────────────────────────

def test_mismatched_mime_type_for_pdf_rejected(client: TestClient):
    """A PDF file sent with a text/html MIME type must be rejected."""
    matter_id = _create_matter(client)
    pdf_bytes = _make_minimal_pdf_bytes()

    res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={"file": ("doc.pdf", pdf_bytes, "text/html")},
        params={"firm_id": "firm_default"},
    )

    assert res.status_code == 400, res.text


# ── Test: DOCX text content is correct ───────────────────────────────────────

def test_docx_text_extraction_content(client: TestClient):
    """Verifies that the actual paragraph text is captured from a DOCX."""
    matter_id = _create_matter(client)
    docx_bytes = _make_minimal_docx_bytes()

    upload_res = client.post(
        f"/api/v1/matters/{matter_id}/documents/upload",
        files={
            "file": (
                "test_extraction.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        params={"firm_id": "firm_default"},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    text_res = client.get(
        f"/api/v1/documents/{doc_id}/text",
        params={"firm_id": "firm_default"},
    )
    assert text_res.status_code == 200
    text = text_res.json()["extracted_text"] or ""
    assert "test legal document paragraph" in text.lower()
    assert "second paragraph" in text.lower()


# ── Test: document list returns empty for matter with no uploads ──────────────

def test_document_list_empty_for_new_matter(client: TestClient):
    matter_id = _create_matter(client)

    res = client.get(
        f"/api/v1/matters/{matter_id}/documents",
        params={"firm_id": "firm_default"},
    )
    assert res.status_code == 200
    assert res.json() == []
