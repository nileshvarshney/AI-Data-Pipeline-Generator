from app.sources.bigquery_connector import BigQuerySourceConnector
from app.sources.csv_connector import CSVSourceConnector
from app.sources.google_sheets_connector import GoogleSheetsSourceConnector
from app.sources.postgres_connector import PostgresSourceConnector
from app.sources.registry import source_connector_registry
from app.sources.spanner_connector import SpannerSourceConnector
from app.sources.snowflake_connector import SnowflakeSourceConnector
from app.sources.stub_connector import StubSourceConnector


def setup_source_connector_registry() -> None:
    if source_connector_registry.get("bigquery") is None:
        source_connector_registry.register(BigQuerySourceConnector())
    if source_connector_registry.get("csv") is None:
        source_connector_registry.register(CSVSourceConnector())
    if source_connector_registry.get("postgres") is None:
        source_connector_registry.register(PostgresSourceConnector())
    if source_connector_registry.get("google_sheets") is None:
        source_connector_registry.register(GoogleSheetsSourceConnector())
    if source_connector_registry.get("snowflake") is None:
        source_connector_registry.register(SnowflakeSourceConnector())
    if source_connector_registry.get("spanner") is None:
        source_connector_registry.register(SpannerSourceConnector())
    if source_connector_registry.get("stub") is None:
        source_connector_registry.register(StubSourceConnector())


__all__ = ["source_connector_registry", "setup_source_connector_registry"]
