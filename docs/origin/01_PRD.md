# Product Requirements Document (PRD): GuardRailBench

## 1. Executive Summary & Value Proposition
- **Product Name:** GuardRailBench
- **Tagline:** Live Adversarial Red-Teaming, PII & Hallucination Reverse-Proxy Firewall
- **Domain Category:** AI Engineering (PII Redaction, Evals, Observability, Security)
- **CTO / Hiring Manager Pitch:** Drop-in OpenAI-compatible reverse proxy that blocks >92% of prompt injections, redacts 100% of structured PII (Presidio + regex), runs async faithfulness evals, and exposes real-time OpenTelemetry/SQLite latency & cost traces in <45ms proxy overhead.
- **Build Window:** 7 Days (Solo Engineer + Claude Free Plan)
- **Hosting Budget:** $0/month (Free cloud compute + free-tier LLM inference APIs)

## 2. Problem Statement
Startup CTOs and engineering leaders hiring freshers or early-career engineers see hundreds of GitHub repositories filled with static Jupyter notebooks, toy Titanic/churn classifiers, or unverified RAG wrappers that break under real inputs. They lack **quantifiable, live-deployed proof** that a candidate can:
1. Architect modular, production-grade backend systems with deterministic guardrails.
2. Measure performance rigorously using real benchmarks, latency profiles, and failure-mode testing.
3. Ship an interactive, self-explanatory product demo that communicates business/engineering ROI within 30 seconds.

## 3. Target Users & Personas
1. **Primary Persona — Startup CTO / VP of Engineering (Evaluator):**
   - *Goal:* Evaluate technical depth, engineering judgment, and shipping speed in <60 seconds via a live URL.
   - *Needs:* 1-click realistic presets, transparent telemetry (latency, accuracy, error handling), clean architecture diagram, and reproducible benchmark metrics.
2. **Secondary Persona — Developer / Technical Recruiter / Peer Reviewer:**
   - *Goal:* Verify code cleanliness, test coverage, and zero-setup reproducibility.
   - *Needs:* Clean `README.md`, Dockerized single-command startup, and automated test suite.

## 4. Core Functional Requirements (Must-Have MVP)
- **FR-1 (Core Engine):** Execute the primary domain workflow (AI Engineering (PII Redaction, Evals, Observability, Security)) via a clean, typed FastAPI REST backend.
- **FR-2 (Deterministic Guardrails & Verification):** Enforce hard programmatic validation so LLM/ML outputs cannot silently violate safety, security, schema, or physical/statistical constraints.
- **FR-3 (Live Telemetry & Observability):** Record and display stage-by-stage execution latency, pass/fail indicators, and resource/token usage for every request.
- **FR-4 (1-Click Interactive Sandbox UI):** Provide a Streamlit web interface featuring at least 5–6 curated preset scenarios (including edge-case/adversarial traps) alongside custom user input.
- **FR-5 (Automated Benchmark Runner):** Include a reproducible evaluation harness runnable both via CLI and live in the UI, reporting exact quantitative metrics.

## 5. Non-Functional Requirements
- **NFR-1 (Latency):** Interactive UI actions must complete within <3 seconds (or <50ms for pure local ML/PINN/optimizer calls).
- **NFR-2 (Zero-Cost Resilience):** Must gracefully handle free-tier LLM rate limits (HTTP 429) via automatic backoff, provider fallback, and response caching without throwing raw stack traces to the user.
- **NFR-3 (Container Footprint):** Docker image must build cleanly under 1.2 GB and run within 512 MB–2 GB RAM on free cloud tiers.
- **NFR-4 (Code Modularity):** Every source file must remain under 250 lines of code so iterative development fits comfortably inside Claude's free-tier context window.

## 6. Success Metrics (Definition of Done)
- Prompt-Injection Block Rate: >= 92% across 100 adversarial red-team prompts
- Structured PII Recall (Email, Phone, SSN, Aadhaar, Credit Card, API Keys): 100%
- Proxy Overhead Latency (excluding upstream LLM): p50 < 35ms, p95 < 65ms
- Faithfulness / Groundedness Eval Accuracy: >= 88% agreement with human-labeled 50-case golden set
- Uptime & Graceful Degradation: 0 unhandled 500 errors under upstream 429 rate limits

## 7. Out of Scope (Strict Anti-Bloat Guardrails)
- Multi-tenant user authentication / OAuth signup walls (blocks CTOs from testing immediately).
- Heavy external infrastructure dependencies (Kubernetes, Kafka, paid Pinecone/RDS clusters).
- Custom React/Next.js frontend build pipelines (use Streamlit + Plotly for high-signal engineering visualization in 1/5th the time).
