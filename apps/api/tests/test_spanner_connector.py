import pytest

from app.sources.spanner_connector import SpannerSourceConnector


def test_spanner_connector_validate_config_success() -> None:
    connector = SpannerSourceConnector()
    validated = connector.validate_config(
        {
            "project_id": "proj-1",
            "instance_id": "inst-1",
            "database_id": "db-1",
            "emulator_host": "localhost:9010",
            "secret_value": '{"type":"service_account"}',
        }
    )
    assert validated["project_id"] == "proj-1"
    assert validated["instance_id"] == "inst-1"
    assert validated["database_id"] == "db-1"
    assert validated["emulator_host"] == "localhost:9010"
    assert validated["use_service_account"] is True


@pytest.mark.parametrize(
    "config,expected_error",
    [
        ({}, "missing_spanner_project_id"),
        ({"project_id": "proj"}, "missing_spanner_instance_id"),
        ({"project_id": "proj", "instance_id": "inst"}, "missing_spanner_database_id"),
    ],
)
def test_spanner_connector_validate_config_errors(config: dict, expected_error: str) -> None:
    connector = SpannerSourceConnector()
    with pytest.raises(ValueError, match=expected_error):
        connector.validate_config(config)


def test_spanner_connector_scaffold_methods() -> None:
    connector = SpannerSourceConnector()
    config = {"project_id": "proj", "instance_id": "inst", "database_id": "db"}
    health = connector.test_connection(config=config)
    assert health.status == "ok"
    assert health.detail == "spanner_scaffold_only"
    schemas = connector.list_schemas(config=config)
    assert schemas[0].name == "public"
    profile = connector.profiling_summary(config=config, schema_name="public", table_name="t")
    assert profile.summary["partial"] is True
