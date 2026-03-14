from app.sources.postgres_connector import PostgresSourceConnector


def _fake_query_runner(config: dict, sql: str, params: dict | None = None):  # noqa: ANN001
    if "from information_schema.schemata" in sql:
        return [{"schema_name": "public"}, {"schema_name": "analytics"}]
    if "from information_schema.tables" in sql:
        schema_name = (params or {}).get("schema_name")
        if schema_name == "public":
            return [{"table_name": "orders"}, {"table_name": "customers"}]
        return [{"table_name": "events"}]
    if "from information_schema.columns" in sql:
        table_name = (params or {}).get("table_name")
        if table_name == "orders":
            return [
                {"column_name": "id", "data_type": "integer", "is_nullable": "NO", "ordinal_position": 1},
                {"column_name": "amount", "data_type": "numeric", "is_nullable": "YES", "ordinal_position": 2},
            ]
        return [{"column_name": "id", "data_type": "integer", "is_nullable": "NO", "ordinal_position": 1}]
    if "count(*)::bigint as row_count" in sql:
        return [{"row_count": 3}]
    if "count(*) filter" in sql:
        return [{"null_count": 1, "distinct_count": 2}]
    if "select * from" in sql:
        return [{"id": 1, "amount": 10.5}, {"id": 2, "amount": None}]
    if "select 1 as ok" in sql:
        return [{"ok": 1}]
    return []


def test_postgres_connector_introspection_and_profile() -> None:
    connector = PostgresSourceConnector(query_runner=_fake_query_runner)
    config = {
        "host": "localhost",
        "port": 5432,
        "database": "db",
        "username": "user",
        "password": "pass",
        "include_schemas": ["public"],
        "include_tables": ["public.orders"],
    }

    test = connector.test_connection(config=config)
    assert test.status == "ok"

    schemas = connector.list_schemas(config=config)
    assert [item.name for item in schemas] == ["public"]

    tables = connector.list_tables(config=config, schema_name="public")
    assert [item.table_name for item in tables] == ["orders"]

    columns = connector.list_columns(config=config, schema_name="public", table_name="orders")
    assert len(columns) == 2

    samples = connector.fetch_sample_rows(config=config, schema_name="public", table_name="orders", limit=2)
    assert len(samples) == 2

    profile = connector.profiling_summary(config=config, schema_name="public", table_name="orders")
    assert profile.summary["row_count"] == 3
    assert profile.summary["null_percentages"]["amount"] == 33.3333
    assert profile.summary["distinct_counts"]["id"] == 2
