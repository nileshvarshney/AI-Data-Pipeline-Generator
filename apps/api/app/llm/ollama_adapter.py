from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib import error, request

from app.llm.base import (
    BaseLLMProvider,
    ChatMessage,
    ChatRequest,
    GenerateRequest,
    LLMResponse,
    ModelDescriptor,
    ProviderHealthResult,
)


class OllamaProvider(BaseLLMProvider):
    provider_name = "ollama"

    def __init__(
        self,
        http_json_client: Callable[
            [str, str, dict[str, Any] | None, float],
            dict[str, Any],
        ]
        | None = None,
    ) -> None:
        self._http_json_client = http_json_client or self._http_json_request

    @staticmethod
    def _base_url(config: dict[str, Any]) -> str:
        return str(config.get("base_url") or "http://localhost:11434").rstrip("/")

    @staticmethod
    def _timeout(config: dict[str, Any]) -> float:
        timeout = config.get("timeout_seconds", 30)
        try:
            return float(timeout)
        except Exception:  # noqa: BLE001
            return 30.0

    @staticmethod
    def _retry_count(config: dict[str, Any]) -> int:
        retry_count = config.get("retry_count", 0)
        try:
            return max(0, int(retry_count))
        except Exception:  # noqa: BLE001
            return 0

    @staticmethod
    def _http_json_request(
        method: str,
        url: str,
        payload: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = request.Request(
            url=url,
            method=method,
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with request.urlopen(req, timeout=timeout) as response:  # noqa: S310
                data = response.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"ollama_http_error:{exc.code}:{detail}") from exc

        if not data:
            return {}
        parsed = json.loads(data)
        if not isinstance(parsed, dict):
            raise RuntimeError("ollama_invalid_json_response")
        return parsed

    def _call_with_retry(self, fn: Callable[[], dict[str, Any]], *, retry_count: int) -> dict[str, Any]:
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
            raise RuntimeError("ollama_call_failed_without_error")
        raise last_error

    @staticmethod
    def _as_chat_messages(messages: list[ChatMessage]) -> list[dict[str, str]]:
        return [{"role": message.role, "content": message.content} for message in messages]

    @staticmethod
    def _parse_chat_response(response: dict[str, Any], *, model_name: str) -> LLMResponse:
        message = response.get("message", {})
        output_text = ""
        if isinstance(message, dict):
            output_text = str(message.get("content") or "")
        if not output_text:
            output_text = str(response.get("response") or "")

        prompt_tokens = response.get("prompt_eval_count")
        completion_tokens = response.get("eval_count")

        return LLMResponse(
            output_text=output_text,
            model_name=model_name,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
            raw_response=response,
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
        base_url = self._base_url(config)
        timeout = self._timeout(config)
        retry_count = self._retry_count(config)

        payload: dict[str, Any] = {
            "model": request.model_name,
            "messages": self._as_chat_messages(request.messages),
            "stream": False,
        }
        if request.max_output_tokens is not None:
            payload["options"] = {"num_predict": request.max_output_tokens}

        def run() -> dict[str, Any]:
            return self._http_json_client("POST", f"{base_url}/api/chat", payload, timeout)

        response = self._call_with_retry(run, retry_count=retry_count)
        return self._parse_chat_response(response, model_name=request.model_name)

    def structured_generate(
        self,
        request: GenerateRequest,
        *,
        config: dict[str, Any],
        json_schema: dict[str, Any],
    ) -> LLMResponse:
        base_url = self._base_url(config)
        timeout = self._timeout(config)
        retry_count = self._retry_count(config)

        payload: dict[str, Any] = {
            "model": request.model_name,
            "messages": [{"role": "user", "content": request.prompt}],
            "stream": False,
            "format": json_schema,
        }
        if request.max_output_tokens is not None:
            payload["options"] = {"num_predict": request.max_output_tokens}

        def run() -> dict[str, Any]:
            return self._http_json_client("POST", f"{base_url}/api/chat", payload, timeout)

        response = self._call_with_retry(run, retry_count=retry_count)
        parsed = self._parse_chat_response(response, model_name=request.model_name)
        if parsed.output_text:
            json.loads(parsed.output_text)
        return parsed

    def health_check(self, *, config: dict[str, Any]) -> ProviderHealthResult:
        started = time.perf_counter()
        base_url = self._base_url(config)
        timeout = self._timeout(config)
        retry_count = self._retry_count(config)
        try:
            self._call_with_retry(
                lambda: self._http_json_client("GET", f"{base_url}/api/tags", None, timeout),
                retry_count=retry_count,
            )
            elapsed = int((time.perf_counter() - started) * 1000)
            return ProviderHealthResult(status="ok", latency_ms=elapsed, detail="reachable")
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.perf_counter() - started) * 1000)
            return ProviderHealthResult(status="error", latency_ms=elapsed, detail=str(exc))

    def list_models(self, *, config: dict[str, Any]) -> list[ModelDescriptor]:
        base_url = self._base_url(config)
        timeout = self._timeout(config)
        retry_count = self._retry_count(config)

        response = self._call_with_retry(
            lambda: self._http_json_client("GET", f"{base_url}/api/tags", None, timeout),
            retry_count=retry_count,
        )

        models_payload = response.get("models", [])
        if not isinstance(models_payload, list):
            return []

        models: list[ModelDescriptor] = []
        for item in models_payload:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("model")
            if not name:
                continue
            details = item.get("details", {})
            metadata = {
                "digest": item.get("digest"),
                "size": item.get("size"),
                "details": details if isinstance(details, dict) else {},
                "local_private_flag": True,
            }
            models.append(
                ModelDescriptor(
                    model_name=str(name),
                    capability_tags=["chat", "local"],
                    metadata=metadata,
                )
            )
        return models
