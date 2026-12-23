// Exercise project setup and decision conflicts with isolated HTTP doubles.
// The only real network requests in this test load the web application.
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
const { chromium } = createRequire(import.meta.url)('playwright');
const base = process.env.MARS_APP_BACKEND || 'http://127.0.0.1:8020';
const browser = await chromium.launch({channel:'chrome',headless:true});
const page = await browser.newPage({viewport:{width:1280,height:800}});
page.setDefaultTimeout(7000);
const errors = [], decisions = [];
const ref = {project_id:'project',run_id:'study'};
const project = {project_id:'project',name:'Lab',connected:true,read_only:false};
let revision = 1, registered = false;
const summary = () => ({
  ref,title:'Review',state:revision > 2 ? 'completed' : 'awaiting_approval',rounds:['r1'],metric:'loss',direction:'lower',
  approval:revision > 2 ? null : {id:'pending-' + revision,kind:'proposals',payload:{choices:[{id:'A',title:'Alpha'}]}},
});
page.on('pageerror',error => errors.push(error.stack?.slice(0,230) || error.message));
await page.route('**/*',async route => {
  const req = route.request();
  const path = new URL(req.url()).pathname;
  const json = data => route.fulfill({json:{revision:'r' + revision,data,completeness:'complete',warnings:[],next_cursor:null}});
  if (path.startsWith('/api/')) {
    if (path === '/api/projects') return route.fulfill({json:{
      projects:registered ? [{id:'project',name:'Lab',connected:true,config:{},path:'lab'}] : [],default_parent:'',
    }});
    if (path === '/api/runs') return route.fulfill({json:[{id:'study',title:'Review',state:'completed'}]});
    if (path === '/api/discussions/current') return route.fulfill({contentType:'application/json',body:'null'});
    if (path === '/api/commands') return route.fulfill({json:[]});
    return route.fulfill({json:{options:[]}});
  }
  if (!path.startsWith('/v1/')) return route.continue();
  if (path.endsWith('/approvals')) {
    decisions.push(req.postDataJSON());
    revision++;
    if (revision === 2) return route.fulfill({status:409,json:{data:{detail:'Conflict'},completeness:'error'}});
    return json(ref);
  }
  if (req.method() !== 'GET') {
    errors.push('Unexpected request ' + path);
    return route.abort();
  }
  if (path === '/v1/projects') return json(registered ? [project] : []);
  if (path.endsWith('/runs')) return json([summary()]);
  if (path.endsWith('/study')) return json(summary());
  if (path.endsWith('/proposals')) return json({ref,proposals:[]});
  if (path.endsWith('/literature')) return json({ref,sources:[]});
  return json({ref,nodes:[],edges:[]});
});

const click = name => page.getByRole('button',{name,exact:true}).first().click();
const dialog = page.locator('dialog');
const frame = page.frameLocator('dialog iframe');
try {
  await page.goto(base);
  await page.locator('.wb-welcome').waitFor();
  await click('新建研究');
  await dialog.getByText('新建项目文件夹',{exact:true}).click();
  await frame.locator('.app-utility').waitFor();
  assert.match(await frame.locator('body').innerText(),/新建项目/);
  await dialog.getByRole('button',{name:'关闭'}).click();
  registered = true;
  await page.reload();
  await page.locator('.pending-strip button').click();
  const choice = page.getByRole('checkbox',{name:'Alpha'});
  await choice.check();
  await click('确认所选提案');
  await page.getByText(/审批内容已更新/).waitFor();
  await page.waitForFunction(() => !document.querySelector('article input')?.disabled);
  assert.equal(await choice.isChecked(),false);
  await choice.check();
  await click('确认所选提案');
  await page.locator('.pending-strip').waitFor({state:'hidden'});
  assert.deepEqual(decisions,[1,2].map(n => ({approval_id:'pending-' + n,revision:'r' + n,approve:['A']})));
  await click('新建研究');
  await page.getByLabel('研究名称').fill('A study');
  await page.getByLabel('研究目标').fill('Compare results');
  await click('检查研究约定');
  await dialog.getByText('确认并启动').waitFor();
  await page.keyboard.press('Escape');
  await page.keyboard.press('Control+k');
  await frame.locator('.command-input textarea').waitFor();
  await frame.locator('.command-input textarea').press('Control+k');
  await dialog.waitFor({state:'hidden'});
  await click('设置');
  await dialog.getByText('项目管理',{exact:true}).click();
  await frame.locator('.project-switch-page').waitFor();
  await frame.locator('.project-tile').first().click();
  await page.locator('.stage-grid').waitFor();
  await click('切换侧栏');
  assert.equal(await page.locator('.wb-side').evaluate(s => s.offsetWidth),56);
  assert.deepEqual(errors,[]);
  console.log('Empty project, new project wizard, approval 409/retry, contract review, assistant shortcut, project switch and sidebar OK');
} finally {
  if (errors.length) console.log(errors.slice(0,3));
  await browser.close();
}
