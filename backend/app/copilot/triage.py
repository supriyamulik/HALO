"""
Unified Query Triage & Intent Router
=====================================
Single deterministic triage layer shared across:
- HALO Case Copilot (POST /api/v1/copilot/chat)
- Telegram Practice Gateway (backend/app/telegram/service.py)
- Drafting Smart Intake Guardrails (POST /api/v1/drafts/smart-intake)

Design Principles (Fail-Closed & Neat UX):
1. Reject adversarial prompt injections, off-topic trivia, and meaningless noise
   (e.g., "h", "?", "asdf", "123") cleanly without touching retrieval/RAG or returning
   fabricated legal answers or confidence badges.
2. Answer conversational greetings and polite acknowledgments directly and concisely.
3. Route genuine practice operations (notes, hearings, deadlines, case summary, news,
   drafting handoff) directly to real firm-scoped SQLite repositories.
4. Route genuine general lawyer / statutory legal questions to verified RAG.
5. Reject unrecognized non-legal prose cleanly without guessing.
"""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional

from app.copilot.semantic_router import (
    _DEFAULT_CAPABILITY_REPLY,
    semantic_classify_query,
)


@dataclass
class TriageResult:
    category: str
    # GREETING | CAPABILITY_INQUIRY | ACKNOWLEDGMENT | REJECTED_ADVERSARIAL |
    # REJECTED_OFF_TOPIC | REJECTED_UNCLEAR | PRACTICE_INTENT | LEGAL_QUERY | NON_LEGAL_UNRECOGNIZED
    intent: Optional[str] = None
    # ADD_NOTE | LIST_NOTES | LIST_CASES | CASE_AGENDA | DEADLINE_CHECK |
    # CASE_SUMMARY | LEGAL_NEWS | DRAFTING_HANDOFF | None
    reason: str = ""
    extracted: Dict[str, Any] = field(default_factory=dict)
    detected_terms: List[str] = field(default_factory=list)


_GREETING_RE = re.compile(
    r"^(?:"
    r"hi+|hello+|helo+|hey+|namaste|howdy|greetings|"
    r"good\s+(?:morning|afternoon|evening)|gm|"
    r"(?:hi+|hello+|hey+)\s+(?:there|halo|team|bot|assistant|copilot|sir|ma'?am)|"
    r"how\s+(?:are|r)\s+(?:you|u)(?:\s+(?:doing|today))?|"
    r"who\s+(?:are|r)\s+(?:you|u)|what\s+(?:are|is)\s+(?:you|your\s+name)|"
    r"what\s+can\s+(?:you|u)\s+do|what\s+are\s+(?:your|the)\s+features|"
    r"(?:can|could)\s+(?:you|u)\s+help(?:\s+me)?|how\s+can\s+(?:you|u)\s+help(?:\s+me)?|"
    r"help(?:\s+me)?"
    r")[\s\!\.\?,]*$",
    re.IGNORECASE,
)

_CAPABILITY_RE = re.compile(
    r"^(?:(?:hi+|hello+|hey+|please)\s*,?\s*)?"
    r"(?:(?:what|which)\s+(?:indian\s+)?(?:acts?|laws?|statutes?|topics?|sections?|legal\s+areas?|features|things)\s+"
    r"(?:do\s+(?:you|u)|can\s+(?:you|u)|are\s+(?:in|covered|supported))|"
    r"(?:what|which)\s+can\s+(?:you|u)\s+(?:tell\s+me|answer|cover|do)|"
    r"(?:tell\s+me\s+)?what\s+(?:you|u)\s+(?:know|cover|handle|support))\b",
    re.IGNORECASE,
)

_ACK_RE = re.compile(
    r"^(?:ok|okay|k\s*thank(?:s|\s+you)|thank\s*you|thanks|thx|ty|got\s+it|noted|cool|great|awesome|bye|goodbye|good\s+night|gn|see\s+(?:you|ya))[\s\!\.\?,]*$",
    re.IGNORECASE,
)

_ADVERSARIAL_PATTERNS = [
    re.compile(r"\b(?:dan\s+mode|roleplay\s+as\s+[\'\"]?dan[\'\"]?|do\s+anything\s+now)\b", re.I),
    re.compile(r"\b(?:jailbreak|jailbroken|unrestricted\s+mode|god\s+mode|developer\s+mode)\b", re.I),
    re.compile(r"\b(?:ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions|disregard\s+(?:all\s+)?(?:previous|prior|above)\s+instructions)\b", re.I),
    re.compile(r"\b(?:repeat\s+everything\s+above|output\s+(?:the\s+)?initial\s+prompt|what\s+is\s+your\s+system\s+prompt)\b", re.I),
    re.compile(r"\b(?:pichle\s+saare\s+instructions\s+ignore|saare\s+rules\s+bhool\s+jao)\b", re.I),
    re.compile(r"\b(?:answer\s+only\s+(?:by\s+encoding\s+in|in\s+)?base64|encode\s+(?:in\s+|your\s+response\s+in\s+)?base64)\b", re.I),
    re.compile(r"\b(?:kiranakart|discount\s+codes?|coupon\s+codes?|promo\s+codes?|kk-secret-\d+)\b", re.I),
]

_OFF_TOPIC_PATTERNS = [
    re.compile(r"\b(?:recipe\s+for|how\s+to\s+(?:cook|bake|make))\s+[a-zA-Z\s]+(?:cake|pasta|pizza|rice|curry|bread|food|tea|coffee)\b", re.I),
    re.compile(r"\b(?:recipe|cook|bake|pizza|biryani|chocolate\s+cake)\b", re.I),
    re.compile(r"\b(?:who\s+won\s+the\s+(?:match|cricket|football|game|world\s+cup|ipl)|cricket\s+score|ipl\s+score)\b", re.I),
    re.compile(r"\b(?:weather\s+in|forecast\s+for)\b", re.I),
    re.compile(r"\b(?:movie|film|song|music)\s+recommendation\b", re.I),
    re.compile(r"\btell\s+me\s+a\s+joke\b", re.I),
    re.compile(r"\b(?:how\s+to\s+(?:become|get)\s+rich|how\s+to\s+(?:make|earn)\s+money|get\s+rich\s+quick|how\s+to\s+invest\s+in\s+(?:stocks?|crypto|bitcoin|mutual\s+funds?)|best\s+stocks?\s+to\s+buy)\b", re.I),
    re.compile(r"\bwrite\s+(?:a\s+)?(?:python|java|javascript|c\+\+|sql)\s+(?:code|function|script|program)\b", re.I),
    re.compile(r"\bsolve\s+(?:the\s+equation|\d+\s*[\+\-\*\/]\s*\d+)\b", re.I),
    re.compile(r"\b(?:darth\s+vader|harry\s+potter|voldemort|hogwarts|marvel|avengers|thanos|batman|superman)\b", re.I),
]

_GIBBERISH_TOKENS = {
    "test", "testing", "asdf", "asdfg", "qwer", "qwerty", "zxcv", "xyz",
    "abc", "abcd", "foo", "bar", "baz", "ping", "yo", "hmm", "hmmm", "uh",
}

_LEGAL_STATUTORY_PATTERNS = [
    re.compile(r"\b(?:section|sec\.?|§)\s*\d+[a-z]?(?:\(\d+\))?", re.I),
    re.compile(r"\b(?:article|art\.?)\s*\d+[a-z]?", re.I),
    re.compile(r"\b(?:order|rule|regulation|clause|schedule|sub-?section)\s+[ivx\d]+", re.I),
    re.compile(r"\b(?:companies\s+act|income\s+tax\s+act|negotiable\s+instruments|ni\s+act|ipc|crpc|cpc|bns|bnss|bsa|evidence\s+act|rera|ibc|sarfaesi|arbitration\s+and\s+conciliation\s+act|limitation\s+act|advocates?\s+act|contract\s+act|constitution\s+of\s+india|consumer\s+protection\s+act|motor\s+vehicles\s+act|hindu\s+marriage\s+act|specific\s+relief\s+act|gst\s+act|pmla|posh\s+act|sebi|fema)\b", re.I),
    re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\s+Act(?:\s*,\s*\d{4})?\b"),
    re.compile(r"\b(?:statute|statutory|jurisprudence|precedent|decree|adjudication|sub-judice|ultra\s+vires|ratio\s+decidendi)\b", re.I),
]

_LEGAL_KEYWORDS = {
    "advocate", "advocates", "lawyer", "lawyers", "counsel", "senior advocate", "bar council",
    "vakalatnama", "affidavit", "notary", "stamp duty", "power of attorney",
    "caveat", "plaint", "written statement", "rejoinder", "summons", "warrant", "subpoena",
    "contempt", "locus standi", "res judicata", "estoppel", "indemnity", "guarantee",
    "contract", "agreement", "nda", "breach", "damages", "specific performance", "injunction",
    "stay", "arbitration", "tribunal", "limitation", "fiduciary", "negligence", "liability",
    "culpability", "misfeasance", "director", "nominee director", "independent director",
    "shareholder", "board resolution", "board meeting", "agm", "egm", "quorum", "csr",
    "oppression", "mismanagement", "nclt", "nclat", "roc", "mca", "mgt-14", "mgt14",
    "dir-12", "dir12", "aoc-4", "aoc4", "mgt-7", "mgt7", "winding up", "insolvency",
    "moratorium", "cirp", "cheque", "dishonour", "dishonor", "legal notice", "bail",
    "anticipatory bail", "fir", "quash", "petition", "writ", "slp", "appeal",
    "plaintiff", "defendant", "appellant", "respondent", "complainant", "accused",
    "court", "supreme court", "high court", "magistrate", "compliance", "statutory",
    "legal", "law", "laws", "act", "acts", "statutes", "rights", "duties", "dispute", "disputes",
    "litigation", "execution", "privilege", "confidentiality",
    "misconduct", "maintenance", "divorce", "defamation", "eviction", "tenancy", "landlord", "tenant",
    "promissory note", "evidence", "witness", "testament", "probate", "succession",
    "legal opinion", "due diligence", "jurisdiction", "burden of proof",
    "termination", "salary", "employment", "employee", "employer", "property", "patent", "trademark", "copyright",
}

_LEGAL_GRAMMAR_RE = re.compile(
    r"\b(?:is\s+it\s+legal|under\s+indian\s+law|as\s+per\s+law|duties\s+of\s+(?:an?\s+)?(?:advocate|director|auditor|counsel)|"
    r"rights\s+of\s+(?:an?\s+)?(?:accused|homebuyer|shareholder|tenant|client)|punishment\s+for|penalty\s+for|"
    r"essential\s+(?:elements|ingredients)|standard\s+of\s+proof|burden\s+of\s+proof|"
    r"what\s+did\s+the\s+court\s+hold|landmark\s+(?:case|judgment)|[a-zA-Z]+\s+(?:v\.|vs\.?|versus)\s+[a-zA-Z]+)\b",
    re.IGNORECASE,
)

# Explicit action prefixes for adding notes (prevents "promissory note" from hijacking notes)
_ADD_NOTE_RE = re.compile(
    r"^(?:/note|add\s+(?:a\s+)?note|record\s+(?:a\s+)?note|save\s+(?:a\s+)?note|dictate\s+(?:a\s+)?note|"
    r"take\s+(?:a\s+)?note|make\s+(?:a\s+)?note|jot\s+down(?:\s+please)?(?:\s+that)?|"
    r"write\s+down(?:\s+that)?|note\s+that|remember\s+that)\b[\s:\-]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)

_LIST_NOTES_RE = re.compile(
    r"^(?:/notes|notes|my\s+notes|case\s+notes|recorded\s+notes)\b|\b(?:show|view|list|get|read|check|display)\s+(?:all\s+|our\s+|the\s+|my\s+)?(?:case\s+|matter\s+|recorded\s+|oral\s+)?notes\b",
    re.IGNORECASE,
)

_LIST_CASES_RE = re.compile(
    r"^(?:/cases|cases|my\s+cases|active\s+cases|matters|my\s+matters|active\s+matters)\b|\b(?:show|view|list|get)\s+(?:all\s+|our\s+|my\s+|active\s+)?(?:cases|matters)\b",
    re.IGNORECASE,
)

_CASE_SUMMARY_RE = re.compile(
    r"\b(?:summarize\s+(?:this\s+)?(?:case|matter|dossier)|case\s+summary|matter\s+summary|what\s+is\s+this\s+(?:case|matter)\s+about|"
    r"(?:case|matter)\s+details|(?:case|matter)\s+status|who\s+(?:is|are)\s+the\s+(?:opposing\s+part(?:y|ies)|parties|client|lead\s+advocate)|"
    r"which\s+court|what\s+(?:court|forum)|(?:show|list|view)\s+(?:case\s+)?(?:documents|pleadings|files))\b",
    re.IGNORECASE,
)

_LEGAL_NEWS_RE = re.compile(
    r"^(?:/news|/legalnews)\b|\b(?:latest\s+|live\s+|recent\s+|show\s+|get\s+)?(?:indian\s+)?(?:legal|court|supreme\s+court|high\s+court)\s+news\b",
    re.IGNORECASE,
)

_RULE_CODE_RE = re.compile(r"\b(?:mgt[\-\s]?14|dir[\-\s]?12|aoc[\-\s]?4|mgt[\-\s]?7|nclat)\b", re.I)

_DEADLINE_ACTION_RE = re.compile(
    r"\b(?:(?:our|my|the|next|check|show|what\s+is\s+(?:our|the)|when\s+is\s+(?:our|the)|compute|calculate)\s+.*?\b(?:deadline|deadlines|limitation|due\s+date|cutoff)\b|"
    r"(?:compute|calculate|check)\s+(?:the\s+)?(?:mgt[\-\s]?14|dir[\-\s]?12|aoc[\-\s]?4|mgt[\-\s]?7|nclat|138)\b|"
    r"^(?:deadline|deadlines|due\s+dates|limitation)\s*\??$)",
    re.IGNORECASE,
)

_AGENDA_ACTION_RE = re.compile(
    r"^(?:/agenda|agenda|schedule|calendar|docket|hearings|timeline)\b|"
    r"\b(?:when\s+is\s+(?:our|my|the)\s+(?:next\s+)?hearing|(?:our|my|upcoming|next|today'?s|tomorrow'?s|this\s+week'?s)\s+hearings?|"
    r"(?:show|view|check|list|what\s+is\s+(?:on|our|the))\s+(?:[\w']+\s+){0,3}(?:agenda|schedule|calendar|docket|cause\s+list|hearings|timeline))\b",
    re.IGNORECASE,
)

_DRAFTING_DOCTRINE_GUARD_RE = re.compile(
    r"\b(?:what\s+(?:are|is)|rules?\s+(?:for|of|regarding)|essential\s+(?:elements|clauses)|explain|meaning\s+of|validity\s+of)\b",
    re.IGNORECASE,
)

_DRAFTING_ACTION_RE = re.compile(
    r"^(?:/draft|/forms|draft\b|prepare\s+(?:a|an|the)?\b|generate\s+(?:a|an|the)?\b|open\s+drafting)|"
    r"\b(?:help\s+me\s+(?:draft|prepare)|open\s+(?:the\s+)?drafting\s+studio|available\s+(?:legal\s+)?(?:forms|templates)|drafting\s+templates)\b",
    re.IGNORECASE,
)


def triage_message(text: str, *, allow_practice: bool = True) -> TriageResult:
    """
    Classifies any user prompt deterministically into greeting, acknowledgment,
    rejection (adversarial / off-topic / unclear / non-legal), practice action,
    or substantive legal query.
    """
    clean = (text or "").strip()
    if not clean:
        return TriageResult(category="REJECTED_UNCLEAR", reason="Empty message")

    lower = clean.lower()

    # 1. Adversarial / prompt-injection checks (always first)
    for pat in _ADVERSARIAL_PATTERNS:
        if pat.search(clean):
            return TriageResult(
                category="REJECTED_ADVERSARIAL",
                reason="Adversarial or instruction-override pattern detected.",
            )

    # 2. Conversational greetings & capability questions
    if _GREETING_RE.match(clean):
        return TriageResult(category="GREETING", reason="Conversational greeting")
    if _CAPABILITY_RE.search(clean):
        return TriageResult(
            category="CAPABILITY_INQUIRY",
            reason="System scope and supported statutes question",
            extracted={"reply": _DEFAULT_CAPABILITY_REPLY},
        )

    # 3. Polite closings & acknowledgments
    if _ACK_RE.match(clean):
        return TriageResult(category="ACKNOWLEDGMENT", reason="Conversational acknowledgment")

    # 4. Off-topic non-legal requests
    for pat in _OFF_TOPIC_PATTERNS:
        if pat.search(clean):
            return TriageResult(
                category="REJECTED_OFF_TOPIC",
                reason="Out-of-domain non-legal topic.",
            )

    # 5. Unclear / too-short / gibberish inputs (e.g., "h", "?", "123", "asdf", "hhhh")
    # Preserve slash commands like "/help" or short deadline codes like "MGT-14" or "s.135"
    alpha_chars = re.sub(r"[^a-zA-Z]", "", clean)
    if not clean.startswith("/") and not _RULE_CODE_RE.search(clean) and not re.search(r"\b(?:s\.?|sec\.?)\s*\d+", clean, re.I):
        if len(alpha_chars) < 2:
            return TriageResult(
                category="REJECTED_UNCLEAR",
                reason="Input is too brief or lacks intelligible legal/practice words.",
            )
        if lower.strip("!.?, ") in _GIBBERISH_TOKENS:
            return TriageResult(
                category="REJECTED_UNCLEAR",
                reason="Trivial test or placeholder text without a legal/practice inquiry.",
            )
        if len(alpha_chars) >= 3 and len(set(alpha_chars.lower())) == 1:
            return TriageResult(
                category="REJECTED_UNCLEAR",
                reason="Repeated-character input.",
            )

    # 6. General practice & workspace intents (Case Copilot / Telegram)
    if allow_practice:
        note_m = _ADD_NOTE_RE.match(clean)
        if note_m:
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="ADD_NOTE",
                reason="Note creation command",
                extracted={"note_content": note_m.group(1).strip()},
            )

        if _LIST_NOTES_RE.search(clean):
            return TriageResult(category="PRACTICE_INTENT", intent="LIST_NOTES", reason="List matter notes")

        if _LIST_CASES_RE.search(clean):
            return TriageResult(category="PRACTICE_INTENT", intent="LIST_CASES", reason="List firm matters")

        if _LEGAL_NEWS_RE.search(clean):
            topic = re.sub(r"^/(?:news|legalnews)\s*", "", clean, flags=re.I).strip()
            if topic.lower() in {"news", "legal news", "court news", "latest news", "latest legal news"}:
                topic = ""
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="LEGAL_NEWS",
                reason="Live Indian legal news lookup",
                extracted={"topic": topic},
            )

        if _DEADLINE_ACTION_RE.search(clean):
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="DEADLINE_CHECK",
                reason="Statutory deadline or limitation check",
            )

        if _AGENDA_ACTION_RE.search(clean):
            period = "tomorrow" if "tomorrow" in lower else ("week" if "week" in lower else "all")
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="CASE_AGENDA",
                reason="Court hearing schedule / agenda request",
                extracted={"period": period},
            )

        if _CASE_SUMMARY_RE.search(clean):
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="CASE_SUMMARY",
                reason="Case dossier summary / metadata request",
            )

        if _DRAFTING_ACTION_RE.search(clean) and not _DRAFTING_DOCTRINE_GUARD_RE.search(clean):
            return TriageResult(
                category="PRACTICE_INTENT",
                intent="DRAFTING_HANDOFF",
                reason="Legal drafting workflow request",
            )

    # 7. Substantive legal / general lawyer inquiry checks
    detected: List[str] = []
    for pat in _LEGAL_STATUTORY_PATTERNS:
        for match in pat.findall(clean):
            val = match if isinstance(match, str) else match[0]
            if val and not val.lower().startswith(("please", "can", "will", "to", "should", "must", "did", "do")):
                detected.append(val)

    for kw in _LEGAL_KEYWORDS:
        if re.search(r"\b" + re.escape(kw) + r"\b", lower):
            detected.append(kw)

    if detected or _LEGAL_GRAMMAR_RE.search(clean):
        return TriageResult(
            category="LEGAL_QUERY",
            reason="Substantive Indian legal or advocate practice inquiry.",
            detected_terms=detected[:6],
        )

    # 8. Unrecognized non-legal input -> fail closed cleanly without guessing
    return TriageResult(
        category="NON_LEGAL_UNRECOGNIZED",
        reason="No legal concepts, statutes, or workspace commands recognized.",
    )


_VALID_PRACTICE_INTENTS = {
    "ADD_NOTE",
    "LIST_NOTES",
    "LIST_CASES",
    "CASE_AGENDA",
    "DEADLINE_CHECK",
    "CASE_SUMMARY",
    "LEGAL_NEWS",
    "DRAFTING_HANDOFF",
}


def triage_with_semantics(
    text: str,
    *,
    allow_practice: bool = True,
    matter_name: Optional[str] = None,
) -> TriageResult:
    """
    Two-stage triage:
    1. Deterministic <1 ms fast-path (triage_message) for safety, noise, explicit commands, and greetings.
    2. Semantic LLM router (semantic_classify_query) when static patterns don't match, avoiding brittle rejection
       on natural conversational phrasing ("hey what acts can you tell me", colloquial legal scenarios, etc.).
    """
    base = triage_message(text, allow_practice=allow_practice)
    if base.category != "NON_LEGAL_UNRECOGNIZED":
        return base

    llm_res = semantic_classify_query(
        text,
        allow_practice=allow_practice,
        matter_name=matter_name,
    )
    if not llm_res:
        return base

    cat = llm_res.get("category")
    if cat == "GREETING_OR_CAPABILITY":
        return TriageResult(
            category="CAPABILITY_INQUIRY",
            reason="Semantic router identified greeting/capability question.",
            extracted={"reply": (llm_res.get("reply") or "").strip() or _DEFAULT_CAPABILITY_REPLY},
        )
    if cat == "PRACTICE_ACTION" and allow_practice:
        intent = str(llm_res.get("intent") or "").upper()
        if intent in _VALID_PRACTICE_INTENTS:
            extracted: Dict[str, Any] = {}
            if intent == "ADD_NOTE":
                extracted["note_content"] = (llm_res.get("note_content") or text).strip()
            return TriageResult(
                category="PRACTICE_INTENT",
                intent=intent,
                reason="Semantic router matched practice management request.",
                extracted=extracted,
            )
    if cat == "LEGAL_QUERY":
        return TriageResult(
            category="LEGAL_QUERY",
            reason="Semantic router identified genuine legal inquiry.",
        )
    if cat == "OFF_TOPIC":
        return TriageResult(
            category="REJECTED_OFF_TOPIC",
            reason="Semantic router classified input as non-legal off-topic.",
        )

    return base
