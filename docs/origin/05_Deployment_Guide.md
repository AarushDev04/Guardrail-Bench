# Free Cloud Deployment Guide: GuardRailBench

## Important 2026 Hosting Landscape Note
In 2026, free cloud tiers enforce strict RAM, idle-sleep, and build limits (for instance, Hugging Face Spaces changed free compute rules for some newly created Docker/Gradio spaces, while **Render**, **Koyeb**, **Google Cloud Run**, and **Hugging Face CPU Basic** where eligible offer zero-cost paths). Below are **three battle-tested $0 deployment options**—pick Option A first, and use Option B or C if you hit any account-level tier restriction.

---

## Pre-Deployment Checklist (5 Minutes)
1. Ensure your repo has `Dockerfile`, `start.sh`, `requirements.txt`, and `.env.example` (never commit `.env` with real API keys!).
2. Use CPU-only PyTorch (if using PyTorch) in `requirements.txt` / `Dockerfile` so image size stays <800 MB and fits inside 512 MB–1 GB RAM free tiers:
   ```dockerfile
   RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
   ```
3. Verify `start.sh` binds Streamlit to `${PORT:-7860}` and `0.0.0.0`:
   ```bash
   #!/usr/bin/env bash
   set -e
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &
   sleep 2
   streamlit run ui/*.py --server.port "${PORT:-7860}" --server.address 0.0.0.0 --server.headless true
   ```

---

## Option A: Render Free Web Service (Docker — Zero Credit Card Required)
Render's free Docker Web Service gives **512 MB RAM / 0.1 CPU** (spins down after 15 min idle, wakes in ~20–30s) and requires no credit card.
1. Push your `guardrailbench` repository to GitHub (public or private).
2. Sign in to **dashboard.render.com** -> **New +** -> **Web Service**.
3. Connect your GitHub repo and select **Docker** as the runtime.
4. Choose the **Free** instance type.
5. Under **Environment Variables**, add:
   - `PORT` = `7860`
   - `GROQ_API_KEY` = `gsk_...` (if project uses LLM)
   - `GEMINI_API_KEY` = `AIza...` (if project uses LLM fallback)
6. Click **Deploy Web Service**. Once live, copy your `https://guardrailbench.onrender.com` URL.
7. **Pro Tip for CTO Outreach:** Open the URL 2 minutes before sending a cold email or joining an interview so the container is already warm!

---

## Option B: Hugging Face Spaces (2 vCPU / 16 GB RAM CPU Basic)
If your Hugging Face account has free CPU Basic Docker access enabled:
1. Create a new Space at **huggingface.co/new-space** -> SDK: **Docker** -> Hardware: **CPU Basic (2 vCPU, 16 GB RAM)**.
2. Ensure `README.md` at the root of your Space contains the required YAML frontmatter block at the very top:
   ```yaml
   ---
   title: GuardRailBench
   emoji: 🚀
   colorFrom: blue
   colorTo: indigo
   sdk: docker
   app_port: 7860
   pinned: false
   ---
   ```
3. Go to **Settings -> Variables and secrets** and add `GROQ_API_KEY` / `GEMINI_API_KEY` as Repository Secrets.
4. Push your code to the Space git remote; it will build and expose `https://huggingface.co/spaces/<your-username>/guardrailbench`.

---

## Option C: Google Cloud Run Free Tier (2 Million Requests/Month Free)
If you have a GCP account (or student credits):
1. Install `gcloud` CLI and authenticate (`gcloud auth login`).
2. Deploy directly from source in one command:
   ```bash
   gcloud run deploy guardrailbench \
     --source . \
     --platform managed \
     --region asia-south1 \
     --allow-unauthenticated \
     --port 7860 \
     --memory 1Gi \
     --set-env-vars GROQ_API_KEY=your_key,GEMINI_API_KEY=your_key
   ```
3. Google Cloud Run gives **360,000 GB-seconds of memory and 180,000 vCPU-seconds free every month**, fast cold starts (~4s), and a permanent HTTPS URL.

---

## Post-Deployment Verification Smoke Test (Run Before Sharing URL)
1. **Health Check:** Visit `<YOUR_LIVE_URL>` and verify the UI loads without console errors or tracebacks.
2. **Preset Walkthrough:** Click every sidebar preset button one by one; confirm charts, metrics, and execution traces render cleanly.
3. **Rate-Limit / Error Check:** Trigger 5 rapid requests to confirm caching/fallback prevents HTTP 429 crashes.
4. **README Link:** Paste the verified live URL at the top of your GitHub `README.md` and on your resume!
