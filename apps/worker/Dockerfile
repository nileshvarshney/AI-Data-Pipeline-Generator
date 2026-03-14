FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /service

RUN pip install --no-cache-dir uv

COPY apps/worker/pyproject.toml /service/pyproject.toml
RUN uv sync --no-dev

COPY apps/worker /service

EXPOSE 8100

CMD ["uv", "run", "uvicorn", "worker.main:app", "--host", "0.0.0.0", "--port", "8100"]
