from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class PromptTemplateCreateIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    template_kind: str = Field(default="pipeline_planning", min_length=2, max_length=80)
    template_text: str = Field(min_length=20)
    variables_schema: dict[str, str] = Field(default_factory=dict)
    changelog: str | None = None
    capability_tags: list[str] = Field(default_factory=list)
    enterprise_approved_flag: bool = False
    is_active: bool = True
    metadata: dict = Field(default_factory=dict)


class PromptTemplateOut(BaseModel):
    id: str
    name: str
    template_kind: str
    version: int
    template_text: str
    variables_schema: dict[str, str]
    changelog: str | None = None
    capability_tags: list[str] = Field(default_factory=list)
    enterprise_approved_flag: bool = False
    is_active: bool = True
    metadata: dict = Field(default_factory=dict)
    created_at: datetime


class RequirementIntakeIn(BaseModel):
    project_name: str = Field(min_length=2, max_length=160)
    business_goal: str = Field(min_length=10)
    selected_source_connection_ids: list[str] = Field(default_factory=list)
    selected_tables: list[str] = Field(default_factory=list)
    target_platform: str = Field(min_length=2, max_length=80)
    design_pattern: Literal["medallion", "star_schema", "staging_mart"]
    selected_provider_config_id: str | None = None
    selected_llm_model_id: str | None = None
    compare_llm_model_ids: list[str] = Field(default_factory=list)
    template_name: str = Field(default="pipeline.requirement_intake", min_length=3, max_length=120)
    template_version: int | None = Field(default=None, ge=1)
    metadata: dict = Field(default_factory=dict)


class RequirementIntakeOut(BaseModel):
    intake_id: str
    prompt_execution_id: str | None = None
    prompt_template_id: str | None = None
    prompt_template_version: int | None = None
    rendered_prompt: str | None = None
    rendered_prompt_metadata: dict = Field(default_factory=dict)


class RequirementIntakeSummaryOut(BaseModel):
    id: str
    project_name: str
    design_pattern: str
    target_platform: str
    status: str
    created_at: datetime


class RequirementIntakeListOut(BaseModel):
    items: list[RequirementIntakeSummaryOut]


class PipelinePlanStructuredOut(BaseModel):
    summary: str
    assumptions: list[str]
    source_tables: list[str]
    inferred_relationships: list[str]
    target_modeling_approach: str
    layer_design: list[dict[str, str]]
    dependency_order: list[str]
    candidate_fact_tables: list[str]
    candidate_dimension_tables: list[str]
    data_quality_rules: list[str]
    documentation_plan: list[str]


class PipelinePlanGenerateIn(BaseModel):
    requirement_text: str = Field(min_length=10)
    requirement_intake_id: str | None = None
    selected_source_connection_ids: list[str] = Field(default_factory=list)
    selected_tables: list[str] = Field(default_factory=list)
    provider_config_id: str | None = None
    model_name: str | None = None
    routing_mode: Literal["manual", "auto"] | None = None
    capability_tags: list[str] = Field(default_factory=list)
    max_output_tokens: int | None = Field(default=1800, ge=200, le=8000)
    metadata: dict = Field(default_factory=dict)


class PipelinePlanOut(BaseModel):
    id: str
    requirement_intake_id: str | None = None
    prompt_execution_id: str | None = None
    provider_config_id: str | None = None
    llm_model_id: str | None = None
    status: str
    plan: PipelinePlanStructuredOut


class PipelinePlanReviewEventOut(BaseModel):
    id: str
    action_type: str
    notes: str | None = None
    regenerated_plan_id: str | None = None
    actor_user_id: str | None = None
    created_at: datetime
    before: dict = Field(default_factory=dict)
    after: dict = Field(default_factory=dict)


class PipelinePlanReviewOut(BaseModel):
    pipeline_plan_id: str
    status: str
    assumptions: list[str]
    inferred_relationships: list[str]
    history: list[PipelinePlanReviewEventOut]


class PipelinePlanReviewUpdateIn(BaseModel):
    assumptions: list[str] = Field(default_factory=list)
    inferred_relationships: list[str] = Field(default_factory=list)
    notes: str | None = None


class PipelinePlanReviewRegenerateIn(BaseModel):
    notes: str | None = None
    max_output_tokens: int | None = Field(default=1800, ge=200, le=8000)


class PipelinePlanSubmitIn(PipelinePlanGenerateIn):
    run_sync: bool = False


class PipelineJobOut(BaseModel):
    id: str
    job_type: str
    status: str
    progress_pct: int
    retry_count: int
    celery_task_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error_message: str | None = None
    result: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)
    created_at: datetime


class PipelineCompareRunIn(BaseModel):
    requirement_text: str = Field(min_length=10)
    requirement_intake_id: str | None = None
    selected_source_connection_ids: list[str] = Field(default_factory=list)
    selected_tables: list[str] = Field(default_factory=list)
    llm_model_ids: list[str] = Field(min_length=2)
    max_output_tokens: int | None = Field(default=1800, ge=200, le=8000)
    metadata: dict = Field(default_factory=dict)


class PipelineCompareResultOut(BaseModel):
    id: str
    pipeline_plan_id: str | None = None
    provider_config_id: str | None = None
    llm_model_id: str | None = None
    provider_name: str | None = None
    model_name: str | None = None
    status: str
    latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error_message: str | None = None
    plan: PipelinePlanStructuredOut | None = None


class PipelineCompareSessionOut(BaseModel):
    session_id: str
    status: str
    selected_final_plan_id: str | None = None
    results: list[PipelineCompareResultOut]


class PipelineCompareSelectFinalIn(BaseModel):
    pipeline_plan_id: str


class PipelineArtifactGenerateIn(BaseModel):
    target_format: Literal[
        "postgresql_dbt",
        "generic_sql_dbt",
        "snowflake_dbt",
        "bigquery_dbt",
        "redshift_dbt",
        "databricks_dbt",
    ] = "generic_sql_dbt"
    storage_backend: Literal["local_fs"] = "local_fs"
    metadata: dict = Field(default_factory=dict)


class PipelineArtifactGenerateSubmitIn(PipelineArtifactGenerateIn):
    run_sync: bool = False


class PipelineArtifactFileOut(BaseModel):
    id: str
    relative_path: str
    artifact_type: str
    byte_size: int
    storage_uri: str | None = None


class PipelineArtifactBundleOut(BaseModel):
    bundle_id: str
    pipeline_plan_id: str
    target_format: str
    storage_backend: str
    status: str
    files: list[PipelineArtifactFileOut]


class PipelineProjectCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=180)
    description: str | None = None
    deployment_mode: Literal["platform-managed", "customer-managed", "hybrid"] | None = None
    pipeline_plan_id: str | None = None
    pipeline_artifact_bundle_id: str | None = None
    state: Literal["draft", "generated", "approved"] = "draft"
    change_notes: str | None = None


class PipelineProjectOut(BaseModel):
    id: str
    name: str
    slug: str
    description: str | None = None
    deployment_mode: Literal["platform-managed", "customer-managed", "hybrid"] = "platform-managed"
    status: str
    created_at: datetime


class PipelineVersionOut(BaseModel):
    id: str
    project_id: str
    version_number: int
    state: str
    summary: str | None = None
    change_notes: str | None = None
    approval_notes: str | None = None
    approved_at: str | None = None
    pipeline_plan_id: str | None = None
    pipeline_artifact_bundle_id: str | None = None
    generated_provider_config_id: str | None = None
    generated_llm_model_id: str | None = None
    generated_model_name: str | None = None
    generated_provider_name: str | None = None
    artifact_count: int = 0
    created_at: datetime


class PipelineProjectDetailOut(BaseModel):
    project: PipelineProjectOut
    latest_version: PipelineVersionOut | None = None


class PipelineVersionApproveIn(BaseModel):
    approval_notes: str | None = None
