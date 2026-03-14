from __future__ import annotations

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
        schema_name, table_name = item.split(".", 1)
        out.setdefault(schema_name, set()).add(table_name)
    return out


class SnowflakeSourceConnector(BaseSourceConnector):
    connector_type = "snowflake"

    def __init__(
        self,
        query_runner: Callable[[dict[str, Any], str, dict[str, Any] | None], list[dict[str, Any]]] | None = None,
    ) -> None:
        self._query_runner = query_runner or self._default_query_runner

    @staticmethod
    def _default_query_runner(
        config: dict[str, Any],
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        try:
            import snowflake.connector
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("snowflake_connector_package_not_installed") from exc

        conn = snowflake.connector.connect(
            account=config.get("account"),
            user=config.get("username"),
            password=config.get("password"),
            warehouse=config.get("warehouse"),
            database=config.get("database"),
            schema=config.get("schema"),
            role=config.get("role"),
        )
        try:
            with conn.cursor(snowflake.connector.DictCursor) as cursor:
                cursor.execute(sql, params or {})
                try:
                    return [dict(row) for row in cursor.fetchall()]
                except Exception:  # noqa: BLE001
                    return []
        finally:
            conn.close()

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        try:
            self._query_runner(config, "select current_version() as version", {})
            return ConnectionTestResult(status="ok", detail="connected")
        except Exception as exc:  # noqa: BLE001
            return ConnectionTestResult(status="error", detail=str(exc))

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        rows = self._query_runner(
            config,
            """
            select schema_name
            from information_schema.schemata
            where schema_name not in ('INFORMATION_SCHEMA')
            order by schema_name
            """,
            {},
        )
        include = set(config.get("include_schemas", []) or [])
        items = [SchemaMetadata(name=str(row["SCHEMA_NAME"] if "SCHEMA_NAME" in row else row["schema_name"])) for row in rows]
        if include:
            items = [item for item in items if item.name in include]
        return items

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        rows = self._query_runner(
            config,
            """
            select table_name
            from information_schema.tables
            where table_schema = :schema_name and table_type = 'BASE TABLE'
            order by table_name
            """,
            {"schema_name": schema_name},
        )
        allowed = _table_filters(config).get(schema_name)
        items = [
            TableMetadata(
                schema_name=schema_name,
                table_name=str(row["TABLE_NAME"] if "TABLE_NAME" in row else row["table_name"]),
                row_count=None,
                metadata={},
            )
            for row in rows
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
        rows = self._query_runner(
            config,
            """
            select column_name, data_type, is_nullable, ordinal_position
            from information_schema.columns
            where table_schema = :schema_name and table_name = :table_name
            order by ordinal_position
            """,
            {"schema_name": schema_name, "table_name": table_name},
        )
        out: list[ColumnMetadata] = []
        for row in rows:
            column_name = row.get("COLUMN_NAME", row.get("column_name"))
            data_type = row.get("DATA_TYPE", row.get("data_type"))
            is_nullable = row.get("IS_NULLABLE", row.get("is_nullable"))
            ordinal_position = row.get("ORDINAL_POSITION", row.get("ordinal_position"))
            if not column_name:
                continue
            out.append(
                ColumnMetadata(
                    schema_name=schema_name,
                    table_name=table_name,
                    column_name=str(column_name),
                    data_type=str(data_type).lower() if data_type else "text",
                    is_nullable=str(is_nullable).upper() == "YES" if isinstance(is_nullable, str) else bool(is_nullable),
                    ordinal_position=int(ordinal_position) if ordinal_position is not None else None,
                    metadata={},
                )
            )
        return out

    def fetch_sample_rows(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        safe_schema = _safe_identifier(schema_name, field="schema_name")
        safe_table = _safe_identifier(table_name, field="table_name")
        bounded = max(1, min(limit, 200))
        return self._query_runner(
            config,
            f'select * from "{safe_schema}"."{safe_table}" limit {bounded}',
            {},
        )

    def profiling_summary(
        self,
        *,
        config: dict[str, Any],
        schema_name: str,
        table_name: str,
    ) -> ProfileSummary:
        safe_schema = _safe_identifier(schema_name, field="schema_name")
        safe_table = _safe_identifier(table_name, field="table_name")
        row_count_rows = self._query_runner(
            config,
            f'select count(*) as row_count from "{safe_schema}"."{safe_table}"',
            {},
        )
        row_count = int(row_count_rows[0].get("ROW_COUNT", row_count_rows[0].get("row_count", 0))) if row_count_rows else 0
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
                "partial_reason": "snowflake_profiling_scaffold_only",
            },
        )
