from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class OpenAIProviderConfigCreateIn(BaseModel):
    provider_name: str = "openai"
    enabled: bool = True
    base_url: str | None = Field(default=None, max_length=512)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    retry_count: int = Field(default=2, ge=0, le=10)
    metadata: dict[str, Any] = Field(default_factory=dict)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    api_key: str | None = Field(default=None, min_length=1, max_length=4096)
    env_key: str | None = Field(default=None, min_length=2, max_length=120)

    @field_validator("provider_name")
    @classmethod
    def normalize_provider_name(cls, value: str) -> str:
        return value.strip().lower()


class OpenAIProviderConfigUpdateIn(BaseModel):
    enabled: bool | None = None
    base_url: str | None = Field(default=None, max_length=512)
    timeout_seconds: int | None = Field(default=None, ge=1, le=300)
    retry_count: int | None = Field(default=None, ge=0, le=10)
    metadata: dict[str, Any] | None = None
    rotate_secret: bool = False
    secret_backend: Literal["db_encrypted", "env"] | None = None
    secret_name: str | None = Field(default=None, min_length=2, max_length=120)
    api_key: str | None = Field(default=None, min_length=1, max_length=4096)
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class OllamaProviderConfigCreateIn(BaseModel):
    provider_name: str = "ollama"
    enabled: bool = True
    base_url: str = Field(default="http://localhost:11434", min_length=8, max_length=512)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    retry_count: int = Field(default=2, ge=0, le=10)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("provider_name")
    @classmethod
    def normalize_ollama_provider_name(cls, value: str) -> str:
        return value.strip().lower()


class OllamaProviderConfigUpdateIn(BaseModel):
    enabled: bool | None = None
    base_url: str | None = Field(default=None, min_length=8, max_length=512)
    timeout_seconds: int | None = Field(default=None, ge=1, le=300)
    retry_count: int | None = Field(default=None, ge=0, le=10)
    metadata: dict[str, Any] | None = None


class ProviderConfigOut(BaseModel):
    id: str
    provider_name: str
    enabled: bool
    base_url: str | None
    timeout_seconds: int
    retry_count: int
    metadata: dict[str, Any]


class ProviderConnectionTestOut(BaseModel):
    status: str
    detail: str | None = None
    latency_ms: int | None = None


class ProviderModelOut(BaseModel):
    id: str | None = None
    model_name: str
    capability_tags: list[str]
    context_window: int | None = None
    max_output_tokens: int | None = None
    local_private_flag: bool = False
    enterprise_approved_flag: bool = False
    enabled: bool = True
    source: str
