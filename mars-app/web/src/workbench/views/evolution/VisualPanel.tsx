import { useEffect, useMemo } from 'react'
import { runPath, useQuery } from '../../api'
import type { ViewProps } from '../../types'
import { ArchitectureSchematic } from './ArchitectureSchematic'
import { ConvergenceChart } from './ConvergenceChart'
import type { EvoNode, Graph } from './model'
import type { Visuals } from './visualTypes'
import './visuals.css'

type Props = Pick<ViewProps,'pid'|'rid'|'t'> & { selected: EvoNode; graph: Graph; revision: string }

export function VisualPanel({pid,rid,selected,graph,revision,t}: Props) {
  const cache = useMemo(() => new Map<string,Visuals>(), [pid,rid,revision])
  const cached = cache.get(selected.id)
  const path = runPath(pid,rid) + '/evolution/nodes/' + encodeURIComponent(selected.id) + '/visuals'
  const query = useQuery<Visuals>(cached ? '' : path)
  const data = cached ?? query.data
  useEffect(() => {
    if (query.data?.node_id === selected.id) cache.set(selected.id,query.data)
  }, [cache,selected.id,query.data])
  if (!data?.architecture || !data.curves) return <div className="viz-status" role="status">
    {query.error ? <button onClick={query.refresh}>{t('图表加载失败，重试','Retry loading charts')}</button> :
      query.loading ? t('正在读取模型与训练记录…','Reading model and training history…') : t('暂无图表','No visuals')}
  </div>
  const node = graph.nodes.find(n => n.id === data.focus_candidate_id) ?? selected
  const pair = node.measurements?.find(m => m.stage===data.curves.stage && m.dataset===data.curves.dataset && m.status==='matched')
  const measured = Object.entries(pair?.metrics ?? pair?.pairs[0]?.candidate ?? {})
  const checks = Object.values(node.checks ?? {}).flatMap(check => Object.entries(check))
  const entries = [...measured.slice(0, 1), ...checks, ...measured]
  const stats: [string,number][] = [...new Map(entries)].flatMap(([key,value]) =>
    typeof value === 'number' && Number.isFinite(value) ? [[graph.metric_labels?.[key] ?? key, value] as [string,number]] : [])
  const badge = node.route_id ? node.route_id+' · '+t(`第 ${node.iteration} 代`,`Gen ${node.iteration}`) : node.id
  return <div className="viz-grid" key={selected.id}>
    <ArchitectureSchematic architecture={data.architecture} nodeId={data.node_id} badge={badge} t={t}/>
    <ConvergenceChart series={data.curves.series} stats={stats} t={t}/>
  </div>
}
