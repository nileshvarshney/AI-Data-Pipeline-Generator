from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from app.core.observability import log_event, reset_context, set_context
from app.db.models import PipelineArtifactFile, PipelineJobExecution
from app.db.session import get_session_maker
from app.jobs.celery_app import celery_app
from app.llm import setup_provider_registry
from app.services.artifact_generation import ArtifactGenerateRequest, artifact_generation_service
from app.services.pipeline_planning import PipelinePlanGenerate, pipeline_planning_service


RETRYABLE_EXCEPTIONS = (RuntimeError, TimeoutError, ConnectionError)
logger = logging.getLogger(__name__)


def _utc_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_job(job_id: str) -> UUID:
    return UUID(job_id)


@celery_app.task(bind=True, max_retries=3, name="app.jobs.tasks.run_pipeline_planning_job")
def run_pipeline_planning_job(self, job_id: str) -> dict:
    session = get_session_maker()()
    tokens = None
    try:
        setup_provider_registry()
        job = session.get(PipelineJobExecution, _parse_job(job_id))
        if job is None:
            return {"job_id": job_id, "status": "missing"}
        request_id = "-"
        if isinstance(job.metadata_json, dict):
            request_id = str(job.metadata_json.get("request_id") or "-")
        tokens = set_context(
            request_id=request_id,
            trace_id=str(self.request.id or request_id),
            correlation_id=str(job.id),
        )
        log_event(logger, "job.start", job_id=str(job.id), job_type=job.job_type)

        payload = job.input_json if isinstance(job.input_json, dict) else {}
        job.status = "running"
        job.started_at = job.started_at or _utc_iso()
        job.progress_pct = 15
        session.flush()

        try:
            result = pipeline_planning_service.generate_plan(
                session,
                PipelinePlanGenerate(**payload),
            )
            job.status = "succeeded"
            job.progress_pct = 100
            job.finished_at = _utc_iso()
            job.error_message = None
            job.result_json = {
                "pipeline_plan_id": str(result.plan.id),
                "prompt_execution_id": str(result.execution.id),
                "provider_config_id": str(result.plan.provider_config_id) if result.plan.provider_config_id else None,
                "llm_model_id": str(result.plan.llm_model_id) if result.plan.llm_model_id else None,
                "status": result.plan.status,
                "plan": result.structured.model_dump(mode="json"),
            }
            session.commit()
            return {"job_id": str(job.id), "status": job.status, "result": job.result_json}
        except Exception as exc:  # noqa: BLE001
            is_retryable = isinstance(exc, RETRYABLE_EXCEPTIONS)
            current_retry = int(self.request.retries)
            if is_retryable and current_retry < int(self.max_retries or 0):
                job.status = "retrying"
                job.retry_count = current_retry + 1
                job.error_message = str(exc)
                session.commit()
                raise self.retry(exc=exc, countdown=min(2 ** (current_retry + 1), 30))

            job.status = "failed"
            job.retry_count = current_retry
            job.finished_at = _utc_iso()
            job.error_message = str(exc)
            session.commit()
            return {"job_id": str(job.id), "status": job.status, "error": str(exc)}
    finally:
        if tokens is not None:
            reset_context(tokens)
        session.close()


@celery_app.task(bind=True, max_retries=2, name="app.jobs.tasks.run_artifact_generation_job")
def run_artifact_generation_job(self, job_id: str) -> dict:
    session = get_session_maker()()
    tokens = None
    try:
        job = session.get(PipelineJobExecution, _parse_job(job_id))
        if job is None:
            return {"job_id": job_id, "status": "missing"}
        request_id = "-"
        if isinstance(job.metadata_json, dict):
            request_id = str(job.metadata_json.get("request_id") or "-")
        tokens = set_context(
            request_id=request_id,
            trace_id=str(self.request.id or request_id),
            correlation_id=str(job.id),
        )
        log_event(logger, "job.start", job_id=str(job.id), job_type=job.job_type)

        payload = job.input_json if isinstance(job.input_json, dict) else {}
        job.status = "running"
        job.started_at = job.started_at or _utc_iso()
        job.progress_pct = 20
        session.flush()

        try:
            bundle = artifact_generation_service.generate(
                session,
                ArtifactGenerateRequest(**payload),
            )
            session.flush()
            file_count = len(
                session.scalars(
                    select(PipelineArtifactFile).where(PipelineArtifactFile.bundle_id == bundle.id)
                ).all()
            )
            job.status = "succeeded"
            job.progress_pct = 100
            job.finished_at = _utc_iso()
            job.error_message = None
            job.result_json = {
                "bundle_id": str(bundle.id),
                "pipeline_plan_id": str(bundle.pipeline_plan_id),
                "target_format": bundle.target_format,
                "storage_backend": bundle.storage_backend,
                "status": bundle.status,
                "file_count": file_count,
            }
            session.commit()
            return {"job_id": str(job.id), "status": job.status, "result": job.result_json}
        except Exception as exc:  # noqa: BLE001
            is_retryable = isinstance(exc, RETRYABLE_EXCEPTIONS)
            current_retry = int(self.request.retries)
            if is_retryable and current_retry < int(self.max_retries or 0):
                job.status = "retrying"
                job.retry_count = current_retry + 1
                job.error_message = str(exc)
                session.commit()
                raise self.retry(exc=exc, countdown=min(2 ** (current_retry + 1), 30))

            job.status = "failed"
            job.retry_count = current_retry
            job.finished_at = _utc_iso()
            job.error_message = str(exc)
            session.commit()
            return {"job_id": str(job.id), "status": job.status, "error": str(exc)}
    finally:
        if tokens is not None:
            reset_context(tokens)
        session.close()
