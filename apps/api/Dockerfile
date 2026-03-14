FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /service

RUN pip install --no-cache-dir uv

COPY apps/api/pyproject.toml /service/pyproject.toml
RUN uv sync --no-dev

COPY apps/api /service
RUN chmod +x /service/docker-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/service/docker-entrypoint.sh"]
