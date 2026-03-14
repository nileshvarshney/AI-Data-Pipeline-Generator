# LLM Provider Design

## Goals

- Support multiple providers with a common execution contract
- Preserve governance controls at workspace level
- Capture auditable execution metadata
- Allow robust fallback and compare workflows

## Design Overview

The LLM subsystem is built around a provider interface, a runtime registry, and persistence models for configuration, models, and execution logs.

```mermaid
flowchart LR
  API[LLM Endpoints / Services] --> REG[Provider Registry]
  REG --> OA[OpenAI Adapter]
  REG --> OL[Ollama Adapter]

  API --> CFG[(LLMProviderConfig)]
  API --> MODELS[(LLMModel)]
  API --> GOV[(WorkspaceAllowedModel + Settings)]
  API --> EXEC[(PromptExecution)]
```

## Core Components

- `app/llm/base.py`: provider interface for chat/generate/structured output/health
- `app/llm/registry.py`: provider registration and lookup
- `app/llm/openai_adapter.py`: OpenAI implementation
- `app/llm/ollama_adapter.py`: Ollama implementation for local/self-hosted models
- `app/llm/execution.py`: execution orchestration with governance and fallback behavior

## Persistence Model

- `LLMProviderConfig`: provider-level runtime config and secret reference
- `LLMModel`: model catalog and capability metadata
- `WorkspaceAllowedModel`: workspace-level allowlist
- `PromptTemplate`: template definitions and versions
- `PromptExecution`: execution telemetry and traceability

Key metadata captured includes:

- provider/model identity
- status and error (if any)
- latency
- token usage when available
- template version and prompt variables metadata
- fallback usage context

## Governance and Routing

Workspace governance supports:

- allowed model restrictions
- default provider/model
- enterprise-approved-only mode
- local-only mode
- fallback chain
- automatic routing placeholder based on capability tags

Execution layer enforces restrictions before adapter calls.

## Fallback Behavior

When primary model execution fails:

1. Evaluate configured fallback chain
2. Attempt models in order
3. Persist each attempt outcome
4. Mark final selected model in prompt execution history

This provides operational resilience while preserving observability.

## Health and Administration

Admin endpoints support:

- create/update provider configs
- test provider connectivity
- list configured/discovered models

Health checks are adapter-driven and configuration-aware.

## Security and Secret Handling

Provider credentials are resolved through secret references. API responses avoid returning plaintext secrets and redaction is applied where relevant.

## Planned Extensions

- Additional providers using same adapter contract
- richer capability-based routing policies
- policy-based cost/latency optimization selectors
- provider SLA and budget aware decisioning
