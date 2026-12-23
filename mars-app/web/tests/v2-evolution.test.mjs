import assert from 'node:assert/strict'
import test from 'node:test'
import { createRequire } from 'node:module'
import { build } from 'esbuild'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { create } from 'react-test-renderer'
import { harness } from './renderHarness.mjs'

const compiled = await build({
  stdin: {
    contents: [
      'export * from "./model"',
      'export * from "./layout"',
      'export * from "./Measurements"',
      'export * from "./Changes"',
      'export * from "./Lineage"',
    ].join('\n'),
    resolveDir: process.cwd() + '/src/workbench/views/evolution',
  },
  format: 'cjs', platform: 'node', packages: 'external', bundle: true, write: false, jsx: 'automatic',
})
const entry = { exports: {} }
Function('module', 'require', compiled.outputFiles[0].text)(entry, createRequire(import.meta.url))
const { layout, relatives, initialNode, scopeFor, compare, verdict, Measurements, Changes, Lineage } = entry.exports
const t = zh => zh
const pair = (seed, before, after) => ({
  seed, baseline: { score: before }, candidate: { score: after }, delta: { score: after - before },
})
const matched = {
  stage: 'verify', dataset: 'test', status: 'matched', pairs: [pair(0, 1, 2), pair(1, 2, 6)],
  baseline_metrics: {}, metrics: {},
}
const candidate = {
  id: 'tip', kind: 'candidate', iteration: 2, route_id: 'R',
  origin: { round_id: 'r4', proposal_id: 'plan' },
  measurements: [{ ...matched, status: 'conflict', dataset: 'other' }, matched],
}

test('an empty evolution view links to evidence and distinguishes a spent budget from a pending evaluation', () => {
  const workbenchApi = {runPath: () => '/run', useQuery: () => ({data: {nodes: [], edges: []}})}
  const View = harness({realReact: true, workbenchApi}).load('workbench/views/EvolutionView.tsx').default
  const visits = []
  const view = (run, readOnly = false) => createElement(View, {
    pid: 'p', rid: 'r', run, t, readOnly, navigate: to => visits.push(to), startStudy: () => visits.push('start'),
  })
  const completed = {state: 'completed', result_level: 'not_reached', stop_reason: 'budget:families'}
  const app = create(view(completed))
  const content = () => app.root.findAllByType('p').map(p => p.children.join('')).join('')
  assert.match(content(), /budget:families.*编码和评测.*codingagent_minutes.*进化轮数/)
  app.root.findAllByType('button').forEach(button => button.props.onClick())
  assert.deepEqual(visits, ['proposals', 'trace', 'start'])
  app.update(view(completed, true))
  assert.equal(app.root.findAllByType('button').length, 2)
  for (const state of ['running', 'awaiting_approval']) {
    app.update(view({state}))
    assert.match(content(), /提案通过确认.*首个候选版本.*Step 2/)
    assert.doesNotMatch(content(), /预算|codingagent_minutes/)
  }
  app.unmount()
})

test('failed stages and check values stay visible without paired measurements', () => {
  const selection = scopeFor({
    ...candidate, measurements: [],
    stage_errors: [{stage: 'screen', dataset: 'trial', error: 'Guard failed'},
      {stage: 'verify', dataset: 'holdout', error: 'Timed out'}],
    checks: {build: {params: 19378, peak_kib: 87.2, delay: 0, enabled: false}},
  }, 'score')
  const html = renderToStaticMarkup(createElement(Measurements, {selection, t, direction: ''}))
  assert.match(html, /role="alert".*筛选失败 · trial.*Guard failed.*复验失败 · holdout.*Timed out/)
  assert.match(html, /检查结果 · build.*params.*19378.*peak_kib.*87\.2.*delay.*>0<.*enabled.*false/)
})

test('a generated proposal link opens its exact round even before a draft is indexed', () => {
  const origin = {round_id: 'r0', proposal_id: 'G0_1', title: 'Generated plan'}
  const node = {...candidate, origin, commit: 'abcd1234'}
  let destination
  const changes = create(createElement(Changes, {node, t, navigate: (...args) => { destination = args }}))
  changes.root.findAllByType('button').find(b => b.children.includes('G0_1')).props.onClick()
  assert.deepEqual(destination, ['proposals', 'r0:G0_1'])
  changes.unmount()
  const workbenchApi = {
    runPath: () => '/run',
    useQuery: path => ({data: path.endsWith('/evolution') ? {nodes: [node]} :
      {proposals: [{...origin, round_id: 'r1', title: 'Other round'}]}}),
  }
  const View = harness({realReact: true, workbenchApi}).load('workbench/views/ProposalsView.tsx').default
  const html = renderToStaticMarkup(createElement(View, {target: destination[1], t, run: {}}))
  assert.match(html, /<dialog.*提案对照 · G0_1.*Generated plan.*abcd1234/)
})

test('route hubs keep baseline retries and stacked revisions on one row', () => {
  const nodes = [{id: 'base', kind: 'baseline'}, ...['R10', 'R2', 'R3'].flatMap(route_id =>
    [4, 1, 3, 2].map(iteration => ({
      id: route_id + '-' + iteration, route_id, iteration, kind: 'candidate',
      origin: iteration === 2 ? {title: '路线说明'} : null,
    })))]
  const graph = {nodes, edges: nodes.slice(1).map(n => ({
    source: n.iteration === 3 ? n.route_id + '-2' : 'base', target: n.id,
  }))}
  const {points, paths, parents} = layout(graph)
  assert.equal(points.get('proposal:R2').node.title, '路线说明')
  assert.equal(points.get('proposal:R2').y, 0)
  assert.equal(new Set([...points.values()].filter(p => p.node.kind === 'candidate').map(p => p.y)).size, 3)
  for (const route of ['R2', 'R3', 'R10']) {
    const ids = ['base', 'proposal:' + route, ...[1, 2, 3, 4].map(i => route + '-' + i)]
    for (const [i, target] of ids.slice(1).entries()) {
      const source = ids[i]
      assert.ok(points.get(source).x < points.get(target).x)
      if (i) assert.equal(points.get(source).y, points.get(target).y)
      const path = paths.find(p => p.source === source && p.target === target)
      assert.equal(Boolean(path.retry), i === 2 || i === 4)
    }
    assert.deepEqual(parents.get(route + '-4'), ['base'])
  }
  const html = renderToStaticMarkup(createElement(Lineage, {
    graph, selected: nodes[1], scope: scopeFor(nodes[1], ''), t, direction: '',
  }))
  assert.equal((html.match(/stroke-dasharray="4 4"/g) ?? []).length, 6)
  assert.match(html, /基线重写.*沿上代代码演进.*基于基线重试/)
})

test('checks use project labels, retain lone messages and localize booleans', () => {
  const selection = scopeFor({...candidate, checks: {
    build: {message: '重复信息', cost: 2.136, ok: true, lookahead: 0, elapsed_seconds: 1.2},
    validation: {message: '唯一信息'}, other: {ok: false},
  }}, 'score')
  const html = renderToStaticMarkup(createElement(Measurements, {selection, t, metricLabels: {cost: '开销'}}))
  assert.doesNotMatch(html, /重复信息/)
  assert.match(html, /开销.*2\.14.*预检通过.*>通过<.*固定前瞻样点.*耗时 \(秒\).*1\.20.*唯一信息.*未通过/)
})

test('DAG keeps both parents and routes skip edges between cards, without selecting siblings', () => {
  const graph = {
    nodes: [candidate, { id: 'base', kind: 'baseline' },
      ...['a', 'b', 'other'].map(id => ({ id, kind: 'candidate', route_id: id, iteration: 1 }))],
    edges: [['a', 'tip'], ['base', 'a'], ['base', 'tip'], ['b', 'tip'], ['base', 'other']]
      .map(([source, target]) => ({ source, target })),
  }
  const { points, paths, parents, children } = layout(graph)
  const expected = ['a->tip', 'b->tip']
  for (const node of graph.nodes.filter(n => n.kind === 'candidate')) {
    expected.push('base->proposal:' + node.route_id, 'proposal:' + node.route_id + '->' + node.id)
  }
  assert.deepEqual(paths.map(e => e.source + '->' + e.target).sort(), expected.sort())
  for (const edge of graph.edges) assert.ok(points.get(edge.source).x < points.get(edge.target).x)
  assert.match(paths.find(e => e.source === 'proposal:R' && e.target === 'tip').d, / H/)
  assert.deepEqual(relatives('tip', parents), new Set(['tip', 'base', 'a', 'b']))
  assert.deepEqual(relatives('a', children), new Set(['a', 'tip']))
  assert.equal(initialNode(graph.nodes, 'r4:plan').id, 'tip')
  const html = renderToStaticMarkup(createElement(Lineage, {
    graph, selected: candidate, scope: scopeFor(candidate, 'score'), t, direction: 'higher',
  }))
  assert.equal((html.match(/marker-end=/g) ?? []).length, paths.length)
  assert.match(html, /\+2\.50/)
})

test('a long cross-route edge uses a lane between card rows', () => {
  const graph = {
    nodes: ['a', 'b', 'c', 'd'].map((id, i) => ({
      id, kind: 'candidate', route_id: i ? 'B' : 'A', iteration: i || 1,
    })),
    edges: [{source: 'a', target: 'd'}, {source: 'c', target: 'd'}],
  }
  const {points, paths} = layout(graph)
  const edge = paths.find(p => p.source === 'a' && p.target === 'd')
  const lane = Number(edge.d.match(/ V(\d+) H/)[1])
  for (const {y} of points.values()) assert.ok(lane < y || lane > y + entry.exports.card.height)
})

test('proposal selection lists iterations and opens either the proposal or a verdict', () => {
  const graph = {nodes: [
    {...candidate, origin: {...candidate.origin, title: '路线标题'}},
    {...candidate, id: 'first', iteration: 1, origin: null, decision_summary: '筛选未通过'},
  ], edges: []}
  const workbenchApi = {runPath: () => '/run', useQuery: () => ({data: graph})}
  const View = harness({realReact: true, workbenchApi}).load('workbench/views/EvolutionView.tsx').default
  const visits = []
  const app = create(createElement(View, {pid: 'p', rid: 'r', t, navigate: (...args) => visits.push(args)}))
  app.root.findByProps({title: '路线标题'}).props.onClick()
  const panel = app.root.findByProps({className: 'evo-reference'})
  assert.match(panel.findByType('h2').children.join(''), /plan.*路线标题/)
  assert.match(panel.findByType('p').children.join(''), /2 次迭代/)
  const buttons = panel.findAllByType('button')
  buttons[0].props.onClick()
  assert.deepEqual(visits, [['proposals', 'r4:plan']])
  buttons[1].props.onClick()
  assert.match(app.root.findByProps({className: 'evo-verdict'}).findByType('p').children.join(''), /筛选未通过/)
  app.unmount()
})

test('Only complete per-seed evidence contributes to a comparison and metric direction is respected', () => {
  const selection = scopeFor(candidate, 'score')
  assert.equal(selection.dataset, 'test')
  assert.equal(selection.stage, 'verify')
  assert.equal(compare(selection.row, selection.metric).baseline, 1.5)
  assert.equal(compare(selection.row, selection.metric).delta, 2.5)
  assert.equal(compare(matched, 'other'), undefined)
  assert.equal(compare({ ...matched, pairs: [], metrics: { score: 5 } }, 'score'), undefined)
  assert.equal(verdict(-4, 'higher', t).label, '退化')
  assert.equal(verdict(-4, 'lower', t).label, '改善')
  assert.equal(verdict(-4, '', t).label, '下降')
  const render = scope => renderToStaticMarkup(createElement(Measurements, { selection: scope, t, direction: 'higher' }))
  assert.match(render(selection), /中位数/)
  const bad = render(scopeFor(candidate, 'score', { dataset: 'other' }))
  assert.match(bad, /未配对/)
  assert.doesNotMatch(bad, /<table/)
  assert.match(render(scopeFor(candidate, 'score', { stage: 'confirm' })), /暂无实测/)
})

test('All metrics compares paired values and marks unpaired summaries above the seed details', () => {
  const row = {
    ...matched, baseline_metrics: { metric_a: 99, metric_c: 0 }, metrics: { metric_a: 100, metric_c: 3 },
    pairs: [{
      seed: 1, baseline: { metric_a: 200, metric_b: 8 }, candidate: { metric_a: 153, metric_b: 10 },
      delta: { metric_a: -47, metric_b: 2 },
    }],
  }
  const selection = scopeFor({ ...candidate, measurements: [row] }, 'metric_b')
  const html = renderToStaticMarkup(createElement(Measurements, { selection, t, direction: '', metricLabels: {metric_a: '准确率'} }))
  const [overview, details] = html.split('</table>')
  assert.match(overview, /全部指标对比/)
  assert.match(overview, /title="metric_a"[^>]*>准确率<\/button><\/th><td>200<\/td><td>153<\/td><td>−47 \(−23.5%\)/)
  assert.match(overview, /aria-pressed="true">metric_b<\/button><\/th><td>8<\/td><td>10<\/td><td>\+2 \(\+25.0%\)/)
  assert.match(overview, /metric_c.*汇总值（未配对）.*<td>0<\/td><td>3<\/td><td>\+3<\/td>/)
  assert.match(details, /中位数/)
})

test('Code changes show the supplied diff and repair count but keep raw commits behind the drawer', () => {
  const node = { ...candidate, precheck: true, repairs: 3, commit: 'internal-commit',
    decision_summary: '未达门槛', decision_detail: '提升不足',
    diff: [{ path: 'src/a.py', patch: '-a\n+b' }] }
  const html = renderToStaticMarkup(createElement(Changes, { node, t }))
  assert.match(html, /评审结论.*未达门槛.*提升不足/)
  assert.match(html, /全屏看代码/)
  assert.match(html, /3 次/)
  assert.match(html, /修复后通过/)
  assert.match(html, /src\/a\.py/)
  assert.match(html, /编码轨迹/)
  assert.doesNotMatch(html, /internal-commit/)
})

test('Evolution tree and code diff expose fullscreen dialog toggles', () => {
  const node = { ...candidate, diff: [{ path: 'src/a.py', patch: '-old\n+new' }] }
  const treeHtml = renderToStaticMarkup(createElement(Lineage, {
    graph: { nodes: [node, { id: 'base', kind: 'baseline' }], edges: [{ source: 'base', target: node.id }] },
    selected: node, scope: scopeFor(node, 'score'), t, direction: 'lower',
  }))
  assert.match(treeHtml, /全屏查看进化树/)
  const app = create(createElement(Changes, { node, t, navigate: () => {} }))
  const btn = app.root.findAllByType('button').find(b => b.children.some(c => c === '全屏看代码'))
  btn.props.onClick()
  assert.ok(app.root.findByProps({ className: 'evo-code-dialog' }))
  app.unmount()
})
