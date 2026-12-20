import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';

const model = {
  id: 'a', kind: 'model', event_index: 0, model: 'provider/demo', role: 'strong', status: 'completed',
  title: 'Model', tag: 'coder.gateway', ts: 10, duration_s: 0.4, input_tokens: 200, output_tokens: 25,
  cached_tokens: 5, window_tokens: 1000, window_ratio: 0.2, budget_ratio: 0.4, input: '', output: '',
  sources: [{ kind: 'current_call', tokens: 80, ratio: 1 }], context_tokens: 80, budget_tokens: 200,
  relations: [{ kind: 'invoked', event_index: 3 }],
};
const tool = {
  id: 'b', kind: 'tool', event_index: 3, status: 'failed', tag: 'tool.AskUserQuestion', tool: 'AskUserQuestion',
  issue: { code: 'too_small', field: 'questions[0].options', minimum: 2, actual: 1 },
  relations: [{ kind: 'request', event_index: 0 }, { kind: 'receipt', event_index: 5 }],
};
const receipt = {
  ...model, id: 'c', event_index: 5, input_tokens: 300, window_ratio: 0.3, usage_verified: true,
  relations: [{ kind: 'returned', event_index: 3 }],
  packing: {
    chars: 200, bytes: 420, materials: [{ kind: 'contract', chars: 80, body_chars: 65, tokens: 50, precision: 'full' }],
    messages: [
      { role: 'user', purpose: 'evidence', chars: 80 }, { role: 'system', purpose: 'system', chars: 100 },
      { role: 'assistant', purpose: 'action', chars: 0, tools: 1 }, { role: 'tool', purpose: 'tool', chars: 20 },
    ],
    tool_links: [{ declaration: 3, response: 4, event_index: 3, first: true }],
  },
};
const prediction = {
  ...model, id: 'd', model: 'fast', tag: 'step1.predict', event_index: 7, round: 0, proposal: 'P00',
  relations: [], overlap: { proposal: 'P00', before_chars: 220, after_chars: 160, saved_chars: 60,
    saved_bytes: 120, duplicate_chars: 80, source_message: 1, duplicate_message: 2 },
  packing: { chars: 220, messages: [
    { role: 'user', purpose: 'evidence', chars: 100 }, { role: 'user', purpose: 'prediction', chars: 120 },
  ] },
};
const data = { run: 'demo', items: [model, tool, receipt, prediction], warnings: [] };
const child = (panel, name) => nodes(panel.tree).find(n => n.type?.name === name);
const button = (panel, text) => nodes(panel.tree).find(n => n.type === 'button' && n.props.children === text);

test('transport encodes the run and normalizes missing collections without fabricating measurements', async () => {
  const h = harness({ transport: async path => {
    assert.equal(path, '/api/runs/a%20b/trace-audit');
    return Response.json({ run: 'a b', items: [null, { id: 'old', input_tokens: null }] });
  } });
  const result = await h.load('api.ts').api.traceAudit('a b');
  assert.equal(result.items.length, 1);
  assert.equal(result.items[0].input_tokens, null);
  assert.equal(result.items[0].sources.length, 0);
  assert.equal(result.warnings.length, 0);
});

test('scopes preserve original indices, distinguish rounds and keep missing peaks unknown', () => {
  const { traceScope, filterTrace, traceSummary, traceTokenTotals } = harness().load('traceAudit.ts');
  const items = [...data.items, { ...prediction, round: 1, event_index: 9 }];
  const filters = { proposal: traceScope(prediction), model: 'fast', failures: false };
  assert.deepEqual(filterTrace(items, filters), [prediction]);
  assert.deepEqual(filterTrace(items, { proposal: '', model: '', failures: true }), [tool]);
  assert.deepEqual({ ...traceSummary(items) }, { models: 4, tools: 1, tool_failures: 1, peak_ratio: 0.3 });
  assert.equal(traceSummary([tool]).peak_ratio, null);
  assert.equal(traceSummary([model, { ...model, window_ratio: null }]).peak_ratio, 0.2);
  assert.deepEqual({ ...traceTokenTotals([model, receipt]) }, { input: 500, output: 50, cached: 10, total: 550 });
  assert.equal(traceTokenTotals([{ ...model, input_tokens: null }]).total, null);
  assert.equal(traceSummary([{ ...model, window_ratio: 0 }]).peak_ratio, 0);
  assert.equal(traceSummary([{ ...model, window_ratio: null }]).peak_ratio, 0.4);
});

test('filtered failure reveals exact caller and receipt and can jump back outside the filter', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const panel = await h.mount(h.load('components/TraceAuditPanel.tsx').TraceAuditPanel, { data });
    assert.match(panel.html(), /ta-bars.*ta-list/);
    assert.match(visibleText(panel.html()), /30\.00%/);
    button(panel, h.t('仅失败')).props.onClick();
    await panel.update();
    const text = visibleText(panel.html());
    assert.match(text, /questions\[0\]\.options/);
    assert.match(text, lang === 'zh' ? /发起调用.*第 1 步.*结果传入.*第 6 步/ : /Requested by.*1.*Result sent to.*6/);
    const detail = child(panel, 'EventDetails');
    assert.equal(detail.props.item, tool);
    const chain = nodes(detail.type(detail.props)).filter(n => n.type === 'button' && n.props['data-failed'] != null);
    assert.equal(chain.length, 2);
    chain[1].props.onClick();
    await panel.update();
    assert.equal(child(panel, 'EventDetails').props.item, receipt);
    assert.equal(button(panel, h.t('仅失败')).props['aria-pressed'], false);
    assert.ok(visibleText(panel.html()).includes(h.t('收到结果')));
    const inspect = child(panel, 'EventDetails').props.inspect;
    inspect();
    await panel.update();
    assert.equal(child(panel, 'ContextPackingView').props.item, receipt);
  }
});

test('packing renders proportional segments, ordered messages, provenance and first use versus reuse', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const { ContextPackingView } = h.load('components/ContextPackingView.tsx');
    const byStep = new Map(data.items.map(item => [item.event_index, item]));
    const props = { item: receipt, models: [receipt, prediction], byStep, select() {}, onClose() {} };
    const panel = await h.mount(ContextPackingView, props);
    const html = panel.html();
    assert.match(html, /data-role="system" style="width:50%"/);
    assert.match(html, /ta-material.*65/);
    assert.match(visibleText(html), lang === 'zh' ? /消息顺序.*AskUserQuestion.*首次使用.*失败.*第 4 步/ : /Message order.*AskUserQuestion.*First use.*4/);
    const packing = { ...receipt.packing, tool_links: [{ ...receipt.packing.tool_links[0], first: false }] };
    await panel.update({ ...props, item: { ...receipt, packing } });
    assert.ok(visibleText(panel.html()).includes(h.t('沿用')));
    await panel.update({ ...props, item: prediction });
    assert.match(panel.html(), /data-duplicate="true"/);
    assert.match(visibleText(panel.html()), lang === 'zh' ? /预计减少.*60.*120 B/ : /Potential savings.*60.*120 B/);
  }
});

test('proposal selection shows the matching prediction, updates filters and handles an empty trace', async () => {
  const h = harness();
  const panel = await h.mount(h.load('components/TraceAuditPanel.tsx').TraceAuditPanel, { data });
  assert.match(visibleText(panel.html()), /累计 token 775/);
  const change = (label, value) => nodes(panel.tree).find(n => n.props?.['aria-label'] === label)
    .props.onChange({ target: { value } });
  change('提案范围', '0 · P00');
  await panel.update();
  assert.equal(child(panel, 'EventDetails').props.item, prediction);
  assert.match(visibleText(panel.html()), /累计 token 225/);
  assert.doesNotMatch(visibleText(panel.html()), /AskUserQuestion/);
  change('搜索轨迹', 'missing');
  await panel.update();
  assert.match(visibleText(panel.html()), /没有匹配的事件/);
  await panel.update({ data: { ...data, items: [] } });
  assert.match(visibleText(panel.html()), /没有调用记录/);
});

test('run trace defaults to audit, refreshes on events and preserves both legacy views', async () => {
  let loads = 0;
  const h = harness({ api: { traceAudit: async () => { loads++; return data; } } });
  const props = { id: 'demo', active: true, events: 4 };
  const panel = await h.mount(h.load('pages/RunView.tsx').RunTrace, props);
  assert.equal(child(panel, 'TraceAuditPanel').props.data, data);
  await panel.update({ ...props, events: 5 });
  assert.equal(loads, 2);
  button(panel, '活动流').props.onClick();
  await panel.update();
  assert.equal(child(panel, 'ActivityStream').props.objectId, 'demo');
  button(panel, '原始日志').props.onClick();
  await panel.update();
  assert.equal(child(panel, 'Log').props.id, 'demo');
  assert.equal(loads, 2);
});
