import type { Stage } from './visualTypes'

function Product({ x, y }: { x: number; y: number }) {
  return <g transform={`translate(${x} ${y})`} fill="white">
    <circle r="6"/><path d="M-3 -3L3 3M-3 3L3 -3"/>
  </g>
}

function Matrix({ sparse, size }: { sparse: boolean; size: number }) {
  return <g transform={`scale(${size / 60})`} strokeWidth=".7">
    {Array.from({length: 36}, (_, i) => {
      const row = Math.floor(i / 6), col = i % 6
      const active = !sparse || Math.floor(row / 2) === Math.floor(col / 2)
      return <rect key={i} x={col * 10 - 30} y={row * 10 - 30} width="10" height="10"
        fill={active ? 'currentColor' : 'white'} fillOpacity={active ? .52 + .1 * ((col + 2 * row) % 5) : 1}
        stroke={active ? 'white' : '#b8c8e0'}/>
    })}
  </g>
}

function DelayLine() {
  return <>
    <path d="M-38 0V-26H30M0 29H38V0"/>
    {[-30, -10, 10, 30].map((x, i) => <g key={x}>
      {i > 0 && <g transform={`translate(${x - 10} -26)`}>
        <path d="M-13 -2l4 2 -4 2Z" fill="currentColor" stroke="none"/>
        <rect x="-8" y="-8" width="16" height="16" rx="2" fill="white"/>
        <text y="3" fontSize="10">z⁻¹</text>
      </g>}
      <circle cx={x} cy="-26" r="1.6" fill="currentColor"/>
      <path d={`M${x} -26V9L0 29`}/>
      <path d={`M${x - 7} -10h14l-7 13Z`} fill="white"/>
      <text x={x} y="-3" fontSize="8">{['w₀','w₁','…','wₙ'][i]}</text>
    </g>)}
    <circle cy="29" r="8" fill="white"/><text y="33" fontSize="12">Σ</text>
  </>
}

export function Glyph({ stage }: { stage: Stage }) {
  const kind = stage.visual_kind
  const lines = [-24, -8, 8, 24]
  return <g data-kind={kind} stroke="currentColor" strokeWidth="1.35" fill="none"
    strokeLinejoin="round" strokeLinecap="round">
    {kind === 'fir_taps' ? <DelayLine/> : kind === 'butterfly' ? <>
      <path d="M-38 0H-32V-24V24M32 -24V24M32 0H38"/>
      {lines.map((y,i) => <g key={y}>
        <path d={`M-32 ${y}H32M-32 ${y}L-4 ${lines[i ^ 1]}M-4 ${y}L25 ${lines[i ^ 2]}`}/>
        {[-32,-4].map(x => <circle key={x} cx={x} cy={y} r="2.4" fill="white"/>)}
        <Product x={27} y={y}/>
      </g>)}
      <g transform="translate(-15 48)"><Matrix size={21} sparse/></g>
      <g transform="translate(15 48)" color="#94a3b8"><Matrix size={21} sparse={false}/></g>
    </> : kind === 'bottleneck' ? <>
      <path d="M-38 0H-33V-24V24M33 -24V24M33 0H38"/>
      {lines.map(y => <path key={y} d={`M-33 ${y}L-6 ${Math.sign(y)*7}H6L33 ${y}M-33 ${y}L-6 ${-Math.sign(y)*7}H6L33 ${y}`}/>)}
      <Product x={0} y={-7}/><Product x={0} y={7}/>
    </> : kind === 'mixer' ? <>
      <path d="M-38 0H38M0 0V33"/>
      <g transform="scale(2.5)"><Product x={0} y={0}/></g>
      <circle cy="39" r="10" fill="white"/><path d="M-7 39Q-3 29 0 39T7 39"/>
      <text y="62" fontSize="11">e<tspan dy="-4" fontSize="8">jωt</tspan></text>
    </> : kind === 'lut' ? <>
      <path d="M-38 0H-26M26 0H38M-26 -30V26H30M-29 -26L-26 -30L-23 -26M26 23L30 26L26 29"/>
      <polyline points="-22,19 -9,12 -2,-4 9,-16 25,-21" strokeWidth="2.5"/>
      {[[-22,19],[-9,12],[-2,-4],[9,-16],[25,-21]].map(([x,y]) =>
        <circle key={x} cx={x} cy={y} r="2.5" fill="white"/>)}
    </> : kind === 'dense_matrix' || kind === 'block_matrix' ? <>
      <path d="M-38 0H-25M25 0H38"/><Matrix size={52} sparse={kind === 'block_matrix'}/>
    </> : <>
      <path d="M-38 0H38"/><path d="M-24 -19H15L24 -10V19H-24Z" fill="white"/>
      <g transform="scale(2)"><Product x={0} y={0}/></g>
      <text y="35" fontSize="11">{stage.details.in_ch ?? 'x'} → {stage.details.out_ch ?? 'y'}</text>
    </>}
  </g>
}
