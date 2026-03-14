from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    SchemaMetadata,
    TableMetadata,
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _safe_identifier(value: str, *, field: str) -> str:
    if not _IDENTIFIER_RE.fullmatch(value):
        raise ValueError(f"invalid_{field}")
    return value


def _table_filters(config: dict[str, Any]) -> dict[str, set[str]]:
    raw = config.get("include_tables", [])
    out: dict[str, set[str]] = {}
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, str) or "." not in item:
            continue
        dataset_name, table_name = item.split(".", 1)
        out.setdefault(dataset_name, set()).add(table_name)
    return out


class BigQuerySourceConnector(BaseSourceConnector):
    connector_type = "bigquery"

    def __init__(
        self,
        runner: Callable[[dict[str, Any], str, dict[str, Any] | None], list[dict[str, Any]]] | None = None,
    ) -> None:
        self._runner = runner or self._default_runner

    @staticmethod
    def _build_client(config: dict[str, Any]):
        try:
            from google.cloud import bigquery
            from google.oauth2.service_account import Credentials
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("google_bigquery_packages_not_installed") from exc

        service_account_raw = config.get("secret_value")
        if not service_account_raw:
            raise ValueError("missing_bigquery_service_account_secret")
        info = json.loads(service_account_raw) if isinstance(service_account_raw, str) else service_account_raw
        credentials = Credentials.from_service_account_info(info)
        project = config.get("project_id") or info.get("project_id")
        if not project:
            raise ValueError("missing_bigquery_project_id")
        return bigquery.Client(project=project, credentials=credentials, location=config.get("location"))

    def _default_runner(
        self,
        config: dict[str, Any],
        mode: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        client = self._build_client(config)
        params = params or {}
        if mode == "list_datasets":
            return [{"dataset_name": dataset.dataset_id} for dataset in client.list_datasets()]
        if mode == "list_tables":
            dataset_name = params["dataset_name"]
            return [{"table_name": table.table_id} for table in client.list_tables(dataset_name)]
        if mode == "list_columns":
            dataset_name = params["dataset_name"]
            table_name = params["table_name"]
            table = client.get_table(f"{client.project}.{dataset_name}.{table_name}")
            return [
                {
                    "column_name": field.name,
                    "data_type": field.field_type,
                    "is_nullable": field.mode != "REQUIRED",
                    "ordinal_position": idx + 1,
                }
                for idx, field in enumerate(table.schema)
            ]
        if mode == "query":
            query = params["query"]
            return [dict(row.items()) for row in client.query(query).result()]
        raise ValueError(f"unsupported_mode:{mode}")

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        try:
            self._runner(config, "list_datasets", {})
            return ConnectionTestResult(status="ok", detail="connected")
        except Exception as exc:  # noqa: BLE001
            return ConnectionTestResult(status="error", detail=str(exc))

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        rows = self._runner(config, "list_datasets", {})
        include = set(config.get("include_schemas", []) or [])
        items = [SchemaMetadata(name=str(row["dataset_name"])) for row in rows if row.get("dataset_name")]
        if include:
            items = [item for item in items if item.name in include]
        return items

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        rows = self._runner(config, "list_tables", {"dataset_name": schema_name})
        allowed = _table_filters(config).get(schema_name)
        items = [
            TableMetadata(schema_name=schema_name, table_name=str(row["table_name"]), row_count=None, metadata={})
            for row in rows
            if row.get("table_name")
        ]
        if allowed:
            items = [item for item in items if item.table_name in allowed]
        return items

    def list_columns(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> list[ColumnMetadata]:
        rows = self._runner(
            config,
            "list_columns",
            {"dataset_name": schema_name, "table_name": table_name},
        )
        return [
            ColumnMetadata(
                schema_name=schema_name,
                table_name=table_name,
                column_name=str(row["column_name"]),
                data_type=str(row.get("data_type") or "STRING").lower(),
                is_nullable=bool(row.get("is_nullable", True)),
                ordinal_position=int(row.get("ordinal_position")) if row.get("ordinal_position") is not None else None,
                metadata={},
            )
            for row in rows
            if row.get("column_name")
        ]

    def fetch_sample_rows(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        safe_dataset = _safe_identifier(schema_name, field="schema_name")
        safe_table = _safe_identifier(table_name, field="table_name")
        project = config.get("project_id")
        if not project:
            raise ValueError("missing_bigquery_project_id")
        bounded = max(1, min(limit, 200))
        query = f"select * from `{project}.{safe_dataset}.{safe_table}` limit {bounded}"
        return self._runner(config, "query", {"query": query})

    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        safe_dataset = _safe_identifier(schema_name, field="schema_name")
        safe_table = _safe_identifier(table_name, field="table_name")
        project = config.get("project_id")
        if not project:
            raise ValueError("missing_bigquery_project_id")

        row_count_rows = self._runner(
            config,
            "query",
            {"query": f"select count(*) as row_count from `{project}.{safe_dataset}.{safe_table}`"},
        )
        row_count = int(row_count_rows[0]["row_count"]) if row_count_rows else 0
        sample_rows = self.fetch_sample_rows(
            config=config,
            schema_name=schema_name,
            table_name=table_name,
            limit=20,
        )
        # NOTE: Distinct/null profiling intentionally lightweight for MVP scaffolding.
        return ProfileSummary(
            schema_name=schema_name,
            table_name=table_name,
            summary={
                "row_count": row_count,
                "sample_rows": sample_rows,
                "null_percentages": {},
                "distinct_counts": {},
                "partial": True,
                "partial_reason": "bigquery_profiling_scaffold_only",
            },
        )
