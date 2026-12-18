# Slim Python runtime; no build toolchain needed thanks to psycopg[binary].
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

# Install dependencies first so code changes don't invalidate this layer.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Test tooling only when built with DEV=true (used by the compose "test" service).
ARG DEV=false
COPY requirements-dev.txt .
RUN if [ "$DEV" = "true" ]; then pip install --no-cache-dir -r requirements-dev.txt; fi

# App code and SQL migrations (applied automatically on startup).
COPY app ./app
COPY migrations ./migrations

# Run as non-root.
RUN useradd --create-home appuser
USER appuser

# Hosts like Render inject $PORT; default to 8000 locally.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
