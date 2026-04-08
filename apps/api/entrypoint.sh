#!/bin/sh
set -e

echo "Running database migrations..."
PYTHONPATH=. uv run alembic upgrade head

echo "Starting API server..."
exec uv run uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers "${UVICORN_WORKERS:-2}" \
  --log-level "${LOG_LEVEL:-info}"
