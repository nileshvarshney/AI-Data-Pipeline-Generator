from types import SimpleNamespace

from app.llm.base import ChatMessage, ChatRequest, GenerateRequest
from app.llm.openai_adapter import OpenAIProvider


class FakeResponse:
    def __init__(self, content: str, prompt_tokens: int = 11, completion_tokens: int = 7):
        self.choices = [SimpleNamespace(message=SimpleNamespace(content=content))]
        self.usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)

    def model_dump(self):
        return {"id": "resp_1"}


class FakeModelsResponse:
    def __init__(self):
        self.data = [
            SimpleNamespace(id="gpt-4o-mini", owned_by="openai"),
            SimpleNamespace(id="gpt-4.1-mini", owned_by="openai"),
        ]


class FakeClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create_chat))
        self.models = SimpleNamespace(list=self.list_models)
        self.chat_attempts = 0

    def create_chat(self, **kwargs):
        self.chat_attempts += 1
        if self.chat_attempts == 1 and kwargs.get("model") == "retry-model":
            raise RuntimeError("temporary_failure")
        if kwargs.get("response_format"):
            return FakeResponse('{"label":"ok"}')
        return FakeResponse("hello world")

    def list_models(self, **kwargs):  # noqa: ARG002
        return FakeModelsResponse()


def test_openai_chat_and_usage_capture() -> None:
    client = FakeClient()
    provider = OpenAIProvider(client_factory=lambda **_: client)

    response = provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="hi")], model_name="gpt-4o-mini"),
        config={"api_key": "test", "timeout_seconds": 5, "retry_count": 1},
    )

    assert response.output_text == "hello world"
    assert response.prompt_tokens == 11
    assert response.completion_tokens == 7


def test_openai_retry_and_structured_generation() -> None:
    client = FakeClient()
    provider = OpenAIProvider(client_factory=lambda **_: client)

    retry_response = provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="retry")], model_name="retry-model"),
        config={"api_key": "test", "timeout_seconds": 5, "retry_count": 1},
    )
    assert retry_response.output_text == "hello world"

    structured = provider.structured_generate(
        GenerateRequest(prompt="return json", model_name="gpt-4o-mini"),
        config={"api_key": "test", "timeout_seconds": 5, "retry_count": 0},
        json_schema={"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"]},
    )
    assert structured.output_text == '{"label":"ok"}'


def test_openai_health_and_model_listing() -> None:
    client = FakeClient()
    provider = OpenAIProvider(client_factory=lambda **_: client)

    health = provider.health_check(config={"api_key": "test", "timeout_seconds": 5, "retry_count": 0})
    assert health.status == "ok"

    models = provider.list_models(config={"api_key": "test", "timeout_seconds": 5, "retry_count": 0})
    names = [m.model_name for m in models]
    assert "gpt-4o-mini" in names
