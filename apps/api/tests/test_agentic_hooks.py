from fastapi.testclient import TestClient


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "agentic-admin@example.com",
            "password": "password123",
            "tenant_name": "Agentic Tenant",
            "workspace_name": "Agentic Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "agentic-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_agentic_extensions_endpoints(client: TestClient) -> None:
    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    capabilities = client.get("/api/v1/agentic/extensions", headers=headers)
    assert capabilities.status_code == 200
    providers = capabilities.json()["providers"]
    assert providers["schema_drift_detector"] == "NoOpSchemaDriftDetector"
    assert providers["root_cause_analyzer"] == "NoOpRootCauseAnalyzer"
    assert providers["repair_recommender"] == "NoOpRepairRecommender"
    assert providers["metadata_rag_engine"] == "NoOpMetadataRagEngine"

    drift = client.post(
        "/api/v1/agentic/schema-drift/detect",
        headers=headers,
        json={
            "baseline": {"tables": [{"schema": "public", "table": "orders"}]},
            "current": {"tables": [{"schema": "public", "table": "orders"}, {"schema": "public", "table": "customers"}]},
            "metadata": {"source": "test"},
        },
    )
    assert drift.status_code == 200
    assert drift.json()["status"] == "not_configured"

    rca = client.post(
        "/api/v1/agentic/root-cause/analyze",
        headers=headers,
        json={"incident_summary": "Daily job failed after schema change", "context": {"pipeline_id": "p1"}},
    )
    assert rca.status_code == 200
    assert rca.json()["status"] == "not_configured"

    repair = client.post(
        "/api/v1/agentic/repair/recommendations",
        headers=headers,
        json={"issue_summary": "Broken model dependency", "context": {"model": "fct_orders"}},
    )
    assert repair.status_code == 200
    assert repair.json()["status"] == "not_configured"

    rag = client.post(
        "/api/v1/agentic/metadata-rag/query",
        headers=headers,
        json={"query": "Which tables include customer_id?", "top_k": 3},
    )
    assert rag.status_code == 200
    assert rag.json()["status"] == "not_configured"


def test_schema_drift_endpoint_can_build_snapshot_from_connection(client: TestClient) -> None:
    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    upload = client.post(
        "/api/v1/sources/csv/upload",
        headers=headers,
        data={"connection_name": "agentic-orders"},
        files={"file": ("orders.csv", b"id,customer_id\n1,10\n2,11\n", "text/csv")},
    )
    assert upload.status_code == 200
    connection_id = upload.json()["source_connection_id"]

    drift = client.post(
        "/api/v1/agentic/schema-drift/detect",
        headers=headers,
        json={
            "baseline": {"source_connection_id": connection_id},
            "current": {"source_connection_id": connection_id},
        },
    )
    assert drift.status_code == 200
    assert drift.json()["status"] == "not_configured"
    assert drift.json()["metadata"]["baseline_table_count"] >= 1
