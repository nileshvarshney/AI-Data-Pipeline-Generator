.PHONY: bootstrap install up demo-up down logs ps \
	api-dev api-migrate api-test api-lint api-typecheck \
	worker-dev worker-lint web-dev lint-web build-web format-web \
	lint test ci

bootstrap: install

install:
	npm ci
	cd apps/api && uv sync --extra dev
	cd apps/worker && uv sync --extra dev

up:
	docker compose up --build -d

demo-up:
	DEMO_MODE=true VITE_DEMO_MODE=true docker compose up --build -d

down:
	docker compose down -v

logs:
	docker compose logs -f --tail=200

ps:
	docker compose ps

lint-web:
	npm run lint:web

build-web:
	npm run build:web

format-web:
	npm run format

api-dev:
	cd apps/api && uv sync && uv run uvicorn app.main:app --reload --port 8000

api-migrate:
	cd apps/api && uv sync && uv run alembic upgrade head

api-test:
	cd apps/api && uv sync --extra dev && uv run pytest

api-lint:
	cd apps/api && uv sync --extra dev && uv run ruff check app tests

api-typecheck:
	cd apps/api && uv sync --extra dev && uv run mypy --config-file mypy.ini

worker-dev:
	cd apps/api && uv sync && uv run celery -A app.jobs.celery_app:celery_app worker --loglevel=INFO

worker-lint:
	cd apps/worker && uv sync --extra dev && uv run ruff check worker

web-dev:
	npm run dev:web

lint: api-lint api-typecheck worker-lint lint-web

test: api-test build-web

ci: lint test
