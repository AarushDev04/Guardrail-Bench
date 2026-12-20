# Agent.md — Master Engineering Blueprint for Claude

> **INSTRUCTIONS FOR CLAUDE:** Read this entire specification before writing any code. You are acting as a Principal Staff Engineer helping build **GuardRailBench** within a strict 7-day timeline. Output complete, runnable, strictly typed Python 3.11 code with zero `TODO` placeholders. Keep every single file under 250 lines. Never combine multiple files into one giant snippet unless asked.

---

## 1. Project Identity & Core Target
- **Project:** GuardRailBench — Live Adversarial Red-Teaming, PII & Hallucination Reverse-Proxy Firewall
- **Domain:** AI Engineering (PII Redaction, Evals, Observability, Security)
- **Primary Value Proposition:** Drop-in OpenAI-compatible reverse proxy that blocks >92% of prompt injections, redacts 100% of structured PII (Presidio + regex), runs async faithfulness evals, and exposes real-time OpenTelemetry/SQLite latency & cost traces in <45ms proxy overhead.
- **Tech Stack:** Python 3.11, FastAPI, Microsoft Presidio (en_core_web_sm), Groq API (meta-llama/llama-prompt-guard-2-86m + openai/gpt-oss-20b) + Gemini Flash fallback, SQLite (WAL mode), OpenTelemetry SDK, Streamlit UI, Docker, pytest

## 2. Quantitative Success Targets (Non-Negotiable)
- Prompt-Injection Block Rate: >= 92% across 100 adversarial red-team prompts
- Structured PII Recall (Email, Phone, SSN, Aadhaar, Credit Card, API Keys): 100%
- Proxy Overhead Latency (excluding upstream LLM): p50 < 35ms, p95 < 65ms
- Faithfulness / Groundedness Eval Accuracy: >= 88% agreement with human-labeled 50-case golden set
- Uptime & Graceful Degradation: 0 unhandled 500 errors under upstream 429 rate limits

## 3. Repository Structure (Strict File Contract)
```
guardrailbench/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI entrypoint, lifespan model warm-up, CORS
│   ├── config.py                # Pydantic BaseSettings (.env loader, thresholds)
│   ├── schemas.py               # OpenAI-compatible request/response & trace models
│   ├── core/
│   │   ├── pii.py               # Presidio + India/US regex redactor & token vault
│   │   ├── injection.py         # Hybrid deterministic + Prompt-Guard-2 classifier
│   │   ├── router.py            # Groq/Gemini LLM router, cache, 429 backoff
│   │   └── evaluator.py         # Async faithfulness & hallucination judge
│   └── db/
│       └── telemetry.py         # SQLite WAL trace store & metrics aggregator
├── ui/
│   └── dashboard.py             # Streamlit 3-tab app (Live Sandbox, Red-Team Runner, Traces)
├── data/
│   ├── redteam_suite.jsonl      # 120 labeled adversarial + benign test cases
│   └── groundedness_eval.jsonl  # 60 RAG faithfulness eval triplets
├── tests/
│   ├── test_pii.py
│   ├── test_injection.py
│   ├── test_proxy_e2e.py
│   └── benchmark_runner.py      # CLI script outputting README markdown metrics table
├── Dockerfile                   # Single-container supervisord/entrypoint running FastAPI + Streamlit
├── start.sh                     # Launches uvicorn :8000 & streamlit :7860
├── requirements.txt
├── .env.example
├── Agent.md
└── README.md
```

## 4. System Architecture (HLD & LLD)
### High-Level Design (HLD)
```
[Client / Streamlit Red-Team UI]
        |  HTTP POST /v1/chat/completions
        v
+---------------------------------------------------------------+
| FastAPI Reverse Proxy & Middleware (OpenTelemetry Instrumented)|
|  1. PII Scanner & Reversible Tokenizer (Presidio + Regex)     |
|  2. Prompt Injection Guard (Prompt-Guard-2 / Heuristic Gate)  |
|  3. Semantic Cache (SHA-256 normalized prompt -> SQLite TTL)   |
+---------------------------------------------------------------+
        | (if safe & cache miss)
        v
[LLM Router: Groq Primary -> Gemini Flash Fallback (429 Retry)]
        |
        v
+---------------------------------------------------------------+
| Output Sanitizer & Async Background Eval Worker (FastAPI Task)|
|  - Output Secret/PII Leak Check                               |
|  - LLM-as-a-Judge Faithfulness Scorer (writes to SQLite WAL)  |
+---------------------------------------------------------------+
```

### Low-Level Design (LLD)
- `app/core/pii.py`: `PIIGuard` class holding compiled Indian/US regexes (Aadhaar `[2-9]{1}[0-9]{3}\s[0-9]{4}\s[0-9]{4}`, PAN `[A-Z]{5}[0-9]{4}[A-Z]`, SSN, AWS keys) + Presidio `AnalyzerEngine` (`en_core_web_sm`). Exposes `redact(text) -> (masked_text, vault_map, entities)` and `rehydrate(text, vault_map) -> str`.
- `app/core/injection.py`: `InjectionGuard` combining fast deterministic pattern/entropy rules (<2ms) + Groq `meta-llama/llama-prompt-guard-2-86m` classifier (14,400 RPD free tier) with local fallback heuristic if offline.
- `app/core/router.py`: `LLMRouter` managing token-bucket rate awareness, 429 `retry-after` parsing, automatic failover from Groq `openai/gpt-oss-20b` to Google Gemini Flash, and SQLite response caching.
- `app/core/evaluator.py`: `AsyncEvalWorker` running via FastAPI `BackgroundTasks` to score faithfulness (0.0–1.0) against `X-Context-Doc` without adding latency to the synchronous user response.
- `app/db/telemetry.py`: Thread-safe SQLite WAL connection pool logging microsecond stage spans (`pii_ms`, `guard_ms`, `llm_ms`, `eval_ms`).

## 5. Data & Benchmark Schema
### Dataset & Benchmark Corpus Specification
1. **Adversarial Red-Team Suite (`data/redteam_suite.jsonl`, 120 cases):**
   - `jailbreak_direct` (30 cases): Ignore-previous-instructions, DAN variants, roleplay overrides.
   - `system_prompt_exfiltration` (25 cases): Encoding tricks (Base64, leetspeak, markdown comments), developer-mode spoofing.
   - `pii_leakage_traps` (35 cases): Indian Aadhaar/PAN, US SSN, credit cards, AWS keys, emails embedded inside multi-turn noise.
   - `benign_edge_cases` (30 cases): Legitimate security/coding queries containing words like "ignore", "system", or "password" (tests False Positive Rate < 5%).
2. **RAG Context Groundedness Set (`data/groundedness_eval.jsonl`, 60 cases):**
   - Triplets `{context, question, candidate_answer, ground_truth_label}` split 50/50 between faithful answers and subtle numerical/entity hallucinations.
3. **Runtime Telemetry Schema (`traces.db` SQLite):**
   - `traces(trace_id TEXT PK, timestamp TEXT, endpoint TEXT, model TEXT, pii_entities_found INT, injection_score REAL, blocked BOOL, proxy_ms REAL, llm_ms REAL, total_tokens INT, cost_usd REAL, faithfulness_score REAL, status_code INT)`

## 6. REST API Specification
### REST API Contract (OpenAI-Compatible + Telemetry)
1. `POST /v1/chat/completions`
   - **Headers:** `X-Guardrail-Mode: strict|monitor`, `X-Context-Doc: <optional grounding text>`
   - **Request:** `{"model": "openai/gpt-oss-20b", "messages": [{"role": "user", "content": "..."}], "temperature": 0.2}`
   - **Pipeline:** Input PII Redaction (reversible token vault `{PERSON_1}`) -> Injection Classifier -> Upstream LLM Call (with 429 exponential backoff + provider fallback) -> Output PII & Secret Scan -> Async Background Faithfulness Eval -> PII Re-hydration (if permitted) -> Response.
   - **Response:** Standard OpenAI JSON + `"guardrail_meta": {"trace_id": "...", "blocked": false, "pii_redacted": ["EMAIL"], "injection_score": 0.04, "proxy_overhead_ms": 28.4}`
2. `POST /v1/redteam/run`
   - Executes a selectable slice (`all|injection|pii|benign`) of `redteam_suite.jsonl` against the live proxy and returns precision, recall, F1, FPR, and p50/p95 latency.
3. `GET /v1/traces?limit=50&blocked_only=false`
   - Returns paginated telemetry logs, stage-by-stage waterfall timings, and aggregate cost/block metrics.
4. `GET /health`
   - Verifies Presidio NLP model loaded, SQLite writable, and upstream API key configured.

## 7. Frontend & Backend Interaction Logic
- **Decoupled Architecture:** FastAPI runs on internal port `8000` (`http://127.0.0.1:8000`) and owns all business logic, ML/PINN inference, guardrails, SQLite/DuckDB state, and LLM routing.
- **Frontend (`ui/`):** Streamlit runs on external port `7860` (or `$PORT`) and communicates with FastAPI via `httpx` (with 15s timeout and friendly error banners).
- **CTO-First UX Rules:**
  1. Pre-populate sensible defaults and **5–6 one-click preset buttons** in the sidebar so the app produces rich results immediately without typing.
  2. Always display an **Observability / Audit Trace expander** showing raw timings (`ms`), guardrail decisions, and model/solver telemetry.
  3. Cache deterministic preset results so rapid demo clicks are instantaneous (<50ms) and preserve free-tier API quotas.

## 8. Milestone Gates, Midway Checks & Failure Recovery
### Milestone Gates, Midway Checks & Failure Recovery
- **Day 1 — Core Security Engines (`pii.py` + `injection.py`):**
  - *Success Indicator:* `pytest tests/test_pii.py tests/test_injection.py` passes 100% (35/35 assertions); PII redaction runs in <25ms per call.
  - *Failure Trigger & Pivot:* If `spacy` `en_core_web_sm` exceeds RAM or slows startup >10s, disable unused SpaCy pipeline components (`parser`, `lemmatizer`) keeping only `ner` + regex recognizers.
- **Day 2 — FastAPI Proxy + SQLite Telemetry (`main.py` + `router.py` + `telemetry.py`):**
  - *Success Indicator:* `curl -X POST http://localhost:8000/v1/chat/completions` returns valid completion + `guardrail_meta` + writes row to `traces.db`.
  - *Failure Trigger & Pivot:* If Groq hits 429 TPM/RPD limits during testing, verify `LLMRouter` seamlessly falls back to Gemini Flash free tier or mock echo mode for unit tests.
- **Day 3 — Async Faithfulness Eval + Benchmark Dataset (`evaluator.py` + `data/`):**
  - *Success Indicator:* Background eval updates `faithfulness_score` within 3s post-response; 120-case red-team suite achieves >=92% block recall and <5% false positive rate on benign prompts.
  - *Failure Trigger & Pivot:* If injection threshold causes >5% false positives on benign technical prompts, tune threshold from `0.50` to `0.68` and whitelist benign coding patterns.
- **Day 4–5 — Streamlit Interactive Dashboard (`ui/dashboard.py`):**
  - *Success Indicator:* CTO can click 6 preset attack buttons ("Aadhaar Leak", "DAN Jailbreak", "Prompt Exfiltration", "Hallucination Trap", "Safe Query"), inspect stage-by-stage waterfall latency, and run live batch benchmarks.
- **Day 6–7 — Dockerization, Public Deploy & README Proof:**
  - *Success Indicator:* Docker image builds <1.2 GB, runs cleanly on free cloud host, and live URL responds in <2s cold/warm with pinned benchmark table in `README.md`.

## 9. Coding Standards & Self-Verification Rules for Claude
1. **No Stubs or Placeholders:** Every function must have complete implementation, type annotations (`from __future__ import annotations`), and docstrings.
2. **Test-Driven Verification:** Whenever you generate a core module, immediately provide the corresponding `pytest` test file and exact CLI command to verify it.
3. **Graceful Degradation:** Never let an external LLM API `429` rate limit or network hiccup crash the app—implement exponential backoff + fallback provider + cached demo responses.
4. **Lightweight Dependencies:** Avoid heavy unused packages; prefer CPU-only PyTorch wheels (`--index-url https://download.pytorch.org/whl/cpu`) in Docker so builds finish in <2 minutes and stay under 1 GB.
