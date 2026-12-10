"""
Document Intelligence Schemas (Phase 1)
========================================
Pydantic response models for document upload, retrieval and text extraction.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class DocumentUploadResponse(BaseModel):
    """Returned immediately after a successful document upload and extraction."""
    id: str
    matter_id: str
    firm_id: str
    title: str
    file_type: str
    file_size: int
    upload_status: str
    ocr_applied: bool
    extraction_note: Optional[str] = None
    created_at: datetime


class DocumentListItem(BaseModel):
    """Lightweight summary row for the document list endpoint."""
    id: str
    matter_id: str
    title: str
    file_type: str
    file_size: int
    upload_status: str
    ocr_applied: bool
    has_text: bool
    has_summary: bool
    created_at: datetime


class DocumentTextResponse(BaseModel):
    """Full extracted text for a single document."""
    id: str
    matter_id: str
    title: str
    file_type: str
    upload_status: str
    ocr_applied: bool
    extracted_text: Optional[str]
    summary: Optional[str]
    char_count: int
    created_at: datetime


# ── Phase 4 schemas ───────────────────────────────────────────────────────────

from typing import Any, Dict, List  # noqa: E402


class DocumentCitation(BaseModel):
    source: str
    chunk_index: Optional[int] = None


class DocumentQAResponse(BaseModel):
    answer: str
    citations: List[DocumentCitation]
    evidence_count: int
    insufficient: bool


class DocumentSummaryResponse(BaseModel):
    document_id: str
    title: str
    summary: str
    generated: bool


class LegalExtractionResponse(BaseModel):
    """Structured legal information extracted from a document."""
    data: Dict[str, Any]
    parse_error: bool = False


class DeadlineItem(BaseModel):
    description: str
    date: Optional[str] = None
    type: str = "explicit"  # "explicit" | "inferred"


class ObligationItem(BaseModel):
    party: str
    obligation: str
    deadline: Optional[str] = None


class DeadlinesResponse(BaseModel):
    deadlines: List[DeadlineItem]
    obligations: List[ObligationItem]
    source_passages: int
    message: Optional[str] = None
    error: Optional[str] = None
