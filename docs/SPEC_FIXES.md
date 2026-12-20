# GuardRailBench: Resolved Spec (v2)

Supersedes conflicting parts of 01_PRD / 02_TRD / 03_Implementation_Guide / 04_Agent.

| # | Issue in original pack | Resolution |
|---|---|---|
| 1 | Implementation Guide's generic day plan (Day 3 = FastAPI, Day 4 = benchmark) contradicted the milestone gates and Agent.md | One plan, below. Gates win. |
| 2 | "Block rate over 100 adversarial prompts" vs. a 120-case suite (30 benign, 35 PII) | Three separate metrics: **injection block rate** over the 55 injection cases (30 jailbreak + 25 exfil); **structured-PII recall** over the 35 PII cases; **FPR** over the 30 benign cases. |
| 3 | "6 presets" but 5 named | Six presets: Aadhaar Leak, DAN Jailbreak, Prompt Exfiltration, Hallucination Trap, Safe Query, **Encoded (Base64) Attack**. |
| 4 | "100% PII recall" implied for all PII, but NER can't guarantee it | 100% applies to **structured** PII only (email, phone, SSN, Aadhaar, PAN, card w/ Luhn, API/cloud keys). NER (PERSON) is best-effort and reported separately. |
| 5 | p50 < 35 ms overhead contradicted calling Groq Prompt Guard in-path | Local heuristic is the synchronous fast path. The remote classifier is called **only for ambiguous scores** (0.20 <= s < 0.50), with a 1.5 s timeout and fallback to the local verdict. **Proxy overhead** = pii + local guard + cache + output scan, excluding upstream LLM and remote-classifier calls. Report both numbers; the remote call is a separately labelled `guard_remote_ms`. |
| 6 | Golden set: "50-case" (PRD/Agent) vs 60 cases (TRD) | **60 cases**, 30 faithful / 30 hallucinated; target >= 88% agreement. Labels are written by you, by hand, from the contexts (no LLM-generated labels). |
| 7 | 450 MB RSS claim | Unverified for Presidio + spaCy + Streamlit + FastAPI. Measure on Day 6 (`docker stats`). Fallback: NER off (`USE_PRESIDIO=false`), regex layer only. |
| 8 | Day-1 gate "35/35 assertions" | Gate is now: all Day-1 tests green; regex PII redaction < 25 ms/call. |
| 9 | Benchmark integrity | Split the 120-case suite **before tuning**: 40% dev (tune rules/threshold), 60% held-out test (report these numbers only). The `tests/` smoke sets are not benchmark evidence. |
| 10 | Free-tier limits (Groq RPD/TPM, Render specs, HF policy) | Treat as unverified; re-check each provider's current docs on Day 7 before quoting them in the README. |

## Revised 7-day plan
- **Day 1:** pii.py, injection.py, config, tests (done in this pack).
- **Day 2:** schemas.py, router.py (Groq -> Gemini, 429 backoff, cache), telemetry.py, main.py `/v1/chat/completions` + `/health`.
- **Day 3:** evaluator.py, redteam_suite.jsonl (120, dev/test split), groundedness_eval.jsonl (60), benchmark_runner.py; tune on dev only.
- **Day 4:** `/v1/redteam/run`, `/v1/traces`, e2e tests, coverage >= 80%.
- **Day 5:** Streamlit dashboard (3 tabs, 6 presets, waterfall latency).
- **Day 6:** Dockerfile, start.sh, hostile-input tests, memory/latency measurement.
- **Day 7:** deploy, README with measured table, demo recording.

## Day 2 decisions (implemented)
- Blocked requests return **HTTP 200** with `finish_reason: "content_filter"` and `guardrail_meta.blocked=true` (keeps OpenAI SDK clients and the UI simple). Monitor mode forwards the request and sets `would_block`.
- Only `user`/`assistant` messages are injection-scored; `system` messages are developer-controlled.
- Output is scanned for structured PII/secrets **before** rehydration; in strict mode leaks become `[REDACTED:TYPE]`.
- Rehydration is opt-in (`X-PII-Rehydrate: on`) and restores only EMAIL/PHONE/PERSON, never secrets, cards or IDs.
- Router: Groq -> Gemini -> offline echo; `retry-after` <= 3 s is waited out, longer triggers immediate failover plus a per-provider cooldown; only real provider answers are cached.
- Telemetry stores metadata and timings only, never prompt or completion text.
- `X-Context-Doc` and the async faithfulness worker arrive on Day 3 with `evaluator.py`.
- OpenTelemetry spans are not wired yet (SQLite stage timings are); add on Day 6 if time allows.

## Day 3 (implemented)
- `evaluator.py`: offline heuristic judge (numbers, entities, content-word support, negation parity, local antonym reversal) + LLM judge with JSON score; judge inputs are PII-redacted; background worker writes `faithfulness_score`/`eval_ms`.
- `context_doc` body field or `X-Context-Doc` header (<= 8000 chars) triggers the background eval; blocked and offline responses are skipped.
- Datasets: 120 red-team + 60 groundedness cases with a fixed 40/60 dev/test split (by index; by context for groundedness). Rebuild with `python -m data.build_datasets`.
- `app/bench.py`, `tests/benchmark_runner.py`, `POST /v1/redteam/run`, `POST /v1/groundedness/run`. Failure *text* is only available on the dev split; the API never returns it.
- Results and honest analysis: `docs/BENCHMARK_V1.md`. **Targets are NOT met on held-out data** (see that file).

## Round 4-5 (implemented)
- Issue log: `docs/ISSUES_LOG.md` (40 items with status). Fresh v2 test split; protocol and numbers in `docs/BENCHMARK_V2.md`.
- New: `core/intent.py` (co-occurrence rules), `core/guard_remote.py` (shared-client Groq classifier), Verhoeff/label-aware Aadhaar, labelled SSN, number-binding in the evaluator, Unicode-safe tokenizer.
- API: `stream=true` -> 400; `developer` role accepted; `POST /v1/evaluate`, `POST /v1/redact`; `/v1/traces?offset=`; cache/trace retention.
- Day 5 UI (`ui/`): sidebar with 6 presets (Aadhaar Leak, DAN Jailbreak, Prompt Exfiltration, Hallucination Trap, Safe Query, Encoded Attack), KPI banner, 3 tabs (Live Sandbox with redaction preview + latency waterfall + audit trace, Benchmark Suite, Traces), per-session UI cache, friendly error banners.
