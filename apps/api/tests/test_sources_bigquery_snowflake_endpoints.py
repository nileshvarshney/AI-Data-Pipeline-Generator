from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceConnection
from app.sources.base import ColumnMetadata, ConnectionTestResult, ProfileSummary, SchemaMetadata, TableMetadata
from app.sources.registry import source_connector_registry


class StubBigQueryConnector:
    connector_type = "bigquery"

    def test_connection(self, *, config):  # noqa: ANN001
        return ConnectionTestResult(status="ok", detail="connected")

    def list_schemas(self, *, config):  # noqa: ANN001
        include = set(config.get("include_schemas", []))
        items = [SchemaMetadata(name="analytics")]
        if include:
            items = [item for item in items if item.name in include]
        return items

    def list_tables(self, *, config, schema_name):  # noqa: ANN001
        include = set(config.get("include_tables", []))
        items = [TableMetadata(schema_name="analytics", table_name="events")]
        if include:
            items = [item for item in items if f"{item.schema_name}.{item.table_name}" in include]
        return items

    def list_columns(self, *, config, schema_name, table_name):  # noqa: ANN001
        return [ColumnMetadata(schema_name=schema_name, table_name=table_name, column_name="id", data_type="integer", is_nullable=False, ordinal_position=1)]

    def fetch_sample_rows(self, *, config, schema_name, table_name, limit=20):  # noqa: ANN001
        return [{"id": 1}]

    def profiling_summary(self, *, config, schema_name, table_name):  # noqa: ANN001
        return ProfileSummary(schema_name=schema_name, table_name=table_name, summary={"row_count": 1, "sample_rows": [{"id": 1}], "partial": True})

    def normalize_metadata(self, *, schemas, tables, columns, profiles=None, relationships=None):  # noqa: ANN001
        from app.sources.base import NormalizedSourceMetadata

        return NormalizedSourceMetadata(schemas=schemas, tables=tables, columns=columns, profiles=profiles or [], relationships=relationships or [])


class StubSnowflakeConnector(StubBigQueryConnector):
    connector_type = "snowflake"


def _register_admin_and_login(client: TestClient) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "warehouse-admin@example.com",
            "password": "password123",
            "tenant_name": "Warehouse Tenant",
            "workspace_name": "Warehouse Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "warehouse-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_bigquery_and_snowflake_connection_endpoints(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(source_connector_registry._connectors, "bigquery", StubBigQueryConnector())
    monkeypatch.setitem(source_connector_registry._connectors, "snowflake", StubSnowflakeConnector())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    bigquery = client.post(
        "/api/v1/sources/bigquery/connections",
        headers=headers,
        json={
            "name": "bq-source",
            "project_id": "analytics-proj",
            "location": "US",
            "secret_backend": "db_encrypted",
            "secret_name": "bq_secret",
            "service_account_json": "{\"type\":\"service_account\"}",
        },
    )
    assert bigquery.status_code == 200
    bq_id = bigquery.json()["id"]
    assert bigquery.json()["source_system_key"] == "bigquery"

    bq_test = client.post(f"/api/v1/sources/{bq_id}/test", headers=headers)
    assert bq_test.status_code == 200
    assert bq_test.json()["status"] == "ok"

    bq_introspect = client.post(
        f"/api/v1/sources/{bq_id}/introspect",
        headers=headers,
        json={"include_schemas": ["analytics"], "include_tables": ["analytics.events"]},
    )
    assert bq_introspect.status_code == 200
    assert bq_introspect.json()["ingested_tables"] == 1

    snowflake = client.post(
        "/api/v1/sources/snowflake/connections",
        headers=headers,
        json={
            "name": "snow-source",
            "account": "xy12345.us-east-1",
            "username": "admin",
            "warehouse": "COMPUTE_WH",
            "database": "APP_DB",
            "default_schema": "PUBLIC",
            "secret_backend": "db_encrypted",
            "secret_name": "snow_secret",
            "password": "secret",
        },
    )
    assert snowflake.status_code == 200
    snow_id = snowflake.json()["id"]
    assert snowflake.json()["source_system_key"] == "snowflake"

    snow_test = client.post(f"/api/v1/sources/{snow_id}/test", headers=headers)
    assert snow_test.status_code == 200
    assert snow_test.json()["status"] == "ok"

    snow_introspect = client.post(
        f"/api/v1/sources/{snow_id}/introspect",
        headers=headers,
        json={"include_schemas": ["analytics"], "include_tables": ["analytics.events"]},
    )
    assert snow_introspect.status_code == 200
    assert snow_introspect.json()["ingested_tables"] == 1

    rows = db_session.scalars(select(SourceConnection).where(SourceConnection.name.in_(["bq-source", "snow-source"]))).all()
    assert len(rows) == 2
