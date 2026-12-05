// Browser test of the load-order list: drag and drop, arrow buttons, enable/disable, auto-sort on/off,
// "Sort now", the details drawer explanation, and persistence across a page reload.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import net from 'node:net';
import path from 'node:path';
import assert from 'node:assert/strict';
import { seed } from './seed.mjs';

import { PY } from './stub.mjs';
const { chromium } = createRequire(import.meta.url)('playwright');
const freePort = () => new Promise((res, rej) => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); }); s.on('error', rej); });
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'modmanager-order-'));
const user = path.join(root, 'user');
const port = await freePort();
const write = (p, t) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, t); };
// Lib <- A <- B ; C and D are free
for (const [f, name, deps] of [['Lib', 'Lib', []], ['A', 'A', ['Lib']], ['B', 'B', ['A']], ['C', 'C', []], ['D', 'D', []]]) {
  write(path.join(user, 'mod', f, '.metadata/metadata.json'), JSON.stringify({ name, version: '1',
    relationships: deps.map(d => ({ rel_type: 'dependency', display_name: d })) }));
  write(path.join(user, 'mod', `${f}.mod`), `name="${name}"\npath="mod/${f}"\n`);
}
// C is a one-file tweak, D an overhaul with many files, and both overwrite common/goods/x.txt
write(path.join(user, 'mod/C/common/goods/x.txt'), 'g = { }');
for (const f of ['x.txt', 'a.txt', 'b.txt', 'c.txt', 'd.txt', 'e.txt']) write(path.join(user, 'mod/D/common/goods', f), 'g = { }');
// a game log that names mod C twice, for Crash help
write(path.join(user, 'logs/error.log'), '[12:00:01][a.cpp:1]: Error: bad token in file: mod/C/common/goods/x.txt line: 3\n[12:00:02][a.cpp:1]: Error: bad value in file: mod/C/common/goods/y.txt line: 9\n[12:00:03][b.cpp:2]: EXCEPTION_ACCESS_VIOLATION at 0x1\n');
const server = spawn(PY, ['-m', 'modmanager', '--game', 'vic3', '--user-dir', user, '--workshop-dir', path.join(root, 'none'),
  '--game-version', '1.7.6', '--no-browser', '--port', String(port)],
  { env: { ...process.env, MODMANAGER_FETCH_LOGOS: '0', MODMANAGER_CONFIG_DIR: path.join(root, 'cfg') }, stdio: 'inherit' });
const base = `http://127.0.0.1:${port}`;
let browser;
try {
  for (let i = 0; i < 50; i++) { try { await fetch(`${base}/api/vic3/state`); break; } catch { await new Promise(r => setTimeout(r, 100)); } }
  await seed(base, 'vic3');
  browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1300, height: 800 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('dialog', d => d.accept());
  await page.goto(`${base}/#vic3`);
  await page.waitForSelector('#tabs button');
  await page.waitForSelector('#dlg[open]', { timeout: 3000 }).then(() => page.click('#p-cancel')).catch(() => {}); // first-run setup: skip like a user would
  await page.waitForFunction(() => !document.getElementById('dlg').open);

  const row = name => page.locator('#view .row').filter({ has: page.locator('.nm', { hasText: new RegExp(`^${name}$`) }) });
  const names = async () => page.locator('#view .row .nm').allTextContents();
  const apiOrder = async () => {
    const s = await (await fetch(`${base}/api/vic3/state`)).json();
    return s.playsets[0].mods.map(m => m.split(':')[1]);
  };
  const waitOrder = async expected => {
    for (let i = 0; i < 40; i++) { if (JSON.stringify(await names()) === JSON.stringify(expected)) return; await page.waitForTimeout(100); }
    assert.deepEqual(await names(), expected);
  };

  // Sort now reads the mods' files, then a report says what decided the order
  const sortNow = async () => {
    await page.click('#sortnow');
    await page.waitForSelector('#dlg[open] #srt-ok', { timeout: 8000 });
    return page.textContent('#dlg');
  };
  const closeReport = async () => { await page.click('#srt-ok'); await page.waitForFunction(() => !document.getElementById('dlg').open); };

  const addOnly = async sel => {   // add a mod; if it needs others the app asks first: take only this mod
    await page.click(sel);
    const ask = await page.waitForSelector('#dlg[open] #dep-only', { timeout: 1000 }).catch(() => null);
    if (ask) { await ask.click(); await page.waitForFunction(() => !document.getElementById('dlg').open); }
  };
  // --- auto-sort ON: adding in a bad order always yields a valid order
  await page.click('[data-tab=library]');
  for (const id of ['B', 'D', 'A', 'C', 'Lib']) await addOnly(`[data-add="local:${id}"]`);
  await page.click('[data-tab=order]');
  await page.waitForFunction(() => document.querySelectorAll('#view .row').length === 5);
  await waitOrder((await apiOrder()).map(id => id));   // the list shows what the server holds (a redraw may still be waiting for the click to finish)
  let n = await names();
  assert.ok(n.indexOf('Lib') < n.indexOf('A') && n.indexOf('A') < n.indexOf('B'), `valid order, got ${n}`);
  assert.deepEqual([...n].sort(), ['A', 'B', 'C', 'D', 'Lib']);
  assert.match(await page.textContent('#status'), /5 mods active/);
  assert.equal(await page.locator('#tabs button', { hasText: 'Warnings' }).textContent(), 'Warnings');

  // --- auto-sort ON: dragging a mod ABOVE its dependency is undone (the list stays valid)
  const before = await names();
  await row('B').locator('.h').dragTo(page.locator('#view .row').first());
  await page.waitForTimeout(500);
  n = await names();
  assert.ok(n.indexOf('Lib') < n.indexOf('A') && n.indexOf('A') < n.indexOf('B'), `auto-sort keeps it valid, got ${n}`);

  // --- auto-sort OFF: the manual order is kept and violations are flagged
  await page.uncheck('#auto');
  await page.waitForSelector('#sortnow', { state: 'visible' });
  await row('B').locator('.h').dragTo(page.locator('#view .row').first());
  await page.waitForTimeout(500);
  n = await names();
  assert.equal(n[0], 'B', `manual drag is honoured, got ${n}`);
  assert.deepEqual((await apiOrder())[0], 'B', 'server stored the manual order');
  assert.match(await page.textContent('#tabs'), /Warnings \(\d+\)/);
  assert.match(await page.textContent('#status'), /error/);
  await page.click('[data-tab=problems]');
  await page.waitForSelector('text=B must load after A');
  assert.ok(await page.locator('[data-fix=autosort]').count() >= 1);
  // warning settings: hiding "Wrong load order" removes it and the badge; showing all brings it back
  await page.click('#warn-cfg');
  await page.uncheck('[data-wc=wrong_order]');
  await page.click('#w-close');
  await page.waitForSelector('text=hidden by your warning settings');
  assert.equal(await page.locator('text=B must load after A >> visible=true').count(), 0);   // (a hidden hover tooltip may still hold old text)
  await page.click('#warn-cfg'); await page.click('#w-all'); await page.click('#w-close');
  await page.waitForSelector('text=B must load after A');

  // arrow buttons move by one
  await page.click('[data-tab=order]');
  const t0 = await names();
  await page.locator('#view .row').nth(1).locator('[data-mv$=",-1"]').click();
  await waitOrder([t0[1], t0[0], ...t0.slice(2)]);
  await page.locator('#view .row').nth(0).locator('[data-mv$=",1"]').click();
  await waitOrder(t0);
  // top row cannot move up, bottom cannot move down
  await page.locator('#view .row').first().locator('[data-mv$=",-1"]').click();
  await waitOrder(t0);

  // --- dragging shows where the mod will land (a line and a position chip), and the list reorders at once on drop
  {
    const t1 = await names(), last = t1[t1.length - 1];
    const h = await row(last).locator('.h').boundingBox();
    const first = await page.locator('#view .row').first().boundingBox();
    await page.mouse.move(h.x + h.width / 2, h.y + h.height / 2);
    await page.mouse.down();
    await page.mouse.move(first.x + 80, first.y + first.height / 2, { steps: 8 });
    await page.mouse.move(first.x + 80, first.y + 3, { steps: 4 });   // upper half of the first row: the gap above it
    await page.waitForSelector('#view .row.dropb');
    assert.equal(await page.locator('#view .row.dropb').count(), 1, 'one drop line');
    assert.equal(await page.locator('#view .row.dropb .nm').first().textContent(), t1[0], 'the line is above the first row');
    assert.match(await page.textContent('#dropchip'), /^Position 1 of 5$/);
    assert.equal(await page.locator('#view .row.drag').count(), 1, 'the dragged row is marked');
    await page.mouse.up();
    await waitOrder([last, ...t1.slice(0, -1)]);
    assert.equal(await page.locator('#dropchip').count(), 0, 'chip gone after the drop');
    assert.equal(await page.locator('#view .row.dropb, #view .row.dropa').count(), 0, 'line gone after the drop');
    await sortNow(); await closeReport();   // back to the valid order for the next steps
  }

  // --- one-click "Sort now" fixes everything
  const report = await sortNow();
  assert.match(report, /What decided the order/);
  assert.match(report, /C\s*before\s*D|D\s*before\s*C/);
  await closeReport();
  n = await names();
  assert.ok(n.indexOf('Lib') < n.indexOf('A') && n.indexOf('A') < n.indexOf('B'));
  assert.ok(n.indexOf('D') < n.indexOf('C'), `the small tweak C loads after the overhaul D, got ${n}`);
  await page.click('[data-tab=problems]');
  await page.waitForSelector('text=No problems found', {timeout: 3000}).catch(async e => { console.log('VIEW:', await page.textContent('#view')); throw e; });

  // --- Conflicts tab: pick the winner of a clash and the load order follows (and Sort now keeps the choice)
  await page.click('[data-tab=conflicts]');
  await page.waitForSelector('.pair');
  assert.match(await page.textContent('.pair'), /C\s*wins over\s*D/);
  await page.click('.pair [data-win]');
  await page.waitForSelector('.pair:has-text("D wins over C")');
  assert.equal(await page.locator('.pair .b:has-text("your choice")').count(), 1);
  await page.click('[data-tab=order]');
  n = await names();
  assert.ok(n.indexOf('D') > n.indexOf('C'), `D now loads after C, got ${n}`);
  await page.click('[data-tab=order]');
  await sortNow(); await closeReport();
  n = await names();
  assert.ok(n.indexOf('D') > n.indexOf('C'), `Sort now keeps the choice against its size rule, got ${n}`);

  // --- disabling a dependency raises the one-click enable fix, which also restores a valid order
  await page.click('[data-tab=order]');
  await row('Lib').locator('[data-tog]').uncheck();
  await page.click('[data-tab=problems]');
  await page.waitForSelector('text=A needs Lib');
  await page.click('[data-fix=enable]');
  await page.click('[data-tab=order]');
  await page.waitForFunction(() => document.querySelectorAll('#view .row.off').length === 0, null, {timeout: 5000});   // the fix is applied by the app, then the list redraws
  assert.equal(await page.locator('#view .row.off').count(), 0);
  assert.match(await page.textContent('#status'), /5 mods active/);

  // --- a redraw while the button is held down (late analysis result, window focus) must not eat the click
  {
    const box = row('D').locator('[data-tog]');
    const b = await box.boundingBox();
    // click at the edge of the square label, outside the 18px box itself: the whole square counts
    await page.mouse.move(b.x + b.width / 2 + 10, b.y + b.height / 2 + 8);
    await page.mouse.down();
    await page.evaluate(() => render());   // what analyse() / the focus rescan do
    await page.mouse.up();
    await page.waitForFunction(() => document.querySelectorAll('#view .row.off').length === 1);
    await row('D').locator('[data-tog]').check();
    await page.waitForFunction(() => document.querySelectorAll('#view .row.off').length === 0);
  }

  // --- removing a mod (✕) and re-adding it from the library
  await row('D').locator('[data-rm]').click();
  await page.waitForTimeout(300);
  assert.ok(!(await names()).includes('D'));
  await page.click('[data-tab=library]');
  await page.click('[data-add="local:D"]');
  await page.click('[data-tab=order]');
  await page.waitForFunction(() => [...document.querySelectorAll('#view .nm')].some(n => n.textContent.trim() === 'D'));   // the add is answered asynchronously
  assert.ok((await names()).includes('D'));

  // --- details drawer explains position; toggling the row selection closes it
  await page.click('[data-tab=order]');
  await page.locator('#view .nm', { hasText: /^B$/ }).click();
  await page.waitForSelector('#drawer.open');
  assert.match(await page.textContent('#drawer'), /Loads after A \(dependency\)/);
  await page.locator('#view .nm', { hasText: /^B$/ }).click();
  await page.waitForSelector('#drawer:not(.open)');

  // --- launch part: dialog lists enabled mods, dependency helper ticks what is needed
  page.removeAllListeners('dialog'); page.on('dialog', d => d.accept());
  await page.click('#launchpart');
  await page.waitForSelector('#dlg[open] [data-lp]');
  await page.click('#lp-none');
  await page.check('[data-lp="local:B"]');
  await page.waitForSelector('text=Needed but not ticked');
  await page.click('#lp-deps');
  assert.equal(await page.locator('[data-lp]:checked').count(), 3);  // B + A + Lib
  await page.click('#lp-cancel');

  // --- Crash help (beta): the log names C, so C is the first suspect; Disable and Enable again work from the list
  await page.click('[data-tab=crash]');
  await page.click('[data-crash=go]');
  await page.waitForSelector('.crash-s');
  assert.match(await page.textContent('.crash-s'), /^Most likelyC|Most likely\s*C/);
  assert.match(await page.textContent('.crash-r'), /access violation/);
  await page.click('.crash-s [data-crashoff]');
  await page.waitForFunction(() => document.querySelector('.crash-s [data-crashoff]').textContent === 'Enable again');
  await page.click('.crash-s [data-crashoff]');
  await page.waitForFunction(() => document.querySelector('.crash-s [data-crashoff]').textContent === 'Disable');
  await page.click('[data-tab=order]');

  // --- order and disabled state survive a reload
  await row('C').locator('[data-tog]').uncheck();
  await page.waitForTimeout(300);
  const saved = await names();
  await page.reload();
  await page.waitForSelector('#view .row');
  assert.deepEqual(await names(), saved);
  assert.equal(await page.locator('#view .row.off').count(), 1);
  assert.equal(await page.locator('#auto').isChecked(), false, 'auto-sort setting persisted');

  // --- two playsets keep independent orders
  // the New playset window asks for a name and which saves the playset starts with
  await page.click('#new');
  await page.waitForSelector('#np-name');
  assert.equal(await page.isChecked('[name=sv-mode][value=own]'), true, 'a new playset starts with no saves by default');
  // Victoria 3 always keeps a save folder per playset (Play asks where its saves come from), so there is no
  // "Use my existing saves" choice here
  assert.equal(await page.locator('[name=sv-mode][value=shared]').count(), 0);
  await page.fill('#np-name', 'Second');
  await page.press('#np-name', 'Enter');
  await page.waitForSelector('#title:has-text("Second")');
  assert.equal(await page.locator('#view .row').count(), 0);
  const second = (await (await fetch(`${base}/api/vic3/state`)).json()).playsets.find(p => p.name === 'Second');
  assert.equal(second.separate_saves, true, 'its own saves');

  // a folder of its own choosing: the path box shows with that option, an empty one is refused, Playset settings keeps it
  const chosen = path.join(root, 'my saves');
  await page.click('#new');
  await page.waitForSelector('#np-name');
  assert.equal(await page.isVisible('#sv-path'), false);
  await page.fill('#np-name', 'Third');
  await page.check('[name=sv-mode][value=folder]');
  await page.waitForSelector('#sv-path', { state: 'visible' });
  await page.click('#np-go');
  await page.waitForFunction(() => document.getElementById('toast').textContent.includes('Choose the folder'));
  await page.fill('#sv-path', chosen);
  await page.click('#np-go');
  await page.waitForSelector('#title:has-text("Third")');
  let third = (await (await fetch(`${base}/api/vic3/state`)).json()).playsets.find(p => p.name === 'Third');
  assert.deepEqual([third.separate_saves, third.saves_folder], [true, chosen]);
  await page.click('#cfg');
  await page.waitForSelector('#sv-card');
  assert.equal(await page.isChecked('[name=sv-mode][value=folder]'), true);
  assert.equal(await page.inputValue('#sv-path'), chosen);
  await page.check('[name=sv-mode][value=own]');
  await page.click('#c-save');
  await page.waitForFunction(() => !document.getElementById('dlg').open);
  third = (await (await fetch(`${base}/api/vic3/state`)).json()).playsets.find(p => p.name === 'Third');
  assert.deepEqual([third.separate_saves, third.saves_folder], [true, '']);
  await page.click('.ps >> text=Second');
  await page.waitForSelector('#title:has-text("Second")');
  await page.click('.ps >> text=Default');
  await page.waitForSelector('#title:has-text("Default")');
  assert.deepEqual(await names(), saved);

  assert.deepEqual(errors, [], 'no page errors');
  console.log('order e2e ok');
} finally {
  await browser?.close();
  server.kill();
  fs.rmSync(root, { recursive: true, force: true });
}
