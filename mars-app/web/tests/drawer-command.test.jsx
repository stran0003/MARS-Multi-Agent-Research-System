import React from 'react';
import { act, create } from 'react-test-renderer';
import { afterEach, expect, test, vi } from 'vitest';
import { harness } from './renderHarness.mjs';

let view;
afterEach(() => act(() => { view?.unmount(); }));
const mount = async (node, options) => {
  await act(async () => { view = create(node, options); });
};
const find = props => view.root.findByProps(props);
const button = label => view.root.findAllByType('button').find(b => b.children.includes(label));
const change = (node, value) => act(() => node.props.onChange({target: {value, checked: value}}));
const content = () => JSON.stringify(view.toJSON());
const t = zh => zh;

test('drawer captures a drag across the frame, clamps, restores and resets its own width', async () => {
  const localValues = {};
  const { Drawer } = harness({realReact: true, localValues}).load('workbench/ui.tsx');
  const open = () => mount(<Drawer t={t} title="Commands" defaultWidth={680} resizeKey="command" />,
    {createNodeMock: () => ({showModal() {}, close() {}})});
  await open();
  const width = () => view.root.findByType('dialog').props.style.width;
  const handle = () => find({className: 'wb-drawer-resize'}).props;
  const setPointerCapture = vi.fn();
  expect(width()).toBe(680);
  act(() => handle().onPointerDown({currentTarget: {setPointerCapture}, pointerId: 3, button: 0, clientX: 920}));
  expect(setPointerCapture).toHaveBeenCalledWith(3);
  expect(view.root.findByType('dialog').props.className).toContain('wb-resizing');
  for (const [clientX, expected] of [[0,1472],[1550,380],[800,800]]) {
    act(() => handle().onPointerMove({pointerId: 3, clientX}));
    expect(width()).toBe(expected);
  }
  act(() => handle().onLostPointerCapture({pointerId: 3}));
  expect(localValues['mars.drawer.width.command']).toBe('800');
  act(() => view.unmount());
  await open();
  expect(width()).toBe(800);
  act(() => handle().onDoubleClick());
  expect(width()).toBe(680);
  expect(localValues).toEqual({});
});

test('study review and submission share numeric limits and document switches', async () => {
  const request = vi.fn(async () => ({data: {run_id: 'created'}}));
  const { ToolPanel } = harness({realReact: true, api: {projects: async () => ({projects: []})}, workbenchApi: {projectPath: () => '/p', request}}).load('workbench/ToolPanel.tsx');
  await mount(<ToolPanel tool="start" pid="p" t={t} open={vi.fn()} />);
  const inputs = view.root.findAllByType('input');
  change(inputs[0], 'Example');
  change(find({rows: 3}), 'Improve');
  change(find({rows: 6}), '  First  \n  \nSecond\n');
  const numbers = find({className: 'wb-study-grid'}).findAllByType('input').filter(i => i.props.type === 'number');
  expect(numbers.map(i => Number(i.props.value))).toEqual([2,3,5,3,15,9,10,20,1,30,360]);
  numbers.forEach((i, index) => {
    expect(i.props.min).toBe(1);
    change(i, String(index === 8 ? 2 : index + 4));
  });
  for (const box of inputs.filter(i => i.props.type === 'checkbox')) {
    expect(box.props.checked).toBe(true);
    change(box, false);
  }
  const submit = () => act(async () => { view.root.findByType('form').props.onSubmit({preventDefault() {}}); });
  await submit();
  expect(content()).toContain('每条路线最多演进代数');
  expect(view.root.findAllByType('p').map(p => p.children.join(''))).toContain('硬约束 · 2');
  await submit();
  expect(request.mock.calls[0][0]).toBe('/p/runs');
  expect(JSON.parse(request.mock.calls[0][1].contract_yaml)).toMatchObject({
    constraints: ['First', 'Second'],
    budget: {
      proposers: 4, routes: 5, max_iterations_per_route: 6, max_step1_rounds: 7, max_rounds: 8, max_families: 9,
      codingagent_minutes: 13, step1_minutes: 14, hours: 72, repair_turns: 4,
      screen: {steps: 10, seeds: [20260903, 20260904], margin_floor: 0},
      verify: {steps: 11, seed: 20260903, seeds: [20260903]},
    },
    external_docs: {context_sources: false, domain: false, implement: false},
    external_research: false, strategy: {continuous_evolution: false, defer_holdout: true},
  });
});

for (const entry of ['ContractCard', 'NewStudy']) {
  test(entry + ' previews the project template and fills only an empty field', async () => {
    const current = {id: 'p', config: {repo: {editable_files: ['src/example.ts']}}};
    const h = harness({realReact: true, current, api: {projects: async () => ({projects: [current]})}});
    const { ContractCard } = h.load('components/ResearchContract.tsx');
    const { ToolPanel } = h.load('workbench/ToolPanel.tsx');
    function Card() {
      const [contract, set] = React.useState({title: 'Test', objective: 'Goal', constraints: [],
        targets: {gates: []}, budget: {}, approval_mode: 'key_nodes'});
      return <ContractCard contract={contract} onChange={set} />;
    }
    const focus = vi.fn();
    await mount(entry === 'ContractCard' ? <Card /> : <ToolPanel tool="start" pid="p" t={t} />,
      {createNodeMock: () => ({focus})});
    const field = () => find({className: 'constraint-field'}).findByType('textarea');
    const template = field().props.placeholder;
    expect(template.split('\n')).toHaveLength(5);
    expect(template).toContain('仅修改项目声明');
    expect(template).toContain('src/example.ts');
    expect(field().props.value).toBe('');
    const preventDefault = vi.fn();
    const tab = (shiftKey = false) => act(() => field().props.onKeyDown({key: 'Tab', shiftKey, preventDefault}));
    tab(true);
    expect(preventDefault).not.toHaveBeenCalled();
    tab();
    expect(field().props.value).toBe(template);
    change(field(), 'Keep this');
    tab();
    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(field().props.value).toBe('Keep this');
    expect(button('Tab 补全模板')).toBeUndefined();
    change(field(), '');
    act(() => button('Tab 补全模板').props.onClick());
    expect(field().props.value).toBe(template);
    expect(focus).toHaveBeenCalled();
  });
}

test('English constraints have a four-line fallback when project metadata is unavailable', async () => {
  const { ToolPanel } = harness({realReact: true, api: {projects: async () => { throw Error('Offline'); }}})
    .load('workbench/ToolPanel.tsx');
  await mount(<ToolPanel tool="start" pid="p" t={(_, en) => en} />);
  const field = find({className: 'constraint-field'}).findByType('textarea');
  expect(field.props.placeholder.split('\n')).toHaveLength(4);
  expect(field.props.placeholder).toContain('Edit only the source files');
  act(() => button('Tab to fill template').props.onClick());
  expect(field.props.value).toBe(field.props.placeholder);
});

test('NewStudy populates primary max_worse plus compute and param gates with Tab completion', async () => {
  const request = vi.fn(async () => ({data: {run_id: 'created'}}));
  const declaration = async () => ({
    metrics: {
      primary: 'loss_db',
      fields: {
        loss_db: {better: 'lower', label: '主指标残差(dB)'},
        fwd_macs: {better: 'lower', label: '前向实乘'},
        model_params: {better: 'lower', label: '参数量'},
        sram_kib: {better: 'lower', label: 'SRAM'},
      },
    },
  });
  const apiRequest = async () => ([
    {status: 'completed', candidate: null, metrics: {loss_db: 2.3, fwd_macs: 56320, model_params: 35648}},
  ]);
  const { ToolPanel } = harness({
    realReact: true,
    api: {projects: async () => ({projects: []}), declaration, request: apiRequest},
    workbenchApi: {projectPath: () => '/p', request},
  }).load('workbench/ToolPanel.tsx');
  await mount(<ToolPanel tool="start" pid="p" t={t} open={vi.fn()} />);

  const gateRows = () => view.root.findAllByProps({className: 'wb-gate-row'});
  expect(gateRows()).toHaveLength(3);
  const thresholdInputs = () => gateRows().map(row => row.findByType('input'));
  expect(thresholdInputs().map(i => i.props.placeholder)).toEqual(['0.3', '39000', '25000']);
  expect(thresholdInputs().map(i => i.props.value)).toEqual(['', '', '']);

  const preventDefault = vi.fn();
  act(() => thresholdInputs()[0].props.onKeyDown({key: 'Tab', shiftKey: false, altKey: false, ctrlKey: false, metaKey: false, preventDefault}));
  expect(preventDefault).toHaveBeenCalledOnce();
  expect(thresholdInputs()[0].props.value).toBe('0.3');

  act(() => button('Tab 补全默认数值').props.onClick());
  expect(thresholdInputs().map(i => i.props.value)).toEqual(['0.3', '39000', '25000']);
  expect(button('Tab 补全默认数值')).toBeUndefined();

  change(thresholdInputs()[0], '0.5');
  change(view.root.findAllByType('input')[0], 'Gate study');
  change(find({rows: 3}), 'Reduce compute');
  const submit = () => act(async () => { view.root.findByType('form').props.onSubmit({preventDefault() {}}); });
  await submit();
  expect(content()).toContain('最大退化 ≤ 0.5');
  expect(content()).toContain('上限 ≤ 39000');
  expect(content()).toContain('上限 ≤ 25000');
  await submit();
  expect(JSON.parse(request.mock.calls[0][1].contract_yaml).targets.gates).toEqual([
    {metric: 'loss_db', max_worse: 0.5},
    {metric: 'fwd_macs', max: 39000},
    {metric: 'model_params', max: 25000},
  ]);
});

const record = {id: 'job-1', command: {text: 'Question'}, state: 'running', params: {}, completed_steps: []};
const answer = {...record, state: 'completed', result: {action: 'answer', args: {text: 'Response'}}};
function commands(history, options = {}, api = {}) {
  const h = harness({realReact: true, workbench: {job: async () => null}, ...options,
    api: {commands: {history, conversation: async () => ({started: 0})}, ...api}});
  const { CommandBar } = h.load('components/CommandBar.tsx');
  return (id = 'one', options) => mount(<CommandBar embedded page="run" objectId={id} runs={[{id:'one'}, {id:'two'}]} />, options);
}

test('pending research stays compact and retains edits when folded', async () => {
  const args = {title: 'Plan', objective: 'Goal', targets: {gates: []}, constraints: [], budget: {routes: 4}, approval_mode: 'key_nodes'};
  await commands(async () => [{...record, state: 'awaiting_approval', result: {action: 'research', args}}])();
  expect(content()).toContain('每轮 4 条路线');
  expect(view.root.findAllByType('fieldset')).toHaveLength(0);
  await act(async () => button('展开修改约定').props.onClick());
  const card = view.root.findByType('fieldset');
  expect(card.findAllByProps({className: 'external-papers'})).toHaveLength(1);
  expect(card.findAllByType('select').some(node => ['true', 'false'].includes(node.props.value))).toBe(false);
  const advanced = find({className: 'contract-advanced'});
  expect(advanced.props.open).toBeFalsy();
  expect(advanced.findAllByType('summary').map(node => node.children[0])).toContain('记忆配额');
  change(card.findByProps({value: 'Plan'}), 'Edited');
  act(() => button('收起修改').props.onClick());
  expect(content()).toContain('Edited');
  expect(view.root.findAllByType('fieldset')).toHaveLength(0);
});

test('Tab and click insert the project template and Enter respects composition and line breaks', async () => {
  const focus = vi.fn(), setSelectionRange = vi.fn();
  const declaration = async () => ({datasets: ['other'], default_datasets: ['sample'], metrics: {primary: 'score'}});
  await commands(async () => [], {}, {declaration})('one', {createNodeMock: node =>
    node.type === 'textarea' ? {focus, setSelectionRange} : null});
  const input = () => find({'aria-label': '输入指令'});
  const template = input().props.placeholder;
  expect(template).toMatch(/sample.*score.*ai_takeover/);
  expect(input().props.rows).toBe(3);
  const requestSubmit = vi.fn(), preventDefault = vi.fn();
  const press = (key, extra = {}) => act(() => input().props.onKeyDown({
    key, preventDefault, nativeEvent: {}, currentTarget: {form: {requestSubmit}}, ...extra,
  }));
  press('Tab');
  expect(preventDefault).toHaveBeenCalledOnce();
  expect(input().props.value).toBe(template);
  expect(button('Tab 补全模板')).toBeUndefined();
  press('Tab');
  press('Enter', {shiftKey: true});
  press('Enter', {nativeEvent: {isComposing: true}});
  expect(preventDefault).toHaveBeenCalledOnce();
  expect(requestSubmit).not.toHaveBeenCalled();
  press('Enter');
  expect(requestSubmit).toHaveBeenCalledOnce();
  change(input(), '');
  act(() => button('Tab 补全模板').props.onClick());
  expect(input().props.value).toBe(template);
  expect(focus).toHaveBeenCalledTimes(2);
  expect(setSelectionRange).toHaveBeenLastCalledWith(template.length, template.length);
});

test('missing declaration falls back to generic English template fields', async () => {
  await commands(async () => [], {lang: 'en'}, {declaration: async () => { throw Error('offline'); }})();
  expect(view.root.findByType('textarea').props.placeholder).toMatch(/<dataset>.*<primary metric>/);
});

test('empty study offers prompts and project history, restoring scope and separate drafts after remount', async () => {
  const values = new Map();
  const sessionStorage = {getItem: key => values.get(key) ?? null, setItem: (key, v) => values.set(key, v), removeItem: key => values.delete(key)};
  const open = commands(async scope => scope ? [] : [answer], {sessionStorage});
  await open();
  const input = () => find({'aria-label': '输入指令'});
  const target = () => find({className: 'dialogue-target'});
  expect(content()).toContain('项目级对话中有 1 条历史记录');
  act(() => button('总结当前进展与停止原因').props.onClick());
  expect(input().props.value).toBe('总结当前进展与停止原因');
  await act(async () => button('切换到项目级对话').props.onClick());
  expect(input().props.value).toBe('');
  change(input(), 'Project draft');
  act(() => view.unmount());
  await open('two');
  expect(target().props.value).toBe('');
  expect(input().props.value).toBe('Project draft');
  expect(content()).toContain('Response');
  change(target(), 'one');
  expect(input().props.value).toBe('总结当前进展与停止原因');
  act(() => view.unmount());
  await open('two');
  expect(target().props.value).toBe('one');
});

test.each(['queued','running','waiting_model'])('%s turns poll in two seconds until answered', async state => {
  const history = vi.fn().mockResolvedValueOnce([{...record, state}]).mockResolvedValue([answer]);
  const setTimeout = vi.fn();
  await commands(history, {timers: {setTimeout}})();
  expect(content()).toContain('主控正在处理中');
  const [poll, delay] = setTimeout.mock.calls.find(([, ms]) => ms === 2000);
  expect(delay).toBe(2000);
  await act(poll);
  expect(content()).toContain('Response');
  expect(content()).not.toContain('主控正在处理中');
  expect(setTimeout.mock.calls.at(-1)[1]).toBe(5000);
});

test('one click refreshes stale minutes, requests a contract and explains disabled launch', async () => {
  const discussion = {id: 'd', status: 'open', turns: [{text: 'Plan'}]};
  const draftMinutes = vi.fn(async () => ({...discussion, status: 'draft', minutes: {goals_constraints: ['Goal'], open_questions: []}}));
  const issue = vi.fn(async () => ({job_id: 'job-2', action: 'research', args: {objective: 'Goal', targets: {gates: []}}}));
  const history = async () => [];
  await commands(history, {execution: {ready: false}}, {
    commands: {history, issue}, discussionCurrent: async () => discussion, draftMinutes,
  })();
  await act(async () => button('由主控补全细节并生成启动方案').props.onClick());
  expect(draftMinutes).toHaveBeenCalledWith('d');
  expect(issue.mock.calls[0][1].minutes_preview.minutes.goals_constraints).toEqual(['Goal']);
  expect(button('启动研究').props.disabled).toBe(true);
  expect(content()).toContain('执行环境未就绪');
  change(view.root.findAllByType('input').find(i => String(i.props.value).startsWith('research-')), '  ');
  expect(content()).toContain('请填写运行 ID');
});

test('legacy contracts use defaults for omitted limits and preserve explicit values', () => {
  const { researchBudgetValue } = harness().load('components/ResearchContract.tsx');
  for (const [key, value] of Object.entries({proposers: 2, routes: 3, max_iterations_per_route: 5, max_step1_rounds: 3})) {
    expect(researchBudgetValue({}, key)).toBe(value);
    expect(researchBudgetValue({[key]: 7}, key)).toBe(7);
  }
});

vi.mock('../src/components/Confirm', () => ({ConfirmProvider: React.Fragment}));
vi.mock('../src/components/CommandBar', () => ({}));
vi.mock('../src/pages/Projects', () => ({}));
vi.mock('../src/pages/Reports', () => ({}));
vi.mock('../src/pages/Models', () => ({}));
vi.mock('../src/prefs', () => ({useT: () => t}));
vi.mock('../src/api', () => ({}));
vi.mock('../src/projects', async importOriginal => ({
  ...await importOriginal(), ProjectProvider: React.Fragment, useProjects: vi.fn(),
}));

test.each([
  ['current', 'query', '{', 'current'],
  [undefined, 'query', '{', 'query'],
  [undefined, '', '"stored"', 'stored'],
  [undefined, '', '{', undefined],
])('launch bridges the project and decoded study to the parent (%s, %s, %s)', async (id, pid, raw, expected) => {
  vi.resetModules();
  const postMessage = vi.fn();
  const events = new EventTarget();
  const location = {search: '?pid=' + pid, hash: '#/runs/new%2D1', origin: 'http://localhost'};
  vi.stubGlobal('window', Object.assign(events, {parent: {postMessage}}));
  vi.stubGlobal('location', location);
  vi.stubGlobal('localStorage', {getItem: () => raw});
  try {
    const {useProjects} = await import('../src/projects');
    useProjects.mockReturnValue({current: {id}});
    const {default: AppTools} = await import('../src/AppTools');
    await mount(<AppTools />);
    events.dispatchEvent(new Event('hashchange'));
    expect(postMessage).toHaveBeenCalledWith({type: 'mars:open', pid: expected, rid: 'new-1'}, location.origin);
  } finally {
    act(() => view?.unmount());
    vi.unstubAllGlobals();
  }
});
