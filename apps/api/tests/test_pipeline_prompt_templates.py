from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from uuid import UUID

from app.core.security import create_access_token, hash_password
from app.db.models import AuditLog, PipelineRequirementIntake, PromptExecution, Role, Tenant, User, UserWorkspaceRole, Workspace


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _bootstrap_user(db_session: Session) -> tuple[Tenant, Workspace, User, str]:
    tenant = Tenant(name="Pipeline Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Pipeline Workspace", slug="pipeline-workspace")
    user = User(
        tenant_id=tenant.id,
        email="pipeline@example.com",
        full_name="Pipeline User",
        password_hash=hash_password("password123"),
    )
    db_session.add_all([workspace, user])
    db_session.flush()

    admin_role = db_session.scalar(select(Role).where(Role.key == "admin"))
    assert admin_role is not None
    db_session.add(UserWorkspaceRole(user_id=user.id, workspace_id=workspace.id, role_id=admin_role.id))
    db_session.commit()

    token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        email=user.email,
    )
    return tenant, workspace, user, token


def test_create_versioned_prompt_template(client: TestClient, db_session: Session) -> None:
    _, _, _, token = _bootstrap_user(db_session)

    payload = {
        "name": "pipeline.requirement_intake",
        "template_kind": "pipeline_planning",
        "template_text": "Project: {project_name} Goal: {business_goal}",
        "variables_schema": {"project_name": "string", "business_goal": "string"},
        "changelog": "v1",
    }

    first = client.post(
        "/api/v1/pipeline-generator/prompt-templates",
        headers=_auth_headers(token),
        json=payload,
    )
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1

    second_payload = {**payload, "template_text": "Project: {project_name} Goal: {business_goal} Pattern: {design_pattern}", "changelog": "v2"}
    second = client.post(
        "/api/v1/pipeline-generator/prompt-templates",
        headers=_auth_headers(token),
        json=second_payload,
    )
    assert second.status_code == 200, second.text
    assert second.json()["version"] == 2

    listing = client.get(
        "/api/v1/pipeline-generator/prompt-templates?name=pipeline.requirement_intake",
        headers=_auth_headers(token),
    )
    assert listing.status_code == 200
    versions = [item["version"] for item in listing.json()]
    assert versions == [2, 1]


def test_requirement_intake_creates_auditable_prompt_metadata(client: TestClient, db_session: Session) -> None:
    _, workspace, _, token = _bootstrap_user(db_session)

    response = client.post(
        "/api/v1/pipeline-generator/requirement-intake",
        headers=_auth_headers(token),
        json={
            "project_name": "Revenue Pipeline",
            "business_goal": "Unify sales and billing sources to deliver trusted daily revenue marts.",
            "selected_source_connection_ids": [],
            "selected_tables": ["public.orders", "public.customers"],
            "target_platform": "snowflake",
            "design_pattern": "medallion",
            "compare_llm_model_ids": [],
            "metadata": {"ticket": "AIDPG-101"},
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["intake_id"]
    assert payload["prompt_execution_id"]
    assert payload["rendered_prompt"] is not None
    assert payload["rendered_prompt_metadata"]["template_name"] == "pipeline.requirement_intake"

    intake = db_session.get(PipelineRequirementIntake, UUID(payload["intake_id"]))
    assert intake is not None
    assert intake.workspace_id == workspace.id
    assert intake.project_name == "Revenue Pipeline"

    execution = db_session.get(PromptExecution, UUID(payload["prompt_execution_id"]))
    assert execution is not None
    assert execution.status == "rendered_only"
    assert execution.prompt_variables_json is not None
    assert execution.prompt_variables_json["project_name"] == "Revenue Pipeline"
    assert execution.rendered_prompt_metadata_json is not None
    assert execution.prompt_template_version == payload["prompt_template_version"]

    audit_log = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action_type == "pipeline.requirement_intake.submit")
        .order_by(AuditLog.created_at.desc())
    )
    assert audit_log is not None
