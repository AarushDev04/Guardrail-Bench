# Single-container image: FastAPI backend on loopback + Streamlit UI as the public port.
FROM python:3.11-slim

# DB_PATH lives under data/, which is copied --chown=appuser:appuser: /app itself is
# root-owned, so the default relative "traces.db" would be unwritable for appuser.
ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DB_PATH=/app/data/traces.db

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

COPY --chown=appuser:appuser app/ ./app/
COPY --chown=appuser:appuser ui/ ./ui/
COPY --chown=appuser:appuser data/ ./data/
COPY --chown=appuser:appuser start.sh ./start.sh
RUN chmod +x start.sh

USER appuser

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '7860'); urllib.request.urlopen('http://127.0.0.1:' + port + '/_stcore/health', timeout=3)" || exit 1

CMD ["bash", "start.sh"]
