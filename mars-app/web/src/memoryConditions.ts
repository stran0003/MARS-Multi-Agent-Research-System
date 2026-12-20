export const stages = {
  proposal: '提案阶段', coding: '编码', screening: '筛选', validation: '验证', summary: '总结',
};

export const skipReasons = {
  condition_mismatch: '条件不符',
  criterion_conflict: '判据冲突',
  version_conflict: '版本冲突',
  insufficient_evidence: '证据不足',
  excluded: '手动移出',
  over_budget: '超出预算',
  duplicate: '重复记录',
  irrelevant: '不相关',
};

export const sources = { card: '记忆卡片', insight: '经验', record: '实验记录' };

export interface MemoryScreenRequest {
  query: string;
  stage: keyof typeof stages;
  budget: number;
  include_ids: string[];
  exclude_ids: string[];
}

interface Evidence {
  id: string;
  title: string;
  body: string;
  kind: keyof typeof sources;
  source: string;
  version?: string | number;
  conflict_ids?: string[];
  matched: string[];
  gaps: string[];
}

export interface MemoryScreenResult extends Pick<MemoryScreenRequest, 'query' | 'stage' | 'budget'> {
  used: number;
  text: string;
  selected: (Evidence & { reason: 'matched' | 'manual' })[];
  alternatives: (Evidence & { reason: 'alternative' })[];
  skipped: (Evidence & { reason: keyof typeof skipReasons })[];
  package: Record<string, unknown>;
}

export function changeSelection(criteria: MemoryScreenRequest, row: Evidence, include: boolean) {
  const { id, conflict_ids } = row;
  const include_ids = criteria.include_ids.filter(key => key !== id && !(include && conflict_ids?.includes(key)));
  const exclude_ids = criteria.exclude_ids.filter(key => key !== id);
  (include ? include_ids : exclude_ids).push(id);
  return { include_ids, exclude_ids };
}

// Merge overlapping matches in the original text. Never insert markup into the exported content.
export function highlightParts(text: string, terms: string[]) {
  const lower = text.toLowerCase();
  if (lower.length !== text.length) return [{ text, hit: false }];
  const hits = new Uint8Array(text.length);
  for (const term of terms) {
    const key = term.toLowerCase();
    if (!key) continue;
    for (let index = lower.indexOf(key); index >= 0; index = lower.indexOf(key, index + 1)) {
      hits.fill(1, index, index + key.length);
    }
  }
  const parts = [];
  for (let start = 0, end; start < text.length; start = end) {
    end = start + 1;
    while (end < text.length && hits[start] === hits[end]) end++;
    parts.push({ text: text.slice(start, end), hit: !!hits[start] });
  }
  return parts;
}

export function stageFile(result: MemoryScreenResult, format: 'json' | 'md') {
  if (!result.text.trim()) return null;
  return {
    name: `mars-memory-${result.stage}.${format}`,
    type: format === 'json' ? 'application/json' : 'text/markdown;charset=utf-8',
    content: format === 'json' ? JSON.stringify(result.package, null, 2) : result.text,
  };
}
