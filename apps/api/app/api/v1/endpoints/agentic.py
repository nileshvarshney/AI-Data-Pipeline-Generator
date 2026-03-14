from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.agentic.contracts import SchemaSnapshot
from app.db.models import User, Workspace
from app.db.session import get_db
from app.schemas.agentic import (
    AgenticExtensionsOut,
    MetadataRagQueryIn,
    MetadataRagQueryOut,
    RepairRecommendIn,
    RepairRecommendOut,
    RootCauseAnalyzeIn,
    RootCauseAnalyzeOut,
    SchemaDriftDetectIn,
    SchemaDriftDetectOut,
    SchemaSnapshotIn,
)
from app.services.agentic_hooks import agentic_hooks_service

router = APIRouter(prefix="/agentic", tags=["agentic"])
workspace_read_required = Depends(require_permissions({"workspace.read"}))

def _to_snapshot(snapshot: SchemaSnapshotIn) -> SchemaSnapshot:
    return SchemaSnapshot(
        source_connection_id=snapshot.source_connection_id,
        tables=snapshot.tables,
        captured_at=snapshot.captured_at,
        metadata=snapshot.metadata,
    )


@router.get(
    "/extensions",
    response_model=AgenticExtensionsOut,
    dependencies=[workspace_read_required],
)
def get_agentic_extensions() -> AgenticExtensionsOut:
    capabilities = agentic_hooks_service.capabilities()
    return AgenticExtensionsOut(providers=capabilities["providers"])


@router.post(
    "/schema-drift/detect",
    response_model=SchemaDriftDetectOut,
    dependencies=[workspace_read_required],
)
def detect_schema_drift(
    payload: SchemaDriftDetectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SchemaDriftDetectOut:
    baseline = payload.baseline
    current = payload.current
    if baseline.source_connection_id and not baseline.tables:
        snapshot = agentic_hooks_service.build_snapshot_from_connection(
            db,
            source_connection_id=baseline.source_connection_id,
        )
        baseline = SchemaSnapshotIn(
            source_connection_id=snapshot.source_connection_id,
            tables=snapshot.tables,
            captured_at=snapshot.captured_at,
            metadata=snapshot.metadata,
        )
    if current.source_connection_id and not current.tables:
        snapshot = agentic_hooks_service.build_snapshot_from_connection(
            db,
            source_connection_id=current.source_connection_id,
        )
        current = SchemaSnapshotIn(
            source_connection_id=snapshot.source_connection_id,
            tables=snapshot.tables,
            captured_at=snapshot.captured_at,
            metadata=snapshot.metadata,
        )

    result = agentic_hooks_service.detect_schema_drift(
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        baseline=_to_snapshot(baseline),
        current=_to_snapshot(current),
        metadata=payload.metadata,
    )
    return SchemaDriftDetectOut(
        status=result.status,
        summary=result.summary,
        drift_events=result.drift_events,
        metadata=result.metadata,
    )


@router.post(
    "/root-cause/analyze",
    response_model=RootCauseAnalyzeOut,
    dependencies=[workspace_read_required],
)
def analyze_root_cause(
    payload: RootCauseAnalyzeIn,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> RootCauseAnalyzeOut:
    result = agentic_hooks_service.analyze_root_cause(
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        incident_summary=payload.incident_summary,
        context=payload.context,
    )
    return RootCauseAnalyzeOut(
        status=result.status,
        summary=result.summary,
        probable_causes=result.probable_causes,
        metadata=result.metadata,
    )


@router.post(
    "/repair/recommendations",
    response_model=RepairRecommendOut,
    dependencies=[workspace_read_required],
)
def recommend_repairs(
    payload: RepairRecommendIn,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> RepairRecommendOut:
    result = agentic_hooks_service.recommend_repairs(
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        issue_summary=payload.issue_summary,
        context=payload.context,
    )
    return RepairRecommendOut(
        status=result.status,
        recommendations=result.recommendations,
        metadata=result.metadata,
    )


@router.post(
    "/metadata-rag/query",
    response_model=MetadataRagQueryOut,
    dependencies=[workspace_read_required],
)
def query_metadata_rag(
    payload: MetadataRagQueryIn,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> MetadataRagQueryOut:
    result = agentic_hooks_service.query_metadata_rag(
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        query=payload.query,
        top_k=payload.top_k,
        filters=payload.filters,
    )
    return MetadataRagQueryOut(status=result.status, hits=result.hits, metadata=result.metadata)
