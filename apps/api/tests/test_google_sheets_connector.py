from app.sources.google_sheets_connector import GoogleSheetsSourceConnector


def _metadata_fetcher(config: dict):  # noqa: ANN001
    assert config["spreadsheet_id"] == "sheet-123"
    return {
        "properties": {"title": "Finance Workbook"},
        "sheets": [
            {"properties": {"title": "Jan"}},
            {"properties": {"title": "Feb"}},
        ],
    }


def _values_fetcher(config: dict, sheet_name: str):  # noqa: ANN001
    values = {
        "Jan": [
            ["id", "amount", "active"],
            ["1", "10.5", "true"],
            ["2", "", "false"],
        ],
        "Feb": [
            ["id", "amount"],
            ["3", "7.0"],
        ],
    }
    return values[sheet_name]


def test_google_sheets_connector_metadata_and_profile() -> None:
    connector = GoogleSheetsSourceConnector(
        metadata_fetcher=_metadata_fetcher,
        values_fetcher=_values_fetcher,
    )
    config = {"spreadsheet_id": "sheet-123", "include_tables": ["public.Jan"]}

    test = connector.test_connection(config=config)
    assert test.status == "ok"

    schemas = connector.list_schemas(config=config)
    assert schemas[0].name == "public"

    tables = connector.list_tables(config=config, schema_name="public")
    assert [item.table_name for item in tables] == ["Jan"]

    columns = connector.list_columns(config=config, schema_name="public", table_name="Jan")
    assert len(columns) == 3
    assert columns[0].data_type == "integer"
    assert columns[1].data_type == "float"
    assert columns[2].data_type == "boolean"

    samples = connector.fetch_sample_rows(config=config, schema_name="public", table_name="Jan", limit=1)
    assert samples == [{"id": "1", "amount": "10.5", "active": "true"}]

    profile = connector.profiling_summary(config=config, schema_name="public", table_name="Jan")
    assert profile.summary["row_count"] == 2
    assert profile.summary["null_percentages"]["amount"] == 50.0
    assert profile.summary["distinct_counts"]["id"] == 2
