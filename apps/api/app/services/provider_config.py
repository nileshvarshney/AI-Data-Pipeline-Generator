from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import LLMModel, LLMProviderConfig


@dataclass(slots=True)
class ProviderConfigCreate:
    tenant_id: str
    workspace_id: str | None
    provider_name: str
    enabled: bool = True
    base_url: str | None = None
    timeout_seconds: int = 30
    retry_count: int = 2
    metadata: dict[str, Any] = field(default_factory=dict)
    secret_reference_id: str | None = None


@dataclass(slots=True)
class ProviderConfigUpdate:
    enabled: bool | None = None
    base_url: str | None = None
    timeout_seconds: int | None = None
    retry_count: int | None = None
    metadata: dict[str, Any] | None = None
    secret_reference_id: str | None = None


@dataclass(slots=True)
class ModelCreate:
    provider_config_id: str
    model_name: str
    capability_tags: list[str] = field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    local_private_flag: bool = False
    enterprise_approved_flag: bool = False
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderConfigService:
    def list_configs(self, db: Session, *, tenant_id: str, workspace_id: str | None) -> list[LLMProviderConfig]:
        if workspace_id is None:
            stmt = select(LLMProviderConfig).where(
                LLMProviderConfig.tenant_id == UUID(tenant_id),
                LLMProviderConfig.workspace_id.is_(None),
            )
        else:
            stmt = select(LLMProviderConfig).where(
                LLMProviderConfig.tenant_id == UUID(tenant_id),
                LLMProviderConfig.workspace_id == UUID(workspace_id),
            )
        return db.scalars(stmt.order_by(LLMProviderConfig.provider_name.asc())).all()

    def create_config(self, db: Session, payload: ProviderConfigCreate) -> LLMProviderConfig:
        entity = LLMProviderConfig(
            tenant_id=UUID(payload.tenant_id),
            workspace_id=UUID(payload.workspace_id) if payload.workspace_id else None,
            provider_name=payload.provider_name.strip().lower(),
            enabled=payload.enabled,
            base_url=payload.base_url,
            timeout_seconds=payload.timeout_seconds,
            retry_count=payload.retry_count,
            metadata_json=payload.metadata,
            secret_reference_id=UUID(payload.secret_reference_id)
            if payload.secret_reference_id
            else None,
        )
        db.add(entity)
        db.flush()
        return entity

    def update_config(
        self,
        db: Session,
        *,
        provider_config_id: str,
        tenant_id: str,
        workspace_id: str | None,
        payload: ProviderConfigUpdate,
    ) -> LLMProviderConfig:
        entity = self._get_scoped_config(
            db,
            provider_config_id=provider_config_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        if entity is None:
            raise ValueError("provider_config_not_found")

        if payload.enabled is not None:
            entity.enabled = payload.enabled
        if payload.base_url is not None:
            entity.base_url = payload.base_url
        if payload.timeout_seconds is not None:
            entity.timeout_seconds = payload.timeout_seconds
        if payload.retry_count is not None:
            entity.retry_count = payload.retry_count
        if payload.metadata is not None:
            entity.metadata_json = payload.metadata
        if payload.secret_reference_id is not None:
            entity.secret_reference_id = UUID(payload.secret_reference_id)

        db.flush()
        return entity

    def delete_config(
        self,
        db: Session,
        *,
        provider_config_id: str,
        tenant_id: str,
        workspace_id: str | None,
    ) -> bool:
        entity = self._get_scoped_config(
            db,
            provider_config_id=provider_config_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        if entity is None:
            return False
        db.delete(entity)
        db.flush()
        return True

    def create_model(self, db: Session, payload: ModelCreate) -> LLMModel:
        model = LLMModel(
            provider_config_id=UUID(payload.provider_config_id),
            model_name=payload.model_name,
            capability_tags=payload.capability_tags,
            context_window=payload.context_window,
            max_output_tokens=payload.max_output_tokens,
            local_private_flag=payload.local_private_flag,
            enterprise_approved_flag=payload.enterprise_approved_flag,
            enabled=payload.enabled,
            metadata_json=payload.metadata,
        )
        db.add(model)
        db.flush()
        return model

    def _get_scoped_config(
        self,
        db: Session,
        *,
        provider_config_id: str,
        tenant_id: str,
        workspace_id: str | None,
    ) -> LLMProviderConfig | None:
        if workspace_id is None:
            workspace_filter = LLMProviderConfig.workspace_id.is_(None)
        else:
            workspace_filter = LLMProviderConfig.workspace_id == UUID(workspace_id)

        return db.scalar(
            select(LLMProviderConfig).where(
                and_(
                    LLMProviderConfig.id == UUID(provider_config_id),
                    LLMProviderConfig.tenant_id == UUID(tenant_id),
                    workspace_filter,
                )
            )
        )


provider_config_service = ProviderConfigService()
