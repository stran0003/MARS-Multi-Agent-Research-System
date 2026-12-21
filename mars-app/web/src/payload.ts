/** Read defaults for incomplete/older artifacts. Missing measurements remain null. */
type Shape = null | string | number | boolean | Shape[] | { [key: string]: Shape };
function shape(value: unknown, schema: Shape): unknown {
  if (Array.isArray(schema)) return Array.isArray(value) ? value.filter((item) => item != null).map((item) => schema.length ? shape(item, schema[0]) : item) : [];
  if (schema && typeof schema === 'object') {
    const row = value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
    if ('$entry' in schema) return Object.fromEntries(Object.entries(row).filter(([, item]) => item != null).map(([key, item]) => [key, shape(item, schema.$entry)]));
    return { ...row, ...Object.fromEntries(Object.entries(schema).map(([key, field]) => [key, Array.isArray(field) && !field.length && ['x', 'y', 'box', 'values', 'range', 'vector'].includes(key) ? (Array.isArray(row[key]) ? row[key] : []) : shape(row[key], field)])) };
  }
  return value ?? schema;
}
const metrics = { primary: null, fields: {} };
const contract = { title: '', objective: '', constraints: [], targets: { gates: [{}], checks: [{}] }, budget: {}, skills: [] };
const contractFields = new Set(['id', 'title', 'objective', 'constraints', 'targets', 'budget', 'approval_mode', 'human_approval', 'approval_timeout_hours', 'skills', 'context', 'memory', 'execution', 'external_research', 'external_papers', 'task_type', 'strategy', 'inheritance', 'discussion_id', 'editable_files', 'max_parallel']);
export function reviewContract(value: unknown, projectExternalResearch = true) {
  const spec = (value ?? {}) as { external_research?: boolean; external_papers?: number | 'model'; budget?: { research_sources?: number } };
  const enabled = spec.external_papers === undefined ? spec.budget?.research_sources !== 0 : spec.external_papers !== 0;
  return { external_research: projectExternalResearch && spec.external_research !== false && enabled,
    project_external_research: projectExternalResearch, requested_external_research: spec.external_papers !== 0 && (spec.external_research === true || (spec.external_research !== false && enabled)), unrecognized_fields: Object.keys(spec).filter((key) => !contractFields.has(key)).sort() };
}
const run = { id: '', title: '', state: 'new' };
const task = { id: '', params: {}, completed_steps: [], command: { text: '' } };
const experiment = { id: '', metrics: {}, checks: {}, details: {}, budget: {}, derived: {} };
const project = { id: '', name: '', path: '', config: {} };
const models = { providers: { $entry: {} }, roles: { $entry: {} }, fallbacks: {}, profiles: { $entry: {} }, keys: { $entry: {} }, checks: { $entry: { report: null } }, env_files: [], roles_required: [] };
const chartSpec = { title: '', type: 'line', series: [{ source: {} }] };
const chart = { title: '', type: 'line', series: [{ x: [], y: [], source: {} }], nodes: [], links: [] };
const report = { title: '', blocks: [{ type: 'text' }] };
export const normalizeChart = <T,>(value: T): T => shape(value, chart) as T;
export const normalizeContract = <T,>(value: T): T => shape(value, contract) as T;

/** The transport owns collection/object shape; components own optional display decisions. */
export function normalizePayload(path: string, value: unknown, method = 'GET'): unknown {
  const p = path.split('?')[0];
  if (method === 'POST' && ['/api/commands', '/api/reports'].includes(p)) return shape(value, {});
  let schema: Shape | undefined;
  if (p === '/api/health') schema = {};
  else if (p === '/api/runs') schema = [run];
  else if (p === '/api/projects') schema = { projects: [project], default_parent: '' };
  else if (p === '/api/filesystem') schema = { path: '', parent: '', entries: [] };
  else if (p === '/api/models') schema = models;
  else if (p === '/api/declaration') schema = { metrics, datasets: [], checks: [], problems: [] };
  else if (p === '/api/dashboard') schema = { active: [task], recent: [task], baseline_progress: [] };
  else if (p === '/api/project/readiness') schema = { checks: [], baseline: [], problems: [] };
  else if (p === '/api/jobs') schema = { tasks: [task] };
  else if (/^\/api\/jobs\/[^/]+(?:\/resume|\/stop)?$/.test(p)) schema = task;
  else if (p === '/api/execution-environments') schema = { options: [] };
  else if (p === '/api/experiments') schema = [experiment];
  else if (p === '/api/commands') schema = Array.isArray(value) ? [task] : [];
  else if (/^\/api\/activity\/[^/]+$/.test(p)) schema = [{ label: '', status: '', started: null }];
  else if (p === '/api/figures/prepare') schema = chart;
  else if (p === '/api/figures/axes') schema = {};
  else if (/^\/api\/figures\/[^/]+$/.test(p)) schema = chartSpec;
  else if (/^\/api\/reports\/[^/]+$/.test(p) && p !== '/api/reports/templates') schema = report;
  else if (p === '/api/materials') schema = [{ id: '', name: '', path: '', description: '' }];
  else if (p === '/api/datasets' && path.includes('?')) schema = { items: [{ name: '', data: '', tags: [] }], total: 0, filtered: 0, tags: [], default_datasets: [], offset: 0, limit: 50 };
  else if (p === '/api/datasets' || p === '/api/datasets/discover') schema = [{ name: '', data: '', tags: [] }];
  else if (p === '/api/artifacts') schema = [{ id: '', title: '', run_id: '', source: '', path: '', relative_path: '', extension: '', size: null }];
  else if (p === '/api/figures' || p === '/api/reports') schema = [{ id: '', title: '', type: 'line' }];
  else if (p === '/api/reports/templates') schema = [];
  const result = schema === undefined ? value : shape(value, schema);
  if (result && typeof result === 'object' && !Array.isArray(result)) {
    const row = result as Record<string, unknown>;
    if (row.result && /^\/api\/jobs\//.test(p)) row.result = shape(row.result, { args: {} });
  }
  return result;
}
