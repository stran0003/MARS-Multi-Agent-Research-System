import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';

const contract = { title: 'Synthetic study', objective: 'Improve loss', constraints: [],
  targets: { gates: [{ metric: 'loss', max_worse: -1, acceptable: -.8 }] },
  budget: { research_sources: 6 }, approval_mode: 'key_nodes' };

test('contract review defaults, zero-source policy and unknown field names survive normalization', () => {
  const { reviewContract, normalizeContract } = harness().load('payload.ts');
  assert.equal(reviewContract(contract).external_research, true);
  assert.equal(reviewContract({ ...contract, external_research: false }).external_research, false);
  assert.equal(reviewContract({ ...contract, budget: { research_sources: 0 } }).external_research, false);
  assert.equal(reviewContract({ ...contract, external_research: true }, false).external_research, false);
  const unknown = normalizeContract({ ...contract, offline_mode: true, imaginary_budget: 12 });
  assert.deepEqual(Array.from(reviewContract(unknown).unrecognized_fields), ['imaginary_budget', 'offline_mode']);
  assert.equal(unknown.offline_mode, true);
});

test('editable and pending contract cards show bilingual access and unrecognized-field warnings', async () => {
  for (const lang of ['zh', 'en']) {
    for (const disabled of [false, true]) {
      const h = harness({ lang, api: { declaration: async () => ({ datasets: [], external_research: false }) } });
      const changes = [];
      const view = await h.mount(h.load('components/ResearchContract.tsx').ContractCard,
        { contract: { ...contract, external_research: true, offline_mode: true }, onChange: (value) => changes.push(value), disabled });
      const text = visibleText(view.html());
      assert.ok(text.includes(h.t('外部调研：关闭')));
      assert.ok(text.includes(h.t('项目已禁止外部调研，约定开启无效')));
      assert.ok(text.includes(`offline_mode · ${h.t('未识别、不会生效')}`));
      const control = nodes(view.tree).find(node => node.type?.name === 'ExternalPapers');
      assert.equal(control.props.disabled, true);
      assert.equal(control.props.value, undefined);
      assert.equal(changes.length, 0);
    }
  }
});

test('a project restriction is explained even if the draft already opted out', async () => {
  const h = harness({ api: { declaration: async () => ({ datasets: [], external_research: false }) } });
  const view = await h.mount(h.load('components/ResearchContract.tsx').ContractCard,
    { contract: { ...contract, external_research: false }, onChange() {} });
  assert.ok(visibleText(view.html()).includes('项目已禁止外部调研'));
});

test('the access switch edits a boolean and zero remains selectable in the source budget', async () => {
  const h = harness({ api: { declaration: async () => ({ datasets: [], external_research: true }) } });
  let changed;
  const view = await h.mount(h.load('components/ResearchContract.tsx').ContractCard,
    { contract, onChange: (value) => { changed = value; } });
  const control = nodes(view.tree).find(node => node.type?.name === 'ExternalPapers');
  assert.equal(control.props.value, 'model');
  control.props.onChange(4);
  assert.equal(changed.external_papers, 4);
  assert.equal(changed.external_research, true);
  control.props.onChange(undefined);
  assert.equal(changed.external_papers, undefined);
  assert.equal(changed.external_research, false);
  const budget = nodes(view.tree).find((node) => node.type === 'input' && node.props.value === 6);
  assert.equal(budget.props.min, 0);
  budget.props.onChange({ target: { value: '0' } });
  assert.equal(changed.budget.research_sources, 0);
});

test('task confirmations show the effective access state in both languages', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const review = { external_research: false, project_external_research: false, unrecognized_fields: ['offline_mode'] };
    const confirmation = await h.mount(h.load('components/CommandBar.tsx').TaskConfirmation,
      { plan: { operation: 'survey', params: {}, contract_review: review }, onConfirm() {} });
    const text = visibleText(confirmation.html());
    assert.ok(text.includes(h.t('外部调研：关闭')));
    assert.ok(text.includes(`offline_mode · ${h.t('未识别、不会生效')}`));
  }
});

test('a project restriction is only flagged when the contract itself asks for external research', async () => {
  const h = harness();
  const { reviewContract } = h.load('payload.ts');
  assert.deepEqual(Array.from(reviewContract({ ...contract, id: 'task-id' }).unrecognized_fields), []);
  assert.equal(reviewContract({ ...contract, external_research: false }, false).requested_external_research, false);
  const { ResearchAccess } = h.load('components/ResearchContract.tsx');
  const quiet = await h.mount(ResearchAccess, { review: { external_research: false, project_external_research: false, requested_external_research: false, unrecognized_fields: [] } });
  assert.ok(!visibleText(quiet.html()).includes(h.t('项目已禁止外部调研，约定开启无效')));
  const flagged = await h.mount(ResearchAccess, { review: { external_research: false, project_external_research: false, requested_external_research: true, unrecognized_fields: [] } });
  assert.ok(visibleText(flagged.html()).includes(h.t('项目已禁止外部调研，约定开启无效')));
});

test('external paper selection keeps zero, model choice and automatic policy distinct', async () => {
  const h = harness();
  const { ExternalPapers, paperContract } = h.load('components/ResearchContract.tsx');
  const { reviewContract } = h.load('payload.ts');
  const changes = [];
  const view = await h.mount(ExternalPapers, { value: 'model', onChange: v => changes.push(v) });
  const inputs = nodes(view.tree).filter(n => n.type === 'input');
  assert.equal(inputs[1].props.value, '');
  for (const raw of ['10', '0', '', '-1', '1.2']) inputs[1].props.onChange({target:{value:raw}});
  inputs[0].props.onChange({target:{checked:false}});
  inputs[0].props.onChange({target:{checked:true}});
  assert.deepEqual(changes, [10, 0, 'model', undefined, 'model']);
  for (const value of changes) {
    const spec = paperContract(contract, value);
    assert.equal(spec.external_papers, value);
    assert.equal(reviewContract(spec).external_research, value !== 0);
    assert.deepEqual(Array.from(reviewContract(spec).unrecognized_fields), []);
  }
});

test('percentage contracts use percent values without changing saved ratios', async () => {
  const gate = { metric: 'score', max_worse: -.2, acceptable: -.16, relative: true, values: [-.21] };
  const contract = { title: 'Measured goal', objective: 'Reduce error', constraints: [], targets: { gates: [gate] }, budget: { evaluations: 10 }, approval_mode: 'key_nodes' };
  const h = harness({ api: { declaration: async () => ({ datasets: [] }) } });
  const view = await h.mount(h.load('components/ResearchContract.tsx').ContractCard, { contract, onChange() {} });
  const html = view.html();
  assert.ok(html.includes('value="20"') && html.includes('value="16"') && html.includes('%'));
  assert.equal(gate.max_worse, -.2);
});

test('draft card renders editable goals, acceptable values, checks, budgets and approval in both languages', async () => {
  for (const [lang, labels] of [['zh', ['研究约定草稿', '可接受值', '审批方式']], ['en', ['Research contract draft', 'Acceptable value', 'Approval mode']]]) {
    const contract = { title: 'Editable goal', objective: 'Improve score', constraints: ['Only model.py'],
      targets: { gates: [{ metric: 'score', direction: 'higher', max_worse: -2, acceptable: -1.6 }], checks: [{ check: 'shape', field: 'count', max: 4, stop: true }] },
      budget: { hours: 24, evaluations: 9, tokens: 3000 }, approval_mode: 'key_nodes' };
    const h = harness({ lang, api: { declaration: async () => ({ datasets: [] }) } });
    const view = await h.mount(h.load('components/ResearchContract.tsx').ContractCard, { contract, onChange() {} });
    const html = view.html();
    labels.forEach((label) => assert.ok(html.includes(label)));
    ['value="1.6"', 'value="24"', 'value="9"', 'value="3000"', 'value="count"', 'value="4"', 'key_nodes', 'stepwise', 'ai_takeover'].forEach((value) => assert.ok(html.includes(value), value));
    assert.ok(!html.includes('门槛由程序') && !html.includes('Step1 结束后'));
  }
});

test('inheritance differences render without explanatory copy', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang, api: { declaration: async () => ({ datasets: [], default_datasets: [] }) } });
    const card = await h.mount(h.load('components/ResearchContract.tsx').ContractCard, {
      contract: { title: 'Synthetic', objective: 'Local goal', constraints: [], targets: { gates: [] }, budget: {},
        inheritance: { source: 'runs/previous/contract.yaml', source_hash: 'hash', changes: [{ field: 'budget.hours', before: 1, after: 2 }] } }, onChange() {},
    });
    const text = visibleText(card.html());
    assert.ok(text.includes(h.t('约定差异')) && text.includes('budget.hours'));
    assert.ok(text.includes('runs/previous/contract.yaml'));
  }
});

test('minutes summarize requirements and open questions while keeping the transcript', async () => {
  const sections = ['goals_constraints', 'hypotheses', 'directions', 'refuted_directions', 'search_space', 'ablation_plan', 'open_questions'];
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang, api: { discussionRead: async () => ({ id: 'discussion-test', status: 'draft', turns: [{ text: 'First question', response: { args: { text: 'Evidence response' } } }],
      minutes: Object.fromEntries(sections.map((name) => [name, ['Synthetic ' + name]])) }) } });
    const view = await h.mount(h.load('components/Discussion.tsx').Discussion, { id: 'discussion-test', onConfirmed() {} });
    const text = visibleText(view.html());
    assert.ok(text.includes('First question') && text.includes('Evidence response'));
    assert.equal((view.html().match(/type="checkbox"/g) ?? []).length, 0);
    for (const name of sections) assert.equal(view.html().includes('Synthetic ' + name), ['goals_constraints', 'open_questions'].includes(name));
    assert.match(view.html(), /<button(?![^>]*disabled)[^>]*>[^<]*(?:确认纪要|Confirm minutes)/);
  }
});

test('pretest states, numeric readings and legacy absence render in both languages', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const component = h.load('components/PretestResult.tsx');
    for (const [status, label] of [['passed', '小测通过'], ['repaired', '修复后通过'], ['failed', '小测未过']]) {
      const view = await h.mount(component.PretestResult, { test: { status, passed: status !== 'failed', improvement: 0.25 } });
      const text = visibleText(view.html());
      assert.ok(text.includes(h.t(label)));
      assert.match(text, /0.25/);
    }
    assert.equal(component.pretestLabel(null), '—');
  }
});

test('the default proposal budget is 45 minutes', () => {
  const { researchBudgetValue } = harness().load('components/ResearchContract.tsx');
  assert.equal(researchBudgetValue({}, 'step1_minutes'), 45);
});
