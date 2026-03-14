from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PipelinePlan,
    PipelinePlanComparisonSession,
    PromptExecution,
    SourceColumn,
    SourceConnection,
    SourceProfile,
    SourceSchema,
    SourceSystem,
    SourceTable,
    User,
    Workspace,
    WorkspaceAllowedModel,
    WorkspaceSetting,
)
from app.llm.base import LLMResponse
from app.llm.registry import provider_registry
from app.services.provider_config import ModelCreate, ProviderConfigCreate, provider_config_service


class StubPlanningProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        model_name = request.model_name
        return LLMResponse(
            output_text=(
                "{"
                f'"summary":"{model_name}: Build a medallion pipeline for order analytics.",'
                '"assumptions":["Source refresh is daily"],'
                '"source_tables":["public.orders","public.customers"],'
                '"inferred_relationships":["public.orders.customer_id -> public.customers.id"],'
                '"target_modeling_approach":"Medallion + star marts",'
                '"layer_design":[{"layer":"raw","description":"Land source snapshots"},'
                '{"layer":"staging","description":"Type-safe cleaned tables"},'
                '{"layer":"intermediate","description":"Conformed joins"},'
                '{"layer":"marts","description":"Fact/dim models for BI"}],'
                '"dependency_order":["raw_orders","stg_orders","int_customer_orders","fct_orders"],'
                '"candidate_fact_tables":["fct_orders"],'
                '"candidate_dimension_tables":["dim_customer"],'
                '"data_quality_rules":["orders.id unique","orders.customer_id not null"],'
                '"documentation_plan":["ERD","Model docs","Runbook"]'
                "}"
            ),
            model_name=model_name,
            prompt_tokens=111,
            completion_tokens=222,
            raw_response={"stub": True},
        )

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError


class StubPlanningProviderWithPrimaryFailure(StubPlanningProvider):
    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        if request.model_name == "gpt-4o-mini":
            raise RuntimeError("forced_primary_failure")
        return super().structured_generate(request, config=config, json_schema=json_schema)


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "plan-admin@example.com",
            "password": "password123",
            "tenant_name": "Plan Tenant",
            "workspace_name": "Plan Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "plan-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_source_metadata(db_session: Session) -> str:
    user = db_session.scalar(select(User).where(User.email == "plan-admin@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    source_system = SourceSystem(
        key="postgres",
        display_name="PostgreSQL",
        description="postgres",
        is_enabled=True,
        capabilities_json={"introspection": True},
    )
    db_session.add(source_system)
    db_session.flush()

    connection = SourceConnection(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        source_system_id=source_system.id,
        created_by_user_id=user.id,
        name="warehouse",
        status="connected",
        connection_config_json={},
    )
    db_session.add(connection)
    db_session.flush()

    schema = SourceSchema(source_connection_id=connection.id, name="public", normalized_name="public", metadata_json={})
    db_session.add(schema)
    db_session.flush()

    customers = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="customers",
        normalized_name="customers",
        row_count=2,
        metadata_json={"candidate_primary_keys": [{"column": "id", "score": 0.95, "reasons": ["id_pattern"]}]},
    )
    orders = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="orders",
        normalized_name="orders",
        row_count=2,
        metadata_json={"candidate_primary_keys": [{"column": "id", "score": 0.9, "reasons": ["id_pattern"]}]},
    )
    db_session.add_all([customers, orders])
    db_session.flush()

    db_session.add_all(
        [
            SourceColumn(source_connection_id=connection.id, source_table_id=customers.id, name="id", normalized_name="id", data_type="integer", is_nullable=False, ordinal_position=1, metadata_json={}),
            SourceColumn(source_connection_id=connection.id, source_table_id=customers.id, name="name", normalized_name="name", data_type="string", is_nullable=False, ordinal_position=2, metadata_json={}),
            SourceColumn(source_connection_id=connection.id, source_table_id=orders.id, name="id", normalized_name="id", data_type="integer", is_nullable=False, ordinal_position=1, metadata_json={}),
            SourceColumn(source_connection_id=connection.id, source_table_id=orders.id, name="customer_id", normalized_name="customer_id", data_type="integer", is_nullable=False, ordinal_position=2, metadata_json={}),
        ]
    )
    db_session.add_all(
        [
            SourceProfile(source_connection_id=connection.id, source_table_id=customers.id, profile_json={"row_count": 2, "sample_rows": [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]}),
            SourceProfile(source_connection_id=connection.id, source_table_id=orders.id, profile_json={"row_count": 2, "sample_rows": [{"id": 10, "customer_id": 1}, {"id": 11, "customer_id": 2}]}),
        ]
    )
    db_session.commit()
    return str(connection.id)


def _seed_provider_models(db_session: Session, model_names: list[str]) -> tuple[str, list[str]]:
    user = db_session.scalar(select(User).where(User.email == "plan-admin@example.com"))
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

    created_model_ids: list[str] = []
    for name in model_names:
        model = provider_config_service.create_model(
            db_session,
            ModelCreate(
                provider_config_id=str(provider.id),
                model_name=name,
                capability_tags=["planning"],
                context_window=128000,
                max_output_tokens=4096,
                enterprise_approved_flag=True,
                enabled=True,
            ),
        )
        db_session.add(WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=model.id))
        created_model_ids.append(str(model.id))

    db_session.commit()
    return str(provider.id), created_model_ids


def test_pipeline_plan_generation_endpoint(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProvider())

    token = _register_admin_and_login(client)
    connection_id = _seed_source_metadata(db_session)
    provider_config_id, model_ids = _seed_provider_models(db_session, ["gpt-4o-mini"])

    model = db_session.get(LLMModel, UUID(model_ids[0]))
    assert model is not None

    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/v1/pipeline-generator/plans",
        headers=headers,
        json={
            "requirement_text": "Build a daily sales analytics pipeline with conformed customer metrics.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders", "public.customers"],
            "provider_config_id": provider_config_id,
            "model_name": model.model_name,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["id"]
    assert payload["prompt_execution_id"]
    assert payload["plan"]["summary"].startswith(model.model_name)

    plan = db_session.get(PipelinePlan, UUID(payload["id"]))
    assert plan is not None
    execution = db_session.get(PromptExecution, UUID(payload["prompt_execution_id"]))
    assert execution is not None
    assert execution.status == "success"

    provider = db_session.get(LLMProviderConfig, UUID(provider_config_id))
    assert provider is not None


def test_pipeline_compare_run_and_select_final(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProvider())

    token = _register_admin_and_login(client)
    connection_id = _seed_source_metadata(db_session)
    _provider_config_id, model_ids = _seed_provider_models(db_session, ["gpt-4o-mini", "gpt-4.1-mini"])

    headers = {"Authorization": f"Bearer {token}"}
    compare = client.post(
        "/api/v1/pipeline-generator/compare-runs",
        headers=headers,
        json={
            "requirement_text": "Design a robust sales mart pipeline with conformed dimensions.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders", "public.customers"],
            "llm_model_ids": model_ids,
        },
    )
    assert compare.status_code == 200, compare.text
    payload = compare.json()
    assert payload["session_id"]
    assert payload["status"] == "completed"
    assert len(payload["results"]) == 2
    assert all(item["status"] == "success" for item in payload["results"])

    successful_plan_ids = [item["pipeline_plan_id"] for item in payload["results"] if item["pipeline_plan_id"]]
    assert len(successful_plan_ids) == 2

    finalize = client.put(
        f"/api/v1/pipeline-generator/compare-runs/{payload['session_id']}/final-plan",
        headers=headers,
        json={"pipeline_plan_id": successful_plan_ids[0]},
    )
    assert finalize.status_code == 200, finalize.text
    finalized = finalize.json()
    assert finalized["status"] == "finalized"
    assert finalized["selected_final_plan_id"] == successful_plan_ids[0]

    session = db_session.get(PipelinePlanComparisonSession, UUID(payload["session_id"]))
    assert session is not None
    assert str(session.selected_final_plan_id) == successful_plan_ids[0]


def test_pipeline_plan_generation_uses_fallback_chain_when_primary_fails(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProviderWithPrimaryFailure())

    token = _register_admin_and_login(client)
    connection_id = _seed_source_metadata(db_session)
    provider_config_id, model_ids = _seed_provider_models(db_session, ["gpt-4o-mini", "gpt-4.1-mini"])
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    workspace_id = me["workspace"]["id"]

    db_session.add(
        WorkspaceSetting(
            workspace_id=UUID(workspace_id),
            key="model_governance",
            value_json={
                "default_llm_model_id": model_ids[0],
                "enterprise_approved_only_mode": False,
                "local_only_mode": False,
                "routing_mode": "manual",
                "fallback_chain": [{"llm_model_id": model_ids[1]}],
            },
            updated_by_user_id=UUID(me["user"]["id"]),
        )
    )
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/v1/pipeline-generator/plans",
        headers=headers,
        json={
            "requirement_text": "Build a daily sales analytics pipeline with conformed customer metrics.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders", "public.customers"],
            "provider_config_id": provider_config_id,
            "model_name": "gpt-4o-mini",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    plan = db_session.get(PipelinePlan, UUID(payload["id"]))
    assert plan is not None
    model = db_session.get(LLMModel, plan.llm_model_id)
    assert model is not None
    assert model.model_name == "gpt-4.1-mini"
    assert isinstance(plan.metadata_json, dict)
    assert plan.metadata_json.get("fallback_used") is True
