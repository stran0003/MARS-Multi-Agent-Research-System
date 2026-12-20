import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes } from './renderHarness.mjs';

const h = harness();
const model = h.load('workbench/views/memory/model.ts');
const { Results } = h.load('workbench/views/memory/Results.tsx');
const criteria = { query: 'alpha', stage: 'proposal', budget: 800, include_ids: [], exclude_ids: [] };
const t = (zh) => zh;

test('memory screening preserves overlapping literal hits and source text', () => {
  const parts = model.highlightParts('test ABaba+ [a]', 'aba');
  assert.equal(parts.filter(x => x.hit).length, 1);
  assert.equal(parts.find(x => x.hit).text, 'ABaba');
  assert.equal(parts.map(x => x.text).join(''), 'test ABaba+ [a]');
  assert.ok(model.validBudget(0));
  assert.ok(model.validBudget(100000));
  for (const n of [-1, 1.5, 100001, NaN]) assert.equal(model.validBudget(n), false);
});

test('manual selection is reversible, mutually exclusive and does not mutate the submitted criteria', () => {
  const added = model.selectEntry(criteria, 'a', 'add');
  const removed = model.selectEntry(added, 'a', 'remove');
  const restored = model.selectEntry(removed, 'a', 'restore');
  assert.equal(added.include_ids.join(), 'a');
  assert.equal(removed.include_ids.length, 0);
  assert.equal(removed.exclude_ids.join(), 'a');
  assert.equal(restored.exclude_ids.length, 0);
  assert.equal(restored.include_ids.length, 0);
  assert.equal(criteria.include_ids.length, 0);
});

test('preview uses backend character coordinates, retains embedded identifiers, and leaves export unchanged', () => {
  const text = '[a] 🧪证据\n\n[b] [a] 参考';
  const result = {
    selected: [{ id: 'a' }, { id: 'b' }],
    package: { references: [{ start: 0, end: 7 }, { start: 9, end: 19 }] },
    text,
  };
  assert.deepEqual(Array.from(model.previewBlocks(result)), ['🧪证据', '[a] 参考']);
  assert.equal(result.text, text);
});

test('selected records show keyword hits, two alternatives and collapsed skipped reasons', async () => {
  const result = {
    selected: [{ id: 'original', reason: 'matched' }],
    alternatives: ['A', 'B', 'C'].map(id => ({ id, reason: 'partial_match' })),
    skipped: [{ id: 'D', reason: 'condition_mismatch', gaps: ['seed'] }],
    text: '[original] Alpha',
    package: { references: [{ start: 0, end: 16 }] },
  };
  const entries = ['original', 'A', 'B', 'C', 'D'].map(id =>
    ({ id, title: 'Record ' + id, kind: 'experiment', body: 'Alpha' }));
  let selected;
  const ui = await h.mount(Results, { entries, criteria, result, t, pending: false, select: next => { selected = next; } });
  const html = ui.html();
  assert.match(html, /<mark>Alpha<\/mark>/);
  assert.match(html, /跳过原因/);
  assert.doesNotMatch(html, /Record [CD]|\[original\]/);
  const controls = nodes(ui.tree).filter(el => el.props?.['aria-label']?.startsWith('补入'));
  assert.equal(controls.length, 2);
  controls[0].props.onClick();
  assert.equal(selected.include_ids.join(), 'A');
  nodes(ui.tree).find(el => el.type === 'details').props.onToggle({ currentTarget: { open: true } });
  await ui.update();
  assert.match(ui.html(), /条件或阶段不符 · seed/);
  ui.unmount();
});
