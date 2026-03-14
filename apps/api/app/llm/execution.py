from __future__ import annotations

import time
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LLMModel, LLMProviderConfig, PromptExecution, WorkspaceAllowedModel, WorkspaceSetting
from app.core.observability import log_event, service_boundary
from app.llm.base import ChatMessage, ChatRequest, GenerateRequest, LLMResponse
from app.llm.registry import ProviderRegistry, provider_registry
from app.secrets import secret_manager


class PromptExecutionService:
    MODEL_GOVERNANCE_KEY = "model_governance"

    def __init__(self, registry: ProviderRegistry) -> None:
        self.registry = registry
        self._logger = logging.getLogger(__name__)

    def execute_chat(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        actor_user_id: str | None,
        provider_config_id: str,
        model_name: str,
        messages: list[dict[str, str]],
        max_output_tokens: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResponse:
        provider_config = self._get_provider_config(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            provider_config_id=provider_config_id,
        )
        llm_model = self._resolve_workspace_model(
            db,
            workspace_id=workspace_id,
            provider_config_id=provider_config_id,
            model_name=model_name,
        )

        provider = self.registry.get(provider_config.provider_name)
        if provider is None:
            raise ValueError("provider_not_registered")

        config = self._provider_runtime_config(db, provider_config)
        chat_request = ChatRequest(
            messages=[
                ChatMessage(
                    role=item["role"],
                    content=item["content"],
                )
                for item in messages
            ],
            model_name=llm_model.model_name,
            max_output_tokens=max_output_tokens or llm_model.max_output_tokens,
            metadata=metadata or {},
        )

        started = time.perf_counter()
        execution = PromptExecution(
            tenant_id=UUID(tenant_id),
            workspace_id=UUID(workspace_id),
            actor_user_id=UUID(actor_user_id) if actor_user_id else None,
            provider_config_id=provider_config.id,
            llm_model_id=llm_model.id,
            prompt_template_id=None,
            status="pending",
            input_prompt="\n".join([f"{m['role']}: {m['content']}" for m in messages]),
            metadata_json=metadata or {},
        )
        db.add(execution)
        db.flush()

        try:
            with service_boundary(
                self._logger,
                service="llm",
                operation="chat",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
            ):
                response = provider.chat(chat_request, config=config)
            elapsed = int((time.perf_counter() - started) * 1000)
            execution.status = "success"
            execution.output_text = response.output_text
            execution.latency_ms = elapsed
            execution.prompt_tokens = response.prompt_tokens
            execution.completion_tokens = response.completion_tokens
            execution.metadata_json = {
                **(metadata or {}),
                "provider": provider_config.provider_name,
                "raw": response.raw_response,
            }
            log_event(
                self._logger,
                "prompt_execution.completed",
                execution_id=str(execution.id),
                status="success",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
                latency_ms=elapsed,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
            )
            db.flush()
            return response
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.perf_counter() - started) * 1000)
            execution.status = "error"
            execution.error_message = str(exc)
            execution.latency_ms = elapsed
            log_event(
                self._logger,
                "prompt_execution.completed",
                execution_id=str(execution.id),
                status="error",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
                latency_ms=elapsed,
                error=str(exc),
            )
            db.flush()
            raise

    def execute_structured_generate(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        actor_user_id: str | None,
        provider_config_id: str,
        model_name: str,
        prompt: str,
        json_schema: dict[str, Any],
        max_output_tokens: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResponse:
        response, _execution = self.execute_structured_generate_with_execution(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            provider_config_id=provider_config_id,
            model_name=model_name,
            prompt=prompt,
            json_schema=json_schema,
            max_output_tokens=max_output_tokens,
            metadata=metadata,
        )
        return response

    def execute_structured_generate_with_execution(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        actor_user_id: str | None,
        provider_config_id: str,
        model_name: str,
        prompt: str,
        json_schema: dict[str, Any],
        max_output_tokens: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[LLMResponse, PromptExecution]:
        provider_config = self._get_provider_config(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            provider_config_id=provider_config_id,
        )
        llm_model = self._resolve_workspace_model(
            db,
            workspace_id=workspace_id,
            provider_config_id=provider_config_id,
            model_name=model_name,
        )

        provider = self.registry.get(provider_config.provider_name)
        if provider is None:
            raise ValueError("provider_not_registered")

        config = self._provider_runtime_config(db, provider_config)
        request = GenerateRequest(
            prompt=prompt,
            model_name=llm_model.model_name,
            max_output_tokens=max_output_tokens or llm_model.max_output_tokens,
            metadata=metadata or {},
        )

        started = time.perf_counter()
        execution = PromptExecution(
            tenant_id=UUID(tenant_id),
            workspace_id=UUID(workspace_id),
            actor_user_id=UUID(actor_user_id) if actor_user_id else None,
            provider_config_id=provider_config.id,
            llm_model_id=llm_model.id,
            prompt_template_id=None,
            status="pending",
            input_prompt=prompt,
            metadata_json=metadata or {},
        )
        db.add(execution)
        db.flush()

        try:
            with service_boundary(
                self._logger,
                service="llm",
                operation="structured_generate",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
            ):
                response = provider.structured_generate(request, config=config, json_schema=json_schema)
            elapsed = int((time.perf_counter() - started) * 1000)
            execution.status = "success"
            execution.output_text = response.output_text
            execution.latency_ms = elapsed
            execution.prompt_tokens = response.prompt_tokens
            execution.completion_tokens = response.completion_tokens
            execution.metadata_json = {
                **(metadata or {}),
                "provider": provider_config.provider_name,
                "raw": response.raw_response,
            }
            log_event(
                self._logger,
                "prompt_execution.completed",
                execution_id=str(execution.id),
                status="success",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
                latency_ms=elapsed,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
            )
            db.flush()
            return response, execution
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.perf_counter() - started) * 1000)
            execution.status = "error"
            execution.error_message = str(exc)
            execution.latency_ms = elapsed
            log_event(
                self._logger,
                "prompt_execution.completed",
                execution_id=str(execution.id),
                status="error",
                provider=provider_config.provider_name,
                model=llm_model.model_name,
                latency_ms=elapsed,
                error=str(exc),
            )
            db.flush()
            raise

    def _provider_runtime_config(self, db: Session, provider_config: LLMProviderConfig) -> dict[str, Any]:
        api_key = None
        if provider_config.secret_reference_id is not None:
            api_key = secret_manager.resolve_secret(db, provider_config.secret_reference_id)

        return {
            "api_key": api_key,
            "base_url": provider_config.base_url,
            "timeout_seconds": provider_config.timeout_seconds,
            "retry_count": provider_config.retry_count,
            "metadata": provider_config.metadata_json or {},
        }

    @staticmethod
    def _get_provider_config(
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        provider_config_id: str,
    ) -> LLMProviderConfig:
        entity = db.scalar(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id == UUID(provider_config_id),
                LLMProviderConfig.tenant_id == UUID(tenant_id),
                LLMProviderConfig.workspace_id == UUID(workspace_id),
                LLMProviderConfig.enabled.is_(True),
            )
        )
        if entity is None:
            raise ValueError("provider_config_not_found")
        return entity

    @staticmethod
    def _resolve_workspace_model(
        db: Session,
        *,
        workspace_id: str,
        provider_config_id: str,
        model_name: str,
    ) -> LLMModel:
        llm_model = db.scalar(
            select(LLMModel).where(
                LLMModel.provider_config_id == UUID(provider_config_id),
                LLMModel.model_name == model_name,
                LLMModel.enabled.is_(True),
            )
        )
        if llm_model is None:
            raise ValueError("llm_model_not_found")

        allowed = db.scalar(
            select(WorkspaceAllowedModel).where(
                WorkspaceAllowedModel.workspace_id == UUID(workspace_id),
                WorkspaceAllowedModel.llm_model_id == llm_model.id,
            )
        )
        if allowed is None:
            raise ValueError("llm_model_not_allowed_for_workspace")

        governance = db.scalar(
            select(WorkspaceSetting).where(
                WorkspaceSetting.workspace_id == UUID(workspace_id),
                WorkspaceSetting.key == PromptExecutionService.MODEL_GOVERNANCE_KEY,
            )
        )
        governance_value = governance.value_json if governance and isinstance(governance.value_json, dict) else {}
        if governance_value.get("enterprise_approved_only_mode") and not llm_model.enterprise_approved_flag:
            raise ValueError("llm_model_not_enterprise_approved")
        if governance_value.get("local_only_mode") and not llm_model.local_private_flag:
            raise ValueError("llm_model_not_local_private")

        return llm_model

prompt_execution_service = PromptExecutionService(provider_registry)
