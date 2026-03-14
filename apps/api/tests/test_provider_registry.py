from app.llm.base import ChatRequest, GenerateRequest, LLMResponse, ProviderHealthResult
from app.llm.registry import ProviderRegistry


class DummyProvider:
    provider_name = "dummy"

    def generate(self, request: GenerateRequest, *, config: dict) -> LLMResponse:  # noqa: ARG002
        return LLMResponse(output_text=request.prompt, model_name=request.model_name)

    def chat(self, request: ChatRequest, *, config: dict) -> LLMResponse:  # noqa: ARG002
        return LLMResponse(output_text=request.messages[-1].content, model_name=request.model_name)

    def health_check(self, *, config: dict) -> ProviderHealthResult:  # noqa: ARG002
        return ProviderHealthResult(status="ok", detail="healthy")


def test_provider_registry_register_and_get() -> None:
    registry = ProviderRegistry()
    provider = DummyProvider()

    registry.register(provider)

    resolved = registry.get("dummy")
    assert resolved is provider
    assert registry.list_provider_names() == ["dummy"]


def test_provider_registry_rejects_duplicates() -> None:
    registry = ProviderRegistry()
    registry.register(DummyProvider())

    try:
        registry.register(DummyProvider())
    except ValueError as exc:
        assert "provider_already_registered" in str(exc)
    else:
        raise AssertionError("Expected duplicate registration to raise ValueError")
