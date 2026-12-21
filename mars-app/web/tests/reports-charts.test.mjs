import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';
import * as echarts from 'echarts';

const estimate = { value: 5, basis: 'counted fixture', assumptions: ['fixed length'], range: [4, 6] };
test('command bar, compute confirmation and estimates have both languages and preserve unknown duration', async () => {
  for (const lang of ['zh', 'en']) {
    const h = harness({ lang });
    const { CommandBar, TaskConfirmation, EstimateValue } = h.load('components/CommandBar.tsx');
    const bar = (await h.mount(CommandBar, { page: 'home' })).html();
    assert.ok(bar.includes(lang === 'zh' ? '输入指令' : 'Enter a command'));
    assert.ok(bar.includes(lang === 'zh' ? '对话记录' : 'Conversation'));
    const task = (await h.mount(TaskConfirmation, { onConfirm() {}, plan: { kind: 'batch', operation: 'batch', params: {}, consumes_compute: true, evaluations: 6, datasets: ['80M', 'set-a', 'c-3'], estimated_seconds: null } })).html();
    assert.ok(task.includes('>6<') && task.includes('80M') && task.includes('>—<'));
    assert.ok(task.includes(lang === 'zh' ? '确认并运行' : 'Confirm and run'));
    const number = (await h.mount(EstimateValue, { value: estimate })).html();
    for (const text of ['counted fixture', 'fixed length', '[4,6]']) assert.ok(number.includes(text));
  }
});

test('report numbers and tables carry experiment deep links and configuration pointers', async () => {
  const h = harness({ lang: 'en' });
  const { ReportPreview } = h.load('pages/Reports.tsx');
  const html = (await h.mount(ReportPreview, { report: { title: 'Traceable', blocks: [{ type: 'number', value: estimate,
    sources: [{ experiment: 'e-id', config: 'runs/reports/sources/e-id.json', external_import: 1 }] },
    { type: 'table', columns: ['arbitrary.metric'], rows: [[2]], sources: [] }] } })).html();
  assert.ok(html.includes('#/experiments?id=e-id') && html.includes('runs/reports/sources/e-id.json'));
  assert.ok(html.includes('External') && html.includes('arbitrary.metric'));
});

test('axis controls honor the kernel policy, disable unsafe log and persist a user override under the same figure id', async () => {
  for (const lang of ['zh', 'en']) {
    const saved = [], spec = { title: 'Measured', type: 'scatter', series: [{ source: { table: 'metrics.score' } }], y: {} };
    const data = { ...spec, x: { numeric: true, log_allowed: false, scale: 'linear' }, y: { numeric: true, log_allowed: true, scale: 'log' },
      series: [{ label: 'Score', source: spec.series[0].source, x: [0, 1], y: [1e-11, .3] }] };
    const h = harness({ lang, workbench: { figure: async () => spec, axes: async () => ({ x: data.x, y: data.y }),
      saveScale: async (figureId, axis, scale) => { saved.push({ axis, scale, figureId }); } } });
    const view = await h.mount(h.load('components/ChartView.tsx').ChartView, { data, figureId: 'existing' });
    const selects = nodes(view.tree).filter((n) => n.type === 'select');
    assert.equal(selects[1].props.value, 'log');
    assert.equal(nodes(selects[0]).find((n) => n.type === 'option' && n.props.value === 'log').props.disabled, true);
    selects[1].props.onChange({ target: { value: 'linear' } }); await view.update(); await view.update();
    assert.equal(saved[0].figureId, 'existing');
    assert.equal(saved[0].axis, 'y');
    assert.equal(saved[0].scale, 'linear');
    assert.equal(spec.series[0].source.table, 'metrics.score');
    assert.ok(visibleText(view.html()).includes(h.t('线性')));
    const options = h.load('chartOptions.ts').chartOptions({ ...data, y: { scale: 'log' } });
    assert.equal(options.yAxis.type, 'log'); assert.equal(options.xAxis.type, 'value');
  }
});

test('tiny and extreme positive log values render finite SVG coordinates with original labels and tooltip values', () => {
  const optionsFor = harness().load('chartOptions.ts').chartOptions;
  for (const type of ['line', 'scatter', 'bar', 'box']) {
    for (const values of [[1e-11, .001, .3], [1e-300, 1, 1e300], [3, 3, 3], [1e-11, 1e-11, 1e-11]]) {
      const data = { title: 'Measured', type, x: { scale: type === 'scatter' ? 'log' : 'linear' }, y: { scale: 'log' },
        series: [{ label: 'Observed', x: [1e-11, .001, .3], y: values, box: [values[0], values[0], values[1], values[2], values[2]], source: { table: 'metrics.score' } }] };
      const options = optionsFor(data), chart = echarts.init(null, null, { renderer: 'svg', ssr: true, width: 900, height: 430 });
      try {
        chart.setOption(options);
        const svg = chart.renderToSVGString();
        assert.ok(!/NaN|Infinity/.test(svg), type + '/' + values);
        assert.ok(svg.includes('<svg'));
        assert.ok(Number.isFinite(options.series[0].data[0]?.value?.[1] ?? 1));
        if (type === 'scatter') {
          const item = options.series[0].data[0];
          const tooltip = options.tooltip.formatter({ data: item, dataIndex: 0, value: item.value, seriesName: 'Observed' });
          assert.ok(tooltip.includes('1e-11') && tooltip.includes(String(values[0])));
        }
      } finally { chart.dispose(); }
    }
  }
});

test('read-only charts can switch scale locally without attempting to save', async () => {
  const data = { title: 'Read only', type: 'line', x: { numeric: true, log_allowed: true, scale: 'linear' },
    y: { numeric: true, log_allowed: true, scale: 'log' }, series: [{ label: 'Observed', x: [1, 2], y: [1e-11, .3], source: { table: 'score' } }] };
  const h = harness({ current: { demo: true }, workbench: { figure: async () => data, axes: async () => ({ x: data.x, y: data.y }),
    saveScale: async () => assert.fail('A demo chart must not write its scale') } });
  const mounted = await h.mount(h.load('components/ChartView.tsx').ChartView, { data, figureId: 'saved' });
  nodes(mounted.tree).find((n) => n.type === 'select' && n.props['aria-label'] === h.t('纵轴刻度')).props.onChange({ target: { value: 'linear' } });
  await mounted.update();
  assert.equal(nodes(mounted.tree).find((n) => n.type === 'select' && n.props['aria-label'] === h.t('纵轴刻度')).props.value, 'linear');
});

const { chartOptions } = harness().load('chartOptions.ts');

test('time-series display converts saved seconds to chart milliseconds without a zero origin', () => {
  const options = chartOptions({ type: 'line', x: { type: 'time' }, series: [{ x: [1700000000, 1700000060], y: [2, 1], source: { table: 'metrics.score' } }] });
  assert.equal(options.xAxis.type, 'time');
  assert.equal(options.xAxis.min, 'dataMin');
  assert.equal(options.series[0].data[0].value[0], 1700000000000);
});

test('all six chart options use prepared data with zoom, null gaps and frontier markers', () => {
  const data = { title: 'Measured', type: 'scatter', series: [{ label: 'A', x: [1, 2], y: [3, null], ids: ['e1', 'e2'], frontier: [false, true], source: { table: 'quality' } }] };
  let options = chartOptions(data);
  assert.equal(options.series[0].data[1].itemStyle.color, '#139c70');
  assert.equal(options.series[0].data[1].value[1], null);
  assert.equal(options.series[0].data[0].experiment, 'e1');
  assert.equal(options.dataZoom.length, 2);
  for (const kind of ['line', 'bar', 'box']) {
    options = chartOptions({ ...data, type: kind, series: [{ ...data.series[0], box: [1, 2, 3, 4, 5] }] });
    assert.equal(options.series[0].type, kind === 'box' ? 'boxplot' : kind);
  }
  options = chartOptions({ ...data, type: 'heatmap', series: [{ label: 'matrix', x: ['x', 'y'], y: ['x', 'y'], z: [[1, null], [null, 1]] }] });
  assert.equal(options.series[0].data.length, 2);
  options = chartOptions({ ...data, type: 'lineage', nodes: [{ id: 'c', label: 'c', frontier: true }], links: [] });
  assert.equal(options.series[0].type, 'graph');
  assert.equal(options.series[0].roam, true);
});

test('Reports loads all experiment pages and the available figures', async () => {
  const calls = [];
  const h = harness({ transport: async (path) => {
    calls.push(path);
    const data = path === '/api/figures' ? [{ id: 'fig', title: 'Chart' }]
      : path.endsWith('offset=0') ? Array.from({ length: 500 }, (_, n) => ({ id: String(n) })) : [{ id: '500' }];
    return new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } });
  } });
  const { workbench } = h.load('workbench.ts');
  const rows = await workbench.experiments();
  assert.equal(rows.length, 501);
  assert.equal(rows.at(-1).id, '500');
  assert.equal((await workbench.figures())[0].title, 'Chart');
  assert.deepEqual(calls, ['/api/experiments?limit=500&offset=0', '/api/experiments?limit=500&offset=500', '/api/figures']);
});
