from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    SourceColumn,
    SourceConnection,
    SourceProfile,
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
            "email": "schema-intel@example.com",
            "password": "password123",
            "tenant_name": "Schema Intelligence Tenant",
            "workspace_name": "Schema Workspace",
        },
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "schema-intel@example.com", "password": "password123"},
    )
    return login.json()["access_token"]


def _seed_connection_with_tables(db_session: Session) -> tuple[SourceConnection, str, str]:
    user = db_session.scalar(select(User).where(User.email == "schema-intel@example.com"))
    assert user is not None
    workspace = db_session.scalar(select(Workspace).where(Workspace.tenant_id == user.tenant_id))
    assert workspace is not None

    system = SourceSystem(
        key="postgres",
        display_name="PostgreSQL",
        description="postgres test",
        is_enabled=True,
        capabilities_json={"introspection": True},
    )
    db_session.add(system)
    db_session.flush()

    connection = SourceConnection(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        source_system_id=system.id,
        created_by_user_id=user.id,
        name="analytics-db",
        status="connected",
        connection_config_json={"host": "localhost"},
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

    customers = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="customers",
        normalized_name="customers",
        row_count=3,
        metadata_json={},
    )
    orders = SourceTable(
        source_connection_id=connection.id,
        source_schema_id=schema.id,
        name="orders",
        normalized_name="orders",
        row_count=3,
        metadata_json={},
    )
    db_session.add_all([customers, orders])
    db_session.flush()

    db_session.add_all(
        [
            SourceColumn(
                source_connection_id=connection.id,
                source_table_id=customers.id,
                name="id",
                normalized_name="id",
                data_type="integer",
                is_nullable=False,
                ordinal_position=1,
                metadata_json={},
            ),
            SourceColumn(
                source_connection_id=connection.id,
                source_table_id=customers.id,
                name="name",
                normalized_name="name",
                data_type="string",
                is_nullable=False,
                ordinal_position=2,
                metadata_json={},
            ),
            SourceColumn(
                source_connection_id=connection.id,
                source_table_id=orders.id,
                name="id",
                normalized_name="id",
                data_type="integer",
                is_nullable=False,
                ordinal_position=1,
                metadata_json={},
            ),
            SourceColumn(
                source_connection_id=connection.id,
                source_table_id=orders.id,
                name="customer_id",
                normalized_name="customer_id",
                data_type="integer",
                is_nullable=False,
                ordinal_position=2,
                metadata_json={},
            ),
        ]
    )

    db_session.add_all(
        [
            SourceProfile(
                source_connection_id=connection.id,
                source_table_id=customers.id,
                profile_json={
                    "row_count": 3,
                    "null_percentages": {"id": 0.0, "name": 0.0},
                    "distinct_counts": {"id": 3, "name": 3},
                    "sample_rows": [
                        {"id": 1, "name": "Alice"},
                        {"id": 2, "name": "Bob"},
                        {"id": 3, "name": "Chloe"},
                    ],
                },
            ),
            SourceProfile(
                source_connection_id=connection.id,
                source_table_id=orders.id,
                profile_json={
                    "row_count": 3,
                    "null_percentages": {"id": 0.0, "customer_id": 0.0},
                    "distinct_counts": {"id": 3, "customer_id": 2},
                    "sample_rows": [
                        {"id": 10, "customer_id": 1},
                        {"id": 11, "customer_id": 2},
                        {"id": 12, "customer_id": 1},
                    ],
                },
            ),
        ]
    )

    db_session.commit()
    return connection, "public", "orders"


def test_schema_intelligence_infers_relationships_and_candidates(client: TestClient, db_session: Session) -> None:
    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    connection, schema_name, table_name = _seed_connection_with_tables(db_session)

    infer = client.post(f"/api/v1/sources/{connection.id}/relationships/infer", headers=headers)
    assert infer.status_code == 200, infer.text
    payload = infer.json()
    assert payload["candidate_primary_keys"] >= 2
    assert payload["candidate_foreign_keys"] >= 1
    assert payload["relationships_created"] >= 1

    table_detail = client.get(
        f"/api/v1/sources/{connection.id}/tables/{schema_name}/{table_name}/detail",
        headers=headers,
    )
    assert table_detail.status_code == 200

    customer_detail = client.get(
        f"/api/v1/sources/{connection.id}/tables/{schema_name}/customers/detail",
        headers=headers,
    )
    assert customer_detail.status_code == 200
    assert any(item["column"] == "id" for item in customer_detail.json()["candidate_primary_keys"])

    relationships = client.get(
        f"/api/v1/sources/{connection.id}/tables/{schema_name}/{table_name}/relationships",
        headers=headers,
    )
    assert relationships.status_code == 200
    rows = relationships.json()["relationships"]
    assert len(rows) >= 1
    assert rows[0]["review_status"] == "pending"
    assert rows[0]["rationale"]


def test_relationship_review_accept_reject(client: TestClient, db_session: Session) -> None:
    token = _register_admin_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    connection, schema_name, table_name = _seed_connection_with_tables(db_session)

    infer = client.post(f"/api/v1/sources/{connection.id}/relationships/infer", headers=headers)
    assert infer.status_code == 200

    relationships = client.get(
        f"/api/v1/sources/{connection.id}/tables/{schema_name}/{table_name}/relationships",
        headers=headers,
    )
    assert relationships.status_code == 200
    relationship_id = relationships.json()["relationships"][0]["id"]

    updated = client.put(
        f"/api/v1/sources/{connection.id}/relationships/{relationship_id}",
        headers=headers,
        json={"review_status": "accepted", "notes": "validated with domain team"},
    )
    assert updated.status_code == 200, updated.text
    changed = next(item for item in updated.json()["relationships"] if item["id"] == relationship_id)
    assert changed["review_status"] == "accepted"
    assert changed["notes"] == "validated with domain team"

    stored = db_session.get(SourceConnection, UUID(str(connection.id)))
    assert stored is not None
