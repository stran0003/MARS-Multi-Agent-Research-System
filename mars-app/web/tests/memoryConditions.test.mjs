import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes } from './renderHarness.mjs';

const row = {
  id: 'M-1', title: 'P00', body: 'Seed 5 · MSE < 0.5', matched: ['mse', 'Seed 5'],
  kind: 'record', source: 'run-A', gaps: [],
};
const empty = { used: 0, text: '', selected: [], alternatives: [], skipped: [], package: {} };
const find = (view, type, key, value) => nodes(view.tree).find(node =>
  node.type === type && (!key || node.props[key] === value));
const change = async (view, node, value) => {
  node.props.onChange({ target: { value } });
  await view.update();
};
const search = async (view, query) => {
  await change(view, find(view, 'input', 'type', 'search'), query);
  find(view, 'form').props.onSubmit({ preventDefault() {} });
  await view.update();
};
const panel = h => h.mount(h.load('components/MemoryConditionWorkbench.tsx').MemoryConditionWorkbench);
const action = (view, id) => {
  const card = nodes(view.tree).find(node => node.props?.row?.id === id);
  return nodes(card.type(card.props)).find(node => node.type === 'button');
};

test('memory screening shares the active project transport and sends only review fields', async () => {
  const calls = [];
  const h = harness({ transport: async (path, init) => {
    calls.push([path, init.method, init.headers.get('X-Mars-Project'), JSON.parse(init.body)]);
    return Response.json(empty);
  } });
  h.load('api.ts').setApiProject('project-2');
  const view = await panel(h);
  await search(view, '  method-X  ');
  assert.deepEqual(calls, [['/api/memory/screen', 'POST', 'project-2', {
    query: 'method-X', budget: 800, stage: 'proposal', include_ids: [], exclude_ids: [],
  }]]);
  view.unmount();
});

test('browse remains mounted when the condition view is opened', async () => {
  const h = harness();
  const view = await h.mount(h.load('components/MemoryView.tsx').MemoryView);
  find(view, 'button', 'children', '条件核对').props.onClick();
  await view.update();
  assert.equal(find(view, 'div', 'className', 'stack memory-view').props.hidden, true);
  for (const name of ['MemoryConditionWorkbench', 'MemoryQuotas', 'MemoryImport']) {
    assert.ok(nodes(view.tree).some(node => node.type?.name === name));
  }
  view.unmount();
});

test('review alternatives, copy server text, then remove and restore evidence', async () => {
  const calls = [], copied = [];
  const h = harness({ lang: 'en', clipboard: { writeText: async text => copied.push(text) }, workbench: {
    screenMemory: async criteria => {
      calls.push(criteria);
      if (criteria.exclude_ids.length) return { ...empty, skipped: [{ ...row, reason: 'excluded' }] };
      if (criteria.include_ids.length) return {
        ...empty, selected: [{ ...row, reason: 'manual' }], text: 'x'.repeat(200), used: 200,
      };
      return { ...empty, alternatives: [{ ...row, reason: 'alternative' }] };
    },
  } });
  const view = await panel(h);
  await search(view, 'loss');
  assert.match(view.html(), /Insufficient evidence/);
  assert.match(view.html(), /<mark>MSE<\/mark> &lt; 0.5/);
  assert.equal(nodes(view.tree).filter(node => node.type === 'button' && node.props.disabled).length, 3);
  assert.equal(action(view, row.id).props.children, 'Add');
  action(view, row.id).props.onClick();
  await view.update();
  assert.match(view.html(), /200 \/ 800 characters · 25%/);
  const copy = nodes(view.tree).find(node => node.type === 'button' && node.props.children.includes('Copy'));
  await copy.props.onClick();
  assert.deepEqual(copied, ['x'.repeat(200)]);
  action(view, row.id).props.onClick();
  await view.update();
  const details = find(view, 'details');
  details.props.onToggle({ currentTarget: { open: true } });
  await view.update();
  assert.match(view.html(), /Removed manually/);
  assert.equal(action(view, row.id).props.children, 'Restore');
  action(view, row.id).props.onClick();
  await view.update();
  await change(view, find(view, 'select'), 'summary');
  assert.equal(calls.at(-1).stage, 'summary');
  assert.deepEqual([...calls.at(-1).include_ids], [row.id]);
  assert.deepEqual([...calls.at(-1).exclude_ids], []);
  await search(view, 'new topic');
  assert.deepEqual([...calls.at(-1).include_ids], []);
  view.unmount();
});

test('hard conflicts stay excluded and conflicting criteria can be switched in one click', async () => {
  const calls = [];
  const h = harness({ workbench: { screenMemory: async criteria => {
    calls.push(criteria);
    const variants = ['A', 'B'].map(id => ({ ...row, id, conflict_ids: ['A', 'B'], reason: 'criterion_conflict' }));
    return { ...empty, skipped: [
      ...variants.filter(item => !criteria.include_ids.includes(item.id)),
      { ...row, id: 'C', reason: 'version_conflict', gaps: ['v2'] },
    ] };
  } } });
  const view = await panel(h);
  await search(view, 'threshold');
  find(view, 'details').props.onToggle({ currentTarget: { open: true } });
  await view.update();
  assert.match(view.html(), /版本冲突 · v2/);
  assert.equal(action(view, 'C'), undefined);
  for (const id of ['A', 'B']) {
    action(view, id).props.onClick();
    await view.update();
    assert.deepEqual([...calls.at(-1).include_ids], [id]);
  }
  view.unmount();
});

test('late responses cannot replace the current preview, invalid budgets disable all exports', async () => {
  const pending = [];
  const h = harness({ workbench: { screenMemory: () => new Promise(resolve => pending.push(resolve)) } });
  const view = await panel(h);
  await search(view, 'old');
  await search(view, 'new');
  pending[1]({ ...empty, text: 'current answer', used: 14 });
  pending[0]({ ...empty, text: 'stale answer', used: 12 });
  await view.update();
  assert.match(view.html(), /current answer/);
  assert.doesNotMatch(view.html(), /stale answer/);
  for (const invalid of ['', '0', '1.5', '100001']) {
    await change(view, find(view, 'input', 'type', 'number'), invalid);
    assert.doesNotMatch(view.html(), /current answer/);
    assert.ok(nodes(view.tree).filter(node => node.type === 'button').every(node => node.props.disabled));
  }
  assert.equal(pending.length, 2);
  view.unmount();
});

test('an oversized manual pick stays removable with no preview, long sources and no title', async () => {
  const candidate = { ...row, id: 'R' + 'a'.repeat(32), source: 'run/'.repeat(80), title: '', kind: 'insight' };
  const calls = [];
  const h = harness({ workbench: { screenMemory: async criteria => {
    calls.push(criteria);
    if (criteria.include_ids.length) return { ...empty, skipped: [{ ...candidate, reason: 'over_budget' }] };
    return { ...empty, alternatives: [{ ...candidate, reason: 'alternative' }] };
  } } });
  const view = await panel(h);
  await change(view, find(view, 'input', 'type', 'number'), '1');
  await search(view, 'query');
  action(view, candidate.id).props.onClick();
  await view.update();
  assert.match(view.html(), /超出预算/);
  assert.equal(nodes(view.tree).filter(node => node.type === 'button' && node.props.disabled).length, 3);
  find(view, 'details').props.onToggle({ currentTarget: { open: true } });
  await view.update();
  assert.ok(view.html().includes(candidate.source));
  assert.equal(action(view, candidate.id).props['aria-label'], '移出 ' + candidate.id);
  action(view, candidate.id).props.onClick();
  await view.update();
  assert.deepEqual([...calls.at(-1).exclude_ids], [candidate.id]);
  assert.deepEqual([...calls.at(-1).include_ids], []);
  view.unmount();
});

test('overlapping highlights retain original text and exports contain only the server stage package', () => {
  const { highlightParts, stageFile } = harness().load('memoryConditions.ts');
  const parts = highlightParts('P00 切分5，MSE < 1', ['p00', '切分', '分5', 'mse', '']);
  assert.deepEqual(Array.from(parts.filter(part => part.hit), part => part.text), ['P00', '切分5', 'MSE']);
  assert.equal(stageFile(empty, 'md'), null);
  const result = { ...empty, stage: 'validation', text: '# Trial\n< 1', package: { references: [row.id] } };
  assert.deepEqual(JSON.parse(stageFile(result, 'json').content), result.package);
  const markdown = stageFile(result, 'md');
  assert.equal(markdown.name, 'mars-memory-validation.md');
  assert.equal(markdown.content, result.text);
});
