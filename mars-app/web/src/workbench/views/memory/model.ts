import type { Translate } from '../../types';
export type { Translate };

export const stages = {
  director: ['统筹', 'Direction'], analysis: ['分析', 'Analysis'], proposal: ['提案', 'Proposal'],
  critique: ['质询', 'Critique'], review: ['评审', 'Review'], coding: ['编码', 'Coding'],
  screening: ['筛选', 'Screening'], validation: ['验证', 'Validation'], summary: ['总结', 'Summary'],
  prediction: ['预测', 'Prediction'],
} as const;
export type Stage = keyof typeof stages;
export type Quotas = Partial<Record<Stage, number>>;

export function stageLabel(stage: Stage, t: Translate) {
  const [zh, en] = stages[stage];
  return t(zh, en);
}

export interface Entry {
  id: string;
  revision?: string;
  title?: string;
  candidate_id?: string;
  kind: string;
  body?: string;
  tags?: string[];
}
export interface Decision {
  id: string;
  reason: string;
  gaps?: string[];
}
export interface Criteria {
  query: string;
  stage: Stage;
  budget: number;
  include_ids: string[];
  exclude_ids: string[];
}
export interface Screening {
  text: string;
  used: number;
  selected: Decision[];
  alternatives: Decision[];
  skipped: Decision[];
  package: Record<string, unknown>;
}
export interface Memory {
  entries: Entry[];
  screening?: Screening;
}

const reasons: Record<string, [string, string]> = {
  condition_mismatch: ['条件或阶段不符', 'Conditions or stage differ'],
  excluded: ['已移出', 'Removed'],
  irrelevant: ['未命中', 'No match'],
  insufficient_evidence: ['证据不足', 'Missing evidence'],
  over_budget: ['超出预算', 'Over budget'],
  partial_match: ['部分命中', 'Partial match'],
  manual: ['手动补入', 'Added manually'],
  matched: ['已入选', 'Included'],
};

export function decisionLabel(row: Decision, t: Translate) {
  const label = Object.hasOwn(reasons, row.reason) ? t(...reasons[row.reason]) : t('已跳过', 'Skipped');
  return [label, ...(row.gaps ?? [])].join(' · ');
}

export function entryLabel(entry: Entry | undefined, t: Translate) {
  return entry?.kind === 'insight' ? t('经验总结', 'Insight') : t('实验记录', 'Experiment');
}

export function entryTitle(entry: Entry | undefined, t: Translate) {
  if (!entry?.title || entry.title === entry.candidate_id || entry.title === entry.id) return entryLabel(entry, t);
  return entry.title;
}

export function selectEntry(criteria: Criteria, id: string, action: 'add' | 'remove' | 'restore') {
  const include_ids = criteria.include_ids.filter(key => key !== id);
  const exclude_ids = criteria.exclude_ids.filter(key => key !== id);
  if (action === 'add') include_ids.push(id);
  if (action === 'remove') exclude_ids.push(id);
  return { ...criteria, include_ids, exclude_ids };
}

// Mark overlapping literal matches without changing the source or the export.
export function highlightParts(text: string, query: string) {
  const lower = text.toLowerCase();
  const terms = query.toLowerCase().match(/[\p{L}\p{N}_]+/gu);
  if (!terms || lower.length !== text.length) return [{ text, hit: false }];
  const hits = new Uint8Array(text.length);
  for (const term of new Set(terms)) {
    for (let i = lower.indexOf(term); i >= 0; i = lower.indexOf(term, i + 1)) {
      hits.fill(1, i, i + term.length);
    }
  }
  const parts = [];
  for (let start = 0; start < text.length;) {
    let end = start + 1;
    while (end < text.length && hits[end] === hits[start]) end++;
    parts.push({ text: text.slice(start, end), hit: !!hits[start] });
    start = end;
  }
  return parts;
}

export function validBudget(value: number) {
  return Number.isInteger(value) && value >= 0 && value <= 100000;
}

// Reference offsets are measured in Python code points, not UTF-16 units.
export function previewBlocks(result: Screening) {
  const references = result.package.references;
  if (!Array.isArray(references) || references.length !== result.selected.length) return [];
  const points = Array.from(result.text);
  return result.selected.map(({ id }, index) => {
    const ref = references[index];
    const text = points.slice(ref.start, ref.end).join('');
    const prefix = '[' + id + '] ';
    return text.startsWith(prefix) ? text.slice(prefix.length) : text;
  });
}

export function download(name: string, content: string, type = 'application/json') {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.download = name;
  link.href = url;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
