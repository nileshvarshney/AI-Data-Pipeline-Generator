from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    PipelineArtifactBundle,
    PipelineArtifactFile,
    PipelinePlan,
    SourceConnection,
    SourceSchema,
    SourceSystem,
    SourceTable,
    User,
    Workspace,
)


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "artifact-admin@example.com",
            "password": "password123",
            "tenant_name": "Artifact Tenant",
            "workspace_name": "Artifact Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "artifact-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_pipeline_plan_for_artifacts(db_session: Session, source_kind: str = "csv") -> str:
    user = db_session.scalar(select(User).where(User.email == "artifact-admin@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    source_system = SourceSystem(
        key=source_kind,
        display_name=source_kind.upper(),
        description=f"{source_kind} source",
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
        name=f"{source_kind}-source",
        status="connected",
        connection_config_json={},
    )
    db_session.add(connection)
    db_session.flush()

    schema = SourceSchema(
        source_connection_id=connection.id,
        name="public",
        normalized_name="public",
        metadata_json={},
    )
    db_session.add(schema)
    db_session.flush()

    table_orders = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="orders",
        normalized_name="orders",
        row_count=120,
        metadata_json={},
    )
    table_customers = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="customers",
        normalized_name="customers",
        row_count=12,
        metadata_json={},
    )
    db_session.add_all([table_orders, table_customers])
    db_session.flush()

    plan = PipelinePlan(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        requirement_text="Build analytics-ready dbt models",
        plan_json={
            "summary": "Build order mart",
            "assumptions": ["Daily refresh"],
            "source_tables": ["public.orders", "public.customers"],
            "inferred_relationships": ["public.orders.customer_id -> public.customers.id"],
            "target_modeling_approach": "dbt star schema",
            "layer_design": [
                {"layer": "raw", "description": "Raw inputs"},
                {"layer": "staging", "description": "Staging models"},
                {"layer": "intermediate", "description": "Joined models"},
                {"layer": "marts", "description": "Fact and dimensions"},
            ],
            "dependency_order": ["stg_orders", "int_orders", "fct_orders"],
            "candidate_fact_tables": ["fct_orders"],
            "candidate_dimension_tables": ["dim_customers"],
            "data_quality_rules": ["orders.id unique", "orders.customer_id not null"],
            "documentation_plan": ["ERD", "Model catalog"],
        },
        status="generated",
        metadata_json={
            "source_metadata_snapshot": {
                "connections": [str(connection.id)],
                "selected_tables": ["public.orders", "public.customers"],
                "tables": [
                    {"schema": "public", "table": "orders", "row_count": 120},
                    {"schema": "public", "table": "customers", "row_count": 12},
                ],
                "relationships": [
                    {
                        "from_table": "public.orders",
                        "from_column": "customer_id",
                        "to_table": "public.customers",
                        "to_column": "id",
                    }
                ],
            }
        },
    )
    db_session.add(plan)
    db_session.commit()
    return str(plan.id)


def test_generate_artifacts_bundle_and_files(client: TestClient, db_session: Session, tmp_path: Path) -> None:
    settings = get_settings()
    previous_dir = settings.artifact_storage_dir
    settings.artifact_storage_dir = str(tmp_path / "artifacts")

    try:
        token = _register_admin_and_login(client)
        plan_id = _seed_pipeline_plan_for_artifacts(db_session, source_kind="csv")
        headers = {"Authorization": f"Bearer {token}"}

        response = client.post(
            f"/api/v1/pipeline-generator/plans/{plan_id}/artifacts/generate",
            headers=headers,
            json={"target_format": "postgresql_dbt", "storage_backend": "local_fs"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()

        expected_paths = {
            "README.md",
            "docs/pipeline_plan.md",
            "dbt_project.yml",
            "profiles/profiles.yml.template",
            "models/sources.yml",
            "models/schema.yml",
            "models/staging/stg_orders.sql",
            "models/staging/stg_customers.sql",
            "models/intermediate/int_orders.sql",
            "models/intermediate/int_customers.sql",
            "models/marts/fct_orders.sql",
            "models/marts/dim_customers.sql",
            "lineage.json",
            "assumptions.json",
            "profile_summary.json",
        }

        file_paths = {item["relative_path"] for item in payload["files"]}
        assert expected_paths.issubset(file_paths)

        bundle = db_session.get(PipelineArtifactBundle, UUID(payload["bundle_id"]))
        assert bundle is not None
        files = db_session.scalars(
            select(PipelineArtifactFile).where(PipelineArtifactFile.bundle_id == bundle.id)
        ).all()
        assert len(files) >= len(expected_paths)

        on_disk = Path(settings.artifact_storage_dir) / payload["bundle_id"] / "dbt_project.yml"
        assert on_disk.exists()
        assert "config-version" in on_disk.read_text(encoding="utf-8")

        get_bundle = client.get(
            f"/api/v1/pipeline-generator/artifact-bundles/{payload['bundle_id']}",
            headers=headers,
        )
        assert get_bundle.status_code == 200
        assert get_bundle.json()["bundle_id"] == payload["bundle_id"]
    finally:
        settings.artifact_storage_dir = previous_dir


@pytest.mark.parametrize(
    ("target_format", "profile_marker", "staging_marker", "mart_marker"),
    [
        ("snowflake_dbt", "type: snowflake", "try_to_timestamp_ntz", "materialized='table'"),
        ("bigquery_dbt", "type: bigquery", "SAFE_CAST", "materialized='table'"),
        ("redshift_dbt", "type: redshift", "cast(order_date as timestamp)", "dist='customer_id'"),
        ("databricks_dbt", "type: databricks", "to_timestamp(order_date)", "file_format='delta'"),
    ],
)
def test_artifact_generation_target_aware_outputs(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    target_format: str,
    profile_marker: str,
    staging_marker: str,
    mart_marker: str,
) -> None:
    settings = get_settings()
    previous_dir = settings.artifact_storage_dir
    settings.artifact_storage_dir = str(tmp_path / "artifacts")
    try:
        token = _register_admin_and_login(client)
        plan_id = _seed_pipeline_plan_for_artifacts(db_session, source_kind="csv")
        headers = {"Authorization": f"Bearer {token}"}

        response = client.post(
            f"/api/v1/pipeline-generator/plans/{plan_id}/artifacts/generate",
            headers=headers,
            json={"target_format": target_format, "storage_backend": "local_fs"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["target_format"] == target_format

        bundle_dir = Path(settings.artifact_storage_dir) / payload["bundle_id"]
        profile_template = (bundle_dir / "profiles/profiles.yml.template").read_text(encoding="utf-8")
        staging_sql = (bundle_dir / "models/staging/stg_orders.sql").read_text(encoding="utf-8")
        mart_sql = (bundle_dir / "models/marts/fct_orders.sql").read_text(encoding="utf-8")

        assert profile_marker in profile_template
        assert staging_marker in staging_sql
        assert mart_marker in mart_sql
    finally:
        settings.artifact_storage_dir = previous_dir


def test_artifact_generation_rejects_unsupported_source_system(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    settings = get_settings()
    previous_dir = settings.artifact_storage_dir
    settings.artifact_storage_dir = str(tmp_path / "artifacts")

    try:
        token = _register_admin_and_login(client)
        plan_id = _seed_pipeline_plan_for_artifacts(db_session, source_kind="bigquery")
        headers = {"Authorization": f"Bearer {token}"}

        response = client.post(
            f"/api/v1/pipeline-generator/plans/{plan_id}/artifacts/generate",
            headers=headers,
            json={"target_format": "generic_sql_dbt", "storage_backend": "local_fs"},
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "artifact_generation_source_not_supported"
    finally:
        settings.artifact_storage_dir = previous_dir
