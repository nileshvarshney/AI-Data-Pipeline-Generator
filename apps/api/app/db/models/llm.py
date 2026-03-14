from sqlalchemy import Boolean, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LLMProviderConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "llm_provider_configs"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "workspace_id",
            "provider_name",
            name="uq_llm_provider_config",
        ),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    secret_reference_id: Mapped[str | None] = mapped_column(
        ForeignKey("secret_references.id", ondelete="SET NULL"), nullable=True
    )
    provider_name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class LLMModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "llm_models"
    __table_args__ = (
        UniqueConstraint("provider_config_id", "model_name", name="uq_provider_model_name"),
    )

    provider_config_id: Mapped[str] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="CASCADE"), nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    capability_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_private_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enterprise_approved_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class WorkspaceAllowedModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspace_allowed_models"
    __table_args__ = (
        UniqueConstraint("workspace_id", "llm_model_id", name="uq_workspace_allowed_model"),
    )

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    llm_model_id: Mapped[str] = mapped_column(
        ForeignKey("llm_models.id", ondelete="CASCADE"), nullable=False
    )


class PromptTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("workspace_id", "name", "version", name="uq_prompt_template_version"),)

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    template_kind: Mapped[str] = mapped_column(String(80), nullable=False, default="pipeline_planning")
    template_text: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    variables_schema_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    changelog: Mapped[str | None] = mapped_column(Text, nullable=True)
    capability_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    enterprise_approved_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PromptExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "prompt_executions"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    prompt_template_id: Mapped[str | None] = mapped_column(
        ForeignKey("prompt_templates.id", ondelete="SET NULL"), nullable=True
    )
    prompt_template_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="success")
    input_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    output_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_variables_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rendered_prompt_metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineRequirementIntake(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_requirement_intakes"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    project_name: Mapped[str] = mapped_column(String(160), nullable=False)
    business_goal: Mapped[str] = mapped_column(Text, nullable=False)
    selected_source_connection_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    selected_tables: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    target_platform: Mapped[str] = mapped_column(String(80), nullable=False)
    design_pattern: Mapped[str] = mapped_column(String(80), nullable=False)
    selected_provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    selected_llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    compare_llm_model_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelinePlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_plans"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    requirement_intake_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_requirement_intakes.id", ondelete="SET NULL"), nullable=True
    )
    comparison_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_plan_comparison_sessions.id", ondelete="SET NULL"), nullable=True
    )
    prompt_execution_id: Mapped[str | None] = mapped_column(
        ForeignKey("prompt_executions.id", ondelete="SET NULL"), nullable=True
    )
    provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    requirement_text: Mapped[str] = mapped_column(Text, nullable=False)
    plan_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="generated")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelinePlanComparisonSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_plan_comparison_sessions"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    requirement_intake_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_requirement_intakes.id", ondelete="SET NULL"), nullable=True
    )
    selected_final_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "pipeline_plans.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_pipeline_compare_session_selected_final_plan",
        ),
        nullable=True,
    )
    requirement_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelinePlanComparisonResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_plan_comparison_results"
    __table_args__ = (
        UniqueConstraint("comparison_session_id", "pipeline_plan_id", name="uq_compare_session_plan"),
    )

    comparison_session_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_plan_comparison_sessions.id", ondelete="CASCADE"), nullable=False
    )
    pipeline_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_plans.id", ondelete="SET NULL"), nullable=True
    )
    provider_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_provider_configs.id", ondelete="SET NULL"), nullable=True
    )
    llm_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="success")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineArtifactBundle(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_artifact_bundles"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_plan_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_plans.id", ondelete="CASCADE"), nullable=False
    )
    target_format: Mapped[str] = mapped_column(String(80), nullable=False, default="dbt_generic_sql")
    storage_backend: Mapped[str] = mapped_column(String(80), nullable=False, default="local_fs")
    storage_prefix: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="generated")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineArtifactFile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_artifact_files"
    __table_args__ = (
        UniqueConstraint("bundle_id", "relative_path", name="uq_pipeline_artifact_bundle_path"),
    )

    bundle_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_artifact_bundles.id", ondelete="CASCADE"), nullable=False
    )
    relative_path: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(80), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
