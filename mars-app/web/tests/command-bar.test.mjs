import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';

const runId = '20260101-072121-research', jobId = 'job-20260101-072122-abcdef123456';
const task = { id: jobId, kind: 'research', title: 'Measured research', params: { run_id: runId }, state: 'interrupted',
  error: 'ValueError: missing key', error_message: 'missing key', result_level: 'not_reached',
  kind_label: { zh: '自主研究', en: 'Research' }, duration_seconds: 25, completed_steps: [] };
function clients(tasks = [task]) {
  return { api: { jobs: async () => ({ tasks }), declaration: async () => ({ metrics: {} }) },
    workbench: { job: async () => tasks[0] } };
}

test('interrupted research offers a resume action for its own task', async () => {
  const resumed = [], c = clients();
  c.api.resumeJob = async (id) => { resumed.push(id); return { ...task, state: 'running' }; };
  const h = harness(c), failure = await h.mount(h.load('components/TaskBadge.tsx').TaskFailure, { task });
  await nodes(failure.tree).find((node) => node.type === 'button').props.onClick();
  assert.deepEqual(resumed, [jobId]);
});

test('question renders actual Markdown and citations in command output and task details in both languages', async () => {
  const eid = 'a'.repeat(32), answer = { job_id: jobId, action: 'answer', args: {
    text: '**Measured answer**\n\n- First result\n- Second result\n\n| Key | Value |\n| --- | --- |\n| Score | 1 |', experiments: [eid] } };
  for (const lang of ['zh', 'en']) {
    const question = { ...task, kind: 'tool', state: 'completed', error: null, result_level: null,
      kind_label: { zh: '提问', en: 'Question' }, duration_seconds: 12.75, result: answer };
    const c = clients([question]); c.api.commands = { issue: async () => answer };
    const h = harness({ lang, ...c });
    const mounted = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page: 'home' });
    nodes(mounted.tree).find((n) => n.type === 'input' && n.props.type !== 'range').props.onChange({ target: { value: 'Read evidence' } });
    await mounted.update();
    await nodes(mounted.tree).find((n) => n.type === 'form').props.onSubmit({ preventDefault() {} });
    await mounted.update();
    await mounted.update();
    const detailHarness = harness({ lang, ...c });
    const nested = await detailHarness.mount(detailHarness.load('components/CommandBar.tsx').ToolOutput, { value: { action: 'task', output: answer } });
    for (const html of [mounted.html(), nested.html()]) {
      assert.ok(html.includes('<strong>Measured answer</strong>') && html.includes('<ul>') && html.includes('<li>First result</li>') && html.includes('<table>'));
      assert.ok(html.includes('#/experiments?id=' + eid));
    }
    const text = visibleText(mounted.html());
    assert.ok(text.includes(h.t('任务详情')) && text.includes(h.t('提问')) && text.includes('13 ' + h.t('秒')));
    assert.ok(!text.includes(h.t('项目工具')) && !text.includes('**'));
  }
});

test('nested command failures remove exception classes and retain variable names', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const value = { result: [{ error: 'RuntimeError: ValueError: learning_rate missing' }, true, false] };
    const view = await h.mount(h.load('components/CommandBar.tsx').ToolOutput, { value });
    const text = visibleText(view.html());
    assert.ok(text.includes('learning_rate missing'));
    assert.doesNotMatch(text, /RuntimeError:|ValueError:|\btrue\b|\bfalse\b/);
  }
});

test('correlation output shows the summary and saved figures without raw keys', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const value = {
      statistics: { n: 14, pearson: .999999, spearman: 1 },
      display: { summary: {
        zh: '14 对样本 · Pearson 1.000 · Spearman 1.000',
        en: '14 paired samples · Pearson 1.000 · Spearman 1.000',
      } },
      saved_figures: [{ id: 'plot-id', spec: { title: 'Error(set-a) × Error(set-b)', type: 'scatter', series: [] } }],
    };
    const view = await h.mount(h.load('components/CommandBar.tsx').ToolOutput, { value });
    const text = visibleText(view.html());
    assert.ok(text.includes('Pearson 1.000') && text.includes('Spearman 1.000') && text.includes('×'));
    assert.doesNotMatch(text, /statistics|saved_figures|0\.999999/);
  }
});

test('the dialogue stays open across navigation, collapses on request and can reopen', async () => {
  const eid = 'a'.repeat(32);
  const command = { job_id: jobId, action: 'answer', args: { text: 'Measured answer', experiments: [eid] } };
  const config = clients();
  config.api.commands = { issue: async () => command };
  const h = harness(config);
  const view = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page: 'home' });
  nodes(view.tree).find(n => n.type === 'input' && n.props.type !== 'range').props.onChange({ target: { value: 'Read evidence' } });
  await view.update();
  await nodes(view.tree).find(n => n.type === 'form').props.onSubmit({ preventDefault() {} });
  await view.update();
  const text = visibleText(view.html());
  assert.ok(text.includes('Measured answer'));
  assert.ok(text.includes(eid.slice(0, 8)) && !text.includes(eid));
  await view.update({ page: 'run' });
  assert.ok(view.html().includes('command-output') && visibleText(view.html()).includes('Measured answer'));
  nodes(view.tree).find(n => n.type === 'button' && n.props.title === 'Esc').props.onClick();
  await view.update();
  assert.ok(!view.html().includes('command-output') && view.html().includes('command-collapsed'));
  nodes(view.tree).find(n => n.props?.className === 'command-collapsed').props.onClick();
  await view.update();
  assert.ok(visibleText(view.html()).includes('Measured answer'));
});

test('estimate values and bounds use labels and four significant figures', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const value = { value: .0123456789, basis: 'Measured history', assumptions: [], range: [.0123456789, .023456789] };
    const view = await h.mount(h.load('components/CommandBar.tsx').EstimateValue, { value });
    const text = visibleText(view.html());
    assert.ok(text.includes('0.01235') && text.includes('0.02346'));
    assert.doesNotMatch(text, /\bvalue\b|0\.0123456789/);
  }
});

const id = 'job-20260101-010101-abcdef123456';
const final = { job_id: id, action: 'answer', args: { text: 'Measured result', experiments: [] } };
const running = { id, state: 'running', kind: 'tool', params: {}, current_step: 'interpret', completed_steps: [], command: { text: 'Plot observations', confirmed: false } };

test('a slow instruction shows its text, real stage, elapsed time and cancellation then becomes its result', async () => {
  for (const lang of ['zh', 'en']) {
    let finish, progress;
    const h = harness({ lang, api: { commands: { issue: (_text, _context, update) => {
      progress = update; update.onTask(running); return new Promise((resolve) => { finish = resolve; });
    } } }, workbench: { job: async () => ({ ...running, state: 'completed', result: final }) } });
    const mounted = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page: 'home' });
    nodes(mounted.tree).find((n) => n.type === 'input' && n.props.type !== 'range').props.onChange({ target: { value: 'Plot observations' } });
    await mounted.update();
    nodes(mounted.tree).find((n) => n.type === 'form').props.onSubmit({ preventDefault() {} });
    await mounted.update();
    assert.ok(!mounted.html().includes('operation-progress'), 'subsecond operations do not flash a progress card');
    await new Promise((resolve) => setTimeout(resolve, 1050));
    progress.onTask({ ...running, current_step: 'fetch_data' }); await mounted.update();
    const text = visibleText(mounted.html());
    assert.ok(text.includes('Plot observations') && text.includes(h.t('取数')) && text.includes(h.t('已用时')) && text.includes(h.t('取消')));
    finish(final); await mounted.update(); await mounted.update();
    assert.ok(!mounted.html().includes('operation-progress') && mounted.html().includes('Measured result'));
    assert.ok(mounted.html().includes('Plot observations'));
  }
});

test('cancel in the result panel stops its own background job', async () => {
  const stopped = []; let reject;
  const h = harness({ api: { commands: { issue: (_text, _context, update) => {
    update.onTask(running); return new Promise((_resolve, fail) => { reject = fail; });
  } } }, workbench: { stop: async (job) => { stopped.push(job); reject(new Error('已取消')); } } });
  const mounted = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page: 'home' });
  nodes(mounted.tree).find((n) => n.type === 'input' && n.props.type !== 'range').props.onChange({ target: { value: 'Plot observations' } }); await mounted.update();
  nodes(mounted.tree).find((n) => n.type === 'form').props.onSubmit({ preventDefault() {} }); await mounted.update();
  const progress = nodes(mounted.tree).find((n) => n.type?.name === 'OperationProgress');
  await progress.props.onCancel(); await mounted.update();
  assert.deepEqual(stopped, [id]);
  assert.ok(mounted.html().includes('已取消') && !mounted.html().includes('Measured result'));
});

test('command client requests a background receipt and polls until a result or interruption', async () => {
  const calls = [], updates = [], responses = [{ job_id: id }, running, { ...running, state: 'completed', result: final }];
  const h = harness({ transport: async (path, init) => {
    calls.push({ path, init });
    return new Response(JSON.stringify(responses.shift()), { headers: { 'content-type': 'application/json' } });
  } });
  h.load('api.ts').setApiProject('copy');
  const { issueCommand } = h.load('commandClient.ts');
  const result = await issueCommand('Plot observations', {}, { onTask: (v) => updates.push(v), cancelled: () => false });
  assert.equal(result.args.text, final.args.text);
  assert.equal(JSON.parse(calls[0].init.body).background, true);
  assert.equal(calls[1].path, '/api/jobs/' + id + '?project=copy');
  assert.deepEqual(updates.map((v) => v.state), ['running', 'completed']);
  responses.push({ job_id: id }, { ...running, state: 'interrupted', error: 'Stopped model' });
  await assert.rejects(issueCommand('Plot observations', {}), /Stopped model/);
});

test('empty read defaults preserve write receipts, saved chart specs and the background command flow', async () => {
  const calls = [];
  const spec = { title: 'Saved chart', type: 'line', series: [{ source: { table: 'metrics.score' } }] };
  const h = harness({ transport: async (path, init) => {
    calls.push([String(path), init?.method ?? 'GET']);
    const p = String(path).split('?')[0];
    const value = p === '/api/commands' ? { job_id: 'job-qa' }
      : p === '/api/jobs/job-qa' ? { id: 'job-qa', state: 'completed', params: null, result: { action: 'answer', args: { text: 'Recorded answer', experiments: [] } } }
      : p === '/api/figures/saved' ? spec : { id: 'saved', run_id: 'study', spec };
    return new Response(JSON.stringify(value), { headers: { 'content-type': 'application/json' } });
  } });
  const workbench = h.load('workbench.ts').workbench, client = h.load('commandClient.ts');
  assert.equal((await client.reports.save({ title: '', blocks: [] })).id, 'saved');
  assert.deepEqual(JSON.parse(JSON.stringify(await workbench.figure('saved'))), spec);
  const answer = await client.issueCommand('Read evidence', {});
  assert.equal(answer.job_id, 'job-qa'); assert.equal(answer.args.text, 'Recorded answer');
  assert.ok(calls.some(([path]) => path.includes('/api/jobs/job-qa')));
});

test('command focus gives short page-specific examples that fill the input', async () => {
  const h = harness();
  const { CommandBar } = h.load('components/CommandBar.tsx');
  const view = await h.mount(CommandBar, { page: 'run', objectId: 'research' });
  nodes(view.tree).find((n) => n.type === 'input' && n.props['aria-label'] === '输入指令').props.onFocus();
  await view.update();
  const example = nodes(view.tree).find((n) => n.type === 'button' && n.props.children === '目前调研了哪些内容');
  assert.ok(example);
  example.props.onClick();
  await view.update();
  assert.equal(nodes(view.tree).find((n) => n.type === 'input' && n.props['aria-label'] === '输入指令').props.value, '目前调研了哪些内容');
});

test('focused examples distinguish running, completed and overview and fill input on click', async () => {
  const sets = [];
  for (const [page, state] of [['run', 'running'], ['run', 'finished'], ['home']]) {
    const h = harness({ current: { demo: true } });
    const view = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page, run: { state } });
    const input = () => nodes(view.tree).find((node) => node.type === 'input' && node.props['aria-label'] === '输入指令');
    assert.equal(input().props.disabled, false);
    input().props.onFocus(); await view.update();
    const examples = nodes(view.tree).find((node) => node.props.className === 'command-examples actions');
    const buttons = nodes(examples).filter((node) => node.type === 'button');
    assert.equal(buttons.length, 3); sets.push(buttons.map((node) => node.props.children).join('|'));
    buttons[0].props.onClick(); await view.update();
    assert.equal(input().props.value, buttons[0].props.children);
    const bar = nodes(view.tree).find((node) => node.props.className === 'command-bar');
    bar.props.onBlur({ currentTarget: { contains: () => true }, relatedTarget: {} }); await view.update();
    assert.ok(nodes(view.tree).some((node) => node.props.className === 'command-examples actions'));
  }
  assert.equal(new Set(sets).size, 3);
});

test('focusing and choosing examples in a read-only demo cannot submit a command through Enter', async () => {
  let issued = 0;
  const h = harness({ current: { demo: true }, api: { commands: { issue: async () => { issued++; return {}; } } } });
  const view = await h.mount(h.load('components/CommandBar.tsx').CommandBar, { page: 'home' });
  nodes(view.tree).find((n) => n.type === 'input' && n.props.type !== 'range').props.onFocus(); await view.update();
  const examples = nodes(view.tree).find((n) => n.props.className === 'command-examples actions');
  nodes(examples).find((n) => n.type === 'button').props.onClick(); await view.update();
  nodes(view.tree).find((n) => n.type === 'form').props.onSubmit({ preventDefault() {} });
  await new Promise(setImmediate);
  assert.equal(issued, 0);
});

test('command task steps use result and measurement labels', () => {
  const { taskStepLabel } = harness().load('experimentTable.ts');
  assert.equal(taskStepLabel('finish', (key) => key), '结果');
  assert.equal(taskStepLabel('cell/0', (key, params) => key.replace('{n}', params.n)), '评测 1');
});
