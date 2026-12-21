import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';
import { readFile, readdir } from 'node:fs/promises';
import ts from 'typescript';

test('invalid remembered project selects the first real project and empty lists remain empty', () => {
  const projects = harness().load('projects.tsx');
  const rows = [{ id: 'first' }, { id: 'second' }];
  assert.equal(projects.projectSelection(rows, 'deleted'), 'first');
  assert.equal(projects.projectSelection(rows, 'second'), 'second');
  assert.equal(projects.projectSelection([], 'deleted'), '');
});

test('loading shared model connections keeps all keys set, stays clean, and checks every role sequentially', async () => {
  const view = { editable: true, path: 'models.yaml', check_available: true, checks: {}, keys: { SHARED_KEY: { set: true } },
    providers: { shared: { api_base: 'http://model.example/v1', api_key_env: 'SHARED_KEY' } },
    roles: Object.fromEntries(['strong', 'fast', 'coder'].map((name) => [name, { provider: 'shared', model: name, max_tokens: 8192, timeout: 900 }])),
    fallbacks: {}, profiles: {}, retry_window_minutes: 30 };
  const calls = [], saves = [];
  const api = { health: async () => ({}), models: async () => view,
    modelsCheck: async (role, skip, full) => { calls.push(full ? `${role}:full` : role); return { id: role }; },
    modelsCheckStatus: async (id) => ({ status: 'done', report: { profile: {} }, id }),
    modelsSave: async (body) => { saves.push(body); return { ...view, ...body }; },
  };
  const h = harness({ api });
  const models = h.load('pages/Models.tsx');
  const panel = await h.mount(models.Models);
  const buttons = () => nodes(panel.tree).filter((node) => node.type === 'button');
  const html = panel.html();
  assert.equal((html.match(/>已设置</g) ?? []).length, 3);
  assert.ok(!html.includes('>未设置<'));
  assert.equal(buttons().find((node) => node.props.children === '保存配置').props.disabled, true);
  await buttons().find((node) => node.props.children === '测试 strong 连接').props.onClick();
  assert.deepEqual(calls, ['strong']);
  await panel.update();
  await buttons().find((node) => node.props.children === '测试全部连接').props.onClick();
  assert.deepEqual(calls, ['strong', 'strong', 'fast', 'coder']);
  await panel.update();
  await buttons().find((node) => node.props.children === '开始完整体检').props.onClick();
  assert.deepEqual(calls.at(-1), 'strong:full');
  assert.equal(models.toRoleForm(view.roles.fast).provider, 'shared');
  const input = nodes(panel.tree).find((node) => node.type === 'input' && node.props.value === 'strong');
  input.props.onChange({ target: { value: 'edited-strong' } });
  await panel.update();
  await buttons().find((node) => node.props.children === '保存配置').props.onClick();
  assert.equal(saves.length, 1);
  assert.deepEqual(Object.keys(saves[0].providers), ['shared']);
  assert.equal(saves[0].providers.shared.api_key_env, 'SHARED_KEY');
  for (const role of ['strong', 'fast', 'coder']) assert.equal(saves[0].roles[role].provider, 'shared');
});

test('project identity distinguishes equal display names and provides full path tooltip', async () => {
  const projects = ['first/toy-a', 'second/toy-b'].map((path, i) => ({ id: String(i), name: '示例：一维拟合', path: '/projects/' + path, last_activity: 1700000000 + i * 60 }));
  const h = harness({ projects });
  const view = await h.mount(h.load('pages/Projects.tsx').ProjectSwitch);
  const html = view.html();
  assert.match(html, /toy-a/); assert.match(html, /toy-b/);
  for (const project of projects) assert.ok(html.includes(`title="${project.path}"`));
});

const datasets = Array.from({ length: 500 }, (_, i) => ({ name: `capture-${i}`, label: `Capture ${i}`, data: `/data/${i}`, tags: [i < 250 ? 'batch-a' : 'batch-b'] }));

test('500 dataset choices are searched and selected by tag with a bounded visible list', async () => {
  let selected = [];
  const h = harness({ api: { request: async () => datasets } });
  const { DatasetPicker } = h.load('components/Datasets.tsx');
  const view = await h.mount(DatasetPicker, { names: datasets.map((d) => d.name), value: [], onChange: (value) => { selected = value; }, factor: 3 });
  assert.equal(nodes(view.tree).filter((n) => n.type === 'input' && n.props.type === 'checkbox').length, 60);
  nodes(view.tree).find((n) => n.type === 'select').props.onChange({ target: { value: 'batch-b' } });
  await view.update();
  nodes(view.tree).find((n) => n.type === 'button' && n.props.children === '只选此标签').props.onClick();
  assert.equal(selected.length, 250);
  assert.equal(selected[0], 'capture-250');
  const search = nodes(view.tree).find((n) => n.type === 'input' && n.props.type === 'search');
  search.props.onChange({ target: { value: 'Capture 499' } });
  await view.update();
  assert.equal(nodes(view.tree).filter((n) => n.type === 'input' && n.props.type === 'checkbox').length, 1);
  assert.match(view.html(), /Capture 499/);
});

test('readiness links missing work and disappears after all checks pass', async () => {
  let complete = false;
  let ready;
  const h = harness({ api: { request: async () => ({ ready: complete, checks: [{ key: 'datasets', label: { zh: '数据集', en: 'Datasets' }, ok: false, reason: 'Missing data', href: '#/files?tab=datasets' }], baseline: [], problems: [] }) } });
  const { ProjectReadiness } = h.load('components/ProjectReadiness.tsx');
  const view = await h.mount(ProjectReadiness, { onReady: (value) => { ready = value; } });
  assert.match(view.html(), /智能接入/);
  assert.match(view.html(), /#\/files\?tab=datasets/);
  assert.equal(ready, false);
  complete = true;
  // A new mount represents the persisted state after baseline completion.
  const readyHarness = harness({ api: { request: async () => ({ ready: true, checks: [], baseline: [], problems: [] }) } });
  const second = await readyHarness.mount(readyHarness.load('components/ProjectReadiness.tsx').ProjectReadiness, {});
  assert.equal(second.html(), '');
});

test('an incomplete project shows one line naming what is not ready', async () => {
  const readiness = { ready: false, checks: [{ key: 'datasets', label: { zh: '数据集', en: 'Datasets' }, ok: false, reason: 'Missing data', href: '#/files' }, { key: 'models', label: { zh: '模型', en: 'Models' }, ok: true, reason: '', href: '#/models' }], baseline: [], problems: [] };
  const h = harness({ api: {
    request: async (path) => path === '/api/project/readiness' ? readiness : { active: [], recent: [], baseline_progress: [] },
    jobs: async () => ({ tasks: [] }), declaration: async () => ({ metrics: { primary: 'score', fields: {} } }),
  }, workbench: { experiments: async () => [] } });
  const line = await h.mount(h.load('components/ProjectReadiness.tsx').ProjectReadiness, { compact: true });
  assert.match(line.html(), /1 项未就绪/);
  assert.match(line.html(), /数据集 · Missing data/);
  assert.match(line.html(), /#\/project\/settings/);
  assert.doesNotMatch(line.html(), /项目就绪清单|模型/);
  const done = harness({ api: { request: async () => ({ ...readiness, ready: true, checks: readiness.checks.map((item) => ({ ...item, ok: true })) }) } });
  const ready = await done.mount(done.load('components/ProjectReadiness.tsx').ProjectReadiness, { compact: true });
  assert.equal(ready.html(), '', 'nothing is shown once every item is ready');
});

const pages = [
  ['pages/Reports.tsx', 'Reports', {}], ['pages/Reports.tsx', 'Reports', { id: 'report' }],
  ['pages/Projects.tsx', 'ProjectSwitch', {}],
  ['pages/Projects.tsx', 'NewProject', {}], ['pages/Projects.tsx', 'NewProject', { editing: true }],
  ['pages/Models.tsx', 'Models', {}],
  ['components/Datasets.tsx', 'DatasetManager', {}],
  ['components/ProjectReadiness.tsx', 'ProjectReadiness', {}],
];
for (const payload of [null, {}, [], [null, {}]]) {
  test(`AppTools renders empty API payload ${JSON.stringify(payload)}`, async (t) => {
    for (const [file, name, props] of pages) await t.test(`${file}:${name}:${JSON.stringify(props)}`, async () => {
      const h = harness({ transport: async () => new Response(JSON.stringify(payload), { headers: { 'content-type': 'application/json' } }) });
      const component = h.load(file)[name];
      assert.equal(typeof component, 'function');
      const view = await h.mount(component, props);
      const html = view.html();
      assert.doesNotMatch(html, /此区域加载出错|NaN|undefined/);
    });
  });
}

test('nested optional fields in newly created and interrupted records remain renderable', async (t) => {
  const experiment = { id: 'e', dataset: 'sample', created: 1, metrics: null, checks: null, details: null, display: {} };
  const payloads = {
    '/api/experiments': [experiment],
    '/api/jobs': { tasks: [{ id: 'job', state: 'interrupted', params: null, completed_steps: null }] },
    '/api/jobs/job': { id: 'job', state: 'interrupted', params: null, completed_steps: null },
    '/api/declaration': { metrics: { fields: null }, datasets: null },
    '/api/models': { providers: { missing: null }, roles: { missing: null }, profiles: null, checks: null },
  };
  for (const lang of ['zh', 'en']) for (const [file, name, props] of pages) await t.test(lang + '/' + name, async () => {
    const h = harness({ lang, transport: async (path) => new Response(JSON.stringify(payloads[String(path).split('?')[0]] ?? {}), { headers: { 'content-type': 'application/json' } }) });
    const view = await h.mount(h.load(file)[name], props);
    assert.doesNotThrow(() => view.html());
    assert.doesNotMatch(view.html(), /NaN|undefined|此区域加载出错|This area could not load/);
  });
});

test('a region boundary exposes a copyable stack and remounts only its own children on retry or navigation', async () => {
  let copied = '';
  const h = harness({ clipboard: { writeText: async (value) => { copied = value; } } });
  const { ErrorBoundary } = h.load('components/ErrorBoundary.tsx');
  const child = { type: 'span', props: { children: 'Region content' } };
  const boundary = new ErrorBoundary({ children: child, resetKey: 'first' });
  boundary.setState = (change) => { boundary.state = { ...boundary.state, ...(typeof change === 'function' ? change(boundary.state) : change) }; };
  boundary.state = { ...boundary.state, ...ErrorBoundary.getDerivedStateFromError(new Error('Render regression')) };
  boundary.componentDidCatch(new Error('Render regression'), { componentStack: 'Child panel stack' });
  const fallback = boundary.render(), view = await h.mount(fallback.type, fallback.props);
  assert.match(view.html(), /此区域加载出错/); assert.match(view.html(), /Child panel stack/);
  assert.doesNotMatch(visibleText(view.html()), /Child panel stack/);
  await nodes(view.tree).find((n) => n.type === 'button' && n.props.children === '复制').props.onClick();
  assert.match(copied, /Render regression/); assert.match(copied, /Child panel stack/);
  nodes(view.tree).find((n) => n.type === 'button' && n.props.children === '重新加载').props.onClick();
  assert.equal(boundary.state.error, ''); assert.equal(boundary.state.generation, 1);
  assert.equal(boundary.render().props.children, child);
  boundary.state.error = 'previous route failed'; boundary.props = { children: child, resetKey: 'next' };
  boundary.componentDidUpdate({ resetKey: 'first' });
  assert.equal(boundary.state.error, ''); assert.equal(boundary.state.generation, 2);
});

const root = new URL('../src/', import.meta.url);
async function files(directory) {
  const rows = await readdir(directory, { withFileTypes: true });
  const values = await Promise.all(rows.map((row) => row.isDirectory() ? files(new URL(row.name + '/', directory))
    : /\.(ts|tsx|css)$/.test(row.name) ? readFile(new URL(row.name, directory), 'utf8') : ''));
  return values.flat();
}

test('interface and both languages contain labels, states and values without explanatory hints', async () => {
  const source = (await files(root)).join('\n');
  for (const text of ['<Hint', 'hint-body', '说明（新建时生成骨架）', '短预算排名可能',
    '确认后内核会开始真实', '按默认配置折算', '下载后可用系统应用打开', '留空则按对象',
    '实际步数会随之变化', '不满足不训练', 'Without waiting for approval']) assert.ok(!source.includes(text), text);
  const english = await readFile(new URL('en.ts', root), 'utf8');
  const code = ts.transpileModule(english, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText;
  const { EN } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
  for (const text of ['侧边栏宽度', '复制代码仓']) {
    assert.equal(typeof EN[text], 'string', text);
  }
  const command = await readFile(new URL('components/CommandBar.tsx', root), 'utf8');
  assert.ok(command.includes('AnalysisArtifacts') && command.includes('api.artifactUrl(item.id)'));
});
