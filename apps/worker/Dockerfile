FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN pip install uv

WORKDIR /workspace

# Copy workspace so path dependency (../api) resolves
COPY pyproject.toml pyproject.toml
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY apps/api/app/ apps/api/app/
COPY apps/worker/pyproject.toml apps/worker/pyproject.toml
COPY apps/worker/tracq_worker/ apps/worker/tracq_worker/
COPY packages/contracts/ packages/contracts/

WORKDIR /workspace/apps/worker
RUN uv sync --no-dev

CMD ["uv", "run", "python", "-m", "tracq_worker.worker"]
