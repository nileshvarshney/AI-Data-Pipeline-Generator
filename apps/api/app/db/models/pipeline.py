from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PipelineProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_projects"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_pipeline_project_workspace_name"),
        UniqueConstraint("workspace_id", "slug", name="uq_pipeline_project_workspace_slug"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_pipeline_project_version_number"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("pipeline_projects.id", ondelete="CASCADE"), nullable=False)
    generated_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_plans.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_artifact_bundle_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_artifact_bundles.id", ondelete="SET NULL"), nullable=True
    )
    generated_provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    generated_llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    change_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_artifacts"
    __table_args__ = (
        UniqueConstraint("pipeline_version_id", "relative_path", name="uq_pipeline_version_artifact_path"),
    )

    pipeline_version_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_versions.id", ondelete="CASCADE"), nullable=False
    )
    relative_path: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(80), nullable=False)
    content_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_runs"

    project_id: Mapped[str] = mapped_column(ForeignKey("pipeline_projects.id", ondelete="CASCADE"), nullable=False)
    pipeline_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_versions.id", ondelete="SET NULL"), nullable=True
    )
    started_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineJobExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_job_executions"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    celery_task_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    input_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelinePlanReviewEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_plan_review_events"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    pipeline_plan_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_plans.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    before_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    regenerated_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_plans.id", ondelete="SET NULL"), nullable=True
    )
