import { formatNumber as count } from '../format';
import { useT } from '../prefs';
import type { TraceItem } from '../traceAudit';
import { percent, sourceColor, sourceName, stepName, traceTitle, width } from './traceLabels';

function Composition({ item, inspect }: { item: TraceItem; inspect: () => void }) {
  const t = useT();
  const sources = item.sources || [];
  return <section className="ta-composition">
    <div className="ta-spread">
      <h3>{t('上下文窗口')}</h3>
      {!!item.packing?.messages.length &&
        <button aria-haspopup="dialog" onClick={inspect}>{t('拼接明细')}</button>}
      <span>{item.model} · {stepName(item, t)}</span>
    </div>
    <div className="ta-spread">
      <span>{t('实测输入')}　<b>{count(item.input_tokens)}</b>
        {item.window_tokens != null && <> / {count(item.window_tokens)}</>} tokens</span>
      {item.window_tokens == null ? <span>{t('窗口未记录')}</span> : <b>{percent(item.window_ratio)}</b>}
    </div>
    {item.window_ratio != null && <div className="ta-segments"><i style={{ width: width(item.window_ratio) }} /></div>}
    {sources.length > 0 ? <>
      <div className="ta-spread">
        <span>{t('拼接估算')}　<b>{count(item.context_tokens)}</b> / {count(item.budget_tokens)}</span>
        <b>{percent(item.budget_ratio)}</b>
      </div>
      <div className="ta-segments">{sources.map(source => <i key={source.kind}
        style={{ width: width((source.ratio ?? 0) * (item.budget_ratio ?? 1)), background: sourceColor(source.kind) }}
        title={sourceName(source.kind, t) + ' · ' + count(source.tokens)} />)}</div>
      <div className="ta-sources">{sources.map(source => <div key={source.kind}>
        <span><i style={{ background: sourceColor(source.kind) }} />{sourceName(source.kind, t)}</span>
        <b>{count(source.tokens)}</b><span>{percent(source.ratio)}</span>
      </div>)}</div>
    </> : <span>{t('没有上下文清单')}</span>}
  </section>;
}

export function TraceOverview({ models, current, select, inspect }: {
  models: TraceItem[]; current: TraceItem; select: (item: TraceItem) => void; inspect: () => void;
}) {
  const t = useT();
  const peak = models.reduce<number | null>((max, m) => m.input_tokens == null ? max :
    Math.max(max ?? 0, m.input_tokens), null);
  const short = models.length <= 6;
  const selected = models.indexOf(current);
  // Limit the number of focus targets and preserve exact per-call values for long runs.
  const size = 64;
  const start = Math.floor(selected / size) * size;
  const end = Math.min(models.length, start + size);

  return <div className="ta-overview">
    <Composition item={current} inspect={inspect} />
    <section className="ta-input">
      <div className="ta-spread"><h3>{t('每次输入')}</h3><b>{t('峰值')} {count(peak)}</b></div>
      <div className="ta-bars" data-short={short} role="group" aria-label={t('每次输入')}>
        {models.slice(start, end).map((model, i) => {
          const label = [stepName(model, t), traceTitle(model, t), count(model.input_tokens) + ' tokens'].join(' · ');
          const ratio = peak && model.input_tokens ? model.input_tokens / peak : 0;
          return <button key={start + i} aria-pressed={model === current} aria-label={label}
            title={label} onClick={() => select(model)} tabIndex={current === model ? 0 : -1}
            onKeyDown={e => {
              if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
              e.preventDefault();
              const next = models[start + i + (e.key === 'ArrowRight' ? 1 : -1)];
              if (!next) return;
              const chart = e.currentTarget.parentElement;
              select(next);
              requestAnimationFrame(() => chart?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus());
            }}>
            <i style={{ height: width(ratio) }}>
              {short && <span>{count(model.input_tokens)}</span>}
            </i>
            {short && <small>{traceTitle(model, t)}</small>}
          </button>;
        })}
      </div>
      {!short && <div className="ta-spread">
        {start > 0 ? <button onClick={() => select(models[start - 1])}>← {t('上一组')}</button>
          : <span>{t('第 {n} 次', { n: 1 })}</span>}
        {models.length > size && <span>{start + 1}–{end} / {count(models.length)}</span>}
        {end < models.length ? <button onClick={() => select(models[end])}>{t('下一组')} →</button>
          : <span>{t('第 {n} 次', { n: count(end) })}</span>}
      </div>}
      <div className="ta-spread">
        <span>{t('输出')}　<b>{count(current.output_tokens)}</b></span>
        <span>{t('缓存命中')}　<b>{count(current.cached_tokens)}</b></span>
      </div>
    </section>
  </div>;
}
