import assert from 'node:assert/strict';
import test from 'node:test';
import { createElement as el } from 'react';
import { act, create } from 'react-test-renderer';
import { harness } from './renderHarness.mjs';

const t = zh => zh;
const text = node => typeof node === 'string' ? node : node.children.map(text).join('');
const button = (app, label) => app.root.findAllByType('button').find(node => text(node) === label);

test('study deletion is protected, tied to the displayed run, and requires a second click', async () => {
  const calls = [];
  let view, deleted = 0, refreshed = 0;
  const workbenchApi = harness({realReact: true, transport: async (path, options) => {
    calls.push([options.method, path, options.body]);
    if (calls.length === 1) return Response.json({data: {detail: '该研究正在运行中'}}, {status: 409});
    return Response.json({data: {project_id: 'p', run_id: 'b', deleted: true}});
  }}).load('workbench/api.ts');
  const { ToolPanel } = harness({realReact: true, workbenchApi}).load('workbench/ToolPanel.tsx');
  const panel = (state, extra = {}) => el(ToolPanel, {
    pid: 'p', rid: 'a', tool: 'control', run: {state, title: 'Study'}, readOnly: false, t,
    navigate: next => { view = next; }, onDeleted: () => deleted++, refresh: () => refreshed++, ...extra,
  });
  let app;
  act(() => { app = create(panel('completed', {readOnly: true})); });
  assert.equal(button(app, '删除研究'), undefined);
  act(() => app.update(panel('running')));
  assert.ok(button(app, '删除研究').props.disabled);
  assert.match(text(app.root), /请先暂停并中断运行后再删除/);
  act(() => app.update(panel('awaiting_approval', {run: {state: 'awaiting_approval', running: true, approval: {id: 'p'}}})));
  assert.ok(button(app, '删除研究').props.disabled);
  for (const state of ['paused', 'failed', 'completed', 'awaiting_approval']) {
    act(() => app.update(panel(state)));
    assert.equal(button(app, '删除研究').props.disabled, false);
  }
  await act(async () => button(app, '删除研究').props.onClick());
  assert.match(text(app.root.findByProps({role: 'alert'})), /将永久删除本次研究记录与中间产物，不会影响项目源码与数据集，删除后不可恢复/);
  act(() => button(app, '取消').props.onClick());
  assert.equal(button(app, '确认删除研究'), undefined);
  await act(async () => button(app, '删除研究').props.onClick());
  act(() => app.update(panel('awaiting_approval', {rid: 'b'})));
  assert.equal(button(app, '确认删除研究'), undefined);
  await act(async () => button(app, '删除研究').props.onClick());
  assert.equal(calls.length, 0);
  await act(async () => button(app, '确认删除研究').props.onClick());
  assert.match(text(app.root), /该研究正在运行中/);
  assert.deepEqual([view, deleted, refreshed], [undefined, 0, 1]);
  act(() => app.update(panel('completed', {rid: 'b', t: (_, en) => en})));
  await act(async () => button(app, 'Delete study').props.onClick());
  assert.match(text(app.root), /cannot be undone/);
  await act(async () => button(app, 'Confirm deletion').props.onClick());
  assert.deepEqual(calls, Array(2).fill(['DELETE', '/v1/projects/p/runs/b', undefined]));
  assert.deepEqual([view, deleted, refreshed], ['system', 1, 1]);
  act(() => app.unmount());
});

test('a failed view reports both stacks, supports retry and recovers on navigation', async ctx => {
  const copied = [];
  const h = harness({realReact: true, clipboard: {writeText: async value => copied.push(value)}});
  const { ViewErrorBoundary } = h.load('workbench/ErrorBoundary.tsx');
  let broken = true;
  function BrokenView() {
    if (broken) throw new TypeError('invalid record');
    return el('h1', null, 'ok');
  }
  const view = (resetKey, viewName) => el(ViewErrorBoundary, {resetKey, viewName, t}, el(BrokenView));
  ctx.mock.method(console, 'error', () => {}); // React logs caught render errors in development.
  let app;
  act(() => { app = create(view('proposals', '提案')); });
  const card = app.root.findByProps({role: 'alert'});
  assert.match(text(card.findByType('h2')), /提案/);
  assert.equal(text(card.findByType('p')), 'TypeError: invalid record');
  const stack = text(card.findByType('details').findByType('pre'));
  assert.match(stack, /at BrokenView .*v2-diagnostics\.test\.mjs/);
  assert.match(stack, /组件栈[\s\S]*BrokenView[\s\S]*ViewErrorBoundary/);
  await act(async () => button(app, '复制诊断信息').props.onClick());
  assert.equal(copied[0], '提案\n' + stack);

  broken = false;
  act(() => button(app, '重试').props.onClick());
  assert.equal(text(app.root), 'ok');
  broken = true;
  act(() => app.update(view('proposals', '提案')));
  broken = false;
  act(() => app.update(view('proposals', '提案')));
  assert.ok(button(app, '重试'));
  act(() => app.update(view('literature', '文献')));
  assert.equal(text(app.root), 'ok');
  act(() => app.unmount());
});

test('only active warnings appear in the badge and copy as original lines', async () => {
  const copied = [];
  const warnings = ['duplicate id', 'truncated events.jsonl'];
  let projectWarnings = [warnings[0]];
  const h = harness({
    realReact: true, clipboard: {writeText: async value => copied.push(value)},
    transport: async () => Response.json({data: [], warnings: projectWarnings}),
  });
  const { WarningProvider, WarningBadge, useWarnings } = h.load('workbench/Warnings.tsx');
  const { useQuery } = h.load('workbench/api.ts');
  function Header({version}) {
    useQuery('/v1/projects', version);
    return el(WarningBadge, {t});
  }
  function View() {
    useWarnings(warnings);
    return null;
  }
  const shell = (active, version = 0) => el(WarningProvider, null, el(Header, {version}), active && el(View));
  let app;
  await act(async () => { app = create(shell(false), {createNodeMock: () => ({showModal() {}, close() {}})}); });
  assert.equal(text(app.root.findByType('button')), '⚠1');
  act(() => app.update(shell(true)));
  const badge = app.root.findByType('button');
  assert.equal(text(badge), '⚠2');
  act(() => badge.props.onClick());
  const dialog = app.root.findByType('dialog');
  assert.deepEqual(dialog.findAllByType('li').map(text), warnings);
  await act(async () => button(app, '复制诊断信息').props.onClick());
  assert.deepEqual(copied, [warnings.join('\n')]);
  act(() => app.update(shell(false)));
  assert.deepEqual(dialog.findAllByType('li').map(text), projectWarnings);
  projectWarnings = [];
  await act(async () => app.update(shell(false, 1)));
  assert.equal(app.toJSON(), null);
  act(() => app.unmount());
});

test('a paused run explains the failure and links to model settings or the trace', () => {
  const { RunNotice } = harness({realReact: true}).load('workbench/RunNotice.tsx');
  const visits = [];
  const notice = run => el(RunNotice, {view: 'proposals', run, t, openModels: () => visits.push('models'),
    navigate: view => visits.push(view)});
  const model = {state: 'interrupted', pause_reason: 'model_configuration_error', error_detail: 'HTTP 400 · reasoning_content missing'};
  const app = create(notice(model));
  const alert = text(app.root.findByProps({role: 'alert'}));
  assert.match(alert, /模型配置错误/);
  assert.ok(alert.includes(model.error_detail));
  assert.match(alert, /接口地址和密钥/);
  button(app, '模型连接').props.onClick();
  app.update(notice({state: 'paused', pause_reason: '上游不可用', error_detail: 'HTTP 503'}));
  assert.match(text(app.root.findByProps({role: 'alert'})), /上游不可用.*HTTP 503/);
  button(app, '查看调用轨迹').props.onClick();
  assert.deepEqual(visits, ['models', 'trace']);
  for (const run of [{state: 'paused'}, {...model, state: 'running'}, null]) {
    app.update(notice(run));
    assert.equal(app.toJSON(), null);
  }
  app.unmount();
});

test('the notice exposes resume and status even without a pause reason and protects read-only runs', () => {
  const { RunNotice } = harness({realReact: true}).load('workbench/RunNotice.tsx');
  const visits = [];
  const notice = (state, readOnly = false) => el(RunNotice, {
    run: {state}, readOnly, t, openControls: action => visits.push(action),
  });
  const app = create(notice('interrupted'));
  button(app, '继续研究').props.onClick();
  app.update(notice('stopped'));
  button(app, '查看状态').props.onClick();
  button(app, '继续研究').props.onClick();
  assert.deepEqual(visits, ['resume', undefined, 'resume']);
  app.update(notice('stopped', true));
  assert.equal(button(app, '继续研究'), undefined);
  assert.ok(button(app, '查看状态'));
  app.unmount();
});

test('quick actions open the existing confirmation before submitting a resume or deletion', async () => {
  const calls = [];
  const workbenchApi = harness({realReact: true, transport: async (path, options) => {
    calls.push([options.method, path]);
    return Response.json({data: {}});
  }}).load('workbench/api.ts');
  const { ToolPanel } = harness({realReact: true, workbenchApi}).load('workbench/ToolPanel.tsx');
  for (const initialAction of ['delete', 'resume']) {
    const count = calls.length;
    const app = create(el(ToolPanel, {
      pid: 'p', rid: 'a', tool: 'control', run: {state: 'interrupted', title: 'Study'}, initialAction,
      readOnly: false, t, refresh() {}, navigate() {}, onDeleted() {}, setTool() {},
    }));
    const deleting = initialAction === 'delete';
    assert.match(text(app.root), deleting ? /不可恢复/ : /消耗算力/);
    assert.equal(calls.length, count);
    await act(async () => button(app, deleting ? '确认删除研究' : '确认继续研究').props.onClick());
    app.unmount();
  }
  assert.deepEqual(calls, [['DELETE', '/v1/projects/p/runs/a'], ['POST', '/v1/projects/p/runs/a/resume']]);
});

test('completed studies explain budget and outcome without offering resume', () => {
  const { RunNotice } = harness({realReact: true}).load('workbench/RunNotice.tsx');
  let started = 0;
  const notice = (run, readOnly = false) => el(RunNotice, {run, readOnly, t, startStudy: () => started++});
  const app = create(notice({state: 'completed', result_level: 'not_reached', stop_reason: 'budget:families',
    stop_detail: '多轮筛选未通过'}));
  assert.match(text(app.root.findByProps({role: 'status'})), /最终停止原因.*多轮筛选未通过/);
  assert.match(text(app.root.findByProps({role: 'status'})), /家族总数上限.*尚未达标.*budget:families.*无法原地继续/);
  assert.equal(button(app, '继续研究'), undefined);
  button(app, '+ 新建研究').props.onClick();
  assert.equal(started, 1);
  app.update(notice({state: 'finished', stop_reason: 'budget:rounds'}, true));
  assert.match(text(app.root), /预算上限/);
  assert.doesNotMatch(text(app.root), /尚未达标/);
  assert.equal(button(app, '+ 新建研究'), undefined);
  app.update(notice({state: 'completed', result_level: 'not_reached', stop_reason: 'pretest_failed'}));
  assert.match(text(app.root), /尚未达标.*pretest_failed/);
  assert.doesNotMatch(text(app.root), /预算上限/);
  app.update(notice({state: 'completed', result_level: 'expected'}));
  assert.equal(app.toJSON(), null);
  app.unmount();
});

test('API errors append a request ID only when the backend provides one', async () => {
  const detail = '项目暂时不可访问';
  for (const request_id of ['a1b2c3d4', undefined]) {
    const transport = async () => Response.json({data: {detail, request_id}}, {status: 503});
    const { request, ApiError } = harness({transport}).load('workbench/api.ts');
    await assert.rejects(request('/v1/projects'), {
      constructor: ApiError, status: 503, message: request_id ? detail + ' (追踪号 a1b2c3d4)' : detail,
    });
  }
});
