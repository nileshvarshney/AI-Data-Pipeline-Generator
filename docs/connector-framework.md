# Connector Framework

## Goals

- Standardize integration with heterogeneous source systems
- Normalize source metadata into a consistent internal model
- Keep connectors independently evolvable and testable

## Connector Contract

Each connector implements a common interface that supports:

- test connection
- list schemas/datasets
- list tables
- list columns
- fetch sample rows
- profiling summary
- normalize metadata to internal records

```mermaid
flowchart LR
  API[Source Endpoints] --> SVC[SourceConnectionService]
  SVC --> REG[Connector Registry]
  REG --> CSV[CSV Connector]
  REG --> PG[PostgreSQL Connector]
  REG --> GS[Google Sheets Connector]
  REG --> BQ[BigQuery Scaffold]
  REG --> SF[Snowflake Scaffold]
  REG --> SP[Spanner Scaffold]

  SVC --> DB[(Source* Models)]
```

## Internal Metadata Model

Connector outputs are normalized into:

- `SourceSystem`
- `SourceConnection`
- `SourceSchema`
- `SourceTable`
- `SourceColumn`
- `SourceProfile`
- `TableRelationship`

This enables source-agnostic downstream planning and artifact generation.

## Implemented Connectors

### CSV

- Upload from UI/API
- Safe parsing and type inference
- Profile summary generation (row count, null %, distinct counts, sample rows)
- Persisted normalized metadata

### PostgreSQL

- Secure connection configuration using secret references
- Schema/table/column introspection
- sample rows and basic profiling
- table/schema selection during metadata ingestion

### Google Sheets

- Practical MVP using service-account credential path
- spreadsheet/tab metadata retrieval
- schema inference from rows
- sample rows + lightweight profiling

## Scaffolded Connectors

- BigQuery
- Snowflake
- Google Cloud Spanner

These are first-class in registry and API surface with partial implementation markers where environment-specific setup is needed.

## Source Lifecycle

```mermaid
sequenceDiagram
  participant UI
  participant API
  participant Connector
  participant DB

  UI->>API: Create source connection
  API->>DB: Persist SourceConnection + secret reference
  UI->>API: Test connection
  API->>Connector: test_connection(config)
  Connector-->>API: status
  UI->>API: Introspect
  API->>Connector: list schemas/tables/columns/profile
  API->>DB: Persist normalized metadata
  UI->>API: Browse schema/sample/profile
```

## Security Model

- Credential material is handled via secret backends, not plain config fields
- Response payloads redact sensitive fields
- Source management endpoints are workspace RBAC protected
- Critical source create/upload actions are audit logged

## Extensibility Guidance

To add a connector:

1. implement interface methods
2. register connector in registry bootstrapping
3. add config schema and endpoint wiring
4. add normalization tests and endpoint tests
5. document environment prerequisites
