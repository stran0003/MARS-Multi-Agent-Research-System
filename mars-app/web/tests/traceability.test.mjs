import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, visibleText } from './renderHarness.mjs';

const focus = { route: 'A', iteration: 2 };
const pair = { baseline: { loss: 0.25 }, candidate: { loss: 0.5 }, delta: { loss: 0.25 } };
const score = {
  stage: 'verify', dataset: 'images', steps: 500, candidate: 'A-i2-repair1', pairing: 'matched',
  pairs: [{ seed: 41, ...pair }], medians: pair,
};
const proposal = {
  id: 'p1', round: 1, original_title: 'Original idea', title: 'Revised idea', reviewed: true, selected: true,
  draft_citations: [{ id: 'card1', kind: 'paper', source: 'paper1', use: 'Weight schedule' }],
};
const data = {
  run_id: 'demo',
  proposals: [{ ...proposal, round: 0, title: 'Earlier round' }, proposal],
  papers: [{ round: 0, id: 'paper1', title: 'Earlier source' }, { round: 1, id: 'paper1', title: 'Paired source' }],
  candidates: [
    { id: 'A-i1', family: 'A', iteration: 1, commit: 'aaaaaaa' },
    { id: score.candidate, family: 'A', iteration: 2, origin: { id: 'p1', round: 1 }, repairs: 1, commit: 'bbbbbbb',
      attempts: [{ candidate: 'A-i2', commit: 'ccccccc', check: 'consistency' }] },
    { id: 'B-i2', family: 'B', iteration: 2, commit: 'ddddddd' },
  ],
  scores: [score, { ...score, candidate: 'B-i2', dataset: 'other' }],
};

test('replay follows the exact round, proposal, source and rejected commit in both languages', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const trace = h.load('payload.ts').normalizePayload('/api/runs/demo/traceability', data);
    const panel = await h.mount(h.load('components/TraceabilityPanel.tsx').TraceabilityPanel, { data: trace, focus });
    const text = visibleText(panel.html());
    assert.match(text, /Original idea.*Paired source.*Weight schedule.*Revised idea.*ccccccc.*bbbbbbb/);
    assert.doesNotMatch(text, /Earlier|aaaaaaa|ddddddd|other/);
    assert.match(text, lang === 'zh' ? /预检退回.*修复后提交.*逐种子配对实测/ : /Precheck failed.*Repaired commit.*Paired measurements/);
    assert.match(text, /images.*500.*loss.*41.*0\.25.*0\.5.*\+0\.25/);
    assert.match(text, lang === 'zh' ? /中位数.*\+0\.25/ : /Median.*\+0\.25/);
    await panel.update({ data: trace, focus: { ...focus, iteration: 1 } });
    assert.match(panel.html(), /aaaaaaa/);
    assert.doesNotMatch(panel.html(), /Revised idea|bbbbbbb|ccccccc|images/);
    await panel.update({ data: trace, focus, research: { round: 'r0', focus: 'p1' } });
    assert.match(panel.html(), /Earlier source.*Earlier round/);
    assert.doesNotMatch(panel.html(), /Paired source|bbbbbbb|images/);
  }
});

test('unpaired rows never render deltas, even if a stale payload supplies them', async () => {
  const h = harness();
  const trace = h.load('payload.ts').normalizePayload('/api/runs/demo/traceability', {
    ...data, scores: [{ ...score, pairing: 'conflict' }, { ...score, stage: 'screen', pairing: 'unknown' }],
  });
  const panel = await h.mount(h.load('components/TraceabilityPanel.tsx').TraceabilityPanel, { data: trace, focus });
  assert.match(panel.html(), /评测条件或记录不一致.*配对实测记录不足/);
  assert.doesNotMatch(panel.html(), /<table|\+0\.25|中位数/);
});

test('traceability reads the encoded run path and tolerates empty artifacts', async () => {
  const h = harness({ transport: async (path, options) => {
    assert.equal(path, '/api/runs/run%20id/traceability');
    assert.equal(options?.method ?? 'GET', 'GET');
    return new Response('{}', { headers: { 'content-type': 'application/json' } });
  } });
  const trace = await h.load('api.ts').api.traceability('run id');
  const panel = await h.mount(h.load('components/TraceabilityPanel.tsx').TraceabilityPanel, { data: trace, focus });
  assert.match(panel.html(), /本轮暂无可核实的溯源记录/);
  await panel.update({ error: 'trace unavailable', data: null, focus });
  assert.match(panel.html(), /trace unavailable/);
});

test('zero requested steps means a full budget, including the English label', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const trace = h.load('payload.ts').normalizePayload('/api/runs/demo/traceability', {
      ...data, scores: [{ ...score, steps: 0 }],
    });
    const panel = await h.mount(h.load('components/TraceabilityPanel.tsx').TraceabilityPanel, { data: trace, focus });
    assert.match(visibleText(panel.html()), lang === 'zh' ? /完整预算/ : /full budget/);
  }
});
