import assert from 'node:assert/strict';
import test from 'node:test';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { act, create } from 'react-test-renderer';
import { harness, nodes } from './renderHarness.mjs';

test('retired V1 pages stay out of the workbench', () => {
  for (const file of ['App.tsx', 'pages/RunView.tsx', 'pages/Hpo.tsx', 'pages/Verify.tsx', 'components/EvolutionStory.tsx']) {
    assert.equal(existsSync(join('src', file)), false, file);
  }
});

const t = (zh) => zh;
const ids = ['system','literature','proposals','evolution','trace','memory'];
const h = harness();
const { navigation } = h.load('workbench/types.ts');
const { MainNav } = h.load('workbench/MainNav.tsx');
const { RunNotice } = h.load('workbench/RunNotice.tsx');
const { decision, citedBy, pendingChoices, excerpt } = h.load('workbench/views/evidence.ts');

test('the top bar exposes deletion only for a writable selection and explains a running study', () => {
  const { DeleteStudyButton } = h.load('workbench/ToolPanel.tsx');
  let opened = 0;
  const shortcut = (run, readOnly = false, lang = t) => DeleteStudyButton({run, readOnly, t: lang, onDelete: () => opened++});
  assert.equal(shortcut(null), null);
  assert.equal(shortcut({state: 'completed'}, true), null);
  for (const run of [{state: 'running'}, {state: 'step2'}, {state: 'awaiting_approval', running: true}]) {
    const button = nodes(shortcut(run)).find(n => n.type === 'button');
    assert.equal(button.props.disabled, true);
    assert.match(button.props.title, /运行中/);
  }
  const ready = nodes(shortcut({state: 'completed'})).find(n => n.type === 'button');
  assert.equal(ready.props.disabled, false);
  assert.equal(ready.props.title, '删除当前研究');
  ready.props.onClick();
  assert.equal(opened, 1);
  assert.match(renderToStaticMarkup(shortcut({state: 'stopped'}, false, (_, en) => en)), /aria-label="Delete study"/);
});

test('deleting the selected study reloads the project, falls back and clears the last preference', async () => {
  const localValues = {'mars.study.p': '"b"', 'mars.study.other': '"b"'};
  let studies = ['a', 'b'];
  const reads = [];
  const workbenchApi = harness({realReact: true, transport: async path => {
    reads.push(path);
    return Response.json({data: studies.map(run_id => ({ref: {project_id: 'p', run_id}}))});
  }}).load('workbench/api.ts');
  const {useStudies} = harness({realReact: true, workbenchApi, localValues}).load('workbench/selection.ts');
  let app, selection;
  function Component() {
    selection = useStudies('p', 0);
    return null;
  }
  await act(async () => { app = create(createElement(Component)); });
  assert.equal(selection.rid, 'b');
  studies = ['a'];
  await act(async () => selection.onDeleted());
  assert.equal(selection.rid, 'a');
  assert.equal(localValues['mars.study.p'], undefined);
  act(() => selection.chooseRun('p', 'a'));
  assert.equal(localValues['mars.study.p'], '"a"');
  studies = [];
  await act(async () => selection.onDeleted());
  assert.equal(selection.rid, '');
  assert.equal(selection.selected, undefined);
  assert.equal(localValues['mars.study.p'], undefined);
  assert.equal(localValues['mars.study.other'], '"b"');
  assert.deepEqual(reads, Array(3).fill('/v1/projects/p/runs'));
  act(() => app.unmount());
});

test('one navigation with exactly six generic views and no project-specific code', () => {
  const base = 'src/workbench';
  const source = readdirSync(base, {recursive:true}).filter(path => /\.(ts|tsx|css)$/.test(path))
    .map(path => readFileSync(join(base,path),'utf8')).join('\n');
  assert.equal(source.match(/<nav\b/g)?.length,1);
  assert.deepEqual(Array.from(navigation, item => item[0]), ids);
  assert.deepEqual(Array.from(navigation, item => item[1]), ['系统视图','文献','提案','进化树','调用轨迹','经验库']);
  assert.equal(/PIMC|TF80|curve-demo|digits|Momery|对照实验|预算校准|双频对消|基线审计|\/api\//i.test(source),false);
  assert.match(readFileSync('src/main.tsx','utf8'),/workbench\/WorkbenchShell/);
});

test('both languages expose the same keyboard buttons and mark just the current view', () => {
  for (const lang of [t, (_,en) => en]) {
    const clicked = [];
    const nav = MainNav({view:'trace',t:lang,navigate:id => clicked.push(id)});
    const buttons = nodes(nav).filter(node => node.type === 'button');
    assert.equal(buttons.length,6);
    buttons.forEach(b => b.props.onClick());
    assert.deepEqual(clicked,ids);
    const html = renderToStaticMarkup(nav);
    assert.equal(html.match(/aria-current="page"/g).length,1);
    assert.match(html,lang === t ? /调用轨迹/ : /Call trace/);
  }
});

test('the review shortcut disappears only on the proposals page while approval is pending', () => {
  const visits = [];
  for (const state of ['awaiting_approval', 'waiting_approval']) {
    const props = {run: {state, approval: {id: 'a'}}, t, navigate: view => visits.push(view)};
    assert.equal(RunNotice({...props, view: 'proposals'}), null);
    const strip = RunNotice({...props, view: 'system'});
    assert.match(renderToStaticMarkup(strip), /前往确认/);
    nodes(strip).find(node => node.type === 'button').props.onClick();
  }
  assert.deepEqual(visits, ['proposals', 'proposals']);
});

test('rounds sort numerically, citations require full identities, final screening wins', () => {
  const {roundsOf} = h.load('workbench/ui.tsx');
  assert.deepEqual([...roundsOf([{round_id:'r10'},{round_id:'r2'}])],['r2','r10']);
  const row = {source_id:'S',run_id:'a',round_id:'r2',project_id:'x',selected:true,kept:false};
  assert.equal(excerpt({cards:[{mechanism:'finding',quote:'source text'}]}),'finding');
  assert.equal(decision(row),'excluded');
  assert.equal(decision({...row,kept:null}),'unknown');
  for (const source of [null,{...row,run_id:'b'},{...row,round_id:'r3'},{...row,project_id:'y'}]) {
    assert.equal(citedBy(row,[{citations:[{source}]}]).length,0);
  }
  assert.equal(citedBy(row,[{citations:[{source:row}],original_citations:[{source:row}]}]).length,1);
});

test('system summarizes recorded evidence without inventing paired validation or a successful conclusion', () => {
  const {buildStages} = h.load('workbench/views/stages.ts');
  const props = {t,run:{state:'completed',title:'A study',metric:'score'}};
  const measurement = {stage:'confirm',dataset:'set',pairs:[{seed:1},{seed:2}]};
  const observed = [{label:'gate.conclusion',state:'pass',events:1}];
  const unpaired = buildStages(props,[],[],[],[{kind:'candidate',measurements:[{...measurement,status:'conflict'}]}]);
  assert.doesNotMatch(unpaired[7].fact,/配对种子/);
  assert.equal(unpaired[8].tone,'muted');
  const paired = buildStages(props,observed,[],[],[{kind:'candidate',measurements:[{...measurement,status:'matched'}]}]);
  assert.equal(paired[7].fact,'2 个配对种子');
  assert.equal(paired[8].fact,'结论已通过');
});

test('approval sends the run revision, invalidates a stale selection on conflict and reloads', async () => {
  const run = {rounds:['r2','r10'],approval:{kind:'proposals',id:'ranking:proposals-2:human',payload:{choices:[{id:'p'}]}}};
  assert.equal(pendingChoices(run)[0].round_id,'r2');
  const sent = [];
  let refreshed = 0;
  class ApiError extends Error { status = 409; }
  const api = {
    runPath: () => '/v1/projects/a/runs/b',
    useQuery: () => ({data:{proposals:[]}}),
    request: async (url,body) => { sent.push([url,body]); throw new ApiError(); }, ApiError,
  };
  const renderer = harness({workbenchApi:api});
  const View = renderer.load('workbench/views/ProposalsView.tsx').default;
  const props = {run,t,revision:'run-version',refresh:() => refreshed++};
  const app = await renderer.mount(View,props);
  const button = () => nodes(app.tree).find(n => n.type === 'button' && n.props.className === 'primary');
  const choice = () => nodes(app.tree).find(n => n.type === 'input');
  assert.ok(button().props.disabled);
  choice().props.onChange({target:{checked:true}});
  await app.update();
  assert.equal(button().props.disabled,false);
  await button().props.onClick();
  await app.update({...props,revision:'new-version'});
  assert.equal(refreshed,1);
  assert.deepEqual(JSON.parse(JSON.stringify(sent)),[['/v1/projects/a/runs/b/approvals',
    {revision:'run-version',approval_id:run.approval.id,approve:['p']}]]);
  assert.match(app.html(),/审批内容已更新/);
  assert.ok(!choice().props.checked);
  assert.ok(button().props.disabled);
  app.unmount();
});
