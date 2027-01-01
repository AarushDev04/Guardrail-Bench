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

### REV-001 | 2026-12-23T18:18:11Z | T-1.1 | Split runtime and dev requirements
- Commit: `eeb5a81`
- Files: `.agent/gates/T-1.1.json` (+60/-0), `.agent/ledger.jsonl` (+1/-0), `.agent/reports/T-1.1.md` (+22/-0), `.agent/status.json` (+12/-0), `requirements-dev.txt` (+5/-0), `requirements.txt` (+2/-3), `tests/test_packaging.py` (+119/-0)
- Gate: PASS (237 tests) | auditor PASS (model deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 0
- Summary: - `requirements.txt` now contains only runtime pins, adds `pandas>=2.2,<3`, and removes `pytest`/`pytest-cov`; every non-comment line is a bounded `name>=X,<Y` pin and the spaCy model comment is kept. - `requirements-dev.txt` starts with `-r requirements.txt` and adds `pytest>=8,<9` and `pytest-cov>=5,<6`; comments note that test imports such as `httpx` (TestClient) and `streamlit.testing` come fr

### REV-002 | 2026-12-25T18:37:39Z | T-1.2 | Dockerfile, .dockerignore, start.sh (static-verified)
- Commit: `cfba5c0`
- Files: `.agent/reports/T-1.2.md` (+24/-0), `.dockerignore` (+17/-0), `Dockerfile` (+31/-0), `start.sh` (+40/-0), `tests/test_docker_static.py` (+164/-0)
- Gate: PASS (279 tests) | auditor PASS (model deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 1
- Summary: Added `Dockerfile` (python:3.11-slim base, non-root `appuser` created with `useradd`, pip requirements install, pinned `en_core_web_sm-3.8.0` wheel URL, EXPOSE 7860, HEALTHCHECK against `/_stcore/health`, ENV PYTHONUNBUFFERED=1, CMD bash start.sh). Added `.dockerignore` excluding git, tests, docs, agent/opencode/scripts, caches, databases, .env, .venv and zips. Added `start.sh` to launch one uvico

### REV-003 | 2026-12-28T16:27:22Z | T-1.4 | Hostile-input and failsafe test suite
- Commit: `82efec9`
- Files: `.agent/reports/T-1.4.md` (+27/-0), `tests/test_hostile.py` (+195/-0)
- Gate: PASS (279 tests) | auditor PASS (model opencode/deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 2
- Summary: Created `tests/test_hostile.py` using the in-process FastAPI `TestClient` and mocked upstream from `tests/test_proxy_e2e.py`. It covers oversized 100 KB / 1 MB bodies, deeply nested JSON, null bytes / 10k-emoji / lone-surrogate payloads, 20-thread x 5-request 429 concurrency, malformed upstream 200 responses (invalid JSON, empty choices, HTML), read-only SQLite mid-run, and 250 ms regex-time guard

### REV-004 | 2026-12-28T16:56:31Z | T-1.5 | Resource and latency measurement tool
- Commit: `00d2b16`
- Files: `.agent/reports/T-1.5.md` (+34/-0), `bench/__init__.py` (+1/-0), `bench/measure_resources.py` (+231/-0), `tests/test_measure.py` (+118/-0)
- Gate: PASS (283 tests) | auditor PASS (model deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 1
- Summary: Created `bench/__init__.py`, `bench/measure_resources.py` and `tests/test_measure.py`. `measure_resources.py` starts `uvicorn app.main:app` in a subprocess on a free port with blanked API keys and a temp `DB_PATH`, waits for `/health`, sends N mixed benign/PII/injection requests, and summarises `guardrail_meta.proxy_overhead_ms`. Pure helpers `percentile`, `summarise`, `parse_ps_output`, `meets_ta

### REV-005 | 2026-12-28T17:17:56Z | T-1.6 | README with auto-generated results table
- Commit: `64bea2d`
- Files: `.agent/reports/T-1.6.md` (+22/-0), `README.md` (+77/-0), `bench/render_readme_table.py` (+100/-0), `tests/test_readme.py` (+193/-0)
- Gate: PASS (299 tests) | auditor PASS (model deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 0
- Summary: Created `bench/render_readme_table.py` with `load_json`, `_perf_rows`, `render_table`, `render_from_files`, `replace_block`, `update_readme` and the `--write` CLI entrypoint `main`. It renders `benchmark_results_test.json` through `app.bench.to_markdown`, appends optional rows from `benchmark_results_perf.json` when that file exists, prints the markdown table, and with `--write` replaces only the 

### REV-006 | 2026-12-31T08:40:40Z | T-1.7 | Scribe: record M1 in the Bible and issues log
- Commit: `ada810d`
- Files: `.agent/reports/T-1.7.md` (+20/-0), `docs/ISSUES_LOG.md` (+5/-0), `docs/PROJECT_BIBLE.md` (+25/-0)
- Gate: PASS (299 tests) | auditor PASS (model opencode/muse-ember-1.1-free); master PASS (model opencode/big-pickle); rework cycles: 0
- Summary: - `docs/PROJECT_BIBLE.md`: appended decisions D-024..D-029 in section 4 (requirements split T-1.1/REV-001; Docker `DB_PATH` T-1.2/REV-002; strict xfail for E-41..E-44 and `perf_counter()` min-of-5 timing T-1.4/REV-003; blanked keys/temp DB in measurement subprocess T-1.5/REV-004; generated README results block T-1.6/REV-005), an M1 round row in section 5 (299 tests from `.agent/state.json`), chall

### REV-007 | 2027-01-01T06:53:46Z | T-1.3 | Docker build and run smoke (AGENT-RUN)
- Commit: `fd8d5f2`
- Files: `.agent/reports/T-1.3.md` (+31/-0), `docs/evidence/T-1.3.md` (+39/-0)
- Gate: PASS (300 tests) | auditor PASS (model opencode/deepseek-v4.1-flash-free); master PASS (model opencode/big-pickle); rework cycles: 1
- Summary: Added `docs/evidence/T-1.3.md` with AGENT-RUN Docker build, run, health, memory, Playwright preset walkthrough, log scan and DB_PATH writability evidence for the `guardrailbench` image. No application code, tests or config were changed.
