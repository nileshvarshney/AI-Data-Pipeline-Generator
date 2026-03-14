from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = None
    tenant_name: str
    workspace_name: str = "Default Workspace"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    workspace_id: str | None = None


class SwitchWorkspaceRequest(BaseModel):
    workspace_id: str


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    workspace_id: str


class UserOut(BaseModel):
    id: str
    email: EmailStr
    full_name: str | None = None
    tenant_id: str


class WorkspaceOut(BaseModel):
    id: str
    name: str
    slug: str


class WorkspaceCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    slug: str = Field(min_length=2, max_length=255, pattern=r"^[a-z0-9][a-z0-9-]*$")


class WorkspaceDeploymentModeOut(BaseModel):
    deployment_mode: Literal["platform-managed", "customer-managed", "hybrid"]


class WorkspaceDeploymentModeSetIn(BaseModel):
    deployment_mode: Literal["platform-managed", "customer-managed", "hybrid"]


class MeResponse(BaseModel):
    user: UserOut
    workspace: WorkspaceOut
    role: str
    permissions: list[str]
