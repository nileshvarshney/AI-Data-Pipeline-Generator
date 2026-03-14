from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceConnection, SourceTable
from app.sources.base import ColumnMetadata, ConnectionTestResult, ProfileSummary, SchemaMetadata, TableMetadata
from app.sources.registry import source_connector_registry


class StubGoogleSheetsConnector:
    connector_type = "google_sheets"

    def test_connection(self, *, config):  # noqa: ANN001
        assert config.get("secret_value")
        return ConnectionTestResult(status="ok", detail="connected:Budget")

    def fetch_spreadsheet_metadata(self, *, config):  # noqa: ANN001
        spreadsheet_id = config.get("spreadsheet_id") or "sheet-1"
        return {
            "properties": {"title": "Budget"},
            "spreadsheetId": spreadsheet_id,
            "sheets": [{"properties": {"title": "Transactions"}}, {"properties": {"title": "Summary"}}],
        }

    def list_schemas(self, *, config):  # noqa: ANN001
        return [SchemaMetadata(name="public")]

    def list_tables(self, *, config, schema_name):  # noqa: ANN001
        include = set(config.get("include_tables", []))
        tables = [
            TableMetadata(schema_name="public", table_name="Transactions"),
            TableMetadata(schema_name="public", table_name="Summary"),
        ]
        if include:
            tables = [item for item in tables if f"public.{item.table_name}" in include]
        return tables

    def list_columns(self, *, config, schema_name, table_name):  # noqa: ANN001
        if table_name == "Transactions":
            return [
                ColumnMetadata(schema_name="public", table_name=table_name, column_name="Date", data_type="string", is_nullable=False, ordinal_position=1),
                ColumnMetadata(schema_name="public", table_name=table_name, column_name="Amount", data_type="float", is_nullable=True, ordinal_position=2),
            ]
        return [
            ColumnMetadata(schema_name="public", table_name=table_name, column_name="Metric", data_type="string", is_nullable=False, ordinal_position=1)
        ]

    def fetch_sample_rows(self, *, config, schema_name, table_name, limit=20):  # noqa: ANN001
        return [{"Date": "2026-01-01", "Amount": "10.5"}][:limit]

    def profiling_summary(self, *, config, schema_name, table_name):  # noqa: ANN001
        return ProfileSummary(
            schema_name=schema_name,
            table_name=table_name,
            summary={
                "row_count": 1,
                "null_percentages": {"Amount": 0.0},
                "distinct_counts": {"Date": 1},
                "sample_rows": [{"Date": "2026-01-01", "Amount": "10.5"}],
            },
        )

    def normalize_metadata(self, *, schemas, tables, columns, profiles=None, relationships=None):  # noqa: ANN001
        from app.sources.base import NormalizedSourceMetadata

        return NormalizedSourceMetadata(
            schemas=schemas,
            tables=tables,
            columns=columns,
            profiles=profiles or [],
            relationships=relationships or [],
        )


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "sheets-admin@example.com",
            "password": "password123",
            "tenant_name": "Sheets Tenant",
            "workspace_name": "Sheets Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "sheets-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_google_sheets_endpoints_flow(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(source_connector_registry._connectors, "google_sheets", StubGoogleSheetsConnector())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/sources/google-sheets/connections",
        headers=headers,
        json={
            "name": "budget-sheet",
            "spreadsheet_id": "sheet-1",
            "secret_backend": "db_encrypted",
            "secret_name": "gsheets_sa_secret",
            "service_account_json": "{\"type\":\"service_account\"}",
        },
    )
    assert created.status_code == 200
    connection_id = created.json()["id"]

    tested = client.post(f"/api/v1/sources/{connection_id}/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["status"] == "ok"

    metadata = client.get(f"/api/v1/sources/{connection_id}/google-sheets/metadata", headers=headers)
    assert metadata.status_code == 200
    assert metadata.json()["spreadsheet_title"] == "Budget"
    assert "Transactions" in metadata.json()["tabs"]

    selected = client.post(
        f"/api/v1/sources/{connection_id}/google-sheets/select-tab",
        headers=headers,
        json={"tab_name": "Transactions"},
    )
    assert selected.status_code == 200
    assert selected.json()["ingested_tables"] == 1

    columns = client.get(
        f"/api/v1/sources/{connection_id}/columns?schema_name=public&table_name=Transactions",
        headers=headers,
    )
    assert columns.status_code == 200
    assert len(columns.json()["columns"]) == 2

    samples = client.get(
        f"/api/v1/sources/{connection_id}/sample-rows?schema_name=public&table_name=Transactions&limit=1",
        headers=headers,
    )
    assert samples.status_code == 200
    assert samples.json()["rows"] == [{"Date": "2026-01-01", "Amount": "10.5"}]

    profile = client.get(
        f"/api/v1/sources/{connection_id}/profile?schema_name=public&table_name=Transactions",
        headers=headers,
    )
    assert profile.status_code == 200
    assert profile.json()["profile"]["row_count"] == 1

    stored = db_session.scalar(select(SourceConnection).where(SourceConnection.name == "budget-sheet"))
    assert stored is not None
    table = db_session.scalar(
        select(SourceTable).where(SourceTable.source_connection_id == stored.id, SourceTable.name == "Transactions")
    )
    assert table is not None
