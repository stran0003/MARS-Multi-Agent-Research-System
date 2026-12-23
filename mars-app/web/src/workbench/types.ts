export const navigation = [
  ['system', '系统视图', 'System'],
  ['literature', '文献', 'Literature'],
  ['proposals', '提案', 'Proposals'],
  ['evolution', '进化树', 'Evolution'],
  ['trace', '调用轨迹', 'Call trace'],
  ['memory', '经验库', 'Memory'],
] as const;

export type ViewId = typeof navigation[number][0];
export type Translate = (zh: string, en: string) => string;
export interface Envelope<T> {
  data: T;
  revision: string;
  warnings: string[];
  completeness: 'complete' | 'partial' | 'error';
  next_cursor: number | null;
}
export interface Project { project_id: string; name: string; connected: boolean; read_only: boolean }
export interface Ref { project_id: string; run_id: string }
export interface Approval {
  id: string;
  kind: string;
  round?: number;
  payload?: {
    allowed_decisions?: string[];
    limit_reached?: boolean;
    choices?: (string | { id: string; title?: string; one_sentence?: string })[];
    round?: number;
    candidate?: string;
    contract?: { title?: string; objective?: string };
    steps?: number;
    limit?: number;
  };
}
export interface RunSummary {
  ref: Ref;
  title: string;
  state: string;
  pause_reason?: string | null;
  error_detail?: string | null;
  stop_detail?: string | null;
  stop_reason?: string | null;
  result_level?: string | null;
  running?: boolean;
  rounds: string[];
  metric: string;
  direction: string;
  approval: Approval | null;
}
export interface ViewProps {
  pid: string;
  rid: string;
  run: RunSummary | null;
  readOnly: boolean;
  revision: string;
  version: number;
  refresh: () => void;
  setTraceLoading?: (loading: boolean) => void;
  t: Translate;
  navigate: (view: ViewId, target?: string) => void;
  startStudy: () => void;
  target?: string;
}
export interface SourceRef extends Ref { round_id: string; source_id: string }
export interface Source extends SourceRef {
  kind: string;
  title: string;
  source_name?: string;
  material_kind?: string;
  abstract?: string;
  text?: string;
  url?: string;
  doi?: string;
  authors?: string | string[];
  year?: number;
  kept: boolean | null;
  selected?: boolean;
  decisions?: { reason?: string }[];
  cards: Record<string, unknown>[];
}
interface Draft {
  title?: string;
  one_sentence?: string;
  mechanism_hypothesis?: string;
  expected_effect?: string;
  risk?: string;
}
export interface Proposal {
  round_id: string;
  proposal_id: string;
  title: string;
  original?: Draft;
  revised?: Draft;
  handoff?: Draft;
  review?: {
    critiques?: { strengths?: string[]; issues?: unknown[] }[];
    rebuttals?: { issue?: string; response?: string }[];
    revision_reason?: string;
  };
  ranking?: { score?: number; one_sentence?: string; ranking_status?: string; judge_scores?: number[] };
  citations: { id: string; source: SourceRef | null; how_used: string }[];
  original_citations?: Proposal['citations'];
}

