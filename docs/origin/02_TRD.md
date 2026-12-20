# Technical Requirements Document (TRD): GuardRailBench

## 1. Technology Stack & Justification
- **Core Stack:** Python 3.11, FastAPI, Microsoft Presidio (en_core_web_sm), Groq API (meta-llama/llama-prompt-guard-2-86m + openai/gpt-oss-20b) + Gemini Flash fallback, SQLite (WAL mode), OpenTelemetry SDK, Streamlit UI, Docker, pytest
- **Why This Stack:** Eliminates multi-service DevOps overhead while preserving strict API separation (FastAPI backend + Streamlit frontend inside a single lightweight container), deterministic Python typing (`pydantic` v2), and zero-cost cloud portability.

## 2. System Architecture (HLD & LLD)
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

## 3. Data & Benchmark Specification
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

## 4. API Specification & Contracts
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

## 5. Free-Tier Rate Limit & Resource Management (2026 Constraints)
- **LLM API Strategy (Groq + Google AI Studio Fallback):**
  - Free-tier Groq models (e.g., `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `meta-llama/llama-prompt-guard-2-86m`) enforce per-minute token caps (TPM ~8,000 on general models) and daily request caps (RPD ~1,000 on general models, ~14,400 on Prompt Guard 2).
  - **Mitigation 1 (Prompt Compression):** Keep system prompts and schemas concise (<450 tokens) to maximize requests per minute under the 8K TPM ceiling.
  - **Mitigation 2 (Deterministic Cache):** Hash `(model + normalized_prompt + parameters)` in SQLite/memory so repeated CTO clicks on preset buttons return in <5ms with zero API quota consumption.
  - **Mitigation 3 (Automatic Fallback):** On HTTP `429` or timeout >8s, `LLMRouter` inspects `retry-after` and seamlessly fails over to Google AI Studio (`gemini-2.5-flash` free tier) or deterministic offline fallback.
- **Memory & CPU Budget:**
  - Single-worker `uvicorn` (`--workers 1`) + single-process `streamlit` keeps total RSS memory under **450 MB**, allowing deployment even on strict 512 MB–1 GB free container tiers (Render / Koyeb / Cloud Run) as well as 16 GB Hugging Face Spaces.

## 6. Security, Testing & Quality Assurance
- **Unit & Integration Tests (`pytest`):** Minimum 80% coverage across core guardrails, solvers/models, and FastAPI endpoints.
- **Secret Hygiene:** All keys (`GROQ_API_KEY`, `GEMINI_API_KEY`) loaded exclusively via environment variables (`pydantic-settings`), never hardcoded or logged in traces.
- **Input Sanitization:** Strict Pydantic payload validation (`max_length` bounds on strings, numeric range checks on simulation/budget sliders).
