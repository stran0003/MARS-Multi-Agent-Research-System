import test from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { act, create } from 'react-test-renderer'
import { harness, nodes, visibleText } from './renderHarness.mjs'

const { load } = harness()
const fromTrace = name => load('workbench/views/trace/' + name)
const {
  collectTrace, indexCalls, filterTrace, findTarget, tokenTotals, savings, initialFilters, representative, title,
} = fromTrace('model')
const en = (_, english) => english
const zh = chinese => chinese
const body = {
  chars: 16, role_chars: {system: 4, user: 12},
  duplicate_messages: [{first: 1, repeat: 2, chars: 6}],
  duplicate_materials: [{kind: 'evidence', copies: 2, chars: 6}],
}
const call = (id, fields = {}) => ({
  call_id: id, context: body, model: 'example', tag: 'step1.propose', family: '',
  input_tokens: 17, output_tokens: 6, cached_tokens: 0, tools: [], status: 'completed', ...fields,
})
const link = {
  tool_id: 'tool-internal', name: 'Read', status: 'failed', event_line: 2,
  request_call_id: 'outgoing', receipt_call_id: 'returning',
}
const orphan = { ...link, tool_id: 'unpaired', name: 'Inspect', request_call_id: null, receipt_call_id: null }
const first = call('outgoing', {
  family: 'X', iteration: 2, tools: [{tool_id: link.tool_id, kind: 'invoked'}],
})
const second = call('returning', {
  family: 'X', iteration: 2, role: 'coder', tag: 'coder.gateway',
  tools: [{tool_id: link.tool_id, kind: 'returned'}],
})
const trace = {calls: [first, second, call('last')], tools: new Map([link, orphan].map(t => [t.tool_id, t]))}

test('v2 trace follows page cursors, merges both ends of the same tool and rejects looping cursors', async () => {
  const seen = []
  const data = await collectTrace(async cursor => {
    seen.push(cursor)
    return {
      data: {calls: [trace.calls[cursor]], tools: [link], total: 3},
      warnings: ['partial'], next_cursor: cursor === 2 ? null : cursor + 1,
    }
  })
  assert.deepEqual(seen, [0, 1, 2])
  assert.equal(data.calls.length, 3)
  assert.equal(data.tools.size, 1)
  assert.equal(data.warnings.length, 1)
  await assert.rejects(collectTrace(async () => ({
    data: {calls: [], tools: [], total: 2}, warnings: [], next_cursor: 0,
  })), /cursor/)
})

test('v2 trace reports failure once per tool, preserves both jumping endpoints and includes failed orphan tools', () => {
  const rows = indexCalls(trace)
  const filtered = filterTrace(rows, trace.tools, {...initialFilters, failures: true})
  assert.equal(filtered.visible.length, 2)
  assert.equal(filtered.failuresCount, 2)
  assert.equal(filtered.orphans[0].name, 'Inspect')
  assert.equal(findTarget(rows, 'coding:X:2').number, 2)
  assert.equal(findTarget(rows, 'coding:X:4'), undefined)
  assert.equal(findTarget(rows, 'X').number, 1)
  assert.equal(findTarget(rows, 'last').number, 3)
  const scoped = filterTrace(rows, trace.tools, {proposal: 'X', model: 'example', failures: true})
  assert.equal(scoped.failuresCount, 1)
  assert.equal(scoped.included.size, 1)
  const { ToolLinks } = fromTrace('Timeline')
  const jumps = []
  const links = ToolLinks({tool: link, callNumbers: new Map([['outgoing', 1], ['returning', 2]]), t: zh, jump: id => jumps.push(id)})
  nodes(links).filter(node => node.type === 'button').forEach(button => button.props.onClick())
  assert.deepEqual(jumps, ['outgoing', 'returning'])
})

test('v2 trace matches only unambiguous proposal titles and gives native family precedence', () => {
  const plans = [
    {proposal_id: 'A', title: 'alpha', original: {title: 'draft'}, revised: {title: 'shared'}},
    {proposal_id: 'B', title: 'beta', original: {title: 'shared'}},
  ]
  const rows = indexCalls({...trace, calls: [
    call('a', {subject: 'draft'}), call('b', {subject: 'shared'}), call('c', {family: 'C', subject: 'beta'}),
  ]}, plans)
  assert.equal(rows[0].proposal, 'A')
  assert.equal(rows[1].proposal, '')
  assert.equal(rows[2].proposal, 'C')
})

test('v2 trace localizes summary, draft and repair tags, including combined suffixes', () => {
  const name = (tag, t = zh) => title({call: call('a', {tag})}, t)
  assert.equal(name('context.summary'), '上下文摘要')
  assert.equal(name('step1.analyze:repair'), '问题分析（修复）')
  assert.equal(name('step1.propose.draft'), '提案起草')
  assert.equal(name('step1.propose.draft:repair'), '提案起草（修复）')
  assert.equal(name('step1.revise.draft'), '修订提案（草稿）')
  assert.equal(name('step1.revise.draft:repair', en), 'Revise proposal (draft) (repair)')
  assert.equal(name('step2.pretrain.repair'), '预检修复')
  assert.equal(name('unknown'), '模型调用')
})

test('v2 trace adds recorded token counts and never double counts overlapping material', () => {
  const totals = tokenTotals(indexCalls(trace))
  assert.equal(totals.total, 69)
  assert.equal(totals.cached, 0)
  assert.equal(totals.partial, false)
  assert.equal(totals.savings, 18)
  assert.equal(savings({...body, duplicate_materials: [{chars: 4, copies: 3}]}), 8)
  const partial = tokenTotals(indexCalls({...trace, calls: [first, call('gap', {input_tokens: null})]}))
  assert.equal(partial.input, 17)
  assert.equal(partial.output, 12)
  assert.equal(partial.total, 29)
  assert.equal(partial.partial, true)
})

test('failed calls with missing output leave the other tokens visible and all-missing metrics unknown', () => {
  const failure = call('gap', {status: 'failed', output_tokens: null, cached_tokens: null})
  const rows = indexCalls({...trace, calls: [first, failure]})
  const totals = tokenTotals(rows)
  assert.equal(totals.input, 34)
  assert.equal(totals.output, 6)
  assert.equal(totals.total, 40)
  assert.equal(totals.cached, 0)
  const { Overview } = fromTrace('Overview')
  const html = renderToStaticMarkup(createElement(Overview, {t: zh, rows, failures: 1, toolCount: 0}))
  assert.match(html, /部分统计/)
  assert.match(html, /累计 Token<strong>40<\/strong>/)
  const missing = tokenTotals([{call: {...failure, input_tokens: null}}])
  assert.equal(missing.total, null)
  assert.equal(missing.output, null)
  assert.equal(missing.cached, null)
  assert.equal(missing.partial, false)
  assert.equal(tokenTotals([]).total, null)
})

test('v2 trace renders a bar for each call and bilingual role shares with secondary raw details', () => {
  const rows = indexCalls(trace)
  const selected = representative(rows)
  const { Overview } = fromTrace('Overview')
  const { PackingDialog } = harness({workbenchApi: {useQuery: () => ({loading: true})}}).load('workbench/views/trace/PackingDialog')
  const overview = renderToStaticMarkup(createElement(Overview, {t: zh, rows, selected, failures: 2, toolCount: 2}))
  assert.equal((overview.match(/aria-pressed=/g) || []).length, rows.length)
  assert.match(overview, /拼接明细/)
  assert.match(overview, /75\.0%/)
  const detail = renderToStaticMarkup(createElement(PackingDialog, {path: '/run', t: en, rows, row: selected, callNumbers: new Map()}))
  assert.match(detail, /Loading call details/)
  assert.match(detail, /Packing details/)
  assert.match(detail, /Evidence/)
  assert.doesNotMatch(visibleText(detail), /tool-internal|call_id/)
})

test('failed rows show a snippet and the dialog reads the exact call with output, reasoning and role blocks', () => {
  const rows = indexCalls({...trace, calls: [call('a/b#1:2', {status: 'failed', error: 'short error'}), second]})
  const path = '/v1/projects/p/runs/r'
  const props = {path, t: zh, rows, row: rows[0], callNumbers: new Map()}
  const { Timeline } = fromTrace('Timeline')
  const list = renderToStaticMarkup(createElement(Timeline, {...props, orphans: [], included: new Map()}))
  assert.match(list, /<small class="tr-fail"[^>]*>short error/)
  const urls = []
  const data = {
    error: 'full error message', output: 'answer\nsecond line', reasoning: 'recorded thoughts',
    prompt: [{role: 'system', content: 'system rules'}, {role: 'user', content: 'a < b'}],
    raw: {extra: 'native field'},
  }
  let result = {data}
  const workbenchApi = {useQuery: url => { urls.push(url); return result }}
  const { PackingDialog } = harness({workbenchApi}).load('workbench/views/trace/PackingDialog')
  const render = (row = rows[0]) => renderToStaticMarkup(createElement(PackingDialog, {...props, row}))
  const html = render()
  assert.equal(urls[0], path + '/trace/calls/a%2Fb%231%3A2')
  assert.match(html, /role="alert"><b>失败原因<\/b><pre>full error message/)
  assert.match(html, /模型输出.*复制输出.*<pre>answer\nsecond line<\/pre>/)
  assert.match(html, /<summary>思考过程<\/summary><pre>recorded thoughts/)
  assert.match(html, /发送给模型的输入.*<summary>system · #1<\/summary><pre>system rules.*<summary>user · #2<\/summary><pre>a &lt; b/)
  assert.ok(html.indexOf('模型输出') < html.indexOf('正文字符'))
  assert.match(html, /查看原始记录.*native field/s)
  assert.doesNotMatch(visibleText(html), /native field|recorded thoughts|short error/)

  result = {data: {...data, error: '', reasoning: '', prompt: 'plain prompt', truncated: true}}
  const next = render(rows[1])
  assert.equal(urls[1], path + '/trace/calls/returning')
  assert.match(next, /plain prompt.*200,000/)
  assert.doesNotMatch(next, /失败原因|思考过程/)
  result = {error: 'missing'}
  const fallback = render()
  assert.match(fallback, /short error.*详情读取失败.*重试.*正文字符/)
  assert.doesNotMatch(fallback, /answer|native field/)
})

test('a late response cannot replace the next call or its copied output', async () => {
  const pending = [], copied = []
  const workbenchApi = harness({realReact: true, transport: (url, {signal}) =>
    new Promise(resolve => pending.push({url, signal, resolve})),
  }).load('workbench/api.ts')
  const { PackingDialog } = harness({
    realReact: true, workbenchApi, clipboard: {writeText: async text => copied.push(text)},
  }).load('workbench/views/trace/PackingDialog')
  const rows = indexCalls(trace)
  const dialog = row => createElement(PackingDialog, {row, rows, t: en, path: '/run', callNumbers: new Map()})
  let app
  act(() => {
    app = create(dialog(rows[0]), {createNodeMock: () => ({showModal() {}, close() {}})})
  })
  act(() => app.update(dialog(rows[1])))
  assert.equal(pending[0].signal.aborted, true)
  assert.equal(pending[1].url, '/run/trace/calls/returning')
  const response = output => Response.json({data: {prompt: '', output, raw: {}}})
  await act(async () => pending[1].resolve(response('new\nanswer')))
  await act(async () => pending[0].resolve(response('stale')))
  const copy = app.root.findAllByType('button').find(node => node.children[0] === 'Copy output')
  await act(async () => copy.props.onClick())
  assert.deepEqual(copied, ['new\nanswer'])
  act(() => app.unmount())
  assert.equal(pending[1].signal.aborted, true)
})

