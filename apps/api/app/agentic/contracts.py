from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(slots=True)
class SchemaSnapshot:
    source_connection_id: str | None = None
    tables: list[dict[str, Any]] = field(default_factory=list)
    captured_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SchemaDriftDetectionRequest:
    tenant_id: str
    workspace_id: str
    baseline: SchemaSnapshot
    current: SchemaSnapshot
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SchemaDriftDetectionResult:
    status: str
    drift_events: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RootCauseAnalysisRequest:
    tenant_id: str
    workspace_id: str
    incident_summary: str
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RootCauseAnalysisResult:
    status: str
    probable_causes: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RepairRecommendationRequest:
    tenant_id: str
    workspace_id: str
    issue_summary: str
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RepairRecommendationResult:
    status: str
    recommendations: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MetadataRagQueryRequest:
    tenant_id: str
    workspace_id: str
    query: str
    top_k: int = 5
    filters: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MetadataRagQueryResult:
    status: str
    hits: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class SchemaDriftDetector(Protocol):
    def detect(self, request: SchemaDriftDetectionRequest) -> SchemaDriftDetectionResult: ...


class RootCauseAnalyzer(Protocol):
    def analyze(self, request: RootCauseAnalysisRequest) -> RootCauseAnalysisResult: ...


class RepairRecommender(Protocol):
    def recommend(self, request: RepairRecommendationRequest) -> RepairRecommendationResult: ...


class MetadataRagEngine(Protocol):
    def query(self, request: MetadataRagQueryRequest) -> MetadataRagQueryResult: ...
