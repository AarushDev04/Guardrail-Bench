# Runbook

```bash
python -m venv .venv && source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt && python -m spacy download en_core_web_sm
cp .env.example .env                                         # add GROQ_API_KEY / GEMINI_API_KEY (optional)
pytest -q                                                    # 193 tests, no network needed

uvicorn app.main:app --port 8000 --workers 1                 # API  (http://127.0.0.1:8000/docs)
streamlit run ui/dashboard.py --server.port 7860             # UI   (GUARDRAIL_API overrides the API URL)

python -m tests.benchmark_runner --split dev --show-failures # tune here only
python -m tests.benchmark_runner --split test --json benchmark_results_test.json   # report this
python -m data.build_datasets                                # rebuild JSONL from data/sources_*.py
```

Without API keys the proxy runs in **offline demo mode** (the LLM answer is an echo); every guardrail, trace,
benchmark and the dashboard still work. Rotate the test split (write new cases, fold the old test into dev)
before every tuning round. Regenerate `benchmark_results_*.json` after any rule change (a test enforces it).
