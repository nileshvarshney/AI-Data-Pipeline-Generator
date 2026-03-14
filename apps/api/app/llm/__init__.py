from app.llm.openai_adapter import OpenAIProvider
from app.llm.ollama_adapter import OllamaProvider
from app.llm.registry import provider_registry


def setup_provider_registry() -> None:
    if provider_registry.get("openai") is None:
        provider_registry.register(OpenAIProvider())
    if provider_registry.get("ollama") is None:
        provider_registry.register(OllamaProvider())


__all__ = ["provider_registry", "setup_provider_registry"]
