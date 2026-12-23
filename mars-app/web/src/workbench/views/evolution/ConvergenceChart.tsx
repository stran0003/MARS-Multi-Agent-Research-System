import { useId, useState } from 'react'
import type { Translate } from '../../types'
import { VisualCard } from './VisualCard'
import type { Point, Series } from './visualTypes'

type Props = { series: Series[]; stats: [string, number][]; t: Translate }
const fmt = (v: number) => v.toFixed(2)
const blue = '#2563eb'

function Plot({series, log, t}: {series: Series; log: boolean; t: Translate}) {
  const gradient = useId()
  const [hover, setHover] = useState<number>()
  const {runs, baseline} = series
  const lines = runs.map((r,i) => ({ ...r, color: r.active || runs.length === 1 ? blue :
    `hsl(217 85% ${78 - 32*i/runs.length}%)` }))
  const all = [...baseline,...runs.flatMap(r => r.points)]
  const epochs = [...new Set(all.map(p => p[0]))].sort((a,b) => a-b)
  if (!epochs.length) return <p className="viz-empty">{t('暂无数据','No points')}</p>
  const scale = log ? Math.log10 : (v:number) => v
  const [low,high] = all.reduce(([lo,hi],[,v]) => [Math.min(lo,scale(v)),Math.max(hi,scale(v))],[Infinity,-Infinity])
  const span = high-low || 1
  const start = epochs[0], end = epochs[epochs.length-1]
  const x = (v:number) => start === end ? 245 : 68 + 352 * (v-start)/(end-start)
  const y = (v:number) => 234 - 204 * (scale(v)-low)/span
  const path = (points: Point[]) => points.map(([e,v],i) => (i ? 'L' : 'M')+x(e)+' '+y(v)).join(' ')
  const ticks = [...new Set(Array.from({length:6},(_,i) => epochs[Math.round(i*(epochs.length-1)/5)]))]
  const at = (points: Point[]) => points.find(p => p[0] === hover)?.[1]
  const base = at(baseline)
  const active = lines.find(l => l.active) ?? lines[lines.length-1]
  const curve = active?.points
  const baselineLabel = t('基线','Baseline')
  return <>
    <div className="viz-plot">
      <svg viewBox="0 0 440 288" role="img" aria-label={series.label} fill="#5a6c84" fontSize="12"
        onMouseLeave={() => setHover(undefined)} onMouseMove={event => {
          const box = event.currentTarget.getBoundingClientRect()
          const cursor = (event.clientX-box.left)*440/box.width
          setHover(epochs.reduce((a,b) => Math.abs(x(a)-cursor)<Math.abs(x(b)-cursor) ? a : b))
        }}>
        <defs><linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor={blue} stopOpacity=".22"/><stop offset="1" stopColor={blue} stopOpacity=".015"/>
        </linearGradient></defs>
        <text x="68" y="15">{series.label}{log && ' · log₁₀'}</text>
        {Array.from({length:6},(_,i) => {
          const value = low+span*i/5
          const pos = 234-204*i/5
          return <g key={i}>
            <path d={`M68 ${pos}H420`} stroke="#d4deeb" strokeDasharray="4 4"/>
            <text x="58" y={pos+4} textAnchor="end">{fmt(log ? 10**value : value)}</text>
          </g>
        })}
        <path d="M68 25V241H420" fill="none" stroke="#aebcd0"/>
        {ticks.map(e => <text key={e} x={x(e)} y="260" textAnchor="middle">{e}</text>)}
        <text x="244" y="281" textAnchor="middle">Epoch</text>
        {!!curve?.length && <path d={path(curve)+`V241H${x(curve[0][0])}Z`} fill={`url(#${gradient})`}/>}
        {!!baseline.length && <path data-series="baseline" d={path(baseline)} fill="none" stroke="#8793a6" strokeWidth="2" strokeDasharray="6 5"/>}
        {lines.map(line => <path key={line.id} data-series={line.id} d={path(line.points)} fill="none"
          stroke={line.color} strokeWidth={line===active ? 2.7 : 2} strokeLinejoin="round"/>)}
        {hover !== undefined && <path d={`M${x(hover)} 24V241`} stroke="#91a2b9" strokeDasharray="3 3"/>}
        {[{id:'baseline',points:baseline,color:'#8793a6'},...lines].map(l => {
          const point = hover === undefined ? l.points[l.points.length-1] : l.points.find(p => p[0]===hover)
          return point && <circle key={l.id} cx={x(point[0])} cy={y(point[1])} r="4" fill={l.color} stroke="white" strokeWidth="1.5"/>
        })}
      </svg>
      {hover !== undefined && <div className="viz-tip" style={x(hover)>245 ? {left:'17%'} : {right:'4%'}}>
        <b>Epoch {hover}</b>
        {base !== undefined && <div>{baselineLabel}　{fmt(base)}</div>}
        {lines.map(line => {
          const n = at(line.points)
          return n !== undefined && <div key={line.id} style={{color:blue}}>{line.label}　{fmt(n)}
            {base !== undefined && '　Δ '+fmt(n-base)}</div>
        })}
      </div>}
    </div>
    <div className="viz-legend">
      {!!baseline.length && <span><i style={{borderTop:'2px dashed #8793a6'}}/>{baselineLabel}</span>}
      {lines.map(line => <span key={line.id}><i style={{borderTop:'3px solid '+line.color}}/>{line.label}</span>)}
    </div>
    {!lines.length && <p className="viz-status">{t('未保存候选曲线，仅显示基线','No candidate curve saved. Showing baseline only.')}</p>}
  </>
}

export function ConvergenceChart({series,stats,t}: Props) {
  const [index, select] = useState(0)
  const [log, toggle] = useState(false)
  const current = series[index] ?? series[0]
  const canLog = !!current && [current.baseline,...current.runs.map(r => r.points)].every(points => points.every(p => p[1]>0))
  return <VisualCard t={t} title={t('训练收敛曲线','Convergence')} controls={<>
    {series.length > 1 && <div className="viz-switch">{series.map((s,i) =>
      <button key={i} aria-pressed={s===current} onClick={() => select(i)}>
        {s.key === 'loss' ? t('训练 Loss','Loss') : s.key === 'val_res_db' ? t('验证残差 dB','Residual dB') : s.label}
        {series.some(other => other !== s && other.key === s.key) && ' · '+s.stage+' / '+s.dataset}
      </button>)}</div>}
    <button aria-pressed={canLog && log} disabled={!canLog} title={canLog ? undefined : t('对数轴需要正数','Requires positive values')}
      onClick={() => toggle(!log)}>{t('对数轴','Log')}</button>
  </>}>
    {current ? <Plot key={index} series={current} log={canLog && log} t={t}/> :
      <p className="viz-empty">{t('未保存训练曲线','No training curves saved')}</p>}
    {!!stats.length && <div className="viz-stats">{stats.slice(0,3).map(([label,value]) =>
      <div key={label}><span title={label}>{label}</span><strong>{Number(value.toPrecision(6)).toLocaleString()}</strong></div>)}</div>}
  </VisualCard>
}
