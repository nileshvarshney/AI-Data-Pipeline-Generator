from __future__ import annotations

from app.sources.base import BaseSourceConnector


class SourceConnectorRegistry:
    def __init__(self) -> None:
        self._connectors: dict[str, BaseSourceConnector] = {}

    def register(self, connector: BaseSourceConnector) -> None:
        key = connector.connector_type.strip().lower()
        if not key:
            raise ValueError("connector_type_required")
        if key in self._connectors:
            raise ValueError(f"connector_already_registered:{key}")
        self._connectors[key] = connector

    def get(self, connector_type: str) -> BaseSourceConnector | None:
        return self._connectors.get(connector_type.strip().lower())

    def list_connector_types(self) -> list[str]:
        return sorted(self._connectors.keys())


source_connector_registry = SourceConnectorRegistry()
