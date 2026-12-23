export type Stage = {
  id: string
  name: string
  class_name: string
  visual_kind: 'butterfly' | 'block_matrix' | 'dense_matrix' | 'bottleneck' | 'fir_taps' | 'mixer' | 'lut' | 'op'
  change_status: 'modified' | 'added' | 'unchanged'
  hotspot: boolean
  cost_share: number
  param_share: number
  summary: string
  details: Record<string, string | number>
  baseline_class?: string
  baseline_visual_kind?: Stage['visual_kind']
}
type Segment = { id: string; label: string; value: number; share: number }
export type Architecture = {
  source_file: string
  inputs: string[]
  outputs: string[]
  stages: Stage[]
  baseline_stages: Stage[]
  edges: {source: string; target: string}[]
  layer_breakdown: {
    baseline_total: number
    candidate_total: number
    unit: string
    baseline_segments: Segment[]
    candidate_segments: Segment[]
  }
}
export type Point = [number, number]
export type Series = {
  key: string
  label: string
  unit: string
  stage: string
  dataset: string
  baseline: Point[]
  runs: {id: string; label: string; points: Point[]; active: boolean}[]
}
export type Visuals = {
  node_id: string
  kind: string
  focus_candidate_id: string
  architecture: Architecture
  curves: {stage: string; dataset: string; series: Series[]}
}
