import { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { Translate } from '../../types'
import { card, layout, relatives } from './layout'
import { compare, numberLabel, stageLabel, verdict, type Graph, type EvoNode, type Scope } from './model'

interface Props {
  graph: Graph
  selected: EvoNode
  onSelect: (node: EvoNode) => void
  scope: Scope
  direction: string
  t: Translate
}

function status(node: EvoNode, t: Translate) {
  if (node.precheck === false) return [t('预检退回', 'Returned'), 'bad']
  switch (node.status) {
    case 'promote':
    case 'accepted': return [t('晋级', 'Promoted'), 'good']
    case 'duplicate': return [t('重复', 'Duplicate'), '']
    case 'reject':
    case 'failed': return [t('未通过', 'Failed'), 'bad']
    case 'stop': return [t('停止', 'Stopped'), '']
    default: return node.precheck ? [t('预检通过', 'Checked'), 'good'] : ['', '']
  }
}

export function Lineage({ graph, selected, onSelect, scope, direction, t }: Props) {
  const { stage, dataset, metric } = scope
  const { width, height, parents, children, points, paths } = useMemo(() => layout(graph), [graph])
  const ancestors = relatives(selected.id, parents)
  const descendants = relatives(selected.id, children)
  const pane = useRef<HTMLDivElement>(null)
  const [available, setAvailable] = useState(0)
  const [zoom, setZoom] = useState<number>()
  const marker = useId()
  const scale = zoom ?? (available ? Math.min(1, Math.max(.67, (available - 26) / width)) : 1)

  useEffect(() => {
    const el = pane.current!
    const observer = new ResizeObserver(() => setAvailable(el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const point = points.get(selected.id)!
  useEffect(() => {
    const el = pane.current!
    el.scrollLeft = (point.x + card.width / 2) * scale + 12 - el.clientWidth / 2
    el.scrollTop = (point.y + card.height / 2) * scale + 12 - el.clientHeight / 2
  }, [scale, available, point.x, point.y])

  const result = (n: EvoNode) => compare(n.measurements?.find(m =>
    m.stage === stage && m.dataset === dataset), metric)
  const baselines = graph.nodes.filter(n => n.kind === 'baseline')
  const external = graph.nodes.filter(n => n.kind === 'external')
  const comparison = selected.kind === 'baseline'
    ? graph.nodes.find(n => parents.get(n.id)?.includes(selected.id) && result(n)) : selected
  const selectedResult = comparison && result(comparison)

  return <section className="evo-map" aria-label={t('候选谱系', 'Candidate lineage')}>
    <div className="evo-tools">
      <span>{[stageLabel(stage, t), dataset, metric].filter(Boolean).join('  ·  ')}</span>
      <div>
        <button aria-label={t('缩小', 'Zoom out')} disabled={scale <= .5}
          onClick={() => setZoom(Math.max(.5, scale - .15))}>−</button>
        <button title={t('适应宽度', 'Fit to width')} onClick={() => setZoom(undefined)}>{Math.round(scale * 100)}%</button>
        <button aria-label={t('放大', 'Zoom in')} disabled={scale >= 1.5}
          onClick={() => setZoom(Math.min(1.5, scale + .15))}>+</button>
      </div>
    </div>
    <div className="evo-viewport" ref={pane}>
      <div className="evo-stage" style={{ width: width * scale, height: height * scale }}>
        <div className="evo-zoom" style={{ width, height, transform: `scale(${scale})` }}>
          <svg width={width} height={height} aria-hidden="true">
            <defs>
              {['blue', 'muted'].map(color => <marker key={color} id={marker + color} markerWidth="7" markerHeight="8"
                refX="5" refY="4" orient="auto" markerUnits="userSpaceOnUse">
                <path d="M0 0L7 4L0 8Z" fill={`var(--${color})`} />
              </marker>)}
            </defs>
            {paths.map(({ source, target, d, repair }) => {
              const past = ancestors.has(source) && ancestors.has(target)
              const future = descendants.has(source) && descendants.has(target)
              const tone = past || future ? 'blue' : 'muted'
              return <g key={source + '/' + target} opacity={past || future ? 1 : .33}>
                <path d={d} fill="none" stroke={`var(--${tone})`} strokeDasharray={future ? '5 4' : undefined}
                  strokeWidth="1.6" markerEnd={`url(#${marker}${tone})`} />
                {repair && target === selected.id && <text textAnchor="middle" x={repair.x} y={repair.y}
                  fill="var(--amber)" fontSize={12}>
                  {t(`修复 ${repair.count} 次`, `${repair.count} repair${repair.count === 1 ? '' : 's'}`)}
                </text>}
              </g>
            })}
          </svg>
          {Array.from(points.values(), ({ node, x, y }) => {
            const active = selected.id === node.id
            const linked = ancestors.has(node.id) || descendants.has(node.id)
            const [label, tone] = status(node, t)
            const measurement = result(node)
            const baseline = node.kind === 'baseline'
            const showBaseline = baseline && (baselines.length === 1 || active || parents.get(selected.id)?.includes(node.id))
            const value = showBaseline ? selectedResult?.baseline : measurement?.candidate
            const references = baseline ? baselines : external
            const reference = baseline ? t('基线', 'Baseline') : t('外部父代', 'External parent')
            const title = node.kind === 'candidate'
              ? `${node.route_id} · ${t('第 ' + node.iteration + ' 代', 'Gen ' + node.iteration)}`
              : references.length > 1 ? `${reference} ${references.indexOf(node) + 1}` : reference
            return <button key={node.id} className={'evo-node' + (linked ? ' linked' : '')}
              style={{ left: x, top: y, width: card.width, height: card.height }} title={title}
              aria-pressed={active} onClick={() => onSelect(node)}>
              <span><strong>{title}</strong>{label && <small className={tone}>{label}</small>}</span>
              <span>
                {value !== undefined ? <b>{numberLabel(value)}</b>
                  : <small>{node.kind === 'candidate' ? t('未配对', 'Unpaired') : t('参考版本', 'Reference')}</small>}
                {measurement && <small className={verdict(measurement.delta, direction, t).tone}>
                  {numberLabel(measurement.delta, true)}
                </small>}
              </span>
            </button>
          })}
        </div>
      </div>
    </div>
    <div className="evo-legend">
      <span>{t('祖先', 'Ancestors')}</span><span>{t('子代', 'Descendants')}</span>
      {selectedResult && <span>{t('数值为中位数，变化相对基线', 'Medians and change vs. baseline')}</span>}
    </div>
  </section>
}
