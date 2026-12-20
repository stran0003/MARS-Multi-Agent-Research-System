/** Positions in packing messages are one-based. Event indices refer to the original run. */
export interface TraceOverlap {
  proposal: string;
  before_chars: number;
  after_chars: number;
  duplicate_chars: number;
  saved_chars: number;
  before_bytes?: number;
  after_bytes?: number;
  duplicate_bytes?: number;
  saved_bytes?: number;
  source_message: number;
  duplicate_message: number;
  copies_before: number;
  copies_after: number;
}

export interface TracePacking {
  chars: number;
  bytes?: number;
  roles?: Record<string, number>;
  duplicate_chars?: number;
  duplicate_bytes?: number;
  messages: { role: string; purpose: string; chars: number; bytes?: number; tools: number }[];
  materials: { kind: string; chars: number; body_chars: number; tokens: number; precision: string }[];
  tool_links?: { declaration: number; response: number; event_index: number; first: boolean }[];
  duplicates?: {
    source_material?: number | null; duplicate_material?: number | null;
    kind: string; source_message: number; duplicate_message: number; duplicate_chars: number; duplicate_bytes: number;
  }[];
  reference?: TraceOverlap;
}

export interface TraceSource {
  kind: string;
  label: string;
  tokens: number;
  ratio: number | null;
  estimated: boolean;
}

export interface TraceItem {
  id: string;
  kind: string;
  event_index: number | null;
  title: string;
  title_en?: string | null;
  status: string;
  tag: string;
  model: string;
  role: string;
  tool: string;
  edit_before_chars?: number;
  edit_after_chars?: number;
  ts: number | null;
  finished: number | null;
  duration_s: number | null;
  input: string;
  output: string;
  proposal?: string | null;
  round?: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cached_tokens: number | null;
  context_tokens: number | null;
  context_estimated: boolean;
  budget_tokens: number | null;
  budget_ratio: number | null;
  window_tokens: number | null;
  window_ratio: number | null;
  dropped: number | null;
  degraded?: boolean;
  requested_role?: string;
  usage_verified?: boolean;
  link_estimated?: boolean;
  overlap?: TraceOverlap | null;
  packing?: TracePacking | null;
  sources: TraceSource[];
  relations?: { kind: string; event_index: number }[];
  parent?: { event_index: number; stage: string; status: string };
  issue?: { code: string; field: string; minimum?: number; actual?: number };
}

export interface TraceAudit {
  run: string;
  items: TraceItem[];
  summary: Record<string, number | null>;
  sources: TraceSource[];
  warnings: string[];
}

export function traceScope(item: TraceItem): string {
  if (!item.proposal) return '';
  return item.round == null ? item.proposal : `${item.round} · ${item.proposal}`;
}

export function filterTrace(items: TraceItem[], filters: { proposal: string; model: string; failures: boolean }) {
  return items.filter(item =>
    (!filters.proposal || traceScope(item) === filters.proposal) &&
    (!filters.model || item.model === filters.model) &&
    (!filters.failures || item.status === 'failed'),
  );
}

export function traceSummary(items: TraceItem[]) {
  let models = 0, tools = 0, tool_failures = 0;
  // A packing budget and a model window have different denominators.
  let peakWindow: number | null = null, peakBudget: number | null = null;
  for (const item of items) {
    if (item.kind === 'model') {
      models++;
      const { window_ratio, budget_ratio } = item;
      if (window_ratio != null && Number.isFinite(window_ratio) && window_ratio >= 0)
        peakWindow = Math.max(peakWindow ?? 0, window_ratio);
      if (budget_ratio != null && Number.isFinite(budget_ratio) && budget_ratio >= 0)
        peakBudget = Math.max(peakBudget ?? 0, budget_ratio);
    } else if (item.kind === 'tool') {
      tools++;
      if (item.status === 'failed') tool_failures++;
    }
  }
  return { models, tools, tool_failures, peak_ratio: peakWindow ?? peakBudget };
}

export function traceTokenTotals(models: TraceItem[]) {
  // Do not turn a missing measurement into a zero or imply a partial sum is complete.
  const sum = (field: 'input_tokens' | 'output_tokens' | 'cached_tokens') =>
    models.length && models.every(item => Number.isSafeInteger(item[field]))
      ? models.reduce((total, item) => total + item[field]!, 0) : null;
  const input = sum('input_tokens'), output = sum('output_tokens'), cached = sum('cached_tokens');
  return { input, output, cached, total: input == null || output == null ? null : input + output };
}
