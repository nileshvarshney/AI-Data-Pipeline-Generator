from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import (
    SourceColumn,
    SourceConnection,
    SourceProfile,
    SourceSchema,
    SourceSystem,
    SourceTable,
    TableRelationship,
)
from app.secrets import secret_manager
from app.sources.base import ConnectionTestResult, NormalizedSourceMetadata
from app.sources.registry import SourceConnectorRegistry, source_connector_registry


@dataclass(slots=True)
class SourceConnectionCreate:
    tenant_id: str
    workspace_id: str
    source_system_key: str
    name: str
    created_by_user_id: str | None = None
    description: str | None = None
    connection_config: dict[str, Any] = field(default_factory=dict)
    secret_reference_id: str | None = None


@dataclass(slots=True)
class SourceConnectionUpdate:
    description: str | None = None
    status: str | None = None
    connection_config: dict[str, Any] | None = None
    secret_reference_id: str | None = None


class SourceConnectionService:
    def __init__(self, registry: SourceConnectorRegistry) -> None:
        self.registry = registry

    def upsert_source_system(
        self,
        db: Session,
        *,
        key: str,
        display_name: str,
        description: str | None = None,
        is_enabled: bool = True,
        capabilities: dict[str, Any] | None = None,
    ) -> SourceSystem:
        normalized_key = key.strip().lower()
        system = db.scalar(select(SourceSystem).where(SourceSystem.key == normalized_key))
        if system is None:
            system = SourceSystem(
                key=normalized_key,
                display_name=display_name,
                description=description,
                is_enabled=is_enabled,
                capabilities_json=capabilities or {},
            )
            db.add(system)
        else:
            system.display_name = display_name
            system.description = description
            system.is_enabled = is_enabled
            system.capabilities_json = capabilities or {}
        db.flush()
        return system

    def list_connections(self, db: Session, *, tenant_id: str, workspace_id: str) -> list[SourceConnection]:
        return db.scalars(
            select(SourceConnection).where(
                SourceConnection.tenant_id == UUID(tenant_id),
                SourceConnection.workspace_id == UUID(workspace_id),
            )
        ).all()

    def create_connection(self, db: Session, payload: SourceConnectionCreate) -> SourceConnection:
        system = db.scalar(select(SourceSystem).where(SourceSystem.key == payload.source_system_key.strip().lower()))
        if system is None:
            raise ValueError("source_system_not_found")

        entity = SourceConnection(
            tenant_id=UUID(payload.tenant_id),
            workspace_id=UUID(payload.workspace_id),
            source_system_id=system.id,
            created_by_user_id=UUID(payload.created_by_user_id) if payload.created_by_user_id else None,
            secret_reference_id=UUID(payload.secret_reference_id) if payload.secret_reference_id else None,
            name=payload.name,
            description=payload.description,
            status="pending",
            connection_config_json=payload.connection_config,
        )
        db.add(entity)
        db.flush()
        return entity

    def update_connection(
        self,
        db: Session,
        *,
        connection_id: str,
        tenant_id: str,
        workspace_id: str,
        payload: SourceConnectionUpdate,
    ) -> SourceConnection:
        entity = self.get_connection(
            db,
            connection_id=connection_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        if entity is None:
            raise ValueError("source_connection_not_found")

        if payload.description is not None:
            entity.description = payload.description
        if payload.status is not None:
            entity.status = payload.status
        if payload.connection_config is not None:
            entity.connection_config_json = payload.connection_config
        if payload.secret_reference_id is not None:
            entity.secret_reference_id = UUID(payload.secret_reference_id)
        db.flush()
        return entity

    def get_connection(
        self,
        db: Session,
        *,
        connection_id: str,
        tenant_id: str,
        workspace_id: str,
    ) -> SourceConnection | None:
        return db.scalar(
            select(SourceConnection).where(
                SourceConnection.id == UUID(connection_id),
                SourceConnection.tenant_id == UUID(tenant_id),
                SourceConnection.workspace_id == UUID(workspace_id),
            )
        )

    def test_connection(
        self,
        db: Session,
        *,
        connection_id: str,
        tenant_id: str,
        workspace_id: str,
    ) -> ConnectionTestResult:
        connection = self.get_connection(
            db,
            connection_id=connection_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        if connection is None:
            raise ValueError("source_connection_not_found")

        connector = self.get_connector(db, connection)
        result = connector.test_connection(config=self.runtime_config(db, connection))
        connection.status = "connected" if result.status == "ok" else "error"
        connection.last_tested_at = datetime.now(UTC).isoformat()
        db.flush()
        return result

    def refresh_metadata(
        self,
        db: Session,
        *,
        connection_id: str,
        tenant_id: str,
        workspace_id: str,
        include_schemas: list[str] | None = None,
        include_tables: list[str] | None = None,
    ) -> NormalizedSourceMetadata:
        connection = self.get_connection(
            db,
            connection_id=connection_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        if connection is None:
            raise ValueError("source_connection_not_found")

        connector = self.get_connector(db, connection)

        config = self.runtime_config(db, connection)
        if include_schemas:
            config["include_schemas"] = include_schemas
        if include_tables:
            config["include_tables"] = include_tables
        schemas = connector.list_schemas(config=config)
        tables = []
        columns = []
        profiles = []
        for schema in schemas:
            schema_tables = connector.list_tables(config=config, schema_name=schema.name)
            tables.extend(schema_tables)
            for table in schema_tables:
                columns.extend(
                    connector.list_columns(config=config, schema_name=schema.name, table_name=table.table_name)
                )
                profiles.append(
                    connector.profiling_summary(
                        config=config,
                        schema_name=schema.name,
                        table_name=table.table_name,
                    )
                )

        normalized = connector.normalize_metadata(
            schemas=schemas,
            tables=tables,
            columns=columns,
            profiles=profiles,
            relationships=[],
        )
        self._persist_normalized_metadata(db, connection=connection, normalized=normalized)
        db.flush()
        return normalized

    def get_connector(self, db: Session, connection: SourceConnection):
        system = db.get(SourceSystem, connection.source_system_id)
        if system is None:
            raise ValueError("source_system_not_found")
        connector = self.registry.get(system.key)
        if connector is None:
            raise ValueError("source_connector_not_registered")
        return connector

    def runtime_config(self, db: Session, connection: SourceConnection) -> dict[str, Any]:
        secret_value = None
        if connection.secret_reference_id is not None:
            secret_value = secret_manager.resolve_secret(db, connection.secret_reference_id)
        return {
            **(connection.connection_config_json or {}),
            "secret_value": secret_value,
            "password": secret_value,
        }

    @staticmethod
    def _persist_normalized_metadata(
        db: Session,
        *,
        connection: SourceConnection,
        normalized: NormalizedSourceMetadata,
    ) -> None:
        db.execute(delete(TableRelationship).where(TableRelationship.source_connection_id == connection.id))
        db.execute(delete(SourceProfile).where(SourceProfile.source_connection_id == connection.id))
        db.execute(delete(SourceColumn).where(SourceColumn.source_connection_id == connection.id))
        db.execute(delete(SourceTable).where(SourceTable.source_connection_id == connection.id))
        db.execute(delete(SourceSchema).where(SourceSchema.source_connection_id == connection.id))

        schema_id_by_name: dict[str, UUID] = {}
        for schema in normalized.schemas:
            entity = SourceSchema(
                source_connection_id=connection.id,
                name=schema.name,
                normalized_name=schema.name.lower(),
                metadata_json=schema.metadata,
            )
            db.add(entity)
            db.flush()
            schema_id_by_name[schema.name] = entity.id

        table_id_by_path: dict[tuple[str, str], UUID] = {}
        for table in normalized.tables:
            schema_id = schema_id_by_name.get(table.schema_name)
            if schema_id is None:
                continue
            entity = SourceTable(
                source_connection_id=connection.id,
                source_schema_id=schema_id,
                name=table.table_name,
                normalized_name=table.table_name.lower(),
                row_count=table.row_count,
                metadata_json=table.metadata,
            )
            db.add(entity)
            db.flush()
            table_id_by_path[(table.schema_name, table.table_name)] = entity.id

        for column in normalized.columns:
            table_id = table_id_by_path.get((column.schema_name, column.table_name))
            if table_id is None:
                continue
            entity = SourceColumn(
                source_connection_id=connection.id,
                source_table_id=table_id,
                name=column.column_name,
                normalized_name=column.column_name.lower(),
                data_type=column.data_type,
                is_nullable=column.is_nullable,
                ordinal_position=column.ordinal_position,
                metadata_json=column.metadata,
            )
            db.add(entity)

        for profile in normalized.profiles:
            table_id = table_id_by_path.get((profile.schema_name, profile.table_name))
            if table_id is None:
                continue
            db.add(
                SourceProfile(
                    source_connection_id=connection.id,
                    source_table_id=table_id,
                    profile_json=profile.summary,
                )
            )

        for relationship in normalized.relationships:
            from_table_id = table_id_by_path.get((relationship.from_schema_name, relationship.from_table_name))
            to_table_id = table_id_by_path.get((relationship.to_schema_name, relationship.to_table_name))
            if from_table_id is None or to_table_id is None:
                continue
            db.add(
                TableRelationship(
                    source_connection_id=connection.id,
                    from_source_table_id=from_table_id,
                    to_source_table_id=to_table_id,
                    from_column_name=relationship.from_column_name,
                    to_column_name=relationship.to_column_name,
                    relationship_type=relationship.relationship_type,
                    confidence_score=relationship.confidence_score,
                    metadata_json=relationship.metadata,
                    notes=relationship.notes,
                )
            )


source_connection_service = SourceConnectionService(source_connector_registry)
