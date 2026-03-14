import io
import zipfile

from fastapi.testclient import TestClient

from app.llm.base import LLMResponse
from app.llm.registry import provider_registry


class StubEndToEndProvider:
    provider_name = "openai"

    def generate(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def chat(self, request, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError

    def structured_generate(self, request, *, config, json_schema):  # noqa: ANN001, ARG002
        return LLMResponse(
            output_text=(
                "{"
                f'"summary":"{request.model_name} plan for MVP flow",'
                '"assumptions":["daily refresh"],'
                '"source_tables":["public.orders"],'
                '"inferred_relationships":[],'
                '"target_modeling_approach":"staging + marts",'
                '"layer_design":[{"layer":"staging","description":"clean"},'
                '{"layer":"marts","description":"serve"}],'
                '"dependency_order":["stg_orders","fct_orders"],'
                '"candidate_fact_tables":["fct_orders"],'
                '"candidate_dimension_tables":["dim_customer"],'
                '"data_quality_rules":["orders.id unique"],'
                '"documentation_plan":["README","schema docs"]'
                "}"
            ),
            model_name=request.model_name,
            prompt_tokens=50,
            completion_tokens=80,
            raw_response={"demo": True},
        )

    def health_check(self, *, config):  # noqa: ANN001, ARG002
        raise NotImplementedError


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_mvp_happy_path_end_to_end(client: TestClient, monkeypatch) -> None:
    monkeypatch.setitem(provider_registry._providers, "openai", StubEndToEndProvider())

    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "mvp-admin@example.com",
            "password": "password123",
            "tenant_name": "MVP Tenant",
            "workspace_name": "MVP Workspace",
        },
    )
    assert register.status_code == 201
    token = register.json()["access_token"]

    created_workspace = client.post(
        "/api/v1/workspaces",
        headers=auth_headers(token),
        json={"name": "MVP Delivery", "slug": "mvp-delivery"},
    )
    assert created_workspace.status_code == 200
    workspace_id = created_workspace.json()["id"]

    switched = client.post(
        "/api/v1/auth/switch-workspace",
        headers=auth_headers(token),
        json={"workspace_id": workspace_id},
    )
    assert switched.status_code == 200
    active_token = switched.json()["access_token"]
    headers = auth_headers(active_token)

    provider = client.post(
        "/api/v1/admin/providers/openai/config",
        headers=headers,
        json={
            "provider_name": "openai",
            "enabled": True,
            "base_url": "https://api.openai.com/v1",
            "timeout_seconds": 30,
            "retry_count": 2,
            "metadata": {"demo": True},
            "secret_backend": "db_encrypted",
            "secret_name": "mvp_openai_key",
            "api_key": "sk-demo",
        },
    )
    assert provider.status_code == 200, provider.text
    provider_id = provider.json()["id"]

    model_one = client.put(
        f"/api/v1/model-governance/providers/{provider_id}/models",
        headers=headers,
        json={
            "model_name": "gpt-4o-mini",
            "capability_tags": ["fast", "planning"],
            "context_window": 128000,
            "max_output_tokens": 4096,
            "enterprise_approved_flag": True,
            "enabled": True,
        },
    )
    assert model_one.status_code == 200, model_one.text
    model_one_id = model_one.json()["llm_model_id"]

    model_two = client.put(
        f"/api/v1/model-governance/providers/{provider_id}/models",
        headers=headers,
        json={
            "model_name": "gpt-4.1-mini",
            "capability_tags": ["reasoning", "planning"],
            "context_window": 128000,
            "max_output_tokens": 4096,
            "enterprise_approved_flag": True,
            "enabled": True,
        },
    )
    assert model_two.status_code == 200, model_two.text
    model_two_id = model_two.json()["llm_model_id"]

    allowed = client.put(
        "/api/v1/model-governance/workspace-settings/allowed-models",
        headers=headers,
        json={"llm_model_ids": [model_one_id, model_two_id]},
    )
    assert allowed.status_code == 200

    default_model = client.put(
        "/api/v1/model-governance/workspace-settings/default-model",
        headers=headers,
        json={"llm_model_id": model_one_id},
    )
    assert default_model.status_code == 200

    upload = client.post(
        "/api/v1/sources/csv/upload",
        headers=headers,
        data={"connection_name": "orders_csv"},
        files={"file": ("orders.csv", b"id,customer_id,amount\n1,10,99.0\n2,11,20.5\n", "text/csv")},
    )
    assert upload.status_code == 200
    connection_id = upload.json()["source_connection_id"]

    schema = client.get(f"/api/v1/sources/{connection_id}/schema", headers=headers)
    assert schema.status_code == 200
    assert schema.json()["table_name"] == "orders"

    intake = client.post(
        "/api/v1/pipeline-generator/requirement-intake",
        headers=headers,
        json={
            "project_name": "MVP Sales Project",
            "business_goal": "Generate a reliable sales reporting mart for leadership.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders"],
            "target_platform": "postgresql_dbt",
            "design_pattern": "staging_mart",
            "selected_provider_config_id": provider_id,
            "selected_llm_model_id": model_one_id,
            "compare_llm_model_ids": [model_one_id, model_two_id],
        },
    )
    assert intake.status_code == 200, intake.text

    plan = client.post(
        "/api/v1/pipeline-generator/plans",
        headers=headers,
        json={
            "requirement_text": "Create a robust sales mart with quality checks.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders"],
            "provider_config_id": provider_id,
            "model_name": "gpt-4o-mini",
        },
    )
    assert plan.status_code == 200, plan.text
    plan_id = plan.json()["id"]

    compare = client.post(
        "/api/v1/pipeline-generator/compare-runs",
        headers=headers,
        json={
            "requirement_text": "Create a robust sales mart with quality checks.",
            "selected_source_connection_ids": [connection_id],
            "selected_tables": ["public.orders"],
            "llm_model_ids": [model_one_id, model_two_id],
        },
    )
    assert compare.status_code == 200, compare.text
    compare_payload = compare.json()
    assert len(compare_payload["results"]) == 2
    final_plan_id = next(item["pipeline_plan_id"] for item in compare_payload["results"] if item["pipeline_plan_id"])

    select_final = client.put(
        f"/api/v1/pipeline-generator/compare-runs/{compare_payload['session_id']}/final-plan",
        headers=headers,
        json={"pipeline_plan_id": final_plan_id},
    )
    assert select_final.status_code == 200

    artifacts = client.post(
        f"/api/v1/pipeline-generator/plans/{plan_id}/artifacts/generate",
        headers=headers,
        json={"target_format": "generic_sql_dbt", "storage_backend": "local_fs"},
    )
    assert artifacts.status_code == 200, artifacts.text
    bundle_id = artifacts.json()["bundle_id"]

    project = client.post(
        "/api/v1/pipeline-generator/projects",
        headers=headers,
        json={
            "name": "MVP Sales Delivery",
            "slug": "mvp-sales-delivery",
            "description": "MVP path integration project",
            "pipeline_plan_id": plan_id,
            "pipeline_artifact_bundle_id": bundle_id,
            "state": "generated",
            "change_notes": "Initial generated version",
        },
    )
    assert project.status_code == 200, project.text
    project_payload = project.json()
    project_id = project_payload["project"]["id"]
    version_id = project_payload["latest_version"]["id"]

    approve = client.post(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/approve",
        headers=headers,
        json={"approval_notes": "Approved in MVP integration test"},
    )
    assert approve.status_code == 200
    assert approve.json()["state"] == "approved"

    export = client.get(
        f"/api/v1/pipeline-generator/projects/{project_id}/versions/{version_id}/export",
        headers=headers,
    )
    assert export.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(export.content))
    names = set(archive.namelist())
    assert any(name.endswith("/README.md") for name in names)
    assert any(name.endswith("/metadata/export_metadata.json") for name in names)
