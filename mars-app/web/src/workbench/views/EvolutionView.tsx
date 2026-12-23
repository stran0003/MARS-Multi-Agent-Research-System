import { useMemo, useState } from 'react'
import { runPath, useQuery } from '../api'
import { completionReason, isRunning } from '../studyStatus'
import type { ViewProps } from '../types'
import { Notice } from '../ui'
import { Changes } from './evolution/Changes'
import { layout } from './evolution/layout'
import { Lineage } from './evolution/Lineage'
import { Measurements } from './evolution/Measurements'
import { initialNode, scopeFor, type Graph, type Scope } from './evolution/model'
import { VisualPanel } from './evolution/VisualPanel'
import './evolution.css'

function Explorer({ graph, pid, rid, revision, run, t, navigate, target }: Pick<ViewProps, 'pid' | 'rid' | 'run' | 't' | 'navigate' | 'target'> & { graph: Graph; revision: string }) {
  const [id, setId] = useState<string>()
  const [preference, setPreference] = useState<Partial<Scope>>({})
  const tree = useMemo(() => layout(graph), [graph])
  const selected = tree.points.get(id ?? target ?? '')?.node ?? initialNode(graph.nodes, target)
  const proposal = selected.kind === 'proposal'
  const children = proposal ? tree.groups.get(selected.route_id!)!.map(n => n.id) : tree.children.get(selected.id) ?? []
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
    <Lineage graph={graph} tree={tree} selected={selected} scope={selection} direction={direction}
      onSelect={node => choose(node.id)} t={t} />
    {(selected.kind === 'candidate' || proposal) &&
      <VisualPanel key={revision} pid={pid} rid={rid} selected={selected} graph={graph} revision={revision} t={t} />}
    {selected.kind === 'candidate' ? <div className="evo-columns">
      <Changes key={selected.id} node={selected} navigate={navigate} t={t} />
      <Measurements metricLabels={graph.metric_labels} selection={selection} direction={direction} onSelect={setPreference} t={t} />
    </div> : <div className="evo-reference">
      {proposal ? <>
        <h2>{t('提案', 'Proposal')} {selected.origin?.proposal_id || selected.route_id} · {selected.title}</h2>
        <p>{selected.route_id} · {children.length} {t('次迭代', 'iterations')}</p>
        <button className="btn" onClick={() => navigate('proposals', selected.origin
          ? `${selected.origin.round_id}:${selected.origin.proposal_id}` : undefined)}>{t('查看提案', 'View proposals')}</button>
      </> : <>
        <h2>{selected.kind === 'baseline' ? t('基线版本', 'Baseline') : t('外部父代', 'External parent')}</h2>
        <p className="muted">{t('选择子代查看代码变更和配对实测。', 'Select a child to see changes and paired results.')}</p>
      </>}
      {children.map(childId => {
        const child = tree.points.get(childId)?.node
        return child && <button className="btn" key={childId} onClick={() => choose(child.id)}>
          {child.route_id} · {t(`第 ${child.iteration} 代`, `Gen ${child.iteration}`)} →
        </button>
      })}
    </div>}
  </div>
}

function EmptyEvolution({run, t, navigate, startStudy, readOnly}: ViewProps) {
  const end = run && completionReason(run, t)
  const pending = run && (isRunning(run) || ['awaiting_approval', 'waiting_approval'].includes(run.state))
  return <section className="panel wb-stack wb-welcome">
    <h2>{t('暂无完成评测的候选版本', 'No evaluated candidates yet')}</h2>
    {end ? <>
      <p>{end}{t('。研究结束时，尚无候选版本完成编码和评测，因此没有进化节点。',
        '. No candidate completed both coding and evaluation before the study ended, so there are no evolution nodes.')}</p>
      <p className="muted">{t('检查提案和调用轨迹，确认编码或评测在哪一步停止。新建研究时，可增加每轮编码时间（codingagent_minutes）或进化轮数上限。',
        'Check proposals and the call trace to see where coding or evaluation stopped. In a new study, increase codingagent_minutes or the iteration limit.')}</p>
    </> : pending ? <p>{t('提案通过确认并完成首个候选版本的评测后，这里会显示 Step 2 的进化节点。',
      'Step 2 nodes will appear after proposal approval and the first candidate evaluation.')}</p>
      : <p>{t('可查看提案和调用轨迹，了解候选版本的编码与评测进度。', 'Check proposals and the call trace for coding and evaluation progress.')}</p>}
    <div className="wb-row">
      <button className="btn" onClick={() => navigate('proposals')}>{t('查看提案', 'View proposals')}</button>
      <button className="btn" onClick={() => navigate('trace')}>{t('查看调用轨迹', 'View call trace')}</button>
      {end && !readOnly && <button className="primary" onClick={startStudy}>+ {t('新建研究', 'New research')}</button>}
    </div>
  </section>
}

export default function EvolutionView(props: ViewProps) {
  const { pid, rid, run, t, version, navigate, target } = props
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
        graph={query.data} pid={pid} rid={rid} revision={query.revision} run={run} t={t} navigate={navigate} target={target} />
      : <EmptyEvolution {...props} />}
  </>
}
