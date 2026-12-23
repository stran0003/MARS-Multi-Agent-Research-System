import { useRef, useState } from 'react'
import type { Translate } from '../../types'
import { Glyph } from './Glyph'
import type { Architecture, Stage } from './visualTypes'
import { VisualCard } from './VisualCard'

const palette = ['#2563eb','#0d9488','#4f46e5','#9333ea','#ea870e','#0891b2','#db5375','#547a24','#506aa7']
const pct = (v: number) => v > 0 && v < .001 ? '<0.1%' : (v * 100).toFixed(1) + '%'
const compact = (v: number) => v >= 1000 ? (v/1000).toFixed(1) + 'k' : String(Math.round(v))
const pitch = 110
const labels = { butterfly: 'Butterfly', dense_matrix: 'Dense', block_matrix: 'Block', fir_taps: 'FIR',
  lut: 'LUT', mixer: 'Mixer', bottleneck: 'Low rank', op: 'Op' }

function Bus({ports, x, output}: {ports: string[]; x: number; output?: boolean}) {
  const sign = output ? 1 : -1
  return <g transform={`translate(${x} 0)`} fontSize="12" fill="#475569">
    {ports.map((label, i) => {
      const y = (i - (ports.length-1)/2) * Math.min(32, 110 / ports.length)
      return <g key={i}>
        <path d={`M0 0H${sign*9}V${y}h${sign*18}`} fill="none" stroke="#64748b" strokeWidth="1.4"/>
        <path transform={`translate(${output ? 28 : -10} ${y})`} d="M0 0l-6 -3v6Z"/>
        <text x={sign*31} y={y+4} textAnchor={output ? 'start' : 'end'}>{label.slice(0,8)}</text>
      </g>
    })}
  </g>
}

function summary(s: Stage) {
  const d = s.details
  if (s.visual_kind === 'fir_taps') return `taps ${d.taps ?? '?'} · d ${d.dilation ?? 1}`
  if (d.groups) return 'groups ' + d.groups
  if (d.in_ch && d.out_ch) return d.in_ch + ' → ' + d.out_ch
  if (d.rank) return 'rank ' + d.rank
  return ''
}

function download(svg: SVGSVGElement, name: string) {
  const xml = new XMLSerializer().serializeToString(svg)
  const url = URL.createObjectURL(new Blob([xml], {type: 'image/svg+xml;charset=utf-8'}))
  const link = document.createElement('a')
  link.href = url
  link.download = name + '-architecture.svg'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

type Props = { architecture: Architecture; nodeId: string; badge: string; t: Translate }
export function ArchitectureSchematic({architecture: a, nodeId, badge, t}: Props) {
  const [compare, setCompare] = useState(false)
  const [inspection, inspect] = useState<Stage>()
  const svg = useRef<SVGSVGElement>(null)
  const b = a.layer_breakdown
  const names = new Map([...a.baseline_stages, ...a.stages].map(s => [s.id,s.name]))
  const ids = [...names.keys()]
  const color = (id: string) => palette[ids.indexOf(id) % palette.length]
  const tracks = compare ? [a.baseline_stages, a.stages] : [a.stages]
  const width = Math.max(700, Math.max(...tracks.map(row => row.length)) * pitch + 164)
  const barTop = tracks.length * 238
  const height = barTop + 138 + Math.floor((ids.length - 1) / 9) * 20
  const max = Math.max(1, b.baseline_total, b.candidate_total)
  const baseline = t('基线','Base'), candidate = t('候选','Run')
  const active = inspection ?? a.stages.find(s => s.hotspot) ?? a.stages[0]
  const diff = b.baseline_total ? (b.candidate_total / b.baseline_total - 1) : undefined
  return <VisualCard title={t('硬件信号流与权重结构图','Signal flow & weights')} t={t} controls={<>
    <span className="viz-badge">{badge}</span>
    <button disabled={!a.baseline_stages.length} aria-pressed={compare}
      onClick={() => {setCompare(!compare); inspect(undefined)}}>{t('对比基线','Compare')}</button>
    <button disabled={!a.stages.length} onClick={() => svg.current && download(svg.current,nodeId)}>{t('导出 SVG','Export SVG')}</button>
  </>}>
    {!a.stages.length ? <p className="viz-empty">{t('未找到可解析的模型结构','No model structure available')}</p> : <>
      <div className="viz-circuit">
        <svg ref={svg} xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${width} ${height}`}
          width={width} height={height} role="img" aria-label={badge}
          fontFamily="Segoe UI, Microsoft YaHei, sans-serif" fill="#162642" fontSize="15">
          <style>{'[data-kind] text {stroke:none; fill:currentColor}'}</style>
          <rect width={width} height={height} fill="white"/>
          {tracks.map((row,track) => {
            const base = row === a.baseline_stages
            const left = (width - row.length * pitch) / 2 + pitch / 2
            return <g key={track} transform={`translate(0 ${track*238+124})`} textAnchor="middle">
              <text x="18" y="-99" textAnchor="start" fill="#54657e" fontWeight="600">
                {base ? baseline : badge} · {a.source_file}
              </text>
              <Bus ports={a.inputs} x={left-38}/>
              <Bus ports={a.outputs} x={width-left+38} output/>
              {row.map((s,i) => {
                const accent = base ? '#8492a6' : s.change_status === 'unchanged' ? '#475569' : '#2563eb'
                const info = summary(s)
                return <g key={s.id} transform={`translate(${left+i*pitch} 0)`} color={accent}
                  tabIndex={0} role="button" aria-label={s.name} cursor="pointer"
                  onFocus={() => inspect(s)} onMouseEnter={() => inspect(s)} onClick={() => inspect(s)}
                  onKeyDown={event => { if (event.key === 'Enter') inspect(s) }}>
                  <rect x="-51" y="-87" width="102" height="194" rx="9"
                    stroke={s.hotspot ? '#f59e0b' : inspection === s ? accent : 'none'} strokeDasharray={s.hotspot ? '5 3' : undefined}
                    fill={s.hotspot ? '#fffaec' : inspection === s ? '#f1f6ff' : 'transparent'}/>
                  <text y="-66" fontSize="16" fill={accent} fontWeight="700">{s.name.slice(0,10)}</text>
                  <text y="-48" fontSize="14">{labels[s.visual_kind] ?? 'Op'}</text>
                  <Glyph stage={s}/>
                  {s.visual_kind === 'fir_taps' && info.length > 15
                    ? <g fontSize="12" fill="#52647c"><text y="60">taps {s.details.taps}</text><text y="76">d {s.details.dilation ?? 1}</text></g>
                    : info && <text y="77" fill="#52647c" fontSize="13">{info.length > 15 ? info.slice(0,13)+'…' : info}</text>}
                  {s.hotspot && <rect x="-43" y="82" width="86" height="21" rx="9" fill="#ffedbd"/>}
                  <text y="97" fontSize="13" fill={s.hotspot ? '#984809' : '#485972'} fontWeight="600">
                    {s.hotspot && t('热点 ','Hot ')}{pct(s.cost_share)}
                  </text>
                  {i < row.length-1 && <path d="M38 0H72M65 -3L72 0L65 3" fill="none" stroke="#44546b" strokeWidth="1.6"/>}
                </g>
              })}
            </g>
          })}
          <g transform={`translate(0 ${barTop})`}>
            <path d={`M18 8H${width-18}`} stroke="#dce3ed"/>
            <text x="18" y="30" fill="#50637a">{t('逐层估算','Layer estimates')} · {b.unit === 'relative' ? t('相对权重','relative weights') : b.unit}</text>
            {diff !== undefined && <text x={width-18} y="30" textAnchor="end" fontWeight="700" fill="#2563eb">
              {diff > 0 ? '+' : ''}{pct(diff)}
            </text>}
            {([[baseline,b.baseline_total,b.baseline_segments],[candidate,b.candidate_total,b.candidate_segments]] as const).map(([label,total,segments], i) => {
              let x = 124
              return <g key={i} transform={`translate(0 ${41+i*31})`}>
                <text x="18" y="16" fontWeight="600">{label}　{total ? compact(total) : '—'}</text>
                {segments.map(seg => {
                  const w = seg.value / max * (width-142)
                  const start = x
                  x += w
                  return <rect key={seg.id} x={start} width={w} height="22" fill={color(seg.id)} stroke="white"
                    onMouseEnter={() => inspect((i ? a.stages : a.baseline_stages).find(s => s.id === seg.id))}>
                    <title>{seg.label} · {pct(seg.share)} · {compact(seg.value)}</title>
                  </rect>
                })}
              </g>
            })}
            {ids.map((id,i) => <g key={id} transform={`translate(${124+(i%9)*(width-142)/Math.min(ids.length,9)} ${110+Math.floor(i/9)*20})`}>
              <rect width="12" height="12" rx="2" fill={color(id)}/><text x="17" y="11" fontSize="13">{names.get(id)?.slice(0,7)}</text>
            </g>)}
          </g>
        </svg>
      </div>
      <div className="viz-detail"><b>{active.name} · {active.class_name}</b>
        {active.baseline_class && <span>{baseline} {active.baseline_class}</span>}
        <span>{active.change_status === 'modified' ? t('改写','Modified') : active.change_status === 'added' ? t('新增','Added') : t('未变','Unchanged')}</span>
        <span>{active.summary}</span><span>{t('算力','Cost')} {pct(active.cost_share)} · {t('参数','Params')} {pct(active.param_share)}</span>
      </div>
    </>}
  </VisualCard>
}
