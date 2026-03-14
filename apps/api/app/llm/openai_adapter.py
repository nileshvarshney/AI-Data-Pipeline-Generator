from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from app.llm.base import (
    BaseLLMProvider,
    ChatMessage,
    ChatRequest,
    GenerateRequest,
    LLMResponse,
    ModelDescriptor,
    ProviderHealthResult,
)


class OpenAIProvider(BaseLLMProvider):
    provider_name = "openai"

    def __init__(self, client_factory: Callable[..., Any] | None = None) -> None:
        if client_factory is not None:
            self._client_factory = client_factory
            return

        try:
            from openai import OpenAI
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("openai_package_not_installed") from exc

        self._client_factory = OpenAI

    def _build_client(self, *, config: dict[str, Any]):
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("missing_openai_api_key")

        return self._client_factory(
            api_key=api_key,
            base_url=config.get("base_url") or None,
            timeout=config.get("timeout_seconds") or 30,
        )

    @staticmethod
    def _retry_count(config: dict[str, Any]) -> int:
        retry_count = config.get("retry_count", 0)
        try:
            return max(0, int(retry_count))
        except Exception:  # noqa: BLE001
            return 0

    def _call_with_retry(self, fn: Callable[[], Any], *, retry_count: int) -> Any:
        last_error: Exception | None = None
        for attempt in range(retry_count + 1):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt >= retry_count:
                    break
                time.sleep(min(0.2 * (2**attempt), 1.5))
        if last_error is None:
            raise RuntimeError("openai_call_failed_without_error")
        raise last_error

    @staticmethod
    def _as_chat_messages(messages: list[ChatMessage]) -> list[dict[str, str]]:
        return [{"role": message.role, "content": message.content} for message in messages]

    @staticmethod
    def _parse_chat_response(response: Any, *, model_name: str) -> LLMResponse:
        output_text = ""
        choices = getattr(response, "choices", None) or []
        if choices:
            message = getattr(choices[0], "message", None)
            output_text = getattr(message, "content", "") or ""

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
        completion_tokens = getattr(usage, "completion_tokens", None) if usage else None

        return LLMResponse(
            output_text=output_text,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            raw_response=response.model_dump() if hasattr(response, "model_dump") else {},
        )

    def generate(self, request: GenerateRequest, *, config: dict[str, Any]) -> LLMResponse:
        chat_request = ChatRequest(
            messages=[ChatMessage(role="user", content=request.prompt)],
            model_name=request.model_name,
            max_output_tokens=request.max_output_tokens,
            metadata=request.metadata,
        )
        return self.chat(chat_request, config=config)

    def chat(self, request: ChatRequest, *, config: dict[str, Any]) -> LLMResponse:
        client = self._build_client(config=config)
        retry_count = self._retry_count(config)

        def run():
            return client.chat.completions.create(
                model=request.model_name,
                messages=self._as_chat_messages(request.messages),
                max_tokens=request.max_output_tokens,
                timeout=config.get("timeout_seconds") or 30,
            )

        response = self._call_with_retry(run, retry_count=retry_count)
        return self._parse_chat_response(response, model_name=request.model_name)

    def structured_generate(
        self,
        request: GenerateRequest,
        *,
        config: dict[str, Any],
        json_schema: dict[str, Any],
    ) -> LLMResponse:
        client = self._build_client(config=config)
        retry_count = self._retry_count(config)

        def run():
            return client.chat.completions.create(
                model=request.model_name,
                messages=[{"role": "user", "content": request.prompt}],
                max_tokens=request.max_output_tokens,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "structured_output",
                        "schema": json_schema,
                        "strict": True,
                    },
                },
                timeout=config.get("timeout_seconds") or 30,
            )

        response = self._call_with_retry(run, retry_count=retry_count)
        parsed = self._parse_chat_response(response, model_name=request.model_name)

        # Validate JSON payload shape where possible.
        if parsed.output_text:
            json.loads(parsed.output_text)
        return parsed

    def health_check(self, *, config: dict[str, Any]) -> ProviderHealthResult:
        started = time.perf_counter()
        try:
            client = self._build_client(config=config)
            retry_count = self._retry_count(config)

            def run():
                return client.models.list(timeout=config.get("timeout_seconds") or 30)

            self._call_with_retry(run, retry_count=retry_count)
            elapsed = int((time.perf_counter() - started) * 1000)
            return ProviderHealthResult(status="ok", latency_ms=elapsed, detail="reachable")
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.perf_counter() - started) * 1000)
            return ProviderHealthResult(status="error", latency_ms=elapsed, detail=str(exc))

    def list_models(self, *, config: dict[str, Any]) -> list[ModelDescriptor]:
        client = self._build_client(config=config)
        retry_count = self._retry_count(config)

        def run():
            return client.models.list(timeout=config.get("timeout_seconds") or 30)

        response = self._call_with_retry(run, retry_count=retry_count)

        data = getattr(response, "data", None) or []
        return [
            ModelDescriptor(model_name=getattr(item, "id", "unknown"), metadata={"owned_by": getattr(item, "owned_by", None)})
            for item in data
            if getattr(item, "id", None)
        ]
