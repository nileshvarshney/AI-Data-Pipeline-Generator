from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ChatMessage:
    role: str
    content: str


@dataclass(slots=True)
class GenerateRequest:
    prompt: str
    model_name: str
    max_output_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChatRequest:
    messages: list[ChatMessage]
    model_name: str
    max_output_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class LLMResponse:
    output_text: str
    model_name: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ModelDescriptor:
    model_name: str
    capability_tags: list[str] = field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderHealthResult:
    status: str
    detail: str | None = None
    latency_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseLLMProvider(ABC):
    provider_name: str

    @abstractmethod
    def generate(self, request: GenerateRequest, *, config: dict[str, Any]) -> LLMResponse:
        raise NotImplementedError

    @abstractmethod
    def chat(self, request: ChatRequest, *, config: dict[str, Any]) -> LLMResponse:
        raise NotImplementedError

    @abstractmethod
    def health_check(self, *, config: dict[str, Any]) -> ProviderHealthResult:
        raise NotImplementedError

    def structured_generate(
        self,
        request: GenerateRequest,
        *,
        config: dict[str, Any],
        json_schema: dict[str, Any],
    ) -> LLMResponse:
        raise NotImplementedError("structured_generate_not_supported")

    def list_models(self, *, config: dict[str, Any]) -> list[ModelDescriptor]:
        raise NotImplementedError("model_listing_not_supported")
