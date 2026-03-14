from __future__ import annotations

from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    SchemaMetadata,
    TableMetadata,
)


class StubSourceConnector(BaseSourceConnector):
    """Non-functional stub used for wiring and tests."""

    connector_type = "stub"

    def test_connection(self, *, config: dict) -> ConnectionTestResult:  # noqa: ARG002
        return ConnectionTestResult(status="ok", detail="stub")

    def list_schemas(self, *, config: dict) -> list[SchemaMetadata]:  # noqa: ARG002
        return []

    def list_tables(self, *, config: dict, schema_name: str) -> list[TableMetadata]:  # noqa: ARG002
        return []

    def list_columns(self, *, config: dict, schema_name: str, table_name: str) -> list[ColumnMetadata]:  # noqa: ARG002
        return []

    def fetch_sample_rows(self, *, config: dict, schema_name: str, table_name: str, limit: int = 20) -> list[dict]:  # noqa: ARG002
        return []

    def profiling_summary(self, *, config: dict, schema_name: str, table_name: str) -> ProfileSummary:  # noqa: ARG002
        return ProfileSummary(schema_name=schema_name, table_name=table_name, summary={})
