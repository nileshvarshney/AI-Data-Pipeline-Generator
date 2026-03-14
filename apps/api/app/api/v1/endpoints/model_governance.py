from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.db.models import LLMModel, LLMProviderConfig, User, Workspace, WorkspaceAllowedModel, WorkspaceSetting
from app.db.session import get_db
from app.llm.registry import provider_registry
from app.schemas.model_governance import (
    FallbackChainItemOut,
    ModelRegistryItemOut,
    ProviderRegistryItemOut,
    ProviderModelUpsertIn,
    SetAllowedModelsIn,
    SetDefaultModelIn,
    SetFallbackChainIn,
    SetGovernanceModesIn,
    WorkspaceModelGovernanceOut,
)
from app.services.audit import write_audit_log
from app.services.provider_config import ModelCreate, provider_config_service

router = APIRouter(prefix="/model-governance", tags=["model-governance"])
workspace_admin_required = Depends(require_permissions({"workspace.manage"}))
MODEL_GOVERNANCE_KEY = "model_governance"


def _default_governance() -> dict[str, Any]:
    return {
        "default_llm_model_id": None,
        "enterprise_approved_only_mode": False,
        "local_only_mode": False,
        "routing_mode": "manual",
        "fallback_chain": [],
    }


def _load_governance(db: Session, workspace_id: UUID) -> dict[str, Any]:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace_id,
            WorkspaceSetting.key == MODEL_GOVERNANCE_KEY,
        )
    )
    merged = _default_governance()
    if setting is not None and isinstance(setting.value_json, dict):
        merged.update(setting.value_json)
    return merged


def _save_governance(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    value: dict[str, Any],
) -> None:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace_id,
            WorkspaceSetting.key == MODEL_GOVERNANCE_KEY,
        )
    )
    if setting is None:
        setting = WorkspaceSetting(
            workspace_id=workspace_id,
            key=MODEL_GOVERNANCE_KEY,
            value_json=value,
            updated_by_user_id=user_id,
        )
        db.add(setting)
    else:
        setting.value_json = value
        setting.updated_by_user_id = user_id
    db.flush()


def _workspace_model_index(db: Session, *, tenant_id: UUID, workspace_id: UUID) -> dict[str, LLMModel]:
    rows = db.scalars(
        select(LLMModel)
        .join(LLMProviderConfig, LLMProviderConfig.id == LLMModel.provider_config_id)
        .where(
            LLMProviderConfig.tenant_id == tenant_id,
            LLMProviderConfig.workspace_id == workspace_id,
        )
    ).all()
    return {str(row.id): row for row in rows}


def _governance_out(
    db: Session,
    *,
    tenant_id: UUID,
    workspace_id: UUID,
) -> WorkspaceModelGovernanceOut:
    model_index = _workspace_model_index(db, tenant_id=tenant_id, workspace_id=workspace_id)
    allowed_ids = [
        str(row.llm_model_id)
        for row in db.scalars(
            select(WorkspaceAllowedModel).where(WorkspaceAllowedModel.workspace_id == workspace_id)
        ).all()
        if str(row.llm_model_id) in model_index
    ]

    governance = _load_governance(db, workspace_id)
    fallback_items: list[FallbackChainItemOut] = []
    for item in governance.get("fallback_chain", []):
        if not isinstance(item, dict):
            continue
        llm_model_id = item.get("llm_model_id")
        if not llm_model_id:
            continue
        model = model_index.get(str(llm_model_id))
        if model is None:
            continue
        provider = db.get(LLMProviderConfig, model.provider_config_id)
        if provider is None:
            continue
        fallback_items.append(
            FallbackChainItemOut(
                llm_model_id=str(model.id),
                provider_config_id=str(provider.id),
                provider_name=provider.provider_name,
                model_name=model.model_name,
            )
        )

    default_llm_model_id = governance.get("default_llm_model_id")
    if default_llm_model_id and default_llm_model_id not in model_index:
        default_llm_model_id = None

    return WorkspaceModelGovernanceOut(
        allowed_model_ids=allowed_ids,
        default_llm_model_id=default_llm_model_id,
        enterprise_approved_only_mode=bool(governance.get("enterprise_approved_only_mode", False)),
        local_only_mode=bool(governance.get("local_only_mode", False)),
        routing_mode="auto" if governance.get("routing_mode") == "auto" else "manual",
        fallback_chain=fallback_items,
    )


@router.get(
    "/registry",
    response_model=list[ProviderRegistryItemOut],
    dependencies=[workspace_admin_required],
)
def list_model_registry(
    include_discovered: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[ProviderRegistryItemOut]:
    providers = db.scalars(
        select(LLMProviderConfig).where(
            LLMProviderConfig.tenant_id == user.tenant_id,
            LLMProviderConfig.workspace_id == workspace.id,
        )
    ).all()

    output: list[ProviderRegistryItemOut] = []
    for provider in providers:
        models = db.scalars(
            select(LLMModel).where(LLMModel.provider_config_id == provider.id)
        ).all()
        model_items = [
            ModelRegistryItemOut(
                llm_model_id=str(model.id),
                provider_config_id=str(provider.id),
                provider_name=provider.provider_name,
                model_name=model.model_name,
                capability_tags=model.capability_tags,
                context_window=model.context_window,
                max_output_tokens=model.max_output_tokens,
                local_private_flag=model.local_private_flag,
                enterprise_approved_flag=model.enterprise_approved_flag,
                enabled=model.enabled,
                source="configured",
            )
            for model in models
        ]

        if include_discovered:
            adapter = provider_registry.get(provider.provider_name)
            if adapter is not None:
                try:
                    discovered = adapter.list_models(
                        config={
                            "base_url": provider.base_url,
                            "timeout_seconds": provider.timeout_seconds,
                            "retry_count": provider.retry_count,
                        }
                    )
                    existing = {m.model_name for m in model_items}
                    for model in discovered:
                        if model.model_name in existing:
                            continue
                        model_items.append(
                            ModelRegistryItemOut(
                                llm_model_id="",
                                provider_config_id=str(provider.id),
                                provider_name=provider.provider_name,
                                model_name=model.model_name,
                                capability_tags=model.capability_tags,
                                context_window=model.context_window,
                                max_output_tokens=model.max_output_tokens,
                                local_private_flag=bool(model.metadata.get("local_private_flag", False)),
                                enterprise_approved_flag=False,
                                enabled=True,
                                source="discovered",
                            )
                        )
                except Exception:
                    pass

        output.append(
            ProviderRegistryItemOut(
                provider_config_id=str(provider.id),
                provider_name=provider.provider_name,
                enabled=provider.enabled,
                base_url=provider.base_url,
                timeout_seconds=provider.timeout_seconds,
                retry_count=provider.retry_count,
                models=sorted(model_items, key=lambda item: item.model_name),
            )
        )

    return sorted(output, key=lambda item: item.provider_name)


@router.put(
    "/providers/{provider_config_id}/models",
    response_model=ModelRegistryItemOut,
    dependencies=[workspace_admin_required],
)
def upsert_provider_model(
    provider_config_id: str,
    payload: ProviderModelUpsertIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ModelRegistryItemOut:
    provider = db.scalar(
        select(LLMProviderConfig).where(
            LLMProviderConfig.id == UUID(provider_config_id),
            LLMProviderConfig.tenant_id == user.tenant_id,
            LLMProviderConfig.workspace_id == workspace.id,
        )
    )
    if provider is None:
        raise HTTPException(status_code=404, detail="provider_config_not_found")

    model = db.scalar(
        select(LLMModel).where(
            LLMModel.provider_config_id == provider.id,
            LLMModel.model_name == payload.model_name,
        )
    )
    if model is None:
        model = provider_config_service.create_model(
            db,
            ModelCreate(
                provider_config_id=provider_config_id,
                model_name=payload.model_name,
                capability_tags=payload.capability_tags,
                context_window=payload.context_window,
                max_output_tokens=payload.max_output_tokens,
                local_private_flag=payload.local_private_flag,
                enterprise_approved_flag=payload.enterprise_approved_flag,
                enabled=payload.enabled,
            ),
        )
    else:
        model.capability_tags = payload.capability_tags
        model.context_window = payload.context_window
        model.max_output_tokens = payload.max_output_tokens
        model.local_private_flag = payload.local_private_flag
        model.enterprise_approved_flag = payload.enterprise_approved_flag
        model.enabled = payload.enabled
        db.flush()

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="model_governance.provider_model.upsert",
        target_type="llm_model",
        target_id=str(model.id),
        metadata={"provider_name": provider.provider_name, "model_name": model.model_name},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    return ModelRegistryItemOut(
        llm_model_id=str(model.id),
        provider_config_id=str(provider.id),
        provider_name=provider.provider_name,
        model_name=model.model_name,
        capability_tags=model.capability_tags,
        context_window=model.context_window,
        max_output_tokens=model.max_output_tokens,
        local_private_flag=model.local_private_flag,
        enterprise_approved_flag=model.enterprise_approved_flag,
        enabled=model.enabled,
        source="configured",
    )


@router.get(
    "/workspace-settings",
    response_model=WorkspaceModelGovernanceOut,
    dependencies=[workspace_admin_required],
)
def get_workspace_model_settings(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceModelGovernanceOut:
    return _governance_out(db, tenant_id=user.tenant_id, workspace_id=workspace.id)


@router.put(
    "/workspace-settings/allowed-models",
    response_model=WorkspaceModelGovernanceOut,
    dependencies=[workspace_admin_required],
)
def set_workspace_allowed_models(
    payload: SetAllowedModelsIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceModelGovernanceOut:
    model_index = _workspace_model_index(db, tenant_id=user.tenant_id, workspace_id=workspace.id)
    invalid_ids = [model_id for model_id in payload.llm_model_ids if model_id not in model_index]
    if invalid_ids:
        raise HTTPException(status_code=400, detail="invalid_llm_model_ids_for_workspace")

    db.execute(delete(WorkspaceAllowedModel).where(WorkspaceAllowedModel.workspace_id == workspace.id))
    for model_id in dict.fromkeys(payload.llm_model_ids):
        db.add(WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=UUID(model_id)))
    db.flush()

    governance = _load_governance(db, workspace.id)
    if governance.get("default_llm_model_id") and governance.get("default_llm_model_id") not in payload.llm_model_ids:
        governance["default_llm_model_id"] = None
        _save_governance(db, workspace_id=workspace.id, user_id=user.id, value=governance)

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="model_governance.allowed_models.set",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"allowed_model_count": len(payload.llm_model_ids)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return _governance_out(db, tenant_id=user.tenant_id, workspace_id=workspace.id)


@router.put(
    "/workspace-settings/default-model",
    response_model=WorkspaceModelGovernanceOut,
    dependencies=[workspace_admin_required],
)
def set_workspace_default_model(
    payload: SetDefaultModelIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceModelGovernanceOut:
    governance = _load_governance(db, workspace.id)
    allowed_ids = {
        str(row.llm_model_id)
        for row in db.scalars(
            select(WorkspaceAllowedModel).where(WorkspaceAllowedModel.workspace_id == workspace.id)
        ).all()
    }

    if payload.llm_model_id is not None:
        model = db.get(LLMModel, UUID(payload.llm_model_id))
        if model is None:
            raise HTTPException(status_code=404, detail="llm_model_not_found")
        provider = db.get(LLMProviderConfig, model.provider_config_id)
        if provider is None or provider.tenant_id != user.tenant_id or provider.workspace_id != workspace.id:
            raise HTTPException(status_code=403, detail="llm_model_access_denied")
        if payload.llm_model_id not in allowed_ids:
            raise HTTPException(status_code=400, detail="default_model_must_be_in_allowed_models")

    governance["default_llm_model_id"] = payload.llm_model_id
    _save_governance(db, workspace_id=workspace.id, user_id=user.id, value=governance)

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="model_governance.default_model.set",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"default_llm_model_id": payload.llm_model_id},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return _governance_out(db, tenant_id=user.tenant_id, workspace_id=workspace.id)


@router.put(
    "/workspace-settings/fallback-chain",
    response_model=WorkspaceModelGovernanceOut,
    dependencies=[workspace_admin_required],
)
def set_workspace_fallback_chain(
    payload: SetFallbackChainIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceModelGovernanceOut:
    model_index = _workspace_model_index(db, tenant_id=user.tenant_id, workspace_id=workspace.id)
    invalid_ids = [model_id for model_id in payload.llm_model_ids if model_id not in model_index]
    if invalid_ids:
        raise HTTPException(status_code=400, detail="invalid_fallback_llm_model_ids_for_workspace")

    governance = _load_governance(db, workspace.id)
    governance["fallback_chain"] = [{"llm_model_id": model_id} for model_id in dict.fromkeys(payload.llm_model_ids)]
    _save_governance(db, workspace_id=workspace.id, user_id=user.id, value=governance)

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="model_governance.fallback_chain.set",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"fallback_chain_length": len(payload.llm_model_ids)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return _governance_out(db, tenant_id=user.tenant_id, workspace_id=workspace.id)


@router.put(
    "/workspace-settings/modes",
    response_model=WorkspaceModelGovernanceOut,
    dependencies=[workspace_admin_required],
)
def set_workspace_governance_modes(
    payload: SetGovernanceModesIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceModelGovernanceOut:
    governance = _load_governance(db, workspace.id)
    governance["enterprise_approved_only_mode"] = payload.enterprise_approved_only_mode
    governance["local_only_mode"] = payload.local_only_mode
    governance["routing_mode"] = payload.routing_mode
    _save_governance(db, workspace_id=workspace.id, user_id=user.id, value=governance)

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="model_governance.modes.set",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={
            "enterprise_approved_only_mode": payload.enterprise_approved_only_mode,
            "local_only_mode": payload.local_only_mode,
            "routing_mode": payload.routing_mode,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return _governance_out(db, tenant_id=user.tenant_id, workspace_id=workspace.id)
