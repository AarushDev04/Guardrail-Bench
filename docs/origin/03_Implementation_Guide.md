# 7-Day Implementation Guide: GuardRailBench

## How to Build This in 7 Days Using Claude (Free Plan Only)
Claude's free plan has finite message quotas and context windows. Follow this **Context-Budget Protocol** so you never waste prompts or hit context truncation:
1. **Never paste entire repositories.** Build one module at a time using the exact repository tree below.
2. **Start a fresh Claude chat per major module** (Chat 1: Core Engine & Tests, Chat 2: FastAPI Backend, Chat 3: Streamlit UI, Chat 4: Docker & Deployment).
3. **Feed `Agent.md` as the first message** in every new chat so Claude immediately knows the exact schemas, constraints, and file contracts without re-explaining.
4. **Verify locally after every single file** using `pytest` before asking Claude for the next file.

---

## Step-by-Step Day-by-Day Execution Plan

### Day 1: Repository Scaffold, Environment & Data/Physics/Security Foundation
1. Create the directory structure matching `04_Agent.md` and initialize a Python 3.11 virtual environment:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/Mac: source .venv/bin/activate
   pip install --upgrade pip
   ```
2. Generate `requirements.txt` with pinned major versions and install dependencies.
3. Build the foundational data/dataset/solver/guardrail module first (zero LLM calls yet) and write its unit test file.
4. **Day 1 Exit Check:** Run `pytest` on your Day 1 unit tests—must be 100% green before touching APIs or UI.

### Day 2: Core Engine & Modeling / Agent Pipeline
1. Implement the primary algorithmic core (ML/PINN training script on free Colab T4 if applicable, or LangGraph/Uplift/Proxy core).
2. Keep prompts/configs modular in `config.py` or `prompts.py` (<150 lines).
3. **Day 2 Exit Check:** Run an end-to-end CLI smoke test verifying deterministic outputs and logging baseline metrics.

### Day 3: FastAPI Backend, Caching & Rate-Limit Resilience
1. Implement `app/schemas.py` and `app/main.py` exposing all endpoints defined in `02_TRD.md`.
2. Add SQLite/in-memory caching for preset queries and 429 fallback handling so live demos never fail under rate limits.
3. **Day 3 Exit Check:** Start `uvicorn app.main:app --reload` and verify `/health` and primary `POST` endpoints via `curl` or `pytest` (`TestClient`).

### Day 4: Evaluation Benchmark Harness & Golden Dataset
1. Finalize the benchmark dataset (`data/`) and implement the automated evaluation runner (`tests/run_benchmark.py` or `benchmark_runner.py`).
2. Run the full benchmark locally and save the output metrics table (e.g., `benchmark_results.json`).
3. **Day 4 Exit Check:** Confirm your system beats baseline targets defined in `01_PRD.md`.

### Day 5: High-Signal Streamlit + Plotly UI
1. Build `ui/` to consume your FastAPI endpoints (or cleanly import core functions with shared cache).
2. Design the layout specifically for a **30-second CTO walkthrough**:
   - **Top Banner:** Live KPI metric cards (Accuracy/Lift/Speedup, Latency ms, Guardrail/Verification Status).
   - **Left Sidebar:** 5–6 one-click Preset Buttons (including edge-case/adversarial traps) + custom parameter controls.
   - **Main Area:** Interactive Plotly charts + transparent Execution Trace / Step-by-Step Audit Log.
   - **Second Tab:** Live Benchmark Suite Runner showing real evaluation metrics.

### Day 6: End-to-End Integration, Edge-Case Hardening & Docker Build
1. Test all presets and hostile/malformed inputs (empty strings, extreme numbers, simulated 429 rate limits).
2. Write `Dockerfile` and `start.sh` to launch FastAPI on port `8000` and Streamlit on port `7860` (or `$PORT`).
3. Build and test the Docker container locally:
   ```bash
   docker build -t guardrailbench .
   docker run -p 7860:7860 --env-file .env guardrailbench
   ```

### Day 7: Cloud Deployment, README Polish & CTO Outreach Assets
1. Deploy to your chosen free cloud host (see `05_Deployment_Guide.md`).
2. Record a crisp **60–90 second screen capture** (OBS / Loom) walking through 2 presets + the benchmark tab.
3. Update `README.md` with: Live Demo URL, Architecture Diagram, Exact Benchmark Results Table, and 3-command local Docker setup.

---

## Milestone Gates & Failure Recovery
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
