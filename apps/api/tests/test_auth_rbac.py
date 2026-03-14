from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.models import AuditLog, Role, Tenant, User, UserWorkspaceRole, Workspace


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_me_logout_flow(client: TestClient) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "admin@example.com",
            "password": "password123",
            "tenant_name": "Tenant One",
            "workspace_name": "Main Workspace",
        },
    )

    assert register_response.status_code == 201
    token = register_response.json()["access_token"]

    me_response = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me_response.status_code == 200
    assert me_response.json()["role"] == "admin"

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "password123"},
    )
    assert login_response.status_code == 200

    logout_response = client.post(
        "/api/v1/auth/logout",
        headers=auth_headers(login_response.json()["access_token"]),
    )
    assert logout_response.status_code == 204

    denied_after_logout = client.get(
        "/api/v1/auth/me",
        headers=auth_headers(login_response.json()["access_token"]),
    )
    assert denied_after_logout.status_code == 401


def test_workspace_switch(client: TestClient, db_session: Session) -> None:
    role_admin = db_session.scalar(select(Role).where(Role.key == "admin"))
    assert role_admin is not None

    tenant = Tenant(name="Tenant Switch")
    db_session.add(tenant)
    db_session.flush()

    workspace_a = Workspace(tenant_id=tenant.id, name="Workspace A", slug="workspace-a")
    workspace_b = Workspace(tenant_id=tenant.id, name="Workspace B", slug="workspace-b")
    user = User(
        tenant_id=tenant.id,
        email="switch@example.com",
        full_name="Switch User",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace_a, workspace_b, user])
    db_session.flush()

    db_session.add_all(
        [
            UserWorkspaceRole(user_id=user.id, workspace_id=workspace_a.id, role_id=role_admin.id),
            UserWorkspaceRole(user_id=user.id, workspace_id=workspace_b.id, role_id=role_admin.id),
        ]
    )
    db_session.commit()

    token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace_a.id,
        email=user.email,
    )

    switch_response = client.post(
        "/api/v1/auth/switch-workspace",
        json={"workspace_id": str(workspace_b.id)},
        headers=auth_headers(token),
    )
    assert switch_response.status_code == 200

    switched_token = switch_response.json()["access_token"]
    current_response = client.get("/api/v1/workspaces/current", headers=auth_headers(switched_token))
    assert current_response.status_code == 200
    assert current_response.json()["id"] == str(workspace_b.id)


def test_rbac_viewer_denied_admin_check(client: TestClient, db_session: Session) -> None:
    role_viewer = db_session.scalar(select(Role).where(Role.key == "viewer"))
    assert role_viewer is not None

    tenant = Tenant(name="Tenant Viewer")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Workspace Viewer", slug="workspace-viewer")
    user = User(
        tenant_id=tenant.id,
        email="viewer@example.com",
        full_name="Viewer User",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace, user])
    db_session.flush()

    db_session.add(
        UserWorkspaceRole(user_id=user.id, workspace_id=workspace.id, role_id=role_viewer.id)
    )
    db_session.commit()

    viewer_token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        email=user.email,
    )

    denied_response = client.get(
        "/api/v1/workspaces/admin-check",
        headers=auth_headers(viewer_token),
    )

    assert denied_response.status_code == 403
    assert denied_response.json()["detail"] == "insufficient_permissions"


def test_rejects_token_with_tenant_claim_mismatch(client: TestClient, db_session: Session) -> None:
    role_admin = db_session.scalar(select(Role).where(Role.key == "admin"))
    assert role_admin is not None

    tenant_a = Tenant(name="Tenant A")
    tenant_b = Tenant(name="Tenant B")
    db_session.add_all([tenant_a, tenant_b])
    db_session.flush()

    workspace_a = Workspace(tenant_id=tenant_a.id, name="Workspace A", slug="workspace-a-mismatch")
    user_a = User(
        tenant_id=tenant_a.id,
        email="tenant-mismatch@example.com",
        full_name="Tenant Mismatch",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace_a, user_a])
    db_session.flush()
    db_session.add(UserWorkspaceRole(user_id=user_a.id, workspace_id=workspace_a.id, role_id=role_admin.id))
    db_session.commit()

    forged_token = create_access_token(
        user_id=user_a.id,
        tenant_id=tenant_b.id,
        workspace_id=workspace_a.id,
        email=user_a.email,
    )

    response = client.get("/api/v1/auth/me", headers=auth_headers(forged_token))
    assert response.status_code == 401
    assert response.json()["detail"] == "token_tenant_mismatch"


def test_rejects_token_with_workspace_claim_not_assigned(client: TestClient, db_session: Session) -> None:
    role_admin = db_session.scalar(select(Role).where(Role.key == "admin"))
    assert role_admin is not None

    tenant = Tenant(name="Tenant Workspace Claim")
    db_session.add(tenant)
    db_session.flush()

    workspace_a = Workspace(tenant_id=tenant.id, name="Workspace A", slug="workspace-claim-a")
    workspace_b = Workspace(tenant_id=tenant.id, name="Workspace B", slug="workspace-claim-b")
    user = User(
        tenant_id=tenant.id,
        email="workspace-claim@example.com",
        full_name="Workspace Claim",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace_a, workspace_b, user])
    db_session.flush()
    db_session.add(UserWorkspaceRole(user_id=user.id, workspace_id=workspace_a.id, role_id=role_admin.id))
    db_session.commit()

    forged_token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace_b.id,
        email=user.email,
    )

    response = client.get("/api/v1/workspaces/current", headers=auth_headers(forged_token))
    assert response.status_code == 403
    assert response.json()["detail"] == "workspace_access_denied"


def test_switch_workspace_rejects_invalid_workspace_uuid(client: TestClient) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bad-workspace-id@example.com",
            "password": "password123",
            "tenant_name": "Bad Workspace ID Tenant",
            "workspace_name": "Main",
        },
    )
    assert register_response.status_code == 201
    token = register_response.json()["access_token"]

    response = client.post(
        "/api/v1/auth/switch-workspace",
        json={"workspace_id": "not-a-uuid"},
        headers=auth_headers(token),
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "invalid_workspace_id"


def test_auth_audit_log_has_request_id(client: TestClient, db_session: Session) -> None:
    response = client.post(
        "/api/v1/auth/register",
        headers={"X-Request-ID": "req-auth-123"},
        json={
            "email": "request-id-audit@example.com",
            "password": "password123",
            "tenant_name": "Request ID Tenant",
            "workspace_name": "Request ID Workspace",
        },
    )
    assert response.status_code == 201
    token = response.json()["access_token"]

    _ = client.post(
        "/api/v1/auth/login",
        headers={"X-Request-ID": "req-auth-456"},
        json={"email": "request-id-audit@example.com", "password": "password123"},
    )

    _ = client.post("/api/v1/auth/logout", headers=auth_headers(token) | {"X-Request-ID": "req-auth-789"})

    request_ids = db_session.scalars(
        select(AuditLog.request_id).where(AuditLog.action_type.in_(["auth.register", "auth.login", "auth.logout"]))
    ).all()
    assert "req-auth-123" in request_ids


def test_admin_can_create_workspace_and_switch(client: TestClient) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "workspace-create-admin@example.com",
            "password": "password123",
            "tenant_name": "Workspace Create Tenant",
            "workspace_name": "Primary Workspace",
        },
    )
    assert register_response.status_code == 201
    token = register_response.json()["access_token"]

    create_workspace_response = client.post(
        "/api/v1/workspaces",
        headers=auth_headers(token),
        json={"name": "Data Engineering", "slug": "data-engineering"},
    )
    assert create_workspace_response.status_code == 200
    workspace_id = create_workspace_response.json()["id"]

    switch_response = client.post(
        "/api/v1/auth/switch-workspace",
        headers=auth_headers(token),
        json={"workspace_id": workspace_id},
    )
    assert switch_response.status_code == 200
    switched_token = switch_response.json()["access_token"]

    current_workspace = client.get("/api/v1/workspaces/current", headers=auth_headers(switched_token))
    assert current_workspace.status_code == 200
    assert current_workspace.json()["slug"] == "data-engineering"
