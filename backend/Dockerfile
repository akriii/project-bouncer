FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Run as an unprivileged user: the app only needs to read its own code and talk
# to Redis/Postgres, never write to the image.
RUN groupadd --system bouncer \
    && useradd --system --gid bouncer --create-home bouncer

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chown -R bouncer:bouncer /app

USER bouncer

EXPOSE 8000

# Docker/Render health gate. Mirrors GET /health, which checks Redis, Postgres
# latency and dispatcher liveness.
HEALTHCHECK --interval=30s --timeout=6s --start-period=30s --retries=3 \
    CMD python -c "import os, sys, urllib.request; port = os.environ.get('PORT', '8000'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:' + port + '/health', timeout=4).status == 200 else 1)"

# No --reload in the production image. Access logs are emitted as structured
# JSON by middleware.observability instead of uvicorn's duplicate text line.
# Bind to Render's injected PORT (default 10000); fall back to 8000 locally.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
