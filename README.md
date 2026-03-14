# AI Data Pipeline Generator

Enterprise-oriented platform for intake-to-artifact data pipeline generation with governance, multi-tenancy, connector abstraction, and multi-model LLM orchestration.

## What This Repository Contains

- `apps/api`: FastAPI control plane (auth, governance, planning, generation, audit, connectors, exports)
- `apps/web`: React + Vite frontend (admin, sources, model settings, review, projects)
- `apps/worker`: worker package scaffold; production worker currently runs Celery from API image
- `packages/ui`: shared UI primitives
- `packages/py-shared`: shared Python utilities
- `packages/config-eslint`: shared ESLint config

## Core Capabilities

- Multi-tenant workspaces with RBAC
- Provider abstraction with OpenAI/Ollama adapters
- Model governance per workspace (allowed/default/fallback)
- Source connector framework with working CSV/PostgreSQL/Google Sheets paths
- Schema intelligence (candidate PK/FK and relationships)
- Requirement intake and versioned prompt templates
- Pipeline planning, compare mode, and human-in-the-loop review
- Artifact generation (dbt-style structures, docs, metadata) + ZIP export
- Audit logging, secret reference abstraction, request correlation IDs
- Async execution path with Celery + Redis and synchronous local path
- Deployment mode support (`platform-managed`, `customer-managed`, `hybrid`)
- Forward-looking agentic AI extension hooks:
  - schema drift detection
  - root cause analysis
  - autonomous repair recommendations
  - metadata RAG

Artifact generation target formats:

- `generic_sql_dbt`
- `postgresql_dbt`
- `snowflake_dbt`
- `bigquery_dbt`
- `redshift_dbt`
- `databricks_dbt`

## Architecture Snapshot

```mermaid
flowchart LR
  U[Web UI] --> API[FastAPI Control Plane]
  API --> PG[(PostgreSQL)]
  API --> REDIS[(Redis)]
  API --> WORKER[Celery Worker]
  API --> LLM[LLM Providers\n(OpenAI/Ollama)]
  API --> SRC[Source Connectors]
  API --> ART[Artifact Storage]
  WORKER --> LLM
  WORKER --> ART
```

See detailed architecture in `docs/architecture.md`.

## Quick Start (Docker)

1. Copy environment files:

```bash
cp .env.example .env
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env
cp apps/worker/.env.example apps/worker/.env
```

2. Start stack:

```bash
make up
```

3. Open:

- Web: `http://localhost:3000`
- API docs: `http://localhost:8000/docs`
- Health: `http://localhost:8000/api/v1/health`

4. Stop stack:

```bash
make down
```

## Demo Mode (Presentation Ready)

Demo mode seeds a polished, non-empty environment for screenshots and customer/investor walkthroughs.

What it seeds:

- demo tenant/workspace/admin user
- safe provider/model configs (OpenAI/Ollama) for governance pages
- sample CSV source metadata, profiles, and inferred relationship
- sample pipeline project, approved version, and generated artifacts
- sample requirement intake history for dashboard activity

Run demo mode:

```bash
cp .env.example .env
# ensure the following are set in .env
# DEMO_MODE=true
# VITE_DEMO_MODE=true

make demo-up
```

Demo login credentials (default):

- Email: `demo-admin@aidpg.local`
- Password: `DemoPass123!`

You can customize credentials and demo names through `.env`:

- `DEMO_ADMIN_EMAIL`
- `DEMO_ADMIN_PASSWORD`
- `DEMO_ADMIN_NAME`
- `DEMO_TENANT_NAME`
- `DEMO_WORKSPACE_NAME`
- `DEMO_WORKSPACE_SLUG`

## Local Development (Non-Docker)

```bash
make bootstrap
make api-dev
make worker-dev
make web-dev
```

## MVP Walkthrough (Manual)

1. Register/login:
  - `POST /api/v1/auth/register`
  - `POST /api/v1/auth/login`
2. Create/select workspace:
  - `POST /api/v1/workspaces`
  - `POST /api/v1/auth/switch-workspace`
3. Configure provider:
  - OpenAI: `POST /api/v1/admin/providers/openai/config`
  - Ollama: `POST /api/v1/admin/providers/ollama/config`
4. Add source:
  - CSV: `POST /api/v1/sources/csv/upload`
  - PostgreSQL: `POST /api/v1/sources/postgres/connections`
5. Inspect metadata:
  - `GET /api/v1/sources/{connection_id}/schema`
  - `GET /api/v1/sources/{connection_id}/sample-rows`
  - `GET /api/v1/sources/{connection_id}/profile`
6. Submit requirement intake:
  - `POST /api/v1/pipeline-generator/requirement-intake`
7. Select models/governance:
  - `PUT /api/v1/model-governance/providers/{provider_config_id}/models`
  - `PUT /api/v1/model-governance/workspace-settings/allowed-models`
8. Generate plan:
  - `POST /api/v1/pipeline-generator/plans`
9. Compare multi-model outputs:
  - `POST /api/v1/pipeline-generator/compare-runs`
  - `PUT /api/v1/pipeline-generator/compare-runs/{session_id}/final-plan`
10. Approve version:
  - `POST /api/v1/pipeline-generator/projects`
  - `POST /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/approve`
11. Export artifacts:
  - `GET /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/export`

## Database Migrations

```bash
cd apps/api
uv run alembic upgrade head
```

## Quality and CI/CD

### Local quality gates

```bash
make lint
make test
# or full local CI equivalent
make ci
```

### GitHub Actions

Workflow: `.github/workflows/ci.yml`

- Frontend: ESLint + build
- Backend API: Ruff + mypy + pytest
- Worker: Ruff + compile smoke check

## Security and Governance Highlights

- JWT auth with token revocation (`revoked_tokens`)
- Workspace-scoped RBAC permissions
- Secret indirection via `SecretReference` (no plaintext in regular config tables)
- Redaction utilities for responses/logging
- Audit logs for critical auth/config/source actions
- Request/trace/correlation IDs across API boundaries
- Error normalization envelope for operational consistency

See `docs/security-design.md`.

## Deployment Modes

Workspace-level deployment mode supports:

- `platform-managed`
- `customer-managed`
- `hybrid`

Control plane remains in-platform; execution/data plane can remain customer runtime. See `docs/deployment-modes.md`.

## Documentation Index

- `docs/architecture.md`
- `docs/llm-provider-design.md`
- `docs/connector-framework.md`
- `docs/pipeline-generation-design.md`
- `docs/multi-tenancy-design.md`
- `docs/security-design.md`
- `docs/deployment-modes.md`
- `docs/agentic-hooks.md`

## Notes for Stakeholders

- This repository is implementation-first and production-minded, with explicit extension seams for enterprise integrations (secret managers, additional providers, additional connectors, deployment models).
- Current design intentionally separates planning/generation control plane concerns from downstream execution runtime concerns.
