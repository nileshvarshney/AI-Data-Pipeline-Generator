from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ModelRegistryItemOut(BaseModel):
    llm_model_id: str
    provider_config_id: str
    provider_name: str
    model_name: str
    capability_tags: list[str] = []
    context_window: int | None = None
    max_output_tokens: int | None = None
    local_private_flag: bool = False
    enterprise_approved_flag: bool = False
    enabled: bool = True
    source: str = "configured"


class ProviderRegistryItemOut(BaseModel):
    provider_config_id: str
    provider_name: str
    enabled: bool
    base_url: str | None = None
    timeout_seconds: int
    retry_count: int
    models: list[ModelRegistryItemOut]


class FallbackChainItemIn(BaseModel):
    llm_model_id: str


class FallbackChainItemOut(BaseModel):
    llm_model_id: str
    provider_config_id: str
    provider_name: str
    model_name: str


class WorkspaceModelGovernanceOut(BaseModel):
    allowed_model_ids: list[str]
    default_llm_model_id: str | None = None
    enterprise_approved_only_mode: bool = False
    local_only_mode: bool = False
    routing_mode: Literal["manual", "auto"] = "manual"
    fallback_chain: list[FallbackChainItemOut] = []


class SetAllowedModelsIn(BaseModel):
    llm_model_ids: list[str] = Field(default_factory=list)


class SetDefaultModelIn(BaseModel):
    llm_model_id: str | None = None


class SetFallbackChainIn(BaseModel):
    llm_model_ids: list[str] = Field(default_factory=list)


class SetGovernanceModesIn(BaseModel):
    enterprise_approved_only_mode: bool = False
    local_only_mode: bool = False
    routing_mode: Literal["manual", "auto"] = "manual"


class ProviderModelUpsertIn(BaseModel):
    model_name: str
    capability_tags: list[str] = []
    context_window: int | None = None
    max_output_tokens: int | None = None
    local_private_flag: bool = False
    enterprise_approved_flag: bool = False
    enabled: bool = True
