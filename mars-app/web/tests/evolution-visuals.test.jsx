import React from 'react'
import { act, create } from 'react-test-renderer'
import { afterEach, expect, test, vi } from 'vitest'
import { ArchitectureSchematic } from '../src/workbench/views/evolution/ArchitectureSchematic'
import { ConvergenceChart } from '../src/workbench/views/evolution/ConvergenceChart'

const t = zh => zh
let view
afterEach(() => {
  act(() => view?.unmount())
  vi.unstubAllGlobals()
})
function click(label) {
  const button = view.root.findAllByType('button').find(b => b.children.includes(label))
  act(() => button.props.onClick())
}

test('draws eight circuits, inspects a stage and exports both tracks in fullscreen', () => {
  const kinds = ['butterfly','fir_taps','lut','mixer','bottleneck','dense_matrix','block_matrix','op']
  const stages = kinds.map((visual_kind,i) => ({
    id: 's'+i, name: 's'+i, class_name: 'Class'+i, visual_kind, details:{}, cost_share:.125, param_share:.125,
  }))
  const segments = stages.map(s => ({...s, value:1, share:.125}))
  const architecture = {
    stages, baseline_stages:stages.map(s => ({...s})), inputs:['a','b'], outputs:['c'],
    layer_breakdown:{baseline_total:8,candidate_total:8,baseline_segments:segments,candidate_segments:segments},
  }
  const link = {click:vi.fn()}
  const showModal = vi.fn()
  const svg = {}
  const serialize = vi.fn(() => '<svg/>')
  vi.stubGlobal('XMLSerializer',class {serializeToString = serialize})
  vi.stubGlobal('document',{createElement:() => link})
  act(() => { view = create(<ArchitectureSchematic architecture={architecture} t={t} badge="Example" nodeId="demo"/>,
    {createNodeMock: node => node.type==='dialog' ? {showModal} : svg}) })
  const glyphs = () => view.root.findAll(n => n.props['data-kind']).map(n => n.props['data-kind'])
  expect(glyphs()).toEqual(kinds)
  act(() => view.root.findByProps({'aria-label':'s2'}).props.onClick())
  expect(JSON.stringify(view.toJSON())).toContain('Class2')
  click('对比基线')
  expect(glyphs()).toEqual([...kinds,...kinds])
  click('全屏')
  expect(showModal).toHaveBeenCalled()
  click('导出 SVG')
  expect(serialize).toHaveBeenCalledWith(svg)
  expect(link.download).toBe('demo-architecture.svg')
  expect(link.click).toHaveBeenCalledOnce()
  act(() => view.root.findByType('dialog').props.onClose())
  expect(view.root.findAllByType('dialog')).toHaveLength(0)
})

test('plots matched epochs, overlays generations, and guards log scale for signed series', () => {
  const series = [{key:'loss',label:'Loss',baseline:[[1,12],[2,6],[3,3]],runs:[
    {id:'a',label:'one',points:[[1,10],[2,5],[3,2]]},
    {id:'b',label:'two',active:true,points:[[1,9],[2,4],[3,1]]},
  ]},{key:'val_res_db',baseline:[],runs:[{id:'b',points:[[1,-1],[2,-3]]}]}]
  act(() => {view = create(<ConvergenceChart series={series} stats={[]} t={t}/>)})
  const line = id => view.root.findByProps({'data-series':id}).props
  expect(line('baseline').strokeDasharray).toBeTruthy()
  expect(line('a').stroke).not.toEqual(line('b').stroke)
  const linear = line('b').d
  click('对数轴')
  expect(line('b').d).not.toBe(linear)
  act(() => view.root.findByType('svg').props.onMouseMove({currentTarget:{getBoundingClientRect:()=>({left:0,width:440})},clientX:244}))
  expect(JSON.stringify(view.toJSON())).toContain('Δ -2.00')
  click('验证残差 dB')
  expect(view.root.findAllByType('button').find(b => b.children.includes('对数轴')).props.disabled).toBe(true)
  expect(line('b').d).not.toContain('NaN')
})
