from app.llm.base import ChatMessage, ChatRequest, GenerateRequest
from app.llm.ollama_adapter import OllamaProvider


class FakeOllamaHttpClient:
    def __init__(self) -> None:
        self.chat_attempts = 0

    def __call__(self, method: str, url: str, payload: dict | None, timeout: float):  # noqa: ANN001, ARG002
        if method == "GET" and url.endswith("/api/tags"):
            return {
                "models": [
                    {"name": "llama3.2:latest", "size": 10, "details": {"family": "llama"}},
                    {"name": "mistral:latest", "size": 11, "details": {"family": "mistral"}},
                ]
            }

        if method == "POST" and url.endswith("/api/chat"):
            self.chat_attempts += 1
            if payload and payload.get("model") == "retry-model" and self.chat_attempts == 1:
                raise RuntimeError("temporary_failure")

            if payload and payload.get("format"):
                return {
                    "message": {"role": "assistant", "content": '{"label":"ok"}'},
                    "prompt_eval_count": 9,
                    "eval_count": 5,
                }

            return {
                "message": {"role": "assistant", "content": "hello from ollama"},
                "prompt_eval_count": 15,
                "eval_count": 8,
            }

        raise AssertionError(f"unexpected call: {method} {url}")


def test_ollama_chat_and_usage_capture() -> None:
    provider = OllamaProvider(http_json_client=FakeOllamaHttpClient())

    response = provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="hi")], model_name="llama3.2:latest"),
        config={"base_url": "http://localhost:11434", "timeout_seconds": 5, "retry_count": 1},
    )

    assert response.output_text == "hello from ollama"
    assert response.prompt_tokens == 15
    assert response.completion_tokens == 8


def test_ollama_retry_and_structured_generation() -> None:
    provider = OllamaProvider(http_json_client=FakeOllamaHttpClient())

    retry_response = provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="retry")], model_name="retry-model"),
        config={"base_url": "http://localhost:11434", "timeout_seconds": 5, "retry_count": 1},
    )
    assert retry_response.output_text == "hello from ollama"

    structured = provider.structured_generate(
        GenerateRequest(prompt="return json", model_name="llama3.2:latest"),
        config={"base_url": "http://localhost:11434", "timeout_seconds": 5, "retry_count": 0},
        json_schema={"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"]},
    )
    assert structured.output_text == '{"label":"ok"}'


def test_ollama_health_and_model_listing() -> None:
    provider = OllamaProvider(http_json_client=FakeOllamaHttpClient())

    health = provider.health_check(config={"base_url": "http://localhost:11434", "timeout_seconds": 5, "retry_count": 0})
    assert health.status == "ok"

    models = provider.list_models(config={"base_url": "http://localhost:11434", "timeout_seconds": 5, "retry_count": 0})
    names = [m.model_name for m in models]
    assert "llama3.2:latest" in names
