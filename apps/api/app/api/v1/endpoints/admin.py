from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.core.redaction import redact_value
from app.db.models import AuditLog, FeatureFlag, User, Workspace, WorkspaceSetting
from app.db.session import get_db
from app.schemas.admin import (
    AdminSettingsOut,
    AuditLogListOut,
    FeatureFlagOut,
    FeatureFlagUpsertIn,
    WorkspaceSettingOut,
    WorkspaceSettingUpsertIn,
)
from app.services.audit import serialize_audit_log, write_audit_log

router = APIRouter(prefix="/admin", tags=["admin"])
admin_required = Depends(require_permissions({"auth.manage"}))


@router.get("/settings", response_model=AdminSettingsOut, dependencies=[admin_required])
def get_admin_settings(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> AdminSettingsOut:
    flags = db.scalars(
        select(FeatureFlag).where(
            FeatureFlag.tenant_id == user.tenant_id,
            or_(
                FeatureFlag.scope == "tenant",
                and_(FeatureFlag.scope == "workspace", FeatureFlag.workspace_id == workspace.id),
            ),
        )
    ).all()

    settings = db.scalars(
        select(WorkspaceSetting).where(WorkspaceSetting.workspace_id == workspace.id)
    ).all()

    return AdminSettingsOut(
        feature_flags=[
            FeatureFlagOut(
                id=str(flag.id),
                key=flag.key,
                description=flag.description,
                scope=flag.scope,
                workspace_id=str(flag.workspace_id) if flag.workspace_id else None,
                is_enabled=flag.is_enabled,
            )
            for flag in flags
        ],
        workspace_settings=[
            WorkspaceSettingOut(
                id=str(item.id),
                key=item.key,
                value_json=redact_value(item.value_json) if isinstance(item.value_json, dict) else {},
            )
            for item in settings
        ],
    )


@router.put("/settings/workspace", response_model=WorkspaceSettingOut, dependencies=[admin_required])
def upsert_workspace_setting(
    payload: WorkspaceSettingUpsertIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceSettingOut:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace.id,
            WorkspaceSetting.key == payload.key,
        )
    )
    if setting is None:
        setting = WorkspaceSetting(
            workspace_id=workspace.id,
            key=payload.key,
            value_json=payload.value_json,
            updated_by_user_id=user.id,
        )
        db.add(setting)
    else:
        setting.value_json = payload.value_json
        setting.updated_by_user_id = user.id

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="config.workspace_setting.upsert",
        target_type="workspace_setting",
        target_id=payload.key,
        metadata={"workspace_id": str(workspace.id), "setting_key": payload.key},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(setting)

    return WorkspaceSettingOut(
        id=str(setting.id),
        key=setting.key,
        value_json=redact_value(setting.value_json) if isinstance(setting.value_json, dict) else {},
    )


@router.put("/settings/feature-flags", response_model=FeatureFlagOut, dependencies=[admin_required])
def upsert_feature_flag(
    payload: FeatureFlagUpsertIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> FeatureFlagOut:
    workspace_id = workspace.id if payload.scope == "workspace" else None
    if payload.scope == "workspace" and payload.workspace_id:
        workspace_id = UUID(payload.workspace_id)

    if workspace_id is not None:
        target_workspace = db.get(Workspace, workspace_id)
        if target_workspace is None or target_workspace.tenant_id != user.tenant_id:
            raise HTTPException(status_code=403, detail="workspace_access_denied")

    feature_flag = db.scalar(
        select(FeatureFlag).where(
            FeatureFlag.tenant_id == user.tenant_id,
            FeatureFlag.scope == payload.scope,
            FeatureFlag.workspace_id == workspace_id,
            FeatureFlag.key == payload.key,
        )
    )

    if feature_flag is None:
        feature_flag = FeatureFlag(
            tenant_id=user.tenant_id,
            workspace_id=workspace_id,
            scope=payload.scope,
            key=payload.key,
            description=payload.description,
            is_enabled=payload.is_enabled,
        )
        db.add(feature_flag)
    else:
        feature_flag.description = payload.description
        feature_flag.is_enabled = payload.is_enabled

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace_id,
        actor_user_id=user.id,
        action_type="config.feature_flag.upsert",
        target_type="feature_flag",
        target_id=payload.key,
        metadata={
            "scope": payload.scope,
            "workspace_id": str(workspace_id) if workspace_id else None,
            "is_enabled": payload.is_enabled,
        },
        request_id=getattr(request.state, "request_id", None),
    )

    db.commit()
    db.refresh(feature_flag)

    return FeatureFlagOut(
        id=str(feature_flag.id),
        key=feature_flag.key,
        description=feature_flag.description,
        scope=feature_flag.scope,
        workspace_id=str(feature_flag.workspace_id) if feature_flag.workspace_id else None,
        is_enabled=feature_flag.is_enabled,
    )


@router.get("/audit-logs", response_model=AuditLogListOut, dependencies=[admin_required])
def list_audit_logs(
    action_type: str | None = Query(default=None),
    actor_email: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditLogListOut:
    base_filters = [AuditLog.tenant_id == user.tenant_id]
    stmt = select(AuditLog).where(*base_filters)

    if action_type:
        base_filters.append(AuditLog.action_type == action_type)
        stmt = stmt.where(AuditLog.action_type == action_type)
    if date_from:
        base_filters.append(AuditLog.created_at >= date_from)
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        base_filters.append(AuditLog.created_at <= date_to)
        stmt = stmt.where(AuditLog.created_at <= date_to)

    if actor_email:
        actor_user_ids = db.scalars(
            select(User.id).where(User.tenant_id == user.tenant_id, User.email.ilike(f"%{actor_email}%"))
        ).all()
        if not actor_user_ids:
            return AuditLogListOut(items=[], total=0)
        actor_filter = AuditLog.actor_user_id.in_(actor_user_ids)
        base_filters.append(actor_filter)
        stmt = stmt.where(actor_filter)

    stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit)

    items = db.scalars(stmt).all()
    if not items:
        return AuditLogListOut(items=[], total=0)

    actor_ids = {item.actor_user_id for item in items if item.actor_user_id}
    workspace_ids = {item.workspace_id for item in items if item.workspace_id}

    actors = {
        actor.id: actor
        for actor in db.scalars(select(User).where(User.id.in_(actor_ids))).all()
    }
    workspaces = {
        ws.id: ws
        for ws in db.scalars(select(Workspace).where(Workspace.id.in_(workspace_ids))).all()
    }

    total = db.scalar(select(func.count(AuditLog.id)).where(*base_filters)) or 0

    return AuditLogListOut(
        items=[
            serialize_audit_log(
                item,
                actors.get(item.actor_user_id),
                workspaces.get(item.workspace_id),
            )
            for item in items
        ],
        total=int(total),
    )
