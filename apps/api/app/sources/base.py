from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ConnectionTestResult:
    status: str
    detail: str | None = None
    latency_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SchemaMetadata:
    name: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TableMetadata:
    schema_name: str
    table_name: str
    row_count: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ColumnMetadata:
    schema_name: str
    table_name: str
    column_name: str
    data_type: str | None = None
    is_nullable: bool = True
    ordinal_position: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProfileSummary:
    schema_name: str
    table_name: str
    summary: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RelationshipMetadata:
    from_schema_name: str
    from_table_name: str
    from_column_name: str
    to_schema_name: str
    to_table_name: str
    to_column_name: str
    relationship_type: str = "unknown"
    confidence_score: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    notes: str | None = None


@dataclass(slots=True)
class NormalizedSourceMetadata:
    schemas: list[SchemaMetadata] = field(default_factory=list)
    tables: list[TableMetadata] = field(default_factory=list)
    columns: list[ColumnMetadata] = field(default_factory=list)
    profiles: list[ProfileSummary] = field(default_factory=list)
    relationships: list[RelationshipMetadata] = field(default_factory=list)


class BaseSourceConnector(ABC):
    connector_type: str

    @abstractmethod
    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        raise NotImplementedError

    @abstractmethod
    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        raise NotImplementedError

    @abstractmethod
    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        raise NotImplementedError

    @abstractmethod
    def list_columns(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> list[ColumnMetadata]:
        raise NotImplementedError

    @abstractmethod
    def fetch_sample_rows(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        raise NotImplementedError

    def normalize_metadata(
        self,
        *,
        schemas: list[SchemaMetadata],
        tables: list[TableMetadata],
        columns: list[ColumnMetadata],
        profiles: list[ProfileSummary] | None = None,
        relationships: list[RelationshipMetadata] | None = None,
    ) -> NormalizedSourceMetadata:
        """Default normalization pass.

        Connectors can override this to adapt source-native naming or metadata shapes.
        """
        return NormalizedSourceMetadata(
            schemas=schemas,
            tables=tables,
            columns=columns,
            profiles=profiles or [],
            relationships=relationships or [],
        )
