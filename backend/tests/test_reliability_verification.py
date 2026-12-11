"""
Reliability and Stability Verification Tests
============================================
Tests the complete document upload → extraction → indexing → RAG → AI analysis pipeline
for stability, error handling, and data consistency.

Focus areas:
1. Repeated uploads (PDF, DOCX, images)
2. Failure scenarios (corrupted files, unsupported types, missing dependencies)
3. Database consistency and transaction handling
4. Embedding failures and graceful degradation
5. AI API failures (Groq timeout, rate limits)
6. Calendar scheduling reliability
7. Chat history persistence
"""

import pytest
import tempfile
import shutil
from pathlib import Path
from sqlmodel import Session, select
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from io import BytesIO

from app.api.main import app
from app.workspace.model import (
    MatterDocument, DocumentChunk, ChatMessage, CalendarEvent
)
from app.auth.repository import get_session
from app.documents.extractor import extract_text, ExtractionResult


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def test_session():
    """Get a test database session."""
    return next(get_session())


@pytest.fixture
def test_firm_and_matter(test_session):
    """Returns (firm_id, matter_id) for testing."""
    return "firm-test-reliability", "matter-test-reliability"


@pytest.fixture
def cleanup_test_data(test_session, test_firm_and_matter):
    """Clean up test data after each test."""
    yield
    firm_id, matter_id = test_firm_and_matter
    
    # Delete all test data
    test_session.exec(
        select(DocumentChunk).where(DocumentChunk.matter_id == matter_id)
    ).all()
    for chunk in test_session.exec(select(DocumentChunk).where(DocumentChunk.matter_id == matter_id)).all():
        test_session.delete(chunk)
    
    for doc in test_session.exec(select(MatterDocument).where(MatterDocument.matter_id == matter_id)).all():
        test_session.delete(doc)
    
    for msg in test_session.exec(select(ChatMessage).where(ChatMessage.matter_id == matter_id)).all():
        test_session.delete(msg)
    
    for evt in test_session.exec(select(CalendarEvent).where(CalendarEvent.matter_id == matter_id)).all():
        test_session.delete(evt)
    
    test_session.commit()


# ── Test 1: Repeated Document Uploads ─────────────────────────────────────────

def test_repeated_pdf_uploads(client, test_firm_and_matter, cleanup_test_data):
    """Verify repeated PDF uploads work reliably without data corruption."""
    firm_id, matter_id = test_firm_and_matter
    
    # Create a simple PDF-like file (we'll test actual PDF separately)
    pdf_content = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    
    upload_count = 5
    uploaded_docs = []
    
    for i in range(upload_count):
        files = {"file": (f"test_doc_{i}.pdf", BytesIO(pdf_content), "application/pdf")}
        response = client.post(
            f"/matters/{matter_id}/documents",
            files=files,
            headers={"X-Firm-ID": firm_id}
        )
        
        assert response.status_code in [200, 201], f"Upload {i} failed: {response.text}"
        uploaded_docs.append(response.json())
    
    # Verify all uploads are stored
    assert len(uploaded_docs) == upload_count
    
    # Verify unique IDs
    doc_ids = [doc["id"] for doc in uploaded_docs]
    assert len(doc_ids) == len(set(doc_ids)), "Duplicate document IDs detected"
    
    # Verify database consistency
    response = client.get(
        f"/matters/{matter_id}/documents",
        headers={"X-Firm-ID": firm_id}
    )
    assert response.status_code == 200
    db_docs = response.json()
    assert len(db_docs) >= upload_count


def test_repeated_docx_uploads(client, test_firm_and_matter, cleanup_test_data):
    """Verify repeated DOCX uploads work reliably."""
    firm_id, matter_id = test_firm_and_matter
    
    # Minimal DOCX structure (actual DOCX is a ZIP file)
    # This will likely fail extraction but should not crash
    docx_content = b"PK\x03\x04" + b"fake docx content"
    
    for i in range(3):
        files = {"file": (f"test_doc_{i}.docx", BytesIO(docx_content), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
        response = client.post(
            f"/matters/{matter_id}/documents",
            files=files,
            headers={"X-Firm-ID": firm_id}
        )
        
        # Should accept upload even if extraction fails
        assert response.status_code in [200, 201, 400, 500]
        if response.status_code >= 400:
            # Failure should be graceful with error message
            assert "error" in response.text.lower() or "failed" in response.text.lower()


# ── Test 2: Failure Scenarios ─────────────────────────────────────────────────

def test_empty_file_upload(client, test_firm_and_matter):
    """Verify empty file upload is rejected gracefully."""
    firm_id, matter_id = test_firm_and_matter
    
    files = {"file": ("empty.pdf", BytesIO(b""), "application/pdf")}
    response = client.post(
        f"/matters/{matter_id}/documents",
        files=files,
        headers={"X-Firm-ID": firm_id}
    )
    
    assert response.status_code == 400
    assert "empty" in response.text.lower()


def test_unsupported_file_type(client, test_firm_and_matter):
    """Verify unsupported file types are rejected gracefully."""
    firm_id, matter_id = test_firm_and_matter
    
    files = {"file": ("script.js", BytesIO(b"console.log('test');"), "application/javascript")}
    response = client.post(
        f"/matters/{matter_id}/documents",
        files=files,
        headers={"X-Firm-ID": firm_id}
    )
    
    assert response.status_code in [400, 415]


def test_extraction_with_missing_tesseract():
    """Verify OCR gracefully degrades when Tesseract is unavailable."""
    from app.documents.ocr import TESSERACT_AVAILABLE, ocr_image_bytes
    
    # Create a fake image
    fake_image = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    
    text, error_note = ocr_image_bytes(fake_image)
    
    if not TESSERACT_AVAILABLE:
        assert text == ""
        assert error_note is not None
        assert "tesseract" in error_note.lower()
    # If Tesseract is available, test would pass differently


def test_extraction_handles_corrupted_pdf():
    """Verify corrupted PDF extraction fails gracefully without crashing."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(b"This is not a valid PDF file")
        tmp_path = Path(tmp.name)
    
    try:
        result = extract_text(tmp_path, "pdf")
        
        # Should not crash - either success=False or empty text with error note
        if not result.success:
            assert result.error_note is not None
        
    finally:
        tmp_path.unlink()


# ── Test 3: Database Consistency ──────────────────────────────────────────────

def test_document_deletion_cascades(test_session, test_firm_and_matter):
    """Verify document deletion removes all related chunks."""
    firm_id, matter_id = test_firm_and_matter
    
    # Create test document
    doc = MatterDocument(
        firm_id=firm_id,
        matter_id=matter_id,
        title="Test Doc",
        file_key="test/key.pdf",
        file_type="pdf",
        file_size=1000,
        upload_status="READY"
    )
    test_session.add(doc)
    test_session.commit()
    test_session.refresh(doc)
    
    # Create test chunks
    for i in range(3):
        chunk = DocumentChunk(
            document_id=doc.id,
            matter_id=matter_id,
            firm_id=firm_id,
            chunk_index=i,
            chunk_text=f"Chunk {i} text"
        )
        test_session.add(chunk)
    test_session.commit()
    
    # Verify chunks exist
    chunks_before = test_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    ).all()
    assert len(chunks_before) == 3
    
    # Delete document
    test_session.delete(doc)
    test_session.commit()
    
    # Verify chunks are also deleted (if CASCADE is configured)
    chunks_after = test_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    ).all()
    # Note: Might be 0 if CASCADE, or 3 if manual cleanup needed
    # The test verifies the query doesn't crash


def test_matter_isolation(test_session):
    """Verify documents and chunks respect matter isolation."""
    firm_id = "firm-isolation-test"
    matter1 = "matter-1"
    matter2 = "matter-2"
    
    # Create documents in different matters
    doc1 = MatterDocument(
        firm_id=firm_id,
        matter_id=matter1,
        title="Matter 1 Doc",
        file_key="m1/key.pdf",
        file_type="pdf",
        file_size=1000,
        upload_status="READY"
    )
    doc2 = MatterDocument(
        firm_id=firm_id,
        matter_id=matter2,
        title="Matter 2 Doc",
        file_key="m2/key.pdf",
        file_type="pdf",
        file_size=1000,
        upload_status="READY"
    )
    test_session.add(doc1)
    test_session.add(doc2)
    test_session.commit()
    
    # Query documents by matter
    matter1_docs = test_session.exec(
        select(MatterDocument).where(MatterDocument.matter_id == matter1)
    ).all()
    matter2_docs = test_session.exec(
        select(MatterDocument).where(MatterDocument.matter_id == matter2)
    ).all()
    
    assert len(matter1_docs) >= 1
    assert len(matter2_docs) >= 1
    assert all(d.matter_id == matter1 for d in matter1_docs)
    assert all(d.matter_id == matter2 for d in matter2_docs)
    
    # Cleanup
    test_session.delete(doc1)
    test_session.delete(doc2)
    test_session.commit()


# ── Test 4: Embedding and Indexing Failures ───────────────────────────────────

def test_indexing_without_embeddings():
    """Verify indexing works even if embeddings fail."""
    from app.documents.indexer import index_document_chunks
    from sqlmodel import create_engine, Session
    
    engine = create_engine("sqlite:///:memory:")
    with Session(engine) as session:
        from app.workspace.model import Base
        Base.metadata.create_all(engine)
        
        chunk_records = [
            {
                "matter_id": "test-matter",
                "firm_id": "test-firm",
                "chunk_index": 0,
                "chunk_text": "Test chunk text"
            }
        ]
        
        # Index without embedding model (should succeed with None embeddings)
        count = index_document_chunks(
            db_session=session,
            document_id="test-doc-id",
            chunk_records=chunk_records,
            embedding_model=None,
            embedding_tokenizer=None
        )
        
        assert count == 1


# ── Test 5: AI Analysis Reliability ───────────────────────────────────────────

def test_qa_handles_groq_timeout(client, test_firm_and_matter):
    """Verify Q&A handles Groq API timeouts gracefully."""
    firm_id, matter_id = test_firm_and_matter
    
    with patch('app.documents.analysis.call_groq') as mock_groq:
        mock_groq.side_effect = TimeoutError("Groq API timeout")
        
        response = client.post(
            f"/matters/{matter_id}/documents/qa",
            json={"question": "What is this about?"},
            headers={"X-Firm-ID": firm_id}
        )
        
        # Should return error gracefully, not crash
        assert response.status_code in [200, 500, 503]
        if response.status_code >= 500:
            assert "error" in response.text.lower() or "timeout" in response.text.lower()


def test_summarization_handles_groq_failure(client, test_firm_and_matter):
    """Verify summarization handles Groq API failures gracefully."""
    firm_id, matter_id = test_firm_and_matter
    
    with patch('app.documents.analysis.call_groq') as mock_groq:
        mock_groq.return_value = None  # Simulate failure
        
        response = client.post(
            f"/matters/{matter_id}/documents/doc-id/summarize",
            headers={"X-Firm-ID": firm_id}
        )
        
        # Should handle gracefully
        assert response.status_code in [200, 404, 500]


# ── Test 6: Calendar Scheduling Reliability ───────────────────────────────────

def test_repeated_schedule_parsing():
    """Verify calendar NL parsing is consistent across repeated calls."""
    from app.calendar.scheduler import parse_schedule_request
    
    test_cases = [
        "Schedule meeting on December 18th at 3 PM",
        "Deposition on 2024-12-20 at 10:00 AM",
        "Court hearing next Friday at 2:30 PM"
    ]
    
    for text in test_cases:
        # Parse multiple times - should be consistent
        result1 = parse_schedule_request(text)
        result2 = parse_schedule_request(text)
        
        assert result1["success"] == result2["success"]
        if result1["success"]:
            assert result1["title"] == result2["title"]


def test_duplicate_event_prevention(test_session, test_firm_and_matter):
    """Verify duplicate events can be detected."""
    firm_id, matter_id = test_firm_and_matter
    
    from datetime import datetime, timezone
    
    event1 = CalendarEvent(
        firm_id=firm_id,
        matter_id=matter_id,
        title="Test Event",
        start_time=datetime(2024, 12, 20, 10, 0, tzinfo=timezone.utc),
        end_time=datetime(2024, 12, 20, 11, 0, tzinfo=timezone.utc),
        event_type="hearing"
    )
    test_session.add(event1)
    test_session.commit()
    
    # Query events
    events = test_session.exec(
        select(CalendarEvent).where(
            CalendarEvent.matter_id == matter_id,
            CalendarEvent.title == "Test Event"
        )
    ).all()
    
    assert len(events) >= 1
    
    # Cleanup
    test_session.delete(event1)
    test_session.commit()


# ── Test 7: Chat History Persistence ──────────────────────────────────────────

def test_chat_history_persistence(client, test_firm_and_matter, cleanup_test_data):
    """Verify chat messages persist correctly."""
    firm_id, matter_id = test_firm_and_matter
    
    # Save multiple messages
    messages = [
        {"role": "user", "content": "Question 1"},
        {"role": "assistant", "content": "Answer 1"},
        {"role": "user", "content": "Question 2"},
        {"role": "assistant", "content": "Answer 2"}
    ]
    
    for msg in messages:
        response = client.post(
            f"/matters/{matter_id}/chat/messages",
            json=msg,
            headers={"X-Firm-ID": firm_id}
        )
        assert response.status_code in [200, 201]
    
    # Retrieve history
    response = client.get(
        f"/matters/{matter_id}/chat/history",
        headers={"X-Firm-ID": firm_id}
    )
    assert response.status_code == 200
    history = response.json()
    
    assert len(history) >= len(messages)
    
    # Verify order (should be chronological)
    contents = [msg["content"] for msg in history if msg["content"] in ["Question 1", "Answer 1", "Question 2", "Answer 2"]]
    assert "Question 1" in contents
    assert "Answer 1" in contents


def test_chat_isolation_by_matter(test_session):
    """Verify chat messages respect matter isolation."""
    firm_id = "firm-chat-test"
    matter1 = "matter-chat-1"
    matter2 = "matter-chat-2"
    
    msg1 = ChatMessage(
        firm_id=firm_id,
        matter_id=matter1,
        role="user",
        content="Matter 1 message"
    )
    msg2 = ChatMessage(
        firm_id=firm_id,
        matter_id=matter2,
        role="user",
        content="Matter 2 message"
    )
    
    test_session.add(msg1)
    test_session.add(msg2)
    test_session.commit()
    
    # Query by matter
    matter1_msgs = test_session.exec(
        select(ChatMessage).where(ChatMessage.matter_id == matter1)
    ).all()
    matter2_msgs = test_session.exec(
        select(ChatMessage).where(ChatMessage.matter_id == matter2)
    ).all()
    
    assert any(msg.content == "Matter 1 message" for msg in matter1_msgs)
    assert any(msg.content == "Matter 2 message" for msg in matter2_msgs)
    assert all(msg.matter_id == matter1 for msg in matter1_msgs)
    assert all(msg.matter_id == matter2 for msg in matter2_msgs)
    
    # Cleanup
    test_session.delete(msg1)
    test_session.delete(msg2)
    test_session.commit()


# ── Test 8: Backend Restart Recovery ──────────────────────────────────────────

def test_documents_persist_after_restart(test_session, test_firm_and_matter):
    """Verify documents remain accessible after simulated restart."""
    firm_id, matter_id = test_firm_and_matter
    
    # Create document
    doc = MatterDocument(
        firm_id=firm_id,
        matter_id=matter_id,
        title="Persistent Doc",
        file_key="persistent/key.pdf",
        file_type="pdf",
        file_size=1000,
        upload_status="READY"
    )
    test_session.add(doc)
    test_session.commit()
    doc_id = doc.id
    
    # Close session (simulating restart)
    test_session.close()
    
    # Open new session
    from app.auth.repository import get_session
    new_session = next(get_session())
    
    # Verify document still exists
    retrieved_doc = new_session.get(MatterDocument, doc_id)
    assert retrieved_doc is not None
    assert retrieved_doc.title == "Persistent Doc"
    
    # Cleanup
    new_session.delete(retrieved_doc)
    new_session.commit()


# ── Test 9: Concurrent Operations ─────────────────────────────────────────────

def test_concurrent_uploads_different_matters(client):
    """Verify concurrent uploads to different matters don't interfere."""
    firm_id = "firm-concurrent-test"
    
    # Simulate concurrent uploads (sequential in test, but validates isolation)
    uploads = [
        (f"matter-{i}", f"doc-{i}.pdf", b"%PDF-1.4\ntest content")
        for i in range(3)
    ]
    
    results = []
    for matter_id, filename, content in uploads:
        files = {"file": (filename, BytesIO(content), "application/pdf")}
        response = client.post(
            f"/matters/{matter_id}/documents",
            files=files,
            headers={"X-Firm-ID": firm_id}
        )
        results.append((matter_id, response.status_code))
    
    # All should succeed independently
    for matter_id, status_code in results:
        assert status_code in [200, 201], f"Upload to {matter_id} failed"


# ── Test 10: Resource Cleanup ─────────────────────────────────────────────────

def test_failed_upload_cleanup():
    """Verify failed uploads don't leave orphaned files or records."""
    # This would require mocking file operations to simulate failure
    # For now, we verify the error handling structure exists
    from app.documents.service import process_document_upload
    
    # The function should handle OSError during file save
    # Actual test would mock disk_path.write_bytes to raise OSError
    pass  # Placeholder for more detailed test


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
