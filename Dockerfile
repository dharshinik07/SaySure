# SaySure: one container serves the API and the web app.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PORT=8000

# Tesseract reads scanned PDFs and phone photos in all six SaySure languages.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam tesseract-ocr-hin \
        tesseract-ocr-kan tesseract-ocr-tel tesseract-ocr-mal \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend backend
COPY frontend frontend

# Run as an unprivileged user; saved (encrypted) documents live in a writable data folder.
RUN useradd --create-home --uid 10001 saysure && mkdir -p /app/data && chown -R saysure /app/data
USER saysure
ENV SAVED_DIR=/app/data/saved ALLOW_KEY_SETUP=0

WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)"
# Starts with no secret keys (basic mode). Add GEMINI_API_KEY / GROQ_API_KEY / OPENAI_API_KEY for AI.
# One worker: sessions are kept in memory (and deleted when they end or time out).
# Graceful shutdown lets a request in progress finish when Render replaces the container.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --workers 1 --no-server-header --timeout-keep-alive 15 --timeout-graceful-shutdown 25"]
