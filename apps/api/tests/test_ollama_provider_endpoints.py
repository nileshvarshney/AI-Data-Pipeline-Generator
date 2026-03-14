from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.models import LLMProviderConfig, Role, Tenant, User, UserWorkspaceRole, Workspace
from app.llm.base import ModelDescriptor, ProviderHealthResult
from app.llm.registry import provider_registry
from app.services.provider_config import ModelCreate, provider_config_service


class StubOllamaProvider:
    provider_name = "ollama"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def health_check(self, *, config):  # noqa: ANN001
        return ProviderHealthResult(status="ok", detail="connected", latency_ms=8)

    def list_models(self, *, config):  # noqa: ANN001
        return [ModelDescriptor(model_name="llama3.2:latest", capability_tags=["chat", "local"])]


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "provider-admin-ollama@example.com",
            "password": "password123",
            "tenant_name": "Provider Tenant Ollama",
            "workspace_name": "Provider Workspace Ollama",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "provider-admin-ollama@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_ollama_provider_config_create_update_test_and_models(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setitem(provider_registry._providers, "ollama", StubOllamaProvider())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    create = client.post(
        "/api/v1/admin/providers/ollama/config",
        headers=headers,
        json={
            "provider_name": "ollama",
            "enabled": True,
            "base_url": "http://localhost:11434",
            "timeout_seconds": 35,
            "retry_count": 2,
            "metadata": {"deployment": "local"},
        },
    )
    assert create.status_code == 200
    provider_config_id = create.json()["id"]

    update = client.put(
        f"/api/v1/admin/providers/ollama/config/{provider_config_id}",
        headers=headers,
        json={"enabled": False, "retry_count": 6},
    )
    assert update.status_code == 200
    assert update.json()["enabled"] is False
    assert update.json()["retry_count"] == 6

    test_connection = client.post(
        f"/api/v1/admin/providers/ollama/config/{provider_config_id}/test",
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
            model_name="codellama:7b",
            capability_tags=["chat", "local"],
            context_window=8192,
            max_output_tokens=1024,
            local_private_flag=True,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )
    db_session.commit()

    models = client.get(
        f"/api/v1/admin/providers/ollama/config/{provider_config_id}/models",
        headers=headers,
    )
    assert models.status_code == 200
    payload = models.json()
    names = [item["model_name"] for item in payload]
    assert "codellama:7b" in names
    assert "llama3.2:latest" in names
    discovered = next(item for item in payload if item["model_name"] == "llama3.2:latest")
    assert discovered["local_private_flag"] is True


def test_ollama_provider_config_requires_admin(
    client: TestClient,
    db_session: Session,
) -> None:
    viewer_role = db_session.scalar(select(Role).where(Role.key == "viewer"))
    assert viewer_role is not None

    tenant = Tenant(name="Ollama Viewer Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Ollama Viewer Workspace", slug="ollama-viewer")
    user = User(
        tenant_id=tenant.id,
        email="ollama-viewer@example.com",
        full_name="Ollama Viewer",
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
        "/api/v1/admin/providers/ollama/config",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_name": "ollama",
            "enabled": True,
            "base_url": "http://localhost:11434",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "insufficient_permissions"
