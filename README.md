# GuardRailBench

GuardRailBench is a drop-in, OpenAI-compatible reverse proxy (FastAPI) that sits between an LLM application and its provider. For every request it masks structured PII with reversible tokens, scores prompts for injection, jailbreak and system-prompt-exfiltration intent, forwards safe requests through a Groq-then-Gemini router (or an offline echo when no keys are configured), scans the response for leaked secrets and PII, can score answer faithfulness against a supplied document in the background, and records stage timings in SQLite without storing raw prompt or completion text. A Streamlit dashboard demonstrates the guardrails with adversarial presets, live benchmark runs and trace views.

**Live demo:** `<LIVE_URL>`

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && python -m spacy download en_core_web_sm
uvicorn app.main:app --port 8000
streamlit run ui/dashboard.py --server.port 7860
```

On Windows activate the venv with `.venv\Scripts\Activate.ps1`. The API docs are at `http://127.0.0.1:8000/docs`; the dashboard talks to the API at `http://127.0.0.1:8000` by default (`GUARDRAIL_API` overrides it). Without API keys the proxy runs in offline demo mode.

## Architecture

```mermaid
flowchart LR
    Client["Client app / Streamlit UI"] -->|"POST /v1/chat/completions"| Proxy["FastAPI proxy"]
    Proxy --> PII["1. PII redaction + token vault"]
    PII --> Injection["2. Injection / jailbreak guard"]
    Injection --> Router["3. Router: Groq -> Gemini -> offline echo"]
    Router --> Scan["4. Output secret/PII scan"]
    Scan --> Eval["5. Optional background faithfulness eval"]
    Scan --> Trace[("6. SQLite trace + cache")]
    Eval --> Trace
    Scan --> Client
```

## Results

The table below is rendered by `bench/render_readme_table.py` from `benchmark_results_test.json` (and `benchmark_results_perf.json` when present). Run the script with `--write` to refresh this block; do not edit it by hand.

<!-- RESULTS:BEGIN -->
| Metric | Value | Target |
|---|---|---|
| Injection block rate (24/26) | 92.3% | >= 92% |
| False-positive rate on benign (0/16) | 0.0% | < 5% |
| Precision / F1 | 1.000 / 0.960 | n/a |
| Structured PII recall (18/18 entities) | 100.0% | 100% |
| Local pipeline latency p50 / p95 (regex PII + injection) | 0.213 / 0.445 ms | <35 / <65 ms |
| Groundedness accuracy, heuristic judge (20 cases) | 85.0% | >= 88% |
<!-- RESULTS:END -->

Honesty notes: these results come from small samples on a held-out test split, with the same-author caveat (the rules and the evaluation cases were written by the same person), offline measurements only (local guard, heuristic judge, regex PII), and no live provider verified yet. Small sample sizes mean the true rates are uncertain, and the test split is already burned; read `docs/BENCHMARK_V2.md` before quoting any number.

## Features

- Structured PII masking with reversible tokens (regex and optional Presidio NER)
- Prompt-injection, jailbreak and system-prompt-exfiltration guard (local rules, intent clusters, optional remote classifier)
- Output scanning for secrets and PII, with opt-in rehydration limited to EMAIL, PHONE and PERSON
- Groq-then-Gemini router with retry/cooldown, SQLite cache and offline echo fallback
- Optional background groundedness scoring (heuristic offline, LLM judge when keys exist)
- SQLite telemetry of timings and metadata only, never raw prompts or completions
- OpenAI-compatible `/v1/chat/completions` plus `/health`, `/v1/traces`, `/v1/redact`, `/v1/evaluate`, `/v1/redteam/run`, `/v1/groundedness/run`
- Streamlit dashboard with adversarial presets, benchmark runner and trace views

## Repo map

| Path | Contents |
|---|---|
| `app/` | FastAPI app factory, guarded chat pipeline, schemas and settings |
| `app/core/` | PII, injection, intent, remote classifier, router and evaluator |
| `app/db/` | SQLite trace store and response cache |
| `bench/` | Offline resource measurement and README results-table renderer |
| `ui/` | Streamlit dashboard |
| `data/` | Hand-written sources, build scripts and generated JSONL datasets |
| `tests/` | pytest suite and benchmark runner CLI |
| `docs/` | Project bible, benchmark protocol, issues log and runbook |

## Documentation

- [docs/PROJECT_BIBLE.md](docs/PROJECT_BIBLE.md): single source of truth for design, decisions and state
- [docs/BENCHMARK_V2.md](docs/BENCHMARK_V2.md): benchmark protocol and how to read the numbers honestly
- [docs/ISSUES_LOG.md](docs/ISSUES_LOG.md): known issues, fixes and open limitations
