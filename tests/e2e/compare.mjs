// Browser test of the Compare tab, the Settings dialog (auto-update setting, off by default) and the update banner.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import net from 'node:net';
import path from 'node:path';
import assert from 'node:assert/strict';

import { PY } from './stub.mjs';
const { chromium } = createRequire(import.meta.url)('playwright');
const freePort = () => new Promise((res, rej) => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); }); s.on('error', rej); });
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'modmanager-cmp-'));
const user = path.join(root, 'user');
const port = await freePort();
const base = `http://127.0.0.1:${port}`;
const write = (p, t) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, t); };
for (const [f, deps] of [['Lib', []], ['A', ['Lib']], ['B', []], ['C', []]]) {
  write(path.join(user, 'mod', f, '.metadata/metadata.json'), JSON.stringify({ name: f, version: '1',
    relationships: deps.map(d => ({ rel_type: 'dependency', display_name: d })) }));
  write(path.join(user, 'mod', `${f}.mod`), `name="${f}"\npath="mod/${f}"\n`);
}
const server = spawn(PY, ['-m', 'modmanager', '--game', 'vic3', '--user-dir', user, '--workshop-dir', path.join(root, 'none'),
  '--no-browser', '--port', String(port)], { env: { ...process.env, MODMANAGER_FETCH_LOGOS: '0', MODMANAGER_CONFIG_DIR: path.join(root, 'cfg') }, stdio: 'inherit' });
const post = async (p, b = {}) => { const r = await fetch(base + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }); return r.json(); };
const get = async p => (await fetch(base + p)).json();
let browser;
try {
  for (let i = 0; i < 50; i++) { try { await fetch(`${base}/api/vic3/state`); break; } catch { await new Promise(r => setTimeout(r, 100)); } }
  const first = await post('/api/vic3/playsets', { name: 'Default', mods: ['local:Lib', 'local:A', 'local:B'] });
  const second = await post('/api/vic3/playsets', { name: 'Second', mods: ['local:C', 'local:Lib', 'local:A'] });
  await post(`/api/vic3/playsets/${first.id}/activate`);
  await post(`/api/vic3/playsets/${first.id}/update`, { auto_sort: false });
  await post(`/api/vic3/playsets/${second.id}/update`, { auto_sort: false });

  browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1300, height: 850 }, timezoneId: 'America/New_York' });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('dialog', d => d.accept());
  let injected = null, canSelf = false;
  await page.route('**/api/games', async route => {
    const r = await route.fetch(); const j = await r.json();
    if (injected) j.update = injected;
    if (canSelf) j.can_self_update = true;
    await route.fulfill({ json: j });
  });
  await page.goto(`${base}/#vic3`);
  await page.waitForSelector('#tabs button');
  await page.waitForSelector('#dlg[open]', { timeout: 3000 }).then(() => page.click('#p-cancel')).catch(() => {}); // first-run setup: skip like a user would
  await page.waitForFunction(() => !document.getElementById('dlg').open);
  await page.waitForSelector('#view .row');
  const rows = () => page.locator('#view .row .nm').allTextContents();
  const refresh = async () => { await page.click('#toolsbtn'); await page.click('#rescan'); await page.waitForTimeout(400); };  // pick up edits made outside the page
  const order = async pid => (await get('/api/vic3/state')).playsets.find(p => p.id === pid).mods.map(m => m.split(':')[1]);

  // ---- Compare: add what is only in the other playset
  await page.click('[data-tab=compare]');
  await page.waitForSelector('#cmpsel');
  await page.waitForSelector('text=Only in Default');
  assert.match(await page.textContent('#view'), /Only in Second/);
  assert.deepEqual(await page.locator('#view .cmp-h', { hasText: 'Only in Default' }).locator('xpath=following-sibling::div[1]').locator('.nm').allTextContents(), ['B']);
  await page.click('[data-cmp=add][data-id="local:C"]');
  await page.waitForFunction(() => !document.querySelector('[data-cmp=add]'));
  assert.ok((await order(first.id)).includes('C'));

  // ---- Compare: enabled/disabled differs -> "Match"
  await post(`/api/vic3/playsets/${second.id}/update`, { disabled: ['local:A'] });
  await refresh(); await page.click('[data-tab=order]'); await page.click('[data-tab=compare]');
  await page.waitForSelector('text=Enabled in one, disabled in the other');
  await page.click('[data-cmp=state][data-id="local:A"]');
  await page.waitForFunction(() => !document.querySelector('[data-cmp=state]'));
  assert.deepEqual((await get('/api/vic3/state')).playsets.find(p => p.id === first.id).disabled, ['local:A']);

  // ---- Compare: minimal "moved" set and "Match order"
  await post(`/api/vic3/playsets/${first.id}/update`, { disabled: [], mods: ['local:Lib', 'local:A', 'local:B', 'local:C'] });
  await post(`/api/vic3/playsets/${second.id}/update`, { disabled: [], mods: ['local:C', 'local:Lib', 'local:A', 'local:B'] });
  await refresh(); await page.click('[data-tab=order]'); await page.click('[data-tab=compare]');
  await page.waitForSelector('text=Loaded in a different order');
  await page.waitForFunction(() => [...document.querySelectorAll('#view .cmp-h + div .nm')].some(n => n.textContent === 'C'));  // fresh data, not the previous comparison
  const moved = await page.locator('#view .cmp-h', { hasText: 'different order' }).locator('xpath=following-sibling::div[position()<=4]').locator('.nm').allTextContents();
  assert.ok(moved.includes('C') && moved.length <= 2, `only the displaced mod(s) are listed, got ${moved}`);
  await page.click('[data-cmp=order]');
  await page.waitForSelector('text=These playsets are identical');
  assert.deepEqual(await order(first.id), ['C', 'Lib', 'A', 'B']);

  // ---- Compare: settings differences and the single-playset empty state
  await post(`/api/vic3/playsets/${second.id}/update`, { notes: 'hello', launch_args: ['-debug_mode'] });
  await refresh(); await page.click('[data-tab=order]'); await page.click('[data-tab=compare]');
  await page.waitForSelector('text=Settings that differ');
  assert.match(await page.textContent('#view'), /launch args/);
  await post(`/api/vic3/playsets/${second.id}/delete`);
  await page.reload(); await page.click('[data-tab=compare]');
  await page.waitForSelector('text=Create or import a second playset');

  // ---- Settings: auto-update check is OFF by default, toggling persists
  assert.equal((await get('/api/games')).settings.auto_update_check, false);
  await page.click('#appcfg');
  await page.click('[data-st=app]');
  assert.equal(await page.locator('#s-auto').isChecked(), false);
  assert.match(await page.textContent('#dlg'), /off by default/i);
  await page.check('#s-auto');
  await page.waitForSelector('#toast.on');
  assert.equal((await get('/api/games')).settings.auto_update_check, true);
  await page.uncheck('#s-auto');
  await page.waitForFunction(async () => (await (await fetch('/api/games')).json()).settings.auto_update_check === false);

  // ---- "Check now" renders the result; hostile release content is inert
  await page.route('**/api/update-check', route => route.fulfill({ json: {
    current: '0.1.0', latest: '9.9.9', update_available: true, status: 'update', message: 'Version 9.9.9 is available.',
    url: 'https://evil.example/phish', notes: '<img src=x onerror="window.__pwned=1"> notes', published: '2026-11-01', published_at: '2026-11-01T02:30:00Z', assets: [] } }));
  await page.click('#s-check');
  await page.waitForSelector('text=Version 9.9.9 is available.');
  assert.match(await page.locator('#s-result').innerText(), /Oct 31, 2026/, 'a time in UTC is shown in the viewer\'s own time zone (22:30 the day before in New York)');
  assert.equal(await page.locator('#s-result img').count(), 0, 'release notes are text, not HTML');
  assert.equal(await page.evaluate(() => window.__pwned), undefined);
  const href = await page.locator('#s-result a').getAttribute('href');
  assert.ok(href.startsWith('https://github.com/Ronin1mil/My-Mod-Manager/'), `off-repo link replaced, got ${href}`);
  assert.equal(await page.locator('#s-result a').getAttribute('rel'), 'noopener noreferrer');
  assert.equal(await page.locator('#s-now').count(), 0, 'a copy run from source cannot replace itself, so no download button');
  // the GitHub page button opens the project's own address in a new tab
  const [gh] = await Promise.all([page.waitForEvent('popup'), page.click('#s-github')]);
  assert.equal(gh.url().startsWith('https://github.com/Ronin1mil/My-Mod-Manager'), true, `opened ${gh.url()}`);
  await gh.close().catch(() => {});
  await page.click('#p-cancel');

  // ---- the packaged app: "Check now" offers Download and restart, shows progress, and recovers from an error
  canSelf = true; await page.reload(); await page.waitForSelector('#tabs button');
  await page.click('#appcfg'); await page.click('[data-st=app]'); await page.click('#s-check');
  await page.waitForSelector('#s-now');
  let posts = 0;
  await page.route('**/api/self-update', route => {
    if (route.request().method() === 'POST') { posts++; return route.fulfill({ json: { status: 'working', message: 'Downloading version 9.9.9…' } }); }
    return route.fulfill({ json: { status: 'error', message: 'The download failed (test).' } });
  });
  await page.click('#s-now');
  await page.waitForSelector('#s-prog:has-text("Downloading version 9.9.9")');
  await page.waitForFunction(() => !document.getElementById('s-now').disabled, null, { timeout: 8000 });  // error: button is usable again
  assert.equal(posts, 1);
  await page.waitForSelector('#toast.on:has-text("download failed")');
  await page.unroute('**/api/self-update');
  canSelf = false;
  await page.click('#p-cancel');

  // ---- Banner on start-up when an update is known; Dismiss persists per version
  injected = { current: '0.1.0', latest: '9.9.9', update_available: true, status: 'update', message: 'x',
    url: 'https://github.com/Ronin1mil/My-Mod-Manager/releases/tag/v9.9.9', notes: '', published: '', assets: [] };
  await page.reload();
  await page.waitForSelector('#banner:not([hidden])');
  assert.match(await page.textContent('#banner'), /Version 9\.9\.9 is available/);
  await page.click('#bn-dismiss');
  await page.waitForSelector('#banner[hidden]', { state: 'attached' });
  await page.reload();
  await page.waitForSelector('#view .row, #view .empty');
  assert.equal(await page.locator('#banner').isHidden(), true, 'dismissed version stays dismissed');
  injected = { ...injected, latest: '9.9.10', url: injected.url.replace('9.9.9', '9.9.10') };
  await page.reload();
  await page.waitForSelector('#banner:not([hidden])');  // a newer version shows again

  // ---- Rescan: the window is blocked with a progress card while it runs, and free again afterwards
  {
    const p4 = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    await p4.route('**/api/full-rescan', async r => { await new Promise(x => setTimeout(x, 1500)); r.continue(); });
    await p4.goto(`${base}/#vic3`); await p4.waitForSelector('#view .row, #view .empty');
    await p4.click('#toolsbtn'); await p4.click('#fullscan');
    await p4.waitForSelector('#block:not([hidden])');
    assert.equal(await p4.evaluate(() => document.getElementById('app').inert), true, 'the app behind the card is inert');
    assert.match(await p4.textContent('#blocktitle'), /Rescanning/);
    await p4.click('#cfg', { timeout: 500 }).then(() => assert.fail('a click got through'), e => assert.ok(!(e instanceof assert.AssertionError)));
    await p4.waitForSelector('#block', { state: 'hidden', timeout: 20000 });
    assert.equal(await p4.evaluate(() => document.getElementById('app').inert), false, 'usable again');
    await p4.close();
  }

  // ---- details panel: a mod with a Workshop id has an "Open in Workshop" button that asks the app to open its page
  {
    const p5 = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    await p5.route('**/api/vic3/state', async r => { const x = await r.fetch(); const j = await x.json(); j.mods.forEach(m => { if (m.id === 'local:A') m.remote_id = '3705667883'; }); await r.fulfill({ json: j }); });
    let asked = null;
    await p5.route('**/api/vic3/downloads', r => { asked = r.request().postDataJSON(); return r.fulfill({ json: { method: 'steam', opened: 1 } }); });
    await p5.goto(`${base}/#vic3`); await p5.waitForSelector('#view .row, #view .empty');
    await p5.click('[data-sel="local:A"]');
    await p5.click('#drawer [data-dl1="3705667883"]');
    await p5.waitForFunction(() => /Workshop page/.test(document.getElementById('toast').textContent));
    assert.deepEqual(asked, { ids: ['3705667883'], method: 'steam' });
    await p5.click('[data-sel="local:B"]').catch(() => {});
    await p5.close();
  }

  // ---- the "Workshop folders not shown" notice has an x that hides it until the app restarts
  {
    const p6 = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    await p6.route('**/api/vic3/state', async r => { const x = await r.fetch(); const j = await x.json(); j.unread = [{ id: '123', files: ['gui'], empty: false }]; await r.fulfill({ json: j }); });
    await p6.goto(`${base}/#vic3`); await p6.waitForSelector('#view .row, #view .empty');
    await p6.click('[data-tab=library]');
    await p6.waitForSelector('.warnbox');
    await p6.click('.warnbox [data-closenote]');
    await p6.waitForSelector('.warnbox', { state: 'detached' });
    await p6.click('[data-tab=order]'); await p6.click('[data-tab=library]');
    assert.equal(await p6.locator('.warnbox').count(), 0, 'stays closed');
    await p6.close();
  }

  // ---- Tools > Check for updates: says "up to date", or offers the newest version and asks the app to install it
  {
    const p3 = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    p3.on('dialog', d => d.accept());
    let reply = { status: 'current', message: 'You are up to date (1.0.0).', update_available: false };
    await p3.route('**/api/update-check', r => r.fulfill({ json: reply }));
    await p3.route('**/api/games', async route => { const r = await route.fetch(); const j = await r.json(); j.can_self_update = true; await route.fulfill({ json: j }); });
    let posted = null;
    await p3.route('**/api/self-update', r => { if (r.request().method() === 'POST') posted = r.request().postDataJSON(); return r.abort(); });
    await p3.goto(`${base}/#vic3`); await p3.waitForSelector('#view .row, #view .empty');
    await p3.click('#toolsbtn'); await p3.click('#updbtn');
    await p3.waitForFunction(() => /up to date/.test(document.getElementById('toast').textContent));
    reply = { status: 'update', message: 'Version 9.9.9 is available.', update_available: true, latest: '9.9.9', current: '1.0.0', url: 'https://github.com/Ronin1mil/My-Mod-Manager/releases/tag/v9.9.9' };
    await p3.click('#toolsbtn'); await p3.click('#updbtn');
    await p3.waitForFunction(() => true); await p3.waitForTimeout(500);
    assert.deepEqual(posted, { channel: 'stable' }, 'the stable channel is asked to install');
    await p3.close();
  }

  // ---- an update leaves exactly one window: the old app window waits for the new copy to be ready, then closes itself
  {
    const p2 = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    await p2.goto(`${base}/#vic3`); await p2.waitForSelector('#view .row, #view .empty');
    await p2.route('**/api/self-update', r => r.request().method() === 'POST' ? r.fulfill({ json: { status: 'restarting', message: 'Restarting…' } }) : r.abort());
    let asked = 0;
    await p2.route('**/api/games', r => { asked++; r.fulfill({ json: { ready: asked > 1, mode: 'window' } }); });
    await p2.evaluate(() => { selfUpdate(() => {}, false).catch(() => {}); }).catch(() => {});
    await new Promise(res => setTimeout(res, 11000));
    const gone = p2.isClosed() || /opened in a new window/.test(await p2.textContent('body').catch(() => 'opened in a new window'));
    assert.ok(gone, 'the old window must not stay on as a second copy');
    assert.ok(asked >= 2, 'it waited until the new copy said it was ready');
    // a browser tab is reloaded into the new version instead of closed
    const p3 = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    await p3.goto(`${base}/#vic3`); await p3.waitForSelector('#view .row, #view .empty');
    await p3.route('**/api/self-update', r => r.request().method() === 'POST' ? r.fulfill({ json: { status: 'restarting', message: 'Restarting…' } }) : r.abort());
    let navs = 0; p3.on('framenavigated', () => { navs++; });
    await p3.route('**/api/games', r => r.fulfill({ json: { ready: true, mode: 'browser' } }));
    await p3.evaluate(() => { selfUpdate(() => {}, false).catch(() => {}); }).catch(() => {});
    await p3.waitForTimeout(3500);
    assert.ok(navs >= 1, 'a tab reloads itself into the new version');
    await p3.close().catch(() => {});
  }

  assert.deepEqual(errors, [], 'no page errors');
  console.log('compare/settings e2e ok');
} finally {
  await browser?.close();
  server.kill();
  fs.rmSync(root, { recursive: true, force: true });
}
