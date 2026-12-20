import { EN } from '../en';
import type { useT } from '../prefs';
import type { TraceItem } from '../traceAudit';

type Translate = ReturnType<typeof useT>;
export const eventKinds: Record<string, string> = {
  model: '模型', tool: '工具', skill: '技能', eval: '评测', check: '检查', human: '人工确认', skip: '跳过',
};

const stages: Record<string, string> = {
  'step1.propose': '起草方案', 'step1.critique.reviewer': '评审质询', 'step1.critique.peer': '同行质询',
  'step1.revise': '修订与答辩', 'step1.revise.replace': '修订与答辩', 'step1.predict': '结果预测', 'coder.gateway': '编码模型调用',
  'human.contract': '研究约定', 'human.proposals': '路线审批', 'human.conclusion': '结论确认',
  'step1.research.reuse': '文献检索记录',
};

const sources: Record<string, string> = {
  message: '消息正文', current_call: '当前调用', current_evidence: '本轮证据', contract: '任务约束', frontier: '候选前沿',
  project_material: '项目资料', evidence_table: '证据表', parent_card: '父代记录', family_history: '路线历史',
  literature: '文献', failed_attempt: '失败记录', skill: '技能说明', user_note: '用户备注',
  project: '项目设置', tools: '工具说明', memory: '记忆', memory_library_card: '经验卡',
  memory_library_core: '核心经验', memory_library_stage: '阶段经验', insight: '研究经验',
  negative_index: '负例索引', pending_insight: '待核实经验', gate_feedback: '检查反馈', unattributed: '未归类',
};

const palette: Record<string, string> = {
  current_call: '#3978dc', current_evidence: '#1ca185', project_material: '#8a5bc9', contract: '#d79130',
  memory: '#d56089', frontier: '#61b6c8', evidence_table: '#bb7144', parent_card: '#57657f',
};

export function sourceName(kind: string, t: Translate) {
  return t(Object.hasOwn(sources, kind) ? sources[kind] : '其他上下文');
}

export function sourceColor(kind: string) {
  return Object.hasOwn(palette, kind) ? palette[kind] : '#98a3b3';
}

export function traceTitle(item: TraceItem, t: Translate) {
  if (item.kind === 'tool' && item.tool) return item.tool;
  if (item.tag && Object.hasOwn(stages, item.tag)) return t(stages[item.tag]);
  const title = item.title || item.tag || t(eventKinds[item.kind]);
  return t({ zh: title, en: item.title_en || (Object.hasOwn(EN, title) && EN[title]) || item.tag || title });
}

export function stepName(item: TraceItem, t: Translate) {
  return item.event_index == null ? t(eventKinds[item.kind]) : t('第 {step} 步', { step: item.event_index + 1 });
}

export function percent(ratio?: number | null) {
  return ratio == null || !Number.isFinite(ratio) ? '—' : (ratio * 100).toFixed(2) + '%';
}

export function width(ratio?: number | null) {
  return Math.max(0, Math.min(100, (ratio || 0) * 100)) + '%';
}

export function warningText(value: string, t: Translate) {
  const budget = /^预算快照 (\d+) 与逐调用合计 (\d+) 不一致，分别显示$/.exec(value);
  if (budget) return t('预算快照 {snapshot} 与逐调用合计 {total} 不一致，分别显示', { snapshot: budget[1], total: budget[2] });
  return Object.hasOwn(EN, value) ? t(value) : value;
}

export function eventOutput(item: TraceItem, t: Translate) {
  const { issue, output } = item;
  if (issue?.code === 'too_small' && issue.actual != null && issue.minimum != null) {
    return t('选项数 {actual}，至少需要 {minimum} 个', { actual: issue.actual, minimum: issue.minimum });
  }
  if (issue?.code === 'unknown_layer') return t('未知记忆层');
  if (item.kind === 'human' && ['已确认', '未确认'].includes(output)) return t(output);
  if (item.tag === 'step1.predict' && output?.startsWith('启动概率 ')) {
    return output.replace(/(启动概率|过筛概率|达标概率) /g, label => t(label.trim()) + ' ');
  }
  if (item.tag?.startsWith('step1.critique.') && output) {
    return output.split(' · ').map(part => ['建议修订', '建议淘汰', '建议采纳'].includes(part) ? t(part) : part).join(' · ');
  }
  if (item.tag === 'step1.research.reuse') {
    const match = /^复用 (\d+) 张证据卡(?: · 外部查询 (\d+) 次)?$/.exec(output);
    if (match) return t('复用 {count} 张证据卡', { count: match[1] })
      + (match[2] ? ' · ' + t('外部查询 {count} 次', { count: match[2] }) : '');
  }
  return output;
}

export function eventInput(item: TraceItem, t: Translate) {
  if (item.kind !== 'eval' || !item.input) return item.input;
  return item.input.replace(/\b(\d+) 步/g, (_, n) => t('{count} 步', { count: n }))
    .replace(/种子 (\d+)/g, (_, n) => t('种子') + ' ' + n);
}
