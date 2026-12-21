import { useEffect, useRef } from 'react'
import { useQuery } from '../../api'
import { CopyButton, Icon, Raw } from '../../ui'
import type { Translate } from '../../types'
import { format, savings, time, title, type CallDetail, type Row } from './model'
import { RoleChart } from './Overview'
import { ToolLinks } from './Timeline'

interface Props {
  path: string
  row: Row
  rows: Row[]
  close: () => void
  select: (row: Row) => void
  jump: (id: string) => void
  callNumbers: Map<string, number>
  t: Translate
}

const materials = new Map<string, [string, string]>([
  ['current_evidence', ['本轮证据', 'Current evidence']],
  ['evidence', ['研究证据', 'Evidence']],
  ['project_material', ['项目资料', 'Project material']],
  ['contract', ['任务约束', 'Contract']],
  ['frontier', ['候选前沿', 'Frontier']],
  ['memory', ['经验', 'Memory']],
  ['literature', ['文献', 'Literature']],
])

function CallContent({detail, t}: {detail: CallDetail, t: Translate}) {
  const {prompt, output, reasoning} = detail
  return <div className="tr-content">
    <div className="tr-output-head">
      <h3>{t('模型输出', 'Model output')}</h3>
      {output && <CopyButton text={output} t={t} label={t('复制输出', 'Copy output')}/>}
    </div>
    {output ? <pre>{output}</pre> : <p className="muted">{t('未记录模型输出', 'No output recorded')}</p>}
    {reasoning && <details>
      <summary>{t('思考过程', 'Reasoning')}</summary>
      <pre>{reasoning}</pre>
    </details>}
    <h3>{t('发送给模型的输入', 'Prompt')}</h3>
    {!prompt.length ? <p className="muted">{t('未记录输入', 'No prompt recorded')}</p>
      : typeof prompt === 'string' ? <pre>{prompt}</pre>
      : prompt.map((message, i) => <details key={i}>
          <summary>{message.role} · #{i + 1}</summary>
          <pre>{message.content}</pre>
        </details>)}
    {detail.truncated && <p className="muted">{t('超长内容仅显示前 200,000 字符。完整内容见原始记录。',
      'Long blocks show the first 200,000 characters. See the raw record for the full text.')}</p>}
  </div>
}

export function PackingDialog({path, row, rows, close, select, jump, callNumbers, t}: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const index = rows.indexOf(row)
  const {call} = row
  const {data: detail, loading, error, refresh} = useQuery<CallDetail>(
    path + '/trace/calls/' + encodeURIComponent(call.call_id))
  const failure = detail?.error ?? call.error
  const context = call.context
  const saved = savings(context)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  useEffect(() => { if (ref.current) ref.current.scrollTop = 0 }, [call.call_id])
  return <dialog ref={ref} className="tr-dialog" onCancel={close} aria-labelledby="tr-packing"
    onClick={e => { if (e.target === ref.current) close() }}>
    <header>
      <h2 id="tr-packing">{t('调用详情', 'Call details')} · #{row.number} {title(row, t)}</h2>
      <button type="button" className="icon-btn" disabled={index < 1} onClick={() => select(rows[index - 1])}
        aria-label={t('上一次调用', 'Previous call')}>←</button>
      <button type="button" className="icon-btn" disabled={index + 1 === rows.length} onClick={() => select(rows[index + 1])}
        aria-label={t('下一次调用', 'Next call')}>→</button>
      <button type="button" className="icon-btn" onClick={close} aria-label={t('关闭', 'Close')}><Icon name="close"/></button>
    </header>
    <section key={call.call_id}>
      {failure && <div className="tr-error" role="alert">
        <b>{t('失败原因', 'Error')}</b>
        <pre>{failure}</pre>
      </div>}
      {loading && <p role="status">{t('正在读取调用详情…', 'Loading call details…')}</p>}
      {error && <p role="status">{t('详情读取失败，当前仅显示列表摘要。', 'Could not load details. Showing the summary.')}
        {' '}<button className="btn" type="button" onClick={refresh}>{t('重试', 'Retry')}</button>
      </p>}
      {detail && <CallContent detail={detail} t={t}/>}
      <h3>{t('拼接明细', 'Packing details')}</h3>
      <div className="tr-caption">
        <b>{call.model || '—'} · {time(call)}</b>
        <span>{t('输入', 'Input')} {format(call.input_tokens)} · {t('输出', 'Output')} {format(call.output_tokens)} Token</span>
      </div>
      <div className="tr-totals">
        <div>{t('正文字符', 'Body chars')}<b>{format(context.chars)}</b></div>
        <div>{t('去重后试算', 'After deduplication')}<b>{format(context.chars - saved)}</b></div>
        <div>{t('可去重字符', 'Duplicate chars')}<b>{format(saved)}</b></div>
      </div>
      <RoleChart row={row} t={t}/>
      {saved > 0 && <>
        <h3>{t('重复拼接', 'Repeated content')}</h3>
        {context.duplicate_messages.map(item =>
          <div className="tr-dup" key={item.repeat}>
            <b>{t('消息', 'Message')} #{item.first + 1} → #{item.repeat + 1}</b>
            <span>{format(item.chars)} {t('字符', 'chars')}</span>
          </div>)}
        {context.duplicate_materials.map((item, i) => {
          const name = materials.get(item.kind)
          return <div className="tr-dup" key={i}>
            <b>{name ? t(...name) : t('上下文材料', 'Context material')}</b>
            <span>{format(item.chars)} {t('字符', 'chars')} × {item.copies} {t('份', 'copies')}</span>
          </div>
        })}
        <p className="muted">{t('重复范围可能重叠。试算取重复消息总量与单项材料重复量的较大值，实际请求未改动。',
          'Repeated spans may overlap. Savings use the larger of duplicate messages and the largest repeated material. Requests are unchanged.')}</p>
      </>}
      {!!row.tools.length && <>
        <h3>{t('工具调用', 'Tools')}</h3>
        {row.tools.map(tool => <ToolLinks key={tool.tool_id} tool={tool} t={t} callNumbers={callNumbers} jump={jump}/>)}
      </>}
      <Raw value={detail?.raw ?? call} t={t}/>
    </section>
  </dialog>
}

