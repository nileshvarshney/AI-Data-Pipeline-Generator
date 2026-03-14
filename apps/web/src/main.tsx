import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import {
  BellRing,
  Bot,
  Database,
  FolderKanban,
  LayoutDashboard,
  Layers3,
  PlugZap,
  Settings2,
  ShieldCheck,
} from 'lucide-react';

import {
  approvePipelineVersion,
  createPipelineProject,
  createOllamaProviderConfig,
  createOpenAIProviderConfig,
  getAdminSettings,
  getAuditLogs,
  getMe,
  getPipelineProject,
  getPipelinePlanReview,
  getPipelineVersionArtifactContent,
  exportPipelineVersionZip,
  getSourceProfile,
  getSourceSampleRows,
  getSourceSchema,
  createPostgresSourceConnection,
  createGoogleSheetsSourceConnection,
  getSourceDetail,
  introspectSourceConnection,
  getWorkspaces,
  getWorkspaceDeploymentMode,
  listSourceConnections,
  listSourceOverview,
  getSourceSchemaDetail,
  getSourceTableDetail,
  getTableRelationships,
  inferSourceRelationships,
  listPipelineProjects,
  listPromptExecutionHistory,
  listPipelineVersionArtifacts,
  listPipelineVersions,
  listSourceColumns,
  listSourceSchemas,
  listSourceTables,
  listPromptTemplates,
  listRequirementIntakes,
  runPipelineCompare,
  regeneratePipelinePlanFromReview,
  getPipelineJob,
  approvePipelinePlanReview,
  submitPipelineArtifactJob,
  submitPipelinePlanJob,
  getGoogleSheetsMetadata,
  listOllamaProviderConfigs,
  listOllamaProviderModels,
  listOpenAIProviderConfigs,
  listOpenAIProviderModels,
  login,
  listModelRegistry,
  logout,
  getWorkspaceModelSettings,
  setWorkspaceAllowedModels,
  setWorkspaceDeploymentMode,
  setWorkspaceDefaultModel,
  setWorkspaceFallbackChain,
  setWorkspaceGovernanceModes,
  selectFinalComparedPlan,
  updatePipelinePlanReview,
  submitRequirementIntake,
  switchWorkspace,
  testSourceConnection,
  updateSourceRelationship,
  selectGoogleSheetsTab,
  testOllamaProviderConnection,
  testOpenAIProviderConnection,
  updateOllamaProviderConfig,
  uploadCsvSource,
  upsertProviderModel,
  upsertFeatureFlag,
  upsertWorkspaceSetting,
} from './api';
import './styles.css';
import { Badge } from './components/ui/badge';
import { Button } from './components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './components/ui/card';
import type {
  AdminSettingsResponse,
  AuditLog,
  CSVUploadResult,
  DeploymentMode,
  GoogleSheetsMetadata,
  PipelineProject,
  PipelineProjectDetail,
  PipelineVersion,
  MeResponse,
  RegistryProviderItem,
  SourceConnection,
  SourceDetail,
  SourceOverviewItem,
  SourceProfile,
  SourceSampleRows,
  SourceSchema,
  SourceSchemaDetail,
  SourceTableDetail,
  RelationshipInferenceResult,
  TableRelationships,
  PromptTemplate,
  PromptExecutionHistoryItem,
  PipelineCompareSession,
  PipelineJobExecution,
  PipelinePlanReview,
  RequirementIntakeSummary,
  OllamaProviderConfig,
  OpenAIProviderConfig,
  ProviderConnectionTest,
  ProviderModel,
  WorkspaceModelGovernance,
  Workspace,
} from './types';

const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'true';

function isAuthenticated() {
  return Boolean(localStorage.getItem('aidpg_token'));
}

function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState(DEMO_MODE ? 'demo-admin@aidpg.local' : '');
  const [password, setPassword] = useState(DEMO_MODE ? 'DemoPass123!' : '');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const response = await login(email, password);
      localStorage.setItem('aidpg_token', response.access_token);
      localStorage.setItem('aidpg_workspace_id', response.workspace_id);
      navigate('/app', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to login');
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="shell login-wrap">
      <section className="panel">
        <h2 style={{ marginTop: 0 }}>Sign In</h2>
        <p className="muted">Access control-plane, audit, and workspace settings.</p>
        {DEMO_MODE ? <p className="muted">Demo mode enabled. Use prefilled credentials for presentation flow.</p> : null}
        <form onSubmit={onSubmit} className="grid" style={{ marginTop: 14 }}>
          <input
            required
            className="input"
            type="email"
            value={email}
            placeholder="Email"
            onChange={(event) => setEmail(event.target.value)}
          />
          <input
            required
            className="input"
            type="password"
            value={password}
            placeholder="Password"
            onChange={(event) => setPassword(event.target.value)}
          />
          <button className="button" type="submit" disabled={loading}>
            {loading ? 'Signing in...' : 'Sign in'}
          </button>
          {error ? <p className="error">{error}</p> : null}
        </form>
      </section>
    </main>
  );
}

function Dashboard({
  me,
  workspaceCount,
  providerCount,
  modelCount,
  sourceCount,
  projectCount,
  recentGenerations,
}: {
  me: MeResponse;
  workspaceCount: number;
  providerCount: number;
  modelCount: number;
  sourceCount: number;
  projectCount: number;
  recentGenerations: number;
}) {
  const cards = [
    { label: 'Workspaces', value: workspaceCount, icon: Layers3, tone: 'info' as const },
    { label: 'Configured Providers', value: providerCount, icon: PlugZap, tone: 'success' as const },
    { label: 'Available Models', value: modelCount, icon: Bot, tone: 'info' as const },
    { label: 'Sources', value: sourceCount, icon: Database, tone: 'warn' as const },
    { label: 'Pipeline Projects', value: projectCount, icon: FolderKanban, tone: 'success' as const },
    { label: 'Recent Generations', value: recentGenerations, icon: BellRing, tone: 'neutral' as const },
  ];

  const steps = [
    { title: 'Identity & Access', description: 'Workspace role management', status: 'Complete' },
    { title: 'Source Intelligence', description: 'Schema and relationship inference', status: 'Complete' },
    { title: 'Planning & Compare', description: 'Multi-model planning decisions', status: 'In Progress' },
    { title: 'Project Approval', description: 'Review, approve, and export artifacts', status: 'Ready' },
  ];

  return (
    <section className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {cards.map((card) => (
          <Card key={card.label}>
            <CardHeader className="pb-2">
              <CardDescription className="flex items-center justify-between text-xs uppercase tracking-wide">
                {card.label}
                <card.icon className="h-4 w-4 text-muted" />
              </CardDescription>
            </CardHeader>
            <CardContent className="flex items-end justify-between">
              <CardTitle className="text-3xl font-bold">{card.value}</CardTitle>
              <Badge variant={card.tone}>{card.tone}</Badge>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Workspace Context</CardTitle>
            <CardDescription>Current workspace posture and execution context.</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <p className="text-xs uppercase tracking-wide text-muted">Tenant</p>
              <p className="mt-1 text-sm font-semibold">{me.user.tenant_id}</p>
            </div>
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <p className="text-xs uppercase tracking-wide text-muted">Workspace</p>
              <p className="mt-1 text-sm font-semibold">{me.workspace.slug}</p>
            </div>
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <p className="text-xs uppercase tracking-wide text-muted">Role</p>
              <p className="mt-1 text-sm font-semibold">{me.role}</p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Delivery Stepper</CardTitle>
            <CardDescription>Enterprise rollout progress.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {steps.map((step) => (
              <div key={step.title} className="rounded-xl border border-border p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold">{step.title}</p>
                  <Badge variant={step.status === 'Complete' ? 'success' : step.status === 'In Progress' ? 'info' : 'warn'}>
                    {step.status}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-muted">{step.description}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </section>
  );
}

function AdminSettingsPage({ me }: { me: MeResponse }) {
  const [data, setData] = useState<AdminSettingsResponse | null>(null);
  const [governance, setGovernance] = useState<WorkspaceModelGovernance | null>(null);
  const [openAIProviderConfigs, setOpenAIProviderConfigs] = useState<OpenAIProviderConfig[]>([]);
  const [ollamaProviderConfigs, setOllamaProviderConfigs] = useState<OllamaProviderConfig[]>([]);
  const [providerModels, setProviderModels] = useState<Record<string, ProviderModel[]>>({});
  const [providerHealth, setProviderHealth] = useState<Record<string, ProviderConnectionTest>>({});
  const [workspaceDeploymentMode, setWorkspaceDeploymentModeState] = useState<DeploymentMode>('platform-managed');
  const [error, setError] = useState<string | null>(null);

  const [settingKey, setSettingKey] = useState('');
  const [settingValue, setSettingValue] = useState('{"enabled": true}');

  const [flagKey, setFlagKey] = useState('');
  const [flagEnabled, setFlagEnabled] = useState(false);
  const [flagScope, setFlagScope] = useState<'tenant' | 'workspace'>('workspace');

  const [openAIBaseUrl, setOpenAIBaseUrl] = useState('https://api.openai.com/v1');
  const [openAITimeout, setOpenAITimeout] = useState('30');
  const [openAIRetryCount, setOpenAIRetryCount] = useState('2');
  const [openAISecretName, setOpenAISecretName] = useState('openai_primary');
  const [openAIApiKey, setOpenAIApiKey] = useState('');
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState('http://localhost:11434');
  const [ollamaTimeout, setOllamaTimeout] = useState('30');
  const [ollamaRetryCount, setOllamaRetryCount] = useState('2');

  const settingDialogRef = useRef<HTMLDialogElement>(null);
  const flagDialogRef = useRef<HTMLDialogElement>(null);
  const openAIProviderDialogRef = useRef<HTMLDialogElement>(null);
  const ollamaProviderDialogRef = useRef<HTMLDialogElement>(null);

  async function load() {
    try {
      const [settingsPayload, openAIConfigsPayload, ollamaConfigsPayload, governancePayload, deploymentModePayload] = await Promise.all([
        getAdminSettings(),
        listOpenAIProviderConfigs(),
        listOllamaProviderConfigs(),
        getWorkspaceModelSettings(),
        getWorkspaceDeploymentMode(),
      ]);
      setData(settingsPayload);
      setOpenAIProviderConfigs(openAIConfigsPayload);
      setOllamaProviderConfigs(ollamaConfigsPayload);
      setGovernance(governancePayload);
      setWorkspaceDeploymentModeState(deploymentModePayload.deployment_mode);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load settings');
    }
  }

  useEffect(() => {
    void load();
  }, [me.workspace.id]);

  async function onSaveSetting(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const parsed = JSON.parse(settingValue) as Record<string, unknown>;
      await upsertWorkspaceSetting(settingKey, parsed);
      settingDialogRef.current?.close();
      setSettingKey('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid setting payload');
    }
  }

  async function onSaveFlag(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await upsertFeatureFlag({
        key: flagKey,
        is_enabled: flagEnabled,
        scope: flagScope,
      });
      flagDialogRef.current?.close();
      setFlagKey('');
      setFlagEnabled(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save feature flag');
    }
  }

  async function onCreateOpenAIConfig(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await createOpenAIProviderConfig({
        enabled: true,
        base_url: openAIBaseUrl,
        timeout_seconds: Number(openAITimeout),
        retry_count: Number(openAIRetryCount),
        secret_backend: 'db_encrypted',
        secret_name: openAISecretName,
        api_key: openAIApiKey,
      });
      openAIProviderDialogRef.current?.close();
      setOpenAIApiKey('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create OpenAI config');
    }
  }

  async function onCreateOllamaConfig(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await createOllamaProviderConfig({
        enabled: true,
        base_url: ollamaBaseUrl,
        timeout_seconds: Number(ollamaTimeout),
        retry_count: Number(ollamaRetryCount),
      });
      ollamaProviderDialogRef.current?.close();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create Ollama config');
    }
  }

  async function onToggleOllamaConfig(config: OllamaProviderConfig) {
    try {
      await updateOllamaProviderConfig(config.id, { enabled: !config.enabled });
      await load();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update Ollama config');
    }
  }

  async function onTestConnection(providerName: 'openai' | 'ollama', providerConfigId: string) {
    try {
      const result =
        providerName === 'openai'
          ? await testOpenAIProviderConnection(providerConfigId)
          : await testOllamaProviderConnection(providerConfigId);
      setProviderHealth((prev) => ({ ...prev, [providerConfigId]: result }));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Connection test failed');
    }
  }

  async function onLoadModels(providerName: 'openai' | 'ollama', providerConfigId: string) {
    try {
      const models =
        providerName === 'openai'
          ? await listOpenAIProviderModels(providerConfigId)
          : await listOllamaProviderModels(providerConfigId);
      setProviderModels((prev) => ({ ...prev, [providerConfigId]: models }));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to list models');
    }
  }

  async function onSaveDeploymentMode() {
    try {
      await setWorkspaceDeploymentMode(workspaceDeploymentMode);
      await load();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save deployment mode');
    }
  }

  return (
    <section className="grid">
      <article className="panel">
        <h3>Admin Settings</h3>
        <p className="muted">Centralized workspace-level controls and controlled feature rollout.</p>
        <div className="row">
          <button className="button" type="button" onClick={() => settingDialogRef.current?.showModal()}>
            Add Workspace Setting
          </button>
          <button className="button ghost" type="button" onClick={() => flagDialogRef.current?.showModal()}>
            Add Feature Flag
          </button>
          <button className="button ghost" type="button" onClick={() => openAIProviderDialogRef.current?.showModal()}>
            Add OpenAI Provider
          </button>
          <button className="button ghost" type="button" onClick={() => ollamaProviderDialogRef.current?.showModal()}>
            Add Ollama Provider
          </button>
        </div>
        {error ? <p className="error" style={{ marginTop: 10 }}>{error}</p> : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>OpenAI Provider Configurations</h4>
        <div className="table-wrap">
          <table className="table" style={{ minWidth: 760 }}>
            <thead>
              <tr>
                <th>Provider</th>
                <th>Base URL</th>
                <th>Timeout/Retry</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {openAIProviderConfigs.map((config) => (
                <tr key={config.id}>
                  <td>{config.provider_name}</td>
                  <td>{config.base_url ?? '-'}</td>
                  <td>{config.timeout_seconds}s / {config.retry_count}</td>
                  <td>
                    <span className={`badge ${config.enabled ? 'success' : 'warn'}`}>
                      {config.enabled ? 'Enabled' : 'Disabled'}
                    </span>
                    {providerHealth[config.id] ? (
                      <span className={`badge ${providerHealth[config.id].status === 'ok' ? 'success' : 'danger'}`} style={{ marginLeft: 6 }}>
                        {providerHealth[config.id].status}
                      </span>
                    ) : null}
                  </td>
                  <td>
                    <div className="row">
                      <button className="button ghost" type="button" onClick={() => void onTestConnection('openai', config.id)}>
                        Test
                      </button>
                      <button className="button ghost" type="button" onClick={() => void onLoadModels('openai', config.id)}>
                        Models
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Ollama Provider Configurations</h4>
        <div className="table-wrap">
          <table className="table" style={{ minWidth: 760 }}>
            <thead>
              <tr>
                <th>Provider</th>
                <th>Base URL</th>
                <th>Timeout/Retry</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {ollamaProviderConfigs.map((config) => (
                <tr key={config.id}>
                  <td>{config.provider_name}</td>
                  <td>{config.base_url ?? '-'}</td>
                  <td>{config.timeout_seconds}s / {config.retry_count}</td>
                  <td>
                    <span className={`badge ${config.enabled ? 'success' : 'warn'}`}>
                      {config.enabled ? 'Enabled' : 'Disabled'}
                    </span>
                    {providerHealth[config.id] ? (
                      <span className={`badge ${providerHealth[config.id].status === 'ok' ? 'success' : 'danger'}`} style={{ marginLeft: 6 }}>
                        {providerHealth[config.id].status}
                      </span>
                    ) : null}
                  </td>
                  <td>
                    <div className="row">
                      <button className="button ghost" type="button" onClick={() => void onToggleOllamaConfig(config)}>
                        {config.enabled ? 'Disable' : 'Enable'}
                      </button>
                      <button className="button ghost" type="button" onClick={() => void onTestConnection('ollama', config.id)}>
                        Test
                      </button>
                      <button className="button ghost" type="button" onClick={() => void onLoadModels('ollama', config.id)}>
                        Models
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      {[...openAIProviderConfigs, ...ollamaProviderConfigs].map((config) => {
        const models = providerModels[config.id];
        if (!models || models.length === 0) return null;
        return (
          <article className="panel" key={`models-${config.id}`}>
            <h4 style={{ marginBottom: 8 }}>Configured / Remote Models ({config.provider_name})</h4>
            <div className="table-wrap">
              <table className="table" style={{ minWidth: 700 }}>
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Source</th>
                    <th>Context Window</th>
                    <th>Max Output</th>
                    <th>Tags</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((model) => (
                    <tr key={`${config.id}-${model.model_name}-${model.source}`}>
                      <td>{model.model_name}</td>
                      <td>
                        <span className={`badge ${model.source === 'configured' ? 'info' : 'warn'}`}>
                          {model.source}
                        </span>
                        {model.local_private_flag ? (
                          <span className="badge info" style={{ marginLeft: 6 }}>
                            local/private
                          </span>
                        ) : null}
                      </td>
                      <td>{model.context_window ?? '-'}</td>
                      <td>{model.max_output_tokens ?? '-'}</td>
                      <td>{model.capability_tags.join(', ') || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
        );
      })}

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Feature Flags</h4>
        <div className="table-wrap">
          <table className="table" style={{ minWidth: 620 }}>
            <thead>
              <tr>
                <th>Key</th>
                <th>Scope</th>
                <th>Status</th>
                <th>Workspace</th>
              </tr>
            </thead>
            <tbody>
              {(data?.feature_flags ?? []).map((flag) => (
                <tr key={flag.id}>
                  <td>{flag.key}</td>
                  <td>{flag.scope}</td>
                  <td>
                    <span className={`badge ${flag.is_enabled ? 'success' : 'warn'}`}>
                      {flag.is_enabled ? 'Enabled' : 'Disabled'}
                    </span>
                  </td>
                  <td>{flag.workspace_id ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Workspace Settings</h4>
        <div className="table-wrap">
          <table className="table" style={{ minWidth: 620 }}>
            <thead>
              <tr>
                <th>Key</th>
                <th>Value</th>
              </tr>
            </thead>
            <tbody>
              {(data?.workspace_settings ?? []).map((item) => (
                <tr key={item.id}>
                  <td>{item.key}</td>
                  <td>
                    <code>{JSON.stringify(item.value_json)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Deployment Mode</h4>
        <p className="muted">Control plane is always platform-managed; data plane can be customer-managed/hybrid.</p>
        <div className="row">
          <select
            className="select"
            value={workspaceDeploymentMode}
            onChange={(event) => setWorkspaceDeploymentModeState(event.target.value as DeploymentMode)}
          >
            <option value="platform-managed">platform-managed</option>
            <option value="customer-managed">customer-managed</option>
            <option value="hybrid">hybrid</option>
          </select>
          <button className="button" type="button" onClick={() => void onSaveDeploymentMode()}>
            Save Mode
          </button>
        </div>
      </article>

      {governance ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Model Routing + Fallback</h4>
          <div className="row">
            <span className="badge info">routing: {governance.routing_mode}</span>
            <span className="badge info">default: {governance.default_llm_model_id ?? 'not set'}</span>
            <span className="badge info">fallback models: {governance.fallback_chain.length}</span>
          </div>
          <p className="muted" style={{ marginTop: 8 }}>
            {governance.fallback_chain.length === 0
              ? 'No fallback chain configured.'
              : governance.fallback_chain.map((item) => `${item.provider_name}/${item.model_name}`).join(' -> ')}
          </p>
        </article>
      ) : null}

      <dialog ref={settingDialogRef} className="dialog">
        <form className="dialog-inner" onSubmit={onSaveSetting}>
          <h3>New Workspace Setting</h3>
          <p className="muted">Add or update a workspace-scoped configuration object.</p>
          <div className="grid">
            <input
              required
              className="input"
              placeholder="Setting key"
              value={settingKey}
              onChange={(event) => setSettingKey(event.target.value)}
            />
            <textarea
              required
              rows={5}
              className="textarea"
              placeholder='{"enabled": true}'
              value={settingValue}
              onChange={(event) => setSettingValue(event.target.value)}
            />
          </div>
          <div className="dialog-footer">
            <button className="button ghost" type="button" onClick={() => settingDialogRef.current?.close()}>
              Cancel
            </button>
            <button className="button" type="submit">Save</button>
          </div>
        </form>
      </dialog>

      <dialog ref={flagDialogRef} className="dialog">
        <form className="dialog-inner" onSubmit={onSaveFlag}>
          <h3>New Feature Flag</h3>
          <p className="muted">Define rollout behavior at workspace or tenant scope.</p>
          <div className="grid">
            <input
              required
              className="input"
              placeholder="Flag key"
              value={flagKey}
              onChange={(event) => setFlagKey(event.target.value)}
            />
            <select
              className="select"
              value={flagScope}
              onChange={(event) => setFlagScope(event.target.value as 'tenant' | 'workspace')}
            >
              <option value="workspace">workspace</option>
              <option value="tenant">tenant</option>
            </select>
            <label className="row" style={{ margin: 0 }}>
              <input
                type="checkbox"
                checked={flagEnabled}
                onChange={(event) => setFlagEnabled(event.target.checked)}
              />
              Enabled
            </label>
          </div>
          <div className="dialog-footer">
            <button className="button ghost" type="button" onClick={() => flagDialogRef.current?.close()}>
              Cancel
            </button>
            <button className="button" type="submit">Save</button>
          </div>
        </form>
      </dialog>

      <dialog ref={openAIProviderDialogRef} className="dialog">
        <form className="dialog-inner" onSubmit={onCreateOpenAIConfig}>
          <h3>New OpenAI Provider Config</h3>
          <p className="muted">Create workspace OpenAI connectivity with secret reference-backed credentials.</p>
          <div className="grid">
            <input
              required
              className="input"
              placeholder="Secret Name"
              value={openAISecretName}
              onChange={(event) => setOpenAISecretName(event.target.value)}
            />
            <input
              required
              className="input"
              placeholder="OpenAI API Key"
              value={openAIApiKey}
              onChange={(event) => setOpenAIApiKey(event.target.value)}
            />
            <input
              className="input"
              placeholder="Base URL"
              value={openAIBaseUrl}
              onChange={(event) => setOpenAIBaseUrl(event.target.value)}
            />
            <div className="row">
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="Timeout seconds"
                value={openAITimeout}
                onChange={(event) => setOpenAITimeout(event.target.value)}
              />
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="Retry count"
                value={openAIRetryCount}
                onChange={(event) => setOpenAIRetryCount(event.target.value)}
              />
            </div>
          </div>
          <div className="dialog-footer">
            <button className="button ghost" type="button" onClick={() => openAIProviderDialogRef.current?.close()}>
              Cancel
            </button>
            <button className="button" type="submit">Create</button>
          </div>
        </form>
      </dialog>

      <dialog ref={ollamaProviderDialogRef} className="dialog">
        <form className="dialog-inner" onSubmit={onCreateOllamaConfig}>
          <h3>New Ollama Provider Config</h3>
          <p className="muted">Configure local or self-hosted Ollama model gateway.</p>
          <div className="grid">
            <input
              required
              className="input"
              placeholder="Base URL"
              value={ollamaBaseUrl}
              onChange={(event) => setOllamaBaseUrl(event.target.value)}
            />
            <div className="row">
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="Timeout seconds"
                value={ollamaTimeout}
                onChange={(event) => setOllamaTimeout(event.target.value)}
              />
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="Retry count"
                value={ollamaRetryCount}
                onChange={(event) => setOllamaRetryCount(event.target.value)}
              />
            </div>
          </div>
          <div className="dialog-footer">
            <button className="button ghost" type="button" onClick={() => ollamaProviderDialogRef.current?.close()}>
              Cancel
            </button>
            <button className="button" type="submit">Create</button>
          </div>
        </form>
      </dialog>
    </section>
  );
}

function AuditLogsPage() {
  const [rows, setRows] = useState<AuditLog[]>([]);
  const [actionType, setActionType] = useState('');
  const [actorEmail, setActorEmail] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      const payload = await getAuditLogs({
        action_type: actionType || undefined,
        actor_email: actorEmail || undefined,
        date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
        date_to: dateTo ? new Date(dateTo).toISOString() : undefined,
      });
      setRows(payload.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load audit logs');
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <article className="panel">
      <h3>Audit Logs</h3>
      <p className="muted">Trace security and configuration actions with tenant-safe visibility.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void load();
        }}
        className="grid"
        style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', marginBottom: 12 }}
      >
        <input
          className="input"
          placeholder="Action type"
          value={actionType}
          onChange={(event) => setActionType(event.target.value)}
        />
        <input
          className="input"
          placeholder="Actor email"
          value={actorEmail}
          onChange={(event) => setActorEmail(event.target.value)}
        />
        <input className="input" type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
        <input className="input" type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
        <button className="button" type="submit">Apply Filters</button>
      </form>

      {error ? <p className="error">{error}</p> : null}

      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Action</th>
              <th>Actor</th>
              <th>Workspace</th>
              <th>Target</th>
              <th>Request ID</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{new Date(row.created_at).toLocaleString()}</td>
                <td>
                  <span className="badge info">{row.action_type}</span>
                </td>
                <td>{row.actor_email ?? '-'}</td>
                <td>{row.workspace_name ?? '-'}</td>
                <td>{row.target_type ? `${row.target_type}:${row.target_id}` : '-'}</td>
                <td><code>{row.request_id ?? '-'}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

function modelTagBadges(tags: string[], local: boolean, approved: boolean) {
  const normalized = new Set(tags.map((tag) => tag.toLowerCase()));
  const badges: Array<{ label: string; tone: 'info' | 'success' | 'warn' }> = [];
  if (normalized.has('fast')) badges.push({ label: 'fast', tone: 'success' });
  if (normalized.has('reasoning')) badges.push({ label: 'reasoning', tone: 'info' });
  if (normalized.has('code')) badges.push({ label: 'code', tone: 'info' });
  if (local) badges.push({ label: 'local', tone: 'warn' });
  if (approved) badges.push({ label: 'approved', tone: 'success' });
  return badges;
}

function ModelsRegistryPage() {
  const [providers, setProviders] = useState<RegistryProviderItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      const payload = await listModelRegistry(true);
      setProviders(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load model registry');
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <section className="grid">
      <article className="panel">
        <h3>Models Registry</h3>
        <p className="muted">Configured and discovered models across all workspace providers.</p>
        {error ? <p className="error">{error}</p> : null}
      </article>
      {providers.map((provider) => (
        <article className="panel" key={provider.provider_config_id}>
          <h4 style={{ marginBottom: 8 }}>
            {provider.provider_name} <span className={`badge ${provider.enabled ? 'success' : 'warn'}`}>{provider.enabled ? 'enabled' : 'disabled'}</span>
          </h4>
          <p className="muted">{provider.base_url ?? '-'}</p>
          <form
            className="row"
            style={{ marginBottom: 10 }}
            onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              const modelName = (form.elements.namedItem('model_name') as HTMLInputElement).value.trim();
              const tags = (form.elements.namedItem('capability_tags') as HTMLInputElement).value
                .split(',')
                .map((item) => item.trim())
                .filter(Boolean);
              const local = (form.elements.namedItem('local_private_flag') as HTMLInputElement).checked;
              const approved = (form.elements.namedItem('enterprise_approved_flag') as HTMLInputElement).checked;
              if (!modelName) return;
              void upsertProviderModel(provider.provider_config_id, {
                model_name: modelName,
                capability_tags: tags,
                local_private_flag: local,
                enterprise_approved_flag: approved,
                enabled: true,
              })
                .then(() => load())
                .catch((err) => setError(err instanceof Error ? err.message : 'Unable to upsert model'));
              form.reset();
            }}
          >
            <input name="model_name" className="input" placeholder="Add model name (e.g. gpt-4.1-mini)" />
            <input name="capability_tags" className="input" placeholder="tags: fast,reasoning,code" />
            <label className="row" style={{ margin: 0 }}>
              <input name="local_private_flag" type="checkbox" />
              local
            </label>
            <label className="row" style={{ margin: 0 }}>
              <input name="enterprise_approved_flag" type="checkbox" />
              approved
            </label>
            <button className="button" type="submit">Save Model</button>
          </form>
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 760 }}>
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Badges</th>
                  <th>Source</th>
                  <th>Context</th>
                  <th>Max Output</th>
                </tr>
              </thead>
              <tbody>
                {provider.models.map((model) => (
                  <tr key={`${provider.provider_config_id}-${model.model_name}-${model.source}`}>
                    <td>{model.model_name}</td>
                    <td>
                      {modelTagBadges(model.capability_tags, model.local_private_flag, model.enterprise_approved_flag).map((badge) => (
                        <span key={`${model.model_name}-${badge.label}`} className={`badge ${badge.tone}`} style={{ marginRight: 6 }}>
                          {badge.label}
                        </span>
                      ))}
                    </td>
                    <td>{model.source}</td>
                    <td>{model.context_window ?? '-'}</td>
                    <td>{model.max_output_tokens ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ))}
    </section>
  );
}

function WorkspaceModelSettingsPage() {
  const [registry, setRegistry] = useState<RegistryProviderItem[]>([]);
  const [settings, setSettings] = useState<WorkspaceModelGovernance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const flatModels = useMemo(
    () => registry.flatMap((provider) => provider.models.filter((model) => Boolean(model.llm_model_id))),
    [registry],
  );

  async function load() {
    try {
      const [registryPayload, settingsPayload] = await Promise.all([
        listModelRegistry(false),
        getWorkspaceModelSettings(),
      ]);
      setRegistry(registryPayload);
      setSettings(settingsPayload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load workspace model settings');
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function saveAllowed(modelId: string, checked: boolean) {
    if (!settings) return;
    setSaving(true);
    try {
      const next = checked
        ? Array.from(new Set([...settings.allowed_model_ids, modelId]))
        : settings.allowed_model_ids.filter((id) => id !== modelId);
      const payload = await setWorkspaceAllowedModels(next);
      setSettings(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save allowed models');
    } finally {
      setSaving(false);
    }
  }

  async function saveModes(update: Partial<WorkspaceModelGovernance>) {
    if (!settings) return;
    setSaving(true);
    try {
      const payload = await setWorkspaceGovernanceModes({
        enterprise_approved_only_mode:
          update.enterprise_approved_only_mode ?? settings.enterprise_approved_only_mode,
        local_only_mode: update.local_only_mode ?? settings.local_only_mode,
        routing_mode: (update.routing_mode ?? settings.routing_mode) as 'manual' | 'auto',
      });
      setSettings(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save governance modes');
    } finally {
      setSaving(false);
    }
  }

  async function saveDefaultModel(llmModelId: string | null) {
    setSaving(true);
    try {
      const payload = await setWorkspaceDefaultModel(llmModelId);
      setSettings(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to set default model');
    } finally {
      setSaving(false);
    }
  }

  async function saveFallbackChain(rawValue: string) {
    const ids = rawValue
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean);
    setSaving(true);
    try {
      const payload = await setWorkspaceFallbackChain(ids);
      setSettings(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to set fallback chain');
    } finally {
      setSaving(false);
    }
  }

  if (!settings) {
    return <article className="panel">Loading model settings...</article>;
  }

  return (
    <section className="grid">
      <article className="panel">
        <h3>Workspace Model Settings</h3>
        <p className="muted">Allowed models, defaults, routing policy, and fallback chain.</p>
        {error ? <p className="error">{error}</p> : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Governance Modes</h4>
        <div className="row">
          <label className="row" style={{ margin: 0 }}>
            <input
              type="checkbox"
              checked={settings.enterprise_approved_only_mode}
              disabled={saving}
              onChange={(event) => void saveModes({ enterprise_approved_only_mode: event.target.checked })}
            />
            Enterprise-approved only
          </label>
          <label className="row" style={{ margin: 0 }}>
            <input
              type="checkbox"
              checked={settings.local_only_mode}
              disabled={saving}
              onChange={(event) => void saveModes({ local_only_mode: event.target.checked })}
            />
            Local-only
          </label>
          <select
            className="select"
            value={settings.routing_mode}
            disabled={saving}
            onChange={(event) => void saveModes({ routing_mode: event.target.value as 'manual' | 'auto' })}
          >
            <option value="manual">manual routing</option>
            <option value="auto">auto routing (placeholder)</option>
          </select>
        </div>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Default Model</h4>
        <select
          className="select"
          value={settings.default_llm_model_id ?? ''}
          disabled={saving}
          onChange={(event) => void saveDefaultModel(event.target.value || null)}
        >
          <option value="">No default</option>
          {flatModels
            .filter((item) => settings.allowed_model_ids.includes(item.llm_model_id))
            .map((item) => (
              <option key={item.llm_model_id} value={item.llm_model_id}>
                {item.provider_name} / {item.model_name}
              </option>
            ))}
        </select>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Fallback Chain</h4>
        <p className="muted">Comma-separated model IDs in order.</p>
        <form
          className="row"
          onSubmit={(event) => {
            event.preventDefault();
            const input = event.currentTarget.elements.namedItem('fallback_ids');
            if (input instanceof HTMLInputElement) {
              void saveFallbackChain(input.value);
            }
          }}
        >
          <input
            name="fallback_ids"
            className="input"
            defaultValue={settings.fallback_chain.map((item) => item.llm_model_id).join(',')}
          />
          <button className="button" type="submit" disabled={saving}>Save</button>
        </form>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Allowed Models</h4>
        <div className="table-wrap">
          <table className="table" style={{ minWidth: 760 }}>
            <thead>
              <tr>
                <th>Allow</th>
                <th>Provider</th>
                <th>Model</th>
                <th>Badges</th>
              </tr>
            </thead>
            <tbody>
              {flatModels.map((model) => (
                <tr key={model.llm_model_id}>
                  <td>
                    <input
                      type="checkbox"
                      checked={settings.allowed_model_ids.includes(model.llm_model_id)}
                      disabled={saving}
                      onChange={(event) => void saveAllowed(model.llm_model_id, event.target.checked)}
                    />
                  </td>
                  <td>{model.provider_name}</td>
                  <td>{model.model_name}</td>
                  <td>
                    {modelTagBadges(model.capability_tags, model.local_private_flag, model.enterprise_approved_flag).map((badge) => (
                      <span key={`${model.llm_model_id}-${badge.label}`} className={`badge ${badge.tone}`} style={{ marginRight: 6 }}>
                        {badge.label}
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </section>
  );
}

function PromptExecutionHistoryPage() {
  const [rows, setRows] = useState<PromptExecutionHistoryItem[]>([]);
  const [status, setStatus] = useState('');
  const [provider, setProvider] = useState('');
  const [model, setModel] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    try {
      const payload = await listPromptExecutionHistory({
        status: status || undefined,
        provider_name: provider || undefined,
        model_name: model || undefined,
        limit: 100,
      });
      setRows(payload.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load prompt history');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <section className="grid">
      <article className="panel">
        <h3>Prompt Execution History</h3>
        <p className="muted">Provider/model execution timeline with latency and token usage.</p>
      </article>

      <article className="panel">
        <form className="row" onSubmit={(event) => { event.preventDefault(); void load(); }}>
          <input className="input" placeholder="Status (success/error/rendered_only)" value={status} onChange={(event) => setStatus(event.target.value)} />
          <input className="input" placeholder="Provider (openai/ollama)" value={provider} onChange={(event) => setProvider(event.target.value)} />
          <input className="input" placeholder="Model (e.g. gpt-4o-mini)" value={model} onChange={(event) => setModel(event.target.value)} />
          <button className="button" type="submit" disabled={loading}>{loading ? 'Loading...' : 'Filter'}</button>
        </form>
        {error ? <p className="error">{error}</p> : null}
      </article>

      <article className="panel">
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Model</th>
                <th>Template</th>
                <th>Latency</th>
                <th>Status</th>
                <th>Token Usage</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.provider ?? '-'}</td>
                  <td>{row.model ?? '-'}</td>
                  <td>{row.template_name ?? '-'}</td>
                  <td>{row.latency_ms ? `${row.latency_ms}ms` : '-'}</td>
                  <td>
                    <span className={`badge ${row.status === 'success' ? 'success' : row.status === 'error' || row.status === 'failed' ? 'danger' : 'warn'}`}>
                      {row.status}
                    </span>
                  </td>
                  <td>
                    {row.total_tokens ?? '-'}
                    <span className="muted"> ({row.prompt_tokens ?? 0}/{row.completion_tokens ?? 0})</span>
                  </td>
                  <td>{new Date(row.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </section>
  );
}

function DataSourcesPage() {
  const [connections, setConnections] = useState<SourceConnection[]>([]);
  const [overview, setOverview] = useState<SourceOverviewItem[]>([]);
  const [selectedConnectionId, setSelectedConnectionId] = useState<string>('');
  const [uploadResult, setUploadResult] = useState<CSVUploadResult | null>(null);
  const [schemaPreview, setSchemaPreview] = useState<SourceSchema | null>(null);
  const [sourceDetail, setSourceDetail] = useState<SourceDetail | null>(null);
  const [sourceSchemaDetail, setSourceSchemaDetail] = useState<SourceSchemaDetail | null>(null);
  const [sourceTableDetail, setSourceTableDetail] = useState<SourceTableDetail | null>(null);
  const [relationships, setRelationships] = useState<TableRelationships | null>(null);
  const [inferenceResult, setInferenceResult] = useState<RelationshipInferenceResult | null>(null);
  const [schemaNames, setSchemaNames] = useState<string[]>([]);
  const [selectedSchemaName, setSelectedSchemaName] = useState<string>('');
  const [tableNames, setTableNames] = useState<string[]>([]);
  const [selectedTableName, setSelectedTableName] = useState<string>('');
  const [columnsPreview, setColumnsPreview] = useState<Array<{name: string; data_type: string | null; is_nullable: boolean; ordinal_position: number | null}>>([]);
  const [samples, setSamples] = useState<SourceSampleRows | null>(null);
  const [profile, setProfile] = useState<SourceProfile | null>(null);
  const [csvConnectionName, setCsvConnectionName] = useState('');
  const [pgName, setPgName] = useState('postgres-source');
  const [pgHost, setPgHost] = useState('localhost');
  const [pgPort, setPgPort] = useState('5432');
  const [pgDatabase, setPgDatabase] = useState('postgres');
  const [pgUsername, setPgUsername] = useState('postgres');
  const [pgPassword, setPgPassword] = useState('');
  const [pgSecretName, setPgSecretName] = useState('postgres_source_password');
  const [gsName, setGsName] = useState('google-sheets-source');
  const [gsSpreadsheetId, setGsSpreadsheetId] = useState('');
  const [gsServiceAccountJson, setGsServiceAccountJson] = useState('');
  const [gsSecretName, setGsSecretName] = useState('google_sheets_service_account');
  const [gsMetadata, setGsMetadata] = useState<GoogleSheetsMetadata | null>(null);
  const [gsSelectedTab, setGsSelectedTab] = useState('');
  const [includeSchemasRaw, setIncludeSchemasRaw] = useState('');
  const [includeTablesRaw, setIncludeTablesRaw] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onInferRelationships() {
    if (!selectedConnectionId) return;
    setLoading(true);
    try {
      const result = await inferSourceRelationships(selectedConnectionId);
      setInferenceResult(result);
      if (selectedSchemaName && selectedTableName) {
        const relationshipPayload = await getTableRelationships(selectedConnectionId, selectedSchemaName, selectedTableName);
        setRelationships(relationshipPayload);
        const detailPayload = await getSourceTableDetail(selectedConnectionId, selectedSchemaName, selectedTableName);
        setSourceTableDetail(detailPayload);
      }
      await loadConnections();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to infer relationships');
    } finally {
      setLoading(false);
    }
  }

  async function onReviewRelationship(relationshipId: string, reviewStatus: 'accepted' | 'rejected') {
    if (!selectedConnectionId) return;
    setLoading(true);
    try {
      if (!selectedSchemaName || !selectedTableName) {
        setError('Select schema and table first');
        return;
      }
      await updateSourceRelationship(selectedConnectionId, relationshipId, { review_status: reviewStatus });
      const refreshed = await getTableRelationships(selectedConnectionId, selectedSchemaName, selectedTableName);
      setRelationships(refreshed);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update relationship review');
    } finally {
      setLoading(false);
    }
  }

  async function onEditRelationship(row: TableRelationships['relationships'][number]) {
    if (!selectedConnectionId) return;
    const nextType = window.prompt('Relationship type', row.relationship_type ?? 'many_to_one');
    if (nextType === null) return;
    const nextRationale = window.prompt('Rationale', row.rationale ?? '');
    if (nextRationale === null) return;
    const nextConfidenceRaw = window.prompt('Confidence score (0..1)', String(row.confidence_score ?? 0.7));
    if (nextConfidenceRaw === null) return;
    const parsedConfidence = Number(nextConfidenceRaw);
    if (!Number.isFinite(parsedConfidence) || parsedConfidence < 0 || parsedConfidence > 1) {
      setError('Confidence score must be between 0 and 1');
      return;
    }
    setLoading(true);
    try {
      await updateSourceRelationship(selectedConnectionId, row.id, {
        relationship_type: nextType,
        rationale: nextRationale,
        confidence_score: parsedConfidence,
      });
      if (selectedSchemaName && selectedTableName) {
        const refreshed = await getTableRelationships(selectedConnectionId, selectedSchemaName, selectedTableName);
        setRelationships(refreshed);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to edit relationship');
    } finally {
      setLoading(false);
    }
  }

  async function loadConnections() {
    try {
      const [payload, overviewPayload] = await Promise.all([
        listSourceConnections(),
        listSourceOverview(),
      ]);
      setConnections(payload);
      setOverview(overviewPayload);
      if (!selectedConnectionId && payload.length > 0) {
        setSelectedConnectionId(payload[0].id);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load data sources');
    }
  }

  async function loadInspection(connectionId: string, schemaName?: string, tableName?: string) {
    try {
      const [schemaPayload, schemasPayload, detailPayload] = await Promise.all([
        getSourceSchema(connectionId),
        listSourceSchemas(connectionId),
        getSourceDetail(connectionId),
      ]);
      setSchemaPreview(schemaPayload);
      setSourceDetail(detailPayload);
      setSchemaNames(schemasPayload.schemas);
      const resolvedSchemaName = schemaName || schemasPayload.schemas[0] || '';
      setSelectedSchemaName(resolvedSchemaName);
      if (!resolvedSchemaName) {
        setTableNames([]);
        setSelectedTableName('');
        setColumnsPreview([]);
        setSamples(null);
        setProfile(null);
        return;
      }
      const tablesPayload = await listSourceTables(connectionId, resolvedSchemaName);
      const schemaDetailPayload = await getSourceSchemaDetail(connectionId, resolvedSchemaName);
      setSourceSchemaDetail(schemaDetailPayload);
      setTableNames(tablesPayload.tables);
      const resolvedTableName = tableName || tablesPayload.tables[0] || '';
      setSelectedTableName(resolvedTableName);
      if (!resolvedTableName) {
        setColumnsPreview([]);
        setSamples(null);
        setProfile(null);
        return;
      }
      const [columnsPayload, samplePayload, profilePayload, tableDetailPayload, relationshipPayload] = await Promise.all([
        listSourceColumns(connectionId, resolvedSchemaName, resolvedTableName),
        getSourceSampleRows(connectionId, 20, resolvedSchemaName, resolvedTableName),
        getSourceProfile(connectionId, resolvedSchemaName, resolvedTableName),
        getSourceTableDetail(connectionId, resolvedSchemaName, resolvedTableName),
        getTableRelationships(connectionId, resolvedSchemaName, resolvedTableName),
      ]);
      setColumnsPreview(columnsPayload.columns);
      setSamples(samplePayload);
      setProfile(profilePayload);
      setSourceTableDetail(tableDetailPayload);
      setRelationships(relationshipPayload);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to inspect source');
    }
  }

  useEffect(() => {
    void loadConnections();
  }, []);

  useEffect(() => {
    if (selectedConnectionId) {
      void loadInspection(selectedConnectionId);
    }
  }, [selectedConnectionId]);

  async function onUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = event.currentTarget.elements.namedItem('csv_file');
    if (!(input instanceof HTMLInputElement) || !input.files || input.files.length === 0) {
      setError('Select a CSV file first');
      return;
    }

    setLoading(true);
    try {
      const result = await uploadCsvSource(input.files[0], csvConnectionName || undefined);
      setUploadResult(result);
      setSelectedConnectionId(result.source_connection_id);
      await loadConnections();
      await loadInspection(result.source_connection_id);
      setCsvConnectionName('');
      input.value = '';
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to upload CSV');
    } finally {
      setLoading(false);
    }
  }

  async function onCreatePostgresConnection(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    try {
      const connection = await createPostgresSourceConnection({
        name: pgName,
        host: pgHost,
        port: Number(pgPort),
        database: pgDatabase,
        username: pgUsername,
        secret_backend: 'db_encrypted',
        secret_name: pgSecretName,
        password: pgPassword,
      });
      await testSourceConnection(connection.id);
      await introspectSourceConnection(connection.id, {
        include_schemas: includeSchemasRaw
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        include_tables: includeTablesRaw
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
      });
      setSelectedConnectionId(connection.id);
      await loadConnections();
      await loadInspection(connection.id);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create PostgreSQL connection');
    } finally {
      setLoading(false);
    }
  }

  async function onCreateGoogleSheetsConnection(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    try {
      const connection = await createGoogleSheetsSourceConnection({
        name: gsName,
        spreadsheet_id: gsSpreadsheetId || undefined,
        secret_backend: 'db_encrypted',
        secret_name: gsSecretName,
        service_account_json: gsServiceAccountJson,
      });
      await testSourceConnection(connection.id);
      const metadata = await getGoogleSheetsMetadata(connection.id, gsSpreadsheetId || undefined);
      setGsMetadata(metadata);
      if (metadata.tabs.length > 0) {
        setGsSelectedTab(metadata.tabs[0]);
      }
      setSelectedConnectionId(connection.id);
      await loadConnections();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create Google Sheets connection');
    } finally {
      setLoading(false);
    }
  }

  async function onSelectGoogleSheetTab() {
    if (!selectedConnectionId || !gsSelectedTab) {
      setError('Select connection and tab first');
      return;
    }
    setLoading(true);
    try {
      await selectGoogleSheetsTab(selectedConnectionId, {
        spreadsheet_id: gsSpreadsheetId || undefined,
        tab_name: gsSelectedTab,
      });
      await loadInspection(selectedConnectionId, 'public', gsSelectedTab);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to ingest selected Google Sheet tab');
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="grid">
      <article className="panel">
        <h3>Data Sources</h3>
        <p className="muted">Enterprise source catalog with schema explorer, profiles, and inferred relationships.</p>
        {error ? <p className="error">{error}</p> : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Data Sources Overview</h4>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Status</th>
                <th>Schemas</th>
                <th>Tables</th>
              </tr>
            </thead>
            <tbody>
              {overview.map((item) => (
                <tr key={item.id}>
                  <td>{item.name}</td>
                  <td>{item.source_system_key}</td>
                  <td>
                    <span className={`badge ${item.status === 'connected' ? 'success' : 'warn'}`}>{item.status}</span>
                  </td>
                  <td>{item.schema_count}</td>
                  <td>{item.table_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>CSV Upload Wizard</h4>
        <form className="grid" onSubmit={onUpload}>
          <input
            className="input"
            placeholder="Optional connection name"
            value={csvConnectionName}
            onChange={(event) => setCsvConnectionName(event.target.value)}
          />
          <input name="csv_file" type="file" className="input" accept=".csv,text/csv" />
          <button className="button" type="submit" disabled={loading}>
            {loading ? 'Uploading...' : 'Upload CSV'}
          </button>
        </form>
        {uploadResult ? (
          <p className="muted" style={{ marginTop: 10 }}>
            Uploaded <strong>{uploadResult.file_name}</strong> as table <strong>{uploadResult.table_name}</strong> ({uploadResult.row_count} rows)
          </p>
        ) : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>PostgreSQL Connection Wizard</h4>
        <form className="grid" onSubmit={onCreatePostgresConnection}>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Connection name" value={pgName} onChange={(event) => setPgName(event.target.value)} />
            <input className="input" style={{ flex: 1 }} placeholder="Host" value={pgHost} onChange={(event) => setPgHost(event.target.value)} />
          </div>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Port" value={pgPort} onChange={(event) => setPgPort(event.target.value)} />
            <input className="input" style={{ flex: 1 }} placeholder="Database" value={pgDatabase} onChange={(event) => setPgDatabase(event.target.value)} />
            <input className="input" style={{ flex: 1 }} placeholder="Username" value={pgUsername} onChange={(event) => setPgUsername(event.target.value)} />
          </div>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Password" type="password" value={pgPassword} onChange={(event) => setPgPassword(event.target.value)} />
            <input className="input" style={{ flex: 1 }} placeholder="Secret name" value={pgSecretName} onChange={(event) => setPgSecretName(event.target.value)} />
          </div>
          <input className="input" placeholder="Include schemas (comma-separated, optional)" value={includeSchemasRaw} onChange={(event) => setIncludeSchemasRaw(event.target.value)} />
          <input className="input" placeholder="Include tables (schema.table comma-separated, optional)" value={includeTablesRaw} onChange={(event) => setIncludeTablesRaw(event.target.value)} />
          <button className="button" type="submit" disabled={loading}>
            {loading ? 'Connecting...' : 'Create + Introspect'}
          </button>
        </form>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Google Sheets Connection Wizard</h4>
        <form className="grid" onSubmit={onCreateGoogleSheetsConnection}>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Connection name" value={gsName} onChange={(event) => setGsName(event.target.value)} />
            <input className="input" style={{ flex: 1 }} placeholder="Spreadsheet ID" value={gsSpreadsheetId} onChange={(event) => setGsSpreadsheetId(event.target.value)} />
          </div>
          <input className="input" placeholder="Secret name" value={gsSecretName} onChange={(event) => setGsSecretName(event.target.value)} />
          <textarea
            className="textarea"
            rows={5}
            placeholder="Service account JSON"
            value={gsServiceAccountJson}
            onChange={(event) => setGsServiceAccountJson(event.target.value)}
          />
          <button className="button" type="submit" disabled={loading}>
            {loading ? 'Connecting...' : 'Create + Load Spreadsheet'}
          </button>
        </form>
        {gsMetadata ? (
          <div className="grid" style={{ marginTop: 10 }}>
            <p className="muted" style={{ margin: 0 }}>
              Spreadsheet: <strong>{gsMetadata.spreadsheet_title}</strong>
            </p>
            <div className="row">
              <select className="select" style={{ minWidth: 240 }} value={gsSelectedTab} onChange={(event) => setGsSelectedTab(event.target.value)}>
                <option value="">Select tab</option>
                {gsMetadata.tabs.map((tab) => (
                  <option key={tab} value={tab}>{tab}</option>
                ))}
              </select>
              <button className="button ghost" type="button" onClick={() => void onSelectGoogleSheetTab()} disabled={loading || !gsSelectedTab}>
                Ingest Selected Tab
              </button>
            </div>
          </div>
        ) : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Source Connections</h4>
        <select
          className="select"
          value={selectedConnectionId}
          onChange={(event) => setSelectedConnectionId(event.target.value)}
        >
          <option value="">Select source connection</option>
          {connections.map((connection) => (
            <option key={connection.id} value={connection.id}>
              {connection.name} ({connection.source_system_key}) - {connection.status}
            </option>
          ))}
        </select>
      </article>

      {sourceDetail ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Source Detail</h4>
          <div className="row">
            <span className="badge info">{sourceDetail.source_system_key}</span>
            <span className={`badge ${sourceDetail.status === 'connected' ? 'success' : 'warn'}`}>{sourceDetail.status}</span>
            <button className="button ghost" type="button" onClick={() => void onInferRelationships()} disabled={loading}>
              {loading ? 'Running...' : 'Infer Relationships'}
            </button>
          </div>
          <p className="muted" style={{ marginTop: 8 }}>Schemas: {sourceDetail.schemas.join(', ') || '-'}</p>
          {inferenceResult ? (
            <div className="row" style={{ marginTop: 8 }}>
              <span className="badge info">tables: {inferenceResult.table_count}</span>
              <span className="badge info">pk candidates: {inferenceResult.candidate_primary_keys}</span>
              <span className="badge info">fk candidates: {inferenceResult.candidate_foreign_keys}</span>
              <span className="badge success">relationships: {inferenceResult.relationships_created}</span>
            </div>
          ) : null}
        </article>
      ) : null}

      {selectedConnectionId ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Schema Explorer</h4>
          <div className="row">
            <select
              className="select"
              style={{ minWidth: 240 }}
              value={selectedSchemaName}
              onChange={(event) => {
                const nextSchema = event.target.value;
                setSelectedSchemaName(nextSchema);
                void loadInspection(selectedConnectionId, nextSchema, undefined);
              }}
            >
              <option value="">Select schema</option>
              {schemaNames.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </select>
            <select
              className="select"
              style={{ minWidth: 240 }}
              value={selectedTableName}
              onChange={(event) => {
                const nextTable = event.target.value;
                setSelectedTableName(nextTable);
                if (selectedSchemaName) {
                  void loadInspection(selectedConnectionId, selectedSchemaName, nextTable);
                }
              }}
            >
              <option value="">Select table</option>
              {tableNames.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </select>
          </div>
        </article>
      ) : null}

      {sourceSchemaDetail ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Schema Browser</h4>
          <p className="muted">{sourceSchemaDetail.schema_name}</p>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Table</th>
                  <th>Rows</th>
                </tr>
              </thead>
              <tbody>
                {sourceSchemaDetail.tables.map((table) => (
                  <tr key={table.name}>
                    <td>{table.name}</td>
                    <td>{table.row_count ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}

      {schemaPreview ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Table Detail</h4>
          <p className="muted">{schemaPreview.schema_name}.{schemaPreview.table_name}</p>
          {sourceTableDetail && sourceTableDetail.candidate_primary_keys.length > 0 ? (
            <div className="row" style={{ marginBottom: 8 }}>
              {sourceTableDetail.candidate_primary_keys.map((pk) => (
                <span key={pk.column} className="badge info">
                  PK? {pk.column} ({pk.score})
                </span>
              ))}
            </div>
          ) : null}
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Column</th>
                  <th>Type</th>
                  <th>Nullable</th>
                </tr>
              </thead>
              <tbody>
                {columnsPreview.map((column) => (
                  <tr key={column.name}>
                    <td>{column.name}</td>
                    <td>{column.data_type ?? 'string'}</td>
                    <td>{column.is_nullable ? 'yes' : 'no'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}

      {samples ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Sample Rows</h4>
          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{JSON.stringify(samples.rows, null, 2)}</pre>
        </article>
      ) : null}

      {profile ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Profile Summary Cards</h4>
          <div className="row">
            <span className="badge info">rows: {String((profile.profile as Record<string, unknown>).row_count ?? '-')}</span>
            <span className="badge info">columns: {columnsPreview.length}</span>
          </div>
          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{JSON.stringify(profile.profile, null, 2)}</pre>
        </article>
      ) : null}

      {relationships ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Inferred Relationships</h4>
          {relationships.relationships.length === 0 ? (
            <p className="muted">No inferred relationships yet.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>From</th>
                    <th>To</th>
                    <th>Type</th>
                    <th>Confidence</th>
                    <th>Status</th>
                    <th>Rationale</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {relationships.relationships.map((row) => (
                    <tr key={row.id}>
                      <td>{row.from_table}.{row.from_column}</td>
                      <td>{row.to_table}.{row.to_column}</td>
                      <td>{row.relationship_type}</td>
                      <td>{row.confidence_score ?? '-'}</td>
                      <td>
                        <span className={`badge ${row.review_status === 'accepted' ? 'success' : row.review_status === 'rejected' ? 'danger' : 'warn'}`}>
                          {row.review_status ?? 'pending'}
                        </span>
                      </td>
                      <td>{row.rationale ?? '-'}</td>
                      <td>
                        <div className="row">
                          <button
                            className="button ghost"
                            type="button"
                            onClick={() => void onReviewRelationship(row.id, 'accepted')}
                            disabled={loading}
                          >
                            Accept
                          </button>
                          <button
                            className="button ghost"
                            type="button"
                            onClick={() => void onReviewRelationship(row.id, 'rejected')}
                            disabled={loading}
                          >
                            Reject
                          </button>
                          <button
                            className="button ghost"
                            type="button"
                            onClick={() => void onEditRelationship(row)}
                            disabled={loading}
                          >
                            Edit
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>
      ) : null}
    </section>
  );
}

function PipelineGeneratorPage() {
  const [projectName, setProjectName] = useState('');
  const [businessGoal, setBusinessGoal] = useState('');
  const [targetPlatform, setTargetPlatform] = useState('snowflake');
  const [designPattern, setDesignPattern] = useState<'medallion' | 'star_schema' | 'staging_mart'>('medallion');
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [selectedTablesRaw, setSelectedTablesRaw] = useState('');
  const [selectedProviderConfigId, setSelectedProviderConfigId] = useState('');
  const [selectedModelId, setSelectedModelId] = useState('');
  const [compareModelIds, setCompareModelIds] = useState<string[]>([]);
  const [selectedTemplateName, setSelectedTemplateName] = useState('pipeline.requirement_intake');
  const [renderedPrompt, setRenderedPrompt] = useState<string | null>(null);
  const [resultMeta, setResultMeta] = useState<Record<string, unknown> | null>(null);
  const [compareSession, setCompareSession] = useState<PipelineCompareSession | null>(null);
  const [planJob, setPlanJob] = useState<PipelineJobExecution | null>(null);
  const [artifactJob, setArtifactJob] = useState<PipelineJobExecution | null>(null);
  const [generatedPlanId, setGeneratedPlanId] = useState<string | null>(null);
  const [review, setReview] = useState<PipelinePlanReview | null>(null);
  const [reviewPlanIdInput, setReviewPlanIdInput] = useState('');
  const [reviewAssumptionsText, setReviewAssumptionsText] = useState('');
  const [reviewRelationshipsText, setReviewRelationshipsText] = useState('');
  const [reviewNotes, setReviewNotes] = useState('');
  const [artifactTargetFormat, setArtifactTargetFormat] = useState<
    'generic_sql_dbt' | 'postgresql_dbt' | 'snowflake_dbt' | 'bigquery_dbt' | 'redshift_dbt' | 'databricks_dbt'
  >('generic_sql_dbt');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [templates, setTemplates] = useState<PromptTemplate[]>([]);
  const [sourceConnections, setSourceConnections] = useState<SourceConnection[]>([]);
  const [registry, setRegistry] = useState<RegistryProviderItem[]>([]);
  const [recentIntakes, setRecentIntakes] = useState<RequirementIntakeSummary[]>([]);

  const modelOptions = useMemo(
    () =>
      registry.flatMap((provider) =>
        provider.models.map((model) => ({
          llmModelId: model.llm_model_id,
          providerConfigId: provider.provider_config_id,
          providerName: provider.provider_name,
          modelName: model.model_name,
        })),
      ),
    [registry],
  );

  useEffect(() => {
    async function load() {
      try {
        const [templatesPayload, sourcesPayload, registryPayload, intakePayload] = await Promise.all([
          listPromptTemplates(),
          listSourceConnections(),
          listModelRegistry(false),
          listRequirementIntakes(20),
        ]);
        setTemplates(templatesPayload);
        setSourceConnections(sourcesPayload);
        setRegistry(registryPayload);
        setRecentIntakes(intakePayload.items);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to load pipeline generator data');
      }
    }
    void load();
  }, []);

  useEffect(() => {
    if (!planJob || ['succeeded', 'failed'].includes(planJob.status)) {
      return;
    }
    const handle = setInterval(() => {
      void (async () => {
        try {
          const latest = await getPipelineJob(planJob.id);
          setPlanJob(latest);
          if (latest.status === 'succeeded') {
            const planId = typeof latest.result?.pipeline_plan_id === 'string' ? latest.result.pipeline_plan_id : null;
            setGeneratedPlanId(planId);
          }
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Unable to poll pipeline planning job');
        }
      })();
    }, 2000);
    return () => clearInterval(handle);
  }, [planJob?.id, planJob?.status]);

  useEffect(() => {
    if (!artifactJob || ['succeeded', 'failed'].includes(artifactJob.status)) {
      return;
    }
    const handle = setInterval(() => {
      void (async () => {
        try {
          const latest = await getPipelineJob(artifactJob.id);
          setArtifactJob(latest);
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Unable to poll artifact generation job');
        }
      })();
    }, 2000);
    return () => clearInterval(handle);
  }, [artifactJob?.id, artifactJob?.status]);

  function toggleSource(connectionId: string) {
    setSelectedSourceIds((prev) =>
      prev.includes(connectionId) ? prev.filter((item) => item !== connectionId) : [...prev, connectionId],
    );
  }

  function toggleCompareModel(modelId: string) {
    setCompareModelIds((prev) => (prev.includes(modelId) ? prev.filter((item) => item !== modelId) : [...prev, modelId]));
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const response = await submitRequirementIntake({
        project_name: projectName,
        business_goal: businessGoal,
        selected_source_connection_ids: selectedSourceIds,
        selected_tables: selectedTablesRaw
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        target_platform: targetPlatform,
        design_pattern: designPattern,
        selected_provider_config_id: selectedProviderConfigId || undefined,
        selected_llm_model_id: selectedModelId || undefined,
        compare_llm_model_ids: compareModelIds,
        template_name: selectedTemplateName,
        metadata: { source: 'pipeline_generator_wizard' },
      });
      setRenderedPrompt(response.rendered_prompt);
      setResultMeta(response.rendered_prompt_metadata);
      const refreshed = await listRequirementIntakes(20);
      setRecentIntakes(refreshed.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit requirements');
    } finally {
      setSaving(false);
    }
  }

  async function onRunCompare() {
    if (compareModelIds.length < 2) {
      setError('Select at least two models for compare mode');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const session = await runPipelineCompare({
        requirement_text: businessGoal,
        selected_source_connection_ids: selectedSourceIds,
        selected_tables: selectedTablesRaw
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        llm_model_ids: compareModelIds,
      });
      setCompareSession(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to run compare mode');
    } finally {
      setSaving(false);
    }
  }

  async function onRunPlanJob() {
    if (!businessGoal.trim()) {
      setError('Business goal is required to run planning');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const selected = modelOptions.find((item) => item.llmModelId === selectedModelId);
      const job = await submitPipelinePlanJob({
        requirement_text: businessGoal,
        selected_source_connection_ids: selectedSourceIds,
        selected_tables: selectedTablesRaw
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        provider_config_id: selected?.providerConfigId || undefined,
        model_name: selected?.modelName || undefined,
        metadata: { source: 'pipeline_generator_ui' },
      });
      setPlanJob(job);
      setGeneratedPlanId(
        typeof job.result?.pipeline_plan_id === 'string' ? job.result.pipeline_plan_id : null,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit planning job');
    } finally {
      setSaving(false);
    }
  }

  async function onRunArtifactJob() {
    if (!generatedPlanId) {
      setError('Generate a pipeline plan first.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const job = await submitPipelineArtifactJob(generatedPlanId, {
        target_format: artifactTargetFormat,
        metadata: { source: 'pipeline_generator_ui' },
      });
      setArtifactJob(job);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit artifact job');
    } finally {
      setSaving(false);
    }
  }

  async function onLoadReview() {
    const planId = (reviewPlanIdInput || generatedPlanId || '').trim();
    if (!planId) {
      setError('Plan ID is required for review');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const payload = await getPipelinePlanReview(planId);
      setReview(payload);
      setReviewPlanIdInput(planId);
      setReviewAssumptionsText(payload.assumptions.join('\n'));
      setReviewRelationshipsText(payload.inferred_relationships.join('\n'));
      setReviewNotes('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load plan review');
    } finally {
      setSaving(false);
    }
  }

  async function onSaveReviewEdits() {
    if (!review) return;
    setSaving(true);
    setError(null);
    try {
      const payload = await updatePipelinePlanReview(review.pipeline_plan_id, {
        assumptions: reviewAssumptionsText.split('\n').map((item) => item.trim()).filter(Boolean),
        inferred_relationships: reviewRelationshipsText.split('\n').map((item) => item.trim()).filter(Boolean),
        notes: reviewNotes || undefined,
      });
      setReview(payload);
      setReviewNotes('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save review edits');
    } finally {
      setSaving(false);
    }
  }

  async function onRegenerateFromReview() {
    if (!review) return;
    setSaving(true);
    setError(null);
    try {
      const regenerated = await regeneratePipelinePlanFromReview(review.pipeline_plan_id, {
        notes: reviewNotes || undefined,
      });
      setGeneratedPlanId(regenerated.id);
      setReviewPlanIdInput(regenerated.id);
      const refreshed = await getPipelinePlanReview(review.pipeline_plan_id);
      setReview(refreshed);
      setReviewNotes('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to regenerate from review');
    } finally {
      setSaving(false);
    }
  }

  async function onApproveReview() {
    if (!review) return;
    setSaving(true);
    setError(null);
    try {
      const payload = await approvePipelinePlanReview(review.pipeline_plan_id);
      setReview(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to approve reviewed plan');
    } finally {
      setSaving(false);
    }
  }

  async function onSelectFinalPlan(planId: string) {
    if (!compareSession) return;
    setSaving(true);
    setError(null);
    try {
      const session = await selectFinalComparedPlan(compareSession.session_id, planId);
      setCompareSession(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to select final plan');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="grid">
      <article className="panel">
        <h3>Pipeline Generator</h3>
        <p className="muted">Wizard Step: Requirement Intake</p>
        {error ? <p className="error">{error}</p> : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Requirement Intake</h4>
        <form className="grid" onSubmit={onSubmit}>
          <input
            required
            className="input"
            placeholder="Project Name"
            value={projectName}
            onChange={(event) => setProjectName(event.target.value)}
          />
          <textarea
            required
            rows={4}
            className="textarea"
            placeholder="Business Goal"
            value={businessGoal}
            onChange={(event) => setBusinessGoal(event.target.value)}
          />
          <div className="row">
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Target Platform (e.g. snowflake, bigquery, databricks)"
              value={targetPlatform}
              onChange={(event) => setTargetPlatform(event.target.value)}
            />
            <select
              className="select"
              value={designPattern}
              onChange={(event) => setDesignPattern(event.target.value as 'medallion' | 'star_schema' | 'staging_mart')}
            >
              <option value="medallion">medallion</option>
              <option value="star_schema">star schema</option>
              <option value="staging_mart">staging + mart</option>
            </select>
          </div>

          <input
            className="input"
            placeholder="Selected tables (comma separated: schema.table)"
            value={selectedTablesRaw}
            onChange={(event) => setSelectedTablesRaw(event.target.value)}
          />

          <select className="select" value={selectedTemplateName} onChange={(event) => setSelectedTemplateName(event.target.value)}>
            <option value="pipeline.requirement_intake">pipeline.requirement_intake</option>
            {templates.map((template) => (
              <option key={template.id} value={template.name}>{template.name}</option>
            ))}
          </select>

          <div className="grid two">
            <div>
              <p className="muted" style={{ margin: '0 0 6px' }}>Selected Sources</p>
              <div className="grid">
                {sourceConnections.map((connection) => (
                  <label className="row" key={connection.id} style={{ margin: 0 }}>
                    <input
                      type="checkbox"
                      checked={selectedSourceIds.includes(connection.id)}
                      onChange={() => toggleSource(connection.id)}
                    />
                    <span>{connection.name} ({connection.source_system_key})</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <p className="muted" style={{ margin: '0 0 6px' }}>Primary Model</p>
              <select
                className="select"
                value={selectedModelId}
                onChange={(event) => {
                  const value = event.target.value;
                  setSelectedModelId(value);
                  const selected = modelOptions.find((item) => item.llmModelId === value);
                  setSelectedProviderConfigId(selected?.providerConfigId ?? '');
                }}
              >
                <option value="">Select model</option>
                {modelOptions.map((model) => (
                  <option key={`${model.providerConfigId}-${model.llmModelId}`} value={model.llmModelId}>
                    {model.providerName}/{model.modelName}
                  </option>
                ))}
              </select>
              <p className="muted" style={{ margin: '8px 0 6px' }}>Compare Mode Models (optional)</p>
              <div className="grid" style={{ maxHeight: 180, overflow: 'auto' }}>
                {modelOptions.map((model) => (
                  <label className="row" key={`compare-${model.llmModelId}`} style={{ margin: 0 }}>
                    <input
                      type="checkbox"
                      checked={compareModelIds.includes(model.llmModelId)}
                      onChange={() => toggleCompareModel(model.llmModelId)}
                    />
                    <span>{model.providerName}/{model.modelName}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>

          <button className="button" type="submit" disabled={saving}>
            {saving ? 'Submitting...' : 'Generate Planning Prompt'}
          </button>
          <button className="button ghost" type="button" disabled={saving || compareModelIds.length < 2} onClick={() => void onRunCompare()}>
            {saving ? 'Running...' : 'Run Multi-LLM Compare'}
          </button>
          <button className="button ghost" type="button" disabled={saving} onClick={() => void onRunPlanJob()}>
            {saving ? 'Submitting...' : 'Run Pipeline Planning Job'}
          </button>
          <select className="select" value={artifactTargetFormat} onChange={(event) => setArtifactTargetFormat(event.target.value as typeof artifactTargetFormat)}>
            <option value="generic_sql_dbt">generic_sql_dbt</option>
            <option value="postgresql_dbt">postgresql_dbt</option>
            <option value="snowflake_dbt">snowflake_dbt</option>
            <option value="bigquery_dbt">bigquery_dbt</option>
            <option value="redshift_dbt">redshift_dbt</option>
            <option value="databricks_dbt">databricks_dbt</option>
          </select>
          <button className="button ghost" type="button" disabled={saving || !generatedPlanId} onClick={() => void onRunArtifactJob()}>
            {saving ? 'Submitting...' : 'Run Artifact Generation Job'}
          </button>
        </form>
      </article>

      {planJob ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Planning Job Status</h4>
          <div className="row">
            <span className="badge info">job: {planJob.id}</span>
            <span className={`badge ${planJob.status === 'succeeded' ? 'success' : planJob.status === 'failed' ? 'danger' : 'warn'}`}>
              {planJob.status}
            </span>
            <span className="badge info">progress: {planJob.progress_pct}%</span>
          </div>
          {generatedPlanId ? <p className="muted">Generated plan ID: {generatedPlanId}</p> : null}
          {planJob.error_message ? <p className="error">{planJob.error_message}</p> : null}
        </article>
      ) : null}

      {artifactJob ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Artifact Job Status</h4>
          <div className="row">
            <span className="badge info">job: {artifactJob.id}</span>
            <span className={`badge ${artifactJob.status === 'succeeded' ? 'success' : artifactJob.status === 'failed' ? 'danger' : 'warn'}`}>
              {artifactJob.status}
            </span>
            <span className="badge info">progress: {artifactJob.progress_pct}%</span>
          </div>
          {artifactJob.error_message ? <p className="error">{artifactJob.error_message}</p> : null}
          {artifactJob.status === 'succeeded' ? (
            <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{JSON.stringify(artifactJob.result, null, 2)}</pre>
          ) : null}
        </article>
      ) : null}

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Human Review Workflow</h4>
        <p className="muted">Review/edit assumptions and inferred relationships before final approval.</p>
        <div className="row">
          <input
            className="input"
            style={{ flex: 1 }}
            placeholder="Pipeline plan ID"
            value={reviewPlanIdInput}
            onChange={(event) => setReviewPlanIdInput(event.target.value)}
          />
          <button className="button ghost" type="button" onClick={() => void onLoadReview()} disabled={saving}>
            Load Review
          </button>
        </div>
      </article>

      {review ? (
        <article className="panel">
          <div className="row">
            <span className="badge info">plan: {review.pipeline_plan_id}</span>
            <span className={`badge ${review.status === 'approved' ? 'success' : review.status === 'reviewed' ? 'warn' : 'info'}`}>
              {review.status}
            </span>
            <span className="badge info">history: {review.history.length}</span>
          </div>
          <div className="grid two" style={{ marginTop: 10 }}>
            <textarea
              rows={8}
              className="textarea"
              placeholder="Assumptions (one per line)"
              value={reviewAssumptionsText}
              onChange={(event) => setReviewAssumptionsText(event.target.value)}
            />
            <textarea
              rows={8}
              className="textarea"
              placeholder="Inferred relationships (one per line)"
              value={reviewRelationshipsText}
              onChange={(event) => setReviewRelationshipsText(event.target.value)}
            />
          </div>
          <textarea
            rows={3}
            className="textarea"
            placeholder="Review notes (optional)"
            value={reviewNotes}
            onChange={(event) => setReviewNotes(event.target.value)}
          />
          <div className="row">
            <button className="button" type="button" onClick={() => void onSaveReviewEdits()} disabled={saving}>
              Save Edits
            </button>
            <button className="button ghost" type="button" onClick={() => void onRegenerateFromReview()} disabled={saving}>
              Regenerate
            </button>
            <button className="button ghost" type="button" onClick={() => void onApproveReview()} disabled={saving}>
              Approve Plan
            </button>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Action</th>
                  <th>Notes</th>
                  <th>Regenerated Plan</th>
                </tr>
              </thead>
              <tbody>
                {review.history.map((item) => (
                  <tr key={item.id}>
                    <td>{new Date(item.created_at).toLocaleString()}</td>
                    <td>{item.action_type}</td>
                    <td>{item.notes ?? '-'}</td>
                    <td>{item.regenerated_plan_id ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}

      {renderedPrompt ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Rendered Prompt</h4>
          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{renderedPrompt}</pre>
          <p className="muted" style={{ marginTop: 10 }}>Rendered metadata</p>
          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{JSON.stringify(resultMeta ?? {}, null, 2)}</pre>
        </article>
      ) : null}

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Recent Intake Requests</h4>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Pattern</th>
                <th>Target</th>
                <th>Status</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {recentIntakes.map((item) => (
                <tr key={item.id}>
                  <td>{item.project_name}</td>
                  <td>{item.design_pattern}</td>
                  <td>{item.target_platform}</td>
                  <td><span className="badge info">{item.status}</span></td>
                  <td>{new Date(item.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      {compareSession ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Compare Mode Results</h4>
          <div className="row" style={{ marginBottom: 10 }}>
            <span className="badge info">session: {compareSession.session_id}</span>
            <span className={`badge ${compareSession.status === 'finalized' ? 'success' : 'warn'}`}>{compareSession.status}</span>
            {compareSession.selected_final_plan_id ? (
              <span className="badge success">final plan selected</span>
            ) : null}
          </div>
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 1200 }}>
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Status</th>
                  <th>Latency</th>
                  <th>Tokens</th>
                  <th>Summary</th>
                  <th>Assumptions</th>
                  <th>Suggested Layers</th>
                  <th>Fact/Dim Proposal</th>
                  <th>Quality Rules</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {compareSession.results.map((result) => (
                  <tr key={result.id}>
                    <td>{result.provider_name ?? '-'} / {result.model_name ?? '-'}</td>
                    <td>
                      <span className={`badge ${result.status === 'success' ? 'success' : 'danger'}`}>
                        {result.status}
                      </span>
                    </td>
                    <td>{result.latency_ms ?? '-'}</td>
                    <td>
                      {(result.prompt_tokens ?? 0) + (result.completion_tokens ?? 0)}
                    </td>
                    <td>{result.plan?.summary ?? result.error_message ?? '-'}</td>
                    <td>{result.plan?.assumptions.join('; ') ?? '-'}</td>
                    <td>{result.plan?.layer_design.map((layer) => `${layer.layer}`).join(' -> ') ?? '-'}</td>
                    <td>
                      F: {result.plan?.candidate_fact_tables.join(', ') ?? '-'}
                      <br />
                      D: {result.plan?.candidate_dimension_tables.join(', ') ?? '-'}
                    </td>
                    <td>{result.plan?.data_quality_rules.join('; ') ?? '-'}</td>
                    <td>
                      {result.pipeline_plan_id ? (
                        <button
                          className="button ghost"
                          type="button"
                          onClick={() => void onSelectFinalPlan(result.pipeline_plan_id!)}
                          disabled={saving}
                        >
                          {compareSession.selected_final_plan_id === result.pipeline_plan_id ? 'Selected' : 'Select Final'}
                        </button>
                      ) : (
                        '-'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}
    </section>
  );
}

function PipelineProjectsPage() {
  const [projects, setProjects] = useState<PipelineProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [projectDetail, setProjectDetail] = useState<PipelineProjectDetail | null>(null);
  const [versions, setVersions] = useState<PipelineVersion[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState('');
  const [artifacts, setArtifacts] = useState<Array<{ id: string; relative_path: string; artifact_type: string; byte_size: number; storage_uri: string | null }>>([]);
  const [artifactContent, setArtifactContent] = useState<string>('');
  const [artifactPath, setArtifactPath] = useState('');
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [description, setDescription] = useState('');
  const [changeNotes, setChangeNotes] = useState('');
  const [deploymentMode, setDeploymentMode] = useState<DeploymentMode>('platform-managed');
  const [error, setError] = useState<string | null>(null);

  async function loadProjects() {
    try {
      const rows = await listPipelineProjects();
      setProjects(rows);
      if (!selectedProjectId && rows.length > 0) {
        setSelectedProjectId(rows[0].id);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load projects');
    }
  }

  async function loadProject(projectId: string) {
    try {
      const [detail, versionRows] = await Promise.all([
        getPipelineProject(projectId),
        listPipelineVersions(projectId),
      ]);
      setProjectDetail(detail);
      setVersions(versionRows);
      const firstVersionId = versionRows[0]?.id ?? '';
      setSelectedVersionId(firstVersionId);
      if (firstVersionId) {
        const files = await listPipelineVersionArtifacts(projectId, firstVersionId);
        setArtifacts(files);
      } else {
        setArtifacts([]);
      }
      setArtifactContent('');
      setArtifactPath('');
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load project detail');
    }
  }

  useEffect(() => {
    void loadProjects();
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const payload = await getWorkspaceDeploymentMode();
        setDeploymentMode(payload.deployment_mode);
      } catch {
        // keep default if workspace deployment mode is unavailable
      }
    })();
  }, []);

  useEffect(() => {
    if (selectedProjectId) {
      void loadProject(selectedProjectId);
    }
  }, [selectedProjectId]);

  async function onCreateProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await createPipelineProject({
        name,
        slug,
        description,
        deployment_mode: deploymentMode,
        state: 'draft',
        change_notes: changeNotes || undefined,
      });
      setName('');
      setSlug('');
      setDescription('');
      setChangeNotes('');
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create project');
    }
  }

  async function onApproveVersion(versionId: string) {
    if (!selectedProjectId) return;
    try {
      await approvePipelineVersion(selectedProjectId, versionId, 'Approved via UI');
      await loadProject(selectedProjectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to approve version');
    }
  }

  async function onSelectVersion(versionId: string) {
    if (!selectedProjectId) return;
    setSelectedVersionId(versionId);
    try {
      const files = await listPipelineVersionArtifacts(selectedProjectId, versionId);
      setArtifacts(files);
      setArtifactContent('');
      setArtifactPath('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load artifacts');
    }
  }

  async function onOpenArtifact(artifactId: string) {
    if (!selectedProjectId || !selectedVersionId) return;
    try {
      const content = await getPipelineVersionArtifactContent(selectedProjectId, selectedVersionId, artifactId);
      setArtifactContent(content.content_text);
      setArtifactPath(content.relative_path);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to fetch artifact content');
    }
  }

  async function onExportVersion(versionId: string) {
    if (!selectedProjectId) return;
    try {
      const { blob, filename } = await exportPipelineVersionZip(selectedProjectId, versionId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to export artifacts');
    }
  }

  return (
    <section className="grid">
      <article className="panel">
        <h3>Pipeline Projects</h3>
        <p className="muted">Project lifecycle with version history and approval workflow.</p>
        {error ? <p className="error">{error}</p> : null}
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Create Project</h4>
        <form className="grid" onSubmit={onCreateProject}>
          <input className="input" required placeholder="Project name" value={name} onChange={(event) => setName(event.target.value)} />
          <input className="input" required placeholder="Slug (e.g. sales-analytics)" value={slug} onChange={(event) => setSlug(event.target.value)} />
          <textarea className="textarea" rows={3} placeholder="Description" value={description} onChange={(event) => setDescription(event.target.value)} />
          <select className="select" value={deploymentMode} onChange={(event) => setDeploymentMode(event.target.value as DeploymentMode)}>
            <option value="platform-managed">platform-managed</option>
            <option value="customer-managed">customer-managed</option>
            <option value="hybrid">hybrid</option>
          </select>
          <input className="input" placeholder="Initial change notes (optional)" value={changeNotes} onChange={(event) => setChangeNotes(event.target.value)} />
          <button className="button" type="submit">Create Project</button>
        </form>
      </article>

      <article className="panel">
        <h4 style={{ marginBottom: 8 }}>Project List</h4>
        <select className="select" value={selectedProjectId} onChange={(event) => setSelectedProjectId(event.target.value)}>
          <option value="">Select project</option>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>{project.name} ({project.slug})</option>
          ))}
        </select>
      </article>

      {projectDetail ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Project Detail</h4>
          <p className="muted" style={{ margin: 0 }}>{projectDetail.project.name} / {projectDetail.project.slug}</p>
          <p className="muted">{projectDetail.project.description || '-'}</p>
          <div className="row">
            <span className="badge info">status: {projectDetail.project.status}</span>
            <span className="badge info">deployment: {projectDetail.project.deployment_mode}</span>
            {projectDetail.latest_version ? (
              <span className="badge success">latest v{projectDetail.latest_version.version_number}</span>
            ) : null}
          </div>
        </article>
      ) : null}

      {versions.length > 0 ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Version History</h4>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>State</th>
                  <th>Model</th>
                  <th>Artifacts</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((version) => (
                  <tr key={version.id}>
                    <td>v{version.version_number}</td>
                    <td>
                      <span className={`badge ${version.state === 'approved' ? 'success' : version.state === 'generated' ? 'info' : 'warn'}`}>
                        {version.state}
                      </span>
                    </td>
                    <td>{version.generated_provider_name ?? '-'} / {version.generated_model_name ?? '-'}</td>
                    <td>{version.artifact_count}</td>
                    <td>{new Date(version.created_at).toLocaleString()}</td>
                    <td>
                      <div className="row">
                        <button className="button ghost" type="button" onClick={() => void onSelectVersion(version.id)}>
                          Review
                        </button>
                        <button className="button ghost" type="button" onClick={() => void onExportVersion(version.id)}>
                          Export ZIP
                        </button>
                        {version.state !== 'approved' ? (
                          <button className="button ghost" type="button" onClick={() => void onApproveVersion(version.id)}>
                            Approve
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}

      {selectedVersionId ? (
        <article className="panel">
          <h4 style={{ marginBottom: 8 }}>Artifact Files</h4>
          {artifacts.length === 0 ? (
            <p className="muted">No artifacts for this version.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Path</th>
                    <th>Type</th>
                    <th>Size</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {artifacts.map((file) => (
                    <tr key={file.id}>
                      <td>{file.relative_path}</td>
                      <td>{file.artifact_type}</td>
                      <td>{file.byte_size}</td>
                      <td>
                        <button className="button ghost" type="button" onClick={() => void onOpenArtifact(file.id)}>
                          Open
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {artifactPath ? <p className="muted" style={{ marginTop: 8 }}>{artifactPath}</p> : null}
          {artifactContent ? <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{artifactContent}</pre> : null}
        </article>
      ) : null}
    </section>
  );
}

function AppShell() {
  const navigate = useNavigate();
  const [me, setMe] = useState<MeResponse | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [providerCount, setProviderCount] = useState(0);
  const [modelCount, setModelCount] = useState(0);
  const [sourceCount, setSourceCount] = useState(0);
  const [projectCount, setProjectCount] = useState(0);
  const [recentGenerations, setRecentGenerations] = useState(0);
  const [tab, setTab] = useState<
    'dashboard' | 'pipeline-generator' | 'pipeline-projects' | 'prompt-history' | 'data-sources' | 'models-registry' | 'workspace-model-settings' | 'admin-settings' | 'audit-logs'
  >('dashboard');

  const isAdmin = useMemo(() => me?.permissions.includes('auth.manage') ?? false, [me]);
  const canManageWorkspace = useMemo(() => me?.permissions.includes('workspace.manage') ?? false, [me]);
  const canWritePipelines = useMemo(() => me?.permissions.includes('pipeline.write') ?? false, [me]);

  useEffect(() => {
    async function bootstrap() {
      try {
        const [mePayload, workspacePayload] = await Promise.all([getMe(), getWorkspaces()]);
        setMe(mePayload);
        setWorkspaces(workspacePayload);
        const [registry, sources, projects, intakes] = await Promise.all([
          listModelRegistry(false),
          listSourceConnections(),
          listPipelineProjects(),
          listRequirementIntakes(10),
        ]);
        setProviderCount(registry.length);
        setModelCount(registry.reduce((acc, provider) => acc + provider.models.length, 0));
        setSourceCount(sources.length);
        setProjectCount(projects.length);
        setRecentGenerations(intakes.items.length);
      } catch {
        localStorage.removeItem('aidpg_token');
        navigate('/login', { replace: true });
      }
    }
    void bootstrap();
  }, [navigate]);

  async function onWorkspaceChange(event: React.ChangeEvent<HTMLSelectElement>) {
    const workspaceId = event.target.value;
    const response = await switchWorkspace(workspaceId);
    localStorage.setItem('aidpg_token', response.access_token);
    localStorage.setItem('aidpg_workspace_id', response.workspace_id);
    const refreshed = await getMe();
    setMe(refreshed);
  }

  async function onLogout() {
    try {
      await logout();
    } finally {
      localStorage.removeItem('aidpg_token');
      localStorage.removeItem('aidpg_workspace_id');
      navigate('/login', { replace: true });
    }
  }

  if (!me) {
    return <main className="shell">Loading...</main>;
  }

  const navItems: Array<{
    key: typeof tab;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    requires?: 'pipeline' | 'workspace' | 'admin';
  }> = [
    { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { key: 'pipeline-generator', label: 'Pipeline Generator', icon: Bot, requires: 'pipeline' },
    { key: 'pipeline-projects', label: 'Pipeline Projects', icon: FolderKanban, requires: 'pipeline' },
    { key: 'prompt-history', label: 'Prompt History', icon: BellRing, requires: 'workspace' },
    { key: 'data-sources', label: 'Data Sources', icon: Database, requires: 'workspace' },
    { key: 'models-registry', label: 'Models Registry', icon: PlugZap, requires: 'workspace' },
    { key: 'workspace-model-settings', label: 'Workspace Models', icon: Settings2, requires: 'workspace' },
    { key: 'admin-settings', label: 'Admin Settings', icon: ShieldCheck, requires: 'admin' },
    { key: 'audit-logs', label: 'Audit Logs', icon: BellRing, requires: 'admin' },
  ];

  function canView(item: (typeof navItems)[number]) {
    if (item.requires === 'admin') return isAdmin;
    if (item.requires === 'workspace') return canManageWorkspace;
    if (item.requires === 'pipeline') return canWritePipelines;
    return true;
  }

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto flex max-w-[1500px] gap-4 px-4 py-4 lg:gap-6 lg:px-6">
        <aside className="hidden w-72 shrink-0 rounded-2xl border border-border bg-white p-4 shadow-panel lg:flex lg:flex-col">
          <div className="mb-5">
            <p className="text-xs uppercase tracking-[0.15em] text-muted">AI Data Pipeline Generator</p>
            <h1 className="mt-2 text-lg font-bold">Enterprise Control Plane</h1>
            <p className="mt-1 text-xs text-muted">Data sources, planning, governance, approvals.</p>
          </div>
          <div className="mb-4 rounded-xl border border-border bg-slate-50 p-3">
            <p className="text-xs text-muted">Signed in</p>
            <p className="text-sm font-semibold">{me.user.email}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Badge variant="success">{me.role}</Badge>
              <Badge variant="info">{me.workspace.name}</Badge>
            </div>
          </div>
          <nav className="space-y-1">
            {navItems.filter(canView).map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setTab(item.key)}
                className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-medium transition ${
                  tab === item.key ? 'bg-blue-50 text-primary' : 'text-slate-700 hover:bg-slate-50'
                }`}
              >
                <item.icon className="h-4 w-4" />
                {item.label}
              </button>
            ))}
          </nav>
          <div className="mt-auto pt-4">
            <Button variant="secondary" className="w-full" onClick={onLogout}>
              Logout
            </Button>
          </div>
        </aside>

        <section className="flex-1">
          <Card className="mb-4">
            <CardContent className="pt-5">
              <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                <div>
                  <h2 className="m-0 text-2xl font-bold tracking-tight">Workspace Operations Console</h2>
                  <p className="mt-1 text-sm text-muted">Premium control experience for pipeline delivery and governance.</p>
                </div>
              <div className="flex flex-wrap items-center gap-2">
                  {DEMO_MODE ? <Badge variant="warn">Demo Mode</Badge> : null}
                  <Badge variant="success">{me.role}</Badge>
                  <Badge variant="info">{me.permissions.length} permissions</Badge>
                  <Button variant="ghost" className="lg:hidden" onClick={onLogout}>Logout</Button>
                </div>
              </div>
              <div className="mt-4 flex flex-col gap-2 md:flex-row md:items-center">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">Active Workspace</p>
                <select className="select md:w-80" value={me.workspace.id} onChange={onWorkspaceChange}>
                  {workspaces.map((workspace) => (
                    <option key={workspace.id} value={workspace.id}>
                      {workspace.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="mt-4 flex gap-2 overflow-auto pb-1 lg:hidden">
                {navItems.filter(canView).map((item) => (
                  <Button
                    key={`mobile-${item.key}`}
                    variant={tab === item.key ? 'default' : 'ghost'}
                    className="whitespace-nowrap"
                    onClick={() => setTab(item.key)}
                  >
                    {item.label}
                  </Button>
                ))}
              </div>
            </CardContent>
          </Card>

          {tab === 'dashboard' ? (
            <Dashboard
              me={me}
              workspaceCount={workspaces.length}
              providerCount={providerCount}
              modelCount={modelCount}
              sourceCount={sourceCount}
              projectCount={projectCount}
              recentGenerations={recentGenerations}
            />
          ) : null}
      {tab === 'pipeline-generator' ? (
        canWritePipelines ? (
          <PipelineGeneratorPage />
        ) : (
          <article className="panel">
            <h3>Pipeline Generator</h3>
            <p className="error">Access denied: pipeline write permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'pipeline-projects' ? (
        canWritePipelines ? (
          <PipelineProjectsPage />
        ) : (
          <article className="panel">
            <h3>Pipeline Projects</h3>
            <p className="error">Access denied: pipeline write permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'prompt-history' ? (
        canManageWorkspace ? (
          <PromptExecutionHistoryPage />
        ) : (
          <article className="panel">
            <h3>Prompt History</h3>
            <p className="error">Access denied: workspace admin permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'data-sources' ? (
        canManageWorkspace ? (
          <DataSourcesPage />
        ) : (
          <article className="panel">
            <h3>Data Sources</h3>
            <p className="error">Access denied: workspace admin permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'models-registry' ? (
        canManageWorkspace ? (
          <ModelsRegistryPage />
        ) : (
          <article className="panel">
            <h3>Models Registry</h3>
            <p className="error">Access denied: workspace admin permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'workspace-model-settings' ? (
        canManageWorkspace ? (
          <WorkspaceModelSettingsPage />
        ) : (
          <article className="panel">
            <h3>Workspace Model Settings</h3>
            <p className="error">Access denied: workspace admin permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'admin-settings' ? (
        isAdmin ? (
          <AdminSettingsPage me={me} />
        ) : (
          <article className="panel">
            <h3>Admin Settings</h3>
            <p className="error">Access denied: admin permission required.</p>
          </article>
        )
      ) : null}
      {tab === 'audit-logs' ? (
        isAdmin ? (
          <AuditLogsPage />
        ) : (
          <article className="panel">
            <h3>Audit Logs</h3>
            <p className="error">Access denied: admin permission required.</p>
          </article>
        )
      ) : null}
        </section>
      </div>
    </main>
  );
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  if (!isAuthenticated()) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to={isAuthenticated() ? '/app' : '/login'} replace />} />
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/app"
          element={
            <ProtectedRoute>
              <AppShell />
            </ProtectedRoute>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppRouter />
  </React.StrictMode>,
);
