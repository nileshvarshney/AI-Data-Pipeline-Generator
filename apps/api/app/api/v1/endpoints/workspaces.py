from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.db.models import Role, User, UserWorkspaceRole, Workspace, WorkspaceSetting
from app.db.session import get_db
from app.schemas.auth import WorkspaceCreateIn, WorkspaceDeploymentModeOut, WorkspaceDeploymentModeSetIn, WorkspaceOut
from app.services.audit import write_audit_log

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
DEPLOYMENT_MODE_KEY = "deployment_mode"
DEFAULT_DEPLOYMENT_MODE = "platform-managed"


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[WorkspaceOut]:
    rows = db.scalars(
        select(Workspace)
        .join(UserWorkspaceRole, UserWorkspaceRole.workspace_id == Workspace.id)
        .where(UserWorkspaceRole.user_id == user.id)
    ).all()
    return [WorkspaceOut(id=str(w.id), name=w.name, slug=w.slug) for w in rows]


@router.post(
    "",
    response_model=WorkspaceOut,
    dependencies=[Depends(require_permissions({"workspace.manage"}))],
)
def create_workspace(
    payload: WorkspaceCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WorkspaceOut:
    existing = db.scalar(
        select(Workspace).where(
            Workspace.tenant_id == user.tenant_id,
            Workspace.slug == payload.slug,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="workspace_slug_already_exists")

    workspace = Workspace(
        tenant_id=user.tenant_id,
        name=payload.name.strip(),
        slug=payload.slug,
        is_active=True,
    )
    db.add(workspace)
    db.flush()

    admin_role = db.scalar(select(Role).where(Role.key == "admin"))
    if admin_role is None:
        raise HTTPException(status_code=500, detail="admin_role_not_seeded")
    db.add(
        UserWorkspaceRole(
            user_id=user.id,
            workspace_id=workspace.id,
            role_id=admin_role.id,
        )
    )

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="workspace.create",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"name": workspace.name, "slug": workspace.slug},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return WorkspaceOut(id=str(workspace.id), name=workspace.name, slug=workspace.slug)


@router.get("/current", response_model=WorkspaceOut)
def current_workspace(workspace: Workspace = Depends(get_current_workspace)) -> WorkspaceOut:
    return WorkspaceOut(id=str(workspace.id), name=workspace.name, slug=workspace.slug)


@router.get("/admin-check")
def admin_check(_: None = Depends(require_permissions({"workspace.manage"}))) -> dict[str, str]:
    return {"status": "ok", "authorization": "granted"}


@router.get(
    "/deployment-mode",
    response_model=WorkspaceDeploymentModeOut,
    dependencies=[Depends(require_permissions({"workspace.read"}))],
)
def get_workspace_deployment_mode(
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceDeploymentModeOut:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace.id,
            WorkspaceSetting.key == DEPLOYMENT_MODE_KEY,
        )
    )
    if setting is None or not isinstance(setting.value_json, dict):
        return WorkspaceDeploymentModeOut(deployment_mode=DEFAULT_DEPLOYMENT_MODE)
    mode = setting.value_json.get("mode")
    if mode not in {"platform-managed", "customer-managed", "hybrid"}:
        mode = DEFAULT_DEPLOYMENT_MODE
    return WorkspaceDeploymentModeOut(deployment_mode=mode)


@router.put(
    "/deployment-mode",
    response_model=WorkspaceDeploymentModeOut,
    dependencies=[Depends(require_permissions({"workspace.manage"}))],
)
def set_workspace_deployment_mode(
    payload: WorkspaceDeploymentModeSetIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> WorkspaceDeploymentModeOut:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace.id,
            WorkspaceSetting.key == DEPLOYMENT_MODE_KEY,
        )
    )
    value_json = {"mode": payload.deployment_mode}
    if setting is None:
        setting = WorkspaceSetting(
            workspace_id=workspace.id,
            key=DEPLOYMENT_MODE_KEY,
            value_json=value_json,
            updated_by_user_id=user.id,
        )
        db.add(setting)
    else:
        setting.value_json = value_json
        setting.updated_by_user_id = user.id

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="workspace.deployment_mode.set",
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"deployment_mode": payload.deployment_mode},
    )
    db.commit()
    return WorkspaceDeploymentModeOut(deployment_mode=payload.deployment_mode)
