from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_auth_context, get_current_user, get_current_workspace
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import RevokedToken, Tenant, User, UserWorkspaceRole, Workspace
from app.db.session import get_db
from app.schemas.auth import AuthTokenResponse, LoginRequest, MeResponse, RegisterRequest, SwitchWorkspaceRequest
from app.services.audit import write_audit_log
from app.services.rbac import (
    ensure_default_rbac_seed,
    get_permission_keys_for_role,
    role_map,
    slugify,
    unique_slug,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    ensure_default_rbac_seed(db)

    existing_user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing_user is not None:
        raise HTTPException(status_code=409, detail="email_already_registered")

    tenant = Tenant(name=payload.tenant_name.strip())
    db.add(tenant)
    db.flush()

    existing_slugs = set(db.scalars(select(Workspace.slug)).all())
    base_slug = slugify(payload.workspace_name)
    workspace = Workspace(
        tenant_id=tenant.id,
        name=payload.workspace_name.strip(),
        slug=unique_slug(base_slug, existing_slugs),
    )
    db.add(workspace)
    db.flush()

    user = User(
        tenant_id=tenant.id,
        email=payload.email.lower(),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    roles = role_map(db)
    admin_role = roles.get("admin")
    if admin_role is None:
        raise HTTPException(status_code=500, detail="roles_not_seeded")

    db.add(UserWorkspaceRole(user_id=user.id, workspace_id=workspace.id, role_id=admin_role.id))
    write_audit_log(
        db,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="auth.register",
        target_type="user",
        target_id=str(user.id),
        metadata={"email": user.email},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        email=user.email,
    )
    return AuthTokenResponse(access_token=token, workspace_id=str(workspace.id))


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    ensure_default_rbac_seed(db)

    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid_credentials")

    memberships = db.scalars(
        select(UserWorkspaceRole)
        .options(selectinload(UserWorkspaceRole.workspace))
        .where(UserWorkspaceRole.user_id == user.id)
    ).all()
    if not memberships:
        raise HTTPException(status_code=403, detail="no_workspace_assigned")

    workspace_id = payload.workspace_id or str(memberships[0].workspace_id)
    if workspace_id not in {str(m.workspace_id) for m in memberships}:
        raise HTTPException(status_code=403, detail="workspace_access_denied")

    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        workspace_id=workspace_id,
        email=user.email,
    )
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=UUID(workspace_id),
        actor_user_id=user.id,
        action_type="auth.login",
        target_type="user",
        target_id=str(user.id),
        metadata={"email": user.email},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return AuthTokenResponse(access_token=token, workspace_id=str(workspace_id))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    auth=Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    already_revoked = db.scalar(select(RevokedToken).where(RevokedToken.jti == auth.jti))
    if already_revoked is not None:
        return
    expires_at = datetime.fromtimestamp(auth.exp, tz=UTC)
    revoked = RevokedToken(jti=auth.jti, user_id=UUID(auth.user_id), expires_at=expires_at)
    db.add(revoked)
    write_audit_log(
        db,
        tenant_id=UUID(auth.tenant_id),
        workspace_id=UUID(auth.workspace_id),
        actor_user_id=UUID(auth.user_id),
        action_type="auth.logout",
        target_type="user",
        target_id=auth.user_id,
        metadata={},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()


@router.get("/me", response_model=MeResponse)
def me(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> MeResponse:
    assignment = db.scalar(
        select(UserWorkspaceRole)
        .options(selectinload(UserWorkspaceRole.role))
        .where(
            UserWorkspaceRole.user_id == user.id,
            UserWorkspaceRole.workspace_id == workspace.id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=403, detail="workspace_access_denied")

    permissions = get_permission_keys_for_role(db, assignment.role_id)

    return MeResponse(
        user={
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "tenant_id": str(user.tenant_id),
        },
        workspace={
            "id": str(workspace.id),
            "name": workspace.name,
            "slug": workspace.slug,
        },
        role=assignment.role.key,
        permissions=permissions,
    )


@router.post("/switch-workspace", response_model=AuthTokenResponse)
def switch_workspace(
    payload: SwitchWorkspaceRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuthTokenResponse:
    try:
        workspace_id = UUID(payload.workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_workspace_id") from exc
    assignment = db.scalar(
        select(UserWorkspaceRole).where(
            UserWorkspaceRole.user_id == user.id,
            UserWorkspaceRole.workspace_id == workspace_id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=403, detail="workspace_access_denied")

    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        workspace_id=workspace_id,
        email=user.email,
    )
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace_id,
        actor_user_id=user.id,
        action_type="auth.workspace.switch",
        target_type="workspace",
        target_id=str(workspace_id),
        metadata={"from_user": str(user.id)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return AuthTokenResponse(access_token=token, workspace_id=str(workspace_id))
