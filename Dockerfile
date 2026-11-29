# SaySure: one container serves the API and the web app.
FROM python:3.12-slim

# Tesseract is used only for scanned PDFs and phone photos.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY frontend frontend

WORKDIR /app/backend
ENV PORT=8000
EXPOSE 8000
# Starts with no secret keys (basic mode). Set OPENAI_API_KEY for AI explanations + Whisper.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
