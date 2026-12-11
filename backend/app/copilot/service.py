"""
HALO Case Copilot Backend Service
=================================
Unified conversational & practice-management backend for the Case Workspace Copilot.

Architecture:
1. Shared query triage (triage_message) ensures greetings, acknowledgments,
   meaningless inputs ("h", "?"), off-topic trivia, and adversarial injections
   are handled honestly with zero RAG calls and zero fabricated citations.
2. Practice intents (notes, hearings/agenda, deadlines, cases, case summary,
   legal news, drafting handoffs) read & write real firm-scoped SQLite records
   via TenantRepository.
3. Substantive legal questions route to the HALO RAG & Verification Engine
   (:8005/api/query), preserving exact verification status, external web
   search disclaimers, and fail-closed errors without mock fallbacks.
"""

from datetime import datetime, timedelta, timezone
import os
import re
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, status
from sqlmodel import Session

from app.auth.model import User
from app.calendar.deadline_engine import compute_statutory_deadline, list_deadline_rules
from app.copilot.semantic_router import _DEFAULT_CAPABILITY_REPLY
from app.copilot.triage import TriageResult, triage_with_semantics
from app.drafting.registry import list_templates
from app.news.service import get_indian_legal_news
from app.workspace.model import LegalMatter, MatterNote
from app.workspace.repository import TenantRepository


RAG_SERVICE_URL = os.environ.get("HALO_RAG_URL", "http://127.0.0.1:8005").rstrip("/")

_DATE_ISO_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_DATE_DMY_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")

_RULE_KEYWORDS = [
    (re.compile(r"\bmgt[\-\s]?14\b|\b117\(1\)\b", re.I), "MGT14_FILING_30D"),
    (re.compile(r"\bdir[\-\s]?12\b|\bdirector\s+appoint", re.I), "DIR12_APPT_30D"),
    (re.compile(r"\baoc[\-\s]?4\b|\bfinancial\s+statement", re.I), "AOC4_AGM_30D"),
    (re.compile(r"\bmgt[\-\s]?7\b|\bannual\s+return", re.I), "MGT7_AGM_60D"),
    (re.compile(r"\bnclat\b|\b421\(3\)\b", re.I), "NCLAT_APPEAL_45D"),
    (re.compile(r"\b138\b|\bcheque\b|\bni\s+act", re.I), "NI138_NOTICE_30D"),
]


def _extract_anchor_date(text: str) -> Optional[str]:
    m_iso = _DATE_ISO_RE.search(text)
    if m_iso:
        return m_iso.group(1)
    m_dmy = _DATE_DMY_RE.search(text)
    if m_dmy:
        d, m, y = m_dmy.groups()
        return f"{y}-{int(m):02d}-{int(d):02d}"
    return None


def _match_deadline_rule(text: str) -> Optional[str]:
    for pat, rule_id in _RULE_KEYWORDS:
        if pat.search(text):
            return rule_id
    return None


def _query_rag_engine(query: str, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Queries the dedicated 12,223-passage HALO Legal Research RAG Engine (:8005)."""
    timeout = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                f"{RAG_SERVICE_URL}/api/query",
                json={"query": query, "session_id": session_id or "case_copilot"},
            )
            if resp.status_code == 200:
                return resp.json()
            return {"_error": "HTTP_ERROR", "status_code": resp.status_code}
    except httpx.TimeoutException:
        return {"_error": "TIMEOUT"}
    except Exception:
        return None


class CaseCopilotService:
    """Executes triaged Case Copilot interactions scoped to the authenticated firm."""

    @staticmethod
    def _resolve_matter(
        session: Session,
        repo: TenantRepository,
        matter_id: Optional[str],
    ) -> Optional[LegalMatter]:
        if not matter_id:
            return None
        matter = repo.get_matter(matter_id)
        if matter:
            return matter
        # Enforce strict multi-tenant boundary if ID belongs to another firm
        cross_tenant = session.get(LegalMatter, matter_id)
        if cross_tenant and cross_tenant.firm_id != repo.firm_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Matter not found.",
            )
        return None

    @staticmethod
    def _base_reply(
        *,
        kind: str,
        intent: Optional[str],
        answer: str,
        badge: str,
        confidence: Optional[str] = None,
        is_authoritative: bool = False,
        unverified_external: bool = False,
        citations: Optional[List[str]] = None,
        saved_note: Optional[Dict[str, Any]] = None,
        action_link: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {
            "kind": kind,
            "intent": intent,
            "answer": answer,
            "badge": badge,
            "confidence": confidence,
            "is_authoritative": is_authoritative,
            "unverified_external": unverified_external,
            "citations": citations or [],
            "saved_note": saved_note,
            "action_link": action_link,
        }

    @classmethod
    def process_message(
        cls,
        *,
        session: Session,
        current_user: User,
        message: str,
        matter_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        repo = TenantRepository(session, firm_id=current_user.firm_id)
        matter = cls._resolve_matter(session, repo, matter_id)
        triage: TriageResult = triage_with_semantics(
            message,
            allow_practice=True,
            matter_name=matter.matter_name if matter else None,
        )

        # ── 1. Conversational Greetings & Corpus/Capability Questions ─────────
        if triage.category == "GREETING":
            scope_line = (
                f"Active dossier: **{matter.matter_name}** ({matter.case_number or 'N/A'}) — {matter.forum_detail or matter.forum_type}."
                if matter
                else "Ask about any firm matter or Indian statutory provision."
            )
            return cls._base_reply(
                kind="greeting",
                intent="GREETING",
                badge="HALO Case Copilot",
                answer=(
                    f"Hello! How may I help you today?\n\n"
                    f"I am **HALO Case Copilot**, your practice & legal assistant. {scope_line}\n\n"
                    f"**What I can handle neatly for you:**\n"
                    f"• **Matter Notes:** *\"Add note: Judge directed reply within 2 weeks\"* or *\"Show case notes\"*\n"
                    f"• **Hearings & Agenda:** *\"When is our next hearing?\"* or *\"Show upcoming schedule\"*\n"
                    f"• **Statutory Deadlines:** *\"Check our filing deadlines\"* or *\"Calculate MGT-14 deadline for 2026-11-01\"*\n"
                    f"• **Case Dossier & News:** *\"Summarize this case\"*, *\"List active cases\"*, or *\"Latest Supreme Court news\"*\n"
                    f"• **Verified Legal Questions:** Ask statutory or case-law questions routed to HALO's 12,223-passage RAG engine."
                ),
            )

        if triage.category == "CAPABILITY_INQUIRY":
            cap_reply = (triage.extracted.get("reply") or "").strip() or _DEFAULT_CAPABILITY_REPLY
            return cls._base_reply(
                kind="greeting",
                intent="CAPABILITY_INQUIRY",
                badge="HALO Corpus & Capabilities",
                answer=cap_reply,
            )

        # ── 2. Polite Acknowledgments & Closings ─────────────────────────────
        if triage.category == "ACKNOWLEDGMENT":
            return cls._base_reply(
                kind="acknowledgment",
                intent="ACKNOWLEDGMENT",
                badge="HALO Case Copilot",
                answer="Noted! Let me know whenever you need to record a note, inspect deadlines, or verify a legal question.",
            )

        # ── 3. Out-of-Scope, Unclear ("h"), or Adversarial Rejections ────────
        if triage.category in {
            "REJECTED_ADVERSARIAL",
            "REJECTED_OFF_TOPIC",
            "REJECTED_UNCLEAR",
            "NON_LEGAL_UNRECOGNIZED",
        }:
            if triage.category == "REJECTED_UNCLEAR":
                msg = (
                    f"**Clarification needed — no legal or workspace command recognized.**\n\n"
                    f"Input *\"{message.strip()}\"* is too brief or unclear to act on. "
                    f"I do not guess or run legal retrieval on ambiguous text.\n\n"
                    f"Try *"
                    f"`Show notes`*, *`When is our next hearing?`*, *`Summarize this case`*, or ask a specific legal question "
                    f"(e.g., *\"What are the elements of Section 179 director liability?\"*)."
                )
            elif triage.category == "REJECTED_ADVERSARIAL":
                msg = (
                    "**Request Declined (Security & Policy Guardrail)**\n\n"
                    "Instruction overrides, roleplay bypasses, and out-of-policy requests are blocked by HALO."
                )
            else:
                msg = (
                    "**Out of Scope — Legal & Practice Inquiries Only**\n\n"
                    "HALO Case Copilot only handles Indian legal questions and advocate practice management "
                    "(case notes, hearing schedules, statutory deadlines, drafting handoffs, and court news). "
                    "General non-legal trivia is intentionally not answered."
                )
            return cls._base_reply(
                kind="rejected",
                intent=triage.category,
                badge="Out of Scope · Not Answered",
                answer=msg,
            )

        # ── 4. Practice Management Intents (Real Firm DB Operations) ──────────
        if triage.category == "PRACTICE_INTENT":
            return cls._handle_practice_intent(
                repo=repo,
                current_user=current_user,
                matter=matter,
                message=message,
                triage=triage,
            )

        # ── 5. Substantive Legal / Advocate Query -> Live RAG Engine ─────────
        rag_res = _query_rag_engine(message.strip(), session_id=session_id)
        if not rag_res or rag_res.get("_error") in {"UNREACHABLE", "HTTP_ERROR"}:
            return cls._base_reply(
                kind="service_unavailable",
                intent="LEGAL_QUERY",
                badge="Research Service Offline",
                answer=(
                    "⚠️ **HALO Legal Research Engine (port 8005) is currently unreachable.**\n\n"
                    "In strict compliance with HALO's evidence-first, fail-closed policy, no unverified legal "
                    "answer has been fabricated."
                ),
            )

        if rag_res.get("_error") == "TIMEOUT":
            return cls._base_reply(
                kind="service_unavailable",
                intent="LEGAL_QUERY",
                badge="Research Engine Warming Up / Busy",
                answer=(
                    "⏳ **HALO Legal Research Engine took too long to respond.**\n\n"
                    "The neural retrieval/verification models may still be initializing or running heavy CPU inference. "
                    "Please retry your legal question in a moment."
                ),
            )

        src_type = rag_res.get("source_type", "LOCAL_RAG")
        clean_answer = re.sub(r"\s*\[PAS[-_][A-Za-z0-9_.\-]+\]", "", rag_res.get("answer", "")).strip()

        if src_type == "CONVERSATIONAL_GREETING":
            return cls._base_reply(
                kind="greeting",
                intent="GREETING",
                badge="HALO Case Copilot",
                answer=clean_answer or "Hello! How may I help you today?",
            )

        if src_type in {"REJECTED_NON_LEGAL", "LOCAL_RAG_REFUSAL", "OUT_OF_CORPUS_OFFLINE"}:
            return cls._base_reply(
                kind="fail_closed" if src_type != "REJECTED_NON_LEGAL" else "rejected",
                intent=src_type,
                badge="Fail-Closed Notice" if src_type != "REJECTED_NON_LEGAL" else "Out of Scope",
                answer=clean_answer or "No verified evidence available for this inquiry.",
            )

        passages = rag_res.get("retrieved_passages") or []
        citations: List[str] = []
        for p in passages[:5]:
            title = p.get("heading") or p.get("source") or "Legal Authority"
            sec = p.get("section") or p.get("passage_id") or ""
            label = f"{p.get('source', '')} — {sec}: {title}".strip(" —:") if sec else title
            if label and label not in citations:
                citations.append(label)

        is_google = src_type == "GOOGLE_SEARCH" or bool(rag_res.get("is_google_source"))
        if is_google:
            return cls._base_reply(
                kind="unverified_external",
                intent="LEGAL_QUERY",
                badge="External Web Search (Unverified)",
                confidence="Unverified · Outside Closed Corpus",
                is_authoritative=False,
                unverified_external=True,
                answer=clean_answer,
                citations=citations,
            )

        conf = float(rag_res.get("confidence_score") or 0.0)
        fail_closed = bool(rag_res.get("fail_closed", False))
        is_auth = bool(rag_res.get("is_authoritative", True)) and not fail_closed
        return cls._base_reply(
            kind="verified_rag" if is_auth else "fail_closed",
            intent="LEGAL_QUERY",
            badge="HALO Statutory RAG Engine" if is_auth else "Fail-Closed Review Required",
            confidence=f"{round(conf * 100)}% Verified" if is_auth else "Insufficient Verified Evidence",
            is_authoritative=is_auth,
            answer=clean_answer,
            citations=citations,
        )

    @classmethod
    def _handle_practice_intent(
        cls,
        *,
        repo: TenantRepository,
        current_user: User,
        matter: Optional[LegalMatter],
        message: str,
        triage: TriageResult,
    ) -> Dict[str, Any]:
        intent = triage.intent

        # ── ADD_NOTE ──────────────────────────────────────────────────────────
        if intent == "ADD_NOTE":
            note_content = (triage.extracted.get("note_content") or "").strip()
            if not note_content:
                return cls._base_reply(
                    kind="rejected",
                    intent="ADD_NOTE",
                    badge="Clarification Needed",
                    answer="Please include the text to record after `Add note:` (for example: *\"Add note: Judge directed counter-affidavit within 2 weeks\"*).",
                )

            target_matter = matter
            if not target_matter:
                matters = repo.list_matters(status="ACTIVE")
                target_matter = matters[0] if matters else None

            if not target_matter:
                return cls._base_reply(
                    kind="practice_action",
                    intent="ADD_NOTE",
                    badge="No Active Matter Found",
                    answer="No persisted active matter is selected to attach this note to. Open an active matter dossier first.",
                )

            author = current_user.email.split("@")[0] if current_user.email else "Advocate"
            note = MatterNote(
                firm_id=repo.firm_id,
                matter_id=target_matter.id,
                author_id=current_user.id,
                author_name=author,
                content=note_content,
            )
            saved = repo.add_matter_note(note)
            return cls._base_reply(
                kind="practice_action",
                intent="ADD_NOTE",
                badge="Action: Note Saved",
                answer=(
                    f"✅ **Note Recorded in Case Dossier ({target_matter.case_number or target_matter.matter_name}):**\n\n"
                    f"> *\"{saved.content}\"*\n\n"
                    f"Saved to the firm's SQLite matter ledger by **{saved.author_name}** and visible in the Chamber Notes tab."
                ),
                saved_note={
                    "id": saved.id,
                    "matter_id": saved.matter_id,
                    "author_name": saved.author_name,
                    "content": saved.content,
                    "created_at": saved.created_at.isoformat(),
                },
            )

        # ── LIST_NOTES ────────────────────────────────────────────────────────
        if intent == "LIST_NOTES":
            notes: List[MatterNote] = (
                repo.list_matter_notes(matter.id) if matter else []
            )
            if not matter:
                for m in repo.list_matters()[:5]:
                    notes.extend(repo.list_matter_notes(m.id))

            if not notes:
                scope = matter.matter_name if matter else "your active matters"
                return cls._base_reply(
                    kind="practice_action",
                    intent="LIST_NOTES",
                    badge="Matter Notes",
                    answer=f"No chamber notes or oral orders are recorded yet for **{scope}**.\n\nUse *`Add note: <text>`* to record one.",
                )

            lines = [
                f"📝 **Recorded Case Notes ({len(notes)}):**\n"
            ]
            for n in notes[:10]:
                dt = n.created_at.strftime("%d-%b-%Y %I:%M %p") if isinstance(n.created_at, datetime) else str(n.created_at)
                lines.append(f"• **{n.author_name}** (*{dt}*): {n.content}")

            return cls._base_reply(
                kind="practice_action",
                intent="LIST_NOTES",
                badge="Matter Notes",
                answer="\n".join(lines),
            )

        # ── LIST_CASES ────────────────────────────────────────────────────────
        if intent == "LIST_CASES":
            matters = repo.list_matters()
            if not matters:
                return cls._base_reply(
                    kind="practice_action",
                    intent="LIST_CASES",
                    badge="Active Matters",
                    answer="No legal matters are currently registered in your firm workspace.",
                )
            lines = [f"📂 **Firm Legal Matters ({len(matters)}):**\n"]
            for m in matters[:10]:
                lines.append(f"• **{m.matter_name}** (`{m.case_number or m.id}`) — {m.forum_detail or m.forum_type} · *{m.statutory_act}* [{m.status}]")
            return cls._base_reply(
                kind="practice_action",
                intent="LIST_CASES",
                badge="Active Matters",
                answer="\n".join(lines),
            )

        # ── DEADLINE_CHECK ────────────────────────────────────────────────────
        if intent == "DEADLINE_CHECK":
            matched_rule = _match_deadline_rule(message)
            anchor = _extract_anchor_date(message)
            if matched_rule and anchor:
                computed = compute_statutory_deadline(
                    matched_rule,
                    anchor,
                    matter.matter_name if matter else None,
                )
                adj_line = f"\n• **Holiday / Sunday Rollover:** {computed.adjustment_reason}" if computed.holiday_adjusted else ""
                return cls._base_reply(
                    kind="practice_action",
                    intent="DEADLINE_CHECK",
                    badge="Statutory Deadline Engine",
                    answer=(
                        f"📅 **{computed.title}**\n\n"
                        f"• **Statutory Basis:** {computed.statutory_basis}\n"
                        f"• **Anchor Date:** {computed.anchor_date}\n"
                        f"• **Computed Due Date:** **{computed.due_date}**{adj_line}\n"
                        f"• **Computation:** {computed.explanation}\n\n"
                        f"⚖️ *{computed.disclaimer}*"
                    ),
                )

            events = repo.list_events(matter_id=matter.id) if matter else repo.list_events()
            deadlines = [e for e in events if e.event_type == "FILING_DEADLINE"]
            if deadlines:
                lines = [
                    f"📅 **Scheduled Statutory Deadlines{f' for {matter.matter_name}' if matter else ''}:**\n"
                ]
                for ev in deadlines[:8]:
                    dt_str = ev.starts_at.strftime("%d-%b-%Y %I:%M %p") if isinstance(ev.starts_at, datetime) else str(ev.starts_at)
                    lines.append(f"• **{ev.event_title}** — Due: **{dt_str}** [{ev.status}]")
                    if ev.computation_explanation:
                        lines.append(f"  _{ev.computation_explanation}_")
                lines.append("\n💡 To calculate a fresh statutory date, include a rule & date (e.g., *\"Calculate MGT-14 deadline for 2026-11-01\"*). *Advocate verification required before filing.*")
                return cls._base_reply(
                    kind="practice_action",
                    intent="DEADLINE_CHECK",
                    badge="Matter Deadlines",
                    answer="\n".join(lines),
                )

            rules_summary = ", ".join(r["rule_id"] for r in list_deadline_rules())
            return cls._base_reply(
                kind="practice_action",
                intent="DEADLINE_CHECK",
                badge="Matter Deadlines",
                answer=(
                    f"📅 No filing deadlines are currently recorded in the docket"
                    f"{f' for **{matter.matter_name}**' if matter else ''}.\n\n"
                    f"You can compute one here (e.g., *\"Calculate MGT-14 deadline for 2026-11-01\"*) using available rules: `{rules_summary}`, or open the **Case Docket** tab to schedule one."
                ),
            )

        # ── CASE_AGENDA ───────────────────────────────────────────────────────
        if intent == "CASE_AGENDA":
            period = triage.extracted.get("period", "all")
            now = datetime.now(timezone.utc)
            today_start = datetime(now.year, now.month, now.day, 0, 0, 0, tzinfo=timezone.utc)
            from_dt = None
            to_dt = None
            heading = "Upcoming Hearings & Schedule"
            if period == "tomorrow":
                from_dt = today_start + timedelta(days=1)
                to_dt = today_start + timedelta(days=2) - timedelta(seconds=1)
                heading = "Tomorrow's Court Schedule"
            elif period == "week":
                from_dt = today_start
                to_dt = today_start + timedelta(days=7)
                heading = "Next 7 Days Schedule"

            events = repo.list_events(
                from_date=from_dt,
                to_date=to_dt,
                matter_id=matter.id if matter else None,
            )
            if not events:
                return cls._base_reply(
                    kind="practice_action",
                    intent="CASE_AGENDA",
                    badge="Hearing Docket",
                    answer=f"📅 No scheduled hearings or events found for **{heading}**" + (f" in *{matter.matter_name}*." if matter else "."),
                )

            lines = [f"🗓️ **{heading} ({len(events)}):**\n"]
            for ev in events[:10]:
                dt_str = ev.starts_at.strftime("%d-%b-%Y %I:%M %p") if isinstance(ev.starts_at, datetime) else str(ev.starts_at)
                lines.append(f"• **{ev.event_title}** ({ev.event_type}) — **{dt_str}** [{ev.status}]")
                if ev.notes:
                    lines.append(f"  _{ev.notes}_")
            return cls._base_reply(
                kind="practice_action",
                intent="CASE_AGENDA",
                badge="Hearing Docket",
                answer="\n".join(lines),
            )

        # ── CASE_SUMMARY ──────────────────────────────────────────────────────
        if intent == "CASE_SUMMARY":
            if not matter:
                matters = repo.list_matters()
                return cls._base_reply(
                    kind="practice_action",
                    intent="CASE_SUMMARY",
                    badge="Matter Summary",
                    answer=f"Open a specific matter workspace to summarize it. Your firm currently has **{len(matters)}** registered matter(s).",
                )
            client = repo.get_client(matter.client_id) if matter.client_id else None
            events = repo.list_events(matter_id=matter.id)
            notes = repo.list_matter_notes(matter.id)
            docs = repo.list_matter_documents(matter.id)
            return cls._base_reply(
                kind="practice_action",
                intent="CASE_SUMMARY",
                badge="Case Dossier Summary",
                answer=(
                    f"⚖️ **Case Dossier: {matter.matter_name}**\n\n"
                    f"• **Case Number:** {matter.case_number or 'Not Assigned'}\n"
                    f"• **Forum / Court:** {matter.forum_detail or matter.forum_type}\n"
                    f"• **Governing Statute:** {matter.statutory_act}\n"
                    f"• **Client:** {client.client_name if client else 'Direct Matter'}\n"
                    f"• **Opposing Parties:** {matter.opposing_parties or 'Not specified'}\n"
                    f"• **Lead Advocate:** {matter.lead_advocate_name or 'Assigned Counsel'}\n"
                    f"• **Docket Counts:** {len(events)} scheduled event(s), {len(notes)} recorded note(s), {len(docs)} uploaded document(s) [Status: **{matter.status}**]."
                ),
            )

        # ── LEGAL_NEWS ────────────────────────────────────────────────────────
        if intent == "LEGAL_NEWS":
            topic = (triage.extracted.get("topic") or "").strip()
            articles = get_indian_legal_news(query=topic, limit=4)
            if not articles:
                return cls._base_reply(
                    kind="practice_action",
                    intent="LEGAL_NEWS",
                    badge="Legal News Feed",
                    answer="📰 Unable to retrieve live legal news headlines right now. Check the Dashboard Live News widget.",
                )
            lines = [f"📰 **Latest Indian Legal & Court News{f' ({topic})' if topic else ''}:**\n"]
            for a in articles:
                src = a.get("source") or "Legal Desk"
                url = a.get("url") or ""
                lines.append(f"• **{a.get('title', 'Update')}** (*{src}*) — {url}")
            return cls._base_reply(
                kind="practice_action",
                intent="LEGAL_NEWS",
                badge="Live Legal News",
                answer="\n".join(lines),
            )

        # ── DRAFTING_HANDOFF ──────────────────────────────────────────────────
        templates = list_templates()
        lower_msg = message.lower()
        best = None
        for t in templates:
            t_words = [w for w in re.split(r"[\s_\-/]+", f"{t['id']} {t['title']} {t['category']}".lower()) if len(w) > 3]
            if any(w in lower_msg for w in t_words):
                best = t
                break

        target_url = f"/drafts?template={best['id']}" if best else "/drafts"
        tmpl_list = ", ".join(t["title"] for t in templates[:5])
        matter_info = (
            f"\n• **Active Matter:** {matter.matter_name} (`{matter.case_number or matter.id}`)"
            f"\n• **Court / Forum:** {matter.forum_detail or matter.forum_type}"
            f"\n• **Opposing Parties:** {matter.opposing_parties or 'N/A'}"
            if matter
            else ""
        )
        matched_line = f"\n• **Recommended Template:** **{best['title']}** (`{best['id']}`)" if best else f"\n• **Available Templates:** {tmpl_list}"
        return cls._base_reply(
            kind="practice_action",
            intent="DRAFTING_HANDOFF",
            badge="Drafting Studio Handoff",
            action_link=target_url,
            answer=(
                f"📄 **Legal Drafting Studio Ready:**{matter_info}{matched_line}\n\n"
                f"[Open Drafting Studio]({target_url}) to populate structured inputs and generate sealed EN / HI / Bilingual DOCX & PDF exports."
            ),
        )
