import { useEffect, useMemo, useRef, useState } from 'react';
import { formatNumber as count } from '../format';
import { useT } from '../prefs';
import { filterTrace, traceScope, traceSummary, traceTokenTotals, type TraceAudit, type TraceItem } from '../traceAudit';
import { ContextPackingView, PackingTotals } from './ContextPackingView';
import { TraceOverview } from './TraceOverview';
import { eventInput, eventKinds, eventOutput, percent, stepName, traceTitle, warningText } from './traceLabels';
import './TraceAuditPanel.css';

const relations: Record<string, string> = {
  request: '发起调用', receipt: '结果传入', plan: '同参数诊断', invoked: '调用工具',
  returned: '收到结果', diagnostic: '同参数工具',
};
const eventKey = (item: TraceItem) => item.event_index ?? item.id;
const duplicateChars = (item: TraceItem) => item.packing?.duplicate_chars ?? item.overlap?.duplicate_chars ?? 0;
const clock = (item: TraceItem) => item.ts == null ? '—' :
  new Date(item.ts * 1000).toLocaleTimeString('en-GB', { hour12: false });
type Selection = { byStep: Map<number, TraceItem>; select: (item: TraceItem) => void };

function EventDetails({ item, byStep, select, inspect }: Selection & { item: TraceItem; inspect: () => void }) {
  const t = useT();
  const { issue, parent } = item;
  const comparison = item.packing?.reference || item.overlap;
  const links = (item.relations || []).flatMap(relation => {
    const target = byStep.get(relation.event_index);
    return target && Object.hasOwn(relations, relation.kind) ? [{ target, label: relations[relation.kind] }] : [];
  });
  if (links.length && item.kind !== 'model' && !item.relations?.some(r => r.kind === 'plan')) {
    links.push({ target: item, label: item.status === 'failed' ? '执行失败' : '执行工具' });
  }
  links.sort((a, b) => (a.target.event_index ?? 0) - (b.target.event_index ?? 0));
  const input = eventInput(item, t);
  const output = eventOutput(item, t);
  const failed = item.status === 'failed';
  return <section className="ta-detail">
    <div className="ta-spread">
      <h3>{traceTitle(item, t)}</h3>
      <span>{clock(item)}{item.duration_s != null && <> · {count(item.duration_s, 3)} s</>}</span>
    </div>
    <div className="ta-row">
      <span>{stepName(item, t)}</span>
      {item.event_index != null && <span>{t(eventKinds[item.kind])}</span>}
      {item.proposal && <b>{traceScope(item)}</b>}
      {item.degraded ? <strong className="ta-fallback">{t('备用模型')} · {item.requested_role} → {item.role}</strong>
        : item.role && <span>{item.role}</span>}
      {item.model && <span>{item.model}</span>}
      {failed && <strong className="ta-error">{t('失败')}</strong>}
      {item.status === 'running' && <strong>{t('运行中')}</strong>}
      {!!item.packing?.messages.length && <button className="ta-link" aria-haspopup="dialog" onClick={inspect}>
        {t('拼接明细')} ↗</button>}
    </div>
    {failed && <div className="ta-problem">
      {issue && <b>{t('出错字段')} · {issue.field}</b>}
      {output && <div>{output}</div>}
      {parent?.stage === 'step2.implement' && parent.status === 'completed' &&
        <div>{t('父任务')} · {t('编码已完成')} · {t('第 {step} 步', { step: parent.event_index + 1 })}</div>}
      {!issue && !output && <span>{t('执行失败')}</span>}
    </div>}
    {!!links.length && <div className="ta-chain">{links.map(({ target, label }) => {
      const content = <><span>{t(label)} · {stepName(target, t)}</span>
        <b>{target.kind === 'model' && target.model || traceTitle(target, t)}</b></>;
      return target === item ? <div key={label} data-failed={failed}>{content}</div> :
        <button key={label + eventKey(target)} data-failed={target.status === 'failed'}
          onClick={() => select(target)}>{content} ↗</button>;
    })}</div>}
    {comparison ? <div className="ta-compare">
      <b>{comparison.proposal} · {item.packing?.reference ? t('单份引用') : t('重复拼接')}</b>
      <PackingTotals comparison={comparison} sent={!!item.packing?.reference} />
    </div> : duplicateChars(item) > 0 && <div className="ta-compare">
      {t('重复拼接')} · {t('{count} 字', { count: count(duplicateChars(item)) })}
      {item.packing?.duplicate_bytes != null && <> · {count(item.packing.duplicate_bytes)} B</>}
    </div>}
    {!failed && output && <div><b>{item.kind === 'model' ? t('回复摘要') : t('返回')}</b><p>{output}</p></div>}
    {item.tool === 'Edit' && (item.edit_before_chars != null || item.edit_after_chars != null) &&
      <div className="ta-row">
        <span>{t('修改前')} · {t('{count} 字', { count: count(item.edit_before_chars) })}</span>→
        <span>{t('修改后')} · {t('{count} 字', { count: count(item.edit_after_chars) })}</span>
      </div>}
    {input && <details><summary>{t('请求信息')}</summary><p>{input}</p></details>}
  </section>;
}

function EventList({ items, selected, select }: {
  items: TraceItem[]; selected: TraceItem; select: Selection['select'];
}) {
  const t = useT();
  const list = useRef<HTMLDivElement>(null);
  const active = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const container = list.current;
    const row = active.current;
    if (!container || !row) return;
    if (row.offsetTop < container.scrollTop ||
        row.offsetTop + row.offsetHeight > container.scrollTop + container.clientHeight) {
      container.scrollTop = row.offsetTop - (container.clientHeight - row.offsetHeight) / 2;
    }
  }, [selected, items]);
  return <div ref={list} className="ta-list" role="group" aria-label={t('调用时间轴')}>
    {items.map(item => <button key={eventKey(item)} aria-pressed={item === selected}
      ref={item === selected ? active : null} data-failed={item.status === 'failed'} onClick={() => select(item)}>
      <span>{stepName(item, t)}</span>
      <b>{traceTitle(item, t)}{item.degraded && <small>{t('备用模型')}</small>}{duplicateChars(item) > 0 && <small>{t('重复拼接')}</small>}</b>
      {item.status === 'failed' ? <strong>{t('失败')}</strong> : item.kind === 'model' ?
        <span>{count(item.input_tokens)} ↓　{count(item.output_tokens)} ↑</span> :
        <span>{item.event_index == null ? clock(item) : t(eventKinds[item.kind])}</span>}
    </button>)}
  </div>;
}

export function TraceAuditPanel({ data }: { data: TraceAudit }) {
  const t = useT();
  const { items } = data;
  const [proposal, setProposal] = useState('');
  const [model, setModel] = useState('');
  const [failures, setFailures] = useState(false);
  const [kind, setKind] = useState('');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<string | number | null>(null);
  const [packing, setPacking] = useState(false);
  const events = useRef<HTMLDivElement>(null);
  const revealDetail = useRef(false);
  const byStep = useMemo(() => {
    const map = new Map<number, TraceItem>();
    for (const item of items) if (item.event_index != null) map.set(item.event_index, item);
    return map;
  }, [items]);
  const proposals = [...new Set(items.map(traceScope).filter(Boolean))];
  const names = [...new Set(items.filter(i => i.kind === 'model').map(i => i.model).filter(Boolean))];
  const scoped = useMemo(() => filterTrace(items, { proposal, model, failures }), [items, proposal, model, failures]);
  const summary = traceSummary(scoped);
  const models = scoped.filter(i => i.kind === 'model');
  const tokens = traceTokenTotals(models);
  const estimated = summary.peak_ratio != null &&
    !models.some(item => item.window_ratio === summary.peak_ratio);
  const duplicate = scoped.reduce((sum, item) => sum + duplicateChars(item), 0);
  const kinds = Object.keys(eventKinds).filter(k => scoped.some(item => item.kind === k));
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return scoped.filter(item => {
      if (kind === 'duplicate' ? !duplicateChars(item) : kind && item.kind !== kind) return false;
      return !needle || [traceTitle(item, t), eventInput(item, t), eventOutput(item, t), item.model, item.tag, item.proposal, item.issue?.field]
        .some(text => text?.toLowerCase().includes(needle));
    });
  }, [scoped, query, kind, t]);
  const preferred = proposal && models.find(item => item.tag === 'step1.predict') ||
    models.reduce<TraceItem | undefined>((best, item) =>
      best && (best.input_tokens ?? -1) >= (item.input_tokens ?? -1) ? best : item, undefined);
  const current = visible.find(item => eventKey(item) === selected) ||
    (preferred && visible.includes(preferred) ? preferred : visible[0]);
  const related = current?.relations?.map(r => byStep.get(r.event_index))
    .find(item => item?.kind === 'model' && models.includes(item));
  const context = current?.kind === 'model' ? current : related || preferred;

  useEffect(() => {
    if (revealDetail.current && !packing) {
      revealDetail.current = false;
      events.current?.querySelector('.ta-detail')?.scrollIntoView({ block: 'nearest' });
    }
  }, [current, packing]);

  function resetList() {
    setKind('');
    setQuery('');
    setSelected(null);
  }
  function select(item: TraceItem) {
    // A tool can point to a model hidden by the current filters. Reveal the precise target.
    if (!visible.includes(item)) {
      resetList();
      if (proposal && traceScope(item) !== proposal) setProposal('');
      if (model && item.model !== model) setModel('');
      if (failures && item.status !== 'failed') setFailures(false);
    }
    setSelected(eventKey(item));
  }
  function follow(item: TraceItem) {
    // The detail sits below the list in a side pane. Reveal it only for explicit cross-links.
    revealDetail.current = item.kind !== 'model' || !packing;
    select(item);
  }
  function inspect(item: TraceItem) {
    select(item);
    setPacking(true);
  }

  return <div className="ta-panel">
    <div className="ta-row ta-filters">
      <select aria-label={t('提案范围')} value={proposal} onChange={e => { setProposal(e.target.value); resetList(); }}>
        <option value="">{t('全部提案')}</option>
        {proposals.map(value => <option key={value}>{value}</option>)}
      </select>
      <select aria-label={t('模型筛选')} value={model} onChange={e => { setModel(e.target.value); resetList(); }}>
        <option value="">{t('全部模型')}</option>
        {names.map(value => <option key={value}>{value}</option>)}
      </select>
      <button aria-pressed={failures} onClick={() => { setFailures(!failures); resetList(); }}>{t('仅失败')}</button>
    </div>
    <div className="ta-card">
      <div className="ta-kpis">
        <div>{t('模型调用')}<strong>{count(summary.models)}</strong></div>
        <div>{t('工具执行')}<strong>{count(summary.tools)}</strong></div>
        <div>{t('工具失败')}<strong className={summary.tool_failures ? 'ta-error' : ''}>{count(summary.tool_failures)}</strong></div>
        <div><span>{t('峰值上下文占比')}{estimated && <small> · {t('仅预算估算')}</small>}</span><strong>{percent(summary.peak_ratio)}</strong></div>
      </div>
      {models.length > 0 && <div className="ta-tokens">
        <span>{t('累计 token')} <b>{count(tokens.total)}</b></span>
        <span>{t('输入 token')} <b>{count(tokens.input)}</b></span>
        <span>{t('输出 token')} <b>{count(tokens.output)}</b></span>
        <span>{t('输入缓存命中')} <b>{count(tokens.cached)}</b></span>
      </div>}
      {context && <TraceOverview models={models} current={context} select={select} inspect={() => inspect(context)} />}
      {!!data.warnings?.length && <details className="ta-notes">
        <summary>{t('记录提示')} · {count(data.warnings.length)}</summary>
        {data.warnings.map(warning => <div key={warning}>{warningText(warning, t)}</div>)}
      </details>}
    </div>
    <div className="ta-row ta-filters">
      <select aria-label={t('事件类型')} value={kind} onChange={e => setKind(e.target.value)}>
        <option value="">{t('全部事件')} · {count(scoped.length)}</option>
        {kinds.map(key => <option key={key} value={key}>{t(eventKinds[key])}</option>)}
        {duplicate > 0 && <option value="duplicate">{t('重复拼接')}</option>}
      </select>
      {duplicate > 0 && <button aria-pressed={kind === 'duplicate'}
        onClick={() => { setQuery(''); setKind(kind === 'duplicate' ? '' : 'duplicate'); }}>
        {t('重复拼接')} · {t('{count} 字', { count: count(duplicate) })}
      </button>}
      <input type="search" value={query} aria-label={t('搜索轨迹')} placeholder={t('搜索调用或回复')}
        onChange={e => setQuery(e.target.value)} />
    </div>
    {current ? <div className="ta-card ta-events" ref={events}>
      <EventList items={visible} selected={current} select={select} />
      <EventDetails item={current} byStep={byStep} select={follow} inspect={() => inspect(current)} />
    </div> : <div className="ta-empty">{items.length ? t('没有匹配的事件') : t('没有调用记录')}</div>}
    {packing && current?.packing && <ContextPackingView item={current} byStep={byStep}
      models={models.filter(item => item.packing?.messages.length)} select={follow} onClose={() => setPacking(false)} />}
  </div>;
}
