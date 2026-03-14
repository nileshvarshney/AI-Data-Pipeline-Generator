# Security Design

## Security Goals

- Protect tenant/workspace isolation
- Protect secrets and credentials
- Ensure auditable critical operations
- Improve operational resilience and traceability

## Security Architecture

```mermaid
flowchart LR
  Client -->|JWT| API[FastAPI]
  API --> AUTH[Auth + RBAC Dependencies]
  API --> MW[Security Middleware]
  API --> REDACT[Redaction Utilities]
  API --> SECRETS[Secret Manager]
  API --> AUDIT[Audit Log Service]
  API --> DB[(PostgreSQL)]
```

## Authentication and Session Security

- JWT bearer tokens with expiry and unique JTI
- logout revokes JTI in `revoked_tokens`
- token claims validated against persisted user and workspace constraints
- tenant claim mismatch is rejected

## Authorization Controls

- RBAC with role-permission model
- workspace membership required for workspace-scoped access
- dedicated permission dependencies at endpoint layer
- admin-only endpoints protected by explicit permission checks

## Secret Management

Secrets are represented by `SecretReference` and resolved through backends.

Supported local backends:

- `db_encrypted`: encrypted-at-rest values in secret value table
- `env`: environment key indirection

Design supports future external backends:

- HashiCorp Vault
- AWS Secrets Manager
- GCP Secret Manager

### Secret Handling Rules

- no plaintext secrets in regular config tables
- no plaintext secret return from API responses
- redaction applied for sensitive fields in logs/responses

## Transport and API Hardening

Middleware includes:

- secure headers (`X-Frame-Options`, `X-Content-Type-Options`, CSP, referrer policy, etc.)
- request/trace/correlation ID propagation
- normalized error response envelope
- rate limit middleware hook (configurable)

Rate limit middleware provides local/app-layer control and is intended to complement gateway/edge controls in production.

## Audit Logging

Critical actions generate audit entries, including:

- auth events (register/login/logout/workspace switch)
- provider config changes and connection tests
- workspace settings and feature flag updates
- source connection creation and CSV upload
- plan review and approval operations

Audit records include actor, target, tenant/workspace context, and request ID.

## Data Protection Posture

- passwords hashed with PBKDF2-HMAC-SHA256 and per-password salts
- credentials encrypted (for DB secret backend)
- structured logs include correlation context, not secret values

## CI Security Quality Gates

- backend linting and tests (`ruff`, `pytest`)
- scoped type checks (`mypy` over critical modules)
- frontend lint/build checks

## Recommended Production Controls

- HTTPS termination and HSTS at edge
- API gateway WAF and global rate limiting
- centralized secret manager backend
- least-privilege database credentials
- SIEM integration for audit log stream
- periodic role/permission and connector credential review
