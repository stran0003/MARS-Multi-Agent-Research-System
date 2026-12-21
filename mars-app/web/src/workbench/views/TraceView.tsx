import { useEffect, useMemo, useState } from 'react'
import type { Proposal, Translate, ViewProps } from '../types'
import { request, runPath, useQuery } from '../api'
import { Notice, Raw } from '../ui'
import { useWarnings } from '../Warnings'
import { Overview } from './trace/Overview'
import { Activity, Timeline } from './trace/Timeline'
import { PackingDialog } from './trace/PackingDialog'
import {
  collectTrace, filterTrace, findTarget, indexCalls, initialFilters, representative,
  type Trace, type TracePage, type Row,
} from './trace/model'
import './trace.css'

function useTrace(path: string, version: number, setLoading: ViewProps['setTraceLoading']) {
  const [result, setResult] = useState<{ path: string, trace?: Trace, error?: string }>()
  useEffect(() => {
    const controller = new AbortController()
    setLoading?.(true)
    collectTrace(cursor => request<TracePage>(path + '/trace?limit=500&cursor=' + cursor, undefined, controller.signal))
      .then(trace => { if (!controller.signal.aborted) setResult({path, trace}) })
      .catch((error: Error) => { if (!controller.signal.aborted) setResult({path, error: error.message}) })
      .finally(() => { if (!controller.signal.aborted) setLoading?.(false) })
    return () => { controller.abort(); setLoading?.(false) }
  }, [path, version, setLoading])
  return result?.path === path ? result : undefined
}

export default function TraceView({pid, rid, t, version, refresh, target, setTraceLoading}: ViewProps) {
  const path = runPath(pid, rid)
  const data = useTrace(path, version, setTraceLoading)
  useWarnings(data?.trace?.warnings)
  const plans = useQuery<{ proposals: Proposal[] }>(path + '/proposals', version)
  return <div className="tr-view">
    {!data?.trace ? <>
      <div className="view-head"><h1>{t('调用轨迹', 'Call trace')}</h1></div>
      <Notice error={data?.error} retry={refresh} t={t}/>
    </> : <TraceData key={JSON.stringify([path, target])} path={path} trace={data.trace}
      proposals={plans.data?.proposals} planError={plans.error} target={target} t={t}/>}
  </div>
}

interface DataProps {
  path: string
  trace: Trace
  proposals?: Proposal[]
  planError: string
  target?: string
  t: Translate
}

function TraceData({path, trace, proposals, planError, target, t}: DataProps) {
  const rows = useMemo(() => indexCalls(trace, proposals), [trace, proposals])
  const callNumbers = useMemo(() => new Map(rows.map(row => [row.call.call_id, row.number])), [rows])
  const [filters, setFilters] = useState(initialFilters)
  const [active, setActive] = useState('')
  const [focus, setFocus] = useState<string>()
  const [dialog, setDialog] = useState(false)
  const [tab, setTab] = useState(0)
  const {visible, orphans, included, failuresCount} = filterTrace(rows, trace.tools, filters)
  const deepLink = target && findTarget(visible, target)
  const selected = visible.find(row => row.call.call_id === active) || deepLink || representative(visible)
  const proposalIds = [...new Set(rows.map(row => row.proposal).filter(Boolean))].sort()
  const models = [...new Set(rows.map(row => row.call.model).filter(Boolean))].sort()
  const noResults = !visible.length && !included.size
  const select = (row: Row) => {
    setActive(row.call.call_id)
    setFocus(undefined)
  }
  const open = (row: Row) => {
    select(row)
    setDialog(true)
  }
  const jump = (id: string) => {
    if (!visible.some(row => row.call.call_id === id)) setFilters(initialFilters)
    setDialog(false)
    setTab(0)
    setActive(id)
    setFocus(id)
  }
  const links = {callNumbers, jump, t}
  return <>
    <div className="view-head">
      <h1>{t('调用轨迹', 'Call trace')}</h1>
      <div className="tr-filters">
        <select aria-label={t('筛选提案', 'Filter by proposal')} value={filters.proposal}
          onChange={e => setFilters({...filters, proposal: e.target.value})}>
          <option value="">{t('全部提案', 'All proposals')}</option>
          {proposalIds.map(id => <option key={id}>{id}</option>)}
        </select>
        <select aria-label={t('筛选模型', 'Filter by model')} value={filters.model}
          onChange={e => setFilters({...filters, model: e.target.value})}>
          <option value="">{t('全部模型', 'All models')}</option>
          {models.map(model => <option key={model}>{model}</option>)}
        </select>
        <label><input type="checkbox" checked={filters.failures}
          onChange={e => setFilters({...filters, failures: e.target.checked})}/>{t('仅失败', 'Failures only')}</label>
      </div>
    </div>
    {planError && <p role="status">{t('部分提案关联暂不可用', 'Some proposal links are unavailable')}</p>}
    {!!trace.warnings.length && <Raw t={t} title={t('部分记录不完整', 'Incomplete trace records')} value={trace.warnings}/>}
    {target && !active && !deepLink && proposals && filters === initialFilters &&
      <p className="muted">{t('未找到对应调用，当前显示全部记录。', 'No matching call. Showing all records.')}</p>}
    {noResults ? <div className="panel empty">
      {rows.length || trace.tools.size ? <>
        {t('没有匹配的调用', 'No matching calls')}
        <button type="button" className="btn" onClick={() => setFilters(initialFilters)}>{t('清除筛选', 'Clear filters')}</button>
      </> : t('尚无调用记录', 'No calls recorded yet')}
    </div> : <>
      <Overview rows={visible} toolCount={included.size} failures={failuresCount}
        selected={selected} select={select} open={open} t={t}/>
      <div className="tr-tabs">
        <h2>{t('调用时间轴', 'Call timeline')}</h2>
        <div className="segmented">
          {[t('调用', 'Calls'), t('活动流', 'Activity'), t('原始日志', 'Raw logs')].map((name, i) =>
            <button type="button" key={i} className={tab === i ? 'active' : ''} aria-pressed={tab === i}
              onClick={() => setTab(i)}>{name}</button>)}
        </div>
      </div>
      {tab === 0
        ? <Timeline rows={visible} orphans={orphans} included={included} selected={selected} select={select}
            open={open} focus={focus || (!active && deepLink ? deepLink.call.call_id : undefined)} {...links}/>
        : <Activity rows={visible} included={included} raw={tab === 2} {...links}/>}
      {dialog && selected && <PackingDialog path={path} row={selected} rows={visible}
        close={() => setDialog(false)} select={select} {...links}/>}
    </>}
  </>
}

