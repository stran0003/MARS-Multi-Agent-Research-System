import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';

test('activity rows show role, model, elapsed time, output and original inputs in both languages', async () => {
  for (const lang of ['zh', 'en']) {
    const record = { activity_id: 'activity-1', label: { zh: '分析问题与研究方向', en: 'Analyzing the problem and research directions' }, status: 'running', started: Date.now() / 1000 - 130, model: 'local-model', role: 'strong', transport: 'nonstream', output: 'Observed model output', input_tokens: 23, output_tokens: 7 };
    const h = harness({ lang, api: { request: async () => [record] } });
    const { ActivityStream } = h.load('components/ActivityStream.tsx');
    const view = await h.mount(ActivityStream, { objectId: 'study', active: true, onStop() {}, onRetry() {} });
    const html = view.html();
    assert.match(html, /local-model/);
    assert.match(html, /Observed model output/);
    assert.match(html, /23 \/ 7/);
    assert.match(html, lang === 'zh' ? /可能卡住/ : /may be stalled/);
    assert.match(html, lang === 'zh' ? /重试这一步/ : /Retry this step/);
  }
});

test('long running activity with a fresh heartbeat stays live and degradation is visible in both languages', async () => {
  for (const lang of ['zh', 'en']) {
    const records = [
      { activity_id: 'quiet', label: { zh: '筛选评测', en: 'Screening' }, status: 'running', started: Date.now() / 1000 - 2000, updated: Date.now() / 1000 },
      { activity_id: 'fallback', label: { zh: '降级继续', en: 'Continuing with a fallback' }, status: 'degraded', started: Date.now() / 1000 - 2100 },
    ];
    const h = harness({ lang, api: { request: async () => records } });
    const view = await h.mount(h.load('components/ActivityStream.tsx').ActivityStream, { objectId: 'study', active: true });
    const html = view.html();
    assert.match(html, lang === 'zh' ? /降级继续/ : /Continuing with a fallback/);
    assert.doesNotMatch(html, /可能卡住|may be stalled/);
  }
});

test('duration, errors, percentages and large numbers use common formatting', () => {
  const h = harness(); const { formatDuration, formatNumber, formatPercent } = h.load('format.ts');
  assert.equal(formatDuration(0.2275 * 60), '14 秒');
  assert.equal(formatDuration(86400), '24 小时 0 分');
  assert.equal(formatDuration(null), '—');
  assert.equal(formatNumber(0.001234567, 3), '0.00123');
  assert.equal(formatNumber(1234567), '1,234,567');
  assert.equal(formatPercent(12.34567), '12.3%');
  assert.equal(formatNumber(Infinity), '—');
});

test('source activity groups retain each title and degradation has reason, consequence and expandable original error', async () => {
  const items = Array.from({ length: 6 }, (_, i) => ({ activity_id: String(i), label: { zh: '读取来源正文', en: 'Read source text' }, subject: `Paper ${i}`, status: 'completed', tag: 'step1.fetch', started: 1, seconds: 1 }));
  items.push({ activity_id: 'notice-7', label: { zh: '保留原方案继续研究', en: 'Continue original proposal' }, subject: '提案 A', status: 'unmodified', reason: '模型输出不完整，已重试 2 次', consequence: '沿用上一版方案继续', error: 'Original parse failure', seconds: 0 });
  const h = harness({ api: { request: async () => items } });
  const view = await h.mount(h.load('components/ActivityStream.tsx').ActivityStream, { objectId: 'study', active: true });
  const html = view.html();
  assert.match(html, /读取来源正文.*6.*篇/);
  for (let i = 0; i < 6; i++) assert.match(html, new RegExp(`Paper ${i}`));
  assert.match(visibleText(html), /提案 A.*模型输出不完整.*已重试 2 次.*沿用上一版方案继续/);
  assert.match(html, /错误原文/);
  assert.doesNotMatch(visibleText(html), /Original parse failure/);
});

test('public vocabulary removes internal terms and keeps evidence URLs intact', () => {
  const h = harness(); const { publicText } = h.load('vocabulary.ts');
  assert.equal(publicText('step1 → step2 / critique.peer / revise'), '调研与提案 → 实现与评测 / 质询 / 答辩修订');
  assert.match(publicText('[step1](https://example.org/step1) revise'), /\]\(https:\/\/example.org\/step1\)/);
});

const datasets = [{ name: 'clean', label: '无噪声数据', data: 'a' }, { name: 'noisy', label: '含噪声数据', data: 'b' }];

test('popup menus dismiss outside, on Escape, route changes and selection, and release listeners', async () => {
  const h = harness();
  const view = await h.mount(h.load('components/ui.tsx').PopupMenu, { className: 'project-menu' });
  let focused = false;
  const inside = {}, details = { open: true, contains: (target) => target === inside, querySelector: () => ({ focus() { focused = true; } }) };
  view.tree.ref.current = details;
  assert.equal(h.listenerCount(), 3);
  h.fireWindow('pointerdown', { target: inside }); assert.equal(details.open, true);
  h.fireWindow('pointerdown', { target: {} }); assert.equal(details.open, false);
  details.open = true; h.fireWindow('keydown', { key: 'Escape' }); assert.equal(details.open, false); assert.equal(focused, true);
  details.open = true; h.fireWindow('hashchange'); assert.equal(details.open, false);
  details.open = true;
  view.tree.props.onClickCapture({ target: { closest: (name) => name === 'a, button' ? {} : null } }); assert.equal(details.open, false);
  details.open = true;
  view.tree.props.onClickCapture({ target: { closest: (name) => name === 'summary' ? {} : null } }); assert.equal(details.open, true);
  view.unmount(); assert.equal(h.listenerCount(), 0);
});

test('subsecond and subminute durations are concise in both languages', () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang }), { formatDuration } = h.load('format.ts');
    for (const value of [0, .001, .5, .999]) assert.equal(formatDuration(value, h.t), lang === 'zh' ? '不到 1 秒' : '<1s');
    assert.equal(formatDuration(1, h.t), lang === 'zh' ? '1 秒' : '1 s');
    assert.equal(formatDuration(13.65, h.t), lang === 'zh' ? '14 秒' : '14 s');
    assert.equal(formatDuration(59.99, h.t), lang === 'zh' ? '60 秒' : '60 s');
    assert.equal(formatDuration(60, h.t), lang === 'zh' ? '1 分 0 秒' : '1 min 0 s');
    assert.equal(formatDuration(-1, h.t), '—');
  }
});

test('an object already included in an activity title is displayed once', () => {
  const { activityTitle } = harness().load('components/ActivityStream.tsx');
  const subject = 'feature engineering gradient descent stability';
  assert.equal(activityTitle({ subject }, `在 openalex 检索 ${subject}`), `在 openalex 检索 ${subject}`);
  assert.equal(activityTitle({ subject: 'A specific paper' }, '精读文献并核验引用'), '精读文献并核验引用 · A specific paper');
});

test('dataset labels resolve through project metadata, with unchanged routing keys', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang, datasets }), { datasetDisplayName, datasetText } = h.load('datasetNames.ts');
    assert.equal(datasetDisplayName('clean', datasets, h.t), lang === 'zh' ? '无噪声数据' : 'Noise-free data');
    assert.equal(datasetDisplayName('unknown', datasets, h.t), 'unknown');
    assert.equal(datasetText('验证误差 (clean) / noisy', datasets, h.t), lang === 'zh' ? '验证误差 (无噪声数据) / 含噪声数据' : '验证误差 (Noise-free data) / Noisy data');
  }
});

test('ended research groups survey, each family round and wrap-up, retaining every row', async () => {
  const items = [
    ...Array.from({ length: 6 }, (_, i) => ({ activity_id: `s${i}`, tag: 'step1.fetch', round: 'r0', label: { zh: '读取来源正文', en: 'Read source' }, subject: `Paper ${i}`, started: i + 1, seconds: 1, status: 'completed' })),
    { activity_id: 'a', tag: 'step2.implement', family: 'P00', iteration: 1, label: '实现', started: 7, seconds: 2, status: 'completed' },
    { activity_id: 'b', tag: 'step2.screen', family: 'P00', iteration: 2, label: '筛选', started: 9, seconds: 2, status: 'completed' },
    { activity_id: 'c', tag: 'step2.implement', family: 'P01', iteration: 1, label: '实现', started: 11, seconds: 2, status: 'completed' },
    { activity_id: 'd', tag: 'insights.distill', label: '收尾', started: 13, seconds: 1, status: 'completed' },
  ];
  const h = harness({ api: { request: async () => items } }), { ActivityStream, phaseGroups } = h.load('components/ActivityStream.tsx');
  const groups = phaseGroups(items); assert.equal(groups.length, 5); assert.equal(groups.flatMap((g) => g.items).length, items.length);
  const view = await h.mount(ActivityStream, { objectId: 'study', active: false });
  const phases = nodes(view.tree).filter((node) => node.props.className === 'activity-phase');
  assert.equal(phases.length, 5); assert.ok(phases.every((node) => node.props.open === false));
  assert.match(visibleText(view.html()), /已完成 10 个动作/); assert.match(view.html(), /6 个动作.*6 秒/);
  for (let i = 0; i < 6; i++) assert.match(view.html(), new RegExp(`Paper ${i}`));
  const legacy = phaseGroups([
    { activity_id: 'search', label: '检索论文与网页来源。', status: 'completed', started: 1 },
    { activity_id: 'tool', label: '执行命令', role: 'coder', status: 'completed', started: 2 },
    { activity_id: 'check', label: '构建检查', status: 'completed', started: 3 },
  ]);
  assert.equal(legacy.find((group) => group.key === 'survey:r0').items[0].activity_id, 'search');
  assert.equal(legacy.find((group) => group.key === 'implementation').items.map((item) => item.activity_id).join(','), 'tool,check');
  assert.ok(!legacy.some((group) => group.key === 'finish'));
  view.unmount();
});

test('partial answer JSON and deterministic blocks stream as Markdown', async () => {
  const h = harness({ api: { request: async () => [{ activity_id: 'answer', tag: 'director.ask', status: 'running', label: '理解指令并查阅记录', started: Date.now() / 1000, output: '{"action":"answer","args":{"facts":["reached"', answer_text: '**Final route**：达到期望' }] } });
  const { partialAnswer, ActivityStream } = h.load('components/ActivityStream.tsx');
  assert.equal(partialAnswer('{"action":"answer","args":{"text":"第一行\\n第二行'), '第一行\n第二行');
  assert.equal(partialAnswer('{"action":"answer","args":{"text":"前文\\u4e'), '前文');
  assert.equal(partialAnswer('{"action":"task","args":{"text":"private'), '');
  const view = await h.mount(ActivityStream, { objectId: 'question', active: true });
  assert.match(view.html(), /streaming-answer/); assert.match(view.html(), /<strong>Final route<\/strong>/);
  assert.doesNotMatch(visibleText(view.html()), /"facts"|"action"/); view.unmount();
});

test('dataset label substitution does not cascade into a newly displayed label', () => {
  const { datasetText } = harness().load('datasetNames.ts');
  assert.equal(datasetText('alpha beta', [{ name: 'alpha', label: 'beta data' }, { name: 'beta', label: 'Second data' }]), 'beta data Second data');
});

test('unverified free prose is hidden while a research fact answer is being selected', async () => {
  const h = harness({ api: { request: async () => [{ activity_id: 'answer', tag: 'director.ask', status: 'running', facts_only: true, label: '理解指令并查阅记录', started: Date.now() / 1000, output: '{"action":"answer","args":{"text":"Wrong outcome' }] } });
  const view = await h.mount(h.load('components/ActivityStream.tsx').ActivityStream, { objectId: 'question', active: true });
  assert.doesNotMatch(visibleText(view.html()), /Wrong outcome/);
  view.unmount();
});

test('group durations merge parallel intervals and exclude gaps between actions', () => {
  const { activitySeconds } = harness().load('components/ActivityStream.tsx');
  assert.equal(activitySeconds([{ started: 1, seconds: 4 }, { started: 2, seconds: 2 }, { started: 10, seconds: 2 }], 0, false), 6);
  assert.equal(activitySeconds([], 0, false), null);
});
