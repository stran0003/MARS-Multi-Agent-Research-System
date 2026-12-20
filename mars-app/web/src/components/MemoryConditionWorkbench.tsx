import { useEffect, useState } from 'react';
import {
  changeSelection, highlightParts, skipReasons, sources, stageFile, stages,
  type MemoryScreenRequest, type MemoryScreenResult,
} from '../memoryConditions';
import { useT } from '../prefs';
import { workbench } from '../workbench';
import { ErrorNote } from './ui';
import './MemoryConditionWorkbench.css';

const initial: MemoryScreenRequest = { query: '', stage: 'proposal', budget: 800, include_ids: [], exclude_ids: [] };
type Response = { criteria: MemoryScreenRequest; result?: MemoryScreenResult; error?: string };
type Row = MemoryScreenResult['selected' | 'alternatives' | 'skipped'][number];

function Highlight({ text, terms }: { text: string; terms: string[] }) {
  return highlightParts(text, terms).map((part, i) => part.hit ? <mark key={i}>{part.text}</mark> : part.text);
}

function EvidenceCard({ row, pinned, choose }: {
  row: Row; pinned: boolean; choose: (row: Row, include: boolean) => void;
}) {
  const t = useT();
  const removable = row.reason === 'matched' || row.reason === 'manual' || (pinned && row.reason === 'over_budget');
  const canAdd = ['alternative', 'excluded', 'criterion_conflict'].includes(row.reason);
  const action = removable ? t('移出') : row.reason === 'excluded' ? t('恢复') : t('补入');
  const title = row.title || row.id;
  return <article className="mc-evidence">
    <div className="mc-row">
      <strong><Highlight text={title} terms={row.matched} /></strong>
      {(canAdd || removable) && <button type="button" aria-label={`${action} ${title}`}
        onClick={() => choose(row, !removable)}>{action}</button>}
    </div>
    {(removable || canAdd) && row.body && <p><Highlight text={row.body} terms={row.matched} /></p>}
    <div className="mc-meta">
      <span className="mc-kind">{t(sources[row.kind])}</span>
      <span>{row.source || row.id}</span>
      {row.version != null && <span>v{String(row.version).replace(/^v/i, '')}</span>}
      {row.reason === 'manual' && <span>{t('手动补入')}</span>}
    </div>
    {row.reason !== 'matched' && row.reason !== 'manual' && row.reason !== 'alternative' &&
      <div className="mc-reason">{[t(skipReasons[row.reason]), ...row.gaps].join(' · ')}</div>}
  </article>;
}

function downloadPackage(result: MemoryScreenResult, format: 'json' | 'md') {
  const file = stageFile(result, format);
  if (!file) return;
  const url = URL.createObjectURL(new Blob([file.content], { type: file.type }));
  try {
    const link = document.createElement('a');
    link.download = file.name;
    link.href = url;
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export function MemoryConditionWorkbench() {
  const t = useT();
  const [{ criteria, delay }, setRequest] = useState({ criteria: initial, delay: false });
  const [response, setResponse] = useState<Response>();
  const [notice, setNotice] = useState<{ result: MemoryScreenResult; label: string }>();
  const [showSkipped, setShowSkipped] = useState(false);
  const { query, stage, budget } = criteria;
  const validBudget = Number.isInteger(budget) && budget >= 1 && budget <= 100000;
  const valid = validBudget && /[\p{L}\p{N}]/u.test(query);
  const change = (patch: Partial<MemoryScreenRequest>, wait = false) =>
    setRequest({ criteria: { ...criteria, ...patch }, delay: wait });

  // A result belongs to a single request, even when the user returns to an earlier query.
  useEffect(() => {
    if (!valid) return;
    let active = true;
    const run = () => workbench.screenMemory({ ...criteria, query: criteria.query.trim() }).then(
      result => { if (active) setResponse({ criteria, result }); },
      (error: Error) => { if (active) setResponse({ criteria, error: error.message }); },
    );
    const timer = delay ? setTimeout(run, 300) : undefined;
    if (!delay) void run();
    return () => { active = false; clearTimeout(timer); };
  }, [criteria, delay, valid]);

  const current = response?.criteria === criteria ? response : undefined;
  const result = current?.result;
  const pending = valid && !current;
  const used = result?.used ?? 0;
  const canExport = !!result?.text.trim();
  const emptyState = () => {
    if (!validBudget) return t('预算范围为 1 至 100000 字');
    if (!valid) return t('输入检索条件');
    if (pending) return t('正在检索…');
    if (current?.error) return t('检索失败');
    if (result?.skipped.some(row => row.reason === 'over_budget')) return t('超出预算');
    if (result?.skipped.some(row => row.reason === 'criterion_conflict')) return t('判据冲突');
    return t('证据不足');
  };
  const empty = !canExport && emptyState();
  const choose = (row: Row, include: boolean) => {
    const next = changeSelection(criteria, row, include);
    if (result && Math.max(next.include_ids.length, next.exclude_ids.length) > 100) {
      setNotice({ result, label: '每种操作最多 100 条' });
      return;
    }
    change(next);
  };
  const card = (row: Row) =>
    <EvidenceCard key={row.id} row={row} pinned={criteria.include_ids.includes(row.id)} choose={choose} />;
  const copy = async () => {
    if (!result || !canExport) return;
    try {
      await navigator.clipboard.writeText(result.text);
      setNotice({ result, label: '已复制' });
    } catch {
      setNotice({ result, label: '复制失败' });
    }
  };

  return <div className="mc-workbench">
    <form className="card mc-toolbar" onSubmit={e => { e.preventDefault(); if (valid) change({}); }}>
      <label className="mc-search">{t('检索记忆')}
        <input type="search" value={query} maxLength={4000} placeholder={t('候选名、指标或实验条件')}
          onChange={e => change({ query: e.target.value, include_ids: [], exclude_ids: [] }, true)} />
      </label>
      <label>{t('阶段')}
        <select value={stage} onChange={e => change({ stage: e.target.value as MemoryScreenRequest['stage'] })}>
          {Object.entries(stages).map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}
        </select>
      </label>
      <label>{t('字符预算')}
        <input type="number" min={1} max={100000} step={1} value={budget || ''} aria-invalid={!validBudget}
          onChange={e => change({ budget: Number(e.target.value) }, true)} />
      </label>
      <button className="primary" type="submit" disabled={!valid}>
        <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7">
          <circle cx="8.5" cy="8.5" r="6" /><path d="m13 13 5 5" />
        </svg>{t('检索')}
      </button>
      <div className="mc-meter" role="status">
        {validBudget ? <>
          <progress aria-label={t('字符预算')} value={used} max={budget} />
          <span>{t('{used} / {budget} 字', { used, budget })} · {Math.round(used / budget * 100)}%</span>
        </> : <span className="mc-invalid">{t('预算范围为 1 至 100000 字')}</span>}
      </div>
    </form>
    {current?.error && <ErrorNote error={current.error} />}
    <div className="mc-panels" aria-busy={pending}>
      <section className="card mc-list">
        <h2>{t('入选证据')} <span>{result?.selected.length ?? 0}</span></h2>
        {result?.selected.length ? result.selected.map(card) : <p className="mc-empty">{empty}</p>}
        {!!result?.alternatives.length && <>
          <h2>{t('备选建议')} <span>{result.alternatives.length}</span></h2>
          {result.alternatives.map(card)}
        </>}
        {!!result?.skipped.length && <details open={showSkipped} onToggle={e => setShowSkipped(e.currentTarget.open)}>
          <summary>{t('已跳过记录及原因')} · {result.skipped.length}</summary>
          {showSkipped && result.skipped.map(card)}
        </details>}
      </section>
      <section className="card mc-preview">
        <div className="mc-row">
          <h2>{t('上下文预览')} <span>{t(stages[stage])}</span></h2>
          <button type="button" disabled={!canExport} onClick={copy}>
            <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
              <rect x="7" y="7" width="10" height="10" rx="1.5" /><path d="M5 13H3V3h10v2" />
            </svg>{t('复制')}
          </button>
        </div>
        <div className="mc-text">{canExport ? result?.text : <span className="muted">{empty}</span>}</div>
        <div className="mc-downloads">
          <button type="button" disabled={!canExport} onClick={() => result && downloadPackage(result, 'json')}>{t('下载')} JSON</button>
          <button type="button" disabled={!canExport} onClick={() => result && downloadPackage(result, 'md')}>{t('下载')} Markdown</button>
        </div>
        {notice && notice.result === result && <div role="status">{t(notice.label)}</div>}
      </section>
    </div>
  </div>;
}
