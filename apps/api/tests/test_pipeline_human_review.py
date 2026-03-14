from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    PipelinePlan,
    PipelinePlanReviewEvent,
    SourceColumn,
    SourceConnection,
    SourceSchema,
    SourceSystem,
    SourceTable,
    User,
    Workspace,
    WorkspaceAllowedModel,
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
        return LLMResponse(
            output_text=(
                "{"
                '"summary":"Human review test plan",'
                '"assumptions":["Daily refresh"],'
                '"source_tables":["public.orders","public.customers"],'
                '"inferred_relationships":["public.orders.customer_id -> public.customers.id"],'
                '"target_modeling_approach":"Medallion",'
                '"layer_design":[{"layer":"raw","description":"land"}],'
                '"dependency_order":["stg_orders"],'
                '"candidate_fact_tables":["fct_orders"],'
                '"candidate_dimension_tables":["dim_customers"],'
                '"data_quality_rules":["orders.id unique"],'
                '"documentation_plan":["README"]'
                "}"
            ),
            model_name=request.model_name,
            prompt_tokens=10,
            completion_tokens=20,
            raw_response={"stub": True},
        )

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "review-admin@example.com",
            "password": "password123",
            "tenant_name": "Review Tenant",
            "workspace_name": "Review Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "review-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_source_metadata(db_session: Session) -> str:
    user = db_session.scalar(select(User).where(User.email == "review-admin@example.com"))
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
        metadata_json={},
    )
    orders = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="orders",
        normalized_name="orders",
        row_count=2,
        metadata_json={},
    )
    db_session.add_all([customers, orders])
    db_session.flush()

    db_session.add_all(
        [
            SourceColumn(source_connection_id=connection.id, source_table_id=customers.id, name="id", normalized_name="id", data_type="integer", is_nullable=False, ordinal_position=1, metadata_json={}),
            SourceColumn(source_connection_id=connection.id, source_table_id=orders.id, name="customer_id", normalized_name="customer_id", data_type="integer", is_nullable=False, ordinal_position=2, metadata_json={}),
        ]
    )
    db_session.commit()
    return str(connection.id)


def _seed_provider_model(db_session: Session) -> tuple[str, str]:
    user = db_session.scalar(select(User).where(User.email == "review-admin@example.com"))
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
            capability_tags=["planning"],
            context_window=128000,
            max_output_tokens=4096,
            enterprise_approved_flag=True,
            enabled=True,
        ),
    )
    db_session.add(WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=model.id))
    db_session.commit()
    return str(provider.id), model.model_name


def test_pipeline_human_review_edit_regenerate_approve(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProvider())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    connection_id = _seed_source_metadata(db_session)
    provider_id, model_name = _seed_provider_model(db_session)

    plan_response = client.post(
        "/api/v1/pipeline-generator/plans",
        headers=headers,
        json={
            "requirement_text": "Build daily analytics pipeline for sales.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders", "public.customers"],
            "provider_config_id": provider_id,
            "model_name": model_name,
        },
    )
    assert plan_response.status_code == 200, plan_response.text
    plan_id = plan_response.json()["id"]

    review = client.get(f"/api/v1/pipeline-generator/plans/{plan_id}/review", headers=headers)
    assert review.status_code == 200
    assert review.json()["history"] == []

    edit = client.put(
        f"/api/v1/pipeline-generator/plans/{plan_id}/review",
        headers=headers,
        json={
            "assumptions": ["Daily refresh", "Late-arriving facts expected"],
            "inferred_relationships": ["public.orders.customer_id -> public.customers.id"],
            "notes": "Reviewed by data architect",
        },
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["status"] == "reviewed"
    assert len(edit.json()["history"]) == 1

    regenerate = client.post(
        f"/api/v1/pipeline-generator/plans/{plan_id}/review/regenerate",
        headers=headers,
        json={"notes": "Regenerate with reviewed assumptions"},
    )
    assert regenerate.status_code == 200, regenerate.text
    regenerated_plan_id = regenerate.json()["id"]
    assert regenerated_plan_id != plan_id

    approve = client.post(
        f"/api/v1/pipeline-generator/plans/{plan_id}/review/approve",
        headers=headers,
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["status"] == "approved"
    assert len(approve.json()["history"]) == 3

    plan = db_session.get(PipelinePlan, UUID(plan_id))
    assert plan is not None
    assert plan.status == "approved"

    history_rows = db_session.scalars(
        select(PipelinePlanReviewEvent).where(PipelinePlanReviewEvent.pipeline_plan_id == UUID(plan_id))
    ).all()
    assert len(history_rows) == 3

    actions = [row.action_type for row in history_rows]
    assert "edit" in actions
    assert "regenerate" in actions
    assert "approve" in actions

    audit_actions = [
        row.action_type
        for row in db_session.scalars(select(AuditLog).where(AuditLog.target_id == str(UUID(plan_id)))).all()
    ]
    assert "pipeline.plan.review.edit" in audit_actions
    assert "pipeline.plan.review.regenerate" in audit_actions
    assert "pipeline.plan.review.approve" in audit_actions
