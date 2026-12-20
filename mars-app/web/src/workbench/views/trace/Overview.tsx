import type { Translate } from '../../types'
import { Icon } from '../../ui'
import { format, peakCall, savings, title, tokenTotals, type Row } from './model'

const roleLabels = new Map<string, [string, string, string]>([
  ['user', ['用户消息', 'User', 'blue']],
  ['system', ['系统指令', 'System', 'green']],
  ['tool', ['工具返回', 'Tool', 'amber']],
  ['assistant', ['助手消息', 'Assistant', 'muted']],
])

export function RoleChart({ row, t }: {row: Row, t: Translate}) {
  const { chars, role_chars } = row.call.context
  if (!chars) return <div className="tr-no-data">{t('未记录消息正文', 'No message text measured')}</div>
  const roles = Object.entries(role_chars).map(([role, value]) => {
    const [zh, en, color] = roleLabels.get(role) ?? ['其他', 'Other', 'muted']
    return { role, name: t(zh, en), color: 'var(--' + color + ')', value, share: value / chars }
  }).sort((a, b) => b.value - a.value)
  return <>
    <div className="tr-role-bar" aria-hidden="true">
      {roles.map(item => <i key={item.role} style={{background: item.color, width: item.share * 100 + '%'}} />)}
    </div>
    <div className="tr-legend">{roles.map(item =>
      <div key={item.role}><i style={{background: item.color}} />{item.name}
        <strong>{format(item.value)}</strong><span>{(item.share * 100).toFixed(1)}%</span>
      </div>)}
    </div>
  </>
}

type Props = {
  rows: Row[]
  toolCount: number
  failures: number
  selected?: Row
  select: (row: Row) => void
  open: (row: Row) => void
  t: Translate
}

export function Overview({rows, toolCount, failures, selected, select, open, t}: Props) {
  const totals = tokenTotals(rows)
  const max = peakCall(rows)?.call.input_tokens
  const mostRepeated = rows.reduce<Row | undefined>((best, row) =>
    !best || savings(row.call.context) > savings(best.call.context) ? row : best, undefined)
  const call = selected?.call
  return <section className="panel tr-overview">
    <div className="tr-kpi">
      <div>{t('累计 Token', 'Total tokens')}<strong>{format(totals.total)}</strong></div>
      <div>{t('输入', 'Input')}<strong>{format(totals.input)}</strong></div>
      <div>{t('输出', 'Output')}<strong>{format(totals.output)}</strong></div>
      <div>{t('缓存命中', 'Cache hits')}<strong>{format(totals.cached)}</strong></div>
      <div>{t('模型调用', 'Model calls')}<b>{format(rows.length)}</b></div>
      <div>{t('工具调用', 'Tool calls')}<b>{format(toolCount)}</b></div>
      <div>{t('失败', 'Failures')}<b className={failures ? 'tr-fail' : ''}>{format(failures)}</b></div>
      <button type="button" disabled={!totals.savings || !mostRepeated}
        title={t('按调用累加可去重字符下界，点击查看重复最多的一次', 'Lower bound across calls. Inspect the largest duplicate.')}
        onClick={() => mostRepeated && open(mostRepeated)}>
        {t('可去重字符', 'Duplicate chars')}<b>{format(totals.savings)} {!!totals.savings && '↗'}</b>
      </button>
    </div>
    {totals.partial && <p className="tr-partial">{t('部分统计 · Token 仅累计有记录的数值', 'Partial totals · Only recorded token counts are included')}</p>}
    {selected && call && <div className="tr-charts">
      <section>
        <div className="tr-caption"><h2>{t('上下文窗口', 'Context window')}</h2>
          <span>#{selected.number} · {title(selected, t)}</span></div>
        <div className="tr-summary">
          <span>{t('正文', 'Body')} <b>{format(call.context.chars)}</b> {t('字符', 'chars')}</span>
          <span>{t('输入', 'Input')} <b>{format(call.input_tokens)}</b> Token</span>
        </div>
        <RoleChart row={selected} t={t} />
        <div className="tr-chart-footer">
          <span>{call.model || '—'}</span>
          <button type="button" onClick={() => open(selected)}>{t('拼接明细', 'Packing details')} <Icon name="arrow" size={15}/></button>
        </div>
      </section>
      <section>
        <div className="tr-caption"><h2>{t('逐次输入 Token', 'Input tokens per call')}</h2>
          <span>{t('峰值', 'Peak')} <b>{format(max)}</b></span></div>
        <div className="tr-bars" role="group" aria-label={t('选择调用', 'Select call')}>
          {rows.map(row => {
            const input = row.call.input_tokens
            const label = '#' + row.number + ' · ' + title(row, t) + ' · ' + format(input) + ' Token'
            return <button key={row.number} aria-pressed={selected === row} aria-label={label} title={label}
              type="button" onClick={() => select(row)} data-failed={row.failed}>
              <i style={{height: (max && input != null ? 100 * input / max : 0) + '%'}}/>
            </button>
          })}
        </div>
        <div className="tr-axis"><span>#{rows[0].number}</span>
          {rows.length > 1 && <span>#{rows[rows.length - 1].number}</span>}</div>
        <div className="tr-chart-footer">
          <span>{t('输出', 'Output')} <b>{format(call.output_tokens)}</b></span>
          <span>{t('缓存命中', 'Cache hits')} <b>{format(call.cached_tokens)}</b></span>
        </div>
      </section>
    </div>}
  </section>
}

