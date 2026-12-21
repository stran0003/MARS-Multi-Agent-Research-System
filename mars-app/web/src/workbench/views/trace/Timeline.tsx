import { useEffect, useRef } from 'react'
import type { Translate } from '../../types'
import { Raw, stateLabel } from '../../ui'
import { failed, format, time, title, type Row, type Tool } from './model'

type ToolsProps = {
  tool: Tool
  callNumbers: Map<string, number>
  jump: (id: string) => void
  t: Translate
}

export function ToolLinks({tool, callNumbers, jump, t}: ToolsProps) {
  const link = (id: string | null, text: string) => {
    const number = id && callNumbers.get(id)
    return number ? <button type="button" onClick={() => jump(id)}>
      {text} #{number} ↗
    </button> : <span>{text} —</span>
  }
  return <div className="tr-tool" data-failed={failed(tool.status)}>
    <b>{tool.name}</b>
    {failed(tool.status) && <span className="tr-fail">{t('失败', 'Failed')}</span>}
    {link(tool.request_call_id, t('发起', 'Request'))}
    <span aria-hidden="true">→</span>
    {link(tool.receipt_call_id, t('接收', 'Receipt'))}
  </div>
}

type Props = Omit<ToolsProps, 'tool'> & {
  rows: Row[]
  orphans: Tool[]
  included: Map<string, Tool>
  selected?: Row
  select: (row: Row) => void
  open: (row: Row) => void
  focus?: string
}

export function Timeline({rows, orphans, included, selected, select, open, focus, ...links}: Props) {
  const { t } = links
  const selectedButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (focus && selected?.call.call_id === focus) selectedButton.current?.scrollIntoView({block: 'nearest'})
  }, [focus, selected?.call.call_id])
  return <div className="panel tr-timeline">
    {rows.map(row => {
      const {call} = row
      const [label, color] = stateLabel(call.status, t)
      return <div key={row.number} className="tr-entry" data-selected={selected === row}>
        <div className="tr-entry-line">
          <button type="button" ref={selected === row ? selectedButton : undefined}
            className="tr-call" onClick={() => select(row)} aria-pressed={selected === row}>
            <span className="tr-num">#{row.number}</span>
            <time>{time(call)}</time>
            <b>{title(row, t)}{row.proposal && <span>{row.proposal}</span>}
              {failed(call.status) && call.error && <small className="tr-fail" title={call.error}>{call.error}</small>}
            </b>
            <span className="tr-name">{call.model || '—'}</span>
            <span className="tr-duration">{call.seconds == null ? '—' : call.seconds.toFixed(1) + ' s'}</span>
            <span className="tr-status" style={{ color: 'var(--' + color + ')' }}>{label || '—'}</span>
          </button>
          <button type="button" className="tr-more" onClick={() => open(row)}>
            {t('详情', 'Details')} ↗
          </button>
        </div>
        {row.tools.filter(tool => included.has(tool.tool_id)).map(tool =>
          <ToolLinks key={tool.tool_id} tool={tool} {...links}/>)}
      </div>
    })}
    {!!orphans.length && <div className="tr-unlinked">
      <b>{t('未关联到模型的工具', 'Tools without linked calls')}</b>
      {orphans.map(tool => <ToolLinks key={tool.tool_id} tool={tool} {...links}/>)}
    </div>}
  </div>
}

export function Activity({rows, included, raw, ...links}: Omit<Props, 'orphans' | 'selected' | 'select' | 'open'> & {raw: boolean}) {
  const {t, jump} = links
  const events = [
    ...rows.map(row => ({line: row.call.event_line, row, tool: null})),
    ...[...included.values()].map(tool => ({line: tool.event_line, row: null, tool})),
  ].sort((a, b) => (a.line ?? Infinity) - (b.line ?? Infinity))
  return <div className="panel tr-activity">
    {raw && <p className="muted">{t('仅显示接口返回的调用与工具记录，已省略消息正文。', 'Call and tool records from the API. Message contents are omitted.')}</p>}
    {events.map(({line, row, tool}) => {
      const name = row ? '#' + row.number + ' · ' + title(row, t) : tool.name
      const key = row ? 'call-' + row.number : 'tool-' + tool.tool_id
      const [label, color] = stateLabel(row?.call.status ?? tool?.status ?? '', t)
      return raw
        ? <Raw key={key} t={t} title={name + ' · ' + (label || '—')} value={row?.call ?? tool}/>
        : <div className="tr-event" key={key}>
            <span>{t('事件 ', 'Event ')}{format(line)}</span>
            {row ? <button type="button" onClick={() => jump(row.call.call_id)}>
              {name} · {time(row.call)} ↗
            </button> : <ToolLinks tool={tool} {...links}/>}
            <span style={{color: 'var(--' + color + ')'}}>{label || '—'}</span>
          </div>
    })}
  </div>
}

