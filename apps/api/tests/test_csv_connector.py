from pathlib import Path

from app.sources.csv_connector import CSVSourceConnector


def test_csv_connector_infers_types_and_profiles(tmp_path: Path) -> None:
    csv_file = tmp_path / "orders.csv"
    csv_file.write_text(
        "id,amount,is_active,created_at\n"
        "1,12.5,true,2026-01-01T12:00:00Z\n"
        "2,,false,2026-01-02T12:00:00Z\n",
        encoding="utf-8",
    )

    connector = CSVSourceConnector()
    config = {"file_path": str(csv_file), "file_name": "orders.csv", "table_name": "orders"}

    health = connector.test_connection(config=config)
    assert health.status == "ok"

    schemas = connector.list_schemas(config=config)
    assert schemas[0].name == "public"

    tables = connector.list_tables(config=config, schema_name="public")
    assert tables[0].table_name == "orders"
    assert tables[0].row_count == 2

    columns = connector.list_columns(config=config, schema_name="public", table_name="orders")
    assert len(columns) == 4
    by_name = {column.column_name: column for column in columns}
    assert by_name["id"].data_type == "integer"
    assert by_name["amount"].data_type == "float"
    assert by_name["is_active"].data_type == "boolean"
    assert by_name["created_at"].data_type == "datetime"

    profile = connector.profiling_summary(config=config, schema_name="public", table_name="orders")
    assert profile.summary["row_count"] == 2
    assert profile.summary["null_percentages"]["amount"] == 50.0
    assert profile.summary["distinct_counts"]["id"] == 2
    assert len(profile.summary["sample_rows"]) == 2
