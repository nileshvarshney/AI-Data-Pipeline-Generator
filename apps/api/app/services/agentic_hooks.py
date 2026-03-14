from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agentic import get_agentic_extension_registry
from app.agentic.contracts import (
    MetadataRagQueryRequest,
    MetadataRagQueryResult,
    RepairRecommendationRequest,
    RepairRecommendationResult,
    RootCauseAnalysisRequest,
    RootCauseAnalysisResult,
    SchemaDriftDetectionRequest,
    SchemaDriftDetectionResult,
    SchemaSnapshot,
)
from app.db.models import SourceSchema, SourceTable


class AgenticHooksService:
    def capabilities(self) -> dict[str, Any]:
        registry = get_agentic_extension_registry()
        return {"providers": registry.capabilities()}

    def build_snapshot_from_connection(
        self,
        db: Session,
        *,
        source_connection_id: str,
    ) -> SchemaSnapshot:
        connection_uuid = UUID(source_connection_id)
        schemas = db.scalars(
            select(SourceSchema).where(SourceSchema.source_connection_id == connection_uuid)
        ).all()
        schema_by_id = {str(schema.id): schema.name for schema in schemas}
        tables = db.scalars(
            select(SourceTable).where(SourceTable.source_connection_id == connection_uuid)
        ).all()
        table_entries = [
            {
                "schema": schema_by_id.get(str(table.source_schema_id), "public"),
                "table": table.name,
                "row_count": table.row_count,
                "metadata": table.metadata_json or {},
            }
            for table in tables
        ]
        return SchemaSnapshot(
            source_connection_id=source_connection_id,
            tables=table_entries,
            captured_at=datetime.now(UTC).isoformat(),
            metadata={"source": "source_connection_snapshot"},
        )

    def detect_schema_drift(
        self,
        *,
        tenant_id: str,
        workspace_id: str,
        baseline: SchemaSnapshot,
        current: SchemaSnapshot,
        metadata: dict[str, Any] | None = None,
    ) -> SchemaDriftDetectionResult:
        registry = get_agentic_extension_registry()
        request = SchemaDriftDetectionRequest(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            baseline=baseline,
            current=current,
            metadata=metadata or {},
        )
        return registry.schema_drift_detector.detect(request)

    def analyze_root_cause(
        self,
        *,
        tenant_id: str,
        workspace_id: str,
        incident_summary: str,
        context: dict[str, Any] | None = None,
    ) -> RootCauseAnalysisResult:
        registry = get_agentic_extension_registry()
        request = RootCauseAnalysisRequest(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            incident_summary=incident_summary,
            context=context or {},
        )
        return registry.root_cause_analyzer.analyze(request)

    def recommend_repairs(
        self,
        *,
        tenant_id: str,
        workspace_id: str,
        issue_summary: str,
        context: dict[str, Any] | None = None,
    ) -> RepairRecommendationResult:
        registry = get_agentic_extension_registry()
        request = RepairRecommendationRequest(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            issue_summary=issue_summary,
            context=context or {},
        )
        return registry.repair_recommender.recommend(request)

    def query_metadata_rag(
        self,
        *,
        tenant_id: str,
        workspace_id: str,
        query: str,
        top_k: int,
        filters: dict[str, Any] | None = None,
    ) -> MetadataRagQueryResult:
        registry = get_agentic_extension_registry()
        request = MetadataRagQueryRequest(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            query=query,
            top_k=top_k,
            filters=filters or {},
        )
        return registry.metadata_rag_engine.query(request)


agentic_hooks_service = AgenticHooksService()
