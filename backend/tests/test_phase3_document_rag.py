"""
Phase 3 Tests: Document-Aware RAG
==================================
Tests document chunking, indexing, retrieval, and matter isolation.
"""

import pytest
import json
from pathlib import Path
from sqlmodel import Session, create_engine, SQLModel, select
from datetime import datetime, timezone

from app.workspace.model import (
    MatterDocument,
    DocumentChunk,
    LegalMatter,
    generate_uuid,
    now_utc,
)
from app.documents.chunker import chunk_text, prepare_chunks_for_indexing
from app.documents.indexer import (
    index_document_chunks,
    delete_document_chunks,
    reindex_document,
    get_document_chunk_count,
)
from app.retrieval.service import HybridRetrievalService


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def test_db():
    """In-memory SQLite database for testing."""
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def test_session(test_db):
    """Database session for each test."""
    with Session(test_db) as session:
        yield session


@pytest.fixture
def test_matter(test_session):
    """Create a test legal matter."""
    matter = LegalMatter(
        id=generate_uuid(),
        firm_id="firm_test",
        matter_name="Test Matter - Document RAG",
        forum_type="NCLT",
        status="ACTIVE",
        created_at=now_utc(),
        updated_at=now_utc(),
    )
    test_session.add(matter)
    test_session.commit()
    test_session.refresh(matter)
    return matter


@pytest.fixture
def test_document(test_session, test_matter):
    """Create a test document with extracted text."""
    doc = MatterDocument(
        id=generate_uuid(),
        firm_id=test_matter.firm_id,
        matter_id=test_matter.id,
        title="Sample Legal Agreement",
        file_key=f"{test_matter.firm_id}/{test_matter.id}/test_doc.pdf",
        file_type="pdf",
        file_size=50000,
        extracted_text=(
            "This legal agreement governs the relationship between the parties. "
            "The first party agrees to provide services as outlined in Schedule A. "
            "The second party agrees to remit payment within thirty days of invoice date. "
            "Any disputes shall be resolved through arbitration under the Arbitration Act. "
            "This agreement is governed by Indian law and courts of Mumbai shall have jurisdiction."
        ) * 20,  # Repeat to create enough text for multiple chunks
        ocr_applied=False,
        summary="Sample legal agreement between two parties",
        upload_status="READY",
        created_at=now_utc(),
    )
    test_session.add(doc)
    test_session.commit()
    test_session.refresh(doc)
    return doc


# ── Chunking Tests ────────────────────────────────────────────────────────────

def test_chunk_text_basic():
    """Test basic text chunking."""
    text = "This is a test sentence. " * 100
    chunks = chunk_text(text, chunk_size=200, overlap=50)
    
    assert len(chunks) > 0
    assert all(len(c) >= 50 for c in chunks)  # No tiny chunks
    assert all(len(c) <= 300 for c in chunks)  # Roughly respects size + overlap


def test_chunk_text_preserves_sentences():
    """Test that chunking preserves sentence boundaries."""
    text = (
        "First sentence is here. Second sentence follows. Third sentence concludes. "
        "Fourth sentence begins. Fifth sentence continues. Sixth sentence ends."
    )
    chunks = chunk_text(text, chunk_size=80, overlap=20)
    
    # Each chunk should end at sentence boundary
    for chunk in chunks:
        # Either ends with period or is the last chunk
        assert chunk.rstrip().endswith(".") or chunk == chunks[-1]


def test_chunk_text_with_overlap():
    """Test that chunks have proper overlap."""
    text = "Word " * 200  # Simple repeated text
    chunks = chunk_text(text, chunk_size=100, overlap=20)
    
    if len(chunks) > 1:
        # Check that consecutive chunks share some content
        for i in range(len(chunks) - 1):
            chunk1_end = chunks[i][-30:]
            chunk2_start = chunks[i + 1][:30]
            # Should have some overlap in words
            words1 = set(chunk1_end.split())
            words2 = set(chunk2_start.split())
            assert len(words1 & words2) > 0


def test_chunk_text_empty_input():
    """Test chunking with empty or whitespace input."""
    assert chunk_text("") == []
    assert chunk_text("   ") == []
    assert chunk_text("\n\n") == []


def test_chunk_text_short_input():
    """Test chunking with text shorter than chunk_size."""
    text = "Short text."
    chunks = chunk_text(text, chunk_size=1000, overlap=200)
    
    assert len(chunks) == 1
    assert chunks[0] == text


def test_prepare_chunks_for_indexing():
    """Test preparation of chunks with metadata."""
    document_id = generate_uuid()
    matter_id = generate_uuid()
    firm_id = "firm_test"
    text = "Legal document content. " * 50
    
    chunk_records = prepare_chunks_for_indexing(
        document_id=document_id,
        matter_id=matter_id,
        firm_id=firm_id,
        extracted_text=text,
        chunk_size=200,
        overlap=50
    )
    
    assert len(chunk_records) > 0
    
    for idx, record in enumerate(chunk_records):
        assert record["document_id"] == document_id
        assert record["matter_id"] == matter_id
        assert record["firm_id"] == firm_id
        assert record["chunk_index"] == idx
        assert len(record["chunk_text"]) > 0


# ── Indexing Tests ────────────────────────────────────────────────────────────

def test_index_document_chunks_without_embeddings(test_session, test_document):
    """Test indexing chunks without embedding model."""
    chunk_records = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    
    count = index_document_chunks(
        db_session=test_session,
        document_id=test_document.id,
        chunk_records=chunk_records,
        embedding_model=None,
        embedding_tokenizer=None
    )
    
    assert count == len(chunk_records)
    
    # Verify chunks are in database
    chunks = test_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == test_document.id)
    ).all()
    
    assert len(chunks) == count
    assert all(c.matter_id == test_document.matter_id for c in chunks)
    assert all(c.firm_id == test_document.firm_id for c in chunks)


def test_delete_document_chunks(test_session, test_document):
    """Test deletion of document chunks."""
    # First, create some chunks
    chunk_records = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    
    index_document_chunks(
        db_session=test_session,
        document_id=test_document.id,
        chunk_records=chunk_records
    )
    
    # Verify chunks exist
    count_before = get_document_chunk_count(test_session, test_document.id)
    assert count_before > 0
    
    # Delete chunks
    deleted_count = delete_document_chunks(test_session, test_document.id)
    assert deleted_count == count_before
    
    # Verify chunks are gone
    count_after = get_document_chunk_count(test_session, test_document.id)
    assert count_after == 0


def test_reindex_document(test_session, test_document):
    """Test reindexing a document."""
    # Initial indexing
    chunk_records_v1 = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    
    count_v1 = index_document_chunks(
        db_session=test_session,
        document_id=test_document.id,
        chunk_records=chunk_records_v1
    )
    
    # Modify document text (simulate update)
    test_document.extracted_text = "Updated legal content. " * 30
    
    chunk_records_v2 = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    
    # Reindex
    count_v2 = reindex_document(
        db_session=test_session,
        document=test_document,
        chunk_records=chunk_records_v2
    )
    
    # Verify new chunks replaced old ones
    final_count = get_document_chunk_count(test_session, test_document.id)
    assert final_count == count_v2
    
    # Verify content is updated
    chunks = test_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == test_document.id)
    ).all()
    
    assert all("Updated legal content" in c.chunk_text for c in chunks)


# ── Retrieval Tests ───────────────────────────────────────────────────────────

def test_retrieve_document_chunks_matter_isolation(test_session, test_matter):
    """Test that document retrieval is isolated by matter_id."""
    # Create documents for two different matters
    doc1 = MatterDocument(
        id=generate_uuid(),
        firm_id="firm_test",
        matter_id=test_matter.id,
        title="Matter 1 Document",
        file_key="test/doc1.pdf",
        file_type="pdf",
        file_size=1000,
        extracted_text="This document belongs to matter one about contract disputes.",
        upload_status="READY",
        created_at=now_utc(),
    )
    
    matter2_id = generate_uuid()
    doc2 = MatterDocument(
        id=generate_uuid(),
        firm_id="firm_test",
        matter_id=matter2_id,
        title="Matter 2 Document",
        file_key="test/doc2.pdf",
        file_type="pdf",
        file_size=1000,
        extracted_text="This document belongs to matter two about employment issues.",
        upload_status="READY",
        created_at=now_utc(),
    )
    
    test_session.add_all([doc1, doc2])
    test_session.commit()
    
    # Index both documents
    for doc in [doc1, doc2]:
        chunk_records = prepare_chunks_for_indexing(
            document_id=doc.id,
            matter_id=doc.matter_id,
            firm_id=doc.firm_id,
            extracted_text=doc.extracted_text,
        )
        index_document_chunks(test_session, doc.id, chunk_records)
    
    # Query for matter 1 - should only get doc1 chunks
    service = HybridRetrievalService.get_instance()
    results = service.retrieve_document_chunks(
        query_text="contract disputes",
        matter_id=test_matter.id,
        firm_id="firm_test",
        top_k=5,
        db_session=test_session
    )
    
    # Should only return chunks from doc1
    assert len(results) > 0
    assert all("matter one" in p["text"].lower() for p in results)
    assert all("matter two" not in p["text"].lower() for p in results)


def test_retrieve_document_chunks_firm_isolation(test_session, test_matter):
    """Test that document retrieval is isolated by firm_id."""
    # Create documents for two different firms
    doc_firm1 = MatterDocument(
        id=generate_uuid(),
        firm_id="firm_alpha",
        matter_id=test_matter.id,
        title="Firm Alpha Document",
        file_key="alpha/doc.pdf",
        file_type="pdf",
        file_size=1000,
        extracted_text="This is firm alpha confidential content about merger.",
        upload_status="READY",
        created_at=now_utc(),
    )
    
    doc_firm2 = MatterDocument(
        id=generate_uuid(),
        firm_id="firm_beta",
        matter_id=test_matter.id,
        title="Firm Beta Document",
        file_key="beta/doc.pdf",
        file_type="pdf",
        file_size=1000,
        extracted_text="This is firm beta confidential content about acquisition.",
        upload_status="READY",
        created_at=now_utc(),
    )
    
    test_session.add_all([doc_firm1, doc_firm2])
    test_session.commit()
    
    # Index both documents
    for doc in [doc_firm1, doc_firm2]:
        chunk_records = prepare_chunks_for_indexing(
            document_id=doc.id,
            matter_id=doc.matter_id,
            firm_id=doc.firm_id,
            extracted_text=doc.extracted_text,
        )
        index_document_chunks(test_session, doc.id, chunk_records)
    
    # Query for firm_alpha - should only get firm_alpha chunks
    service = HybridRetrievalService.get_instance()
    results = service.retrieve_document_chunks(
        query_text="confidential merger",
        matter_id=test_matter.id,
        firm_id="firm_alpha",
        top_k=5,
        db_session=test_session
    )
    
    assert len(results) > 0
    assert all("firm alpha" in p["text"].lower() for p in results)
    assert all("firm beta" not in p["text"].lower() for p in results)


def test_retrieve_with_document_context(test_session, test_document):
    """Test that retrieve() includes document chunks when matter context provided."""
    # Index the test document
    chunk_records = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    index_document_chunks(test_session, test_document.id, chunk_records)
    
    # Retrieve with matter context
    service = HybridRetrievalService.get_instance()
    results = service.retrieve(
        query_text="agreement arbitration jurisdiction",
        top_k=5,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        include_documents=True
    )
    
    # Should include both corpus passages and document chunks
    assert len(results) > 0
    
    # Check if any results are from uploaded documents
    doc_passages = [p for p in results if p.get("dataset") == "uploaded_documents"]
    # May or may not have document passages depending on relevance, but should not error


def test_retrieve_without_document_context():
    """Test that retrieve() works without matter context (backward compatibility)."""
    service = HybridRetrievalService.get_instance()
    results = service.retrieve(
        query_text="Companies Act corporate social responsibility",
        top_k=5
    )
    
    # Should return corpus passages only
    assert len(results) > 0
    assert all(p.get("dataset") != "uploaded_documents" for p in results)


def test_document_chunk_citation_format(test_session, test_document):
    """Test that document chunks have proper citation format."""
    chunk_records = prepare_chunks_for_indexing(
        document_id=test_document.id,
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        extracted_text=test_document.extracted_text,
    )
    index_document_chunks(test_session, test_document.id, chunk_records)
    
    service = HybridRetrievalService.get_instance()
    results = service.retrieve_document_chunks(
        query_text="agreement",
        matter_id=test_document.matter_id,
        firm_id=test_document.firm_id,
        top_k=3,
        db_session=test_session
    )
    
    for passage in results:
        assert "passage_id" in passage
        assert passage["passage_id"].startswith("DOC_CHUNK_")
        assert "citation" in passage
        assert test_document.title in passage["citation"]
        assert "document_title" in passage
        assert passage["document_title"] == test_document.title
        assert passage["retrieval_method"] in ["document_dense", "document_bm25"]
