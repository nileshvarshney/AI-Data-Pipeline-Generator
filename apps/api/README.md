# API Service

Backend foundation for the AI Data Pipeline Generator control plane.

## Structure

- `app/core`: settings, logging, exceptions
- `app/db`: SQLAlchemy engine/session/base/models
- `app/middleware`: request ID, error normalization, rate limit hook, secure headers
- `app/api`: versioned routers and endpoints (`v1`)
- `alembic`: migrations
- `tests`: starter pytest suite

## Local Setup

```bash
cd apps/api
cp .env.example .env
uv sync --extra dev
```

### Demo Seeding

The API supports startup demo seeding for presentation environments.

Key env vars:

- `DEMO_MODE=true`
- `DEMO_SEED_ON_STARTUP=true`
- `DEMO_ADMIN_EMAIL`
- `DEMO_ADMIN_PASSWORD`

Run API:

```bash
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Quality checks:

```bash
uv run ruff check app tests
uv run mypy --config-file mypy.ini
uv run pytest
```

Or from repo root:

```bash
make api-lint
make api-typecheck
make api-test
```

## Migrations

Create migration:

```bash
uv run alembic revision --autogenerate -m "your_migration_name"
```

Apply migrations:

```bash
uv run alembic upgrade head
```

Rollback last migration:

```bash
uv run alembic downgrade -1
```

## Endpoints

- `GET /api/v1/health`
- `GET /api/v1/health/live`
- `GET /api/v1/health/ready`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `POST /api/v1/auth/switch-workspace`
- `GET /api/v1/workspaces`
- `GET /api/v1/workspaces/current`
- `GET /api/v1/admin/settings`
- `PUT /api/v1/admin/settings/workspace`
- `PUT /api/v1/admin/settings/feature-flags`
- `GET /api/v1/admin/audit-logs`
  - Supports `action_type`, `actor_email`, `date_from`, `date_to` filters
- `GET /api/v1/pipeline-generator/prompt-templates`
- `POST /api/v1/pipeline-generator/prompt-templates`
- `POST /api/v1/pipeline-generator/requirement-intake`
- `GET /api/v1/pipeline-generator/requirement-intake`
- `POST /api/v1/pipeline-generator/plans`
- `POST /api/v1/pipeline-generator/compare-runs`
- `PUT /api/v1/pipeline-generator/compare-runs/{session_id}/final-plan`
- `POST /api/v1/pipeline-generator/plans/{plan_id}/artifacts/generate`
- `GET /api/v1/pipeline-generator/artifact-bundles/{bundle_id}`
- `POST /api/v1/pipeline-generator/projects`
- `GET /api/v1/pipeline-generator/projects`
- `GET /api/v1/pipeline-generator/projects/{project_id}`
- `GET /api/v1/pipeline-generator/projects/{project_id}/versions`
- `POST /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/approve`
- `GET /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/artifacts`
- `GET /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/artifacts/{artifact_id}`
- `GET /api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/export`
- `POST /api/v1/sources/{connection_id}/relationships/infer`
- `PUT /api/v1/sources/{connection_id}/relationships/{relationship_id}`

## Auth Flow (JWT MVP)

- Chosen approach: JWT bearer tokens for stateless horizontal scaling, with server-side token revocation (`revoked_tokens`) for logout safety.
- Register or login to get a bearer access token.
- Client stores token and sends `Authorization: Bearer <token>`.
- Token carries `user_id`, `tenant_id`, and active `workspace_id`.
- Switch workspace by calling `/api/v1/auth/switch-workspace` to get a new token.
- Logout revokes current JWT JTI in `revoked_tokens`.
- Important auth and config actions are written to `audit_logs`.

## API Hardening

- Input validation tightened on admin/provider/source payloads:
  - bounded string lengths
  - strict enum values for secret backends and deployment modes
  - safer defaults via `default_factory` for mutable fields
- Authorization hardening:
  - token tenant claim must match DB user tenant
  - workspace access still requires explicit assignment in `user_workspace_roles`
- Error normalization:
  - HTTP and validation errors now include normalized `error.code`, `error.message`, request/trace IDs, while preserving `detail` for compatibility
- Security headers middleware adds:
  - `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, CSP, and related browser-hardening headers
- Rate limit middleware structure (opt-in):
  - configured with `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS`
  - per-client+path in-memory limits with `429` + `Retry-After`
  - intended as local/default hook; move to gateway/redis-backed enforcement in production
- Secret safety:
  - sensitive values are redacted in admin settings responses and source detail config payloads
  - provider/source credentials remain stored through `SecretReference` backends, never plaintext in normal config tables
- Audit logging:
  - critical source-connection create/upload actions are now logged (`source.connection.create`, `source.csv.upload`)

### Security Env Vars

- `APP_TRUST_PROXY_HEADERS` (default `false`)
- `RATE_LIMIT_ENABLED` (default `false`)
- `RATE_LIMIT_REQUESTS` (default `120`)
- `RATE_LIMIT_WINDOW_SECONDS` (default `60`)
- `RATE_LIMIT_EXEMPT_PATHS` (default `["/api/v1/health","/docs","/openapi.json"]`)
- `SECURE_HEADERS_HSTS_ENABLED` (default `false`, enable behind TLS)

## Secret Management Design

- `SecretReference` is the only object linked from provider/source credential records.
- Plaintext secrets are not stored in normal config tables (`provider_credentials`, `source_credentials`).
- Local backends:
  - `db_encrypted`: encrypted-at-rest in `secret_values` (Fernet key from `SECRET_ENCRYPTION_KEY`)
  - `env`: reference points to env var name via `external_key`
- Abstraction layer:
  - interface in `app/secrets/base.py`
  - implementations in `app/secrets/backends.py`
  - manager in `app/secrets/service.py`
- Extension path:
  - add new backend classes for HashiCorp Vault, AWS Secrets Manager, or GCP Secret Manager
  - keep app-level callers unchanged (use `secret_manager`)
- Redaction:
  - `app/core/redaction.py` masks sensitive keys/tokens before logging/audit metadata persistence.

## LLM Provider Abstraction

- Interface:
  - `app/llm/base.py` defines provider-agnostic `generate`, `chat`, and `health_check` contracts.
- Registry:
  - `app/llm/registry.py` provides runtime registration/lookup for provider adapters.
- Health framework:
  - `app/llm/health.py` checks enabled provider configs against registered adapters.
- Persistence models:
  - `LLMProviderConfig`
  - `LLMModel`
  - `WorkspaceAllowedModel`
  - `PromptTemplate`
  - `PromptExecution`
- Config CRUD service:
  - `app/services/provider_config.py`
- Metadata captured at provider/model layer includes:
  - provider name, enabled flag, base URL, timeout, retry count
  - model name, capability tags, context window, max output tokens
  - local/private and enterprise-approved flags

## Requirement Intake + Prompt Template System

- Prompt templates are stored in `prompt_templates` with explicit versioning and active-version control.
- Intake requests are stored in `pipeline_requirement_intakes`.
- Prompt render traceability:
  - rendered prompt variables are persisted in `prompt_executions.prompt_variables_json`
  - render metadata is persisted in `prompt_executions.rendered_prompt_metadata_json`
  - template version used for rendering is persisted in `prompt_executions.prompt_template_version`
- Audit events emitted:
  - `pipeline.prompt_template.create_version`
  - `pipeline.requirement_intake.submit`
- Default template bootstrap:
  - `pipeline.requirement_intake` is auto-created on first intake submission if missing.

## Pipeline Planning Service

- First real AI generation step for pipeline architecture planning.
- Uses selected provider/model via provider abstraction and workspace model governance.
- Structured generation:
  - response must conform to `PipelinePlanStructuredOut` schema
  - strict parsing performed server-side before persistence
- Stored artifacts:
  - generated plan in `pipeline_plans`
  - linked prompt execution in `prompt_executions`
- Plan payload includes:
  - summary, assumptions, source tables, inferred relationships
  - modeling approach, layer design, dependency order
  - candidate fact/dim tables, data quality rules, documentation plan

## Multi-LLM Compare Mode

- Comparison session model: `pipeline_plan_comparison_sessions`
- Comparison result model: `pipeline_plan_comparison_results`
- Each selected model run creates an independent `pipeline_plans` row (when successful).
- Result metadata captures:
  - provider/model identity
  - latency and token usage from prompt execution (if available)
  - success/failure and error message
- Finalization endpoint lets users mark one compared plan as the final plan for the session.

## Artifact Generation Service

- Generates repo-like dbt artifacts from a generated/approved pipeline plan.
- Practical current scope:
  - Source systems: `csv`, `postgres`
  - Target styles:
    - `postgresql_dbt`
    - `generic_sql_dbt`
    - `snowflake_dbt`
    - `bigquery_dbt`
    - `redshift_dbt`
    - `databricks_dbt`
- Artifact outputs include:
  - project README, docs markdown
  - `dbt_project.yml`, `models/sources.yml`, `models/schema.yml`
  - `profiles/profiles.yml.template` (target-aware dbt profile bootstrap)
  - `models/staging/*.sql`, `models/intermediate/*.sql`, `models/marts/*.sql`
  - `lineage.json`, `assumptions.json`, `profile_summary.json`
- Persistence and storage:
  - DB models: `pipeline_artifact_bundles`, `pipeline_artifact_files`
  - Storage abstraction: `app/artifacts/*` with local filesystem backend (`local_fs`)

## Pipeline Project Management + Approval Workflow

- Core entities:
  - `pipeline_projects`
  - `pipeline_versions`
  - `pipeline_artifacts`
  - `pipeline_runs`
- Workflow states:
  - `draft`
  - `generated`
  - `approved`
- Approval endpoint updates approver/timestamp and emits audit log events.
- Version records capture generation provenance:
  - provider config id
  - model id
  - linked plan/artifact bundle
- Export endpoint packages version artifacts as a clean ZIP with:
  - repo-like folder structure
  - metadata manifest
  - export notes doc

## Schema Intelligence

- Relationship inference service:
  - candidate PK detection from naming + profile statistics
  - candidate FK detection from naming + datatype + sample overlap
- Inferred relationships persist rationale and confidence for auditability.
- Review workflow:
  - `pending` (auto-inferred)
  - `accepted` (confirmed by user)
  - `rejected` (discarded by user)
- Relationship review/edit endpoint supports iterative curation without changing connector contracts.

## Source Connector Scaffolding

- First-class connectors are registered in `app/sources/__init__.py`.
- Current connectors:
  - `csv` (working)
  - `postgres` (working)
  - `google_sheets` (working with service-account JSON)
  - `bigquery` (production-ready scaffold; profiling intentionally partial)
  - `snowflake` (production-ready scaffold; profiling intentionally partial)
  - `spanner` (planned scaffold; no full client introspection yet)

### Why Google Sheets Uses Service Accounts in MVP

- Chosen approach: service-account-based auth.
- Tradeoff:
  - simpler backend-only flow and easier automation in workspaces
  - no user OAuth redirect/token refresh complexity in initial MVP
  - requires sharing spreadsheet with the service account

### BigQuery Connector Config Shape

- Endpoint: `POST /api/v1/sources/bigquery/connections`
- Required:
  - `name`
  - `project_id`
  - `secret_backend` (`db_encrypted` or `env`)
  - `secret_name`
  - credentials:
    - `service_account_json` when `db_encrypted`
    - `env_key` when `env`
- Optional:
  - `location`

### Snowflake Connector Config Shape

- Endpoint: `POST /api/v1/sources/snowflake/connections`
- Required:
  - `name`
  - `account`
  - `username`
  - `warehouse`
  - `database`
  - `secret_backend` (`db_encrypted` or `env`)
  - `secret_name`
  - credentials:
    - `password` when `db_encrypted`
    - `env_key` when `env`
- Optional:
  - `default_schema`
  - `role`

### Spanner Connector Config Shape

- Endpoint: `POST /api/v1/sources/spanner/connections`
- Required:
  - `name`
  - `project_id`
  - `instance_id`
  - `database_id`
  - `secret_backend` (`db_encrypted` or `env`)
  - `secret_name`
  - credentials:
    - `service_account_json` when `db_encrypted`
    - `env_key` when `env`
- Optional:
  - `emulator_host` (for local development against Spanner emulator)

### Spanner Scaffold Notes

- Connector class: `app/sources/spanner_connector.py`
- Current status:
  - connection config validation is implemented
  - connector is registered and can be created/tested through standard source APIs
  - introspection/sample/profile methods are scaffolded and intentionally partial
- TODO for full implementation:
  - install and integrate `google-cloud-spanner`
  - implement INFORMATION_SCHEMA queries for schemas/tables/columns
  - implement safe sample-query execution and profiling aggregation
  - support emulator vs production auth paths in runtime config

### Shared Source Introspection Flow

- Test connection:
  - `POST /api/v1/sources/{connection_id}/test`
- Persist normalized metadata:
  - `POST /api/v1/sources/{connection_id}/introspect`
  - supports filters:
    - `include_schemas`: `["schema_a"]`
    - `include_tables`: `["schema_a.table_x"]`
- Read persisted metadata:
  - `GET /api/v1/sources/{connection_id}/schemas`
  - `GET /api/v1/sources/{connection_id}/tables?schema_name=...`
  - `GET /api/v1/sources/{connection_id}/columns?schema_name=...&table_name=...`
  - `GET /api/v1/sources/{connection_id}/sample-rows?...`
  - `GET /api/v1/sources/{connection_id}/profile?...`

### Partial Scaffold Notes

- BigQuery and Snowflake profiling currently returns:
  - `row_count`
  - `sample_rows`
  - `partial=true` with a reason
- Distinct-count and null-percentage profiling for large warehouse tables is intentionally stubbed for a later optimization pass.
