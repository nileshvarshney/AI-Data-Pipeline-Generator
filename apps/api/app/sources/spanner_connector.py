from __future__ import annotations

from typing import Any

from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    SchemaMetadata,
    TableMetadata,
)


class SpannerSourceConnector(BaseSourceConnector):
    connector_type = "spanner"

    @staticmethod
    def validate_config(config: dict[str, Any]) -> dict[str, Any]:
        project_id = str(config.get("project_id") or "").strip()
        instance_id = str(config.get("instance_id") or "").strip()
        database_id = str(config.get("database_id") or "").strip()
        if not project_id:
            raise ValueError("missing_spanner_project_id")
        if not instance_id:
            raise ValueError("missing_spanner_instance_id")
        if not database_id:
            raise ValueError("missing_spanner_database_id")
        return {
            "project_id": project_id,
            "instance_id": instance_id,
            "database_id": database_id,
            "emulator_host": str(config.get("emulator_host") or "").strip() or None,
            "use_service_account": bool(config.get("secret_value")),
        }

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        # TODO(spanner): implement health check against instance/database with google-cloud-spanner.
        validated = self.validate_config(config)
        return ConnectionTestResult(
            status="ok",
            detail="spanner_scaffold_only",
            metadata={"validated": True, **validated},
        )

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        # TODO(spanner): query INFORMATION_SCHEMA.SCHEMATA once client integration is added.
        self.validate_config(config)
        return [SchemaMetadata(name="public", metadata={"partial": True})]

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        # TODO(spanner): query INFORMATION_SCHEMA.TABLES for selected schema.
        self.validate_config(config)
        if schema_name != "public":
            return []
        return []

    def list_columns(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> list[ColumnMetadata]:
        # TODO(spanner): query INFORMATION_SCHEMA.COLUMNS for selected table.
        self.validate_config(config)
        return []

    def fetch_sample_rows(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        # TODO(spanner): execute safe parameterized sample query.
        self.validate_config(config)
        _ = (schema_name, table_name, limit)
        return []

    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        # TODO(spanner): implement lightweight profiling from aggregate SQL.
        self.validate_config(config)
        return ProfileSummary(
            schema_name=schema_name,
            table_name=table_name,
            summary={
                "row_count": 0,
                "null_percentages": {},
                "distinct_counts": {},
                "sample_rows": [],
                "partial": True,
                "partial_reason": "spanner_scaffold_only",
            },
        )
