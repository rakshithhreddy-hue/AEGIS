FROM python:3.12-slim

WORKDIR /app/backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AEGIS_ROOT=/tmp/aegis \
    AEGIS_DEVICE=cpu \
    AEGIS_MAX_CONCURRENCY=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml ./
COPY src ./src

RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --no-deps -e .

EXPOSE 8000

CMD ["sh", "-c", "uvicorn aegis.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
