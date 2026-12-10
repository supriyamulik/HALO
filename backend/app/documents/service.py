"""
Document Intelligence Service (Phase 1)
=========================================
Orchestrates:
  - File validation (extension, MIME type, size)
  - Unique filename generation
  - Local storage
  - Text extraction (via extractor module)
  - Optional AI summarisation (via Groq; non-fatal if unavailable)
  - Database persistence using the existing TenantRepository

All storage paths are isolated by firm_id/matter_id to prevent cross-tenant
access via predictable filenames.
"""

import logging
import os
import uuid
from pathlib import Path
from typing import Optional, Tuple

from fastapi import HTTPException, UploadFile, status
from sqlmodel import Session

from app.core.config import settings
from app.workspace.model import MatterDocument, now_utc
from app.workspace.repository import TenantRepository
from app.documents.extractor import extract_text, ExtractionResult

logger = logging.getLogger(__name__)

# ── Allowed file types ────────────────────────────────────────────────────────

ALLOWED_EXTENSIONS = {"pdf", "docx", "png", "jpg", "jpeg"}

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/png",
    "image/jpeg",
}

# MIME types that browsers / OS may send for DOCX — accept all of them
DOCX_MIME_ALIASES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/octet-stream",
    "application/zip",
}


def _get_upload_root() -> Path:
    """Returns the configured upload root directory, creating it if absent."""
    root = Path(settings.UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _matter_upload_dir(firm_id: str, matter_id: str) -> Path:
    """Returns (and creates) the per-matter upload subdirectory."""
    path = _get_upload_root() / firm_id / matter_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _validate_file(upload: UploadFile, content_length: Optional[int]) -> Tuple[str, str]:
    """
    Validates extension, MIME type and file size.

    Returns (clean_extension, original_filename).
    Raises HTTPException 400/413 on violations.
    """
    filename = upload.filename or "unknown"
    ext = Path(filename).suffix.lstrip(".").lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"File type '.{ext}' is not supported. "
                f"Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
            ),
        )

    # MIME validation — be lenient with DOCX because browsers vary
    content_type = (upload.content_type or "").lower().split(";")[0].strip()
    if ext == "docx":
        if content_type and content_type not in DOCX_MIME_ALIASES and content_type not in ALLOWED_MIME_TYPES:
            logger.warning("DOCX uploaded with unusual MIME %s — accepting anyway", content_type)
    else:
        if content_type and content_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Content-Type '{content_type}' is not permitted for '.{ext}' files.",
            )

    # Size check (if Content-Length header was available)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if content_length and content_length > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    return ext, filename


def _generate_file_key(firm_id: str, matter_id: str, ext: str) -> str:
    """Generates a collision-safe, path-safe filename."""
    unique_id = uuid.uuid4().hex
    return f"{firm_id}/{matter_id}/{unique_id}.{ext}"


def _attempt_summarise(text: str) -> Optional[str]:
    """
    Optionally generate a document summary via Groq.
    Returns None (gracefully) if the API key is missing, Groq is unreachable,
    or the text is too short to be worth summarising.
    """
    if len(text.strip()) < 200:
        return None

    groq_key = os.environ.get("GROQ_API_KEY", "")
    if not groq_key:
        return None

    try:
        import json
        import urllib.request
        import urllib.error

        snippet = text[:4000]  # Keep prompt cost bounded
        payload = {
            "model": os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b"),
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a legal document summariser. "
                        "Produce a concise summary (3-5 sentences) of the key legal content, "
                        "parties, provisions and dates mentioned in the document excerpt."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Summarise this legal document excerpt:\n\n{snippet}",
                },
            ],
            "temperature": 0.0,
            "max_tokens": 300,
            "seed": 42,
        }
        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=data_bytes,
            headers={
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            choices = result.get("choices", [])
            if choices:
                return choices[0].get("message", {}).get("content", "").strip() or None
    except Exception as exc:
        logger.warning("Document summarisation failed (non-fatal): %s", exc)

    return None


# ── Main upload orchestration ─────────────────────────────────────────────────

async def process_document_upload(
    upload: UploadFile,
    matter_id: str,
    firm_id: str,
    session: Session,
    content_length: Optional[int] = None,
) -> Tuple[MatterDocument, str]:
    """
    Full upload pipeline:
      1. Validate file
      2. Read bytes (enforcing size limit)
      3. Save to disk
      4. Extract text
      5. Optionally summarise
      6. Persist MatterDocument record
      7. Chunk and index document for RAG (Phase 3)

    Returns (matter_document, extraction_note).
    """
    repo = TenantRepository(session, firm_id=firm_id)

    # 1. Validate
    ext, original_filename = _validate_file(upload, content_length)

    # 2. Read bytes with hard size limit
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    file_bytes = await upload.read()
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    # 3. Save to disk
    upload_dir = _matter_upload_dir(firm_id, matter_id)
    file_key = _generate_file_key(firm_id, matter_id, ext)
    # file_key uses slashes; on-disk we use just the UUID part within the dir
    disk_filename = Path(file_key).name
    disk_path = upload_dir / disk_filename

    try:
        disk_path.write_bytes(file_bytes)
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save uploaded file: {exc}",
        )

    # 4. Extract text
    extraction: ExtractionResult = extract_text(disk_path, ext)
    upload_status = "READY" if extraction.success else "FAILED"

    # 5. Optional summarisation (non-fatal)
    summary: Optional[str] = None
    if extraction.success and extraction.text:
        summary = _attempt_summarise(extraction.text)

    # 6. Persist record using TenantRepository
    doc_title = Path(original_filename).stem or original_filename
    doc = MatterDocument(
        firm_id=firm_id,
        matter_id=matter_id,
        title=doc_title,
        file_key=file_key,
        file_type=ext,
        file_size=len(file_bytes),
        extracted_text=extraction.text if extraction.text else None,
        ocr_applied=extraction.ocr_applied,
        summary=summary,
        upload_status=upload_status,
        created_at=now_utc(),
    )
    repo.add_matter_document(doc)

    # 7. Chunk and index for RAG (Phase 3) - non-fatal if it fails
    if extraction.success and extraction.text and len(extraction.text.strip()) > 100:
        try:
            from app.documents.chunker import prepare_chunks_for_indexing
            from app.documents.indexer import index_document_chunks
            from app.retrieval.service import HybridRetrievalService
            
            # Prepare chunks
            chunk_records = prepare_chunks_for_indexing(
                document_id=doc.id,
                matter_id=matter_id,
                firm_id=firm_id,
                extracted_text=extraction.text
            )
            
            # Get embedding model from retrieval service (may be None if unavailable)
            retrieval_service = HybridRetrievalService.get_instance()
            retrieval_service._ensure_dense_encoder()
            
            # Index chunks with embeddings
            chunk_count = index_document_chunks(
                db_session=session,
                document_id=doc.id,
                chunk_records=chunk_records,
                embedding_model=retrieval_service.embedding_model,
                embedding_tokenizer=retrieval_service.embedding_tokenizer
            )
            
            logger.info(f"Indexed {chunk_count} chunks for document {doc.id}")
            
        except Exception as exc:
            logger.warning(f"Failed to index document chunks (non-fatal): {exc}")

    return doc, extraction.error_note or ""
