from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import URL, create_engine, text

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
    result: dict[str, set[str]] = {}
    if not isinstance(raw, list):
        return result
    for item in raw:
        if not isinstance(item, str) or "." not in item:
            continue
        schema_name, table_name = item.split(".", 1)
        result.setdefault(schema_name, set()).add(table_name)
    return result


class PostgresSourceConnector(BaseSourceConnector):
    connector_type = "postgres"

    def __init__(
        self,
        query_runner: Callable[[dict[str, Any], str, dict[str, Any] | None], list[dict[str, Any]]] | None = None,
    ) -> None:
        self._query_runner = query_runner or self._sqlalchemy_query_runner

    def _sqlalchemy_query_runner(
        self,
        config: dict[str, Any],
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        connect_timeout = int(config.get("connect_timeout_seconds", 10))
        url = URL.create(
            "postgresql+psycopg",
            username=config.get("username"),
            password=config.get("password"),
            host=config.get("host"),
            port=int(config.get("port", 5432)),
            database=config.get("database"),
        )
        connect_args = {"connect_timeout": connect_timeout}
        ssl_mode = config.get("ssl_mode")
        if ssl_mode:
            connect_args["sslmode"] = ssl_mode

        engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
        try:
            with engine.connect() as connection:
                rows = connection.execute(text(sql), params or {}).mappings().all()
                return [dict(row) for row in rows]
        finally:
            engine.dispose()

    def test_connection(self, *, config: dict[str, Any]) -> ConnectionTestResult:
        try:
            self._query_runner(config, "select 1 as ok", {})
            return ConnectionTestResult(status="ok", detail="connected")
        except Exception as exc:  # noqa: BLE001
            return ConnectionTestResult(status="error", detail=str(exc))

    def list_schemas(self, *, config: dict[str, Any]) -> list[SchemaMetadata]:
        rows = self._query_runner(
            config,
            """
            select schema_name
            from information_schema.schemata
            where schema_name not in ('information_schema', 'pg_catalog')
            order by schema_name
            """,
            {},
        )
        include = set(config.get("include_schemas", []) or [])
        items = [SchemaMetadata(name=str(row["schema_name"]), metadata={}) for row in rows if row.get("schema_name")]
        if include:
            items = [item for item in items if item.name in include]
        return items

    def list_tables(self, *, config: dict[str, Any], schema_name: str) -> list[TableMetadata]:
        rows = self._query_runner(
            config,
            """
            select table_name
            from information_schema.tables
            where table_schema = :schema_name
              and table_type = 'BASE TABLE'
            order by table_name
            """,
            {"schema_name": schema_name},
        )
        allowed_by_schema = _table_filters(config).get(schema_name)
        items = [
            TableMetadata(schema_name=schema_name, table_name=str(row["table_name"]), row_count=None, metadata={})
            for row in rows
            if row.get("table_name")
        ]
        if allowed_by_schema:
            items = [item for item in items if item.table_name in allowed_by_schema]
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
        return [
            ColumnMetadata(
                schema_name=schema_name,
                table_name=table_name,
                column_name=str(row["column_name"]),
                data_type=str(row.get("data_type") or "text"),
                is_nullable=str(row.get("is_nullable", "YES")).upper() == "YES",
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
        safe_schema = _safe_identifier(schema_name, field="schema_name")
        safe_table = _safe_identifier(table_name, field="table_name")
        bounded_limit = max(1, min(limit, 200))
        sql = f'select * from "{safe_schema}"."{safe_table}" limit {bounded_limit}'
        return self._query_runner(config, sql, {})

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
            f'select count(*)::bigint as row_count from "{safe_schema}"."{safe_table}"',
            {},
        )
        row_count = int(row_count_rows[0]["row_count"]) if row_count_rows else 0

        columns = self.list_columns(config=config, schema_name=schema_name, table_name=table_name)
        null_percentages: dict[str, float] = {}
        distinct_counts: dict[str, int | None] = {}

        for column in columns:
            safe_column = _safe_identifier(column.column_name, field="column_name")
            stats_rows = self._query_runner(
                config,
                (
                    f'select '
                    f'count(*) filter (where "{safe_column}" is null)::bigint as null_count, '
                    f'count(distinct "{safe_column}")::bigint as distinct_count '
                    f'from "{safe_schema}"."{safe_table}"'
                ),
                {},
            )
            if not stats_rows:
                null_percentages[column.column_name] = 0.0
                distinct_counts[column.column_name] = 0
                continue
            null_count = int(stats_rows[0].get("null_count", 0))
            distinct_count = int(stats_rows[0].get("distinct_count", 0))
            null_percentages[column.column_name] = round((null_count / row_count) * 100, 4) if row_count > 0 else 0.0
            distinct_counts[column.column_name] = distinct_count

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
