from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import SourceConnection


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "metadata-admin@example.com",
            "password": "password123",
            "tenant_name": "Metadata Tenant",
            "workspace_name": "Metadata Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "metadata-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_source_metadata_explorer_endpoints(client: TestClient, db_session: Session, tmp_path: Path) -> None:
    settings = get_settings()
    previous = settings.csv_upload_dir
    settings.csv_upload_dir = str(tmp_path / "uploads")

    try:
        token = _register_admin_and_login(client)
        headers = {"Authorization": f"Bearer {token}"}

        csv_data = (
            "id,customer_id,amount\n"
            "1,10,12.5\n"
            "2,11,\n"
        ).encode("utf-8")
        upload = client.post(
            "/api/v1/sources/csv/upload",
            headers=headers,
            data={"connection_name": "orders-meta"},
            files={"file": ("orders_meta.csv", csv_data, "text/csv")},
        )
        assert upload.status_code == 200
        connection_id = upload.json()["source_connection_id"]

        overview = client.get("/api/v1/sources/overview", headers=headers)
        assert overview.status_code == 200
        assert any(item["id"] == connection_id for item in overview.json())

        detail = client.get(f"/api/v1/sources/{connection_id}/detail", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["name"] == "orders-meta"

        schemas = client.get(f"/api/v1/sources/{connection_id}/schemas", headers=headers)
        assert schemas.status_code == 200
        assert "public" in schemas.json()["schemas"]

        schema_detail = client.get(f"/api/v1/sources/{connection_id}/schemas/public/detail", headers=headers)
        assert schema_detail.status_code == 200
        assert len(schema_detail.json()["tables"]) == 1
        table_name = schema_detail.json()["tables"][0]["name"]

        table_detail = client.get(
            f"/api/v1/sources/{connection_id}/tables/public/{table_name}/detail",
            headers=headers,
        )
        assert table_detail.status_code == 200
        assert len(table_detail.json()["columns"]) == 3

        sample_rows = client.get(
            f"/api/v1/sources/{connection_id}/tables/public/{table_name}/sample-rows?limit=1",
            headers=headers,
        )
        assert sample_rows.status_code == 200
        assert len(sample_rows.json()["rows"]) == 1

        profile = client.get(
            f"/api/v1/sources/{connection_id}/tables/public/{table_name}/profile",
            headers=headers,
        )
        assert profile.status_code == 200
        assert profile.json()["profile"]["row_count"] == 2

        relationships = client.get(
            f"/api/v1/sources/{connection_id}/tables/public/{table_name}/relationships",
            headers=headers,
        )
        assert relationships.status_code == 200
        assert relationships.json()["relationships"] == []

        stored = db_session.get(SourceConnection, UUID(connection_id))
        assert stored is not None
    finally:
        settings.csv_upload_dir = previous
