"""
Document Intelligence Controller (Phase 1)
============================================
Endpoints:
  POST  /matters/{matter_id}/documents/upload  — Upload and extract a document
  GET   /matters/{matter_id}/documents         — List documents for a matter
  GET   /documents/{document_id}/text          — Retrieve extracted text

Authentication and firm isolation follow the existing workspace pattern:
  - firm_id is a query param defaulting to "firm_default"
  - All DB queries are tenant-scoped by TenantRepository
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlmodel import Session

from app.auth.repository import get_session
from app.workspace.repository import TenantRepository
from app.documents.schema import (
    DocumentListItem,
    DocumentTextResponse,
    DocumentUploadResponse,
    DocumentQAResponse,
    DocumentSummaryResponse,
    LegalExtractionResponse,
    DeadlinesResponse,
)
from app.documents.service import process_document_upload

router = APIRouter(tags=["documents"])


# ── Upload ────────────────────────────────────────────────────────────────────

@router.post(
    "/matters/{matter_id}/documents/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document and extract its text",
)
async def api_upload_document(
    matter_id: str,
    file: UploadFile = File(...),
    firm_id: str = Query(default="firm_default"),
    request: Request = None,
    session: Session = Depends(get_session),
):
    """
    Upload a PDF, DOCX, PNG, or JPG document associated with a matter.

    - Validates file extension, MIME type and size.
    - Saves the file to the configured UPLOAD_DIR.
    - Extracts text using PyMuPDF (PDF), python-docx (DOCX), or pytesseract (images).
    - Attempts OCR fallback for scanned PDFs.
    - Optionally generates a document summary via Groq.
    - Persists the MatterDocument record and returns upload metadata.
    """
    # Verify the matter exists and belongs to this firm
    repo = TenantRepository(session, firm_id=firm_id)
    matter = repo.get_matter(matter_id)
    if not matter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Matter '{matter_id}' not found for firm '{firm_id}'.",
        )

    content_length: Optional[int] = None
    if request:
        cl_header = request.headers.get("content-length")
        if cl_header and cl_header.isdigit():
            content_length = int(cl_header)

    doc, extraction_note = await process_document_upload(
        upload=file,
        matter_id=matter_id,
        firm_id=firm_id,
        session=session,
        content_length=content_length,
    )

    return DocumentUploadResponse(
        id=doc.id,
        matter_id=doc.matter_id,
        firm_id=doc.firm_id,
        title=doc.title,
        file_type=doc.file_type,
        file_size=doc.file_size,
        upload_status=doc.upload_status,
        ocr_applied=doc.ocr_applied,
        extraction_note=extraction_note or None,
        created_at=doc.created_at,
    )


# ── List documents ────────────────────────────────────────────────────────────

@router.get(
    "/matters/{matter_id}/documents",
    response_model=List[DocumentListItem],
    summary="List documents for a matter",
)
def api_list_documents(
    matter_id: str,
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Returns all documents associated with a matter, ordered by upload date descending.
    Documents from other firms are never returned.
    """
    repo = TenantRepository(session, firm_id=firm_id)

    # Confirm matter belongs to this firm
    matter = repo.get_matter(matter_id)
    if not matter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Matter '{matter_id}' not found for firm '{firm_id}'.",
        )

    documents = repo.list_matter_documents(matter_id)

    return [
        DocumentListItem(
            id=d.id,
            matter_id=d.matter_id,
            title=d.title,
            file_type=d.file_type,
            file_size=d.file_size,
            upload_status=d.upload_status,
            ocr_applied=d.ocr_applied,
            has_text=bool(d.extracted_text),
            has_summary=bool(d.summary),
            created_at=d.created_at,
        )
        for d in documents
    ]


# ── Get extracted text ────────────────────────────────────────────────────────

@router.get(
    "/documents/{document_id}/text",
    response_model=DocumentTextResponse,
    summary="Retrieve extracted text for a document",
)
def api_get_document_text(
    document_id: str,
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Returns the full extracted text and optional summary for a document.
    Validates that the document belongs to the requesting firm.
    """
    from sqlmodel import select
    from app.workspace.model import MatterDocument

    statement = select(MatterDocument).where(
        MatterDocument.id == document_id,
        MatterDocument.firm_id == firm_id,
    )
    doc = session.exec(statement).first()

    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found for firm '{firm_id}'.",
        )

    return DocumentTextResponse(
        id=doc.id,
        matter_id=doc.matter_id,
        title=doc.title,
        file_type=doc.file_type,
        upload_status=doc.upload_status,
        ocr_applied=doc.ocr_applied,
        extracted_text=doc.extracted_text,
        summary=doc.summary,
        char_count=len(doc.extracted_text) if doc.extracted_text else 0,
        created_at=doc.created_at,
    )


# ── Phase 4: Document Analysis endpoints ─────────────────────────────────────

from pydantic import BaseModel as _BaseModel
from app.documents.analysis import (
    answer_document_question,
    summarize_document,
    extract_legal_information,
    identify_deadlines,
)


class _QARequest(_BaseModel):
    question: str
    top_k: int = 6


@router.post(
    "/matters/{matter_id}/documents/qa",
    response_model=DocumentQAResponse,
    summary="Answer a question using uploaded documents for this matter",
)
def api_document_qa(
    matter_id: str,
    body: _QARequest,
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Retrieve relevant chunks via hybrid RRF, then generate a grounded answer.
    Returns inline citations for every document passage used.
    """
    repo = TenantRepository(session, firm_id=firm_id)
    if not repo.get_matter(matter_id):
        raise HTTPException(status_code=404, detail=f"Matter '{matter_id}' not found.")

    result = answer_document_question(
        question=body.question,
        matter_id=matter_id,
        firm_id=firm_id,
        top_k=body.top_k,
    )
    return DocumentQAResponse(**result)


@router.post(
    "/documents/{document_id}/summarize",
    response_model=DocumentSummaryResponse,
    summary="Generate or retrieve a summary for a specific document",
)
def api_summarize_document(
    document_id: str,
    force: bool = Query(default=False, description="Regenerate even if summary exists"),
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Returns the cached summary if one exists. Set force=true to regenerate.
    Writes the summary back to MatterDocument.summary on new generation.
    """
    try:
        result = summarize_document(
            document_id=document_id,
            firm_id=firm_id,
            session=session,
            force=force,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return DocumentSummaryResponse(**result)


@router.get(
    "/matters/{matter_id}/documents/extract",
    response_model=LegalExtractionResponse,
    summary="Extract structured legal information from matter documents",
)
def api_extract_legal_info(
    matter_id: str,
    document_id: Optional[str] = Query(default=None, description="Restrict to one document"),
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Extracts parties, dates, obligations, payment terms and clauses.
    Uses the full extracted_text of a single document when document_id is given,
    otherwise retrieves the top document chunks for the matter.
    """
    repo = TenantRepository(session, firm_id=firm_id)
    if not repo.get_matter(matter_id):
        raise HTTPException(status_code=404, detail=f"Matter '{matter_id}' not found.")

    result = extract_legal_information(
        matter_id=matter_id,
        firm_id=firm_id,
        document_id=document_id,
        session=session if document_id else None,
    )

    parse_error = result.pop("parse_error", False)
    return LegalExtractionResponse(data=result, parse_error=parse_error)


@router.get(
    "/matters/{matter_id}/documents/deadlines",
    response_model=DeadlinesResponse,
    summary="Identify deadlines and obligations from matter documents",
)
def api_identify_deadlines(
    matter_id: str,
    firm_id: str = Query(default="firm_default"),
    session: Session = Depends(get_session),
):
    """
    Scans document chunks for explicit and inferred deadlines and obligations.
    Does not create calendar events.
    """
    repo = TenantRepository(session, firm_id=firm_id)
    if not repo.get_matter(matter_id):
        raise HTTPException(status_code=404, detail=f"Matter '{matter_id}' not found.")

    raw = identify_deadlines(matter_id=matter_id, firm_id=firm_id)

    # Coerce list items to match the pydantic models
    deadlines = [
        {"description": d.get("description", ""), "date": d.get("date"),
         "type": d.get("type", "explicit")}
        for d in raw.get("deadlines", [])
    ]
    obligations = [
        {"party": o.get("party", ""), "obligation": o.get("obligation", ""),
         "deadline": o.get("deadline")}
        for o in raw.get("obligations", [])
    ]
    return DeadlinesResponse(
        deadlines=deadlines,
        obligations=obligations,
        source_passages=raw.get("source_passages", 0),
        message=raw.get("message"),
        error=raw.get("error"),
    )
