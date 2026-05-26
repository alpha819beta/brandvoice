FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY brandvoice ./brandvoice
COPY alembic ./alembic
COPY alembic.ini ./

RUN pip install -e .

EXPOSE 8000

# Run migrations then start. Railway will set DATABASE_URL via env.
CMD alembic upgrade head && uvicorn brandvoice.main:app --host 0.0.0.0 --port ${PORT:-8000}
