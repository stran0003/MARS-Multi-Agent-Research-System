import { useState } from 'react'
import { runPath, useQuery } from '../api'
import type { ViewProps } from '../types'
import { Notice } from '../ui'
import { Changes } from './evolution/Changes'
import { Lineage } from './evolution/Lineage'
import { Measurements } from './evolution/Measurements'
import { initialNode, scopeFor, type Graph, type Scope } from './evolution/model'
import './evolution.css'

function Explorer({ graph, run, t, navigate, target }: Pick<ViewProps, 'run' | 't' | 'navigate' | 'target'> & { graph: Graph }) {
  const [id, setId] = useState<string>()
  const [preference, setPreference] = useState<Partial<Scope>>({})
  const selected = graph.nodes.find(n => n.id === id) ?? initialNode(graph.nodes, target)
  const children = selected.kind === 'candidate' ? [] : graph.edges.filter(e => e.source === selected.id).map(e => e.target)
  const focus = selected.kind === 'candidate' ? selected : initialNode(graph.nodes.filter(n => children.includes(n.id))) ?? selected
  const selection = scopeFor(focus, run?.metric ?? '', preference)
  const direction = selection.metric === run?.metric ? run.direction : ''
  const choose = (next: string) => {
    const { stage, dataset, metric } = selection
    const nextNode = graph.nodes.find(n => n.id === next)
    const sameStage = nextNode?.kind !== 'candidate' || nextNode.measurements?.some(m => m.stage === stage)
    setPreference({ stage: sameStage ? stage : undefined, dataset, metric })
    setId(next)
  }
  return <div className="panel evo">
    <Lineage graph={graph} selected={selected} scope={selection} direction={direction}
      onSelect={node => choose(node.id)} t={t} />
    {selected.kind === 'candidate' ? <div className="evo-columns">
      <Changes key={selected.id} node={selected} navigate={navigate} t={t} />
      <Measurements selection={selection} direction={direction} onSelect={setPreference} t={t} />
    </div> : <div className="evo-reference">
      <h2>{selected.kind === 'baseline' ? t('基线版本', 'Baseline') : t('外部父代', 'External parent')}</h2>
      <p className="muted">{t('选择子代查看代码变更和配对实测。', 'Select a child to see changes and paired results.')}</p>
      {children.map(childId => {
        const child = graph.nodes.find(n => n.id === childId)
        return child && <button className="btn" key={childId} onClick={() => choose(child.id)}>
          {child.route_id} · {t(`第 ${child.iteration} 代`, `Gen ${child.iteration}`)} →
        </button>
      })}
    </div>}
  </div>
}

export default function EvolutionView({ pid, rid, run, t, version, navigate, target }: ViewProps) {
  const query = useQuery<Graph>(rid ? runPath(pid, rid) + '/evolution' : '', version)
  const candidates = query.data?.nodes.filter(n => n.kind === 'candidate') ?? []
  const routes = new Set(candidates.map(n => n.route_id)).size
  return <>
    <div className="view-head">
      <h1>{t('进化树', 'Evolution')}</h1>
      {candidates.length > 0 && <span className="muted">
        {t(`${routes} 条路线 · ${candidates.length} 个候选`,
          `${routes} route${routes === 1 ? '' : 's'} · ${candidates.length} candidate${candidates.length === 1 ? '' : 's'}`)}
      </span>}
    </div>
    {query.error || query.loading ? <Notice t={t} error={query.error} retry={query.refresh} />
      : query.data?.nodes.length ? <Explorer key={JSON.stringify([pid, rid, target])}
        graph={query.data} run={run} t={t} navigate={navigate} target={target} />
      : <div className="panel empty">{t('暂无候选版本', 'No candidate versions yet')}</div>}
  </>
}
