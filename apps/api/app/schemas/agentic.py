from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SchemaSnapshotIn(BaseModel):
    source_connection_id: str | None = None
    tables: list[dict[str, Any]] = Field(default_factory=list)
    captured_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SchemaDriftDetectIn(BaseModel):
    baseline: SchemaSnapshotIn
    current: SchemaSnapshotIn
    metadata: dict[str, Any] = Field(default_factory=dict)


class SchemaDriftDetectOut(BaseModel):
    status: str
    summary: str
    drift_events: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RootCauseAnalyzeIn(BaseModel):
    incident_summary: str = Field(min_length=5)
    context: dict[str, Any] = Field(default_factory=dict)


class RootCauseAnalyzeOut(BaseModel):
    status: str
    summary: str
    probable_causes: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RepairRecommendIn(BaseModel):
    issue_summary: str = Field(min_length=5)
    context: dict[str, Any] = Field(default_factory=dict)


class RepairRecommendOut(BaseModel):
    status: str
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MetadataRagQueryIn(BaseModel):
    query: str = Field(min_length=2)
    top_k: int = Field(default=5, ge=1, le=25)
    filters: dict[str, Any] = Field(default_factory=dict)


class MetadataRagQueryOut(BaseModel):
    status: str
    hits: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgenticExtensionsOut(BaseModel):
    providers: dict[str, str]
