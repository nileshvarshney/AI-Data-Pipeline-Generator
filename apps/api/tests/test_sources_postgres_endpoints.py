from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, SourceConnection
from app.sources.base import ColumnMetadata, ConnectionTestResult, ProfileSummary, SchemaMetadata, TableMetadata
from app.sources.registry import source_connector_registry


class StubPostgresConnector:
    connector_type = "postgres"

    def test_connection(self, *, config):  # noqa: ANN001
        assert config.get("password") == "super-secret"
        return ConnectionTestResult(status="ok", detail="connected")

    def list_schemas(self, *, config):  # noqa: ANN001
        include = set(config.get("include_schemas", []))
        schemas = [SchemaMetadata(name="public"), SchemaMetadata(name="analytics")]
        if include:
            schemas = [item for item in schemas if item.name in include]
        return schemas

    def list_tables(self, *, config, schema_name):  # noqa: ANN001
        mapping = {
            "public": [TableMetadata(schema_name="public", table_name="orders"), TableMetadata(schema_name="public", table_name="customers")],
            "analytics": [TableMetadata(schema_name="analytics", table_name="events")],
        }
        items = mapping.get(schema_name, [])
        include_tables = set(config.get("include_tables", []))
        if include_tables:
            items = [item for item in items if f"{item.schema_name}.{item.table_name}" in include_tables]
        return items

    def list_columns(self, *, config, schema_name, table_name):  # noqa: ANN001
        if table_name == "orders":
            return [
                ColumnMetadata(schema_name=schema_name, table_name=table_name, column_name="id", data_type="integer", is_nullable=False, ordinal_position=1),
                ColumnMetadata(schema_name=schema_name, table_name=table_name, column_name="amount", data_type="numeric", is_nullable=True, ordinal_position=2),
            ]
        return [
            ColumnMetadata(schema_name=schema_name, table_name=table_name, column_name="id", data_type="integer", is_nullable=False, ordinal_position=1)
        ]

    def fetch_sample_rows(self, *, config, schema_name, table_name, limit=20):  # noqa: ANN001
        return [{"id": 1, "amount": 10.5}][:limit]

    def profiling_summary(self, *, config, schema_name, table_name):  # noqa: ANN001
        return ProfileSummary(
            schema_name=schema_name,
            table_name=table_name,
            summary={
                "row_count": 1,
                "null_percentages": {"amount": 0.0},
                "distinct_counts": {"id": 1},
                "sample_rows": [{"id": 1, "amount": 10.5}],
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
            "email": "pg-admin@example.com",
            "password": "password123",
            "tenant_name": "PG Tenant",
            "workspace_name": "PG Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "pg-admin@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def test_postgres_source_endpoints_workflow(client: TestClient, db_session: Session, monkeypatch) -> None:
    monkeypatch.setitem(source_connector_registry._connectors, "postgres", StubPostgresConnector())

    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/sources/postgres/connections",
        headers=headers,
        json={
            "name": "pg-source",
            "host": "localhost",
            "port": 5432,
            "database": "app_db",
            "username": "postgres",
            "secret_backend": "db_encrypted",
            "secret_name": "pg_source_secret",
            "password": "super-secret",
        },
    )
    assert created.status_code == 200
    connection_id = created.json()["id"]

    tested = client.post(f"/api/v1/sources/{connection_id}/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["status"] == "ok"

    introspected = client.post(
        f"/api/v1/sources/{connection_id}/introspect",
        headers=headers,
        json={"include_schemas": ["public"], "include_tables": ["public.orders"]},
    )
    assert introspected.status_code == 200
    assert introspected.json()["ingested_tables"] == 1

    schemas = client.get(f"/api/v1/sources/{connection_id}/schemas", headers=headers)
    assert schemas.status_code == 200
    assert schemas.json()["schemas"] == ["public"]

    tables = client.get(f"/api/v1/sources/{connection_id}/tables?schema_name=public", headers=headers)
    assert tables.status_code == 200
    assert tables.json()["tables"] == ["orders"]

    columns = client.get(
        f"/api/v1/sources/{connection_id}/columns?schema_name=public&table_name=orders",
        headers=headers,
    )
    assert columns.status_code == 200
    assert len(columns.json()["columns"]) == 2

    samples = client.get(
        f"/api/v1/sources/{connection_id}/sample-rows?schema_name=public&table_name=orders&limit=1",
        headers=headers,
    )
    assert samples.status_code == 200
    assert samples.json()["rows"] == [{"id": 1, "amount": 10.5}]

    profile = client.get(
        f"/api/v1/sources/{connection_id}/profile?schema_name=public&table_name=orders",
        headers=headers,
    )
    assert profile.status_code == 200
    assert profile.json()["profile"]["row_count"] == 1

    stored_by_query = db_session.scalar(select(SourceConnection).where(SourceConnection.name == "pg-source"))
    assert stored_by_query is not None
    assert stored_by_query.secret_reference_id is not None

    detail = client.get(f"/api/v1/sources/{connection_id}/detail", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["connection_config"]["host"] == "localhost"
    assert detail.json()["connection_config"].get("password") is None

    source_audit_actions = db_session.scalars(
        select(AuditLog.action_type).where(AuditLog.action_type.in_(["source.connection.create"]))
    ).all()
    assert "source.connection.create" in source_audit_actions
