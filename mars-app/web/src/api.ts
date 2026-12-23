import { normalizePayload } from './payload';
import type { Label } from './prefs';
export interface GoalProgress {
  key: string; label: string; dataset: string; dataset_label?: string; value: number | null; baseline: number | null;
  expected: number | null; acceptable: number | null; better: string; change_percent: number | null;
  baseline_only?: boolean;
  source?: { run_id: string; title: string; started: string | null };
}
export interface ResearchContract {
  discussion_id?: string;
  inheritance?: { source: string; source_hash: string; baseline?: Record<string, unknown>; changes: { field: string; before: unknown; after: unknown }[] };
  task_type?: 'structural' | 'configuration';
  strategy?: Record<string, unknown>;
  title: string; objective: string; constraints: string[];
  targets: { datasets?: string[]; gates: { metric?: string; check?: string; field?: string; direction?: 'lower' | 'higher'; max_worse?: number; max?: number; min?: number; acceptable?: number; relative?: boolean }[]; checks?: Record<string, unknown>[] };
  budget: Record<string, unknown> & { hours?: number; evaluations?: number; tokens?: number };
  approval_mode: 'key_nodes' | 'stepwise' | 'ai_takeover' | 'key' | 'step' | 'ai';
  approval_timeout_hours?: number;
  skills?: string[];
  external_research?: boolean;
  external_papers?: number | 'model';
  memory?: { quotas?: Record<string, number> };
}
export interface ContractReview { external_research: boolean; project_external_research: boolean; requested_external_research?: boolean; unrecognized_fields: string[] }
export type DirectorResult = { action: 'research'; args: ResearchContract } | { action: 'task' | 'figure' | 'answer' | 'onboard'; args: Record<string, unknown> };
export type TaskState = 'running' | 'waiting_model' | 'awaiting_approval' | 'interrupted' | 'completed';
export interface Task {
  title?: string; kind_label?: Label; duration_seconds?: number; result_summary?: string; error_message?: string;
  id: string; kind: string; state: TaskState; running: boolean; params: Record<string, unknown>;
  current_step: string | null; completed_steps: string[]; error: string | null; result_level: string | null;
  stage_seconds?: Record<string, number>; startup_seconds?: number; rounds?: number; current_activity?: Label;
}

export type RunState = 'running' | 'finished' | 'waiting_approval' | 'stopped' | 'new';

export interface RunAlert {
  level: 'error' | 'warn' | 'info';
  code: string;
  title: string;
  detail: string;
  error?: string;
  since: string | null;
  params?: Record<string, string | number | null>;
}

export interface RunSummary {
  draft?: boolean;
  id: string;
  title: string;
  task_state?: TaskState;
  state: RunState;
  started: string | null;
}

/** Values per dataset name (any dataset the project declares). */
export type Pair = Record<string, number | null>;

/** The project's metric declaration (.mars/project.yaml metrics). */
export interface MetricMeta { label?: string; unit?: string; better: 'lower' | 'higher' }
export interface MetricsDecl { primary: string | null; fields: Record<string, MetricMeta> }

export interface Declaration { ready: boolean; metrics: MetricsDecl; checks: string[]; datasets: string[]; default_datasets?: string[]; external_research?: boolean; dataset_specs?: import('./projectSetup').Dataset[]; problems: string[]; columns?: Record<string, Label> }

export interface Pretest {
  status: string;
  passed: boolean;
  improvement?: number | null;
  metrics?: Record<string, Record<string, number>>;
  reason?: unknown;
}


export interface ProjectConfig {
  name: string;
  objective?: string;
  repo?: { path: string; ref: string; commit: string; editable_files: string[] | string };
  dataset_defaults?: { config?: string; tags?: string[] };
  dataset_rules?: { match: string; config?: string; tags?: string[] }[];
  default_datasets?: string[];
  datasets?: import('./projectSetup').Dataset[];
  context_sources?: string[];
  memory_library?: { path: string; library_root?: string } | null;  // set by the server when a picked folder is a memory library
  storage?: { raw_data_limit_gb?: number } | null;
  remote?: { enabled?: boolean; name?: string; device?: string; parallel?: number; data_path?: string };
  copy_repo?: boolean;  // new project only: clone the repository into code/ (default) instead of referencing it
  copy_data?: boolean;  // new project only: copy the data into data/ (default: reference in place)
  model_mode?: string;
}

export interface Project {
  hidden_runs?: string[];
  run_names?: Record<string, string>;
  missing?: boolean;
  last_activity?: number | null;
  id: string; name: string; path: string; runs_dir: string; reports_dir: string;
  connected: boolean; builtin: boolean; demo?: boolean; preferred?: boolean; config: ProjectConfig;
}
export interface FolderEntries { path: string; parent: string; entries: { name: string; path: string; directory: boolean }[] }
export interface PreflightCheck { key: string; title: string; status: 'pass' | 'warn' | 'error'; detail: string }
export interface Artifact {
  run_title?: string;
  id: string; kind: 'fig' | 'code' | 'report' | 'record'; title: string; run_id: string;
  route: string | null; iteration: number | null; step1_round?: string | null; source: string; path: string; relative_path: string;
  size: number | null; modified: number; extension: string; virtual: boolean; commit?: string;
}

let activeProject = 'current';
export function setApiProject(id: string) { activeProject = id; }
export function projectUrl(path: string): string {
  return `${path}${path.includes('?') ? '&' : '?'}project=${encodeURIComponent(activeProject)}`;
}

export interface ModelProvider {
  api_base?: string;
  api_key_env?: string;
  models?: string[];
  [extra: string]: unknown;
}

export interface ModelRole {
  provider?: string;
  model?: string;
  max_tokens?: number;
  timeout?: number;
  idle_timeout?: number;
  stream?: boolean | 'auto';
  context_length?: number; supports_images?: boolean;
  tier?: 'auto' | 'strong' | 'weak';
  json_mode?: boolean;
  single_user?: boolean;
  thinking?: boolean;
  reasoning_effort?: string;
  extra_body?: Record<string, unknown>;
  concurrency?: number;
  [extra: string]: unknown;
}

export interface ProbeResult {
  skipped?: boolean;
  ok?: boolean;
  error?: string;
  seconds?: number;
  status?: number;
  reply?: string;
  reasoning_chars?: number;
  think_tag?: boolean;
  native_tool_call?: boolean;
  valid_json_tail?: boolean;
  sse_body_for_non_stream?: boolean;
  first_chunk_s?: number | null;
  transport?: 'stream' | 'nonstream';
  finish_reason?: string | null;
  arguments_valid?: boolean;
  round_trip?: ProbeResult;
}

export interface RemoteProbe {
  name: string; device: string; max_parallel: number; seconds: number; python: string; root: string; root_exists: boolean; disk_free?: number;
  gpus: { index: number | null; name: string; memory_used_mb: number | null; memory_total_mb: number | null; utilization: number | null }[];
  gpu_processes?: number; gpu_error?: string; torch: string | null; cuda?: boolean; torch_error?: string;
}

export interface ModelCheck {
  id: string;
  role: string;
  status: 'running' | 'done' | 'failed';
  started: string;
  finished?: string;
  skip_thinking: boolean;
  full?: boolean;
  passed?: boolean;
  error: string | null;
  config: string;
  report: {
    error?: string;
    model?: string;
    api_base?: string;
    mode?: 'ping';
    ok?: boolean;
    transport?: 'stream' | 'nonstream' | null;
    seconds?: number;
    report_version?: number;
    ready?: boolean;
    capability_transport?: 'stream' | 'nonstream' | null;
    raw?: ProbeResult;
    nonstream?: ProbeResult;
    stream?: ProbeResult;
    json?: ProbeResult;
    structured?: ProbeResult;
    tools?: ProbeResult;
    probes?: Record<string, Record<string, ProbeResult>>;
    profile?: ModelProfile;
    thinking?: Record<string, ProbeResult>;
    thinking_switches?: Record<string, { status: string; on: string; off: string }>;
    suggested?: { stream?: boolean; json_mode?: boolean; note_raw?: string; coder?: string;
      to_disable_thinking?: Record<string, unknown>; thinking_switch_effect?: Record<string, number>; thinking_note?: string };
  } | null;
}

export interface ModelProfile {
  context_length: number;
  context_budget_ratio: number;
  tier: 'strong' | 'weak';
  automatic_tier: 'strong' | 'weak' | null;
  transport?: 'stream' | 'nonstream' | null;
  available?: boolean;
  error?: string | null;
  json_successes?: number;
  tool_calls?: boolean;
  thinking_output?: boolean;
  first_token_s?: number | null;
  tokens_per_second?: number | null;
  call_success_rate?: number;
}

export interface ModelsView {
  editable: boolean;
  path: string;
  exists: boolean;
  error: string | null;
  env_files: string[];
  providers: Record<string, ModelProvider>;
  roles: Record<string, ModelRole>;
  fallbacks: Record<string, string>;
  retries: number | null;
  retry_window_minutes: number;
  profiles: Record<string, ModelProfile>;
  same_vendor: boolean;
  keys: Record<string, { set: boolean; in_file: string | null; in_environment: boolean }>;
  roles_required: string[];
  check_available: boolean;
  check_script: string;
  checks: Record<string, ModelCheck>;
}

const put = <T,>(path: string, body: unknown) =>
  request<T>(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!path.startsWith('/api/projects') && !path.startsWith('/api/filesystem') && !headers.has('X-Mars-Project')) headers.set('X-Mars-Project', activeProject);
  const response = await fetch(path, { ...init, headers });
  const text = await response.text();
  if (!response.ok) {
    let detail = text;
    try {
      detail = (JSON.parse(text) as { detail?: string }).detail ?? text;
    } catch {
      /* plain-text error body */
    }
    throw new Error(detail || `${response.status} ${response.statusText}`);
  }
  const type = response.headers.get('content-type') ?? '';
  return (type.includes('application/json') ? normalizePayload(path, text ? JSON.parse(text) : null, init?.method ?? 'GET') : text) as T;
}

const post = <T,>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });

export type ExecutionEnvironment = 'local' | 'remote';
export interface ExecutionOption {
  id: ExecutionEnvironment;
  label: string;
  device?: string;
  name?: string;
  configured: boolean;
}

/** After a start: wait (up to ~20 s) until the core has written the run, so its page does not open on a 404. */
export async function openStartedRun(id: string): Promise<void> {
  for (let i = 0; i < 40; i++) {
    try { await api.run(id); break; } catch { await new Promise((done) => setTimeout(done, 500)); }
  }
  window.location.hash = `#/runs/${encodeURIComponent(id)}`;
}

export interface DiscussionState {
  minutes_format?: string;
  transcript_digest?: string;
  id: string; status: string; decision_id?: string;
  turns: { text: string; response: { action: string; args?: Record<string, unknown> } }[];
  minutes?: Record<string, unknown[]>;
}
export const api = {
  startStudyDraft: (id: string, input: { discussion_id?: string; minutes?: Record<string, unknown[]>; transcript_digest?: string;
    text: string; external_papers?: ResearchContract['external_papers']; datasets: string[]; environment: ExecutionEnvironment; contract?: ResearchContract }) =>
    post<{ run_id: string }>(`/api/study-drafts/${encodeURIComponent(id)}/start`, input),
  beginDiscussion: () => post<DiscussionState>('/api/discussions', {}),
  discussionTurn: (text: string, id = '') => post<DiscussionState>('/api/discussions', { text, id }),
  discussionCurrent: (scope = '') => request<DiscussionState | null>(`/api/discussions/current?scope=${encodeURIComponent(scope)}`),
  leaveDiscussion: (id: string) => post<DiscussionState>(`/api/discussions/${encodeURIComponent(id)}/leave`),
  discussionRead: (id: string) => request<DiscussionState>(`/api/discussions/${encodeURIComponent(id)}`),
  draftMinutes: (id: string) => post<DiscussionState>(`/api/discussions/${encodeURIComponent(id)}/minutes`),
  confirmMinutes: (id: string, minutes: Record<string, unknown[]>, sections: string[]) => post<DiscussionState>(`/api/discussions/${encodeURIComponent(id)}/confirm`, { minutes, sections }),
  ask: (text: string, context: Record<string, unknown>) => post<DirectorResult>('/api/ask', { text, context }),
  confirmResearch: (name: string, contract: ResearchContract, environment: ExecutionEnvironment) => post<{ path: string; run_id?: string }>('/api/director/confirm', { name, contract, start: true, environment }),
  resumeJob: (id: string) => post<Task>(`/api/jobs/${encodeURIComponent(id)}/resume`),
  executionEnvironments: () => request<{ options: ExecutionOption[] }>('/api/execution-environments'),
  health: () => request<{ core_root: string; core_found: boolean; api_version: number | null; version?: string; error: string | null }>('/api/health'),
  runs: () => request<RunSummary[]>('/api/runs'),
  run: (id: string) => request<unknown>(`/api/runs/${encodeURIComponent(id)}?include_efficiency=false`),
  declaration: (pid?: string) => request<Declaration>('/api/declaration', pid ? { headers: { 'X-Mars-Project': pid } } : undefined),
  models: () => request<ModelsView>('/api/models'),
  modelsSave: (body: { providers: Record<string, ModelProvider>; roles: Record<string, Record<string, unknown>>; fallbacks: Record<string, string>; retry_window_minutes: number }) =>
    put<ModelsView>('/api/models', body),
  modelsKey: (name: string, value: string) =>
    put<{ env_file: string; warning: string | null; keys: ModelsView['keys'] }>('/api/models/keys', { name, value }),
  modelsCheck: (role: string, skip_thinking: boolean, full = false) => post<{ id: string }>('/api/models/check', { role, skip_thinking, full }),
  modelsCheckStatus: (id: string) => request<ModelCheck>(`/api/models/check/${encodeURIComponent(id)}`),
  jobs: () => request<{ tasks: Task[] }>('/api/jobs'),
  projects: () => request<{ projects: Project[]; default_parent: string }>('/api/projects'),
  createProject: (path: string, config: ProjectConfig) => post<Project>('/api/projects', { path, config }),
  codeIn: (id: string) => post<Project>(`/api/projects/${encodeURIComponent(id)}/code-in`),
  openProject: (path: string) => request<Project>('/api/projects/open', {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Mars-Project': 'none' }, body: JSON.stringify({ path }),
  }),
  removeItem: (project: Project, mode: 'hide' | 'trash', run?: string) =>
    request(`/api/projects/${encodeURIComponent(project.id)}${run ? '/runs/' + encodeURIComponent(run) : ''}`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json', 'X-Mars-Project': 'none' },
      body: JSON.stringify({ path: project.path, mode }),
    }),
  saveProject: (id: string, config: ProjectConfig) => put<Project>(`/api/projects/${encodeURIComponent(id)}`, config),
  moveProject: (id: string, path: string) => put<Project>(`/api/projects/${encodeURIComponent(id)}/location`, { path, config: {} }),
  relocateProject: (id: string, path: string) => put<Project>(`/api/projects/${encodeURIComponent(id)}/relocate`, { path }),
  projectPreflight: (path: string, config: ProjectConfig) => post<{ checks: PreflightCheck[] }>('/api/projects/preflight', { path, config }),
  remoteServers: () => request<{ servers: { name: string; device: string; max_parallel: number }[] }>('/api/projects/remote-servers'),
  remoteCheck: (name: string) => post<RemoteProbe>('/api/projects/remote-check', { name }),
  remoteDirectory: (name: string, path: string) => post<{ path: string; entries: { name: string; size: number; is_dir: boolean }[]; truncated: boolean }>('/api/projects/remote-directory', { name, path }),
  makeFolder: (parent: string, name: string) => post<{ path: string }>('/api/filesystem/folder', { parent, name }),
  folders: (path = '', files = false) => request<FolderEntries>(`/api/filesystem?path=${encodeURIComponent(path)}&files=${files}`),
  artifacts: () => request<Artifact[]>('/api/artifacts'),
  artifactUrl: (id: string, download = false) => projectUrl(`/api/artifacts/${encodeURIComponent(id)}/file${download ? '?download=true' : ''}`),
};
