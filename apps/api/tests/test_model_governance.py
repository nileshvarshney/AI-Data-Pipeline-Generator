from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LLMModel, LLMProviderConfig, PromptExecution
from app.llm.base import LLMResponse
from app.llm.registry import provider_registry
from app.services.provider_config import ModelCreate, ProviderConfigCreate, provider_config_service


class StubChatProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        if request.model_name == "gpt-4o-mini" and request.metadata.get("force_fail_primary"):
            raise RuntimeError("forced_primary_failure")
        return LLMResponse(
            output_text=f"ok:{request.model_name}",
            model_name=request.model_name,
            prompt_tokens=12,
            completion_tokens=5,
            raw_response={"id": "stub"},
        )

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "governance-admin@example.com",
            "password": "password123",
            "tenant_name": "Governance Tenant",
            "workspace_name": "Governance Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "governance-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _create_provider_and_models(db_session: Session, *, tenant_id: str, workspace_id: str) -> tuple[str, str, str]:
    config = provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            provider_name="openai",
            enabled=True,
            timeout_seconds=20,
            retry_count=0,
        ),
    )
    first = provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(config.id),
            model_name="gpt-4o-mini",
            capability_tags=["fast", "code"],
            local_private_flag=False,
            enterprise_approved_flag=False,
            enabled=True,
        ),
    )
    second = provider_config_service.create_model(
        db_session,
        ModelCreate(
            provider_config_id=str(config.id),
            model_name="gpt-4.1-mini",
            capability_tags=["reasoning"],
            local_private_flag=True,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )
    db_session.commit()
    return str(config.id), str(first.id), str(second.id)


def test_workspace_model_governance_and_generation_enforcement(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubChatProvider())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    tenant_id = me["user"]["tenant_id"]
    workspace_id = me["workspace"]["id"]

    provider_config_id, non_local_model_id, local_model_id = _create_provider_and_models(
        db_session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )

    set_allowed = client.put(
        "/api/v1/model-governance/workspace-settings/allowed-models",
        headers=headers,
        json={"llm_model_ids": [non_local_model_id, local_model_id]},
    )
    assert set_allowed.status_code == 200
    assert sorted(set_allowed.json()["allowed_model_ids"]) == sorted([non_local_model_id, local_model_id])

    set_default = client.put(
        "/api/v1/model-governance/workspace-settings/default-model",
        headers=headers,
        json={"llm_model_id": non_local_model_id},
    )
    assert set_default.status_code == 200
    assert set_default.json()["default_llm_model_id"] == non_local_model_id

    # default routing path should work without explicit model/provider
    generated = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert generated.status_code == 200
    assert generated.json()["model_name"] == "gpt-4o-mini"

    set_fallback = client.put(
        "/api/v1/model-governance/workspace-settings/fallback-chain",
        headers=headers,
        json={"llm_model_ids": [local_model_id]},
    )
    assert set_fallback.status_code == 200

    auto_routed = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "routing_mode": "auto",
            "messages": [{"role": "user", "content": "route"}],
            "metadata": {"force_fail_primary": True},
        },
    )
    assert auto_routed.status_code == 200
    assert auto_routed.json()["model_name"] == "gpt-4.1-mini"
    assert auto_routed.json()["fallback_used"] is True
    assert auto_routed.json()["routed_via"] == "auto_placeholder"
    success_executions = db_session.scalars(
        select(PromptExecution).where(PromptExecution.status == "success")
    ).all()
    latest_exec = next(
        (
            item
            for item in reversed(success_executions)
            if isinstance(item.metadata_json, dict) and item.metadata_json.get("fallback_used") is True
        ),
        None,
    )
    assert latest_exec is not None
    latest_model = db_session.get(LLMModel, latest_exec.llm_model_id)
    assert latest_model is not None
    assert latest_model.model_name == "gpt-4.1-mini"
    assert isinstance(latest_exec.metadata_json, dict)
    assert latest_exec.metadata_json.get("fallback_used") is True

    auto_capability = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "routing_mode": "auto",
            "messages": [{"role": "user", "content": "optimize for reasoning"}],
            "metadata": {"capability_tags": ["reasoning"]},
        },
    )
    assert auto_capability.status_code == 200
    assert auto_capability.json()["model_name"] == "gpt-4.1-mini"
    assert auto_capability.json()["fallback_used"] is False
    assert auto_capability.json()["routed_via"] == "auto_placeholder"

    # local-only governance should block non-local default model
    set_modes = client.put(
        "/api/v1/model-governance/workspace-settings/modes",
        headers=headers,
        json={"local_only_mode": True, "enterprise_approved_only_mode": False, "routing_mode": "manual"},
    )
    assert set_modes.status_code == 200

    blocked = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "provider_config_id": provider_config_id,
            "model_name": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert blocked.status_code == 400
    assert "llm_model_not_local_private" in blocked.text

    # enterprise/local approved model succeeds
    ok = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "provider_config_id": provider_config_id,
            "model_name": "gpt-4.1-mini",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["model_name"] == "gpt-4.1-mini"

    # remove model from allowed list -> access denied by allowed model restriction
    set_allowed_again = client.put(
        "/api/v1/model-governance/workspace-settings/allowed-models",
        headers=headers,
        json={"llm_model_ids": [non_local_model_id]},
    )
    assert set_allowed_again.status_code == 200

    denied = client.post(
        "/api/v1/llm/chat",
        headers=headers,
        json={
            "provider_config_id": provider_config_id,
            "model_name": "gpt-4.1-mini",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert denied.status_code == 400
    assert "llm_model_not_allowed_for_workspace" in denied.text


def test_model_registry_lists_configured_models(
    client: TestClient,
    db_session: Session,
) -> None:
    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()

    _create_provider_and_models(
        db_session,
        tenant_id=me["user"]["tenant_id"],
        workspace_id=me["workspace"]["id"],
    )

    payload = client.get("/api/v1/model-governance/registry", headers=headers)
    assert payload.status_code == 200
    providers = payload.json()
    assert len(providers) >= 1
    assert providers[0]["models"]

    provider_rows = db_session.scalars(select(LLMProviderConfig)).all()
    assert provider_rows
