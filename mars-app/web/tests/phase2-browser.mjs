// Run against a mounted read-only fixture with Playwright and local Chrome.
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import assert from 'node:assert/strict';

const { chromium } = createRequire(import.meta.url)('playwright');
const base = process.env.MARS_APP_BACKEND || 'http://127.0.0.1:8020';
const folder = resolve('../../local/phase2-screens');
const views = ['system','literature','proposals','evolution','trace','memory'];
const ready = ['.stage-grid','.source-entry','.plan-body','.evo-columns','.tr-tabs','.mem-columns[aria-busy="false"] .mem-evidence'];
const en = ['System','Literature','Proposals','Evolution','Call trace','Memory'];
const browser = await chromium.launch({channel: 'chrome', headless: true});
const issues = [], results = [];
const check = (value, message) => { if (!value) issues.push(message); };
await mkdir(folder, {recursive:true});
try {
  for (const width of [1280,560]) {
    const page = await browser.newPage({viewport: {width,height: 860}, locale:'zh-CN', colorScheme: 'light'});
    page.setDefaultTimeout(12000);
    let view;
    page.on('console', m => {
      if (['warning','error'].includes(m.type())) issues.push([view,width,m.type(),m.text().slice(0,180)]);
    });
    page.on('pageerror', e => issues.push([view,width,e.message.slice(0,180)]));
    await page.route('**/*', route => {
      const { pathname } = new URL(route.request().url());
      const method = route.request().method();
      if (pathname.startsWith('/api/') || (method !== 'GET' && !pathname.endsWith('/memory/screen'))) {
        issues.push([view,width,method,pathname]);
        return route.abort();
      }
      return route.continue();
    });
    await page.goto(base);
    await page.locator('.stage-grid').waitFor();
    assert.equal(await page.locator('nav button').count(),6);
    for (const [index,id] of views.entries()) {
      view = id;
      await page.locator('[data-view="' + id + '"]').click();
      await page.locator(ready[index]).first().waitFor();
      if (id === 'system') await page.locator('.stage-node').filter({hasText: '入选'}).waitFor();
      await page.waitForLoadState('networkidle');
      for (const lang of ['zh','en']) {
        if (lang === 'en') {
          await page.getByRole('button',{name:'English', exact:true}).click();
          await page.waitForFunction(() => document.documentElement.lang === 'en');
          const title = await page.locator('main h1').first().innerText();
          check(title.toLowerCase().includes(en[index].toLowerCase()), [view,width,title]);
        }
        await page.evaluate(() => document.fonts.ready);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        results.push({view,width,lang,overflow});
        check(overflow === 0,[view,width,lang,overflow]);
        if (lang === 'zh') {
          const path = resolve(folder, view + '-' + width + '.png');
          await page.screenshot({path,animations:'disabled'});
          if (width === 560 && view === 'system') await page.screenshot({path:resolve(folder,'narrow-560.png')});
        }
      }
      await page.getByRole('button',{name:'中文',exact:true}).click();
      await page.waitForFunction(() => document.documentElement.lang === 'zh-CN');
      const shot = name => page.screenshot({path:resolve(folder,name + '-' + width + '.png'), animations:'disabled'});
      if (view === 'literature') {
        await page.locator('.source-entry').first().click();
        await page.locator('.wb-drawer').waitFor();
        await shot('source');
        await page.keyboard.press('Escape');
      }
      if (view === 'proposals') {
        await page.locator('.plan-body').first().click();
        await page.locator('.proposal-detail .wb-code').first().waitFor();
        await shot('proposal-review');
        await page.keyboard.press('Escape');
      }
      if (view === 'trace') {
        await page.getByRole('button',{name:'拼接明细'}).click();
        await page.locator('.tr-dialog').waitFor();
        await shot('packing');
        await page.keyboard.press('Escape');
        await page.locator('.tr-view input[type=checkbox]').check();
        await page.locator('.tr-entry').first().waitFor();
        await shot('trace-failures');
      }
      if (view === 'memory') {
        await page.getByRole('button',{name:'项目经验总览'}).click();
        await page.locator('.mem-record').first().waitFor();
        await shot('library');
        await page.getByRole('button',{name:'本轮冻结快照'}).click();
        await page.locator('.mem-record').first().waitFor();
        await shot('snapshot');
      }
      if (view === 'system') {
        await page.locator('.stage-node').last().click();
        await page.locator('.stage-results').waitFor();
        await shot('inspector');
        await page.locator('dialog').waitFor();
        await page.keyboard.press('Escape');
        await page.locator('.segmented button').last().click();
        const svg = page.frameLocator('.panorama iframe').locator('svg');
        try { await svg.first().waitFor({timeout:3000}); } catch { issues.push([view,width,'No panorama']); }
        check(await page.frameLocator('.panorama iframe').locator('svg text').count() > 20,'Empty panorama');
        await page.screenshot({path:resolve(folder,'panorama-' + width + '.png')});
        await page.locator('.segmented button').first().click();
      }
    }
    await page.getByRole('button',{name:'深色'}).click();
    for (const [index,id] of views.entries()) {
      view = id;
      await page.locator('[data-view="' + id + '"]').click();
      await page.locator(ready[index]).first().waitFor();
      check(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth),[view,width,'dark']);
      if (id === 'evolution' || id === 'trace') await page.screenshot({path:resolve(folder,id + '-dark-' + width + '.png')});
    }
    await page.close();
    console.log(width, 'checked',results.length,'issues',issues.length);
  }
} finally {
  await writeFile(resolve(folder,'checks.json'), JSON.stringify({results,issues},null,2));
  if (issues.length) console.log(JSON.stringify(issues.slice(0,6)));
  await browser.close();
}
assert.equal(issues.length,0);
