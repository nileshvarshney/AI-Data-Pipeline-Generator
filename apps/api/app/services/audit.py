from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.redaction import redact_mapping
from app.db.models import AuditLog, User, Workspace


def write_audit_log(
    db: Session,
    *,
    tenant_id: Any,
    action_type: str,
    actor_user_id: Any | None = None,
    workspace_id: Any | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> AuditLog:
    log = AuditLog(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        metadata_json=redact_mapping(metadata or {}),
        request_id=request_id,
    )
    db.add(log)
    return log


def serialize_audit_log(log: AuditLog, actor: User | None, workspace: Workspace | None) -> dict[str, Any]:
    created_at = log.created_at
    if isinstance(created_at, datetime):
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        created_at_str = created_at.isoformat()
    else:
        created_at_str = ""

    return {
        "id": str(log.id),
        "created_at": created_at_str,
        "action_type": log.action_type,
        "target_type": log.target_type,
        "target_id": log.target_id,
        "actor_user_id": str(log.actor_user_id) if log.actor_user_id else None,
        "actor_email": actor.email if actor else None,
        "workspace_id": str(log.workspace_id) if log.workspace_id else None,
        "workspace_name": workspace.name if workspace else None,
        "metadata": log.metadata_json or {},
        "request_id": log.request_id,
    }
