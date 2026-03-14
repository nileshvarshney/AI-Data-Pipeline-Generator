import io
import zipfile
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    PipelineArtifact,
    PipelineArtifactBundle,
    PipelineArtifactFile,
    PipelinePlan,
    PipelineProject,
    PipelineVersion,
    User,
    Workspace,
)


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "project-admin@example.com",
            "password": "password123",
            "tenant_name": "Project Tenant",
            "workspace_name": "Project Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "project-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_plan_and_bundle(db_session: Session) -> tuple[str, str]:
    user = db_session.scalar(select(User).where(User.email == "project-admin@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    plan = PipelinePlan(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        requirement_text="Create a sales project",
        plan_json={
            "summary": "Sales mart plan",
            "assumptions": ["daily load"],
            "source_tables": ["public.orders"],
            "inferred_relationships": [],
            "target_modeling_approach": "star schema",
            "layer_design": [{"layer": "staging", "description": "clean"}],
            "dependency_order": ["stg_orders", "fct_orders"],
            "candidate_fact_tables": ["fct_orders"],
            "candidate_dimension_tables": ["dim_customer"],
            "data_quality_rules": ["orders.id unique"],
            "documentation_plan": ["docs"],
        },
        status="generated",
        metadata_json={},
    )
    db_session.add(plan)
    db_session.flush()

    bundle = PipelineArtifactBundle(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        pipeline_plan_id=plan.id,
        target_format="generic_sql_dbt",
        storage_backend="local_fs",
        storage_prefix="seed",
        status="generated",
        metadata_json={},
    )
    db_session.add(bundle)
    db_session.flush()

    db_session.add_all(
        [
            PipelineArtifactFile(
                bundle_id=bundle.id,
                relative_path="README.md",
                artifact_type="project_readme",
                content_text="# Seed Project",
                content_sha256="x",
                byte_size=14,
                storage_uri="/tmp/README.md",
                metadata_json={},
            ),
            PipelineArtifactFile(
                bundle_id=bundle.id,
                relative_path="models/staging/stg_orders.sql",
                artifact_type="staging_sql",
                content_text="select * from source",
                content_sha256="y",
                byte_size=22,
                storage_uri="/tmp/stg_orders.sql",
                metadata_json={},
            ),
        ]
    )
    db_session.commit()
    return str(plan.id), str(bundle.id)


def test_pipeline_project_create_list_versions_approve_and_artifacts(client: TestClient, db_session: Session) -> None:
    token = _register_admin_and_login(client)
    plan_id, bundle_id = _seed_plan_and_bundle(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    set_mode = client.put(
        "/api/v1/workspaces/deployment-mode",
        headers=headers,
        json={"deployment_mode": "hybrid"},
    )
    assert set_mode.status_code == 200
    assert set_mode.json()["deployment_mode"] == "hybrid"

    create = client.post(
        "/api/v1/pipeline-generator/projects",
        headers=headers,
        json={
            "name": "Sales Analytics",
            "slug": "sales-analytics",
            "description": "Sales project",
            "pipeline_plan_id": plan_id,
            "pipeline_artifact_bundle_id": bundle_id,
            "state": "generated",
            "change_notes": "Initial generated version",
        },
    )
    assert create.status_code == 200, create.text
    payload = create.json()
    project_id = payload["project"]["id"]
    latest_version_id = payload["latest_version"]["id"]

    projects = client.get("/api/v1/pipeline-generator/projects", headers=headers)
    assert projects.status_code == 200
    assert any(item["id"] == project_id for item in projects.json())

    detail = client.get(f"/api/v1/pipeline-generator/projects/{project_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["project"]["slug"] == "sales-analytics"
    assert detail.json()["project"]["deployment_mode"] == "hybrid"

    versions = client.get(f"/api/v1/pipeline-generator/projects/{project_id}/versions", headers=headers)
    assert versions.status_code == 200
    assert len(versions.json()) == 1
    assert versions.json()[0]["state"] == "generated"

    approve = client.post(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{latest_version_id}/approve",
        headers=headers,
        json={"approval_notes": "Looks good"},
    )
    assert approve.status_code == 200
    assert approve.json()["state"] == "approved"

    files = client.get(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{latest_version_id}/artifacts",
        headers=headers,
    )
    assert files.status_code == 200
    assert len(files.json()) >= 2

    artifact_id = files.json()[0]["id"]
    artifact = client.get(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{latest_version_id}/artifacts/{artifact_id}",
        headers=headers,
    )
    assert artifact.status_code == 200
    assert "content_text" in artifact.json()

    export = client.get(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{latest_version_id}/export",
        headers=headers,
    )
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("application/zip")
    assert "attachment;" in export.headers.get("content-disposition", "")

    zf = zipfile.ZipFile(io.BytesIO(export.content))
    names = set(zf.namelist())
    assert any(name.endswith("/README.md") for name in names)
    assert any(name.endswith("/metadata/export_metadata.json") for name in names)
    assert any(name.endswith("/docs/EXPORT_README.md") for name in names)
    export_meta_name = next(name for name in names if name.endswith("/metadata/export_metadata.json"))
    export_meta = zf.read(export_meta_name).decode("utf-8")
    assert '"deployment_mode": "hybrid"' in export_meta
    assert '"plane_separation"' in export_meta

    stored_project = db_session.get(PipelineProject, UUID(project_id))
    assert stored_project is not None
    assert isinstance(stored_project.metadata_json, dict)
    assert stored_project.metadata_json.get("deployment_mode") == "hybrid"
    stored_version = db_session.get(PipelineVersion, UUID(latest_version_id))
    assert stored_version is not None
    assert stored_version.state == "approved"

    copied_artifacts = db_session.scalars(
        select(PipelineArtifact).where(PipelineArtifact.pipeline_version_id == stored_version.id)
    ).all()
    assert len(copied_artifacts) >= 2

    approval_log = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action_type == "pipeline.version.approve")
        .order_by(AuditLog.created_at.desc())
    )
    assert approval_log is not None
