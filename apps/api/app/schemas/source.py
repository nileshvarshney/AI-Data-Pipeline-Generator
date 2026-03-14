from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CSVUploadOut(BaseModel):
    source_connection_id: str
    source_system: str
    file_name: str
    table_name: str
    row_count: int
    columns: list[dict]


class PostgresConnectionCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=1, max_length=120)
    ssl_mode: str | None = "prefer"
    connect_timeout_seconds: int = Field(default=10, ge=1, le=120)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class GoogleSheetsConnectionCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    spreadsheet_id: str | None = Field(default=None, min_length=4, max_length=200)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    service_account_json: str | None = None
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class BigQueryConnectionCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    project_id: str = Field(min_length=2, max_length=120)
    location: str | None = Field(default=None, min_length=2, max_length=40)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    service_account_json: str | None = None
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class SnowflakeConnectionCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    account: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=120)
    warehouse: str = Field(min_length=1, max_length=120)
    database: str = Field(min_length=1, max_length=120)
    default_schema: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, min_length=1, max_length=120)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class SpannerConnectionCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    project_id: str = Field(min_length=2, max_length=120)
    instance_id: str = Field(min_length=2, max_length=120)
    database_id: str = Field(min_length=2, max_length=120)
    emulator_host: str | None = Field(default=None, min_length=3, max_length=255)
    secret_backend: Literal["db_encrypted", "env"] = "db_encrypted"
    secret_name: str = Field(min_length=2, max_length=120)
    service_account_json: str | None = None
    env_key: str | None = Field(default=None, min_length=2, max_length=120)


class GoogleSheetsMetadataOut(BaseModel):
    spreadsheet_id: str
    spreadsheet_title: str
    tabs: list[str]


class GoogleSheetsSelectTabIn(BaseModel):
    spreadsheet_id: str | None = None
    tab_name: str


class SourceConnectionOut(BaseModel):
    id: str
    name: str
    source_system_key: str
    status: str
    file_name: str | None = None


class SourceSchemaOut(BaseModel):
    schema_name: str
    table_name: str
    columns: list[dict]


class SourceSchemaListOut(BaseModel):
    schemas: list[str]


class SourceTableListOut(BaseModel):
    schema_name: str
    tables: list[str]


class SourceColumnListOut(BaseModel):
    schema_name: str
    table_name: str
    columns: list[dict]


class SourceSampleRowsOut(BaseModel):
    schema_name: str
    table_name: str
    rows: list[dict]


class SourceProfileOut(BaseModel):
    schema_name: str
    table_name: str
    profile: dict


class SourceTestConnectionOut(BaseModel):
    status: str
    detail: str | None = None
    latency_ms: int | None = None


class SourceIntrospectIn(BaseModel):
    include_schemas: list[str] = Field(default_factory=list)
    include_tables: list[str] = Field(default_factory=list)


class SourceIntrospectOut(BaseModel):
    source_connection_id: str
    ingested_schemas: int
    ingested_tables: int
    ingested_columns: int


class SourceOverviewItemOut(BaseModel):
    id: str
    name: str
    source_system_key: str
    status: str
    schema_count: int
    table_count: int


class SourceDetailOut(BaseModel):
    id: str
    name: str
    source_system_key: str
    status: str
    connection_config: dict
    schemas: list[str]


class SourceSchemaDetailOut(BaseModel):
    source_connection_id: str
    schema_name: str
    tables: list[dict]


class SourceTableDetailOut(BaseModel):
    source_connection_id: str
    schema_name: str
    table_name: str
    row_count: int | None = None
    columns: list[dict]
    profile: dict
    candidate_primary_keys: list[dict] = Field(default_factory=list)


class TableRelationshipsOut(BaseModel):
    source_connection_id: str
    schema_name: str
    table_name: str
    relationships: list[dict]


class RelationshipInferenceOut(BaseModel):
    source_connection_id: str
    table_count: int
    candidate_primary_keys: int
    candidate_foreign_keys: int
    relationships_created: int


class RelationshipReviewUpdateIn(BaseModel):
    review_status: Literal["pending", "accepted", "rejected"] | None = None
    relationship_type: str | None = None
    confidence_score: float | None = None
    rationale: str | None = None
    notes: str | None = None
