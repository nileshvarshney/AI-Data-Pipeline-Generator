# Deployment Modes

## Purpose

This document defines supported deployment modes and clarifies control plane vs data plane responsibility boundaries.

## Supported Modes

Workspace setting supports:

- `platform-managed`
- `customer-managed`
- `hybrid`

The mode is persisted in workspace settings and reflected in pipeline project metadata and export metadata.

## Plane Separation

```mermaid
flowchart LR
  subgraph CP[Control Plane]
    UI[Web UI]
    API[API + Governance + Planning]
    DB[(Metadata DB)]
    JOB[Async Jobs]
  end

  subgraph DP[Data / Execution Plane]
    ORCH[Customer Orchestrator]
    WH[Warehouse / Lakehouse]
    RUN[dbt / SQL Runtime]
  end

  CP -->|Generated artifacts, metadata| DP
  DP -->|Optional status integration| CP
```

## Behavior by Mode

### Platform-managed

- Platform hosts control plane and may optionally host managed execution path
- Useful for fastest adoption and demo environments

### Customer-managed

- Platform provides planning/governance/artifact generation
- Customer executes generated assets in customer infrastructure
- Strong fit for strict enterprise boundary requirements

### Hybrid

- Mixed ownership model
- Typical pattern: platform-managed control plane, customer-managed data execution

## Architectural Constraints

The implementation enforces the following principles:

- generation/control responsibilities remain in control plane
- generated artifacts are runtime-agnostic and portable
- artifacts are not tightly coupled to platform runtime internals
- export package is repository-like and executable outside platform

## API and Metadata Integration

Workspace API endpoints:

- `GET /api/v1/workspaces/deployment-mode`
- `PUT /api/v1/workspaces/deployment-mode`

Project/export reflection:

- project metadata stores deployment mode
- export metadata includes deployment mode and plane-separation hints

## Operational Guidance

- choose `customer-managed` or `hybrid` for strict data boundary enterprises
- retain control-plane audit and policy governance regardless of mode
- define environment-specific execution handoff contracts for generated artifacts
