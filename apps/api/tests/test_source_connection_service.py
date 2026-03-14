from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    SourceColumn,
    SourceConnection,
    SourceProfile,
    SourceSchema,
    SourceSystem,
    SourceTable,
    TableRelationship,
    Tenant,
    User,
    Workspace,
)
from app.services.source_connections import SourceConnectionCreate, SourceConnectionService
from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    RelationshipMetadata,
    SchemaMetadata,
    TableMetadata,
)
from app.sources.registry import SourceConnectorRegistry


class DummySourceConnector(BaseSourceConnector):
    connector_type = "dummydb"

    def test_connection(self, *, config: dict) -> ConnectionTestResult:  # noqa: ARG002
        return ConnectionTestResult(status="ok", detail="connected")

    def list_schemas(self, *, config: dict) -> list[SchemaMetadata]:  # noqa: ARG002
        return [SchemaMetadata(name="PUBLIC")]

    def list_tables(self, *, config: dict, schema_name: str) -> list[TableMetadata]:  # noqa: ARG002
        assert schema_name == "PUBLIC"
        return [TableMetadata(schema_name="PUBLIC", table_name="ORDERS", row_count=123)]

    def list_columns(self, *, config: dict, schema_name: str, table_name: str) -> list[ColumnMetadata]:  # noqa: ARG002
        assert schema_name == "PUBLIC"
        assert table_name == "ORDERS"
        return [
            ColumnMetadata(
                schema_name="PUBLIC",
                table_name="ORDERS",
                column_name="ID",
                data_type="integer",
                is_nullable=False,
                ordinal_position=1,
            ),
            ColumnMetadata(
                schema_name="PUBLIC",
                table_name="ORDERS",
                column_name="CUSTOMER_ID",
                data_type="integer",
                is_nullable=False,
                ordinal_position=2,
            ),
        ]

    def fetch_sample_rows(self, *, config: dict, schema_name: str, table_name: str, limit: int = 20) -> list[dict]:  # noqa: ARG002
        return [{"id": 1, "customer_id": 100}]

    def profiling_summary(self, *, config: dict, schema_name: str, table_name: str) -> ProfileSummary:  # noqa: ARG002
        return ProfileSummary(
            schema_name="PUBLIC",
            table_name="ORDERS",
            summary={"row_count": 123, "null_ratio": {"CUSTOMER_ID": 0.0}},
        )

    def normalize_metadata(self, *, schemas, tables, columns, profiles=None, relationships=None):  # noqa: ANN001
        normalized = super().normalize_metadata(
            schemas=schemas,
            tables=tables,
            columns=columns,
            profiles=profiles,
            relationships=relationships,
        )
        normalized.schemas = [SchemaMetadata(name=s.name.lower(), metadata=s.metadata) for s in normalized.schemas]
        normalized.tables = [
            TableMetadata(
                schema_name=t.schema_name.lower(),
                table_name=t.table_name.lower(),
                row_count=t.row_count,
                metadata=t.metadata,
            )
            for t in normalized.tables
        ]
        normalized.columns = [
            ColumnMetadata(
                schema_name=c.schema_name.lower(),
                table_name=c.table_name.lower(),
                column_name=c.column_name.lower(),
                data_type=c.data_type,
                is_nullable=c.is_nullable,
                ordinal_position=c.ordinal_position,
                metadata=c.metadata,
            )
            for c in normalized.columns
        ]
        normalized.profiles = [
            ProfileSummary(
                schema_name=p.schema_name.lower(),
                table_name=p.table_name.lower(),
                summary=p.summary,
            )
            for p in normalized.profiles
        ]
        normalized.relationships = [
            RelationshipMetadata(
                from_schema_name="public",
                from_table_name="orders",
                from_column_name="customer_id",
                to_schema_name="public",
                to_table_name="orders",
                to_column_name="id",
                relationship_type="self_reference",
                confidence_score=0.2,
            )
        ]
        return normalized


def _create_context(db_session: Session) -> tuple[str, str, str]:
    tenant = Tenant(name="Source Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Source Workspace", slug="source-workspace")
    user = User(
        tenant_id=tenant.id,
        email="source-admin@example.com",
        full_name="Source Admin",
        password_hash="hash",
    )
    db_session.add_all([workspace, user])
    db_session.flush()
    db_session.commit()
    return str(tenant.id), str(workspace.id), str(user.id)


def test_source_connection_service_refreshes_and_normalizes_metadata(db_session: Session) -> None:
    tenant_id, workspace_id, user_id = _create_context(db_session)

    registry = SourceConnectorRegistry()
    registry.register(DummySourceConnector())
    service = SourceConnectionService(registry)

    system = service.upsert_source_system(
        db_session,
        key="dummydb",
        display_name="Dummy DB",
        capabilities={"profiling": True},
    )
    db_session.commit()
    assert system.key == "dummydb"

    connection = service.create_connection(
        db_session,
        SourceConnectionCreate(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            source_system_key="dummydb",
            name="warehouse-primary",
            created_by_user_id=user_id,
            connection_config={"host": "localhost"},
        ),
    )
    db_session.commit()
    assert connection.name == "warehouse-primary"

    test_result = service.test_connection(
        db_session,
        connection_id=str(connection.id),
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )
    db_session.commit()
    assert test_result.status == "ok"

    normalized = service.refresh_metadata(
        db_session,
        connection_id=str(connection.id),
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )
    db_session.commit()
    assert normalized.schemas[0].name == "public"
    assert normalized.tables[0].table_name == "orders"
    assert normalized.columns[0].column_name == "id"

    stored_connection = db_session.get(SourceConnection, connection.id)
    assert stored_connection is not None
    assert stored_connection.status == "connected"
    assert stored_connection.last_tested_at is not None

    assert db_session.scalar(select(SourceSystem).where(SourceSystem.id == system.id)) is not None
    assert db_session.scalar(select(SourceSchema)) is not None
    assert db_session.scalar(select(SourceTable)) is not None
    assert db_session.scalar(select(SourceColumn)) is not None
    assert db_session.scalar(select(SourceProfile)) is not None
    assert db_session.scalar(select(TableRelationship)) is not None
