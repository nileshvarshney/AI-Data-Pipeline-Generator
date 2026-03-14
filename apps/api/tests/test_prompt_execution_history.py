from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from uuid import UUID

from app.db.models import LLMModel, User, Workspace, WorkspaceAllowedModel
from app.llm.base import LLMResponse
from app.llm.registry import provider_registry
from app.services.provider_config import ModelCreate, ProviderConfigCreate, provider_config_service


class StubHistoryProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        return LLMResponse(
            output_text="history-test-response",
            model_name=request.model_name,
            prompt_tokens=12,
            completion_tokens=34,
            raw_response={"ok": True},
        )

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "history-admin@example.com",
            "password": "password123",
            "tenant_name": "History Tenant",
            "workspace_name": "History Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "history-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_provider_model(db_session: Session) -> tuple[str, str]:
    user = db_session.scalar(select(User).where(User.email == "history-admin@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    provider = provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            provider_name="openai",
            enabled=True,
        ),
    )
    model = provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(provider.id),
            model_name="gpt-4o-mini",
            capability_tags=["chat"],
            context_window=128000,
            max_output_tokens=4096,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )
    db_session.add(WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=model.id))
    db_session.commit()
    return str(provider.id), model.model_name


def test_prompt_execution_history_endpoint(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubHistoryProvider())

    token = _register_admin_and_login(client)
    provider_config_id, model_name = _seed_provider_model(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    chat_response = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "provider_config_id": provider_config_id,
            "model_name": model_name,
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert chat_response.status_code == 200, chat_response.text

    intake_response = client.post(
        "/api/v1/pipeline-generator/requirement-intake",
        headers=headers,
        json={
            "project_name": "History Project",
            "business_goal": "Build a reporting pipeline with full prompt traceability.",
            "selected_source_connection_ids": [],
            "selected_tables": [],
            "target_platform": "postgresql",
            "design_pattern": "medallion",
            "selected_provider_config_id": provider_config_id,
            "selected_llm_model_id": str(
                db_session.scalar(
                    select(LLMModel.id).where(
                        LLMModel.provider_config_id == UUID(provider_config_id),
                        LLMModel.model_name == model_name,
                    )
                )
            ),
            "compare_llm_model_ids": [],
            "template_name": "pipeline.requirement_intake",
        },
    )
    assert intake_response.status_code == 200, intake_response.text

    history_response = client.get("/api/v1/llm/prompt-executions?limit=20", headers=headers)
    assert history_response.status_code == 200, history_response.text
    payload = history_response.json()
    assert len(payload["items"]) >= 2

    chat_item = next((item for item in payload["items"] if item["status"] == "success"), None)
    assert chat_item is not None
    assert chat_item["provider"] == "openai"
    assert chat_item["model"] == "gpt-4o-mini"
    assert chat_item["total_tokens"] == 46

    rendered_item = next((item for item in payload["items"] if item["status"] == "rendered_only"), None)
    assert rendered_item is not None
    assert rendered_item["template_name"] == "pipeline.requirement_intake"


def test_request_trace_correlation_headers(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={
            "X-Request-ID": "req-123",
            "X-Trace-ID": "trace-123",
            "X-Correlation-ID": "corr-123",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == "req-123"
    assert response.headers.get("X-Trace-ID") == "trace-123"
    assert response.headers.get("X-Correlation-ID") == "corr-123"
