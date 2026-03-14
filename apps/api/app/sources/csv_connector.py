from __future__ import annotations

import csv
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.sources.base import (
    BaseSourceConnector,
    ColumnMetadata,
    ConnectionTestResult,
    ProfileSummary,
    SchemaMetadata,
    TableMetadata,
)


def _safe_table_name(file_name: str) -> str:
    stem = Path(file_name).stem.lower()
    normalized = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in stem).strip("_")
    return normalized or "uploaded_csv"


def _read_rows(path: str, *, delimiter: str | None = None) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, encoding="utf-8-sig", newline="") as file:
        sample = file.read(4096)
        file.seek(0)
        detected_delimiter = delimiter
        if not detected_delimiter:
            try:
                detected_delimiter = csv.Sniffer().sniff(sample).delimiter
            except Exception:  # noqa: BLE001
                detected_delimiter = ","

        reader = csv.DictReader(file, delimiter=detected_delimiter)
        fieldnames = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
        return fieldnames, rows


def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"true", "false", "1", "0", "yes", "no"}


def _is_iso_datetime(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except Exception:  # noqa: BLE001
        return False


def _infer_type(values: Iterable[str]) -> str:
    cleaned = [value.strip() for value in values if value is not None and value.strip() != ""]
    if not cleaned:
        return "string"

    if all(_to_bool(value) for value in cleaned):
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
    if all(_is_iso_datetime(value) for value in cleaned):
        return "datetime"
    return "string"


class CSVSourceConnector(BaseSourceConnector):
    connector_type = "csv"

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        file_path = config.get("file_path")
        if not file_path:
            return ConnectionTestResult(status="error", detail="missing_file_path")
        exists = os.path.exists(file_path)
        return ConnectionTestResult(status="ok" if exists else "error", detail="found" if exists else "file_not_found")

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        return [SchemaMetadata(name="public")]

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        if schema_name != "public":
            return []
        file_name = str(config.get("file_name") or "uploaded.csv")
        _, rows = _read_rows(str(config["file_path"]), delimiter=config.get("delimiter"))
        return [
            TableMetadata(
                schema_name="public",
                table_name=str(config.get("table_name") or _safe_table_name(file_name)),
                row_count=len(rows),
                metadata={"file_name": file_name},
            )
        ]

    def list_columns(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> list[ColumnMetadata]:
        if schema_name != "public":
            return []
        headers, rows = _read_rows(str(config["file_path"]), delimiter=config.get("delimiter"))
        columns: list[ColumnMetadata] = []
        for index, header in enumerate(headers, start=1):
            values = [row.get(header, "") for row in rows]
            inferred = _infer_type(values)
            nullable = any((value is None or str(value).strip() == "") for value in values)
            columns.append(
                ColumnMetadata(
                    schema_name="public",
                    table_name=table_name,
                    column_name=header,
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
        _, rows = _read_rows(str(config["file_path"]), delimiter=config.get("delimiter"))
        return rows[: max(1, min(limit, 200))]

    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        if schema_name != "public":
            return ProfileSummary(schema_name=schema_name, table_name=table_name, summary={})

        headers, rows = _read_rows(str(config["file_path"]), delimiter=config.get("delimiter"))
        row_count = len(rows)
        null_percentages: dict[str, float] = {}
        distinct_counts: dict[str, int | None] = {}
        max_scan_rows = int(config.get("max_distinct_scan_rows", 50000))

        for header in headers:
            values = [row.get(header, "") for row in rows]
            null_count = sum(1 for value in values if value is None or str(value).strip() == "")
            null_percentages[header] = round((null_count / row_count) * 100, 4) if row_count > 0 else 0.0

            if row_count <= max_scan_rows:
                distinct_counts[header] = len({str(value) for value in values})
            else:
                distinct_counts[header] = None

        summary = {
            "row_count": row_count,
            "null_percentages": null_percentages,
            "distinct_counts": distinct_counts,
            "sample_rows": rows[:20],
            "generated_at": datetime.now(UTC).isoformat(),
        }
        return ProfileSummary(schema_name=schema_name, table_name=table_name, summary=summary)
