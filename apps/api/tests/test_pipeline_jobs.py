from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    PipelineArtifactBundle,
    PipelineJobExecution,
    PipelinePlan,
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
                '"summary":"Job test plan",'
                '"assumptions":["Daily refresh"],'
                '"source_tables":["public.orders"],'
                '"inferred_relationships":[], '
                '"target_modeling_approach":"medallion",'
                '"layer_design":[{"layer":"raw","description":"land"}],'
                '"dependency_order":["stg_orders"],'
                '"candidate_fact_tables":["fct_orders"],'
                '"candidate_dimension_tables":["dim_customer"],'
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
            "email": "jobs-admin@example.com",
            "password": "password123",
            "tenant_name": "Jobs Tenant",
            "workspace_name": "Jobs Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "jobs-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_source_metadata(db_session: Session) -> str:
    user = db_session.scalar(select(User).where(User.email == "jobs-admin@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    source_system = SourceSystem(
        key="csv",
        display_name="CSV",
        description="csv",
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
        name="orders-csv",
        status="connected",
        connection_config_json={},
    )
    db_session.add(connection)
    db_session.flush()

    schema = SourceSchema(source_connection_id=connection.id, name="public", normalized_name="public", metadata_json={})
    db_session.add(schema)
    db_session.flush()

    table = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="orders",
        normalized_name="orders",
        row_count=2,
        metadata_json={},
    )
    db_session.add(table)
    db_session.commit()
    return str(connection.id)


def _seed_provider_model(db_session: Session) -> tuple[str, str]:
    user = db_session.scalar(select(User).where(User.email == "jobs-admin@example.com"))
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


def test_submit_pipeline_plan_job_sync(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProvider())

    token = _register_admin_and_login(client)
    connection_id = _seed_source_metadata(db_session)
    provider_id, model_name = _seed_provider_model(db_session)

    response = client.post(
        "/api/v1/pipeline-generator/plans/submit",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "requirement_text": "Build a sales mart",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders"],
            "provider_config_id": provider_id,
            "model_name": model_name,
            "run_sync": True,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["result"]["pipeline_plan_id"]

    job = db_session.get(PipelineJobExecution, UUID(payload["id"]))
    assert job is not None
    assert job.status == "succeeded"
    plan = db_session.get(PipelinePlan, UUID(payload["result"]["pipeline_plan_id"]))
    assert plan is not None


def test_submit_artifact_job_sync(client: TestClient, db_session: Session, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubPlanningProvider())

    settings = get_settings()
    previous_dir = settings.artifact_storage_dir
    settings.artifact_storage_dir = str(tmp_path / "artifacts")

    try:
        token = _register_admin_and_login(client)
        connection_id = _seed_source_metadata(db_session)
        provider_id, model_name = _seed_provider_model(db_session)

        plan_response = client.post(
            "/api/v1/pipeline-generator/plans/submit",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "requirement_text": "Build a sales mart",
                "selected_source_connection_ids": [connection_id],
                "selected_tables": ["public.orders"],
                "provider_config_id": provider_id,
                "model_name": model_name,
                "run_sync": True,
            },
        )
        assert plan_response.status_code == 200, plan_response.text
        plan_id = plan_response.json()["result"]["pipeline_plan_id"]

        artifact_response = client.post(
            f"/api/v1/pipeline-generator/plans/{plan_id}/artifacts/submit",
            headers={"Authorization": f"Bearer {token}"},
            json={"target_format": "generic_sql_dbt", "storage_backend": "local_fs", "run_sync": True},
        )
        assert artifact_response.status_code == 200, artifact_response.text
        payload = artifact_response.json()
        assert payload["status"] == "succeeded"
        assert payload["result"]["bundle_id"]

        bundle = db_session.get(PipelineArtifactBundle, UUID(payload["result"]["bundle_id"]))
        assert bundle is not None
    finally:
        settings.artifact_storage_dir = previous_dir
