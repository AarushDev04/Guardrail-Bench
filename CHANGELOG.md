# Changelog
Format: Keep a Changelog. Entries under [Unreleased] are added by `scripts/commit_task.py`; `scripts/milestone.py` cuts releases.

## [Unreleased]

## [0.6.0] - 2027-01-01 (M1)
- T-1.7: Bible updated for M1 (REV-006)
- T-1.6: README with auto-generated results table (REV-005)
- T-1.5: Resource/latency measurement tool (REV-004)
- T-1.4: Hostile-input and failsafe tests (REV-003)
- T-1.2: Added Dockerfile, .dockerignore and start.sh (REV-002)
- T-1.1: Split runtime/dev requirements with bounded version ranges (REV-001)

## [0.5.0] - 2026-12-19 (handoff baseline: Day 1 through Round 5)
- Guarded proxy: regex + Presidio PII redaction with reversible vault, injection guard (rules, intent clusters, obfuscation decoding, optional Prompt Guard), Groq/Gemini/offline router with retry, cooldown and cache, output scan, background faithfulness eval, SQLite telemetry.
- Endpoints: chat completions, traces (offset), health, redteam/groundedness benchmark, evaluate, redact.
- Datasets: 176 red-team and 80 groundedness cases (v1 = dev, v2 = test) and the dev/test protocol.
- Streamlit dashboard with six presets, benchmark and trace tabs; 193 tests.
- opencode multi-agent harness (agents, gates, task cards, Bible).

## [0.4.0] - 2026-12-07 (Round 5): Streamlit dashboard, headless UI tests
## [0.3.5] - 2026-12-07 (Round 4): intent-cluster rules, fresh v2 split, 40-item issue log, API fixes
## [0.3.0] - 2026-12-06 (Day 3): evaluator, datasets, benchmark tooling
## [0.2.0] - 2026-12-06 (Day 2): schemas, telemetry, router, pipeline, FastAPI app
## [0.1.0] - 2026-12-06 (Day 1): config, PII guard, injection guard, unit tests
