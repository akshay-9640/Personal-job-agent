# Personal Job Agent: private, single-user hosted instance.
# Runs the FastAPI backend + dashboard + MCP endpoint, with headless Chromium for form filling.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DATABASE_URL=sqlite:////data/app.db \
    SCREENSHOTS_DIR=/data/screenshots \
    BROWSER_HEADLESS=true \
    COOKIE_SECURE=true

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

COPY backend backend
COPY frontend frontend

RUN useradd --create-home app && mkdir -p /data && chown -R app /app /data
USER app
VOLUME /data
WORKDIR /app/backend
EXPOSE 8000

# One worker: SQLite and the in-process MCP session manager both expect a single process.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips="*"
