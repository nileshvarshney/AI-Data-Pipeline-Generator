from __future__ import annotations

from app.llm.base import BaseLLMProvider


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, BaseLLMProvider] = {}

    def register(self, provider: BaseLLMProvider) -> None:
        name = provider.provider_name.strip().lower()
        if not name:
            raise ValueError("provider_name_required")
        if name in self._providers:
            raise ValueError(f"provider_already_registered:{name}")
        self._providers[name] = provider

    def get(self, provider_name: str) -> BaseLLMProvider | None:
        return self._providers.get(provider_name.strip().lower())

    def list_provider_names(self) -> list[str]:
        return sorted(self._providers.keys())


provider_registry = ProviderRegistry()
