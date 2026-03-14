from app.sources import setup_source_connector_registry
from app.sources.registry import source_connector_registry


def test_spanner_connector_registered() -> None:
    setup_source_connector_registry()
    connector = source_connector_registry.get("spanner")
    assert connector is not None
    assert connector.connector_type == "spanner"
