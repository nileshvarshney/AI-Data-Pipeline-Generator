from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.models import LLMProviderConfig, Role, Tenant, User, UserWorkspaceRole, Workspace
from app.llm.base import ModelDescriptor, ProviderHealthResult
from app.llm.registry import provider_registry
from app.services.provider_config import ModelCreate, provider_config_service


class StubOpenAIProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def health_check(self, *, config):  # noqa: ANN001
        return ProviderHealthResult(status="ok", detail="connected", latency_ms=12)

    def list_models(self, *, config):  # noqa: ANN001
        return [ModelDescriptor(model_name="gpt-4o-mini")]


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "provider-admin@example.com",
            "password": "password123",
            "tenant_name": "Provider Tenant",
            "workspace_name": "Provider Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "provider-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_openai_provider_config_create_update_test_and_models(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubOpenAIProvider())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    create = client.post(
        "/api/v1/admin/providers/openai/config",
        headers=headers,
        json={
            "provider_name": "openai",
            "enabled": True,
            "base_url": "https://api.openai.com/v1",
            "timeout_seconds": 40,
            "retry_count": 3,
            "metadata": {"purpose": "primary"},
            "secret_backend": "db_encrypted",
            "secret_name": "openai_primary",
            "api_key": "sk-test",
        },
    )
    assert create.status_code == 200
    provider_config_id = create.json()["id"]

    update = client.put(
        f"/api/v1/admin/providers/openai/config/{provider_config_id}",
        headers=headers,
        json={"enabled": False, "retry_count": 6},
    )
    assert update.status_code == 200
    assert update.json()["enabled"] is False
    assert update.json()["retry_count"] == 6

    test_connection = client.post(
        f"/api/v1/admin/providers/openai/config/{provider_config_id}/test",
        headers=headers,
    )
    assert test_connection.status_code == 200
    assert test_connection.json()["status"] == "ok"

    config = db_session.get(LLMProviderConfig, UUID(provider_config_id))
    assert config is not None
    provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(config.id),
            model_name="gpt-4.1",
            capability_tags=["chat"],
            context_window=128000,
            max_output_tokens=4096,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )
    db_session.commit()

    models = client.get(
        f"/api/v1/admin/providers/openai/config/{provider_config_id}/models",
        headers=headers,
    )
    assert models.status_code == 200
    names = [item["model_name"] for item in models.json()]
    assert "gpt-4.1" in names
    assert "gpt-4o-mini" in names


def test_openai_provider_config_requires_admin(
    client: TestClient,
    db_session: Session,
) -> None:
    viewer_role = db_session.scalar(select(Role).where(Role.key == "viewer"))
    assert viewer_role is not None

    tenant = Tenant(name="OpenAI Viewer Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="OpenAI Viewer Workspace", slug="openai-viewer")
    user = User(
        tenant_id=tenant.id,
        email="openai-viewer@example.com",
        full_name="OpenAI Viewer",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace, user])
    db_session.flush()
    db_session.add(UserWorkspaceRole(user_id=user.id, workspace_id=workspace.id, role_id=viewer_role.id))
    db_session.commit()

    token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        email=user.email,
    )

    response = client.post(
        "/api/v1/admin/providers/openai/config",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_name": "openai",
            "enabled": True,
            "secret_backend": "db_encrypted",
            "secret_name": "blocked_secret",
            "api_key": "sk-test",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "insufficient_permissions"
