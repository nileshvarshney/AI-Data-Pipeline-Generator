from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatMessageIn(BaseModel):
    role: str
    content: str


class GenerateChatIn(BaseModel):
    provider_config_id: str | None = None
    model_name: str | None = None
    max_output_tokens: int | None = Field(default=None, ge=1)
    routing_mode: Literal["manual", "auto"] | None = None
    messages: list[ChatMessageIn]
    metadata: dict = {}


class GenerateChatOut(BaseModel):
    provider_config_id: str
    provider_name: str
    model_name: str
    output_text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    routed_via: str = "manual"
    fallback_used: bool = False


class PromptExecutionHistoryItemOut(BaseModel):
    id: str
    provider: str | None = None
    model: str | None = None
    template_name: str | None = None
    latency_ms: int | None = None
    status: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    created_at: datetime


class PromptExecutionHistoryListOut(BaseModel):
    items: list[PromptExecutionHistoryItemOut]
