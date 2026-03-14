from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    SchemaMetadata,
    TableMetadata,
)
from app.sources.registry import SourceConnectorRegistry


class DummyConnector(BaseSourceConnector):
    connector_type = "dummy"

    def test_connection(self, *, config: dict) -> ConnectionTestResult:  # noqa: ARG002
        return ConnectionTestResult(status="ok")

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


def test_source_connector_registry_register_and_get() -> None:
    registry = SourceConnectorRegistry()
    connector = DummyConnector()

    registry.register(connector)

    assert registry.get("dummy") is connector
    assert registry.list_connector_types() == ["dummy"]


def test_source_connector_registry_rejects_duplicates() -> None:
    registry = SourceConnectorRegistry()
    registry.register(DummyConnector())

    try:
        registry.register(DummyConnector())
    except ValueError as exc:
        assert "connector_already_registered" in str(exc)
    else:
        raise AssertionError("Expected duplicate registration to raise ValueError")
