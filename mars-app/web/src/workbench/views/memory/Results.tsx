import { useState } from 'react';
import { Icon } from '../../ui';
import {
  decisionLabel, download, entryLabel, entryTitle, highlightParts, previewBlocks, selectEntry,
  type Criteria, type Decision, type Entry, type Screening, type Translate,
} from './model';

function Highlight({ text, query }: { text: string; query: string }) {
  return highlightParts(text, query).map((part, i) => part.hit ? <mark key={i}>{part.text}</mark> : part.text);
}

interface Props {
  t: Translate;
  criteria: Criteria;
  select: (next: Criteria) => void;
  entries: Entry[];
  result?: Screening;
  empty: string;
  pending: boolean;
}

function Preview({ t, result, empty }: Pick<Props, 't' | 'result' | 'empty'>) {
  const [notice, setNotice] = useState<{ result: Screening; success: boolean }>();
  const [raw, setRaw] = useState(false);
  const enabled = !!result && !!result.text.trim();
  const blocks = enabled && !raw ? previewBlocks(result) : [];
  async function copy() {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.text);
      setNotice({ result, success: true });
    } catch {
      setRaw(true);
      setNotice({ result, success: false });
    }
  }
  const copied = notice && notice.result === result ? notice.success : undefined;
  return <section className="panel mem-preview">
    <div className="mem-heading">
      <h2>{t('正文预览', 'Context preview')}</h2>
      <button className="btn" disabled={!enabled} onClick={copy}>
        <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
          <rect x="7" y="7" width="10" height="10" rx="1.5" /><path d="M5 13H3V3h10v2" />
        </svg>{copied ? t('已复制', 'Copied') : t('复制', 'Copy')}
      </button>
    </div>
    {copied === false && <div className="mem-error" role="alert">{t('复制失败，请选中原文复制', 'Select the text and copy it manually.')}</div>}
    {enabled ? <>
      {blocks.length ? <ol className="mem-blocks">{blocks.map((block, i) =>
        <li key={i}><span>{i + 1}</span>{block}</li>)}</ol>
        : <pre className="mem-raw">{result.text}</pre>}
      <footer>
        <label><input type="checkbox" checked={raw} onChange={e => setRaw(e.target.checked)} />
          {t('显示原始引用编号', 'Show reference IDs')}</label>
        <div className="mem-actions">
          <button className="btn" onClick={() => download('memory.md', result.text, 'text/markdown;charset=utf-8')}>
            {t('下载正文', 'Download text')}
          </button>
          <button className="btn" onClick={() => download('memory.json', JSON.stringify(result.package, null, 2))}>
            {t('下载 JSON', 'Download JSON')}
          </button>
        </div>
      </footer>
    </> : <div className="empty">{empty}</div>}
  </section>;
}

export function Results({ entries, result, t, criteria, select, pending, empty }: Props) {
  const records = new Map(entries.map(entry => [entry.id, entry]));
  const [expanded, setExpanded] = useState(false);
  function evidence(row: Decision, chosen = false) {
    const entry = records.get(row.id);
    const title = entryTitle(entry, t);
    const reason = decisionLabel(row, t);
    const action = chosen ? 'remove' : row.reason === 'partial_match' ? 'add'
      : row.reason === 'excluded' || criteria.include_ids.includes(row.id) ? 'restore' : null;
    const label = action === 'remove' ? t('移出', 'Remove')
      : action === 'add' ? t('补入', 'Include')
      : row.reason === 'excluded' ? t('恢复', 'Restore') : t('取消补入', 'Unpin');
    return <article key={row.id} className="mem-evidence">
      <span className={chosen ? 'mem-check' : 'mem-neutral'} aria-hidden="true">
        {chosen ? <Icon name="check" size={16} /> : '–'}
      </span>
      <div>
        <div className="mem-title">
          <strong><Highlight text={title} query={criteria.query} /></strong>
          {row.reason !== 'matched' ? <small>{reason}</small>
            : title !== entryLabel(entry, t) && <small>{entryLabel(entry, t)}</small>}
        </div>
        {entry?.body && <p><Highlight text={entry.body} query={criteria.query} /></p>}
      </div>
      {action && <button className="mem-link" aria-label={label + ' ' + title}
        onClick={() => select(selectEntry(criteria, row.id, action))}>{label}</button>}
    </article>;
  }
  return <div className="mem-columns" aria-busy={pending}>
    <section className="panel mem-selected">
      <div className="mem-heading">
        <h2>{t('入选记录', 'Selected records')} <span>{result?.selected.length ?? 0}</span></h2>
        {!!(criteria.include_ids.length + criteria.exclude_ids.length) &&
          <button className="mem-link" onClick={() => select({ ...criteria, include_ids: [], exclude_ids: [] })}>
            {t('重置选择', 'Reset selection')}
          </button>}
      </div>
      {result?.selected.length ? result.selected.map(row => evidence(row, true)) : <div className="empty">{empty}</div>}
      {!!result?.alternatives.length && <>
        <div className="mem-heading"><h2>{t('备选建议', 'Alternatives')}</h2></div>
        {result.alternatives.slice(0, 2).map(row => evidence(row))}
      </>}
      {!!result?.skipped.length && <details open={expanded} onToggle={e => setExpanded(e.currentTarget.open)}>
        <summary>{t('跳过原因', 'Skipped records')} · {result.skipped.length}</summary>
        {expanded && result.skipped.map(row => evidence(row))}
      </details>}
    </section>
    <Preview {...{ t, result, empty }} />
  </div>;
}
