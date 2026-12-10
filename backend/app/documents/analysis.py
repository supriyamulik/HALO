"""
Document Analysis Service – Phase 4
======================================
Four capabilities built on existing RAG / Groq infrastructure:

1. answer_document_question  – QA grounded in retrieved chunks
2. summarize_document        – summary cached in MatterDocument.summary
3. extract_legal_information – structured JSON extraction
4. identify_deadlines        – deadline / obligation list

All calls are isolated by matter_id + firm_id.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from app.generation.service import GenerationServiceError, call_groq
from app.retrieval.service import retrieve_passages
from app.workspace.model import MatterDocument

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_SYS_LEGAL = (
    "You are an expert Indian legal analyst. "
    "Base your answer strictly on the evidence passages supplied. "
    "Never invent facts, parties, dates or clauses absent from the evidence. "
    "If the evidence is insufficient, say so explicitly."
)


def _fmt_passages(passages: List[Dict[str, Any]]) -> str:
    """Format retrieved passages into a numbered evidence block."""
    if not passages:
        return "[No evidence passages retrieved]"
    lines: List[str] = []
    for i, p in enumerate(passages, 1):
        src = p.get("document_title") or p.get("citation") or p.get("source") or "Unknown"
        lines.append(f"[PASSAGE {i}] Source: {src}")
        lines.append(p.get("text", "").strip())
        lines.append("")
    return "\n".join(lines)


def _retrieve(query: str, matter_id: str, firm_id: str, top_k: int = 6) -> List[Dict[str, Any]]:
    return retrieve_passages(
        query_text=query,
        top_k=top_k,
        matter_id=matter_id,
        firm_id=firm_id,
        include_documents=True,
    )


def _doc_passages_only(query: str, matter_id: str, firm_id: str, top_k: int = 8) -> List[Dict[str, Any]]:
    return [p for p in _retrieve(query, matter_id, firm_id, top_k=top_k)
            if p.get("dataset") == "uploaded_documents"]


# ---------------------------------------------------------------------------
# 1. Document Question Answering
# ---------------------------------------------------------------------------

def answer_document_question(
    question: str,
    matter_id: str,
    firm_id: str,
    top_k: int = 6,
) -> Dict[str, Any]:
    """
    Answer a question using retrieved document chunks (and corpus when relevant).

    Returns:
      {
        "answer": str,
        "citations": [{"source": str, "chunk_index": int|None}],
        "evidence_count": int,
        "insufficient": bool,
      }
    """
    passages = _retrieve(question, matter_id, firm_id, top_k=top_k)
    evidence_block = _fmt_passages(passages)

    user_prompt = (
        f"EVIDENCE:\n{evidence_block}\n\n"
        f"QUESTION: {question}\n\n"
        "Answer concisely. For every factual claim cite the source inline as "
        "[Source: <document name>]. If the evidence does not cover part of the "
        "question, say so explicitly."
    )

    try:
        answer = call_groq(_SYS_LEGAL, user_prompt, max_tokens=1000)
        insufficient = any(
            kw in answer.lower()
            for kw in ("insufficient", "not found in", "not mentioned",
                       "no evidence", "cannot determine", "not available")
        )
    except GenerationServiceError as e:
        logger.warning("document QA failed: %s", e)
        answer = (
            "Unable to generate an answer right now. "
            "Please verify your Groq API key or try again."
        )
        insufficient = True

    citations = [
        {
            "source": p.get("document_title") or p.get("citation") or p.get("source") or "Unknown",
            "chunk_index": p.get("chunk_index"),
        }
        for p in passages
        if p.get("dataset") == "uploaded_documents"
    ]

    return {
        "answer": answer,
        "citations": citations,
        "evidence_count": len(passages),
        "insufficient": insufficient,
    }


# ---------------------------------------------------------------------------
# 2. Document Summarization
# ---------------------------------------------------------------------------

def summarize_document(
    document_id: str,
    firm_id: str,
    session: Session,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Generate and persist a summary for a MatterDocument.

    Skips LLM call if summary already exists and force=False.
    Writes the result back to MatterDocument.summary on success.

    Returns:
      {"summary": str, "generated": bool, "document_id": str, "title": str}
    """
    doc = session.exec(
        select(MatterDocument).where(
            MatterDocument.id == document_id,
            MatterDocument.firm_id == firm_id,
        )
    ).first()

    if not doc:
        raise ValueError(f"Document '{document_id}' not found for firm '{firm_id}'")

    if doc.summary and not force:
        return {"summary": doc.summary, "generated": False,
                "document_id": doc.id, "title": doc.title}

    if not doc.extracted_text or len(doc.extracted_text.strip()) < 100:
        return {
            "summary": "Document text is too short or unavailable for summarization.",
            "generated": False,
            "document_id": doc.id,
            "title": doc.title,
        }

    snippet = doc.extracted_text[:5000]
    sys_prompt = (
        "You are a legal document analyst. Produce a structured summary with these "
        "sections: **Overview** (2–3 sentences), **Key Parties**, **Main Provisions**, "
        "**Important Dates**, **Obligations & Rights**. Be concise and factual."
    )
    user_prompt = f"Document title: {doc.title}\n\nDocument text:\n{snippet}\n\nSummarize."

    try:
        summary = call_groq(sys_prompt, user_prompt, max_tokens=800)
        generated = True
    except GenerationServiceError as e:
        logger.warning("summarization failed for %s: %s", document_id, e)
        summary = "Summary generation is unavailable. Check your Groq API key."
        generated = False

    if generated:
        doc.summary = summary
        session.add(doc)
        session.commit()

    return {"summary": summary, "generated": generated,
            "document_id": doc.id, "title": doc.title}


# ---------------------------------------------------------------------------
# 3. Legal Information Extraction
# ---------------------------------------------------------------------------

_EXTRACTION_SCHEMA = """\
Return ONLY a JSON object with exactly these keys (null for absent fields):
{
  "parties": ["<name>"],
  "effective_date": "<ISO date or description or null>",
  "expiry_date": "<ISO date or description or null>",
  "contract_duration": "<e.g. 2 years or null>",
  "governing_law": "<jurisdiction or null>",
  "payment_terms": "<description or null>",
  "termination_conditions": ["<clause summary>"],
  "key_obligations": {"<party>": ["<obligation>"]},
  "important_clauses": ["<clause name or summary>"],
  "deadlines": [{"description": "<text>", "date": "<date or null>", "inferred": false}]
}
Include ONLY information explicitly present in the evidence. Never invent values."""


def extract_legal_information(
    matter_id: str,
    firm_id: str,
    document_id: Optional[str] = None,
    session: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Extract structured legal information from document text or chunks.

    If document_id + session are provided, reads that document's extracted_text
    directly (up to 5000 chars). Otherwise retrieves top document chunks.
    """
    if document_id and session:
        doc = session.exec(
            select(MatterDocument).where(
                MatterDocument.id == document_id,
                MatterDocument.firm_id == firm_id,
            )
        ).first()
        if not doc or not doc.extracted_text:
            return {"error": "Document not found or has no extracted text"}
        evidence_block = f"[Document: {doc.title}]\n{doc.extracted_text[:5000]}"
    else:
        passages = _doc_passages_only(
            "parties dates obligations payment terms clauses duration",
            matter_id, firm_id, top_k=8,
        )
        if not passages:
            return {"error": "No document chunks found for this matter"}
        evidence_block = _fmt_passages(passages)

    user_prompt = f"EVIDENCE:\n{evidence_block}\n\n{_EXTRACTION_SCHEMA}"

    try:
        raw = call_groq(_SYS_LEGAL, user_prompt, max_tokens=1200)
        raw = raw.strip()
        # Strip markdown fences
        if raw.startswith("```"):
            inner = raw.split("```")
            raw = inner[1] if len(inner) > 1 else inner[0]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw)
    except GenerationServiceError as e:
        logger.warning("extraction LLM call failed: %s", e)
        return {"error": f"Generation unavailable: {e}"}
    except json.JSONDecodeError:
        logger.warning("extraction JSON parse failed")
        return {"raw_extraction": raw, "parse_error": True}


# ---------------------------------------------------------------------------
# 4. Deadline and Obligation Identification
# ---------------------------------------------------------------------------

def identify_deadlines(matter_id: str, firm_id: str) -> Dict[str, Any]:
    """
    Identify deadlines and obligations from document chunks.

    Returns:
      {
        "deadlines": [{"description", "date", "type": "explicit"|"inferred"}],
        "obligations": [{"party", "obligation", "deadline"}],
        "source_passages": int,
        "message": str (only when no chunks found),
      }
    """
    passages = _doc_passages_only(
        "deadline obligation due date must shall payment notice period termination",
        matter_id, firm_id, top_k=8,
    )
    if not passages:
        return {
            "deadlines": [], "obligations": [], "source_passages": 0,
            "message": "No document chunks found for this matter.",
        }

    evidence_block = _fmt_passages(passages)
    user_prompt = (
        f"EVIDENCE:\n{evidence_block}\n\n"
        "Identify all deadlines and obligations. Return ONLY JSON:\n"
        "{\n"
        '  "deadlines": [\n'
        '    {"description": "<text>", "date": "<date or null>", '
        '"type": "explicit or inferred"}\n'
        "  ],\n"
        '  "obligations": [\n'
        '    {"party": "<name>", "obligation": "<text>", "deadline": "<date or null>"}\n'
        "  ]\n"
        "}\n"
        "Mark type 'explicit' only when a specific date/period is stated. "
        "Use 'inferred' for relative or implied deadlines. "
        "Only include items present in the evidence."
    )

    try:
        raw = call_groq(_SYS_LEGAL, user_prompt, max_tokens=1000)
        raw = raw.strip()
        if raw.startswith("```"):
            inner = raw.split("```")
            raw = inner[1] if len(inner) > 1 else inner[0]
            if raw.startswith("json"):
                raw = raw[4:]
        result = json.loads(raw)
        result["source_passages"] = len(passages)
    except GenerationServiceError as e:
        logger.warning("deadline identification failed: %s", e)
        result = {
            "deadlines": [], "obligations": [],
            "source_passages": len(passages),
            "error": f"Generation unavailable: {e}",
        }
    except json.JSONDecodeError:
        result = {"raw": raw, "parse_error": True, "source_passages": len(passages)}

    return result
