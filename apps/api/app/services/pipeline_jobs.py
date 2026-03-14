from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import PipelineJobExecution
from app.jobs.tasks import run_artifact_generation_job, run_pipeline_planning_job
from app.services.artifact_generation import ArtifactGenerateRequest, artifact_generation_service
from app.services.pipeline_planning import PipelinePlanGenerate, pipeline_planning_service


@dataclass(slots=True)
class PipelineJobCreate:
    tenant_id: str
    workspace_id: str
    actor_user_id: str | None
    job_type: str
    input_payload: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


class PipelineJobService:
    JOB_TYPE_PLAN = "pipeline_planning"
    JOB_TYPE_ARTIFACT = "artifact_generation"

    @staticmethod
    def _utc_iso() -> str:
        return datetime.now(UTC).isoformat()

    def create_job(self, db: Session, payload: PipelineJobCreate) -> PipelineJobExecution:
        job = PipelineJobExecution(
            tenant_id=UUID(payload.tenant_id),
            workspace_id=UUID(payload.workspace_id),
            actor_user_id=UUID(payload.actor_user_id) if payload.actor_user_id else None,
            job_type=payload.job_type,
            status="queued",
            progress_pct=0,
            retry_count=0,
            input_json=payload.input_payload,
            metadata_json=payload.metadata,
        )
        db.add(job)
        db.flush()
        return job

    def enqueue(self, db: Session, job: PipelineJobExecution, *, force_sync: bool = False) -> PipelineJobExecution:
        if force_sync:
            if job.job_type == self.JOB_TYPE_PLAN:
                return self._run_plan_sync(db, job)
            if job.job_type == self.JOB_TYPE_ARTIFACT:
                return self._run_artifact_sync(db, job)
            raise ValueError("unsupported_job_type")

        if job.job_type == self.JOB_TYPE_PLAN:
            task = run_pipeline_planning_job
        elif job.job_type == self.JOB_TYPE_ARTIFACT:
            task = run_artifact_generation_job
        else:
            raise ValueError("unsupported_job_type")

        if force_sync:
            task_result = task.apply(args=[str(job.id)])
        else:
            task_result = task.delay(str(job.id))

        job.celery_task_id = task_result.id
        db.flush()
        return job

    def _run_plan_sync(self, db: Session, job: PipelineJobExecution) -> PipelineJobExecution:
        payload = job.input_json if isinstance(job.input_json, dict) else {}
        job.status = "running"
        job.started_at = job.started_at or self._utc_iso()
        job.progress_pct = 20
        db.flush()
        try:
            result = pipeline_planning_service.generate_plan(db, PipelinePlanGenerate(**payload))
            job.status = "succeeded"
            job.progress_pct = 100
            job.finished_at = self._utc_iso()
            job.error_message = None
            job.result_json = {
                "pipeline_plan_id": str(result.plan.id),
                "prompt_execution_id": str(result.execution.id),
                "provider_config_id": str(result.plan.provider_config_id) if result.plan.provider_config_id else None,
                "llm_model_id": str(result.plan.llm_model_id) if result.plan.llm_model_id else None,
                "status": result.plan.status,
                "plan": result.structured.model_dump(mode="json"),
            }
        except Exception as exc:  # noqa: BLE001
            job.status = "failed"
            job.finished_at = self._utc_iso()
            job.error_message = str(exc)
            job.result_json = {}
        db.flush()
        return job

    def _run_artifact_sync(self, db: Session, job: PipelineJobExecution) -> PipelineJobExecution:
        payload = job.input_json if isinstance(job.input_json, dict) else {}
        job.status = "running"
        job.started_at = job.started_at or self._utc_iso()
        job.progress_pct = 25
        db.flush()
        try:
            bundle = artifact_generation_service.generate(db, ArtifactGenerateRequest(**payload))
            job.status = "succeeded"
            job.progress_pct = 100
            job.finished_at = self._utc_iso()
            job.error_message = None
            job.result_json = {
                "bundle_id": str(bundle.id),
                "pipeline_plan_id": str(bundle.pipeline_plan_id),
                "target_format": bundle.target_format,
                "storage_backend": bundle.storage_backend,
                "status": bundle.status,
            }
        except Exception as exc:  # noqa: BLE001
            job.status = "failed"
            job.finished_at = self._utc_iso()
            job.error_message = str(exc)
            job.result_json = {}
        db.flush()
        return job


pipeline_job_service = PipelineJobService()
