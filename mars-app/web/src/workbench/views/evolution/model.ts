import type { Translate } from '../../types'

export const stages = ['screen', 'verify', 'confirm'] as const
export type Stage = typeof stages[number]
type Values = Record<string, number>
type Pair = { seed: number; baseline: Values; candidate: Values; delta: Values }
export type Measurement = {
  stage: Stage
  dataset: string
  status: 'matched' | 'conflict' | 'missing'
  pairs: Pair[]
  metrics: Values
  baseline_metrics: Values
}
type Attempt = {
  failed: string
  repair_from: string
  task: string
  mismatches: { field?: string; declared?: unknown; measured?: unknown }[]
}
export interface EvoNode {
  id: string
  kind: 'candidate' | 'baseline' | 'external' | 'proposal'
  title?: string
  parents?: string[]
  decision_summary?: string
  decision_detail?: string
  route_id?: string
  iteration?: number
  status?: string
  precheck?: boolean
  repairs?: number
  attempts?: Attempt[]
  task?: string
  commit?: string
  base_commit?: string
  measurements?: Measurement[]
  checks?: Record<string, Record<string, number | boolean | string>>
  stage_errors?: { stage: Stage; dataset: string; error: string }[]
  origin?: { round_id: string; proposal_id: string; title: string } | null
  diff?: { path: string; patch: string }[]
}
export type Graph = { metric_labels?: Record<string, string>; nodes: EvoNode[]; edges: { source: string; target: string }[] }
export type Scope = { stage: Stage; dataset: string; metric: string }

export function initialNode(nodes: EvoNode[], target?: string) {
  if (target) {
    const requested = nodes.find(n => n.id === target) ?? nodes.find(n => n.origin &&
      `${n.origin.round_id}:${n.origin.proposal_id}` === target)
    if (requested) return requested
  }
  const candidates = nodes.filter(n => n.kind === 'candidate')
  return candidates.find(n => n.measurements?.some(m => m.stage === 'confirm' && m.status === 'matched'))
    ?? candidates.find(n => n.measurements?.some(m => m.status === 'matched')) ?? candidates[0] ?? nodes[0]
}

export function scopeFor(node: EvoNode, primary: string, preference: Partial<Scope> = {}) {
  const rows = node.measurements ?? []
  const stage = preference.stage ?? [...stages].reverse().find(s => rows.some(r => r.stage === s)) ?? 'screen'
  const stageRows = rows.filter(r => r.stage === stage)
  const row = stageRows.find(r => r.dataset === preference.dataset)
    ?? stageRows.find(r => r.status === 'matched') ?? stageRows[0]
  const metrics = row ? Array.from(new Set([
    ...Object.keys(row.metrics), ...Object.keys(row.baseline_metrics), ...row.pairs.flatMap(p => Object.keys(p.delta)),
  ])) : []
  const metric = preference.metric && metrics.includes(preference.metric) ? preference.metric
    : metrics.includes(primary) ? primary : metrics[0] || primary
  return { row, stage, dataset: row?.dataset ?? '', metric, metrics, datasets: stageRows.map(r => r.dataset),
    checks: node.checks, errors: node.stage_errors }
}

function median(values: number[]) {
  values.sort((a, b) => a - b)
  const k = Math.floor(values.length / 2)
  return values.length % 2 ? values[k] : values[k - 1] / 2 + values[k] / 2
}

// A summary is never evidence of a pair. Only validated, complete seed rows can contribute.
export function compare(row: Measurement | undefined, metric: string) {
  if (!row || row.status !== 'matched' || !row.pairs.length) return
  const pairs = row.pairs.map(pair => ({
    seed: pair.seed, baseline: pair.baseline[metric], candidate: pair.candidate[metric], delta: pair.delta[metric],
  }))
  if (pairs.some(p => ![p.baseline, p.candidate, p.delta].every(Number.isFinite))) return
  const baseline = median(pairs.map(p => p.baseline))
  const candidate = median(pairs.map(p => p.candidate))
  return { baseline, candidate, delta: candidate - baseline, pairs }
}

export function numberLabel(value?: number, signed = false) {
  if (value === undefined || !Number.isFinite(value)) return '—'
  const size = Math.abs(value)
  const raw = (size > 0 && size < 0.01) || size >= 1e6 ? size.toExponential(2)
    : Number.isInteger(size) ? String(size) : size.toFixed(2)
  return (value < 0 ? '−' : value > 0 && signed ? '+' : '') + raw
}

export function verdict(delta: number, direction: string, t: Translate) {
  if (!delta) return { tone: '', label: t('持平', 'Equal') }
  const lower = /^(lower|min|minimize)$/i.test(direction)
  if (!lower && !/^(higher|max|maximize)$/i.test(direction)) {
    return { tone: '', label: delta < 0 ? t('下降', 'Down') : t('上升', 'Up') }
  }
  return (delta < 0) === lower
    ? { tone: 'good', label: t('改善', 'Better') }
    : { tone: 'bad', label: t('退化', 'Worse') }
}

export function stageLabel(stage: Stage, t: Translate) {
  return { screen: t('筛选', 'Screen'), verify: t('复验', 'Verify'), confirm: t('确认', 'Confirm') }[stage]
}

