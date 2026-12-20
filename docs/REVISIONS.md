# Revision history

Two kinds of entries:
- `HIST-*`: written by hand at handoff to summarise rounds that happened before git history existed (no diffs were captured then; the narrative is in docs/PROJECT_BIBLE.md section 5).
- `REV-###`: appended automatically by `scripts/commit_task.py` for every merged task (commit hash, files with +/- counts, gate result, audit verdicts, rework count, summary). Never edit these by hand.

### HIST-1 | 2026-12-06 | Day 1 | 93 tests
- Added config, PII guard (regex + Presidio NER), injection guard (rules + obfuscation decoding), unit tests. Fixed on the way: none logged.
### HIST-2 | 2026-12-06 | Day 2 | 123 tests
- Added schemas, telemetry store, LLM router, pipeline service, FastAPI app. Fixed: percentile off-by-one (E-01).
### HIST-3 | 2026-12-06 | Day 3 | 151 tests
- Added evaluator, datasets v1 (120 + 60), benchmark module and runner, endpoints. Result: held-out injection block 45.5% (C-01). Fixed: E-02 to E-06.
### HIST-4 | 2026-12-07 | Round 4 | 181 tests
- Issue log; fresh v2 split; intent-cluster rules; Verhoeff/label Aadhaar; labelled SSN; number-binding judge; stream 400; developer role; retention; shared Groq client; evaluate/redact endpoints. Fresh-test block rate 92.3% (n=26).
### HIST-5 | 2026-12-07 | Round 5 | 193 tests
- Streamlit dashboard, presets, charts, API client, headless UI tests, boot smoke of real processes.
### HIST-6 | 2026-12-19 | Handoff | baseline
- Harness added (agents, gates, task cards, Bible, plan). First commit of the repository: `r0 baseline`, tag `v0.5.0`.
