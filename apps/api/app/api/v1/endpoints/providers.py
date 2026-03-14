from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.db.models import LLMModel, LLMProviderConfig, User, Workspace
from app.db.session import get_db
from app.llm.registry import provider_registry
from app.schemas.provider import (
    OpenAIProviderConfigCreateIn,
    OpenAIProviderConfigUpdateIn,
    ProviderConfigOut,
    ProviderConnectionTestOut,
    ProviderModelOut,
)
from app.secrets import secret_manager
from app.services.audit import write_audit_log
from app.services.provider_config import ProviderConfigCreate, ProviderConfigUpdate, provider_config_service

router = APIRouter(prefix="/admin/providers/openai", tags=["providers"])
admin_required = Depends(require_permissions({"auth.manage"}))


def _serialize_provider_config(config: LLMProviderConfig) -> ProviderConfigOut:
    return ProviderConfigOut(
        id=str(config.id),
        provider_name=config.provider_name,
        enabled=config.enabled,
        base_url=config.base_url,
        timeout_seconds=config.timeout_seconds,
        retry_count=config.retry_count,
        metadata=config.metadata_json or {},
    )


def _runtime_config(db: Session, config: LLMProviderConfig) -> dict:
    api_key = None
    if config.secret_reference_id is not None:
        api_key = secret_manager.resolve_secret(db, config.secret_reference_id)
    return {
        "api_key": api_key,
        "base_url": config.base_url,
        "timeout_seconds": config.timeout_seconds,
        "retry_count": config.retry_count,
        "metadata": config.metadata_json or {},
    }


@router.get("/config", response_model=list[ProviderConfigOut], dependencies=[admin_required])
def list_openai_provider_configs(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[ProviderConfigOut]:
    configs = provider_config_service.list_configs(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    return [_serialize_provider_config(config) for config in configs if config.provider_name == "openai"]


@router.post("/config", response_model=ProviderConfigOut, dependencies=[admin_required])
def create_openai_provider_config(
    payload: OpenAIProviderConfigCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ProviderConfigOut:
    if payload.provider_name.lower() != "openai":
        raise HTTPException(status_code=400, detail="provider_name_must_be_openai")
    if payload.secret_backend == "db_encrypted" and not payload.api_key:
        raise HTTPException(status_code=400, detail="api_key_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    existing = db.scalar(
        select(LLMProviderConfig).where(
            LLMProviderConfig.tenant_id == user.tenant_id,
            LLMProviderConfig.workspace_id == workspace.id,
            LLMProviderConfig.provider_name == "openai",
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="openai_provider_config_already_exists")

    try:
        reference = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="provider_credential",
            secret_value=payload.api_key,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"provider": "openai", "workspace_id": str(workspace.id)},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    entity = provider_config_service.create_config(
        db,
        ProviderConfigCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            provider_name="openai",
            enabled=payload.enabled,
            base_url=payload.base_url,
            timeout_seconds=payload.timeout_seconds,
            retry_count=payload.retry_count,
            metadata=payload.metadata,
            secret_reference_id=str(reference.id),
        ),
    )

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="provider.openai.config.create",
        target_type="llm_provider_config",
        target_id=str(entity.id),
        metadata={"provider_name": entity.provider_name, "enabled": entity.enabled},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(entity)
    return _serialize_provider_config(entity)


@router.put("/config/{provider_config_id}", response_model=ProviderConfigOut, dependencies=[admin_required])
def update_openai_provider_config(
    provider_config_id: str,
    payload: OpenAIProviderConfigUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ProviderConfigOut:
    try:
        entity = provider_config_service.update_config(
            db,
            provider_config_id=provider_config_id,
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            payload=ProviderConfigUpdate(
                enabled=payload.enabled,
                base_url=payload.base_url,
                timeout_seconds=payload.timeout_seconds,
                retry_count=payload.retry_count,
                metadata=payload.metadata,
            ),
        )
    except ValueError as exc:
        if str(exc) == "provider_config_not_found":
            raise HTTPException(status_code=404, detail="provider_config_not_found") from exc
        raise

    if entity.provider_name != "openai":
        raise HTTPException(status_code=400, detail="provider_is_not_openai")

    if payload.rotate_secret:
        if not payload.secret_name:
            raise HTTPException(status_code=400, detail="secret_name_required")
        if payload.secret_backend == "db_encrypted" and not payload.api_key:
            raise HTTPException(status_code=400, detail="api_key_required_for_db_encrypted")
        if payload.secret_backend == "env" and not payload.env_key:
            raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")
        try:
            reference = secret_manager.create_secret_reference(
                db,
                tenant_id=user.tenant_id,
                workspace_id=workspace.id,
                created_by_user_id=user.id,
                name=payload.secret_name,
                secret_kind="provider_credential",
                secret_value=payload.api_key,
                backend=payload.secret_backend,
                external_key=payload.env_key,
                metadata={"provider": "openai", "workspace_id": str(workspace.id)},
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        entity.secret_reference_id = reference.id

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="provider.openai.config.update",
        target_type="llm_provider_config",
        target_id=str(entity.id),
        metadata={"enabled": entity.enabled, "retry_count": entity.retry_count},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(entity)
    return _serialize_provider_config(entity)


@router.post(
    "/config/{provider_config_id}/test",
    response_model=ProviderConnectionTestOut,
    dependencies=[admin_required],
)
def test_openai_connection(
    provider_config_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ProviderConnectionTestOut:
    config = db.scalar(
        select(LLMProviderConfig).where(
            LLMProviderConfig.id == UUID(provider_config_id),
            LLMProviderConfig.tenant_id == user.tenant_id,
            LLMProviderConfig.workspace_id == workspace.id,
        )
    )
    if config is None:
        raise HTTPException(status_code=404, detail="provider_config_not_found")
    if config.provider_name != "openai":
        raise HTTPException(status_code=400, detail="provider_is_not_openai")

    provider = provider_registry.get("openai")
    if provider is None:
        raise HTTPException(status_code=503, detail="openai_provider_not_registered")

    health = provider.health_check(config=_runtime_config(db, config))

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="provider.openai.connection.test",
        target_type="llm_provider_config",
        target_id=str(config.id),
        metadata={"status": health.status, "detail": health.detail},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    return ProviderConnectionTestOut(
        status=health.status,
        detail=health.detail,
        latency_ms=health.latency_ms,
    )


@router.get(
    "/config/{provider_config_id}/models",
    response_model=list[ProviderModelOut],
    dependencies=[admin_required],
)
def list_openai_models(
    provider_config_id: str,
    include_remote: bool = Query(default=True),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[ProviderModelOut]:
    config = db.scalar(
        select(LLMProviderConfig).where(
            LLMProviderConfig.id == UUID(provider_config_id),
            LLMProviderConfig.tenant_id == user.tenant_id,
            LLMProviderConfig.workspace_id == workspace.id,
        )
    )
    if config is None:
        raise HTTPException(status_code=404, detail="provider_config_not_found")
    if config.provider_name != "openai":
        raise HTTPException(status_code=400, detail="provider_is_not_openai")

    configured_models = db.scalars(
        select(LLMModel).where(LLMModel.provider_config_id == config.id)
    ).all()

    items: list[ProviderModelOut] = [
        ProviderModelOut(
            id=str(model.id),
            model_name=model.model_name,
            capability_tags=model.capability_tags,
            context_window=model.context_window,
            max_output_tokens=model.max_output_tokens,
            local_private_flag=model.local_private_flag,
            enterprise_approved_flag=model.enterprise_approved_flag,
            enabled=model.enabled,
            source="configured",
        )
        for model in configured_models
    ]

    if include_remote:
        provider = provider_registry.get("openai")
        if provider is not None:
            try:
                remote_models = provider.list_models(config=_runtime_config(db, config))
                existing = {item.model_name for item in items}
                for model in remote_models:
                    if model.model_name in existing:
                        continue
                    items.append(
                        ProviderModelOut(
                            id=None,
                            model_name=model.model_name,
                            capability_tags=model.capability_tags,
                            context_window=model.context_window,
                            max_output_tokens=model.max_output_tokens,
                            local_private_flag=False,
                            enterprise_approved_flag=False,
                            enabled=True,
                            source="remote",
                        )
                    )
            except Exception:
                # fallback to configured models only
                pass

    return sorted(items, key=lambda item: item.model_name)
