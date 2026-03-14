# Multi-Tenancy Design

## Objective

Provide tenant-safe isolation with workspace-level operational boundaries and role-based access control suitable for enterprise collaboration.

## Isolation Hierarchy

```mermaid
flowchart TD
  T[Tenant] --> W1[Workspace A]
  T --> W2[Workspace B]
  W1 --> U1[Users + Roles]
  W2 --> U2[Users + Roles]
  W1 --> R1[Resources: providers, sources, plans, projects]
  W2 --> R2[Resources: providers, sources, plans, projects]
```

## Identity and Access Model

- `Tenant`: top-level business boundary
- `Workspace`: operational and governance boundary
- `User`: identity record within tenant
- `Role` + `Permission`: RBAC policy model
- `UserWorkspaceRole`: user membership and role binding per workspace

Default seeded roles include:

- admin
- architect
- engineer
- viewer

## Auth Context

JWT carries:

- `sub` (user id)
- `tenant_id`
- `workspace_id`
- `jti`, `iat`, `exp`

Runtime checks enforce:

- token revocation (`jti`)
- active user
- tenant claim alignment
- workspace assignment and active workspace status

## Resource Scoping

Critical domain entities are tenant/workspace scoped, including:

- source connections and metadata
- provider configs and model governance settings
- prompt templates and executions
- plans, compare sessions, review events
- projects, versions, artifacts, runs, jobs
- audit logs and workspace settings

## Workspace Switching

- User requests workspace switch
- API validates membership in target workspace
- New JWT minted with target workspace context

This keeps workspace context explicit and stateless at token level.

## Tenant-Safe API Behavior

- endpoint dependencies resolve current user and workspace
- service queries are filtered by tenant/workspace identifiers
- admin endpoints remain tenant-scoped even when workspace-aware

## Audit and Traceability

Important actions include actor, tenant, workspace, request ID, target type/id, and metadata for reviewability.

## Operational Considerations

- all new entities should include tenant/workspace keys when multi-tenant relevant
- avoid cross-workspace joins without explicit tenant-safe filters
- enforce permissions at dependency layer and re-check in service layer for sensitive operations
