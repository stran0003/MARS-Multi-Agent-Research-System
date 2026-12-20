import assert from 'node:assert/strict';
import test from 'node:test';
import { Suspense } from 'react';
import { harness, nodes } from './renderHarness.mjs';

const h = harness();
const { sysviewUrl } = h.load('sysviewBridge.ts');
const Panorama = h.load('workbench/views/Panorama.tsx').default;
const SystemView = h.load('workbench/views/SystemView.tsx').default;
const t = zh => zh;

test('the panorama bridge confines identity and preferences to same-origin query parameters', () => {
  const pid = '项目&run=other', rid = '/trial ?#1+%';
  for (const theme of ['dark','light','system']) {
    const url = new URL(sysviewUrl(pid, rid, 'en', theme), 'https://workbench.test');
    assert.equal(url.origin + url.pathname, 'https://workbench.test/api/sysview/page');
    assert.deepEqual([...url.searchParams], [
      ['project',pid], ['run',rid], ['lang','en'], ['theme',theme === 'dark' ? 'dark' : 'light'],
    ]);
  }
});

test('the system tab mounts the selected run only on demand', () => {
  const calls = [];
  const props = {pid:'p1',rid:'r1',t,navigate:(...args) => calls.push(args)};
  const stage = nodes(SystemView(props));
  assert.ok(!stage.some(node => node.type === Suspense));
  stage.find(node => node.type === 'button' && node.props.children === '原版全景架构图').props.onClick();
  assert.deepEqual(calls,[['system','panorama']]);
  for (const [pid,rid] of [['p1','r1'],['p1','r2'],['p2','r2']]) {
    const tree = SystemView({...props,pid,rid,target:'panorama'});
    const child = nodes(tree).find(node => node.type === Suspense).props.children;
    const frame = nodes(Panorama(child.props)).find(node => node.type === 'iframe');
    assert.equal(frame.props.src,sysviewUrl(pid,rid,'zh','light'));
    assert.equal(frame.props.srcDoc,undefined);
  }
});
