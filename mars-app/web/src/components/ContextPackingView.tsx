import { useEffect, useRef, useState } from 'react';
import { formatNumber as count } from '../format';
import { useT } from '../prefs';
import type { TraceItem, TracePacking } from '../traceAudit';
import { percent, sourceName, stepName, traceTitle, width } from './traceLabels';
import './ContextPackingView.css';

const roles: Record<string, string> = { system: '系统', user: '用户', assistant: '助手', tool: '工具' };
const purposes: Record<string, string> = {
  evidence: '研究材料', prediction: '预测指令', schema: '输出格式', prompt: '任务消息',
  system: '系统指令', tool: '工具返回', action: '调用工具', answer: '助手回复',
};
const precisions: Record<string, string> = { full: '全文', index: '索引', summary: '摘要', card: '卡片' };

type Lookup = Map<number, TraceItem>;
type Select = (item: TraceItem) => void;
type Comparison = NonNullable<TraceItem['overlap']>;

export function PackingTotals({ comparison, sent }: { comparison: Comparison; sent: boolean }) {
  const t = useT();
  const chars = (value: number) => t('{count} 字', { count: count(value) });
  return <div className="ta-savings">
    <div>{t('原始正文')}<strong>{chars(comparison.before_chars)}</strong></div>
    <div>{sent ? t('实际发送') : t('单份引用 · 离线试算')}<strong>{chars(comparison.after_chars)}</strong></div>
    <div>{sent ? t('已减少') : t('预计减少')}<strong>{chars(comparison.saved_chars)}</strong>
      {percent(comparison.saved_chars / comparison.before_chars)}
      {comparison.saved_bytes != null && <> · {count(comparison.saved_bytes)} B</>}
    </div>
  </div>;
}

function Materials({ pack }: { pack: TracePacking }) {
  const t = useT();
  const materials = pack.materials || [];
  if (!materials.length) return null;
  const largest = materials.reduce((n, part) => Math.max(n, part.chars), 1);
  return <details className="ta-materials">
    <summary>{t('消息 1 · 研究材料')} · {count(materials.length)}</summary>
    <div className="ta-material ta-head"><span /><span>{t('来源')}</span><span>{t('形式')}</span>
      <span /><span>{t('正文')}</span><span>{t('含标签')}</span><span>{t('估算 token')}</span>
    </div>
    {materials.map((part, i) => {
      const duplicate = pack.duplicates?.find(d => d.duplicate_material === i + 1);
      return <div className="ta-material" key={i} data-duplicate={!!duplicate}>
        <span>{i + 1}</span>
        <b>{sourceName(part.kind, t)}{duplicate && <small>{t('重复材料')} #{duplicate.source_material}</small>}</b>
        <span>{t(precisions[part.precision] || '其他')}</span>
        <span className="ta-meter"><i style={{ width: width(part.chars / largest) }} /></span>
        <span>{count(part.body_chars)}</span><strong>{count(part.chars)}</strong><span>{count(part.tokens)}</span>
      </div>;
    })}
  </details>;
}

function MessageLayout({ item, pack, byStep, jump }: {
  item: TraceItem; pack: TracePacking; byStep: Lookup; jump: Select;
}) {
  const t = useT();
  const comparison = pack.reference || item.overlap;
  const [single, setSingle] = useState(!!pack.reference);
  const adjustment = comparison ? (Number(!!pack.reference) - Number(single)) * comparison.saved_chars : 0;
  const total = pack.chars + adjustment;
  const messages = pack.messages.map((message, i) => ({
    ...message, chars: message.chars + (i + 1 === comparison?.duplicate_message ? adjustment : 0),
  }));
  const groups = Object.keys(roles).map(role => ({
    role, chars: messages.reduce((n, m) => n + (m.role === role ? m.chars : 0), 0),
  })).filter(part => part.chars > 0);

  return <div className="ta-pack-body">
    {comparison ? <PackingTotals comparison={comparison} sent={!!pack.reference} /> :
      <div className="ta-spread"><h3>{t('消息正文')}</h3>
        <strong>{t('{count} 字', { count: count(total) })}{pack.bytes != null && <> · {count(pack.bytes)} B</>}</strong>
      </div>}
    {!!groups.length && <section aria-label={t('角色占比')}>
      <div className="ta-segments">{groups.map(({ role, chars }) =>
        <i key={role} data-role={role} style={{ width: width(chars / total) }} />)}</div>
      <div className="ta-roles">{groups.map(({ role, chars }) =>
        <span key={role}><i data-role={role} />{t(roles[role])} {percent(chars / total)}</span>)}</div>
    </section>}
    <section>
      <div className="ta-spread"><h3>{t('消息顺序')}</h3>
        {comparison && <div className="ta-switch">
          <button aria-pressed={!single} onClick={() => setSingle(false)}>{t('原始请求')}</button>
          <button aria-pressed={single} onClick={() => setSingle(true)}>{t('单份引用')}</button>
        </div>}
      </div>
      <div className="ta-message ta-head"><span /><span>{t('内容')}</span><span>{t('角色')}</span>
        <span /><span>{t('字符')}</span><span>{t('占比')}</span>
      </div>
      {messages.map((m, i) => {
        const n = i + 1;
        const changed = comparison?.duplicate_message === n;
        const duplicates = pack.duplicates?.filter(d => d.duplicate_message === n) || [];
        const turns = pack.tool_links?.filter(link => (link.response === n || link.declaration === n)
          && byStep.has(link.event_index)) || [];
        return <div className="ta-message" key={n} data-purpose={m.purpose}
          data-duplicate={changed ? !single : !!duplicates.length}>
          <span>{n}</span>
          <b>{t(purposes[m.purpose] || '任务消息')}
            {changed && comparison ? <small>
              {single ? t('引用') : t('重复')} {comparison.proposal} · {t('{count} 字', {
                count: count(comparison.duplicate_chars - (single ? comparison.saved_chars : 0)),
              })} · {t('消息 {number}', { number: comparison.source_message })}
            </small> : duplicates.map((d, j) => <small key={j}>
              {t('重复')} · {sourceName(d.kind, t)} · {t('消息 {number}', { number: d.source_message })}
              {' · '}{t('{count} 字', { count: count(d.duplicate_chars) })} · {count(d.duplicate_bytes)} B
            </small>)}
            {turns.map(link => {
              const tool = byStep.get(link.event_index)!;
              if (link.declaration === n) return <span className="ta-tool" key={link.event_index}>{tool.tool}</span>;
              const failed = tool.status === 'failed';
              return <button className="ta-link" key={link.event_index} data-failed={failed} onClick={() => jump(tool)}>
                {link.first ? t('首次使用') : t('沿用')} · {failed && t('失败') + ' · '}{stepName(tool, t)} ↗
              </button>;
            })}
            {!!m.tools && !turns.length && <span className="ta-tool">× {count(m.tools)}</span>}
          </b>
          <span>{t(roles[m.role])}</span>
          <span className="ta-meter"><i data-role={m.role} style={{ width: width(m.chars / total) }} /></span>
          <strong>{count(m.chars)}</strong><span>{percent(m.chars / total)}</span>
        </div>;
      })}
    </section>
    <Materials pack={pack} />
  </div>;
}

export function ContextPackingView({ item, models, byStep, select, onClose }: {
  item: TraceItem; models: TraceItem[]; byStep: Lookup; select: Select; onClose: () => void;
}) {
  const t = useT();
  const ref = useRef<HTMLDialogElement>(null);
  const index = models.indexOf(item);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  useEffect(() => { if (ref.current) ref.current.scrollTop = 0; }, [item.id, item.event_index]);
  const close = () => { ref.current?.close(); onClose(); };
  return <dialog className="ta-pack" ref={ref} onCancel={close} aria-label={t('拼接明细')}
    onClick={e => { if (e.target === ref.current) close(); }}>
    <header className="ta-spread">
      <h3>{stepName(item, t)} · {item.proposal && item.proposal + ' '}{traceTitle(item, t)}</h3>
      <div>
        <button aria-label={t('上一次调用')} disabled={index <= 0} onClick={() => select(models[index - 1])}>←</button>
        <button aria-label={t('下一次调用')} disabled={index + 1 >= models.length} onClick={() => select(models[index + 1])}>→</button>
        <button aria-label={t('关闭')} onClick={close}>×</button>
      </div>
    </header>
    {item.packing && <MessageLayout key={item.event_index ?? item.id} item={item} pack={item.packing}
      byStep={byStep} jump={target => { close(); select(target); }} />}
  </dialog>;
}
