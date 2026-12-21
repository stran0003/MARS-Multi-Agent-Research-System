import type { Envelope, Proposal, Translate } from '../../types'

export interface Call {
  call_id: string
  model: string
  role: string
  tag: string
  family: string
  subject?: string
  round: number | null
  iteration: number | null
  status: string
  error?: string
  event_line: number | null
  log_line: number | null
  started: number | null
  ts: number | null
  seconds: number | null
  input_tokens: number | null
  output_tokens: number | null
  cached_tokens: number | null
  context: {
    chars: number
    role_chars: Record<string, number>
    duplicate_messages: { first: number, repeat: number, chars: number }[]
    duplicate_materials: { kind: string, copies: number, chars: number }[]
  }
  tools: { tool_id: string, kind: 'invoked' | 'returned' }[]
}

export interface CallDetail {
  call_id: string
  error: string
  output: string
  reasoning: string
  prompt: string | { role: string, content: string, truncated?: boolean }[]
  truncated: boolean
  raw: Record<string, unknown>
}

export interface Tool {
  tool_id: string
  name: string
  status: string
  event_line: number
  request_call_id: string | null
  receipt_call_id: string | null
}

export interface TracePage {
  calls: Call[]
  tools: Tool[]
  total: number
}

export interface Trace {
  calls: Call[]
  tools: Map<string, Tool>
  warnings: string[]
}

// A tool can occur on two server pages when its request and receipt straddle a boundary.
export async function collectTrace(read: (cursor: number) => Promise<Envelope<TracePage>>): Promise<Trace> {
  const tools = new Map<string, Tool>()
  const calls = new Map<string, Call>()
  const warnings = new Set<string>()
  let cursor = 0
  for (;;) {
    const { data, warnings: issues, next_cursor } = await read(cursor)
    data.calls.forEach(call => calls.set(call.call_id, call))
    data.tools.forEach(tool => tools.set(tool.tool_id, tool))
    issues.forEach(issue => warnings.add(issue))
    if (next_cursor == null) break
    if (next_cursor <= cursor || next_cursor >= data.total) throw new Error('Invalid trace cursor')
    cursor = next_cursor
  }
  return { calls: [...calls.values()], tools, warnings: [...warnings] }
}

export interface Row {
  number: number
  call: Call
  tools: Tool[]
  proposal: string
  failed: boolean
}

export const failed = (status: string) => /^(failed|error|failure|timeout|timed_out|aborted)$/i.test(status)

export function indexCalls(trace: Trace, proposals: Proposal[] = []): Row[] {
  // Before selection, a call often carries a title only. Never guess from its order.
  const byTitle = new Map<string, Set<string>>()
  for (const p of proposals) {
    for (const title of [p.title, p.original?.title, p.revised?.title, p.handoff?.title]) {
      if (!title) continue
      const ids = byTitle.get(title) ?? new Set()
      ids.add(p.proposal_id)
      byTitle.set(title, ids)
    }
  }
  return trace.calls.map((call, i) => {
    const matches = call.subject && byTitle.get(call.subject)
    const proposal = call.family || (matches && matches.size === 1 ? [...matches][0] : '')
    const tools = call.tools.flatMap(ref => trace.tools.get(ref.tool_id) ?? [])
    return {
      call, tools, proposal, number: i + 1,
      failed: failed(call.status) || tools.some(tool => failed(tool.status)),
    }
  })
}

export function findTarget(rows: Row[], target: string) {
  const coding = /^coding:(.+):(\d+)$/.exec(target)
  if (coding) {
    const same = rows.filter(({call}) => call.family === coding[1] && call.iteration === Number(coding[2]))
    return same.find(({call}) => call.role === 'coder' || call.tag.startsWith('coder.')) ?? same[0]
  }
  return rows.find(row => row.call.call_id === target) ?? rows.find(row => row.proposal === target)
}

export const initialFilters = { proposal: '', model: '', failures: false }
export function filterTrace(rows: Row[], tools: Map<string, Tool>, filters: typeof initialFilters) {
  const { proposal, model, failures } = filters
  const visible = rows.filter(row =>
    (!model || row.call.model === model) && (!proposal || row.proposal === proposal) && (!failures || row.failed))
  const orphans = model || proposal ? [] : [...tools.values()].filter(
    tool => !tool.request_call_id && !tool.receipt_call_id && (!failures || failed(tool.status)))
  const linked = visible.flatMap(row => row.tools).filter(tool => !failures || failed(tool.status))
  const included = new Map([...linked, ...orphans].map(tool => [tool.tool_id, tool]))
  const failuresCount = visible.filter(row => failed(row.call.status)).length
    + [...included.values()].filter(tool => failed(tool.status)).length
  return { visible, orphans, included, failuresCount }
}

export function savings(context: Call['context']) {
  // Duplicate material spans can overlap each other and entire messages. The
  // larger independent lower bound is safe, whereas summing both is not.
  const messages = context.duplicate_messages.reduce((sum, item) => sum + item.chars, 0)
  const materials = context.duplicate_materials.reduce((max, item) => Math.max(max, (item.copies - 1) * item.chars), 0)
  return Math.max(messages, materials)
}

export function tokenTotals(rows: Row[]) {
  const sum = (key: 'input_tokens' | 'output_tokens' | 'cached_tokens') => {
    let count = 0, value = 0
    for (const {call} of rows) {
      const tokens = call[key]
      if (tokens == null || !Number.isSafeInteger(tokens)) continue
      value += tokens
      count++
    }
    return {value: count ? value : null, count}
  }
  const input = sum('input_tokens'), output = sum('output_tokens'), cached = sum('cached_tokens')
  const recorded = input.count + output.count
  return {
    input: input.value, output: output.value, cached: cached.value,
    total: recorded ? (input.value ?? 0) + (output.value ?? 0) : null,
    partial: (recorded > 0 && recorded < 2 * rows.length) || (cached.count > 0 && cached.count < rows.length),
    savings: rows.reduce((sum, row) => sum + savings(row.call.context), 0),
  }
}

export function peakCall(rows: Row[]) {
  return rows.reduce<Row | undefined>((peak, row) =>
    !peak || (row.call.input_tokens ?? -1) > (peak.call.input_tokens ?? -1) ? row : peak, undefined)
}

// Open a call with the most complete role breakdown when no deep link was supplied.
export function representative(rows: Row[]) {
  const count = (row: Row) => Object.values(row.call.context.role_chars).filter(value => value > 0).length
  return rows.reduce<Row | undefined>((best, row) =>
    !best || count(row) > count(best) || (count(row) === count(best) && row.tools.length > best.tools.length)
      ? row : best, undefined)
}

export function format(value?: number | null) {
  return value == null ? '—' : value.toLocaleString('en-US')
}

const stages = new Map<string, [string, string]>([
  ['context.summary', ['上下文摘要', 'Context summary']],
  ['step1.analyze', ['问题分析', 'Problem analysis']],
  ['step1.research.local', ['本地资料调研', 'Local research']],
  ['step1.screen', ['文献筛选', 'Literature screening']],
  ['step1.card', ['文献卡片', 'Literature card']],
  ['step1.propose', ['起草提案', 'Draft proposal']],
  ['step1.propose.draft', ['提案起草', 'Proposal draft']],
  ['step1.refine', ['细化提案', 'Refine proposal']],
  ['step1.critique.reviewer', ['评审质询', 'Review']],
  ['step1.critique.peer', ['同行质询', 'Peer review']],
  ['step1.revise', ['修订提案', 'Revise proposal']],
  ['step1.revise.replace', ['替换提案', 'Replace proposal']],
  ['step1.memory.revise', ['依据经验修订提案', 'Revise proposal using memory']],
  ['step1.predict', ['结果预测', 'Prediction']],
  ['step1.judge.strong', ['综合评审', 'Proposal review']],
  ['step1.judge.fast', ['快速评审', 'Fast review']],
  ['director.gate.ranking', ['提案排序', 'Rank proposals']],
  ['coder.gateway', ['编码模型调用', 'Coding call']],
  ['step2.pretrain.repair', ['预检修复', 'Preflight repair']],
  ['step2.pretrain.consistency', ['一致性检查', 'Consistency check']],
  ['director.gate.reverify', ['复验评审', 'Retest review']],
  ['step2.decide', ['分析实测结果', 'Evaluate results']],
  ['director.gate.conclusion', ['结论确认', 'Confirm conclusion']],
])

export function title(row: Row, t: Translate) {
  const tag = row.call.tag ?? ''
  const stage = tag.replace(/:repair$/, '')
  const draft = stage.endsWith('.draft') && !stages.has(stage)
  const label = stages.get(draft ? stage.slice(0, -6) : stage)
  const name = label ? t(...label) : t('模型调用', 'Model call')
  return name + (draft ? t('（草稿）', ' (draft)') : '') + (stage !== tag ? t('（修复）', ' (repair)') : '')
}

export function time(call: Call) {
  const stamp = call.started ?? call.ts
  return stamp == null ? '—' : new Date(stamp * 1000).toLocaleTimeString('en-GB', { hour12: false })
}

