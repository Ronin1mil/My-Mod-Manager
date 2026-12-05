// Local only (tools/ci_local.py runs it; not in ci.yml): W&R's Graphics… dialog shows the game's setup-menu choices from
// media_soviet/config.ini, Quick presets and Save write them, the DirectX choice is kept, and /api/selfcheck reports W&R.
// Nothing is started: the game programs here are empty stand-ins and Play is never pressed.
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
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'modmanager-wrgfx-'));
const game = path.join(root, 'SovietRepublic'), ws = path.join(root, 'ws');
const cfgFile = path.join(game, 'media_soviet', 'config.ini');
for (const d of ['media_soviet/shaders_d3d11', 'media_soviet/workshop_wip']) fs.mkdirSync(path.join(game, d), { recursive: true });
fs.mkdirSync(ws);
fs.writeFileSync(cfgFile, ['$INT DIRECTX11 1', '$INT MONITOR 0', '$INT RESOLUTIONX 1920', '$INT RESOLUTIONY 1080', '$INT WINDOWED 1',
  '$INT GRAPHIC_DRAWDISTANCE 7000', '$INT GRAPHIC_SHADOWDETAIL 4', '$INT GRAPHIC_AA -1', '$TEXT LANGUAGE2 auto', '$TEXT HOTKEY_00 null', '$END', ''].join('\r\n'));
for (const exe of ['SOVIET64.exe', 'SOVIET.exe']) fs.writeFileSync(path.join(game, exe), '');

const port = await freePort();
const base = `http://127.0.0.1:${port}`;
const server = spawn(PY, ['-m', 'modmanager', '--no-browser', '--port', String(port)],
  { env: { ...process.env, MODMANAGER_FETCH_LOGOS: '0', MODMANAGER_INSTALL_SCAN: '0', MODMANAGER_CONFIG_DIR: path.join(root, 'cfg'), BROWSER: 'true', HOME: path.join(root, 'home') }, stdio: 'inherit' });
const post = (u, b) => fetch(base + u, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) });
let browser;
try {
  for (let i = 0; i < 80; i++) { try { await fetch(`${base}/api/games`); break; } catch { await new Promise(r => setTimeout(r, 100)); } }
  const pr = await post('/api/wrsr/paths', { game_dir: game, workshop_dir: ws });
  assert.equal(pr.status, 200, await pr.text());
  await post('/api/settings', { last_game: 'wrsr' });
  browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1300, height: 850 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => m.type() === 'error' && errors.push(m.text()));
  await page.goto(base);
  await page.waitForFunction(() => document.querySelector('#game') && document.querySelector('#game').value === 'wrsr', null, { timeout: 15000 })
    .catch(async () => { await page.selectOption('#game', 'wrsr'); });
  await page.waitForSelector('#wrgfx:not([hidden])', { timeout: 15000 });
  await page.click('#wrgfx');
  await page.waitForSelector('#gfx-save');
  assert.equal(await page.inputValue('select[data-gfx="GRAPHIC_SHADOWDETAIL"]'), '4');
  assert.equal(await page.inputValue('select[data-gfx="GRAPHIC_DRAWDISTANCE"]'), '7000');
  assert.equal(await page.inputValue('#gfx-exe'), 'SOVIET64.exe');
  assert.ok(await page.isChecked('input[data-gfx="WINDOWED"]'));
  await page.click('[data-quick="Low"]');
  assert.equal(await page.inputValue('select[data-gfx="GRAPHIC_SHADOWDETAIL"]'), '1');
  await page.uncheck('input[data-gfx="WINDOWED"]');
  await page.selectOption('#gfx-exe', 'SOVIET.exe');
  await page.click('#gfx-save');
  await page.waitForSelector('#gfx-save', { state: 'hidden' });
  const text = fs.readFileSync(cfgFile, 'latin1');
  for (const want of ['GRAPHIC_SHADOWDETAIL 1\r\n', 'GRAPHIC_DRAWDISTANCE 3000\r\n', 'GRAPHIC_AA 0\r\n', 'WINDOWED 0\r\n', 'HOTKEY_00 null\r\n', 'DIRECTX11 1\r\n'])
    assert.ok(text.includes(want), `config.ini should have ${want.trim()}:\n${text}`);
  assert.ok(text.trimEnd().endsWith('$END'), 'new keys go before $END');
  const g = await (await post('/api/wrsr/wrsr-graphics', {})).json();
  assert.equal(g.exe, 'SOVIET.exe');
  const sc = await (await fetch(`${base}/api/selfcheck`)).json();
  const wr = sc.games.find(x => x.id === 'wrsr');
  assert.ok(wr && wr.opened, 'W&R is open');
  const play = wr.checks.find(c => c.name === 'Play starts');
  assert.equal(play.status, 'ok');
  assert.ok(play.detail.endsWith('SOVIET.exe'), play.detail);
  assert.deepEqual(errors, []);
  console.log('wr-graphics: ok');
} finally {
  if (browser) await browser.close();
  server.kill();
  fs.rmSync(root, { recursive: true, force: true });
}
