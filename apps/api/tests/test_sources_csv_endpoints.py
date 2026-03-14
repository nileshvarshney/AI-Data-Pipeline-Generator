from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AuditLog, SourceConnection, SourceProfile, SourceTable


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "csv-admin@example.com",
            "password": "password123",
            "tenant_name": "CSV Tenant",
            "workspace_name": "CSV Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "csv-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_csv_upload_and_inspection_endpoints(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    settings = get_settings()
    original_upload_dir = settings.csv_upload_dir
    settings.csv_upload_dir = str(tmp_path / "uploads")

    try:
        token = _register_admin_and_login(client)
        headers = {"Authorization": f"Bearer {token}"}

        payload = (
            "id,name,amount\n"
            "1,Alice,10.5\n"
            "2,Bob,\n"
            "3,Charlie,20.0\n"
        ).encode("utf-8")

        upload = client.post(
            "/api/v1/sources/csv/upload",
            headers=headers,
            data={"connection_name": "orders-upload"},
            files={"file": ("orders.csv", payload, "text/csv")},
        )
        assert upload.status_code == 200
        body = upload.json()
        connection_id = body["source_connection_id"]
        assert body["table_name"] == "orders"
        assert body["row_count"] == 3
        assert any(column["name"] == "amount" for column in body["columns"])

        schema = client.get(f"/api/v1/sources/{connection_id}/schema", headers=headers)
        assert schema.status_code == 200
        schema_body = schema.json()
        assert schema_body["schema_name"] == "public"
        assert schema_body["table_name"] == "orders"
        assert len(schema_body["columns"]) == 3

        samples = client.get(f"/api/v1/sources/{connection_id}/sample-rows?limit=2", headers=headers)
        assert samples.status_code == 200
        assert len(samples.json()["rows"]) == 2

        profile = client.get(f"/api/v1/sources/{connection_id}/profile", headers=headers)
        assert profile.status_code == 200
        assert profile.json()["profile"]["row_count"] == 3
        assert "null_percentages" in profile.json()["profile"]
        assert "distinct_counts" in profile.json()["profile"]

        connection = db_session.get(SourceConnection, UUID(connection_id))
        assert connection is not None
        assert connection.connection_config_json["file_name"] == "orders.csv"
        assert connection.connection_config_json["file_size_bytes"] > 0
        assert connection.connection_config_json["sha256"]

        assert db_session.scalar(select(SourceTable).where(SourceTable.source_connection_id == connection.id)) is not None
        assert db_session.scalar(select(SourceProfile).where(SourceProfile.source_connection_id == connection.id)) is not None
        assert (
            db_session.scalar(
                select(AuditLog).where(
                    AuditLog.action_type == "source.csv.upload",
                    AuditLog.target_id == connection_id,
                )
            )
            is not None
        )
    finally:
        settings.csv_upload_dir = original_upload_dir
