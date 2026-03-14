# Agentic AI Hooks

## Purpose

This document defines forward-looking extension points for agentic workflows without tightly coupling current MVP logic to unfinished autonomous systems.

## Scope

The current implementation provides clean interfaces and no-op default implementations for:

- schema drift detection
- root cause analysis
- autonomous repair recommendations
- metadata RAG query hooks

These hooks are intentionally scaffold-level and safe-by-default (`not_configured` responses) until concrete engines are wired.

## Design Overview

```mermaid
flowchart LR
  API[Agentic API Endpoints] --> SVC[AgenticHooksService]
  SVC --> REG[Agentic Extension Registry]
  REG --> DRIFT[SchemaDriftDetector]
  REG --> RCA[RootCauseAnalyzer]
  REG --> REPAIR[RepairRecommender]
  REG --> RAG[MetadataRagEngine]

  DRIFT --> NOP1[NoOp Default]
  RCA --> NOP2[NoOp Default]
  REPAIR --> NOP3[NoOp Default]
  RAG --> NOP4[NoOp Default]
```

## Code Locations

- Contracts: `apps/api/app/agentic/contracts.py`
- Default backends: `apps/api/app/agentic/backends.py`
- Registry/bootstrap: `apps/api/app/agentic/registry.py`
- Service facade: `apps/api/app/services/agentic_hooks.py`
- API endpoints: `apps/api/app/api/v1/endpoints/agentic.py`

## API Surface

- `GET /api/v1/agentic/extensions`
- `POST /api/v1/agentic/schema-drift/detect`
- `POST /api/v1/agentic/root-cause/analyze`
- `POST /api/v1/agentic/repair/recommendations`
- `POST /api/v1/agentic/metadata-rag/query`

All endpoints are workspace-read permission gated.

## Extension Contract Summary

Each hook accepts explicit tenant/workspace context and structured request payloads.

- `SchemaDriftDetector.detect(request) -> SchemaDriftDetectionResult`
- `RootCauseAnalyzer.analyze(request) -> RootCauseAnalysisResult`
- `RepairRecommender.recommend(request) -> RepairRecommendationResult`
- `MetadataRagEngine.query(request) -> MetadataRagQueryResult`

## Integration Strategy (Future)

When introducing real engines:

1. implement the relevant contract class
2. register implementation during startup with `setup_agentic_extension_registry(...)`
3. keep API/service payload contracts stable
4. add tenant-safe guards and audit events for autonomous actions

This approach avoids invasive rewrites and allows phased rollout by feature flag.

## Current Behavior

- System initializes with no-op implementations.
- Hook calls return deterministic `not_configured` status with minimal metadata.
- Schema drift endpoint can optionally hydrate snapshots from existing source metadata.

## Non-Goals (Current Phase)

- No autonomous execution or automatic write-back actions
- No scheduling or continuous drift monitors
- No production-grade vector index for metadata RAG yet
- No remediation auto-apply pipeline

These are deliberately deferred to keep MVP stable while preserving clear expansion seams.
