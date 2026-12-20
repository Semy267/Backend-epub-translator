#!/usr/bin/env bash
set -e

# Run database migrations if DATABASE_URL or DATABASE_SYNC_URL is provided
if [ -n "$DATABASE_URL" ] || [ -n "$DATABASE_SYNC_URL" ]; then
    echo "[INFO] Running database migrations (alembic upgrade head)..."
    alembic upgrade head || echo "[WARN] Migration failed or database not ready yet."
fi

# Auto-start Celery worker in background for single-service deployments (default: true)
if [ "$RUN_CELERY" != "false" ]; then
    echo "[INFO] Starting Celery Worker in background..."
    celery -A app.core.celery_app worker --loglevel=info --pool=solo --without-gossip --without-mingle --without-heartbeat &
fi

# Execute the main container command
exec "$@"

