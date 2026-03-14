from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.models import AuditLog, Role, Tenant, User, UserWorkspaceRole, Workspace


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_audit_logs_created_for_auth_actions(client: TestClient, db_session: Session) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "audit-admin@example.com",
            "password": "password123",
            "tenant_name": "Audit Tenant",
            "workspace_name": "Audit Workspace",
        },
    )
    assert register_response.status_code == 201

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "audit-admin@example.com", "password": "password123"},
    )
    assert login_response.status_code == 200

    actions = db_session.scalars(select(AuditLog.action_type)).all()
    assert "auth.register" in actions
    assert "auth.login" in actions


def test_admin_audit_logs_endpoint_restricted_for_viewer(
    client: TestClient,
    db_session: Session,
) -> None:
    viewer_role = db_session.scalar(select(Role).where(Role.key == "viewer"))
    assert viewer_role is not None

    tenant = Tenant(name="Restricted Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Restricted Workspace", slug="restricted-workspace")
    viewer = User(
        tenant_id=tenant.id,
        email="viewer-restricted@example.com",
        full_name="Viewer",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace, viewer])
    db_session.flush()

    db_session.add(
        UserWorkspaceRole(user_id=viewer.id, workspace_id=workspace.id, role_id=viewer_role.id)
    )
    db_session.commit()

    token = create_access_token(
        user_id=viewer.id,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        email=viewer.email,
    )

    response = client.get("/api/v1/admin/audit-logs", headers=auth_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "insufficient_permissions"


def test_admin_audit_logs_filtering(client: TestClient, db_session: Session) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "filter-admin@example.com",
            "password": "password123",
            "tenant_name": "Filter Tenant",
            "workspace_name": "Filter Workspace",
        },
    )
    assert register_response.status_code == 201
    token = register_response.json()["access_token"]

    # Generate auth.login audit entry and config setting entry.
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "filter-admin@example.com", "password": "password123"},
    )
    assert login_response.status_code == 200

    setting_response = client.put(
        "/api/v1/admin/settings/workspace",
        headers=auth_headers(token),
        json={"key": "retention_days", "value_json": {"value": 30}},
    )
    assert setting_response.status_code == 200

    from_iso = (datetime.now(UTC) - timedelta(days=1)).isoformat()

    filtered = client.get(
        "/api/v1/admin/audit-logs",
        headers=auth_headers(token),
        params={"action_type": "config.workspace_setting.upsert", "actor_email": "filter-admin", "date_from": from_iso},
    )
    assert filtered.status_code == 200
    payload = filtered.json()
    assert payload["total"] >= 1
    assert payload["items"]
    assert all(item["action_type"] == "config.workspace_setting.upsert" for item in payload["items"])


def test_admin_settings_redacts_sensitive_workspace_values(client: TestClient) -> None:
    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "redact-admin@example.com",
            "password": "password123",
            "tenant_name": "Redact Tenant",
            "workspace_name": "Redact Workspace",
        },
    )
    assert register_response.status_code == 201
    token = register_response.json()["access_token"]

    put_response = client.put(
        "/api/v1/admin/settings/workspace",
        headers=auth_headers(token),
        json={"key": "provider.config", "value_json": {"api_key": "super-secret-key", "timeout": 30}},
    )
    assert put_response.status_code == 200
    assert put_response.json()["value_json"]["api_key"] == "***REDACTED***"

    get_response = client.get("/api/v1/admin/settings", headers=auth_headers(token))
    assert get_response.status_code == 200
    item = next(entry for entry in get_response.json()["workspace_settings"] if entry["key"] == "provider.config")
    assert item["value_json"]["api_key"] == "***REDACTED***"
