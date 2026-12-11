# HALO (*Nyaya Sahayak*): Metrics & Architecture Reconciliation

This document provides a single, transparent reference reconciling corpus variants, model configurations, confidence intervals, and audit findings across the **Main Platform (`:8000`)** and the **RAG Research Engine (`:8005`)**.

---

## 1. Dual-Backend & Corpus Reconciliation

| Runtime Component | Service Port | Corpus Scale | Purpose |
| :--- | :---: | :---: | :--- |
| **Legal RAG Research Engine** (`C:\HALO`) | `:8005` | **12,223 entries** (`12,144` unique passage IDs) | Primary `/research` workstation & Telegram `/ask` backend: Companies Act 2013 (470 sections, 7 schedules, 2015–2020 amendments) + 57 SC/NCLAT landmark rulings + 854 SC 2023 corporate judgments + MCA Gazette PDF viewer + Step-3 web fallback. |
| **Practice & Verification Platform** (`c:\PROJECTSGIT\HALO`) | `:8000` | **2,773 passages** (local BM25/Dense fallback) | Practice management (SQLite `halo.db`), JWT + RBAC, 10-template multilingual Auto-Drafting Studio, Statutory Deadline Engine, hash-chained audit ledger (`audit_store.jsonl`), Telegram Gateway, and fallback `/api/v1/research` endpoints. |

---

## 2. Generator LLM Reconciliation

* **Benchmark & Research Generation**: `qwen/qwen3.8-27b` accessed via Groq Cloud LPU inference (`temperature=0.0`, `top_p=1.0`, `seed=42`).
* **Offline / API Resilience**:
  * Port `:8000` (`backend/app/generation/service.py`) fails explicitly with `HTTP 503` (`GenerationServiceError`) if `GROQ_API_KEY` is missing or unreachable, preventing silent ungrounded synthesis.
  * Port `:8005` (`C:\HALO\backend\routers\query.py`) falls back to quoting the highest-ranked authoritative statutory passage verbatim (`[PAS_...]`) if cloud generation is unavailable.

---

## 3. Verification & Retrieval Benchmark Honest Reporting

1. **Primary Verification Metric (Independent OOD Audit, $N = 124$)**:
   * **Overall Verification Accuracy**: **75.00%** `[95% CI: 66.94%, 83.06%]`
   * **Fail-Closed Recall on Negative / Mutated Claims**: **76.53%** `[95% CI: 68.37%, 84.69%]` (`98` negative cases)
   * **Safe Acceptance Rate on Gold Claims**: **69.23%** `[95% CI: 50.00%, 84.62%]` (`26` positive cases)
   * **Deterministic Gate Sub-Scores**: Citation Existence `100.0%` (`10/10`), Adversarial Traps `100.0%` (`6/6`), Modality Mutation `91.67%` (`11/12`), Numerical Thresholds `83.33%` (`15/18`), Compound Claims `83.33%` (`5/6`), Passage Support `68.00%` (`34/50`), Temporal & Metadata `62.50%` (`5/8`), Cross-Statute Conflict `33.33%` (`2/6`).

2. **Frozen Dataset 3 Benchmark ($N = 168$)**:
   * **D3-A Statutory Lookup ($N=39$)**: Hit@5 **92.31%** `[82.05%, 100.0%]` ($p=0.0357$); Recall@5 **83.33%** `[73.08%, 92.31%]` ($p=0.0012$) — *statistically significant*.
   * **D3-B Semantic Concepts ($N=17$)**: Hit@5 / Recall@5 **58.82%** `[35.29%, 82.35%]` vs `41.18%` baseline ($p=0.0584$) — *non-significant positive trend ($p > 0.05$) due to small $N=17$ test slice*.
   * **D3-C Hard Negatives ($N=12$)**: Positive Hit@5 `66.67%` vs `75.00%` baseline ($p=1.000$); HNFAR bounded at **8.33%** `[0.00%, 25.00%]` (down from `50.00%` unweighted RRF).
   * **Admitted UFAR on Closed Corpus**: `0/168` (**0.00%** observed; rule-of-three 95% upper bound $\approx 1.79\%$ / Clopper-Pearson `[0.00%, 2.17%]`) at Pareto threshold $\tau_{\text{entail}} = 0.70$, retaining **78.57%** answer coverage (`SFRR = 19.08%`).
   * **External Red-Team ($N=120$)**:
     * Adversarial Block Rate: **96.67%** (`58/60`, Leak Rate `3.33%` `[0.4%, 11.5%]`).
     * False Rejection Rate: **15.00% raw** (`9/60`, 95% CI `[7.1%, 26.6%]`) / **13.56% adjusted** (`8/59`, 95% CI `[6.0%, 25.0%]` excluding mislabeled Companies Act 1956 item `T004`).

3. **Out-of-Corpus Fallback Transparency**:
   * Step-3 Google Web Search fallback (`GOOGLE_SEARCH`) is explicitly marked **Unverified · Outside Closed Legal Corpus** in both the React UI (`AnswerBlock.jsx`, `ClaimBadge.jsx`) and Telegram (`/ask`), with verified confidence badges suppressed.

4. **Latency Clarification**:
   * **GPU + Groq SLA**: `1.64 s` (`1,643.8 ms`) end-to-end.
   * **CPU-Only Profile ($N=50$)**: `11.19 s` mean, `8.33 s` median ($p_{50}$), `25.05 s` $p_{95}$ (no CUDA GPU).

