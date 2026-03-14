import type {
  AdminSettingsResponse,
  AuditLogListResponse,
  AuthTokenResponse,
  DeploymentMode,
  MeResponse,
  OllamaProviderConfig,
  OpenAIProviderConfig,
  ProviderConnectionTest,
  ProviderModel,
  RegistryProviderItem,
  CSVUploadResult,
  GoogleSheetsMetadata,
  SourceConnection,
  SourceDetail,
  SourceColumnListOut,
  SourceOverviewItem,
  SourceIntrospectResult,
  SourceProfile,
  SourceSampleRows,
  SourceSchemaDetail,
  SourceSchemaListOut,
  SourceSchema,
  SourceTableDetail,
  SourceTableListOut,
  TableRelationships,
  RelationshipInferenceResult,
  PromptTemplate,
  PipelineCompareSession,
  PipelinePlanReview,
  PipelineJobExecution,
  PipelineProject,
  PipelineProjectDetail,
  PipelineVersion,
  PromptExecutionHistoryItem,
  RequirementIntakeRequest,
  RequirementIntakeResult,
  RequirementIntakeSummary,
  WorkspaceModelGovernance,
  Workspace,
} from './types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('aidpg_token');
  const headers = new Headers(init.headers ?? {});
  headers.set('Content-Type', 'application/json');
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed: ${response.status}`);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function login(email: string, password: string) {
  return apiRequest<AuthTokenResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

export function register(email: string, password: string, tenantName: string, fullName?: string) {
  return apiRequest<AuthTokenResponse>('/api/v1/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      email,
      password,
      tenant_name: tenantName,
      workspace_name: 'Default Workspace',
      full_name: fullName,
    }),
  });
}

export function logout() {
  return apiRequest<void>('/api/v1/auth/logout', { method: 'POST' });
}

export function getMe() {
  return apiRequest<MeResponse>('/api/v1/auth/me');
}

export function getWorkspaces() {
  return apiRequest<Workspace[]>('/api/v1/workspaces');
}

export function switchWorkspace(workspaceId: string) {
  return apiRequest<AuthTokenResponse>('/api/v1/auth/switch-workspace', {
    method: 'POST',
    body: JSON.stringify({ workspace_id: workspaceId }),
  });
}

export function getWorkspaceDeploymentMode() {
  return apiRequest<{ deployment_mode: DeploymentMode }>('/api/v1/workspaces/deployment-mode');
}

export function setWorkspaceDeploymentMode(deploymentMode: DeploymentMode) {
  return apiRequest<{ deployment_mode: DeploymentMode }>('/api/v1/workspaces/deployment-mode', {
    method: 'PUT',
    body: JSON.stringify({ deployment_mode: deploymentMode }),
  });
}

export function getAdminSettings() {
  return apiRequest<AdminSettingsResponse>('/api/v1/admin/settings');
}

export function upsertWorkspaceSetting(key: string, valueJson: Record<string, unknown>) {
  return apiRequest('/api/v1/admin/settings/workspace', {
    method: 'PUT',
    body: JSON.stringify({ key, value_json: valueJson }),
  });
}

export function upsertFeatureFlag(payload: {
  key: string;
  description?: string;
  is_enabled: boolean;
  scope: 'tenant' | 'workspace';
}) {
  return apiRequest('/api/v1/admin/settings/feature-flags', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function getAuditLogs(params: {
  action_type?: string;
  actor_email?: string;
  date_from?: string;
  date_to?: string;
}) {
  const search = new URLSearchParams();
  if (params.action_type) search.set('action_type', params.action_type);
  if (params.actor_email) search.set('actor_email', params.actor_email);
  if (params.date_from) search.set('date_from', params.date_from);
  if (params.date_to) search.set('date_to', params.date_to);
  const suffix = search.toString() ? `?${search.toString()}` : '';
  return apiRequest<AuditLogListResponse>(`/api/v1/admin/audit-logs${suffix}`);
}

export function listOpenAIProviderConfigs() {
  return apiRequest<OpenAIProviderConfig[]>('/api/v1/admin/providers/openai/config');
}

export function createOpenAIProviderConfig(payload: {
  enabled: boolean;
  base_url: string | null;
  timeout_seconds: number;
  retry_count: number;
  metadata?: Record<string, unknown>;
  secret_backend: 'db_encrypted' | 'env';
  secret_name: string;
  api_key?: string;
  env_key?: string;
}) {
  return apiRequest<OpenAIProviderConfig>('/api/v1/admin/providers/openai/config', {
    method: 'POST',
    body: JSON.stringify({
      provider_name: 'openai',
      metadata: {},
      ...payload,
    }),
  });
}

export function updateOpenAIProviderConfig(
  providerConfigId: string,
  payload: {
    enabled?: boolean;
    base_url?: string | null;
    timeout_seconds?: number;
    retry_count?: number;
    metadata?: Record<string, unknown>;
    rotate_secret?: boolean;
    secret_backend?: 'db_encrypted' | 'env';
    secret_name?: string;
    api_key?: string;
    env_key?: string;
  },
) {
  return apiRequest<OpenAIProviderConfig>(`/api/v1/admin/providers/openai/config/${providerConfigId}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function testOpenAIProviderConnection(providerConfigId: string) {
  return apiRequest<ProviderConnectionTest>(`/api/v1/admin/providers/openai/config/${providerConfigId}/test`, {
    method: 'POST',
  });
}

export function listOpenAIProviderModels(providerConfigId: string) {
  return apiRequest<ProviderModel[]>(
    `/api/v1/admin/providers/openai/config/${providerConfigId}/models`,
  );
}

export function listOllamaProviderConfigs() {
  return apiRequest<OllamaProviderConfig[]>('/api/v1/admin/providers/ollama/config');
}

export function createOllamaProviderConfig(payload: {
  enabled: boolean;
  base_url: string;
  timeout_seconds: number;
  retry_count: number;
  metadata?: Record<string, unknown>;
}) {
  return apiRequest<OllamaProviderConfig>('/api/v1/admin/providers/ollama/config', {
    method: 'POST',
    body: JSON.stringify({
      provider_name: 'ollama',
      metadata: {},
      ...payload,
    }),
  });
}

export function updateOllamaProviderConfig(
  providerConfigId: string,
  payload: {
    enabled?: boolean;
    base_url?: string;
    timeout_seconds?: number;
    retry_count?: number;
    metadata?: Record<string, unknown>;
  },
) {
  return apiRequest<OllamaProviderConfig>(`/api/v1/admin/providers/ollama/config/${providerConfigId}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function testOllamaProviderConnection(providerConfigId: string) {
  return apiRequest<ProviderConnectionTest>(`/api/v1/admin/providers/ollama/config/${providerConfigId}/test`, {
    method: 'POST',
  });
}

export function listOllamaProviderModels(providerConfigId: string) {
  return apiRequest<ProviderModel[]>(
    `/api/v1/admin/providers/ollama/config/${providerConfigId}/models`,
  );
}

export function listModelRegistry(includeDiscovered = false) {
  const suffix = includeDiscovered ? '?include_discovered=true' : '';
  return apiRequest<RegistryProviderItem[]>(`/api/v1/model-governance/registry${suffix}`);
}

export function getWorkspaceModelSettings() {
  return apiRequest<WorkspaceModelGovernance>('/api/v1/model-governance/workspace-settings');
}

export function setWorkspaceAllowedModels(llmModelIds: string[]) {
  return apiRequest<WorkspaceModelGovernance>('/api/v1/model-governance/workspace-settings/allowed-models', {
    method: 'PUT',
    body: JSON.stringify({ llm_model_ids: llmModelIds }),
  });
}

export function setWorkspaceDefaultModel(llmModelId: string | null) {
  return apiRequest<WorkspaceModelGovernance>('/api/v1/model-governance/workspace-settings/default-model', {
    method: 'PUT',
    body: JSON.stringify({ llm_model_id: llmModelId }),
  });
}

export function setWorkspaceFallbackChain(llmModelIds: string[]) {
  return apiRequest<WorkspaceModelGovernance>('/api/v1/model-governance/workspace-settings/fallback-chain', {
    method: 'PUT',
    body: JSON.stringify({ llm_model_ids: llmModelIds }),
  });
}

export function setWorkspaceGovernanceModes(payload: {
  enterprise_approved_only_mode: boolean;
  local_only_mode: boolean;
  routing_mode: 'manual' | 'auto';
}) {
  return apiRequest<WorkspaceModelGovernance>('/api/v1/model-governance/workspace-settings/modes', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function upsertProviderModel(
  providerConfigId: string,
  payload: {
    model_name: string;
    capability_tags?: string[];
    context_window?: number | null;
    max_output_tokens?: number | null;
    local_private_flag?: boolean;
    enterprise_approved_flag?: boolean;
    enabled?: boolean;
  },
) {
  return apiRequest(`/api/v1/model-governance/providers/${providerConfigId}/models`, {
    method: 'PUT',
    body: JSON.stringify({
      capability_tags: [],
      local_private_flag: false,
      enterprise_approved_flag: false,
      enabled: true,
      ...payload,
    }),
  });
}

export function listSourceConnections() {
  return apiRequest<SourceConnection[]>('/api/v1/sources');
}

export function listSourceOverview() {
  return apiRequest<SourceOverviewItem[]>('/api/v1/sources/overview');
}

export function getSourceDetail(connectionId: string) {
  return apiRequest<SourceDetail>(`/api/v1/sources/${connectionId}/detail`);
}

export function getSourceSchemaDetail(connectionId: string, schemaName: string) {
  return apiRequest<SourceSchemaDetail>(
    `/api/v1/sources/${connectionId}/schemas/${encodeURIComponent(schemaName)}/detail`,
  );
}

export function getSourceTableDetail(connectionId: string, schemaName: string, tableName: string) {
  return apiRequest<SourceTableDetail>(
    `/api/v1/sources/${connectionId}/tables/${encodeURIComponent(schemaName)}/${encodeURIComponent(tableName)}/detail`,
  );
}

export function getTableRelationships(connectionId: string, schemaName: string, tableName: string) {
  return apiRequest<TableRelationships>(
    `/api/v1/sources/${connectionId}/tables/${encodeURIComponent(schemaName)}/${encodeURIComponent(tableName)}/relationships`,
  );
}

export function inferSourceRelationships(connectionId: string) {
  return apiRequest<RelationshipInferenceResult>(
    `/api/v1/sources/${connectionId}/relationships/infer`,
    { method: 'POST' },
  );
}

export function updateSourceRelationship(
  connectionId: string,
  relationshipId: string,
  payload: {
    review_status?: 'pending' | 'accepted' | 'rejected';
    relationship_type?: string;
    confidence_score?: number;
    rationale?: string;
    notes?: string;
  },
) {
  return apiRequest<TableRelationships>(
    `/api/v1/sources/${connectionId}/relationships/${relationshipId}`,
    { method: 'PUT', body: JSON.stringify(payload) },
  );
}

export async function uploadCsvSource(file: File, connectionName?: string) {
  const token = localStorage.getItem('aidpg_token');
  const body = new FormData();
  body.append('file', file);
  if (connectionName) {
    body.append('connection_name', connectionName);
  }
  const response = await fetch(`${API_BASE}/api/v1/sources/csv/upload`, {
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body,
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Upload failed: ${response.status}`);
  }
  return (await response.json()) as CSVUploadResult;
}

export function getSourceSchema(connectionId: string) {
  return apiRequest<SourceSchema>(`/api/v1/sources/${connectionId}/schema`);
}

export function listSourceSchemas(connectionId: string) {
  return apiRequest<SourceSchemaListOut>(`/api/v1/sources/${connectionId}/schemas`);
}

export function listSourceTables(connectionId: string, schemaName: string) {
  return apiRequest<SourceTableListOut>(
    `/api/v1/sources/${connectionId}/tables?schema_name=${encodeURIComponent(schemaName)}`,
  );
}

export function listSourceColumns(connectionId: string, schemaName: string, tableName: string) {
  return apiRequest<SourceColumnListOut>(
    `/api/v1/sources/${connectionId}/columns?schema_name=${encodeURIComponent(schemaName)}&table_name=${encodeURIComponent(tableName)}`,
  );
}

export function createPostgresSourceConnection(payload: {
  name: string;
  host: string;
  port: number;
  database: string;
  username: string;
  ssl_mode?: string;
  connect_timeout_seconds?: number;
  secret_backend: 'db_encrypted' | 'env';
  secret_name: string;
  password?: string;
  env_key?: string;
}) {
  return apiRequest<SourceConnection>('/api/v1/sources/postgres/connections', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function createGoogleSheetsSourceConnection(payload: {
  name: string;
  spreadsheet_id?: string;
  secret_backend: 'db_encrypted' | 'env';
  secret_name: string;
  service_account_json?: string;
  env_key?: string;
}) {
  return apiRequest<SourceConnection>('/api/v1/sources/google-sheets/connections', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function testSourceConnection(connectionId: string) {
  return apiRequest<{ status: string; detail: string | null; latency_ms: number | null }>(
    `/api/v1/sources/${connectionId}/test`,
    { method: 'POST' },
  );
}

export function introspectSourceConnection(
  connectionId: string,
  payload: { include_schemas?: string[]; include_tables?: string[] },
) {
  return apiRequest<SourceIntrospectResult>(
    `/api/v1/sources/${connectionId}/introspect`,
    { method: 'POST', body: JSON.stringify(payload) },
  );
}

export function getGoogleSheetsMetadata(connectionId: string, spreadsheetId?: string) {
  const suffix = spreadsheetId ? `?spreadsheet_id=${encodeURIComponent(spreadsheetId)}` : '';
  return apiRequest<GoogleSheetsMetadata>(`/api/v1/sources/${connectionId}/google-sheets/metadata${suffix}`);
}

export function selectGoogleSheetsTab(
  connectionId: string,
  payload: { spreadsheet_id?: string; tab_name: string },
) {
  return apiRequest<SourceIntrospectResult>(`/api/v1/sources/${connectionId}/google-sheets/select-tab`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getSourceSampleRows(connectionId: string, limit = 20, schemaName?: string, tableName?: string) {
  const params = new URLSearchParams();
  params.set('limit', String(limit));
  if (schemaName) params.set('schema_name', schemaName);
  if (tableName) params.set('table_name', tableName);
  return apiRequest<SourceSampleRows>(`/api/v1/sources/${connectionId}/sample-rows?${params.toString()}`);
}

export function getSourceProfile(connectionId: string, schemaName?: string, tableName?: string) {
  const params = new URLSearchParams();
  if (schemaName) params.set('schema_name', schemaName);
  if (tableName) params.set('table_name', tableName);
  const suffix = params.toString() ? `?${params.toString()}` : '';
  return apiRequest<SourceProfile>(`/api/v1/sources/${connectionId}/profile${suffix}`);
}

export function listPromptTemplates(name?: string) {
  const suffix = name ? `?name=${encodeURIComponent(name)}` : '';
  return apiRequest<PromptTemplate[]>(`/api/v1/pipeline-generator/prompt-templates${suffix}`);
}

export function submitRequirementIntake(payload: RequirementIntakeRequest) {
  return apiRequest<RequirementIntakeResult>('/api/v1/pipeline-generator/requirement-intake', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listRequirementIntakes(limit = 25) {
  return apiRequest<{ items: RequirementIntakeSummary[] }>(
    `/api/v1/pipeline-generator/requirement-intake?limit=${limit}`,
  );
}

export function runPipelineCompare(payload: {
  requirement_text: string;
  requirement_intake_id?: string;
  selected_source_connection_ids: string[];
  selected_tables: string[];
  llm_model_ids: string[];
  max_output_tokens?: number;
}) {
  return apiRequest<PipelineCompareSession>('/api/v1/pipeline-generator/compare-runs', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function selectFinalComparedPlan(sessionId: string, pipelinePlanId: string) {
  return apiRequest<PipelineCompareSession>(`/api/v1/pipeline-generator/compare-runs/${sessionId}/final-plan`, {
    method: 'PUT',
    body: JSON.stringify({ pipeline_plan_id: pipelinePlanId }),
  });
}

export function submitPipelinePlanJob(payload: {
  requirement_text: string;
  requirement_intake_id?: string;
  selected_source_connection_ids: string[];
  selected_tables: string[];
  provider_config_id?: string;
  model_name?: string;
  max_output_tokens?: number;
  metadata?: Record<string, unknown>;
  run_sync?: boolean;
}) {
  return apiRequest<PipelineJobExecution>('/api/v1/pipeline-generator/plans/submit', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function submitPipelineArtifactJob(
  planId: string,
  payload?: {
    target_format?:
      | 'postgresql_dbt'
      | 'generic_sql_dbt'
      | 'snowflake_dbt'
      | 'bigquery_dbt'
      | 'redshift_dbt'
      | 'databricks_dbt';
    storage_backend?: 'local_fs';
    metadata?: Record<string, unknown>;
    run_sync?: boolean;
  },
) {
  return apiRequest<PipelineJobExecution>(`/api/v1/pipeline-generator/plans/${planId}/artifacts/submit`, {
    method: 'POST',
    body: JSON.stringify({
      target_format: 'generic_sql_dbt',
      storage_backend: 'local_fs',
      ...payload,
    }),
  });
}

export function getPipelineJob(jobId: string) {
  return apiRequest<PipelineJobExecution>(`/api/v1/pipeline-generator/jobs/${jobId}`);
}

export function getPipelinePlanReview(planId: string) {
  return apiRequest<PipelinePlanReview>(`/api/v1/pipeline-generator/plans/${planId}/review`);
}

export function updatePipelinePlanReview(
  planId: string,
  payload: {
    assumptions: string[];
    inferred_relationships: string[];
    notes?: string;
  },
) {
  return apiRequest<PipelinePlanReview>(`/api/v1/pipeline-generator/plans/${planId}/review`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function regeneratePipelinePlanFromReview(
  planId: string,
  payload?: { notes?: string; max_output_tokens?: number },
) {
  return apiRequest<{
    id: string;
    status: string;
    plan: Record<string, unknown>;
  }>(`/api/v1/pipeline-generator/plans/${planId}/review/regenerate`, {
    method: 'POST',
    body: JSON.stringify(payload ?? {}),
  });
}

export function approvePipelinePlanReview(planId: string) {
  return apiRequest<PipelinePlanReview>(`/api/v1/pipeline-generator/plans/${planId}/review/approve`, {
    method: 'POST',
  });
}

export function listPromptExecutionHistory(params?: {
  status?: string;
  provider_name?: string;
  model_name?: string;
  limit?: number;
}) {
  const search = new URLSearchParams();
  if (params?.status) search.set('status', params.status);
  if (params?.provider_name) search.set('provider_name', params.provider_name);
  if (params?.model_name) search.set('model_name', params.model_name);
  if (params?.limit) search.set('limit', String(params.limit));
  const suffix = search.toString() ? `?${search.toString()}` : '';
  return apiRequest<{ items: PromptExecutionHistoryItem[] }>(`/api/v1/llm/prompt-executions${suffix}`);
}

export function listPipelineProjects() {
  return apiRequest<PipelineProject[]>('/api/v1/pipeline-generator/projects');
}

export function createPipelineProject(payload: {
  name: string;
  slug: string;
  description?: string;
  deployment_mode?: DeploymentMode;
  pipeline_plan_id?: string;
  pipeline_artifact_bundle_id?: string;
  state?: 'draft' | 'generated' | 'approved';
  change_notes?: string;
}) {
  return apiRequest<PipelineProjectDetail>('/api/v1/pipeline-generator/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getPipelineProject(projectId: string) {
  return apiRequest<PipelineProjectDetail>(`/api/v1/pipeline-generator/projects/${projectId}`);
}

export function listPipelineVersions(projectId: string) {
  return apiRequest<PipelineVersion[]>(`/api/v1/pipeline-generator/projects/${projectId}/versions`);
}

export function approvePipelineVersion(projectId: string, versionId: string, approvalNotes?: string) {
  return apiRequest<PipelineVersion>(
    `/api/v1/pipeline-generator/projects/${projectId}/versions/${versionId}/approve`,
    { method: 'POST', body: JSON.stringify({ approval_notes: approvalNotes }) },
  );
}

export function listPipelineVersionArtifacts(projectId: string, versionId: string) {
  return apiRequest<Array<{ id: string; relative_path: string; artifact_type: string; byte_size: number; storage_uri: string | null }>>(
    `/api/v1/pipeline-generator/projects/${projectId}/versions/${versionId}/artifacts`,
  );
}

export function getPipelineVersionArtifactContent(projectId: string, versionId: string, artifactId: string) {
  return apiRequest<{
    id: string;
    relative_path: string;
    artifact_type: string;
    content_text: string;
    byte_size: number;
    storage_uri: string | null;
  }>(`/api/v1/pipeline-generator/projects/${projectId}/versions/${versionId}/artifacts/${artifactId}`);
}

export async function exportPipelineVersionZip(projectId: string, versionId: string) {
  const token = localStorage.getItem('aidpg_token');
  const response = await fetch(
    `${API_BASE}/api/v1/pipeline-generator/projects/${projectId}/versions/${versionId}/export`,
    {
      method: 'GET',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    },
  );
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Export failed: ${response.status}`);
  }
  const blob = await response.blob();
  const contentDisposition = response.headers.get('content-disposition') ?? '';
  const match = contentDisposition.match(/filename="?([^";]+)"?/i);
  return { blob, filename: match?.[1] ?? `pipeline-export-${versionId}.zip` };
}
