import assert from 'node:assert/strict';
import test from 'node:test';
import { createElement as el } from 'react';
import { act, create } from 'react-test-renderer';
import { harness } from './renderHarness.mjs';

const t = zh => zh;
const text = node => typeof node === 'string' ? node : node.children.map(text).join('');
const button = (app, label) => app.root.findAllByType('button').find(node => text(node) === label);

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
