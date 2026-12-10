"""
Phase 4 Tests – Document Analysis
===================================
Tests for document QA, summarisation, legal extraction, deadline identification
and citation format. All Groq calls are mocked; no network traffic.
"""
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

from app.workspace.model import DocumentChunk, LegalMatter, MatterDocument, generate_uuid, now_utc


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def mem_engine():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def db(mem_engine):
    with Session(mem_engine) as s:
        yield s


@pytest.fixture
def matter(db):
    m = LegalMatter(
        id=generate_uuid(), firm_id="firm_test",
        matter_name="Test Matter", forum_type="NCLT",
        status="ACTIVE", created_at=now_utc(), updated_at=now_utc(),
    )
    db.add(m); db.commit(); db.refresh(m)
    return m


@pytest.fixture
def doc_with_text(db, matter):
    d = MatterDocument(
        id=generate_uuid(), firm_id=matter.firm_id, matter_id=matter.id,
        title="Service Agreement", file_key="f/m/x.pdf", file_type="pdf",
        file_size=1000,
        extracted_text=(
            "This Service Agreement is made between Alpha Corp and Beta Ltd. "
            "Alpha Corp shall pay Beta Ltd ₹5,00,000 within 30 days of invoice. "
            "The agreement is governed by the laws of Maharashtra. "
            "Either party may terminate with 90 days notice. "
            "The agreement commences on 01-Jan-2026 and expires on 31-Dec-2026."
        ),
        upload_status="READY", created_at=now_utc(),
    )
    db.add(d); db.commit(); db.refresh(d)
    return d


@pytest.fixture
def chunk(db, doc_with_text):
    c = DocumentChunk(
        id=generate_uuid(),
        document_id=doc_with_text.id,
        matter_id=doc_with_text.matter_id,
        firm_id=doc_with_text.firm_id,
        chunk_index=0,
        chunk_text=doc_with_text.extracted_text,
        created_at=now_utc(),
    )
    db.add(c); db.commit(); db.refresh(c)
    return c


# ── analysis helpers ──────────────────────────────────────────────────────────

MOCK_QA_ANSWER = (
    "Alpha Corp must pay ₹5,00,000 within 30 days "
    "[Source: Service Agreement]."
)
MOCK_SUMMARY = (
    "**Overview**: Agreement between Alpha Corp and Beta Ltd.\n"
    "**Key Parties**: Alpha Corp, Beta Ltd.\n"
    "**Important Dates**: 01-Jan-2026 to 31-Dec-2026."
)
MOCK_EXTRACTION = """{
  "parties": ["Alpha Corp", "Beta Ltd"],
  "effective_date": "01-Jan-2026",
  "expiry_date": "31-Dec-2026",
  "contract_duration": "1 year",
  "governing_law": "Maharashtra",
  "payment_terms": "30 days from invoice",
  "termination_conditions": ["90 days notice"],
  "key_obligations": {"Alpha Corp": ["pay within 30 days"]},
  "important_clauses": ["payment clause", "termination clause"],
  "deadlines": [{"description": "Payment due", "date": null, "inferred": false}]
}"""
MOCK_DEADLINES = """{
  "deadlines": [
    {"description": "Payment due within 30 days of invoice", "date": null, "type": "explicit"},
    {"description": "Agreement expiry", "date": "31-Dec-2026", "type": "explicit"}
  ],
  "obligations": [
    {"party": "Alpha Corp", "obligation": "Pay ₹5,00,000", "deadline": "30 days from invoice"}
  ]
}"""


# ── 1. Document QA ─────────────────────────────────────────────────────────────

class TestDocumentQA:
    def test_answer_returned_with_citation(self, db, matter, doc_with_text, chunk):
        """QA should return an answer and at least one document citation."""
        from app.documents.analysis import answer_document_question

        with patch("app.documents.analysis.retrieve_passages") as mock_ret, \
             patch("app.documents.analysis.call_groq", return_value=MOCK_QA_ANSWER):
            mock_ret.return_value = [{
                "passage_id": f"DOC_CHUNK_{chunk.id[:12]}",
                "text": chunk.chunk_text,
                "relevance_score": 0.9,
                "dataset": "uploaded_documents",
                "document_title": doc_with_text.title,
                "chunk_index": 0,
                "citation": doc_with_text.title,
                "source": doc_with_text.title,
            }]

            result = answer_document_question(
                question="What are the payment terms?",
                matter_id=matter.id,
                firm_id=matter.firm_id,
            )

        assert result["answer"] == MOCK_QA_ANSWER
        assert result["evidence_count"] == 1
        assert len(result["citations"]) == 1
        assert result["citations"][0]["source"] == doc_with_text.title
        assert result["citations"][0]["chunk_index"] == 0

    def test_insufficient_flag_set(self, db, matter):
        """insufficient flag should be True when answer text signals no evidence."""
        from app.documents.analysis import answer_document_question

        with patch("app.documents.analysis.retrieve_passages", return_value=[]), \
             patch("app.documents.analysis.call_groq",
                   return_value="The evidence is insufficient to answer this question."):
            result = answer_document_question("What is the arbitration clause?",
                                              matter.id, matter.firm_id)

        assert result["insufficient"] is True

    def test_groq_failure_returns_safe_message(self, db, matter):
        """When Groq is unavailable the function must not raise."""
        from app.documents.analysis import answer_document_question
        from app.generation.service import GenerationServiceError

        with patch("app.documents.analysis.retrieve_passages", return_value=[]), \
             patch("app.documents.analysis.call_groq",
                   side_effect=GenerationServiceError("no key")):
            result = answer_document_question("Any question", matter.id, matter.firm_id)

        assert result["insufficient"] is True
        assert "unable" in result["answer"].lower() or "unavailable" in result["answer"].lower()

    def test_citation_format_includes_chunk_index(self, db, matter, doc_with_text, chunk):
        """Citations must include source name and chunk_index."""
        from app.documents.analysis import answer_document_question

        with patch("app.documents.analysis.retrieve_passages") as mock_ret, \
             patch("app.documents.analysis.call_groq", return_value="Some answer."):
            mock_ret.return_value = [{
                "passage_id": "DOC_CHUNK_abc",
                "text": "text",
                "dataset": "uploaded_documents",
                "document_title": "Service Agreement",
                "chunk_index": 2,
                "citation": "Service Agreement",
                "source": "Service Agreement",
                "relevance_score": 0.8,
            }]
            result = answer_document_question("Q", matter.id, matter.firm_id)

        assert result["citations"][0]["chunk_index"] == 2
        assert "Service Agreement" in result["citations"][0]["source"]


# ── 2. Summarization ───────────────────────────────────────────────────────────

class TestSummarization:
    def test_generates_and_persists_summary(self, db, doc_with_text):
        """Summary should be written back to the document record."""
        from app.documents.analysis import summarize_document

        with patch("app.documents.analysis.call_groq", return_value=MOCK_SUMMARY):
            result = summarize_document(doc_with_text.id, doc_with_text.firm_id, db)

        assert result["generated"] is True
        assert result["summary"] == MOCK_SUMMARY
        # Verify persisted
        db.refresh(doc_with_text)
        assert doc_with_text.summary == MOCK_SUMMARY

    def test_returns_cached_summary_without_groq_call(self, db, doc_with_text):
        """If summary already exists and force=False, Groq must NOT be called."""
        doc_with_text.summary = "Existing summary"
        db.add(doc_with_text); db.commit()

        from app.documents.analysis import summarize_document

        with patch("app.documents.analysis.call_groq") as mock_groq:
            result = summarize_document(doc_with_text.id, doc_with_text.firm_id, db)

        mock_groq.assert_not_called()
        assert result["generated"] is False
        assert result["summary"] == "Existing summary"

    def test_force_flag_regenerates(self, db, doc_with_text):
        """force=True should regenerate even when a summary exists."""
        doc_with_text.summary = "Old summary"
        db.add(doc_with_text); db.commit()

        from app.documents.analysis import summarize_document

        with patch("app.documents.analysis.call_groq", return_value="New summary"):
            result = summarize_document(doc_with_text.id, doc_with_text.firm_id, db, force=True)

        assert result["generated"] is True
        assert result["summary"] == "New summary"

    def test_missing_document_raises_value_error(self, db):
        from app.documents.analysis import summarize_document
        with pytest.raises(ValueError, match="not found"):
            summarize_document("nonexistent", "firm_test", db)

    def test_short_text_skips_generation(self, db, matter):
        """Documents with < 100 chars of text should not call Groq."""
        d = MatterDocument(
            id=generate_uuid(), firm_id=matter.firm_id, matter_id=matter.id,
            title="Tiny", file_key="t.pdf", file_type="pdf",
            file_size=10, extracted_text="Short.", upload_status="READY",
            created_at=now_utc(),
        )
        db.add(d); db.commit()

        from app.documents.analysis import summarize_document
        with patch("app.documents.analysis.call_groq") as mock_groq:
            result = summarize_document(d.id, matter.firm_id, db)
        mock_groq.assert_not_called()
        assert result["generated"] is False


# ── 3. Legal Extraction ────────────────────────────────────────────────────────

class TestLegalExtraction:
    def test_extracts_parties_and_dates(self, db, matter, doc_with_text):
        """Extraction should return parties, dates and payment terms as parsed JSON."""
        from app.documents.analysis import extract_legal_information

        with patch("app.documents.analysis.call_groq", return_value=MOCK_EXTRACTION):
            result = extract_legal_information(
                matter_id=matter.id,
                firm_id=matter.firm_id,
                document_id=doc_with_text.id,
                session=db,
            )

        assert "Alpha Corp" in result.get("parties", [])
        assert "Beta Ltd" in result.get("parties", [])
        assert result.get("effective_date") == "01-Jan-2026"
        assert result.get("payment_terms") == "30 days from invoice"

    def test_handles_json_in_markdown_fence(self, db, matter, doc_with_text):
        """LLM sometimes wraps JSON in ```json ... ``` – must still parse."""
        from app.documents.analysis import extract_legal_information

        fenced = f"```json\n{MOCK_EXTRACTION}\n```"
        with patch("app.documents.analysis.call_groq", return_value=fenced):
            result = extract_legal_information(matter.id, matter.firm_id,
                                               doc_with_text.id, db)
        assert "parties" in result

    def test_missing_document_returns_error_dict(self, db, matter):
        from app.documents.analysis import extract_legal_information
        result = extract_legal_information(matter.id, matter.firm_id,
                                           "nonexistent", db)
        assert "error" in result

    def test_no_chunks_returns_error(self, db, matter):
        """When no document chunks exist the function should return an error dict."""
        from app.documents.analysis import extract_legal_information
        with patch("app.documents.analysis.retrieve_passages", return_value=[]):
            result = extract_legal_information(matter.id, matter.firm_id)
        assert "error" in result


# ── 4. Deadline Identification ─────────────────────────────────────────────────

class TestDeadlineIdentification:
    def test_returns_explicit_deadlines(self, db, matter, chunk):
        from app.documents.analysis import identify_deadlines

        with patch("app.documents.analysis.retrieve_passages") as mock_ret, \
             patch("app.documents.analysis.call_groq", return_value=MOCK_DEADLINES):
            mock_ret.return_value = [{
                "passage_id": "DOC_CHUNK_x",
                "text": chunk.chunk_text,
                "dataset": "uploaded_documents",
                "document_title": "Service Agreement",
                "source": "Service Agreement",
                "chunk_index": 0,
                "citation": "Service Agreement",
                "relevance_score": 0.8,
            }]
            result = identify_deadlines(matter.id, matter.firm_id)

        assert result["source_passages"] == 1
        assert len(result["deadlines"]) == 2
        assert result["deadlines"][0]["type"] == "explicit"
        assert len(result["obligations"]) == 1
        assert result["obligations"][0]["party"] == "Alpha Corp"

    def test_no_chunks_returns_empty(self, db, matter):
        from app.documents.analysis import identify_deadlines
        with patch("app.documents.analysis.retrieve_passages", return_value=[]):
            result = identify_deadlines(matter.id, matter.firm_id)
        assert result["deadlines"] == []
        assert result["obligations"] == []
        assert "message" in result

    def test_explicit_vs_inferred_distinction(self, db, matter, chunk):
        """Deadlines must carry type=explicit or type=inferred."""
        from app.documents.analysis import identify_deadlines

        mixed = """{
          "deadlines": [
            {"description": "Payment within 30 days", "date": null, "type": "explicit"},
            {"description": "Renewal assumed after expiry", "date": null, "type": "inferred"}
          ],
          "obligations": []
        }"""
        with patch("app.documents.analysis.retrieve_passages") as mock_ret, \
             patch("app.documents.analysis.call_groq", return_value=mixed):
            mock_ret.return_value = [{
                "passage_id": "X", "text": "t", "dataset": "uploaded_documents",
                "document_title": "D", "source": "D", "chunk_index": 0,
                "citation": "D", "relevance_score": 0.5,
            }]
            result = identify_deadlines(matter.id, matter.firm_id)

        types = {d["type"] for d in result["deadlines"]}
        assert "explicit" in types
        assert "inferred" in types


# ── 5. Firm / matter isolation ─────────────────────────────────────────────────

class TestIsolation:
    def test_summarize_wrong_firm_raises(self, db, doc_with_text):
        """summarize_document must reject documents belonging to another firm."""
        from app.documents.analysis import summarize_document
        with pytest.raises(ValueError):
            summarize_document(doc_with_text.id, "other_firm", db)

    def test_extract_wrong_firm_returns_error(self, db, matter, doc_with_text):
        from app.documents.analysis import extract_legal_information
        result = extract_legal_information(matter.id, "other_firm",
                                           doc_with_text.id, db)
        assert "error" in result


# ── 6. API endpoint smoke tests ────────────────────────────────────────────────

@pytest.fixture
def test_app():
    """
    TestClient using the real halo.db session.
    API 404 smoke tests only need routing to work – no seeded data required.
    """
    from app.api.main import app
    client = TestClient(app)
    yield client


class TestAPIEndpoints:
    def test_qa_missing_matter_404(self, test_app):
        resp = test_app.post(
            "/api/v1/matters/__nonexistent__/documents/qa?firm_id=firm_default",
            json={"question": "test"},
        )
        assert resp.status_code == 404

    def test_summarize_missing_doc_404(self, test_app):
        resp = test_app.post(
            "/api/v1/documents/__nonexistent__/summarize?firm_id=firm_default"
        )
        assert resp.status_code == 404

    def test_extract_missing_matter_404(self, test_app):
        resp = test_app.get(
            "/api/v1/matters/__nonexistent__/documents/extract?firm_id=firm_default"
        )
        assert resp.status_code == 404

    def test_deadlines_missing_matter_404(self, test_app):
        resp = test_app.get(
            "/api/v1/matters/__nonexistent__/documents/deadlines?firm_id=firm_default"
        )
        assert resp.status_code == 404

    def test_qa_returns_valid_schema_structure(self):
        """QA function returns expected keys regardless of Groq output."""
        from app.documents.analysis import answer_document_question

        with patch("app.documents.analysis.retrieve_passages", return_value=[]), \
             patch("app.documents.analysis.call_groq",
                   return_value="No evidence found in the documents."):
            result = answer_document_question("What are the payment terms?",
                                              "any_matter", "firm_default")

        assert "answer" in result
        assert "citations" in result
        assert "evidence_count" in result
        assert "insufficient" in result
        assert isinstance(result["citations"], list)
        assert isinstance(result["insufficient"], bool)
