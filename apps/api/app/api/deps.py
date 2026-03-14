from collections.abc import Callable
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import decode_token
from app.db.models import RevokedToken, Role, RolePermission, User, UserWorkspaceRole, Workspace
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=True)


class AuthContext:
    def __init__(self, user_id: str, tenant_id: str, workspace_id: str, jti: str, exp: int):
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.workspace_id = workspace_id
        self.jti = jti
        self.exp = exp


def _unauthorized(detail: str = "invalid_credentials") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def get_auth_context(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> AuthContext:
    token = credentials.credentials
    try:
        payload = decode_token(token)
    except jwt.PyJWTError as exc:
        raise _unauthorized("invalid_token") from exc

    user_id = payload.get("sub")
    tenant_id = payload.get("tenant_id")
    workspace_id = payload.get("workspace_id")
    jti = payload.get("jti")
    exp = payload.get("exp")

    if not all([user_id, tenant_id, workspace_id, jti, exp]):
        raise _unauthorized("invalid_token_payload")

    return AuthContext(user_id=user_id, tenant_id=tenant_id, workspace_id=workspace_id, jti=jti, exp=exp)


def get_current_user(
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> User:
    revoked = db.scalar(select(RevokedToken).where(RevokedToken.jti == auth.jti))
    if revoked is not None:
        raise _unauthorized("token_revoked")

    try:
        user_id = UUID(auth.user_id)
    except ValueError as exc:
        raise _unauthorized("invalid_token_payload") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    if str(user.tenant_id) != auth.tenant_id:
        raise _unauthorized("token_tenant_mismatch")
    return user


def get_current_workspace(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    auth: AuthContext = Depends(get_auth_context),
) -> Workspace:
    if auth.tenant_id != str(user.tenant_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="workspace_access_denied")

    try:
        workspace_id = UUID(auth.workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="workspace_access_denied") from exc

    workspace = db.get(Workspace, workspace_id)
    if workspace is None or workspace.tenant_id != user.tenant_id or not workspace.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="workspace_access_denied")

    assignment = db.scalar(
        select(UserWorkspaceRole).where(
            UserWorkspaceRole.user_id == user.id,
            UserWorkspaceRole.workspace_id == workspace.id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="workspace_access_denied")

    return workspace


def get_user_workspace_role(
    db: Session,
    *,
    user_id: str,
    workspace_id: str,
) -> UserWorkspaceRole | None:
    return db.scalar(
        select(UserWorkspaceRole)
        .options(selectinload(UserWorkspaceRole.role).selectinload(Role.permissions).selectinload(RolePermission.permission))
        .where(
            UserWorkspaceRole.user_id == user_id,
            UserWorkspaceRole.workspace_id == workspace_id,
        )
    )


def require_permissions(required_permissions: set[str]) -> Callable:
    def dependency(
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
        workspace: Workspace = Depends(get_current_workspace),
    ) -> None:
        assignment = get_user_workspace_role(db, user_id=user.id, workspace_id=workspace.id)
        if assignment is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="role_not_assigned")

        permissions = {rp.permission.key for rp in assignment.role.permissions}
        if not required_permissions.issubset(permissions):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="insufficient_permissions")

    return dependency
