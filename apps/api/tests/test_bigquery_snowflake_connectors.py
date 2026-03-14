from app.sources.bigquery_connector import BigQuerySourceConnector
from app.sources.snowflake_connector import SnowflakeSourceConnector


def _bigquery_runner(config: dict, mode: str, params: dict | None = None):  # noqa: ANN001
    if mode == "list_datasets":
        return [{"dataset_name": "analytics"}]
    if mode == "list_tables":
        return [{"table_name": "events"}]
    if mode == "list_columns":
        return [
            {"column_name": "id", "data_type": "INT64", "is_nullable": False, "ordinal_position": 1},
            {"column_name": "event_name", "data_type": "STRING", "is_nullable": True, "ordinal_position": 2},
        ]
    if mode == "query":
        query = (params or {}).get("query", "")
        if "count(*) as row_count" in query:
            return [{"row_count": 2}]
        return [{"id": 1, "event_name": "open"}]
    return []


def _snowflake_runner(config: dict, sql: str, params: dict | None = None):  # noqa: ANN001
    if "current_version()" in sql:
        return [{"version": "1"}]
    if "information_schema.schemata" in sql:
        return [{"SCHEMA_NAME": "PUBLIC"}]
    if "information_schema.tables" in sql:
        return [{"TABLE_NAME": "ORDERS"}]
    if "information_schema.columns" in sql:
        return [
            {"COLUMN_NAME": "ID", "DATA_TYPE": "NUMBER", "IS_NULLABLE": "NO", "ORDINAL_POSITION": 1},
            {"COLUMN_NAME": "AMOUNT", "DATA_TYPE": "FLOAT", "IS_NULLABLE": "YES", "ORDINAL_POSITION": 2},
        ]
    if "count(*) as row_count" in sql:
        return [{"ROW_COUNT": 3}]
    if "select * from" in sql:
        return [{"ID": 1, "AMOUNT": 10.2}]
    return []


def test_bigquery_connector_scaffold_behavior() -> None:
    connector = BigQuerySourceConnector(runner=_bigquery_runner)
    config = {"project_id": "proj", "include_schemas": ["analytics"], "include_tables": ["analytics.events"]}

    health = connector.test_connection(config=config)
    assert health.status == "ok"

    schemas = connector.list_schemas(config=config)
    assert [item.name for item in schemas] == ["analytics"]

    tables = connector.list_tables(config=config, schema_name="analytics")
    assert [item.table_name for item in tables] == ["events"]

    columns = connector.list_columns(config=config, schema_name="analytics", table_name="events")
    assert len(columns) == 2

    samples = connector.fetch_sample_rows(config=config, schema_name="analytics", table_name="events", limit=1)
    assert samples == [{"id": 1, "event_name": "open"}]

    profile = connector.profiling_summary(config=config, schema_name="analytics", table_name="events")
    assert profile.summary["row_count"] == 2
    assert profile.summary["partial"] is True


def test_snowflake_connector_scaffold_behavior() -> None:
    connector = SnowflakeSourceConnector(query_runner=_snowflake_runner)
    config = {"database": "APP_DB", "include_schemas": ["PUBLIC"], "include_tables": ["PUBLIC.ORDERS"]}

    health = connector.test_connection(config=config)
    assert health.status == "ok"

    schemas = connector.list_schemas(config=config)
    assert [item.name for item in schemas] == ["PUBLIC"]

    tables = connector.list_tables(config=config, schema_name="PUBLIC")
    assert [item.table_name for item in tables] == ["ORDERS"]

    columns = connector.list_columns(config=config, schema_name="PUBLIC", table_name="ORDERS")
    assert len(columns) == 2

    samples = connector.fetch_sample_rows(config=config, schema_name="PUBLIC", table_name="ORDERS", limit=1)
    assert samples == [{"ID": 1, "AMOUNT": 10.2}]

    profile = connector.profiling_summary(config=config, schema_name="PUBLIC", table_name="ORDERS")
    assert profile.summary["row_count"] == 3
    assert profile.summary["partial"] is True
