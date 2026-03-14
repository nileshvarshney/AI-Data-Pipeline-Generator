# Architecture

## Purpose

This document describes the technical architecture of the AI Data Pipeline Generator platform, including system boundaries, service responsibilities, and runtime data flow.

## System Context

The platform is organized as a control plane that orchestrates metadata ingestion, planning, governance, and artifact generation, while keeping execution/runtime concerns decoupled.

```mermaid
flowchart TB
  USER[User / Admin / Engineer] --> WEB[Web App]
  WEB --> API[FastAPI API\nControl Plane]

  API --> DB[(PostgreSQL)]
  API --> REDIS[(Redis)]
  API --> WORKER[Celery Worker]

  API --> PROVIDERS[LLM Provider Adapters]
  API --> CONNECTORS[Source Connector Registry]
  API --> AGENTIC[Agentic Hook Registry]
  API --> SECRETS[Secret Manager Abstraction]
  API --> STORAGE[Artifact Storage Abstraction]

  WORKER --> PROVIDERS
  WORKER --> STORAGE
```

## Monorepo Structure

- `apps/api`: control plane backend, database models, API endpoints, services, jobs, middleware
- `apps/web`: operator-facing UI for configuration, review, and project lifecycle
- `apps/worker`: separate worker package scaffold
- `packages/ui`: shared frontend components
- `packages/py-shared`: shared Python modules

## Backend Layering

The API service follows layered composition:

- `app/api`: versioned HTTP routers and dependency wiring
- `app/services`: business logic and orchestration
- `app/db`: SQLAlchemy models and session lifecycle
- `app/llm`: provider abstraction, adapters, registry, execution
- `app/sources`: connector abstraction, registry, connector implementations
- `app/agentic`: forward-looking hook contracts for drift/RCA/repair/RAG
- `app/secrets`: secret backend interface and implementations
- `app/artifacts`: artifact storage abstraction
- `app/middleware`: request IDs, error normalization, secure headers, rate-limit hook
- `app/core`: settings, logging, security, redaction, observability

## Data Stores

### PostgreSQL

Primary system-of-record for:

- tenants/workspaces/users/roles/permissions
- source systems, source connections, normalized source metadata
- provider configs/models/governance settings
- prompt templates, prompt executions, plans, compare sessions
- projects/versions/artifacts/runs/jobs
- audit logs and workspace settings
- secret references and encrypted secret values

### Redis

- Celery broker/result backend
- Operational async coordination

## Runtime Flows

### Synchronous path

- Request enters API
- API validates auth, workspace scope, and model/source governance constraints
- Service executes provider/connector logic inline
- Results persist to PostgreSQL and return immediately

### Asynchronous path

- API creates `PipelineJobExecution`
- Celery worker picks task
- Worker executes planning/artifact generation
- Job status and metadata persist to database
- UI polls status endpoint

## Control Plane vs Execution Plane

The platform intentionally stops at plan and artifact generation boundaries:

- It generates runtime-agnostic repository artifacts and metadata.
- It does not require generated code to execute inside platform-owned runtime.
- This separation supports customer-managed data plane execution choices.

See `docs/deployment-modes.md`.

## Observability Model

- Structured logging with request, trace, and correlation IDs
- Middleware populates response headers for traceability
- Service boundaries include OpenTelemetry-ready instrumentation points
- Audit log trail for critical user and configuration actions

## Extensibility Strategy

Architecture is designed around replaceable interfaces:

- LLM providers via adapter interface + registry
- Source systems via connector interface + registry
- Secret backends via secret abstraction
- Artifact storage via backend abstraction

This keeps enterprise integrations additive, not invasive.
