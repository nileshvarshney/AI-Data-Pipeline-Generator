from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.core.observability import log_event
from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PromptExecution,
    PromptTemplate,
    User,
    Workspace,
    WorkspaceAllowedModel,
    WorkspaceSetting,
)
from app.db.session import get_db
from app.llm.execution import prompt_execution_service
from app.schemas.llm import (
    GenerateChatIn,
    GenerateChatOut,
    PromptExecutionHistoryItemOut,
    PromptExecutionHistoryListOut,
)

router = APIRouter(prefix="/llm", tags=["llm"])
workspace_read_required = Depends(require_permissions({"workspace.read"}))
MODEL_GOVERNANCE_KEY = "model_governance"
logger = logging.getLogger(__name__)


def _load_governance(db: Session, workspace_id: UUID) -> dict[str, Any]:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace_id,
            WorkspaceSetting.key == MODEL_GOVERNANCE_KEY,
        )
    )
    if setting is None or not isinstance(setting.value_json, dict):
        return {}
    return setting.value_json


def _resolve_model_target(
    db: Session,
    *,
    tenant_id: UUID,
    workspace_id: UUID,
    provider_config_id: str | None,
    model_name: str | None,
) -> tuple[LLMProviderConfig, LLMModel]:
    if provider_config_id and model_name:
        provider = db.scalar(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id == UUID(provider_config_id),
                LLMProviderConfig.tenant_id == tenant_id,
                LLMProviderConfig.workspace_id == workspace_id,
                LLMProviderConfig.enabled.is_(True),
            )
        )
        if provider is None:
            raise HTTPException(status_code=404, detail="provider_config_not_found")
        model = db.scalar(
            select(LLMModel).where(
                LLMModel.provider_config_id == provider.id,
                LLMModel.model_name == model_name,
                LLMModel.enabled.is_(True),
            )
        )
        if model is None:
            raise HTTPException(status_code=404, detail="llm_model_not_found")
        return provider, model

    governance = _load_governance(db, workspace_id)
    default_llm_model_id = governance.get("default_llm_model_id")
    if not default_llm_model_id:
        raise HTTPException(status_code=400, detail="default_model_not_set")

    model = db.get(LLMModel, UUID(default_llm_model_id))
    if model is None:
        raise HTTPException(status_code=404, detail="default_llm_model_not_found")
    provider = db.get(LLMProviderConfig, model.provider_config_id)
    if provider is None or provider.tenant_id != tenant_id or provider.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="default_model_access_denied")
    return provider, model


def _auto_select_model_by_capabilities(
    db: Session,
    *,
    tenant_id: UUID,
    workspace_id: UUID,
    capability_tags: list[str],
) -> tuple[LLMProviderConfig, LLMModel] | None:
    if not capability_tags:
        return None
    allowed_rows = db.scalars(
        select(WorkspaceAllowedModel).where(WorkspaceAllowedModel.workspace_id == workspace_id)
    ).all()
    if not allowed_rows:
        return None

    allowed_model_ids = [row.llm_model_id for row in allowed_rows]
    candidates = db.scalars(
        select(LLMModel).where(
            LLMModel.id.in_(allowed_model_ids),
            LLMModel.enabled.is_(True),
        )
    ).all()
    if not candidates:
        return None

    scored: list[tuple[int, bool, bool, LLMProviderConfig, LLMModel]] = []
    for model in candidates:
        provider = db.get(LLMProviderConfig, model.provider_config_id)
        if provider is None or not provider.enabled:
            continue
        if provider.tenant_id != tenant_id or provider.workspace_id != workspace_id:
            continue
        overlap = len(set(capability_tags).intersection(set(model.capability_tags or [])))
        scored.append((overlap, model.enterprise_approved_flag, model.local_private_flag, provider, model))
    if not scored:
        return None

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    _, _, _, provider, model = scored[0]
    return provider, model


def _fallback_chain_targets(
    db: Session,
    *,
    tenant_id: UUID,
    workspace_id: UUID,
) -> list[tuple[LLMProviderConfig, LLMModel]]:
    governance = _load_governance(db, workspace_id)
    chain = governance.get("fallback_chain", [])
    if not isinstance(chain, list):
        return []

    resolved: list[tuple[LLMProviderConfig, LLMModel]] = []
    for item in chain:
        if not isinstance(item, dict):
            continue
        model_id = item.get("llm_model_id")
        if not model_id:
            continue
        model = db.get(LLMModel, UUID(model_id))
        if model is None or not model.enabled:
            continue
        provider = db.get(LLMProviderConfig, model.provider_config_id)
        if provider is None or not provider.enabled:
            continue
        if provider.tenant_id != tenant_id or provider.workspace_id != workspace_id:
            continue
        resolved.append((provider, model))
    return resolved


@router.post(
    "/chat",
    response_model=GenerateChatOut,
    dependencies=[workspace_read_required],
)
def generate_chat(
    payload: GenerateChatIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> GenerateChatOut:
    governance = _load_governance(db, workspace.id)
    routing_mode = payload.routing_mode or governance.get("routing_mode") or "manual"
    capability_tags = []
    if isinstance(payload.metadata, dict):
        raw_tags = payload.metadata.get("capability_tags")
        if isinstance(raw_tags, list):
            capability_tags = [str(item) for item in raw_tags if isinstance(item, str)]

    auto_target = None
    if not payload.provider_config_id and not payload.model_name and routing_mode == "auto":
        auto_target = _auto_select_model_by_capabilities(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            capability_tags=capability_tags,
        )
    if auto_target is not None:
        selected_provider, selected_model = auto_target
    else:
        selected_provider, selected_model = _resolve_model_target(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            provider_config_id=payload.provider_config_id,
            model_name=payload.model_name,
        )

    explicit_target = bool(payload.provider_config_id and payload.model_name)
    attempts = [(selected_provider, selected_model)]
    if not explicit_target:
        attempts.extend(_fallback_chain_targets(db, tenant_id=user.tenant_id, workspace_id=workspace.id))
    seen = set()
    deduped_attempts: list[tuple[LLMProviderConfig, LLMModel]] = []
    for provider, model in attempts:
        key = (str(provider.id), model.model_name)
        if key in seen:
            continue
        seen.add(key)
        deduped_attempts.append((provider, model))

    last_error: Exception | None = None
    for index, (provider, model) in enumerate(deduped_attempts):
        try:
            metadata = dict(payload.metadata or {})
            if routing_mode == "auto":
                metadata["routing_mode"] = "auto_placeholder"
            metadata["fallback_used"] = index > 0
            metadata["attempt_index"] = index
            if capability_tags:
                metadata["capability_tags"] = capability_tags
            response = prompt_execution_service.execute_chat(
                db,
                tenant_id=str(user.tenant_id),
                workspace_id=str(workspace.id),
                actor_user_id=str(user.id),
                provider_config_id=str(provider.id),
                model_name=model.model_name,
                messages=[{"role": item.role, "content": item.content} for item in payload.messages],
                max_output_tokens=payload.max_output_tokens,
                metadata=metadata,
            )
            db.commit()
            if index > 0:
                log_event(
                    logger,
                    "llm.chat.fallback_used",
                    provider_name=provider.provider_name,
                    model_name=model.model_name,
                    attempt_index=index,
                )
            return GenerateChatOut(
                provider_config_id=str(provider.id),
                provider_name=provider.provider_name,
                model_name=model.model_name,
                output_text=response.output_text,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                routed_via="auto_placeholder" if routing_mode == "auto" else "manual",
                fallback_used=index > 0,
            )
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            last_error = exc
            continue

    detail = str(last_error) if last_error else "generation_failed"
    raise HTTPException(status_code=400, detail=detail)


@router.get(
    "/prompt-executions",
    response_model=PromptExecutionHistoryListOut,
    dependencies=[workspace_read_required],
)
def list_prompt_execution_history(
    status: str | None = Query(default=None),
    provider_name: str | None = Query(default=None),
    model_name: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PromptExecutionHistoryListOut:
    stmt = (
        select(PromptExecution)
        .where(
            PromptExecution.tenant_id == user.tenant_id,
            PromptExecution.workspace_id == workspace.id,
        )
        .order_by(PromptExecution.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(PromptExecution.status == status)

    rows = db.scalars(stmt).all()
    provider_map: dict[UUID, LLMProviderConfig] = {}
    model_map: dict[UUID, LLMModel] = {}
    template_map: dict[UUID, PromptTemplate] = {}

    provider_ids = [row.provider_config_id for row in rows if row.provider_config_id is not None]
    model_ids = [row.llm_model_id for row in rows if row.llm_model_id is not None]
    template_ids = [row.prompt_template_id for row in rows if row.prompt_template_id is not None]
    if provider_ids:
        provider_map = {item.id: item for item in db.scalars(select(LLMProviderConfig).where(LLMProviderConfig.id.in_(provider_ids))).all()}
    if model_ids:
        model_map = {item.id: item for item in db.scalars(select(LLMModel).where(LLMModel.id.in_(model_ids))).all()}
    if template_ids:
        template_map = {item.id: item for item in db.scalars(select(PromptTemplate).where(PromptTemplate.id.in_(template_ids))).all()}

    items: list[PromptExecutionHistoryItemOut] = []
    for row in rows:
        provider = provider_map.get(row.provider_config_id) if row.provider_config_id is not None else None
        model = model_map.get(row.llm_model_id) if row.llm_model_id is not None else None
        template = template_map.get(row.prompt_template_id) if row.prompt_template_id is not None else None

        if provider_name and (provider is None or provider.provider_name != provider_name):
            continue
        if model_name and (model is None or model.model_name != model_name):
            continue

        total_tokens = None
        if row.prompt_tokens is not None or row.completion_tokens is not None:
            total_tokens = (row.prompt_tokens or 0) + (row.completion_tokens or 0)

        items.append(
            PromptExecutionHistoryItemOut(
                id=str(row.id),
                provider=provider.provider_name if provider else None,
                model=model.model_name if model else None,
                template_name=template.name if template else None,
                latency_ms=row.latency_ms,
                status=row.status,
                prompt_tokens=row.prompt_tokens,
                completion_tokens=row.completion_tokens,
                total_tokens=total_tokens,
                created_at=row.created_at,
            )
        )
    return PromptExecutionHistoryListOut(items=items)
