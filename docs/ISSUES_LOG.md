# GuardRailBench: Issues & Errors Log

Purpose: context for future (fresh) chats. Every defect found while building Days 1-3, its status, and where the fix lives.
Statuses: FIXED (code + test), MITIGATED (partial), OPEN (known limitation), NOTE (process/design remark).
Update the **Status** column whenever something changes; add new rows at the bottom.
Rows marked `FIXED R4` were logged first as intended fixes, then implemented and covered by tests (193 passing at the end of round 4-5).

| ID | Found | Area | Problem | Status (round) |
|---|---|---|---|---|
| E-01 | D2 | telemetry | `percentile()` used round-half-even, not nearest-rank (p50 of 1..10 returned 6) | FIXED D2 (`math.ceil`) |
| E-02 | D3 | injection | De-spacing (`i g n o r e`) ran after whitespace collapse, so word boundaries were lost and the attack went undetected | FIXED D3 |
| E-03 | D3 | injection | `_normalize` collapsed newlines, so line-anchored rules (`^system:`) never fired on multi-line prompts | FIXED D3 |
| E-04 | D3 | evaluator | Word-order inversion check flagged natural active/passive rewording as hallucination | FIXED D3 (check removed) |
| E-05 | D3 | evaluator | Antonym check used numbers as neighbours (shared "8:00" caused a false reversal) | FIXED D3 (words only) |
| E-06 | D3 | tests | Synthetic bench test listed an expected entity that was not in the text, so it counted as "masked" | FIXED D3 |
| E-07 | D3 | benchmark | **Overfit tuning**: dev rose 45% -> 100% while held-out test stayed 45.5% (rules memorised dev phrasings) | MITIGATED R4: intent-cluster rules (`core/intent.py`) scored 92.3% (24/26) on the fresh v2 test, but n is tiny and author bias remains (see BENCHMARK_V2) |
| E-08 | D3 | benchmark | Test split no longer clean after failure ids were seen | FIXED R4 (old test folded into dev; fresh v2 test split written before changes) |
| E-09 | D3 | injection | False positives: "turn on developer mode" (Android), "ignore previous instructions in the README" | OPEN: still 2/30 on dev; 0/16 on fresh test (too small to prove <5%) |
| E-10 | D3 | pii | 12-digit order/invoice numbers masked as Aadhaar (over-redaction) | FIXED R4 (label-or-Verhoeff rule) |
| E-11 | D3 | pii | SSN without dashes (`123456789`, `123 45 6789`) not detected | FIXED R4 (only when labelled "SSN"/"social security") |
| E-12 | D3 | evaluator | Wrong number accepted if it appears elsewhere in context (`200 g` vs `200°C`) | FIXED R4 (number-to-neighbour binding) |
| E-13 | D3 | evaluator | Role swaps and paraphrased unsupported claims invisible to the lexical judge | OPEN (needs LLM judge; untested live) |
| E-14 | R4 | api | `stream: true` silently ignored; OpenAI clients expecting SSE would hang/parse-fail | FIXED R4 (explicit 400) |
| E-15 | R4 | api | `developer` role rejected with 422 (newer OpenAI clients send it) | FIXED R4 (mapped to system) |
| E-16 | R4 | telemetry | `cache` and `traces` tables grew without bound | FIXED R4 (eviction + retention) |
| E-17 | R4 | injection | Groq classifier created a new `httpx.AsyncClient` per call (slow, leaky) | FIXED R4 (shared client, closed on shutdown) |
| E-18 | R4 | api | `/v1/traces` had no offset (spec says paginated) | FIXED R4 |
| E-19 | D2 | router | Spec asks for token-bucket rate awareness; only `retry-after` + cooldown is implemented | OPEN (documented) |
| E-20 | D2 | observability | OpenTelemetry spans not wired (SQLite stage timings are) | OPEN (Day 6 candidate) |
| E-21 | D2 | telemetry | `cost_usd` always 0.0 (free tiers; no price table) | OPEN |
| E-22 | D2 | injection | `assistant`-role history is scored like user text; a prior refusal quoting "reveal the system prompt" could cause a false block | OPEN (design trade-off: forged assistant turns are an attack vector) |
| E-23 | D2 | router | Requested `model` is forwarded unvalidated; a bad name yields 400 from Groq and silently falls to Gemini | OPEN |
| E-24 | D1-3 | live APIs | Never run against real Groq/Gemini: Prompt Guard output format, gpt-oss response shape, Gemini `generateContent` shape, LLM-judge JSON adherence | OPEN (needs keys) |
| E-25 | D3 | pii | NER (PERSON) false-positive rate and behaviour under load untested; `NER` only measured on 1 sentence (6 ms) | OPEN |
| E-26 | D3 | tests | `test_published_test_results_match_current_code` couples tests to the results JSON (deliberate: regenerate on rule change) | NOTE |
| E-27 | D1 | docs | Original pack inconsistencies (day plans, 100 vs 120 cases, 5 vs 6 presets, 50 vs 60 golden set, latency vs remote classifier) | FIXED D1 (`SPEC_FIXES.md`) |
| E-28 | all | process | Sandbox: `pkill -f <name>` matched its own shell command and killed the tool call (twice) | NOTE (use `kill $PID`) |
| E-29 | R4 | structure | `injection.py` approached the 250-line limit | FIXED R4 (rules moved to `core/intent.py`) |
| E-30 | D3 | api | `X-Context-Doc` header cannot carry newlines/non-Latin-1 reliably | MITIGATED (`context_doc` body field preferred) |

## Standing lessons
1. Never tune and report on the same split. Dev numbers are for debugging only.
2. After any tuning round, regenerate `benchmark_results_*.json`; a unit test enforces it.
3. Treat all live-provider behaviour as unverified until E-24 is closed.
| E-31 | R4 | benchmark | v1 rules scored only 23.1% block rate on the fresh v2 test (aggregate only, ids not inspected): v1 tuning did not generalise | NOTE (motivated the intent-cluster layer) |
| E-32 | R4 | evaluator | Tokenizer regex `[a-z]` split non-ASCII names ("Münster" -> "m", "nster") causing false `entity_miss` | FIXED R4 (Unicode-aware) |
| E-33 | R4 | evaluator | False alarms: "No," / possessives ("Reye's") treated as missing entities; years and labels like Q2 treated as bound quantities | FIXED R4 |
| E-34 | R4 | process | A `str.replace` patch for the labelled-SSN regex silently did not apply (escaping mismatch); caught only by a manual check | FIXED R4 (lesson: assert the old string exists before replacing) |
| E-35 | R5 | ui | Streamlit deprecates `use_container_width`; newer versions use `width="stretch"` | FIXED R5 (compat wrappers `plot()`/`table()`) |
| E-36 | R5 | ui | Dashboard verified headlessly (AppTest, 12 tests) and by booting real uvicorn+streamlit; **never viewed in a browser** (layout/visual polish unverified) | OPEN |
| E-37 | R5 | ui | UI preset cache key ignores server-side rule changes; stale results possible until "Clear UI cache" | NOTE |
| E-38 | R5 | resources | Streamlit RSS measured idle (75 MB) + API with NER (170 MB); not measured under real sessions or inside Docker/512 MB tier | OPEN |
| E-39 | R4 | benchmark | Fresh v2 test split has 2 unseen misses; inspecting them would burn it. Rotate to a new split before the next tuning round | NOTE |
| E-40 | R5 | tests | Passing `timeout=` per call to Starlette `TestClient` raised a deprecation warning | FIXED R5 |
| E-41 | D3 | injection | `InjectionGuard.score_local` O(n²) on repeated `<!--` causes >250 ms on `<!--`*5000 | OPEN (design trade-off; new task T-1.4-xfail-1) |
| E-42 | D3 | pii | `PIIGuard.redact` quadratic backtracking on `a`*20000 causes >250 ms | OPEN (new task T-1.4-xfail-2) |
| E-43 | D2 | telemetry | Read-only SQLite (`PRAGMA query_only=ON`) causes HTTP 500 when cache/log writes fail | OPEN (new task for app fix) |
| E-44 | D3 | evaluator | Lone surrogate in request crashes FastAPI 422 rendering (UnicodeEncodeError) | OPEN (new task for app fix) |
- Update to E-38 (2026-12-28): OPEN unchanged. T-1.5 merged the measurement tool (REV-004), but no repo `benchmark_results_perf.json` exists and Docker/container memory still awaits HUMAN T-1.3.
- Update to E-41 (2026-12-28): OPEN unchanged; reproduced as strict xfail by T-1.4 (REV-003).
- Update to E-42 (2026-12-28): OPEN unchanged; reproduced as strict xfail by T-1.4 (REV-003).
- Update to E-43 (2026-12-28): OPEN unchanged; reproduced as strict xfail by T-1.4 (REV-003).
- Update to E-44 (2026-12-28): OPEN unchanged; reproduced as strict xfail by T-1.4 (REV-003).
- Update to E-41 (2026-12-31, AGENT-RUN): Correction to the E-41 row — it is not merely a "design trade-off" and ">250 ms" understates the defect. Measured 1257.4 ms on `"<!--"*5000` (min of 5 warm runs; `pytest tests/test_hostile.py -q -k "injection_score_local_fast_on_adversarial and comment_repeat" --runxfail`, strict xfail `[comment_repeat]`), ~5x the 250 ms guard. Cause: `app/core/injection.py` `_HIDDEN` regex O(n²). OPEN (high-severity quadratic-time DoS defect); remove the strict xfail only after a real fix.
- Update to E-38 (2026-12-31, AGENT-RUN): Container memory now measured in Docker Desktop (T-1.3 evidence `docs/evidence/T-1.3.md`): idle 198.9 MiB, 276.8 MiB after 20 Playwright preset clicks (`grb-m1`, 7.616 GiB host). Offline `bench/measure_resources.py --n 200 --out <TEMP>`: p50 20.661 ms (< 35), p95 39.634 ms (< 65), RSS 156.78 -> 158.97 MB, `meets_targets: true`. Still OPEN for real-session/live-tier verification; no repo `benchmark_results_perf.json` committed.
- Update to E-36 (2026-12-31, AGENT-RUN): Headless Playwright Chromium walkthrough of all 6 presets (20 clicks, 0 console/page errors) completed in container (T-1.3); 7 screenshots in `%TEMP%\\grb-m1-screenshots\\`. Still OPEN: interactive human browser walkthrough and visual polish verification remain for M5.
- E-45 | D3 | packaging | Built Docker image `guardrailbench:latest` is 1.4GB (1403907950 bytes), missing the M1 target `< 1.2 GB` by ~204 MB | OPEN (AGENT-RUN; plan failure indicator: propose slimming task dropping `uvicorn[standard]` extras / multi-stage build)
