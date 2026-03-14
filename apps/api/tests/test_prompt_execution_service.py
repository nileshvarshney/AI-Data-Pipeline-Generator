from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    PromptExecution,
    Role,
    Tenant,
    User,
    UserWorkspaceRole,
    Workspace,
    WorkspaceAllowedModel,
)
from app.llm.base import LLMResponse
from app.llm.execution import PromptExecutionService
from app.llm.registry import ProviderRegistry
from app.secrets import secret_manager
from app.services.provider_config import ModelCreate, ProviderConfigCreate, provider_config_service


class StubChatProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        return LLMResponse(
            output_text="ok",
            model_name=request.model_name,
            prompt_tokens=20,
            completion_tokens=11,
            raw_response={"id": "stub"},
        )

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        return LLMResponse(
            output_text='{"ok":true}',
            model_name=request.model_name,
            prompt_tokens=10,
            completion_tokens=4,
            raw_response={"id": "stub_structured"},
        )

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError



def test_prompt_execution_service_logs_chat_execution(db_session: Session) -> None:
    tenant = Tenant(name="Exec Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Exec Workspace", slug="exec-workspace")
    user = User(
        tenant_id=tenant.id,
        email="exec@example.com",
        full_name="Exec User",
        password_hash="hash",
    )
    db_session.add_all([workspace, user])
    db_session.flush()

    admin_role = db_session.scalar(select(Role).where(Role.key == "admin"))
    assert admin_role is not None
    db_session.add(UserWorkspaceRole(user_id=user.id, workspace_id=workspace.id, role_id=admin_role.id))

    reference = secret_manager.create_secret_reference(
        db_session,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name="openai_exec_secret",
        secret_kind="provider_credential",
        secret_value="sk-test",
        backend="db_encrypted",
        external_key=None,
    )

    provider_config = provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=str(tenant.id),
            workspace_id=str(workspace.id),
            provider_name="openai",
            enabled=True,
            secret_reference_id=str(reference.id),
        ),
    )

    model = provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(provider_config.id),
            model_name="gpt-4o-mini",
            capability_tags=["chat"],
            context_window=128000,
            max_output_tokens=2048,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )

    db_session.add(
        WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=model.id)
    )
    db_session.commit()

    registry = ProviderRegistry()
    registry.register(StubChatProvider())
    service = PromptExecutionService(registry)

    response = service.execute_chat(
        db_session,
        tenant_id=str(tenant.id),
        workspace_id=str(workspace.id),
        actor_user_id=str(user.id),
        provider_config_id=str(provider_config.id),
        model_name="gpt-4o-mini",
        messages=[{"role": "user", "content": "hello"}],
        max_output_tokens=200,
    )
    db_session.commit()

    assert response.output_text == "ok"
    execution = db_session.scalar(
        select(PromptExecution).order_by(PromptExecution.created_at.desc())
    )
    assert execution is not None
    assert execution.status == "success"
    assert execution.prompt_tokens == 20
    assert execution.completion_tokens == 11
