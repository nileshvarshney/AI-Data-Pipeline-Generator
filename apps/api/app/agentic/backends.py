from __future__ import annotations

from app.agentic.contracts import (
    MetadataRagEngine,
    MetadataRagQueryRequest,
    MetadataRagQueryResult,
    RepairRecommendationRequest,
    RepairRecommendationResult,
    RepairRecommender,
    RootCauseAnalysisRequest,
    RootCauseAnalysisResult,
    RootCauseAnalyzer,
    SchemaDriftDetectionRequest,
    SchemaDriftDetectionResult,
    SchemaDriftDetector,
)


class NoOpSchemaDriftDetector(SchemaDriftDetector):
    def detect(self, request: SchemaDriftDetectionRequest) -> SchemaDriftDetectionResult:
        baseline_tables = len(request.baseline.tables)
        current_tables = len(request.current.tables)
        return SchemaDriftDetectionResult(
            status="not_configured",
            drift_events=[],
            summary="Schema drift detector is not configured; using no-op extension.",
            metadata={"baseline_table_count": baseline_tables, "current_table_count": current_tables},
        )


class NoOpRootCauseAnalyzer(RootCauseAnalyzer):
    def analyze(self, request: RootCauseAnalysisRequest) -> RootCauseAnalysisResult:
        return RootCauseAnalysisResult(
            status="not_configured",
            probable_causes=[],
            summary="Root cause analyzer is not configured; using no-op extension.",
            metadata={"incident_summary": request.incident_summary},
        )


class NoOpRepairRecommender(RepairRecommender):
    def recommend(self, request: RepairRecommendationRequest) -> RepairRecommendationResult:
        return RepairRecommendationResult(
            status="not_configured",
            recommendations=[],
            metadata={"issue_summary": request.issue_summary},
        )


class NoOpMetadataRagEngine(MetadataRagEngine):
    def query(self, request: MetadataRagQueryRequest) -> MetadataRagQueryResult:
        return MetadataRagQueryResult(
            status="not_configured",
            hits=[],
            metadata={"query": request.query, "top_k": request.top_k},
        )
