from sqlalchemy.orm import Session

from app.db.models import LLMModel, Tenant, Workspace
from app.services.provider_config import (
    ModelCreate,
    ProviderConfigCreate,
    ProviderConfigUpdate,
    provider_config_service,
)


def test_provider_config_crud_persistence(db_session: Session) -> None:
    tenant = Tenant(name="LLM Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="LLM Workspace", slug="llm-workspace")
    db_session.add(workspace)
    db_session.flush()

    created = provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=str(tenant.id),
            workspace_id=str(workspace.id),
            provider_name="openai",
            enabled=True,
            base_url="https://api.openai.example",
            timeout_seconds=40,
            retry_count=3,
            metadata={"region": "us"},
        ),
    )
    db_session.commit()

    listed = provider_config_service.list_configs(
        db_session,
        tenant_id=str(tenant.id),
        workspace_id=str(workspace.id),
    )
    assert len(listed) == 1
    assert listed[0].provider_name == "openai"

    updated = provider_config_service.update_config(
        db_session,
        provider_config_id=str(created.id),
        tenant_id=str(tenant.id),
        workspace_id=str(workspace.id),
        payload=ProviderConfigUpdate(enabled=False, retry_count=7),
    )
    db_session.commit()

    assert updated.enabled is False
    assert updated.retry_count == 7

    deleted = provider_config_service.delete_config(
        db_session,
        provider_config_id=str(created.id),
        tenant_id=str(tenant.id),
        workspace_id=str(workspace.id),
    )
    db_session.commit()

    assert deleted is True
    assert (
        provider_config_service.list_configs(
            db_session,
            tenant_id=str(tenant.id),
            workspace_id=str(workspace.id),
        )
        == []
    )


def test_llm_model_metadata_fields_persist(db_session: Session) -> None:
    tenant = Tenant(name="Model Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Model Workspace", slug="model-workspace")
    db_session.add(workspace)
    db_session.flush()

    provider_config = provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=str(tenant.id),
            workspace_id=str(workspace.id),
            provider_name="anthropic",
            enabled=True,
            base_url="https://llm.example",
            metadata={"tier": "enterprise"},
        ),
    )

    model = provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(provider_config.id),
            model_name="claude-enterprise",
            capability_tags=["chat", "tool-use", "json"],
            context_window=200000,
            max_output_tokens=4096,
            local_private_flag=True,
            enterprise_approved_flag=True,
            metadata={"latency_profile": "balanced"},
        ),
    )
    db_session.commit()

    loaded = db_session.get(LLMModel, model.id)
    assert loaded is not None
    assert loaded.model_name == "claude-enterprise"
    assert loaded.capability_tags == ["chat", "tool-use", "json"]
    assert loaded.context_window == 200000
    assert loaded.max_output_tokens == 4096
    assert loaded.local_private_flag is True
    assert loaded.enterprise_approved_flag is True
    assert loaded.metadata_json == {"latency_profile": "balanced"}
