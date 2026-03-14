from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AuditLogOut(BaseModel):
    id: str
    created_at: datetime
    action_type: str
    target_type: str | None
    target_id: str | None
    actor_user_id: str | None
    actor_email: str | None
    workspace_id: str | None
    workspace_name: str | None
    metadata: dict[str, Any]
    request_id: str | None


class AuditLogListOut(BaseModel):
    items: list[AuditLogOut]
    total: int


class FeatureFlagOut(BaseModel):
    id: str
    key: str
    description: str | None
    scope: Literal["tenant", "workspace"]
    workspace_id: str | None
    is_enabled: bool


class WorkspaceSettingOut(BaseModel):
    id: str
    key: str
    value_json: dict[str, Any]


class AdminSettingsOut(BaseModel):
    feature_flags: list[FeatureFlagOut]
    workspace_settings: list[WorkspaceSettingOut]


class WorkspaceSettingUpsertIn(BaseModel):
    key: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9._-]+$")
    value_json: dict[str, Any]


class FeatureFlagUpsertIn(BaseModel):
    key: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9._-]+$")
    description: str | None = Field(default=None, max_length=500)
    is_enabled: bool
    scope: Literal["tenant", "workspace"] = "workspace"
    workspace_id: str | None = None
