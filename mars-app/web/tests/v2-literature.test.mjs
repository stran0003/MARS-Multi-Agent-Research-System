import assert from 'node:assert/strict';
import test from 'node:test';
import { harness, nodes, visibleText } from './renderHarness.mjs';

const local = {round_id:'r1', source_id:'a', kind:'local', title:'module', source_name:'model.py',
  material_kind:'baseline_code', text:'def features():\n    return 1'};
const paper = {round_id:'r2', source_id:'b', kind:'literature', title:'module', authors:['A. Author'], kept:true};
const zh = zh => zh;
const en = (_, en) => en;

async function render(sources, t = zh) {
  const h = harness({workbenchApi:{
    runPath: () => '/run',
    useQuery: path => ({data:path.endsWith('/literature') ? {sources} : {proposals:[]}}),
  }});
  return h.mount(h.load('workbench/views/LiteratureView.tsx').default, {t});
}

test('local evidence identifies files and symbols in the list and the drawer', async () => {
  const view = await render([local, {...local,source_id:'c',title:'def features'},
    {...local,source_id:'d',source_name:'train.py',title:'def load'}]);
  const list = visibleText(view.html());
  assert.match(list,/本次研究未开启外部文献检索，以下为提案引用的本地项目资料。/);
  assert.match(list,/model\.py · 模块说明/);
  assert.match(list,/model\.py · def features/);
  assert.match(list,/train\.py · def load/);
  assert.match(list,/基线代码/);
  nodes(view.tree).find(node => node.props?.className === 'source-entry').props.onClick();
  await view.update();
  const drawer = view.html().split('<dialog')[1];
  assert.match(drawer,/<h2>model\.py · 模块说明<\/h2>/);
  assert.match(visibleText(drawer),/来源文件.*model\.py/);
  assert.ok(drawer.includes('<pre class="wb-code">' + local.text + '</pre>'));
});

test('English and older local records retain readable labels without missing filenames', async () => {
  const view = await render([local, {kind:'local',round_id:'r1',source_id:'c',title:'module'}],en);
  const html = view.html();
  assert.match(html,/External literature search was not enabled for this run; showing referenced local project materials\./);
  assert.match(html,/model\.py · Module overview/);
  assert.match(html,/Baseline code/);
  assert.match(html,/<strong>Module overview<\/strong>/);
  assert.match(html,/Local source/);
});

test('the local notice considers the selected round, even when a status filter hides publications', async () => {
  const view = await render([local,paper]);
  assert.match(view.html(),/<strong>module<\/strong>/);
  assert.match(view.html(),/A\. Author/);
  assert.doesNotMatch(view.html(),/未开启/);
  const [round,status] = nodes(view.tree).filter(node => node.type === 'select');
  status.props.onChange({target:{value:'unknown'}});
  await view.update();
  assert.doesNotMatch(view.html(),/未开启/);
  round.props.onChange({target:{value:'r1'}});
  await view.update();
  assert.match(view.html(),/未开启/);
  status.props.onChange({target:{value:'kept'}});
  await view.update();
  assert.match(view.html(),/暂无符合条件/);
  assert.doesNotMatch(view.html(),/未开启/);
});
