export type AuthTokenResponse = {
  access_token: string;
  token_type: string;
  workspace_id: string;
};

export type Workspace = {
  id: string;
  name: string;
  slug: string;
};

export type DeploymentMode = 'platform-managed' | 'customer-managed' | 'hybrid';

export type MeResponse = {
  user: {
    id: string;
    email: string;
    full_name: string | null;
    tenant_id: string;
  };
  workspace: Workspace;
  role: string;
  permissions: string[];
};

export type AuditLog = {
  id: string;
  created_at: string;
  action_type: string;
  target_type: string | null;
  target_id: string | null;
  actor_user_id: string | null;
  actor_email: string | null;
  workspace_id: string | null;
  workspace_name: string | null;
  metadata: Record<string, unknown>;
  request_id: string | null;
};

export type AuditLogListResponse = {
  items: AuditLog[];
  total: number;
};

export type WorkspaceSetting = {
  id: string;
  key: string;
  value_json: Record<string, unknown>;
};

export type FeatureFlag = {
  id: string;
  key: string;
  description: string | null;
  scope: 'tenant' | 'workspace';
  workspace_id: string | null;
  is_enabled: boolean;
};

export type AdminSettingsResponse = {
  feature_flags: FeatureFlag[];
  workspace_settings: WorkspaceSetting[];
};

export type OpenAIProviderConfig = {
  id: string;
  provider_name: string;
  enabled: boolean;
  base_url: string | null;
  timeout_seconds: number;
  retry_count: number;
  metadata: Record<string, unknown>;
};

export type OllamaProviderConfig = {
  id: string;
  provider_name: string;
  enabled: boolean;
  base_url: string | null;
  timeout_seconds: number;
  retry_count: number;
  metadata: Record<string, unknown>;
};

export type ProviderConnectionTest = {
  status: string;
  detail: string | null;
  latency_ms: number | null;
};

export type ProviderModel = {
  id: string | null;
  model_name: string;
  capability_tags: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  local_private_flag: boolean;
  enterprise_approved_flag: boolean;
  enabled: boolean;
  source: 'configured' | 'remote' | 'discovered';
};

export type RegistryModelItem = {
  llm_model_id: string;
  provider_config_id: string;
  provider_name: string;
  model_name: string;
  capability_tags: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  local_private_flag: boolean;
  enterprise_approved_flag: boolean;
  enabled: boolean;
  source: string;
};

export type RegistryProviderItem = {
  provider_config_id: string;
  provider_name: string;
  enabled: boolean;
  base_url: string | null;
  timeout_seconds: number;
  retry_count: number;
  models: RegistryModelItem[];
};

export type FallbackChainItem = {
  llm_model_id: string;
  provider_config_id: string;
  provider_name: string;
  model_name: string;
};

export type WorkspaceModelGovernance = {
  allowed_model_ids: string[];
  default_llm_model_id: string | null;
  enterprise_approved_only_mode: boolean;
  local_only_mode: boolean;
  routing_mode: 'manual' | 'auto';
  fallback_chain: FallbackChainItem[];
};

export type SourceConnection = {
  id: string;
  name: string;
  source_system_key: string;
  status: string;
  file_name: string | null;
};

export type CSVUploadResult = {
  source_connection_id: string;
  source_system: string;
  file_name: string;
  table_name: string;
  row_count: number;
  columns: Array<{
    name: string;
    data_type: string | null;
    is_nullable: boolean;
    ordinal_position: number | null;
  }>;
};

export type SourceSchema = {
  schema_name: string;
  table_name: string;
  columns: Array<{
    name: string;
    data_type: string | null;
    is_nullable: boolean;
    ordinal_position: number | null;
  }>;
};

export type SourceSchemaListOut = {
  schemas: string[];
};

export type SourceTableListOut = {
  schema_name: string;
  tables: string[];
};

export type SourceColumnListOut = {
  schema_name: string;
  table_name: string;
  columns: Array<{
    name: string;
    data_type: string | null;
    is_nullable: boolean;
    ordinal_position: number | null;
  }>;
};

export type GoogleSheetsMetadata = {
  spreadsheet_id: string;
  spreadsheet_title: string;
  tabs: string[];
};

export type SourceIntrospectResult = {
  source_connection_id: string;
  ingested_schemas: number;
  ingested_tables: number;
  ingested_columns: number;
};

export type SourceOverviewItem = {
  id: string;
  name: string;
  source_system_key: string;
  status: string;
  schema_count: number;
  table_count: number;
};

export type SourceDetail = {
  id: string;
  name: string;
  source_system_key: string;
  status: string;
  connection_config: Record<string, unknown>;
  schemas: string[];
};

export type SourceSchemaDetail = {
  source_connection_id: string;
  schema_name: string;
  tables: Array<{
    name: string;
    row_count: number | null;
    metadata: Record<string, unknown>;
  }>;
};

export type SourceTableDetail = {
  source_connection_id: string;
  schema_name: string;
  table_name: string;
  row_count: number | null;
  columns: Array<{
    name: string;
    data_type: string | null;
    is_nullable: boolean;
    ordinal_position: number | null;
    metadata?: Record<string, unknown>;
  }>;
  profile: Record<string, unknown>;
  candidate_primary_keys: Array<{
    column: string;
    score: number;
    reasons: string[];
  }>;
};

export type TableRelationships = {
  source_connection_id: string;
  schema_name: string;
  table_name: string;
  relationships: Array<{
    id: string;
    from_table: string | null;
    from_column: string;
    to_table: string | null;
    to_column: string;
    relationship_type: string;
    confidence_score: number | null;
    inference_method?: string | null;
    rationale?: string | null;
    review_status?: string;
    reviewed_by_user_id?: string | null;
    reviewed_at?: string | null;
    metadata: Record<string, unknown>;
    notes: string | null;
  }>;
};

export type RelationshipInferenceResult = {
  source_connection_id: string;
  table_count: number;
  candidate_primary_keys: number;
  candidate_foreign_keys: number;
  relationships_created: number;
};

export type SourceSampleRows = {
  schema_name: string;
  table_name: string;
  rows: Record<string, unknown>[];
};

export type SourceProfile = {
  schema_name: string;
  table_name: string;
  profile: Record<string, unknown>;
};

export type PromptTemplate = {
  id: string;
  name: string;
  template_kind: string;
  version: number;
  template_text: string;
  variables_schema: Record<string, string>;
  changelog: string | null;
  capability_tags: string[];
  enterprise_approved_flag: boolean;
  is_active: boolean;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type RequirementIntakeRequest = {
  project_name: string;
  business_goal: string;
  selected_source_connection_ids: string[];
  selected_tables: string[];
  target_platform: string;
  design_pattern: 'medallion' | 'star_schema' | 'staging_mart';
  selected_provider_config_id?: string | null;
  selected_llm_model_id?: string | null;
  compare_llm_model_ids?: string[];
  template_name?: string;
  template_version?: number;
  metadata?: Record<string, unknown>;
};

export type RequirementIntakeResult = {
  intake_id: string;
  prompt_execution_id: string | null;
  prompt_template_id: string | null;
  prompt_template_version: number | null;
  rendered_prompt: string | null;
  rendered_prompt_metadata: Record<string, unknown>;
};

export type PipelineCompareResult = {
  id: string;
  pipeline_plan_id: string | null;
  provider_config_id: string | null;
  llm_model_id: string | null;
  provider_name: string | null;
  model_name: string | null;
  status: string;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  error_message: string | null;
  plan: {
    summary: string;
    assumptions: string[];
    source_tables: string[];
    inferred_relationships: string[];
    target_modeling_approach: string;
    layer_design: Array<{ layer: string; description: string }>;
    dependency_order: string[];
    candidate_fact_tables: string[];
    candidate_dimension_tables: string[];
    data_quality_rules: string[];
    documentation_plan: string[];
  } | null;
};

export type PipelineCompareSession = {
  session_id: string;
  status: string;
  selected_final_plan_id: string | null;
  results: PipelineCompareResult[];
};

export type PipelinePlanReviewEvent = {
  id: string;
  action_type: string;
  notes: string | null;
  regenerated_plan_id: string | null;
  actor_user_id: string | null;
  created_at: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
};

export type PipelinePlanReview = {
  pipeline_plan_id: string;
  status: string;
  assumptions: string[];
  inferred_relationships: string[];
  history: PipelinePlanReviewEvent[];
};

export type PipelineJobExecution = {
  id: string;
  job_type: string;
  status: 'queued' | 'running' | 'retrying' | 'succeeded' | 'failed' | string;
  progress_pct: number;
  retry_count: number;
  celery_task_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  error_message: string | null;
  result: Record<string, unknown>;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type PromptExecutionHistoryItem = {
  id: string;
  provider: string | null;
  model: string | null;
  template_name: string | null;
  latency_ms: number | null;
  status: string;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  created_at: string;
};

export type PipelineProject = {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  deployment_mode: DeploymentMode;
  status: string;
  created_at: string;
};

export type PipelineVersion = {
  id: string;
  project_id: string;
  version_number: number;
  state: string;
  summary: string | null;
  change_notes: string | null;
  approval_notes: string | null;
  approved_at: string | null;
  pipeline_plan_id: string | null;
  pipeline_artifact_bundle_id: string | null;
  generated_provider_config_id: string | null;
  generated_llm_model_id: string | null;
  generated_model_name: string | null;
  generated_provider_name: string | null;
  artifact_count: number;
  created_at: string;
};

export type PipelineProjectDetail = {
  project: PipelineProject;
  latest_version: PipelineVersion | null;
};

export type RequirementIntakeSummary = {
  id: string;
  project_name: string;
  design_pattern: string;
  target_platform: string;
  status: string;
  created_at: string;
};
