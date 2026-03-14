from __future__ import annotations

import json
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


def _infer_type(values: list[str]) -> str:
    cleaned = [value.strip() for value in values if value is not None and str(value).strip() != ""]
    if not cleaned:
        return "string"
    lowered = {value.lower() for value in cleaned}
    if lowered.issubset({"true", "false", "1", "0", "yes", "no"}):
        return "boolean"
    try:
        for value in cleaned:
            int(value)
        return "integer"
    except Exception:  # noqa: BLE001
        pass
    try:
        for value in cleaned:
            float(value)
        return "float"
    except Exception:  # noqa: BLE001
        pass
    return "string"


def _sheet_range(sheet_name: str) -> str:
    escaped = sheet_name.replace("'", "''")
    return f"'{escaped}'!A1:ZZZ"


class GoogleSheetsSourceConnector(BaseSourceConnector):
    connector_type = "google_sheets"

    def __init__(
        self,
        metadata_fetcher: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        values_fetcher: Callable[[dict[str, Any], str], list[list[Any]]] | None = None,
    ) -> None:
        self._metadata_fetcher = metadata_fetcher or self._default_metadata_fetcher
        self._values_fetcher = values_fetcher or self._default_values_fetcher

    @staticmethod
    def _build_service(config: dict[str, Any]):
        try:
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("google_api_packages_not_installed") from exc

        service_account_raw = config.get("secret_value")
        if not service_account_raw:
            raise ValueError("missing_google_service_account_secret")
        info = json.loads(service_account_raw) if isinstance(service_account_raw, str) else service_account_raw
        creds = Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
        )
        return build("sheets", "v4", credentials=creds, cache_discovery=False)

    def _default_metadata_fetcher(self, config: dict[str, Any]) -> dict[str, Any]:
        spreadsheet_id = config.get("spreadsheet_id")
        if not spreadsheet_id:
            raise ValueError("missing_spreadsheet_id")
        service = self._build_service(config)
        return (
            service.spreadsheets()
            .get(spreadsheetId=spreadsheet_id, includeGridData=False)
            .execute()
        )

    def _default_values_fetcher(self, config: dict[str, Any], sheet_name: str) -> list[list[Any]]:
        spreadsheet_id = config.get("spreadsheet_id")
        if not spreadsheet_id:
            raise ValueError("missing_spreadsheet_id")
        service = self._build_service(config)
        payload = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=_sheet_range(sheet_name), majorDimension="ROWS")
            .execute()
        )
        values = payload.get("values", [])
        return values if isinstance(values, list) else []

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        try:
            metadata = self.fetch_spreadsheet_metadata(config=config)
            title = metadata.get("properties", {}).get("title")
            return ConnectionTestResult(status="ok", detail=f"connected:{title}" if title else "connected")
        except Exception as exc:  # noqa: BLE001
            return ConnectionTestResult(status="error", detail=str(exc))

    def fetch_spreadsheet_metadata(self, *, config: dict[str, Any]) -> dict[str, Any]:
        return self._metadata_fetcher(config)

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        return [SchemaMetadata(name="public")]

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        if schema_name != "public":
            return []
        metadata = self.fetch_spreadsheet_metadata(config=config)
        include_tables = set(config.get("include_tables", []) or [])
        rows: list[TableMetadata] = []
        for sheet in metadata.get("sheets", []):
            props = sheet.get("properties", {})
            title = props.get("title")
            if not title:
                continue
            if include_tables and f"public.{title}" not in include_tables and title not in include_tables:
                continue
            rows.append(
                TableMetadata(
                    schema_name="public",
                    table_name=title,
                    row_count=None,
                    metadata={"sheet_id": props.get("sheetId")},
                )
            )
        return rows

    def list_columns(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> list[ColumnMetadata]:
        if schema_name != "public":
            return []
        values = self._values_fetcher(config, table_name)
        if not values:
            return []
        header = [str(cell).strip() if str(cell).strip() else f"column_{idx+1}" for idx, cell in enumerate(values[0])]
        data_rows = values[1:]
        columns: list[ColumnMetadata] = []
        for index, name in enumerate(header, start=1):
            col_values = [str(row[index - 1]) if len(row) >= index else "" for row in data_rows]
            inferred = _infer_type(col_values)
            nullable = any(value == "" for value in col_values)
            columns.append(
                ColumnMetadata(
                    schema_name=schema_name,
                    table_name=table_name,
                    column_name=name,
                    data_type=inferred,
                    is_nullable=nullable,
                    ordinal_position=index,
                    metadata={},
                )
            )
        return columns

    def fetch_sample_rows(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        if schema_name != "public":
            return []
        values = self._values_fetcher(config, table_name)
        if not values:
            return []
        header = [str(cell).strip() if str(cell).strip() else f"column_{idx+1}" for idx, cell in enumerate(values[0])]
        rows: list[dict[str, Any]] = []
        for row in values[1 : 1 + max(1, min(limit, 200))]:
            rows.append({header[idx]: row[idx] if idx < len(row) else None for idx in range(len(header))})
        return rows

    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        if schema_name != "public":
            return ProfileSummary(schema_name=schema_name, table_name=table_name, summary={})
        values = self._values_fetcher(config, table_name)
        if not values:
            return ProfileSummary(
                schema_name=schema_name,
                table_name=table_name,
                summary={"row_count": 0, "null_percentages": {}, "distinct_counts": {}, "sample_rows": []},
            )
        header = [str(cell).strip() if str(cell).strip() else f"column_{idx+1}" for idx, cell in enumerate(values[0])]
        data_rows = values[1:]
        row_count = len(data_rows)
        null_percentages: dict[str, float] = {}
        distinct_counts: dict[str, int] = {}
        for idx, name in enumerate(header):
            col_values = [str(row[idx]) if idx < len(row) else "" for row in data_rows]
            null_count = sum(1 for value in col_values if value.strip() == "")
            null_percentages[name] = round((null_count / row_count) * 100, 4) if row_count > 0 else 0.0
            distinct_counts[name] = len({value for value in col_values})
        sample_rows = self.fetch_sample_rows(
            config=config,
            schema_name=schema_name,
            table_name=table_name,
            limit=20,
        )
        return ProfileSummary(
            schema_name=schema_name,
            table_name=table_name,
            summary={
                "row_count": row_count,
                "null_percentages": null_percentages,
                "distinct_counts": distinct_counts,
                "sample_rows": sample_rows,
            },
        )
