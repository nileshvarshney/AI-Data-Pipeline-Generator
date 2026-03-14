from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PipelineArtifactBundle,
    PipelineArtifact,
    PipelineArtifactFile,
    PipelinePlan,
    PipelinePlanReviewEvent,
    PipelineJobExecution,
    PipelinePlanComparisonResult,
    PipelinePlanComparisonSession,
    PipelineRequirementIntake,
    PipelineProject,
    PipelineVersion,
    User,
    Workspace,
    WorkspaceAllowedModel,
    WorkspaceSetting,
)
from app.db.session import get_db
from app.schemas.pipeline import (
    PipelineArtifactBundleOut,
    PipelineArtifactFileOut,
    PipelineArtifactGenerateIn,
    PipelineArtifactGenerateSubmitIn,
    PipelineProjectCreateIn,
    PipelineJobOut,
    PipelineProjectDetailOut,
    PipelineProjectOut,
    PipelineCompareRunIn,
    PipelineCompareSelectFinalIn,
    PipelineCompareSessionOut,
    PipelineCompareResultOut,
    PipelinePlanGenerateIn,
    PipelinePlanOut,
    PipelinePlanReviewOut,
    PipelinePlanReviewRegenerateIn,
    PipelinePlanReviewUpdateIn,
    PipelinePlanReviewEventOut,
    PipelinePlanSubmitIn,
    PipelinePlanStructuredOut,
    PipelineVersionApproveIn,
    PipelineVersionOut,
    PromptTemplateCreateIn,
    PromptTemplateOut,
    RequirementIntakeIn,
    RequirementIntakeListOut,
    RequirementIntakeOut,
    RequirementIntakeSummaryOut,
)
from app.services.audit import write_audit_log
from app.services.prompt_templates import (
    PromptTemplateCreate,
    RequirementIntakeCreate,
    prompt_template_service,
)
from app.services.pipeline_planning import PipelinePlanGenerate, pipeline_planning_service
from app.services.artifact_generation import ArtifactGenerateRequest, artifact_generation_service
from app.services.pipeline_jobs import PipelineJobCreate, pipeline_job_service

router = APIRouter(prefix="/pipeline-generator", tags=["pipeline-generator"])
pipeline_read_required = Depends(require_permissions({"pipeline.read"}))
pipeline_write_required = Depends(require_permissions({"pipeline.write"}))
DEPLOYMENT_MODE_KEY = "deployment_mode"
DEFAULT_DEPLOYMENT_MODE = "platform-managed"


def _template_out(row) -> PromptTemplateOut:  # noqa: ANN001
    return PromptTemplateOut(
        id=str(row.id),
        name=row.name,
        template_kind=row.template_kind,
        version=row.version,
        template_text=row.template_text,
        variables_schema=row.variables_schema_json or {},
        changelog=row.changelog,
        capability_tags=row.capability_tags,
        enterprise_approved_flag=row.enterprise_approved_flag,
        is_active=row.is_active,
        metadata=row.metadata_json or {},
        created_at=row.created_at,
    )


def _parse_uuid(raw: str, *, field: str) -> UUID:
    try:
        return UUID(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid_uuid:{field}") from exc


@router.get(
    "/prompt-templates",
    response_model=list[PromptTemplateOut],
    dependencies=[pipeline_read_required],
)
def list_prompt_templates(
    name: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[PromptTemplateOut]:
    rows = prompt_template_service.list_templates(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        name=name,
    )
    return [_template_out(row) for row in rows]


@router.post(
    "/prompt-templates",
    response_model=PromptTemplateOut,
    dependencies=[pipeline_write_required],
)
def create_prompt_template(
    payload: PromptTemplateCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PromptTemplateOut:
    created = prompt_template_service.create_template_version(
        db,
        PromptTemplateCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            name=payload.name,
            template_kind=payload.template_kind,
            template_text=payload.template_text,
            variables_schema=payload.variables_schema,
            changelog=payload.changelog,
            capability_tags=payload.capability_tags,
            enterprise_approved_flag=payload.enterprise_approved_flag,
            is_active=payload.is_active,
            metadata=payload.metadata,
        ),
    )

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.prompt_template.create_version",
        target_type="prompt_template",
        target_id=str(created.id),
        metadata={
            "template_name": created.name,
            "template_kind": created.template_kind,
            "version": created.version,
            "is_active": created.is_active,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(created)
    return _template_out(created)


@router.post(
    "/requirement-intake",
    response_model=RequirementIntakeOut,
    dependencies=[pipeline_write_required],
)
def submit_requirement_intake(
    payload: RequirementIntakeIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> RequirementIntakeOut:
    if payload.selected_provider_config_id and payload.selected_llm_model_id:
        provider = db.get(
            LLMProviderConfig,
            _parse_uuid(payload.selected_provider_config_id, field="selected_provider_config_id"),
        )
        model = db.get(
            LLMModel,
            _parse_uuid(payload.selected_llm_model_id, field="selected_llm_model_id"),
        )
        if provider is None or model is None:
            raise HTTPException(status_code=404, detail="selected_provider_or_model_not_found")
        if provider.tenant_id != user.tenant_id or provider.workspace_id != workspace.id:
            raise HTTPException(status_code=403, detail="selected_provider_access_denied")
        if model.provider_config_id != provider.id:
            raise HTTPException(status_code=400, detail="selected_model_provider_mismatch")

    for model_id in payload.compare_llm_model_ids:
        model = db.get(LLMModel, _parse_uuid(model_id, field="compare_llm_model_ids"))
        if model is None:
            raise HTTPException(status_code=404, detail=f"compare_model_not_found:{model_id}")

    intake = prompt_template_service.create_requirement_intake(
        db,
        RequirementIntakeCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            actor_user_id=str(user.id),
            project_name=payload.project_name,
            business_goal=payload.business_goal,
            selected_source_connection_ids=payload.selected_source_connection_ids,
            selected_tables=payload.selected_tables,
            target_platform=payload.target_platform,
            design_pattern=payload.design_pattern,
            selected_provider_config_id=payload.selected_provider_config_id,
            selected_llm_model_id=payload.selected_llm_model_id,
            compare_llm_model_ids=payload.compare_llm_model_ids,
            metadata=payload.metadata,
        ),
    )

    variables = {
        "project_name": payload.project_name,
        "business_goal": payload.business_goal,
        "selected_source_connection_ids": payload.selected_source_connection_ids,
        "selected_tables": payload.selected_tables,
        "target_platform": payload.target_platform,
        "design_pattern": payload.design_pattern,
        "selected_provider_config_id": payload.selected_provider_config_id,
        "selected_llm_model_id": payload.selected_llm_model_id,
        "compare_llm_model_ids": payload.compare_llm_model_ids,
    }

    template = prompt_template_service.resolve_template(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        name=payload.template_name,
        version=payload.template_version,
    )
    if template is None and payload.template_name == prompt_template_service.DEFAULT_TEMPLATE_NAME:
        template = prompt_template_service.ensure_default_template(
            db,
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
        )

    if template is None:
        raise HTTPException(status_code=404, detail="prompt_template_not_found")

    rendered_prompt, rendered_metadata = prompt_template_service.render_template(template, variables)
    execution = prompt_template_service.log_rendered_prompt(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        actor_user_id=str(user.id),
        intake_id=str(intake.id),
        template=template,
        rendered_prompt=rendered_prompt,
        prompt_variables=variables,
        rendered_prompt_metadata=rendered_metadata,
        metadata=payload.metadata,
    )

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.requirement_intake.submit",
        target_type="pipeline_requirement_intake",
        target_id=str(intake.id),
        metadata={
            "project_name": intake.project_name,
            "design_pattern": intake.design_pattern,
            "target_platform": intake.target_platform,
            "prompt_template_name": template.name,
            "prompt_template_version": template.version,
            "compare_model_count": len(payload.compare_llm_model_ids),
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    return RequirementIntakeOut(
        intake_id=str(intake.id),
        prompt_execution_id=str(execution.id),
        prompt_template_id=str(template.id),
        prompt_template_version=template.version,
        rendered_prompt=rendered_prompt,
        rendered_prompt_metadata=rendered_metadata,
    )


@router.get(
    "/requirement-intake",
    response_model=RequirementIntakeListOut,
    dependencies=[pipeline_read_required],
)
def list_requirement_intakes(
    limit: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> RequirementIntakeListOut:
    rows = db.scalars(
        select(PipelineRequirementIntake)
        .where(
            PipelineRequirementIntake.tenant_id == user.tenant_id,
            PipelineRequirementIntake.workspace_id == workspace.id,
        )
        .order_by(PipelineRequirementIntake.created_at.desc())
        .limit(limit)
    ).all()

    return RequirementIntakeListOut(
        items=[
            RequirementIntakeSummaryOut(
                id=str(row.id),
                project_name=row.project_name,
                design_pattern=row.design_pattern,
                target_platform=row.target_platform,
                status=row.status,
                created_at=row.created_at,
            )
            for row in rows
        ]
    )


def _compare_session_out(db: Session, session: PipelinePlanComparisonSession) -> PipelineCompareSessionOut:
    rows = db.scalars(
        select(PipelinePlanComparisonResult).where(
            PipelinePlanComparisonResult.comparison_session_id == session.id
        )
    ).all()
    provider_by_id = {
        row.id: row
        for row in db.scalars(
            select(LLMProviderConfig).where(
                LLMProviderConfig.id.in_([item.provider_config_id for item in rows if item.provider_config_id is not None])
            )
        ).all()
    }
    model_by_id = {
        row.id: row
        for row in db.scalars(
            select(LLMModel).where(LLMModel.id.in_([item.llm_model_id for item in rows if item.llm_model_id is not None]))
        ).all()
    }
    plan_by_id = {
        row.id: row
        for row in db.scalars(
            select(PipelinePlan).where(PipelinePlan.id.in_([item.pipeline_plan_id for item in rows if item.pipeline_plan_id is not None]))
        ).all()
    }

    return PipelineCompareSessionOut(
        session_id=str(session.id),
        status=session.status,
        selected_final_plan_id=str(session.selected_final_plan_id) if session.selected_final_plan_id else None,
        results=[
            PipelineCompareResultOut(
                id=str(row.id),
                pipeline_plan_id=str(row.pipeline_plan_id) if row.pipeline_plan_id else None,
                provider_config_id=str(row.provider_config_id) if row.provider_config_id else None,
                llm_model_id=str(row.llm_model_id) if row.llm_model_id else None,
                provider_name=provider_by_id[row.provider_config_id].provider_name
                if row.provider_config_id in provider_by_id
                else None,
                model_name=model_by_id[row.llm_model_id].model_name if row.llm_model_id in model_by_id else None,
                status=row.status,
                latency_ms=row.latency_ms,
                prompt_tokens=row.prompt_tokens,
                completion_tokens=row.completion_tokens,
                error_message=row.error_message,
                plan=(
                    PipelinePlanStructuredOut.model_validate(plan_by_id[row.pipeline_plan_id].plan_json)
                    if row.pipeline_plan_id in plan_by_id and isinstance(plan_by_id[row.pipeline_plan_id].plan_json, dict)
                    else None
                ),
            )
            for row in rows
        ],
    )


def _artifact_bundle_out(db: Session, bundle: PipelineArtifactBundle) -> PipelineArtifactBundleOut:
    rows = db.scalars(
        select(PipelineArtifactFile).where(PipelineArtifactFile.bundle_id == bundle.id).order_by(PipelineArtifactFile.relative_path.asc())
    ).all()
    return PipelineArtifactBundleOut(
        bundle_id=str(bundle.id),
        pipeline_plan_id=str(bundle.pipeline_plan_id),
        target_format=bundle.target_format,
        storage_backend=bundle.storage_backend,
        status=bundle.status,
        files=[
            PipelineArtifactFileOut(
                id=str(row.id),
                relative_path=row.relative_path,
                artifact_type=row.artifact_type,
                byte_size=row.byte_size,
                storage_uri=row.storage_uri,
            )
            for row in rows
        ],
    )


def _job_out(job: PipelineJobExecution) -> PipelineJobOut:
    return PipelineJobOut(
        id=str(job.id),
        job_type=job.job_type,
        status=job.status,
        progress_pct=job.progress_pct,
        retry_count=job.retry_count,
        celery_task_id=job.celery_task_id,
        started_at=job.started_at,
        finished_at=job.finished_at,
        error_message=job.error_message,
        result=job.result_json or {},
        metadata=job.metadata_json or {},
        created_at=job.created_at,
    )


def _review_event_out(event: PipelinePlanReviewEvent) -> PipelinePlanReviewEventOut:
    return PipelinePlanReviewEventOut(
        id=str(event.id),
        action_type=event.action_type,
        notes=event.notes,
        regenerated_plan_id=str(event.regenerated_plan_id) if event.regenerated_plan_id else None,
        actor_user_id=str(event.actor_user_id) if event.actor_user_id else None,
        created_at=event.created_at,
        before=event.before_json or {},
        after=event.after_json or {},
    )


def _plan_review_out(db: Session, plan: PipelinePlan) -> PipelinePlanReviewOut:
    plan_json = plan.plan_json if isinstance(plan.plan_json, dict) else {}
    events = db.scalars(
        select(PipelinePlanReviewEvent)
        .where(PipelinePlanReviewEvent.pipeline_plan_id == plan.id)
        .order_by(PipelinePlanReviewEvent.created_at.asc())
    ).all()
    return PipelinePlanReviewOut(
        pipeline_plan_id=str(plan.id),
        status=plan.status,
        assumptions=plan_json.get("assumptions", []) if isinstance(plan_json.get("assumptions"), list) else [],
        inferred_relationships=(
            plan_json.get("inferred_relationships", [])
            if isinstance(plan_json.get("inferred_relationships"), list)
            else []
        ),
        history=[_review_event_out(event) for event in events],
    )


def _project_out(project: PipelineProject) -> PipelineProjectOut:
    metadata = project.metadata_json if isinstance(project.metadata_json, dict) else {}
    deployment_mode = metadata.get("deployment_mode", DEFAULT_DEPLOYMENT_MODE)
    if deployment_mode not in {"platform-managed", "customer-managed", "hybrid"}:
        deployment_mode = DEFAULT_DEPLOYMENT_MODE
    return PipelineProjectOut(
        id=str(project.id),
        name=project.name,
        slug=project.slug,
        description=project.description,
        deployment_mode=deployment_mode,
        status=project.status,
        created_at=project.created_at,
    )


def _version_out(db: Session, version: PipelineVersion) -> PipelineVersionOut:
    provider = db.get(LLMProviderConfig, version.generated_provider_config_id) if version.generated_provider_config_id else None
    model = db.get(LLMModel, version.generated_llm_model_id) if version.generated_llm_model_id else None
    artifact_count = len(
        db.scalars(
            select(PipelineArtifact).where(PipelineArtifact.pipeline_version_id == version.id)
        ).all()
    )
    return PipelineVersionOut(
        id=str(version.id),
        project_id=str(version.project_id),
        version_number=version.version_number,
        state=version.state,
        summary=version.summary,
        change_notes=version.change_notes,
        approval_notes=version.approval_notes,
        approved_at=version.approved_at,
        pipeline_plan_id=str(version.pipeline_plan_id) if version.pipeline_plan_id else None,
        pipeline_artifact_bundle_id=(
            str(version.pipeline_artifact_bundle_id) if version.pipeline_artifact_bundle_id else None
        ),
        generated_provider_config_id=(
            str(version.generated_provider_config_id) if version.generated_provider_config_id else None
        ),
        generated_llm_model_id=str(version.generated_llm_model_id) if version.generated_llm_model_id else None,
        generated_model_name=model.model_name if model else None,
        generated_provider_name=provider.provider_name if provider else None,
        artifact_count=artifact_count,
        created_at=version.created_at,
    )


@router.post(
    "/plans",
    response_model=PipelinePlanOut,
    dependencies=[pipeline_write_required],
)
def generate_pipeline_plan(
    payload: PipelinePlanGenerateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelinePlanOut:
    try:
        result = pipeline_planning_service.generate_plan(
            db,
            PipelinePlanGenerate(
                tenant_id=str(user.tenant_id),
                workspace_id=str(workspace.id),
                actor_user_id=str(user.id),
                requirement_text=payload.requirement_text,
                requirement_intake_id=payload.requirement_intake_id,
                comparison_session_id=None,
                selected_source_connection_ids=payload.selected_source_connection_ids,
                selected_tables=payload.selected_tables,
                provider_config_id=payload.provider_config_id,
                model_name=payload.model_name,
                max_output_tokens=payload.max_output_tokens,
                metadata={
                    **payload.metadata,
                    "routing_mode": payload.routing_mode,
                    "capability_tags": payload.capability_tags,
                },
            ),
        )
    except ValueError as exc:
        detail = str(exc)
        status_code = 404 if detail.endswith("_not_found") else 400
        raise HTTPException(status_code=status_code, detail=detail) from exc

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.plan.generate",
        target_type="pipeline_plan",
        target_id=str(result.plan.id),
        metadata={
            "requirement_intake_id": payload.requirement_intake_id,
            "provider_config_id": str(result.plan.provider_config_id) if result.plan.provider_config_id else None,
            "llm_model_id": str(result.plan.llm_model_id) if result.plan.llm_model_id else None,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(result.plan)

    return PipelinePlanOut(
        id=str(result.plan.id),
        requirement_intake_id=(
            str(result.plan.requirement_intake_id) if result.plan.requirement_intake_id else None
        ),
        prompt_execution_id=str(result.plan.prompt_execution_id) if result.plan.prompt_execution_id else None,
        provider_config_id=str(result.plan.provider_config_id) if result.plan.provider_config_id else None,
        llm_model_id=str(result.plan.llm_model_id) if result.plan.llm_model_id else None,
        status=result.plan.status,
        plan=PipelinePlanStructuredOut.model_validate(result.plan.plan_json),
    )


@router.get(
    "/plans/{plan_id}/review",
    response_model=PipelinePlanReviewOut,
    dependencies=[pipeline_read_required],
)
def get_pipeline_plan_review(
    plan_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelinePlanReviewOut:
    plan = db.get(PipelinePlan, _parse_uuid(plan_id, field="plan_id"))
    if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_plan_not_found")
    return _plan_review_out(db, plan)


@router.put(
    "/plans/{plan_id}/review",
    response_model=PipelinePlanReviewOut,
    dependencies=[pipeline_write_required],
)
def update_pipeline_plan_review(
    plan_id: str,
    payload: PipelinePlanReviewUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelinePlanReviewOut:
    plan = db.get(PipelinePlan, _parse_uuid(plan_id, field="plan_id"))
    if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_plan_not_found")

    plan_json = dict(plan.plan_json) if isinstance(plan.plan_json, dict) else {}
    before = {
        "assumptions": plan_json.get("assumptions", []),
        "inferred_relationships": plan_json.get("inferred_relationships", []),
    }
    plan_json["assumptions"] = payload.assumptions
    plan_json["inferred_relationships"] = payload.inferred_relationships
    plan.plan_json = plan_json
    plan.status = "reviewed"
    plan.metadata_json = {
        **(plan.metadata_json or {}),
        "review_state": "edited",
    }
    db.add(
        PipelinePlanReviewEvent(
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            pipeline_plan_id=plan.id,
            actor_user_id=user.id,
            action_type="edit",
            before_json=before,
            after_json={
                "assumptions": payload.assumptions,
                "inferred_relationships": payload.inferred_relationships,
            },
            notes=payload.notes,
        )
    )
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.plan.review.edit",
        target_type="pipeline_plan",
        target_id=str(plan.id),
        metadata={"assumption_count": len(payload.assumptions), "relationship_count": len(payload.inferred_relationships)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(plan)
    return _plan_review_out(db, plan)


@router.post(
    "/plans/{plan_id}/review/regenerate",
    response_model=PipelinePlanOut,
    dependencies=[pipeline_write_required],
)
def regenerate_pipeline_plan_from_review(
    plan_id: str,
    payload: PipelinePlanReviewRegenerateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelinePlanOut:
    plan = db.get(PipelinePlan, _parse_uuid(plan_id, field="plan_id"))
    if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_plan_not_found")

    plan_json = plan.plan_json if isinstance(plan.plan_json, dict) else {}
    edited_assumptions = plan_json.get("assumptions", [])
    edited_relationships = plan_json.get("inferred_relationships", [])
    source_snapshot = plan.metadata_json.get("source_metadata_snapshot", {}) if isinstance(plan.metadata_json, dict) else {}
    selected_source_ids = source_snapshot.get("connections", []) if isinstance(source_snapshot, dict) else []
    selected_tables = source_snapshot.get("selected_tables", []) if isinstance(source_snapshot, dict) else []

    review_context = (
        "\n\nHuman reviewed adjustments:\n"
        f"- assumptions: {edited_assumptions}\n"
        f"- inferred_relationships: {edited_relationships}\n"
    )
    regenerate_requirement = f"{plan.requirement_text}{review_context}"
    llm_model = db.get(LLMModel, plan.llm_model_id) if plan.llm_model_id else None
    if llm_model is None and plan.provider_config_id:
        llm_model = db.scalar(
            select(LLMModel).where(
                LLMModel.provider_config_id == plan.provider_config_id,
                LLMModel.enabled.is_(True),
            )
        )

    try:
        result = pipeline_planning_service.generate_plan(
            db,
            PipelinePlanGenerate(
                tenant_id=str(user.tenant_id),
                workspace_id=str(workspace.id),
                actor_user_id=str(user.id),
                requirement_text=regenerate_requirement,
                requirement_intake_id=str(plan.requirement_intake_id) if plan.requirement_intake_id else None,
                comparison_session_id=None,
                selected_source_connection_ids=[str(item) for item in selected_source_ids],
                selected_tables=[str(item) for item in selected_tables],
                provider_config_id=str(plan.provider_config_id) if plan.provider_config_id else None,
                model_name=llm_model.model_name if llm_model else None,
                max_output_tokens=payload.max_output_tokens,
                metadata={"source": "human_review_regeneration"},
            ),
        )
    except ValueError as exc:
        detail = str(exc)
        status_code = 404 if detail.endswith("_not_found") else 400
        raise HTTPException(status_code=status_code, detail=detail) from exc

    db.add(
        PipelinePlanReviewEvent(
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            pipeline_plan_id=plan.id,
            actor_user_id=user.id,
            action_type="regenerate",
            before_json={"pipeline_plan_id": str(plan.id)},
            after_json={"pipeline_plan_id": str(result.plan.id)},
            notes=payload.notes,
            regenerated_plan_id=result.plan.id,
        )
    )
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.plan.review.regenerate",
        target_type="pipeline_plan",
        target_id=str(plan.id),
        metadata={"regenerated_plan_id": str(result.plan.id)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(result.plan)
    return PipelinePlanOut(
        id=str(result.plan.id),
        requirement_intake_id=(
            str(result.plan.requirement_intake_id) if result.plan.requirement_intake_id else None
        ),
        prompt_execution_id=str(result.plan.prompt_execution_id) if result.plan.prompt_execution_id else None,
        provider_config_id=str(result.plan.provider_config_id) if result.plan.provider_config_id else None,
        llm_model_id=str(result.plan.llm_model_id) if result.plan.llm_model_id else None,
        status=result.plan.status,
        plan=PipelinePlanStructuredOut.model_validate(result.plan.plan_json),
    )


@router.post(
    "/plans/{plan_id}/review/approve",
    response_model=PipelinePlanReviewOut,
    dependencies=[pipeline_write_required],
)
def approve_pipeline_plan_review(
    plan_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelinePlanReviewOut:
    plan = db.get(PipelinePlan, _parse_uuid(plan_id, field="plan_id"))
    if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_plan_not_found")
    plan.status = "approved"
    plan.metadata_json = {**(plan.metadata_json or {}), "review_state": "approved"}
    db.add(
        PipelinePlanReviewEvent(
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            pipeline_plan_id=plan.id,
            actor_user_id=user.id,
            action_type="approve",
            before_json={},
            after_json={"status": "approved"},
            notes=None,
        )
    )
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.plan.review.approve",
        target_type="pipeline_plan",
        target_id=str(plan.id),
        metadata={},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(plan)
    return _plan_review_out(db, plan)


@router.post(
    "/plans/submit",
    response_model=PipelineJobOut,
    dependencies=[pipeline_write_required],
)
def submit_pipeline_plan_job(
    payload: PipelinePlanSubmitIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineJobOut:
    job = pipeline_job_service.create_job(
        db,
        PipelineJobCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            actor_user_id=str(user.id),
            job_type=pipeline_job_service.JOB_TYPE_PLAN,
            input_payload={
                "tenant_id": str(user.tenant_id),
                "workspace_id": str(workspace.id),
                "actor_user_id": str(user.id),
                "requirement_text": payload.requirement_text,
                "requirement_intake_id": payload.requirement_intake_id,
                "comparison_session_id": None,
                "selected_source_connection_ids": payload.selected_source_connection_ids,
                "selected_tables": payload.selected_tables,
                "provider_config_id": payload.provider_config_id,
                "model_name": payload.model_name,
                "max_output_tokens": payload.max_output_tokens,
                "metadata": {
                    **payload.metadata,
                    "routing_mode": payload.routing_mode,
                    "capability_tags": payload.capability_tags,
                },
            },
            metadata={"request_id": getattr(request.state, "request_id", None)},
        ),
    )
    db.commit()
    db.refresh(job)

    pipeline_job_service.enqueue(db, job, force_sync=payload.run_sync)
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.plan.submit_job",
        target_type="pipeline_job_execution",
        target_id=str(job.id),
        metadata={
            "job_type": job.job_type,
            "requirement_intake_id": payload.requirement_intake_id,
            "provider_config_id": payload.provider_config_id,
            "model_name": payload.model_name,
            "run_sync": payload.run_sync,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(job)
    return _job_out(job)


@router.post(
    "/compare-runs",
    response_model=PipelineCompareSessionOut,
    dependencies=[pipeline_write_required],
)
def run_pipeline_compare(
    payload: PipelineCompareRunIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineCompareSessionOut:
    try:
        model_ids = [UUID(item) for item in payload.llm_model_ids]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_llm_model_ids") from exc
    allowed_model_ids = {
        row.llm_model_id
        for row in db.scalars(
            select(WorkspaceAllowedModel).where(WorkspaceAllowedModel.workspace_id == workspace.id)
        ).all()
    }
    models = db.scalars(
        select(LLMModel).where(
            LLMModel.id.in_(model_ids),
            LLMModel.enabled.is_(True),
        )
    ).all()
    if len(models) < 2:
        raise HTTPException(status_code=400, detail="at_least_two_enabled_models_required")

    for model in models:
        if model.id not in allowed_model_ids:
            raise HTTPException(status_code=400, detail=f"model_not_allowed:{model.id}")

    provider_by_id = {
        row.id: row
        for row in db.scalars(
            select(LLMProviderConfig).where(LLMProviderConfig.id.in_([item.provider_config_id for item in models]))
        ).all()
    }

    try:
        requirement_intake_uuid = UUID(payload.requirement_intake_id) if payload.requirement_intake_id else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_requirement_intake_id") from exc

    session = PipelinePlanComparisonSession(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        requirement_intake_id=requirement_intake_uuid,
        requirement_text=payload.requirement_text,
        status="running",
        metadata_json=payload.metadata,
    )
    db.add(session)
    db.flush()

    for model in models:
        provider = provider_by_id.get(model.provider_config_id)
        if provider is None or not provider.enabled:
            db.add(
                PipelinePlanComparisonResult(
                    comparison_session_id=session.id,
                    provider_config_id=model.provider_config_id,
                    llm_model_id=model.id,
                    status="error",
                    error_message="provider_config_not_found_or_disabled",
                )
            )
            continue

        try:
            plan_result = pipeline_planning_service.generate_plan(
                db,
                PipelinePlanGenerate(
                    tenant_id=str(user.tenant_id),
                    workspace_id=str(workspace.id),
                    actor_user_id=str(user.id),
                    requirement_text=payload.requirement_text,
                    requirement_intake_id=payload.requirement_intake_id,
                    comparison_session_id=str(session.id),
                    selected_source_connection_ids=payload.selected_source_connection_ids,
                    selected_tables=payload.selected_tables,
                    provider_config_id=str(provider.id),
                    model_name=model.model_name,
                    max_output_tokens=payload.max_output_tokens,
                    metadata={**payload.metadata, "compare_mode": True},
                ),
            )
            execution = plan_result.execution
            db.add(
                PipelinePlanComparisonResult(
                    comparison_session_id=session.id,
                    pipeline_plan_id=plan_result.plan.id,
                    provider_config_id=provider.id,
                    llm_model_id=model.id,
                    status="success",
                    latency_ms=execution.latency_ms,
                    prompt_tokens=execution.prompt_tokens,
                    completion_tokens=execution.completion_tokens,
                    metadata_json={"prompt_execution_id": str(execution.id)},
                )
            )
        except Exception as exc:  # noqa: BLE001
            db.add(
                PipelinePlanComparisonResult(
                    comparison_session_id=session.id,
                    provider_config_id=provider.id,
                    llm_model_id=model.id,
                    status="error",
                    error_message=str(exc),
                )
            )

    session.status = "completed"
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.compare_run.execute",
        target_type="pipeline_plan_comparison_session",
        target_id=str(session.id),
        metadata={"model_count": len(models)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(session)
    return _compare_session_out(db, session)


@router.put(
    "/compare-runs/{session_id}/final-plan",
    response_model=PipelineCompareSessionOut,
    dependencies=[pipeline_write_required],
)
def select_final_compare_plan(
    session_id: str,
    payload: PipelineCompareSelectFinalIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineCompareSessionOut:
    try:
        session_uuid = UUID(session_id)
        plan_uuid = UUID(payload.pipeline_plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_compare_ids") from exc

    session = db.get(PipelinePlanComparisonSession, session_uuid)
    if session is None or session.tenant_id != user.tenant_id or session.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="compare_session_not_found")
    plan = db.get(PipelinePlan, plan_uuid)
    if plan is None or plan.comparison_session_id != session.id:
        raise HTTPException(status_code=400, detail="pipeline_plan_not_in_compare_session")

    session.selected_final_plan_id = plan.id
    session.status = "finalized"
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.compare_run.select_final_plan",
        target_type="pipeline_plan_comparison_session",
        target_id=str(session.id),
        metadata={"selected_final_plan_id": str(plan.id)},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(session)
    return _compare_session_out(db, session)


@router.post(
    "/plans/{plan_id}/artifacts/generate",
    response_model=PipelineArtifactBundleOut,
    dependencies=[pipeline_write_required],
)
def generate_pipeline_artifacts(
    plan_id: str,
    payload: PipelineArtifactGenerateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineArtifactBundleOut:
    try:
        bundle = artifact_generation_service.generate(
            db,
            ArtifactGenerateRequest(
                tenant_id=str(user.tenant_id),
                workspace_id=str(workspace.id),
                actor_user_id=str(user.id),
                pipeline_plan_id=plan_id,
                target_format=payload.target_format,
                storage_backend=payload.storage_backend,
                metadata=payload.metadata,
            ),
        )
    except ValueError as exc:
        detail = str(exc)
        status_code = 404 if detail.endswith("_not_found") else 400
        raise HTTPException(status_code=status_code, detail=detail) from exc

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.artifacts.generate",
        target_type="pipeline_artifact_bundle",
        target_id=str(bundle.id),
        metadata={
            "pipeline_plan_id": plan_id,
            "target_format": payload.target_format,
            "storage_backend": payload.storage_backend,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(bundle)
    return _artifact_bundle_out(db, bundle)


@router.post(
    "/plans/{plan_id}/artifacts/submit",
    response_model=PipelineJobOut,
    dependencies=[pipeline_write_required],
)
def submit_pipeline_artifact_job(
    plan_id: str,
    payload: PipelineArtifactGenerateSubmitIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineJobOut:
    plan = db.get(PipelinePlan, _parse_uuid(plan_id, field="plan_id"))
    if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_plan_not_found")

    job = pipeline_job_service.create_job(
        db,
        PipelineJobCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            actor_user_id=str(user.id),
            job_type=pipeline_job_service.JOB_TYPE_ARTIFACT,
            input_payload={
                "tenant_id": str(user.tenant_id),
                "workspace_id": str(workspace.id),
                "actor_user_id": str(user.id),
                "pipeline_plan_id": plan_id,
                "target_format": payload.target_format,
                "storage_backend": payload.storage_backend,
                "metadata": payload.metadata,
            },
            metadata={"request_id": getattr(request.state, "request_id", None)},
        ),
    )
    db.commit()
    db.refresh(job)

    pipeline_job_service.enqueue(db, job, force_sync=payload.run_sync)
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.artifacts.submit_job",
        target_type="pipeline_job_execution",
        target_id=str(job.id),
        metadata={
            "pipeline_plan_id": plan_id,
            "target_format": payload.target_format,
            "storage_backend": payload.storage_backend,
            "run_sync": payload.run_sync,
        },
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(job)
    return _job_out(job)


@router.get(
    "/jobs/{job_id}",
    response_model=PipelineJobOut,
    dependencies=[pipeline_read_required],
)
def get_pipeline_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineJobOut:
    job = db.get(PipelineJobExecution, _parse_uuid(job_id, field="job_id"))
    if job is None or job.tenant_id != user.tenant_id or job.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_job_not_found")
    return _job_out(job)


@router.get(
    "/artifact-bundles/{bundle_id}",
    response_model=PipelineArtifactBundleOut,
    dependencies=[pipeline_read_required],
)
def get_pipeline_artifact_bundle(
    bundle_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineArtifactBundleOut:
    try:
        bundle_uuid = UUID(bundle_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_bundle_id") from exc
    bundle = db.get(PipelineArtifactBundle, bundle_uuid)
    if bundle is None or bundle.tenant_id != user.tenant_id or bundle.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="artifact_bundle_not_found")
    return _artifact_bundle_out(db, bundle)


@router.get(
    "/projects",
    response_model=list[PipelineProjectOut],
    dependencies=[pipeline_read_required],
)
def list_pipeline_projects(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[PipelineProjectOut]:
    rows = db.scalars(
        select(PipelineProject)
        .where(PipelineProject.tenant_id == user.tenant_id, PipelineProject.workspace_id == workspace.id)
        .order_by(PipelineProject.created_at.desc())
    ).all()
    return [_project_out(row) for row in rows]


@router.post(
    "/projects",
    response_model=PipelineProjectDetailOut,
    dependencies=[pipeline_write_required],
)
def create_pipeline_project(
    payload: PipelineProjectCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineProjectDetailOut:
    deployment_mode = payload.deployment_mode
    if deployment_mode is None:
        deployment_setting = db.scalar(
            select(WorkspaceSetting).where(
                WorkspaceSetting.workspace_id == workspace.id,
                WorkspaceSetting.key == DEPLOYMENT_MODE_KEY,
            )
        )
        if deployment_setting and isinstance(deployment_setting.value_json, dict):
            maybe_mode = deployment_setting.value_json.get("mode")
            if maybe_mode in {"platform-managed", "customer-managed", "hybrid"}:
                deployment_mode = maybe_mode
    if deployment_mode is None:
        deployment_mode = DEFAULT_DEPLOYMENT_MODE

    project = PipelineProject(
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name=payload.name,
        slug=payload.slug.strip().lower(),
        description=payload.description,
        status="active",
        metadata_json={
            "deployment_mode": deployment_mode,
            "control_plane": "aidpg-platform",
            "execution_plane": "external_or_customer_runtime",
        },
    )
    db.add(project)
    db.flush()

    plan = None
    if payload.pipeline_plan_id:
        plan = db.get(PipelinePlan, _parse_uuid(payload.pipeline_plan_id, field="pipeline_plan_id"))
        if plan is None or plan.tenant_id != user.tenant_id or plan.workspace_id != workspace.id:
            raise HTTPException(status_code=404, detail="pipeline_plan_not_found")

    bundle = None
    if payload.pipeline_artifact_bundle_id:
        bundle = db.get(
            PipelineArtifactBundle,
            _parse_uuid(payload.pipeline_artifact_bundle_id, field="pipeline_artifact_bundle_id"),
        )
        if bundle is None or bundle.tenant_id != user.tenant_id or bundle.workspace_id != workspace.id:
            raise HTTPException(status_code=404, detail="pipeline_artifact_bundle_not_found")

    summary = None
    if plan and isinstance(plan.plan_json, dict):
        summary = plan.plan_json.get("summary")

    state = payload.state
    approved_at = None
    approved_by_user_id = None
    if state == "approved":
        approved_at = datetime.now(UTC).isoformat()
        approved_by_user_id = user.id

    version = PipelineVersion(
        project_id=project.id,
        generated_by_user_id=user.id,
        approved_by_user_id=approved_by_user_id,
        pipeline_plan_id=plan.id if plan else None,
        pipeline_artifact_bundle_id=bundle.id if bundle else None,
        generated_provider_config_id=plan.provider_config_id if plan else None,
        generated_llm_model_id=plan.llm_model_id if plan else None,
        version_number=1,
        state=state,
        summary=summary if isinstance(summary, str) else None,
        change_notes=payload.change_notes,
        approved_at=approved_at,
        metadata_json={},
    )
    db.add(version)
    db.flush()

    if bundle is not None:
        files = db.scalars(
            select(PipelineArtifactFile).where(PipelineArtifactFile.bundle_id == bundle.id)
        ).all()
        for file in files:
            db.add(
                PipelineArtifact(
                    pipeline_version_id=version.id,
                    relative_path=file.relative_path,
                    artifact_type=file.artifact_type,
                    content_text=file.content_text,
                    byte_size=file.byte_size,
                    storage_uri=file.storage_uri,
                    metadata_json=file.metadata_json or {},
                )
            )

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.project.create",
        target_type="pipeline_project",
        target_id=str(project.id),
        metadata={"version_id": str(version.id), "state": state, "deployment_mode": deployment_mode},
        request_id=getattr(request.state, "request_id", None),
    )
    if state == "approved":
        write_audit_log(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            actor_user_id=user.id,
            action_type="pipeline.version.approve",
            target_type="pipeline_version",
            target_id=str(version.id),
            metadata={"project_id": str(project.id), "approval_notes": payload.change_notes},
            request_id=getattr(request.state, "request_id", None),
        )

    db.commit()
    db.refresh(project)
    db.refresh(version)
    return PipelineProjectDetailOut(project=_project_out(project), latest_version=_version_out(db, version))


@router.get(
    "/projects/{project_id}",
    response_model=PipelineProjectDetailOut,
    dependencies=[pipeline_read_required],
)
def get_pipeline_project_detail(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineProjectDetailOut:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    latest = db.scalar(
        select(PipelineVersion)
        .where(PipelineVersion.project_id == project.id)
        .order_by(PipelineVersion.version_number.desc())
    )
    return PipelineProjectDetailOut(
        project=_project_out(project),
        latest_version=_version_out(db, latest) if latest else None,
    )


@router.get(
    "/projects/{project_id}/versions",
    response_model=list[PipelineVersionOut],
    dependencies=[pipeline_read_required],
)
def list_pipeline_project_versions(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[PipelineVersionOut]:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    rows = db.scalars(
        select(PipelineVersion)
        .where(PipelineVersion.project_id == project.id)
        .order_by(PipelineVersion.version_number.desc())
    ).all()
    return [_version_out(db, row) for row in rows]


@router.post(
    "/projects/{project_id}/versions/{version_id}/approve",
    response_model=PipelineVersionOut,
    dependencies=[pipeline_write_required],
)
def approve_pipeline_version(
    project_id: str,
    version_id: str,
    payload: PipelineVersionApproveIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> PipelineVersionOut:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    version = db.get(PipelineVersion, _parse_uuid(version_id, field="version_id"))
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="pipeline_version_not_found")

    if version.state == "approved":
        return _version_out(db, version)

    version.state = "approved"
    version.approved_by_user_id = user.id
    version.approved_at = datetime.now(UTC).isoformat()
    version.approval_notes = payload.approval_notes
    db.flush()

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="pipeline.version.approve",
        target_type="pipeline_version",
        target_id=str(version.id),
        metadata={"project_id": str(project.id), "approval_notes": payload.approval_notes},
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(version)
    return _version_out(db, version)


@router.get(
    "/projects/{project_id}/versions/{version_id}/artifacts",
    response_model=list[PipelineArtifactFileOut],
    dependencies=[pipeline_read_required],
)
def list_pipeline_version_artifacts(
    project_id: str,
    version_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[PipelineArtifactFileOut]:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    version = db.get(PipelineVersion, _parse_uuid(version_id, field="version_id"))
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="pipeline_version_not_found")

    rows = db.scalars(
        select(PipelineArtifact)
        .where(PipelineArtifact.pipeline_version_id == version.id)
        .order_by(PipelineArtifact.relative_path.asc())
    ).all()
    return [
        PipelineArtifactFileOut(
            id=str(row.id),
            relative_path=row.relative_path,
            artifact_type=row.artifact_type,
            byte_size=row.byte_size,
            storage_uri=row.storage_uri,
        )
        for row in rows
    ]


@router.get(
    "/projects/{project_id}/versions/{version_id}/artifacts/{artifact_id}",
    dependencies=[pipeline_read_required],
)
def get_pipeline_version_artifact_content(
    project_id: str,
    version_id: str,
    artifact_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> dict:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    version = db.get(PipelineVersion, _parse_uuid(version_id, field="version_id"))
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="pipeline_version_not_found")
    artifact = db.get(PipelineArtifact, _parse_uuid(artifact_id, field="artifact_id"))
    if artifact is None or artifact.pipeline_version_id != version.id:
        raise HTTPException(status_code=404, detail="pipeline_artifact_not_found")
    return {
        "id": str(artifact.id),
        "relative_path": artifact.relative_path,
        "artifact_type": artifact.artifact_type,
        "content_text": artifact.content_text or "",
        "byte_size": artifact.byte_size,
        "storage_uri": artifact.storage_uri,
    }


@router.get(
    "/projects/{project_id}/versions/{version_id}/export",
    dependencies=[pipeline_read_required],
)
def export_pipeline_version_artifacts_zip(
    project_id: str,
    version_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> StreamingResponse:
    project = db.get(PipelineProject, _parse_uuid(project_id, field="project_id"))
    if project is None or project.tenant_id != user.tenant_id or project.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="pipeline_project_not_found")
    version = db.get(PipelineVersion, _parse_uuid(version_id, field="version_id"))
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="pipeline_version_not_found")

    artifacts = db.scalars(
        select(PipelineArtifact)
        .where(PipelineArtifact.pipeline_version_id == version.id)
        .order_by(PipelineArtifact.relative_path.asc())
    ).all()

    root_dir = f"{project.slug}_v{version.version_number}"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for artifact in artifacts:
            archive.writestr(
                f"{root_dir}/{artifact.relative_path}",
                artifact.content_text or "",
            )

        metadata_payload = {
            "project": {
                "id": str(project.id),
                "name": project.name,
                "slug": project.slug,
                "deployment_mode": (
                    (project.metadata_json or {}).get("deployment_mode")
                    if isinstance(project.metadata_json, dict)
                    else DEFAULT_DEPLOYMENT_MODE
                ),
            },
            "version": {
                "id": str(version.id),
                "version_number": version.version_number,
                "state": version.state,
                "approved_at": version.approved_at,
                "generated_provider_config_id": str(version.generated_provider_config_id) if version.generated_provider_config_id else None,
                "generated_llm_model_id": str(version.generated_llm_model_id) if version.generated_llm_model_id else None,
            },
            "plane_separation": {
                "control_plane": "AI Data Pipeline Generator (planning, governance, generation)",
                "execution_plane": "Customer or external runtime for data jobs/transforms",
                "runtime_coupling": "Generated artifacts are runtime-agnostic and not tightly coupled to platform execution.",
            },
            "artifact_count": len(artifacts),
            "exported_at": datetime.now(UTC).isoformat(),
        }
        archive.writestr(
            f"{root_dir}/metadata/export_metadata.json",
            json.dumps(metadata_payload, indent=2),
        )
        archive.writestr(
            f"{root_dir}/docs/EXPORT_README.md",
            (
                "# Export Notes\n\n"
                "This ZIP contains generated pipeline artifacts and metadata for demo/review.\n\n"
                "Control plane and execution plane are intentionally separated. "
                "Artifacts can run in customer-managed or external runtimes."
            ),
        )

    buffer.seek(0)
    filename = f"{project.slug}_v{version.version_number}.zip"
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
