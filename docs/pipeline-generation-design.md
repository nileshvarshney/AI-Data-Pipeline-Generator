# Pipeline Generation Design

## Scope

This document covers requirement intake through plan generation, compare mode, review workflow, artifact generation, project versioning, approval, and export.

## End-to-End Flow

```mermaid
flowchart TD
  A[Requirement Intake] --> B[Prompt Template Resolution]
  B --> C[LLM Plan Generation]
  C --> D[Plan Persistence + Prompt Execution Log]
  D --> E{Compare Mode?}
  E -- Yes --> F[Multi-Model Runs + Result Set]
  E -- No --> G[Single Plan]
  F --> H[Human Review/Edit]
  G --> H
  H --> I[Approve Final Plan]
  I --> J[Artifact Generation]
  J --> K[Project Version + Artifact Files]
  K --> L[ZIP Export]
```

## Major Functional Stages

### 1. Requirement Intake

Input examples:

- project name
- business goal
- selected sources/tables
- target platform
- design pattern
- provider/model selection
- optional compare mode model set

Persisted in requirement intake records for traceability.

### 2. Prompt Template Resolution

- Versioned templates are resolved by template kind
- Render metadata and variables are recorded
- Execution is auditable and reproducible by template version

### 3. Plan Generation

Plan generation returns structured output that includes:

- summary and assumptions
- source tables and inferred relationships
- target modeling approach
- layer strategy (`raw`, `staging`, `intermediate`, `marts`)
- dependency order
- candidate fact/dimension tables
- quality rule suggestions
- documentation plan

Plans and prompt executions are persisted together for operational auditability.

### 4. Multi-LLM Compare Mode

- Same request executed against selected models
- Each run persisted separately with status/latency/provider/model
- UI supports side-by-side comparison and selecting final plan

### 5. Human-In-The-Loop Review

Review workflow allows:

- editing assumptions
- editing relationship selections
- regenerate after edits
- final approval

Review actions are audit-trailed.

### 6. Artifact Generation

From an approved plan, system generates repo-like artifacts:

- `README.md`
- docs markdown
- `dbt_project.yml`
- source/schema YAML files
- staging/intermediate/mart SQL models
- metadata JSON artifacts (lineage, assumptions, profile summary)

Artifacts are stored and linked to project/version entities.

Warehouse-aware target generation is supported for:

- Snowflake (`snowflake_dbt`)
- BigQuery (`bigquery_dbt`)
- Redshift (`redshift_dbt`)
- Databricks (`databricks_dbt`)
- PostgreSQL (`postgresql_dbt`)
- Generic dbt SQL (`generic_sql_dbt`)

Target-specific behavior includes:

- warehouse-specific SQL expressions in staging/intermediate models
- warehouse-aware dbt project profile selection
- generated `profiles/profiles.yml.template` per target for deployment bootstrap

### 7. Project Versioning and Approval

- `PipelineProject` owns lifecycle
- `PipelineVersion` tracks generated/approved states
- approval records actor and timestamp and is audited

### 8. Export

- Version artifacts are exported as ZIP preserving repository layout
- metadata includes deployment mode and control/data plane separation hints

## Job Execution Model

Heavy tasks can run synchronously or via background jobs.

- async path stores job execution metadata and supports polling
- retries are supported where sensible
- sync path remains available for local development

## Key Design Principles

- deterministic persistence of generation context
- auditability of every critical generation/approval step
- decoupled artifact output from platform runtime
- provider/connector agnostic service boundaries

## Future Enhancements

- richer evaluation metrics for compare mode ranking
- policy packs for quality rules
- lineage graph enrichment and semantic model output
