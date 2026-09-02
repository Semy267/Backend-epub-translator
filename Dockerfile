FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements & install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy translation engine & install in editable mode
COPY epub-ai-translator ./epub-ai-translator
RUN pip install --no-cache-dir -e ./epub-ai-translator

# Copy application source code
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
COPY pyproject.toml .
COPY docker-entrypoint.sh .
RUN chmod +x docker-entrypoint.sh

# Environment defaults
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/epub-ai-translator
ENV STORAGE_PATH=/app/storage
ENV PORT=8000

# Create persistent storage directories
RUN mkdir -p /app/storage/originals /app/storage/outputs /app/storage/temp /app/storage/cache

EXPOSE 8000

ENTRYPOINT ["/app/docker-entrypoint.sh"]

# Default command starts FastAPI API server.
# For Celery Worker, override command in Railway to:
# celery -A app.core.celery_app worker --loglevel=info --pool=solo
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
