# HALO (*Nyaya Sahayak*) — Complete Project Context & Architecture Guide

**Full Name**: **HALO** (*Hallucination-Aware Legal Operations & Verification Engine* / **Nyaya Sahayak**)  
**Primary Domain**: Indian Corporate Law (*The Companies Act, 2013* & 2015/2020 Amendments), Insolvency & Bankruptcy Code (`IBC`), Supreme Court / High Court / NCLT / NCLAT Jurisprudence, and Indian Advocate Practice Operations.  
**Repository Root**: `C:\PROJECTSGIT\HALO` (with companion RAG microservice integration on port `:8005` when running full 12,223-passage Graph-RAG + Cross-Encoder verification alongside this platform's `:8000` FastAPI practice/verification API and `:8001` standalone pipeline microservice).

---

## 1. Overall Summary of the Project

**HALO (*Nyaya Sahayak*)** is an **evidence-first, fail-closed legal AI and practice management platform** engineered for Indian lawyers, corporate counsel, and legal researchers.

Rather than functioning as an unconstrained legal chatbot, HALO couples **multi-tenant advocate practice workflows** (case dossiers, hearing calendars, deterministic statutory deadline calculation, multilingual legal drafting with cryptographic PDF sealing, live court news, and Telegram Bot sync) with a **neuro-symbolic verification pipeline** (`HaloPipeline`) that decomposes generated answers into atomic claims, validates every cited statute or precedent against canonical corpora (`D1` & `D2`), verifies entailment via DeBERTa-v3 NLI and symbolic auditors (numerical, modality, negation, temporal currency, judicial hierarchy conflicts), quarantines unsupported assertions under a **Fail-Closed Governor**, and seals every decision in an append-only **SHA-256 hash-chained audit ledger** (`audit_store.jsonl`).

> **Core Engineering Invariant**:  
> *"An LLM may generate a legal answer, but it is never the source of truth. Authoritative legal evidence is the source of truth, and verification is a mandatory gate before claims are presented as supported."*

---

## 2. Problem Statement

Conventional LLMs and naive Retrieval-Augmented Generation (RAG) legal tools fail in mission-critical Indian legal practice due to five compounding problems:

1. **Citation Fabrication & Authority Hallucination**: General LLMs invent non-existent statutory sections/subsections, fabricate Supreme Court reporter volumes (`SCC`, `S.C.R.`, `INSC`), or misattribute High Court rulings to the Supreme Court.
2. **Numeric, Deontic Modality, & Polarity Drift**: Standard dense retrieval and even LLM synthesis frequently mutate critical legal parameters without losing surface fluency—e.g., turning *"shall"* (mandatory) into *"may"* (discretionary), flipping liability polarity (*"not liable"* $\rightarrow$ *"liable"*), or altering monetary/quorum thresholds (`₹5 crore` vs `₹50 crore`, `calendar year` vs `financial year`).
3. **Temporal & Repeal Blindness**: Confusing repealed *Companies Act, 1956* rules or pre-amendment statutory text (such as pre-2015 `₹1,00,000` minimum paid-up capital under S.2(68), mandatory common seal pre-2015 under S.22(2), or pre-2020 CSR criminal penalties under S.135(7)) with current in-force law.
4. **Hard-Negative Statutory Boilerplate Traps**: Indian statutes repeat identical phrases (*"National Company Law Tribunal"*, *"Central Government"*, *"Special Resolution"*, *"subject to the provisions of this Act"*), causing keyword or bi-encoder retrievers to retrieve misleading distractor sections while missing linked procedural provisos (e.g., Section 241 vs Section 244 threshold requirements).
5. **Fragmented, Unauditable Legal Chamber Workflows**: Legal research sits completely disconnected from firm case dossiers, court calendars, statutory deadline tracking (where holidays/Sundays trigger Section 10 General Clauses Act rollovers), multilingual document drafting, mobile chamber updates, and tamper-evident compliance logs.

---

## 3. Purpose & Design Objectives

1. **Zero-Tolerance Fail-Closed Legal Verification**: Guarantee that no unverified, contradicted, fabricated, or temporally superseded claim reaches an advocate disguised as verified law; fail closed or quarantine discrepant claims explicitly with provenance IDs (`PAS_...`).
2. **Transparent Dual-Source Scoping**: Clearly distinguish **Verified Closed-Corpus Statutory Answers** from **Unverified External Legal Web Fallbacks** (when external statutes like IPC/BNS, CrPC/BNSS, RERA, etc. exceed closed corporate coverage), suppressing verified badges when external.
3. **Firm-Isolated Practice & Case Workspace**: Provide real SQLite multi-tenant persistence (`firm_id` isolation across all models in `TenantRepository`) covering clients, matters, oral-order notes, litigation timelines, court calendars, iCalendar (`.ics`) exports, and deterministic statutory filing calculators.
4. **Automated, Tamper-Proof Legal Instrument Generation**: Enable form-driven and NLP/document-upload smart-intake drafting in English, Hindi (Devanagari), and Bilingual formats with deterministic Indian identifiers validation (`CIN`, `DIN`, `PAN`, `GSTIN`) and `.docx`/`.pdf` exports stamped with embedded `SHA-256` integrity hashes.
5. **Dual-Channel Mobile Integration (Telegram + Web Copilot)**: Synchronize advocate dockets, hearing agendas, live case notes, sealed draft PDFs, and legal research queries between the React web workspace and mobile Telegram chats via OTP pairing.

---

## 4. Tech Stack (Strictly Separated Frontend vs Backend)

### A. Frontend Tech Stack (`frontend/`)

| Category | Technology / Package | Exact Role in Codebase |
| :--- | :--- | :--- |
| **UI Framework** | **React `19.2.8`** (`react`, `react-dom`) | Component-based SPA rendering dashboard, research, workspace, drafting, and audit pages |
| **Build Tool & Dev Proxy** | **Vite `6.4.5`** (`@vitejs/plugin-react`, `vite.config.js`) | HMR dev server (`:5173`) and reverse proxy routing `/api` $\rightarrow$ `:8000`, `/pipeline-api` $\rightarrow$ `:8001`, `/rag-api` $\rightarrow$ `:8005` |
| **Client Routing** | **React Router `7.18.4`** (`react-router-dom`) | Protected routes (`ProtectedRoute.jsx`) across 11 pages in `App.jsx` |
| **HTTP Clients** | **Axios `1.20.0`** + Fetch API | Centralized `api` Axios instance (`client.js`) with JWT Bearer request interceptor and 422 validation error unwrapping; `haloRagApi.js` for `:8005` |
| **State Management** | **Zustand `5.1.0`** (`chatStore.js`) | Persistent chat session store, evidence drawer selection (`activePassage`), and corpus stats state in `halo_rag` |
| **Animations & UI Icons** | **Framer Motion `14.14.0`**, **Lucide React `1.47.0`** | Slide-over `EvidencePanel` animations and legal iconography |
| **Rich Text Rendering** | **React Markdown `10.1.0`** (`react-markdown`) | Structured legal ratio markdown display |
| **Styling System** | Modular CSS + Custom Design Tokens (`tokens.css`, `global.css`, `animations.css`) | Calm editorial typography (`Newsreader` / `Plus Jakarta Sans`), semantic status pills (`StatusBadge.jsx`), responsive split panels |
| **Linting & Tooling** | **Oxlint `1.81.0`** (`.oxlintrc.json`), **Rolldown** | Fast JS/JSX linting and bundling (`npm run lint`, `npm run build`) |

### B. Backend Tech Stack (`backend/`)

| Category | Technology / Package | Exact Role in Codebase |
| :--- | :--- | :--- |
| **Web Framework & ASGI** | **Python 3.12**, **FastAPI**, **Uvicorn**, **Pydantic v2 / `pydantic-settings`** | REST controllers across 9 domain routers (`/auth`, `/research`, `/drafting`, `/workspace`, `/audit`, `/telegram`, `/news`, `/copilot`, `/legacy/drafts`) + CORS & lifespan bootstrap |
| **ORM & Database** | **SQLModel** (SQLAlchemy), **SQLite (`halo.db`)** | 14 relational tables with strict `firm_id` tenant scoping (`TenantRepository`) and automated schema PRAGMA migrations |
| **Authentication & Security** | **`passlib[bcrypt]`** (`bcrypt<5`), **`python-jose[cryptography]`** (`HS256` JWT) | Salted bcrypt password hashing, 24h JWT Bearer tokens carrying `{sub, role, firm_id}`, `require_role` RBAC guard (`LAWYER`, `RESEARCHER`, `ADMIN`, `INSTITUTION_ADMIN`), production `SECRET_KEY` check |
| **Sparse Retrieval** | **`rank_bm25`** (`BM25Okapi`) + regex legal tokenizer | `HybridRetrievalService` (`app/retrieval/service.py`) over `2,773` local D1+D2 passages (or `:8005` over `12,223` passages) preserving legal tokens (`shall`, `must`, `may`, `not`, `without`, `proviso`) |
| **Dense Retrieval & Fusion** | **PyTorch (`torch`)**, **HuggingFace `transformers`**, **`BAAI/bge-large-en-v1.5`** | L2-normalized 1024-dim bi-encoder embeddings fused with sparse BM25 ranks via **Reciprocal Rank Fusion (`RRF`, $k=60$)**, degrading safely to BM25-only if dense weights are absent |
| **Generation & Intent Routing** | **Groq Cloud API** (`groq`, `qwen/qwen3.8-27b`, `temperature=0.0`) | Context-delimited grounded legal answer synthesis (`app/generation/service.py`) with multi-key rotation + semantic NLP triage classifier (`app/copilot/semantic_router.py`) |
| **Neuro-Symbolic Verification** | **`cross-encoder/nli-deberta-v3-base`** + deterministic Python auditors | `HaloPipeline` (`backend/halo/`): `ClaimExtractor`, 3-tier `CitationVerifier`, `EvidenceVerifier` (NLI + `NumericalChecker` + `ModalityChecker` + `NegationChecker`), `TemporalVerifier`, `ConflictDetector`, `ConfidenceEngine`, `FailClosedGovernor` |
| **Cryptographic Audit Ledger** | Python `hashlib` (`SHA-256`) + append-only JSONL | `AuditLogger` writes tamper-evident hash-chained records (`GENESIS` $\rightarrow$ `prev_hash` $\rightarrow$ `content_hash`) to `audit_store.jsonl` |
| **Drafting & Document Export** | **Jinja2**, **`python-docx`**, **`reportlab`** | Renders 10 legal templates in EN/HI/Bilingual, validates CIN/DIN/PAN/GSTIN, exports `.docx` and SHA-256 footer-sealed `.pdf` files |
| **Calendar Feeds & Deadlines** | **`icalendar`**, deterministic rules engine (`deadline_engine.py`) | Statutory deadlines (`MGT14`, `DIR12`, `AOC4`, `MGT7`, `NCLAT`, `NI138`) + Sunday/Indian national holiday rollover + `/calendar.ics` subscription |
| **Mobile & External Integrations** | **`httpx`**, **`python-dotenv`**, **`cloudflared.exe`**, Telegram Bot API, Google News RSS / NewsAPI | Dual-mode Telegram Bot (Webhook + Long-Polling `bot_runner.py`), live legal news RSS parser, and HTTP bridge to `:8005` Research RAG server |
| **Testing Suite** | **`pytest`**, FastAPI `TestClient`, SQLite `:memory:` `StaticPool` | Unit & integration coverage across auth, RBAC, copilot, triage, drafting, news, security, telegram, workspace, and verification submodules |

---

## 5. Complete Project Directory Structure (Every File & Module Observed)

```text
C:\PROJECTSGIT\HALO\
├── .env.example                            # Sample env vars (GROQ_API_KEY, GROQ_MODEL, SECRET_KEY, DATABASE_URL)
├── .gitignore                              # Git ignore rules
├── README.md                               # Quickstart guide, PRD screen overview, default test credentials
├── CONTEXT.md                              # (This file) Complete architectural & file-by-file technical reference
├── audit_store.jsonl                       # Hash-chained audit log store (root execution context)
├── halo.db                                 # SQLite workspace database (when launched from repo root)
├── cloudflared.exe                         # Cloudflare Tunnel binary for exposing local webhook endpoint publicly
├── PRD\
│   └── HALO_Platform_Expansion_PRD_Detailed.pdf  # Detailed v2.1 platform expansion PRD
├── docs\
│   ├── AUDIT_RECONCILIATION_AND_METRICS.md # Metrics reconciliation across :8000 & :8005, CI bounds, latency notes
│   ├── Details.txt                         # Feature specifications & implementation notes
│   ├── HALO_Production_Grade_PRD_v2.md     # 77-section Product Requirements Document (v2.0)
│   ├── HALO_Project_Synopsis latest.docx   # Project academic synopsis
│   ├── MID_SEM_REVIEW_PRESENTATION_GUIDE.md# Mid-sem architecture presentation reference
│   ├── PROJECT_STATUS.md                   # Historical milestone tracker (Sep 22 baseline snapshot)
│   ├── REPOSITORY_DISCOVERY_REPORT.md      # Corpus discovery & audit findings
│   ├── VERIFICATION_BENCHMARK_BUILD_REPORT.md # Dataset 3 verification suite build notes
│   ├── halo_system_architecture.jpg        # Architecture visual diagram
│   ├── synopsis_extracted.txt              # Plaintext extracted synopsis
│   └── research_paper\
│       ├── README.md                       # Research writeup index
│       ├── 01_corpus_and_benchmark.md      # D1/D2/D3 corpus curation documentation
│       ├── 02_baseline_methodologies.md    # B1–B5 RAG/RRF/CE methodology definitions
│       ├── 03_experimental_results_and_ablation.md # Empirical results & ablation logs
│       └── 04_latex_tables.tex             # LaTeX benchmark tables
│
├── backend\
│   ├── .env / .env.example                 # Backend runtime secrets (GROQ_API_KEY, SECRET_KEY, TELEGRAM_BOT_TOKEN, etc.)
│   ├── audit_store.jsonl                   # Hash-chained verification ledger (backend execution context)
│   ├── halo.db                             # SQLite database (backend execution context)
│   ├── requirements.txt                    # Python dependencies (16 packages)
│   ├── configs\                            # Configuration placeholder directory
│   ├── migrations\                         # Database migration placeholder directory
│   ├── scripts\seed_users.py               # CLI script to seed default test accounts into halo.db
│   ├── storage\exports\                    # Generated court-ready .pdf and .docx legal instruments with SHA-256 seals
│   │
│   ├── app\                                # Modular FastAPI Application Layer (Port :8000)
│   │   ├── __init__.py
│   │   ├── api\
│   │   │   ├── __init__.py
│   │   │   └── main.py                     # FastAPI entrypoint, CORS middleware, lifespan DB init/seed, all router mounts + /api/query alias + /health
│   │   ├── auth\                           # Authentication & User Account Subsystem
│   │   │   ├── model.py                    # Role enum (LAWYER, RESEARCHER, ADMIN, INSTITUTION_ADMIN) & User SQLModel
│   │   │   ├── schema.py                   # Pydantic RegisterRequest, LoginRequest, TokenResponse, UserResponse
│   │   │   ├── repository.py               # SQLite engine setup, init_db() auto-migration, user DB CRUD
│   │   │   ├── service.py                  # bcrypt password hashing/verification, HS256 JWT encoding/decoding, register/auth logic
│   │   │   └── controller.py               # /auth/register, /auth/login, /auth/me, /auth/admin-only
│   │   ├── core\
│   │   │   ├── config.py                   # Settings (ENV, SECRET_KEY, HS256, 24h expiry, sqlite DATABASE_URL, CORS, prod secret guard)
│   │   │   └── security.py                 # HTTPBearer get_current_user & require_role(*roles) RBAC FastAPI dependencies
│   │   ├── workspace\                      # Multi-Tenant Law Firm Practice Management
│   │   │   ├── model.py                    # 13 SQLModels: Firm, Client, LegalMatter, CalendarEvent, Reminder, MatterDocument, MatterNote, Draft, DraftVersion, Export, TelegramLink, TelegramPairingCode, ResearchRecord
│   │   │   ├── repository.py               # TenantRepository enforcing mandatory firm_id isolation across all queries/mutations
│   │   │   ├── seed.py                     # Idempotent initial demo firms, clients (CIN/PAN), NCLT/HC matters, hearings, notes, drafts
│   │   │   └── controller.py               # /clients, /matters, /matters/{id}/timeline, /matters/{id}/notes, /deadlines/*, /events, /dashboard/summary, /calendar.ics
│   │   ├── calendar\
│   │   │   └── deadline_engine.py          # Declarative rule engine (MGT14, DIR12, AOC4, MGT7, NCLAT 45d, NI138) + S.10 GCA holiday/Sunday rollover
│   │   ├── copilot\                        # Unified Conversational Case Copilot & Shared Query Triage
│   │   │   ├── triage.py                   # Deterministic <1ms triage engine (Greeting, Capability, Ack, Adversarial/Noise reject, Practice Intent, Legal Query)
│   │   │   ├── semantic_router.py          # Groq qwen/qwen3.8-27b JSON semantic intent classifier for unmatched natural-language phrases
│   │   │   ├── service.py                  # CaseCopilotService: firm-scoped SQLite practice execution + HTTP bridge to :8005 RAG engine
│   │   │   └── controller.py               # POST /copilot/chat
│   │   ├── drafting\                       # Legal Auto-Drafting Studio & Multilingual Document Assembly
│   │   │   ├── registry.py                 # 10 canonical TemplateManifest definitions (CA 2013 resolutions/petitions, CPC/IT affidavits, NI 138 notice, Rent, NDA, Consultant)
│   │   │   ├── validators.py               # Deterministic validators (21-char CIN, 8-digit DIN, 10-char PAN, 15-char GSTIN, past dates) + Indian rupee/words formatter
│   │   │   ├── assembly.py                 # Jinja2 EN/HI/Bilingual rendering, clause verification port hook, python-docx & reportlab SHA-256 footer PDF export
│   │   │   ├── intake.py                   # NLP entity & amount parser ("1.5 lakh", "25k") powering Web Smart Intake & Telegram /draft
│   │   │   └── controller.py               # /templates, /drafts, /inputs, /generate, /preview, /exports, /exports/download/{file}, /drafts/smart-intake
│   │   ├── generation\                     # Grounded Answer Synthesis & Legacy Pleadings API
│   │   │   ├── service.py                  # LegalAnswerGenerationService: Groq client, multi-key cooldown rotation, deterministic temperature=0.0, HTTP 503 fail-loud on missing/down key
│   │   │   └── controller.py               # /api/v1/legacy/drafts routes (canonical pleadings templates + formatted legal output)
│   │   ├── retrieval\
│   │   │   └── service.py                  # HybridRetrievalService: BM25Okapi + BGE-Large cosine similarity + RRF (k=60) over 2,773 local passages (BM25 fallback if dense unavailable)
│   │   ├── research\
│   │   │   ├── schema.py                   # ResearchQueryRequest, QuerySubmitResponse, ResearchResultResponse, ClaimModel, CitationModel, SourceModel, HistoryItem
│   │   │   ├── adapter.py                  # adapt_pipeline_output(): translates HaloPipeline dictionary into UI 3-state (supported/warning/failed) & PRD Sec 32 contract
│   │   │   └── controller.py               # /research/query, /research/result/{id} (/claims, /evidence), /research/history, /research/audit/{id} + SQLite ResearchRecord store
│   │   ├── audit\
│   │   │   └── controller.py               # GET /audit/logs & /audit/logs/{audit_id}: live reader from audit_store.jsonl with live SHA-256 hash & chain validation
│   │   ├── telegram\
│   │   │   ├── controller.py               # /telegram/pairing-codes, /status, /link, /webhook (X-Telegram-Bot-Api-Secret-Token check, Markdown normalization, sendMessage/sendDocument)
│   │   │   ├── service.py                  # TelegramGatewayService: SHA-256 6-digit OTP pairing, NL/slash command routing, :8005 /ask client, PDF drafting bridge
│   │   │   └── bot_runner.py               # Async long-polling Telegram Bot daemon (deleteWebhook + setMyCommands + getUpdates loop — zero open ports required)
│   │   ├── news\
│   │   │   ├── service.py                  # NewsAPI.org client + zero-key Google News India legal RSS parser & Telegram formatter
│   │   │   └── controller.py               # GET /news/legal
│   │   ├── ports\
│   │   │   └── verification.py             # Hexagonal boundary Protocols (VerificationPort, ResearchPort) & Stub adapters for drafting clauses
│   │   └── {authority, citations, claims, conflict, evaluation, ingestion, provenance, query, reranking, temporal, verification}\  # Package namespace stubs (.gitkeep / __init__.py)
│   │
│   ├── halo\                               # Core Neuro-Symbolic Verification Engine (HaloPipeline)
│   │   ├── __init__.py
│   │   ├── pipeline.py                     # Master HaloPipeline (Extract -> Cite -> Evidence -> Temporal -> Conflict -> Confidence -> Governor -> Audit)
│   │   ├── api\app.py                      # Standalone HALO Verification Microservice FastAPI app (Port :8001: /api/v1/research, /api/v1/audit/{id}, /api/v1/health)
│   │   ├── audit\logger.py                 # AuditRecord dataclass + AuditLogger writing hash-chained JSONL records (prev_hash -> content_hash)
│   │   ├── claim_extractor\                # Legal sentence segmenter, citation detector, atomicity classifier, decomposer, span aligner, prompt, + 12 test files
│   │   ├── citation_verifier\              # 3-Tier Existence/Metadata/Association validator over CorpusIndex (D1+D2) + statutory/judicial matchers + 11 test files
│   │   ├── evidence_verifier\              # EvidenceStore, NLIEngine (cross-encoder/nli-deberta-v3-base), NumericalChecker, ModalityChecker, NegationChecker, Aggregator + 19 test files
│   │   ├── temporal_verifier\verifier.py   # Tracks statutory repeals & amendments (1956 repeal S.465, 2015 S.2(68) min capital & S.22(2) seal omission, 2020 CSR decriminalization)
│   │   ├── conflict_detector\detector.py   # Forum hierarchy weights (SC > HC > NCLAT > NCLT) + landmark split registry (Lalit Kumar Jain, Bhushan Power, Mobilox) & Art. 141 advisory
│   │   ├── confidence\engine.py            # Multiplicative weakest-link confidence scorer (CitScore * EvScore * TempScore; ACCEPT >= 0.75, QUALIFY >= 0.30, REJECT < 0.30)
│   │   └── governor\governor.py            # FailClosedGovernor: accepts ONLY SUPPORTED; quarantines NEUTRAL/CONFLICTED/CONTRADICTED/FABRICATED; computes SHA-256 verdict hash
│   │
│   ├── data\                               # Authoritative Corpora, PDFs & Frozen Evaluation Benchmarks
│   │   ├── CompaniesAct\                   # Official Gazette PDFs: TCA1.pdf (2013), TCA2015.pdf, TCA2020.pdf
│   │   ├── dataset_1\                      # Companies Act 2013 structured JSON, amendments, definitions, validation/QA & 1,640 passages (final/companies_act_2013_passages.jsonl)
│   │   ├── dataset2\                       # SC & NCLAT Judicial corpus: canonical judgments, paragraphs, citations, xrefs, 1,133 passages (canonical/passages.jsonl), provenance & QA
│   │   ├── dataset3\                       # Frozen 1,032-query evaluation dataset across D3-A..D3-M retrieval, grounding, citation & robustness splits + leakage audit
│   │   └── data\dataset_1\                 # Secondary page/schedule snapshot (ACT_COMPANIES_2013_pages.json, schedules.json)
│   │
│   └── tests\                              # FastAPI Platform Integration & Hardening Test Suites
│       ├── test_auth.py                    # Registration, duplicate 409, password validation, login JWT, /auth/me auth checks
│       ├── test_rbac.py                    # Role enforcement (LAWYER, RESEARCHER, ADMIN, INSTITUTION_ADMIN)
│       ├── test_workspace.py               # Client, matter, note, event, iCal, dashboard, deadline engine tests
│       ├── test_drafting.py                # CIN/DIN/PAN/GSTIN validators, template schema, EN/HI/Bilingual DOCX & PDF export verification
│       ├── test_telegram.py                # Pairing OTP generation/expiry/replay protection, webhook dispatch, unpairing
│       ├── test_news.py                    # Legal RSS/NewsAPI fetching, HTML cleaning, Telegram formatting
│       ├── test_research_api.py            # /api/v1/research submission, claims/evidence inspection, history persistence
│       ├── test_copilot_and_triage.py      # Deterministic/semantic triage, single-char rejection, Case Copilot SQLite & :8005 mock delegation
│       └── test_security_and_hardening.py  # Cross-firm tenant isolation, hash-chain tamper tests, deadline rollover golden dates, Telegram NL gating
│
└── frontend\
    ├── .oxlintrc.json                      # Oxlint linter rules
    ├── index.html                          # SPA HTML mount & font imports
    ├── package.json / package-lock.json    # React 19, Vite 6, React Router 7, Axios, Zustand, Framer Motion, Lucide
    ├── vite.config.js                      # Dev server (:5173) & proxy definitions (/api -> :8000, /pipeline-api -> :8001, /rag-api -> :8005)
    ├── public\{favicon.svg, icons.svg}     # Public static assets
    └── src\
        ├── main.jsx                        # React root mount + BrowserRouter
        ├── index.css                       # Global design variables & base styles
        ├── App.jsx                         # Complete protected route configuration
        ├── assets\{hero.png, vite.svg}     # App visual assets
        ├── api\                            # Frontend Backend Clients & Adapters
        │   ├── client.js                   # Core Axios /api/v1 client (JWT header injection, 422 parser, auth calls)
        │   ├── haloRagApi.js               # Direct Fetch client to :8005 (/api/query, /api/history, /api/stats, /api/pdf/view)
        │   ├── researchApi.js              # Primary :8000 /research/query client with automatic failover to :8001 (/pipeline-api/research)
        │   ├── pipelineAdapter.js          # Maps raw HaloPipeline JSON -> UI contract
        │   ├── workspaceApi.js             # Clients, matters, timeline, notes, calendar events, deadline calculator, copilot chat
        │   ├── draftingApi.js              # Templates, drafts, inputs, generate, preview HTML, PDF/DOCX blob downloads, smart-intake
        │   ├── auditApi.js                 # Live /audit/logs & /audit/logs/{id} cryptographic inspector APIs
        │   ├── telegramApi.js              # Pairing OTP, pairing status, unpair APIs
        │   ├── newsApi.js                  # Live legal news feed API
        │   └── mockData.js                 # Canonical contract schema fixtures (RESULT_CLEAN, RESULT_MIXED, RESULT_WEAK)
        ├── components\                     # Shared App Shell & Interactive Widgets
        │   ├── AppShell.{jsx, css}         # Collapsible left sidebar layout, localStorage state, user avatar/role footer
        │   ├── ProtectedRoute.jsx          # Redirects unauthenticated visitors without localStorage.access_token to /login
        │   ├── PageHeader.{jsx, css}       # Consistent page header bar with actions
        │   ├── StatusBadge.{jsx, css}      # Semantic pill normalizer (verified/warning/failed/conflict/apex/subordinate)
        │   ├── DynamicFormRenderer.{jsx, css} # Zero-hardcoded-template JSON schema form builder + live client CIN/DIN/PAN/GSTIN validators
        │   └── ResearchChatbot.{jsx, css}  # Standalone interactive chatbot widget bound to :8005 RAG engine
        ├── halo_rag\                       # Full Interactive Legal RAG Workstation (embedded inside ResearchPage)
        │   ├── {App.jsx, main.jsx}         # Standalone/embedded entrypoints for RAG Workstation
        │   ├── store\chatStore.js          # Zustand store (sessions, messages, loadingStage, activePassage, corpusStats)
        │   ├── services\{api.js, chatService.js, historyService.js} # Axios -> :8005 /api/* bindings
        │   ├── components\chat\{ChatWindow.jsx, MessageBubble.jsx, AnswerBlock.jsx, ClaimBadge.jsx, QueryInput.jsx, TypingIndicator.jsx}
        │   ├── components\evidence\{EvidencePanel.jsx, PassageCard.jsx, VerificationTier.jsx} # Slide-over text + Gazette PDF iframe viewer
        │   ├── components\layout\{Layout.jsx, Header.jsx, Sidebar.jsx}
        │   ├── components\metrics\{ConfidenceScore.jsx, MetricsBar.jsx}
        │   ├── components\common\{Badge.jsx, EmptyState.jsx, Spinner.jsx, Tooltip.jsx}
        │   ├── styles\{tokens.css, global.css, animations.css}
        │   └── utils\{citationParser.js, formatters.js} # Parses clickable [PAS_...] tokens inline inside synthesized answers
        └── pages\                          # Full Application Pages (12 routed views + 1 unused PlaceholderPage)
            ├── LoginPage.{jsx, css}        # Public split-panel login/signup gateway with 4 roles & validation alerts
            ├── DashboardPage.{jsx, css}    # Practice summary metrics, active cases grid, court agenda, deadline calculator, Telegram OTP modal, live news, smart form cards
            ├── ResearchPage.{jsx, css}     # Dual-mode switcher: HALO RAG Workstation (:8005) & Classic Multi-Filter Search (:8000/:8001)
            ├── ResearchResultPage.{jsx, css} # Evidence-first synthesized answer, inline claim badges, warnings, sources panel
            ├── ClaimVerificationPage.{jsx, css} # Deep-dive 3-tier per-claim breakdown (Source Exists, Citation Accurate, Passage Supports)
            ├── EvidenceViewPage.{jsx, css} # 4-Tier provenance stepper + highlighted canonical statutory/judicial passage inspector
            ├── ConflictViewPage.{jsx, css} # Dual-column Apex vs Subordinate court hierarchy & Article 141 advisory view
            ├── CasesPage.{jsx, css}        # Firm matter list, forum/status filters, new matter creation, quick brief export
            ├── CaseWorkspacePage.{jsx, css}# Dedicated single-matter dossier (4 tabs: Unified AI Copilot, Litigation Timeline, Case Documents, Chamber Notes synced w/ Telegram)
            ├── DraftingPage.{jsx, css}     # Smart Forms directory, conversational + file-upload smart intake, EN/HI/Bilingual toggle, live preview, DOCX/PDF SHA-256 export
            ├── HistoryPage.{jsx, css}      # Filterable, sortable past research archive & confidence breakdown
            ├── AuditTrailPage.{jsx, css}   # Live cryptographic audit_store.jsonl viewer verifying per-record content_hash & chain integrity
            └── PlaceholderPage.jsx         # Legacy placeholder template (superseded by live pages in App.jsx)
```

---

## 6. Database Schema & Persistence Architecture

### A. Relational Database (`sqlite:///./halo.db` via SQLModel)
Initialized in [backend/app/auth/repository.py](file:///C:/PROJECTSGIT/HALO/backend/app/auth/repository.py) (`init_db()` runs `SQLModel.metadata.create_all(engine)` on FastAPI startup + automatic SQLite column migration for `users.firm_id`, with `connect_args={"check_same_thread": False}`).

1. **`users`** (`app/auth/model.py`): `id` (PK), `email` (unique, indexed), `password_hash` (bcrypt), `role` (`LAWYER` | `RESEARCHER` | `ADMIN` | `INSTITUTION_ADMIN`), `firm_id` (indexed, default `"firm_default"`), `created_at`.
2. **`firms`** (`app/workspace/model.py`): `id` (UUID PK), `name`, `created_at`.
3. **`clients`**: `id` (UUID PK), `firm_id` (indexed), `client_name`, `client_type` (`COMPANY` | `INDIVIDUAL` | `LLP` | `OTHER`), `cin`, `pan`, `email`, `phone`, `created_at`, `deleted_at`.
4. **`legal_matters`**: `id` (UUID PK), `firm_id` (indexed), `client_id` (indexed), `matter_name`, `forum_type` (`NCLT` | `NCLAT` | `HIGH_COURT` | `SUPREME_COURT` | `OTHER`), `forum_detail`, `case_number`, `opposing_parties`, `statutory_act`, `lead_advocate_id`, `lead_advocate_name`, `status` (`INTAKE` | `ACTIVE` | `STAYED` | `RESERVED_FOR_ORDERS` | `DISPOSED` | `ARCHIVED`), `created_by`, `created_at`, `updated_at`, `deleted_at`.
5. **`calendar_events`**: `id` (UUID PK), `firm_id` (indexed), `matter_id` (indexed), `event_title`, `event_type` (`HEARING` | `FILING_DEADLINE` | `CLIENT_MEETING` | `COMPLIANCE` | `OTHER`), `starts_at`, `ends_at`, `all_day`, `status` (`PROPOSED` | `CONFIRMED` | `DONE` | `CANCELLED`), `priority` (`1` Supreme Court .. `5` Routine), `rule_id`, `rule_version`, `computation_explanation`, `notes`, `created_by`, `created_at`.
6. **`reminders`**: `id` (UUID PK), `event_id` (indexed), `user_id` (indexed), `offset_minutes` (default `1440` = 24h), `channel` (`TELEGRAM` | `EMAIL` | `IN_APP`), `fire_at` (indexed), `sent_at`.
7. **`matter_documents`**: `id` (UUID PK), `firm_id` (indexed), `matter_id` (indexed), `title`, `file_key`, `file_type`, `file_size`, `created_at`.
8. **`matter_notes`**: `id` (UUID PK), `firm_id` (indexed), `matter_id` (indexed), `author_id`, `author_name`, `content`, `created_at`, `updated_at`. *(Shared between Web UI and Telegram `/note`)*
9. **`drafts`**: `id` (UUID PK), `firm_id` (indexed), `matter_id` (indexed), `template_id`, `title`, `status` (`DRAFT` | `GENERATING` | `READY` | `FINALISED`), `created_by`, `created_at`, `updated_at`.
10. **`draft_versions`**: `id` (UUID PK), `draft_id` (indexed), `version_no`, `input_json`, `content_sha256`, `verification_report`, `created_at`.
11. **`exports`**: `id` (UUID PK), `draft_version_id` (indexed), `format` (`docx` | `pdf`), `storage_key`, `status` (`QUEUED` | `READY` | `FAILED`), `error`, `created_at`.
12. **`telegram_links`**: `id` (UUID PK), `user_id` (unique, indexed), `telegram_user_id` (unique, indexed), `telegram_username`, `paired_at`, `revoked_at`. *(1:1 pairing constraint)*
13. **`telegram_pairing_codes`**: `code_hash` (PK — **SHA-256** of 6-digit OTP), `user_id` (indexed), `expires_at` (5-minute TTL), `used_at`.
14. **`research_records`**: `query_id` (PK), `firm_id` (indexed), `user_id` (indexed), `query_text`, `confidence_score`, `conflicts_detected`, `verification_summary_json`, `result_json`, `created_at`.

### B. Immutable Logs, Binary Artifacts & Corpora
- **`audit_store.jsonl`** (`halo/audit/logger.py`): Append-only JSONL ledger chaining `prev_hash` (`"GENESIS"` for entry 1) + sorted canonical JSON payload into `content_hash = SHA256(...)`. Checked live by `GET /api/v1/audit/logs`.
- **`backend/data/` Authoritative Datasets**:
  - **D1 (`companies_act_2013_passages.jsonl`)**: `1,640` codified statutory subsection passages (+ 7 schedules, 2015/2020 amendment records, definitions, cross-references, and primary Gazette PDFs `TCA1.pdf`, `TCA2015.pdf`, `TCA2020.pdf`).
  - **D2 (`passages.jsonl`)**: `1,133` curated Supreme Court & NCLAT corporate passages (plus canonical judgments, paragraph bounds, reporters, and cross-reference links). Combined local fallback index = `2,773` passages.
  - **D3 (`dataset3_all.jsonl`)**: `1,032` frozen benchmark queries across retrieval, grounding, citation, and adversarial robustness suites.
- **`backend/storage/exports/`**: Exported `.docx` and SHA-256 footer-sealed `.pdf` instruments.

---

## 7. Step-by-Step Working of the Project

### Flow 1: Startup & Security Initialization
1. FastAPI (`backend/app/api/main.py`) executes `lifespan()`: checks `settings.validate_runtime_security()` (refuses boot if `HALO_ENV=production` uses the default `SECRET_KEY`), creates SQLite schema (`init_db()`), and seeds demonstration clients, NCLT/HC/Magistrate matters, court hearings, notes, and drafts (`seed_workspace_data`).
2. User opens Vite SPA (`http://localhost:5173`), lands on `/login` (`LoginPage.jsx`), signs up or authenticates (`POST /api/v1/auth/login`), receives an `HS256` JWT carrying `{sub, role, firm_id}`, and stores it in `localStorage.access_token`. Every subsequent API call in `client.js` / `workspaceApi.js` / `draftingApi.js` / `telegramApi.js` attaches `Authorization: Bearer <token>`.

### Flow 2: Legal Research & Neuro-Symbolic Verification
HALO supports two integrated execution tracks in `ResearchPage.jsx`:
- **Classic / Unified Verification Flow (`:8000` `/api/v1/research/query`, failover to `:8001`)**:
  1. `HybridRetrievalService` (`app/retrieval/service.py`) tokenizes the query (protecting operators like `shall`, `must`, `may`, `not`, `without`), runs sparse **BM25Okapi** and dense **BGE-Large** cosine retrieval (auto-falling back to BM25-only if dense weights are unavailable offline), and combines ranks with **Reciprocal Rank Fusion (`RRF, k=60`)** to return the top-5 passages.
  2. `LegalAnswerGenerationService` (`app/generation/service.py`) formats delimited evidence context and queries Groq (`qwen/qwen3.8-27b`, `temperature=0.0`, multi-key cooldown rotation; raises HTTP `503` explicitly rather than guessing if Groq is down/unconfigured).
  3. **`HaloPipeline.process()`** (`backend/halo/pipeline.py`) executes verification in 8 sequential stages:
     - **Stage 1 (`ClaimExtractor`)**: Segments legal text without breaking on `v.`, `Sec.`, `S.C.R.`, decomposes compound assertions, and associates citation spans.
     - **Stage 2 (`CitationVerifier`)**: Parses statutory & reporter citations (`CitationParser`), verifies existence in `CorpusIndex` (`D1` Act $\rightarrow$ Section $\rightarrow$ Subsection; `D2` Case/Reporter $\rightarrow$ Max Paragraph Bounds), and flags act-year/court/subsection mismatches via `MetadataMatcher`. Unverifiable citations emit `FABRICATED_CITATION`.
     - **Stage 3 (`EvidenceVerifier`)**: Invokes `cross-encoder/nli-deberta-v3-base` strictly with `Premise = Passage, Hypothesis = Claim`, sliding over long passages (`chunk_size=384, overlap=64`). Simultaneously runs deterministic `NumericalChecker` (rupees/lakhs/crores, percentages/fractions, durations with `±10%` tolerance, director/member counts while ignoring section numbers), `ModalityChecker` (`PROHIBITED > OPTIONAL > MANDATORY > PERMITTED`, stripping `"as may be prescribed"` boilerplate), and `NegationChecker` (word-boundary polarity & antonym flips while excluding `notwithstanding`, `notice`, `notification`). `EvidenceAggregator` applies hard safety overrides (`has_symbolic_mismatch -> CONTRADICTED/NEUTRAL`).
     - **Stage 4 (`TemporalVerifier`)**: Flags historical repeals/omissions (1956 Act repeal under S.465, pre-2015 capital/common-seal rules, pre-2020 CSR imprisonment).
     - **Stage 5 (`ConflictDetector`)**: Evaluates forum hierarchy (`SC > HC > NCLAT > NCLT`) and known statutory-judicial splits (e.g., *Lalit Kumar Jain* on IBC S.14 guarantors, *Bhushan Power*, *Mobilox*) returning Article 141 advisories.
     - **Stage 6 (`ConfidenceEngine`)**: Calculates multiplicative weakest-link confidence ($\text{CitScore} \times \text{EvScore} \times \text{TempScore}$; any zero collapses score to `0.0`).
     - **Stage 7 (`FailClosedGovernor`)**: Accepts ONLY `SUPPORTED` claims into `verified_claims`; moves `PARTIALLY_SUPPORTED`/`FLAGGED` to `qualified_claims`; rejects `CONTRADICTED`/`UNSUPPORTED`/`FABRICATED_CITATION`. If `verified_claims` is empty, fails closed (`fail_closed=True`, emits `FAIL_CLOSED_NOTICE`).
     - **Stage 8 (`AuditLogger`)**: Appends the hashed record to `audit_store.jsonl` chained via `prev_hash`, then persists JSON to `ResearchRecord` in SQLite for UI inspection across `ResearchResultPage`, `ClaimVerificationPage`, `EvidenceViewPage`, `ConflictViewPage`, and `AuditTrailPage`.
- **HALO RAG Workstation Mode (`HaloRagWorkstation`, connecting directly to `:8005` / `/rag-api`)**:
  Provides interactive chat sessions (`chatStore.js`), inline `[PAS_...]` citation pills parsed by `citationParser.js`, a slide-over `EvidencePanel` viewing statutory text + raw Gazette PDFs (`GET /api/pdf/view`), and explicit **Unverified External Web Search** banners (`AnswerBlock.jsx`, `ClaimBadge.jsx`) when queries route to external Indian acts.

### Flow 3: Case Management, Statutory Deadlines & Unified Case Copilot
1. On `/dashboard` and `/cases/:caseId`, `TenantRepository(session, firm_id=current_user.firm_id)` serves isolated matters, documents, timelines, hearings, and oral-order notes.
2. `POST /api/v1/deadlines/compute` runs declarative rules (`MGT14_FILING_30D`, `DIR12_APPT_30D`, `AOC4_AGM_30D`, `MGT7_AGM_60D`, `NCLAT_APPEAL_45D`, `NI138_NOTICE_30D`), applying **Section 10 General Clauses Act / Section 4 Limitation Act** rollovers whenever raw due dates fall on a Sunday or Indian gazetted holiday, outputting plain-English computation explanations and `/calendar.ics` exports.
3. Inside `CaseWorkspacePage.jsx`, **Case Copilot** (`POST /api/v1/copilot/chat`) runs `triage_with_semantics()` first (`< 1 ms` deterministic rules + Groq JSON fallback for novel phrasing): greetings/noise/jailbreaks short-circuit safely, practice intents (`ADD_NOTE`, `LIST_NOTES`, `CASE_AGENDA`, `DEADLINE_CHECK`, `CASE_SUMMARY`, `LEGAL_NEWS`, `DRAFTING_HANDOFF`) read/write SQLite directly via `TenantRepository`, and substantive legal queries call `:8005/api/query` over HTTP (returning an explicit fail-closed offline notice if `:8005` is unreachable).

### Flow 4: Legal Auto-Drafting Studio & Tamper-Evident Exports
1. Frontend `DynamicFormRenderer.jsx` fetches a template's `schema_definition` from `CANONICAL_TEMPLATES` (`registry.py`: 10 templates covering Board Resolutions, S.241/242 NCLT Petition, Affidavits, S.138 Notice, MGT-14, Rent Agreement, NDA, Consultant Agreement) and renders inputs + live Indian CIN/DIN/PAN/GSTIN validators without template-specific React code.
2. Users can either fill fields manually or use **`POST /api/v1/drafts/smart-intake`** (chat text or uploaded document extract in English/Hindi/Hinglish) to auto-extract names, addresses, PAN/CIN, dates, and Indian amounts (`"1.5 lakh"`, `"25k"`).
3. Generating & exporting renders Jinja2 templates in **English (`en`)**, **Hindi (`hi`)**, or **Bilingual (`bilingual`)**, computes `SHA-256(rendered_text)`, saves a `DraftVersion` in SQLite, runs `verification_port.verify_clauses(...)`, and exports `.docx` (`python-docx`) or tamper-evident `.pdf` (`reportlab` embedding `SHA-256: <hash>` in the running footer).

### Flow 5: Telegram Bot Gateway & Mobile Sync
1. **Pairing**: Authenticated web user clicks *"Generate Pairing Code"* (`POST /api/v1/telegram/pairing-codes`). Backend generates a random 6-digit OTP and stores **only `SHA-256(otp)`** in `telegram_pairing_codes` (`expires_at = now + 5m`). User sends `/auth <otp>` in Telegram; backend marks `used_at` and binds `(user_id, telegram_user_id)` in `telegram_links`.
2. **Transport Modes (Both Supported)**:
   - **Webhook Mode (`POST /api/v1/telegram/webhook`)**: Cloud Bot API pushes updates (optionally via `cloudflared.exe` tunnel), validated against `X-Telegram-Bot-Api-Secret-Token`.
   - **Long-Polling Mode (`backend/app/telegram/bot_runner.py`)**: Runs `deleteWebhook` + `setMyCommands` + continuous `getUpdates` loop directly over HTTPS without needing public firewall ports.
3. **Command & Natural-Language Execution**:
   - Slash commands (`/cases`, `/case`, `/note`, `/notes`, `/agenda`, `/draft`, `/forms`, `/ask`, `/news`, `/draft_status`, `/logout`) OR free-text routed through `triage_with_semantics(allow_practice=True)`.
   - `/note` writes straight into SQLite `matter_notes` (instantly visible in web `CaseWorkspacePage`).
   - `/draft` parses natural language parameters (`resolve_template_id`, `parse_amount_expression`), generates a SHA-256 sealed PDF, saves a `Draft` + `DraftVersion` if paired, and dispatches both a Markdown summary (`sendMessage` with plain-text fallback on parse error) and the binary PDF (`sendDocument`) back to the user's Telegram chat.
   - `/ask` filters out-of-scope prompts via `triage_message` and calls `POST http://127.0.0.1:8005/api/query` (`httpx`, 120s read timeout), returning verified ratios or clearly labeled external web fallback notices.

---

## 8. API Routes & Frontend-Backend Connection Map

### Proxy & Direct Clients (`frontend/vite.config.js` & `frontend/src/api/`)
- `/api/*` $\rightarrow$ **`http://localhost:8000`** (`client.js`, `workspaceApi.js`, `draftingApi.js`, `auditApi.js`, `telegramApi.js`, `newsApi.js`, `researchApi.js`) with JWT Bearer injection.
- `/pipeline-api/*` $\rightarrow$ **`http://localhost:8001/api/v1/*`** (secondary failover used by `researchApi.submitQuery`).
- `/rag-api/*` (or direct `VITE_HALO_RAG_API_URL`, default **`http://localhost:8005`**) $\rightarrow$ used by `haloRagApi.js`, `ResearchChatbot.jsx`, and `halo_rag/services/{api,chatService,historyService}.js`.

### Complete Endpoint List (`backend/app/api/main.py` mounts under `/api/v1` and root aliases)
- **System**: `GET /api/v1/health`, `GET /health`
- **Auth**: `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /auth/admin-only`
- **Workspace & Calendar**: `GET/POST /clients`, `GET/POST /matters`, `GET /matters/{matter_id}`, `GET /matters/{matter_id}/timeline`, `POST /matters/{matter_id}/notes`, `GET /deadlines/rules`, `POST /deadlines/compute`, `GET/POST /events`, `POST /events/{event_id}/confirm`, `GET /dashboard/summary`, `GET /calendar.ics`
- **Drafting Studio**: `GET /templates`, `GET /templates/{template_id}`, `GET/POST /drafts`, `GET /drafts/{draft_id}`, `PUT /drafts/{draft_id}/inputs`, `POST /drafts/{draft_id}/generate`, `GET /drafts/{draft_id}/preview`, `POST /drafts/{draft_id}/exports`, `GET /exports/download/{filename}`, `POST /drafts/smart-intake` (+ legacy `/api/v1/legacy/drafts/*`)
- **Research & Audit**: `POST /research/query` (`/research`, `/api/query`, `/query` aliases), `GET /research/result/{query_id}` (`.../claims`, `.../evidence`), `GET /research/history`, `GET /research/audit/{audit_id}`, `GET /audit/logs`, `GET /audit/logs/{audit_id}`
- **Copilot, Telegram & News**: `POST /copilot/chat`, `POST /telegram/pairing-codes`, `GET /telegram/status`, `DELETE /telegram/link`, `POST /telegram/webhook`, `GET /news/legal`

---

## 9. Running & Testing Commands

```powershell
# 1. Start Practice & Verification Backend (:8000)
cd C:\PROJECTSGIT\HALO\backend
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000 --reload

# 2. (Optional) Start Telegram Bot in zero-port Long-Polling mode
cd C:\PROJECTSGIT\HALO\backend
python -m app.telegram.bot_runner

# 3. (Optional) Start Standalone HaloPipeline Microservice (:8001)
cd C:\PROJECTSGIT\HALO\backend
python -m uvicorn halo.api.app:app --host 127.0.0.1 --port 8001

# 4. Start Frontend Dev Server (:5173)
cd C:\PROJECTSGIT\HALO\frontend
npm run dev

# 5. Run Platform & Engine Tests
cd C:\PROJECTSGIT\HALO\backend
pytest tests/ -v
pytest halo/citation_verifier/tests halo/claim_extractor/tests -v
```
