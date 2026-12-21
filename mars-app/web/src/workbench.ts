import { request, type Task } from './api';
import type { Label } from './prefs';

export interface Experiment {
  display?: { label: string; short_id: string; candidate: Label; metrics: string; cells: Record<string, string | Label>; columns: Record<string, Label> };
  id: string; source: string; task_id: string; candidate_id: string; dataset: string; seed: number | null;
  metrics: Record<string, number | null>; checks: Record<string, unknown>; budget: Record<string, unknown>;
  created: number; status: string; external_import: number; artifact_dir: string; details: Record<string, unknown>;
  derived?: Record<string, unknown>; derived_provenance?: Record<string, unknown>;
}
export interface Candidate { id: string; parents: string[]; family: string; frontier: number; summary: string }
export type Source = { experiment: string; series: string } | { table: string; filter?: Record<string, unknown>; x?: string; columns?: string[]; join?: boolean | string[] };
export type ChartType = 'line' | 'scatter' | 'bar' | 'heatmap' | 'box' | 'lineage';
export interface ChartAxis { label?: string; field?: string; type?: string; scale?: string; numeric?: boolean; log_allowed?: boolean }
export interface ChartSpec {
  title: string; type: ChartType;
  series: { source: Source; transform?: Record<string, unknown>[]; label?: string }[];
  x?: ChartAxis;
  y?: ChartAxis;
}
export interface Statistics { n: number; pearson: number | null; spearman: number | null }
export interface ChartData extends Omit<ChartSpec, 'series'> {
  series: { x: (string | number)[]; y: (string | number | null)[]; label: string; source: Source;
    ids?: string[]; frontier?: boolean[]; z?: (number | null)[][]; box?: number[]; statistics?: Statistics | Statistics[][] }[];
  nodes?: { id: string; label: string; frontier: boolean; family: string }[];
  links?: { source: string; target: string }[];
}
export interface FigureItem { id: string; title: string; type: ChartType }
const post = <T,>(path: string, body: unknown) => request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
export const workbench = {
  experiments: async () => {
    const rows: Experiment[] = [];
    for (let offset = 0; ; offset += 500) {
      const page = await request<Experiment[]>(`/api/experiments?limit=500&offset=${offset}`);
      rows.push(...page);
      if (page.length < 500) return rows;
    }
  },
  figures: () => request<FigureItem[]>('/api/figures'),
  figure: (id: string) => request<ChartSpec>(`/api/figures/${encodeURIComponent(id)}`),
  prepare: (spec: ChartSpec) => post<ChartData>('/api/figures/prepare', { spec }),
  axes: (data: ChartData) => post<Pick<ChartData, 'x' | 'y'>>('/api/figures/axes', data),
  saveScale: (id: string, axis: 'x' | 'y', scale: string) => post(`/api/figures/${encodeURIComponent(id)}/scale`, { axis, scale }),
  job: (id: string) => request<Task & { result?: Record<string, unknown> }>(`/api/jobs/${encodeURIComponent(id)}`),
  stop: (id: string) => post<Task>(`/api/jobs/${encodeURIComponent(id)}/stop`, {}),
};
