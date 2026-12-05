'use strict';
let G = null, GI = null, S = null, A = null, C = null, P = null, CR = null, RW = null, RWT = null, RWF = {preset: 'continents', seed: '', code: '', path: '', adv: false, set: {}}, cmpWith = null, drag = null, tab = 'order', sel = null, flt = 'all', q = '', lastMissing = [];
const REPO_LINK = 'https://github.com/Ronin1mil/My-Mod-Manager/';
const STEAMCMD_URL = 'https://developer.valvesoftware.com/wiki/SteamCMD';   // Valve's own page: download and setup
const $ = i => document.getElementById(i);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
let gen = 0, logFile = '', reported = 0;
class Stale extends Error {}   // an answer for a game/playset the user has already left; dropped silently
const report = (message, stack, where) => {
  if (reported++ > 20) return;
  try { fetch('/api/client-error', {method: 'POST', headers: {'Content-Type': 'application/json'}, keepalive: true,
    body: JSON.stringify({message: String(message), stack: String(stack || ''), where: where || '', game: G || ''})})
    .then(r => r.json()).then(j => { if (j.log_file) logFile = j.log_file; }).catch(() => {}); } catch (e) { /* nothing more to do */ }
};
const call = async (url, b, raw) => {   // raw: a File/Blob sent as it is (a backup to restore)
  let r, j;
  try {
    r = await fetch(url, raw ? {method: 'POST', headers: {'Content-Type': raw.type || 'application/octet-stream'}, body: raw}
      : b === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)});
    j = await r.json();
  } catch (err) {  // server gone, or an answer that is not JSON
    const e = new Error(`Could not reach Ronin Mod Manager (${err.message}). Is its window still open?`);
    e.network = true; throw e;
  }
  if (!r.ok) { const e = new Error(j.error || 'Request failed'); e.body = j; e.status = r.status; if (j.log_file) logFile = j.log_file; throw e; }
  return j;
};
const api = async (p, b) => {
  if (S && S.no_mods && /^playsets\/nomods\/(update|autosort|enable|enable_all|disable_all|prune|delete|save-preset)$/.test(p)) {   // the built-in playset is read-only
    toast('The "No mods" playset cannot be changed. Press + New to make a playset of your own.', true); throw new Stale();
  }
  const g = gen, r = await call(`/api/${G}/${p}`, b); if (g !== gen) throw new Stale(); return r; };   // current game
const app = (p, b) => call('/api/' + p, b);        // app-wide
// GitHub gives times in UTC; show them in the viewer's own time zone (the date alone can be a day ahead of their calendar)
const when = r => { const d = new Date(r.published_at || ''); return isNaN(d) ? r.published : d.toLocaleString([], {dateStyle: 'medium', timeStyle: 'long'}); };
const GNAME = () => (S && S.game ? S.game.name : G);
const M = id => S.mods.find(m => m.id === id);
const cur = () => (S && S.playsets ? S.playsets.find(p => p.id === S.active) || (S.no_mods && S.no_mods.id === S.active ? S.no_mods : null) : null);
const nameOf = id => { const m = M(id); return id === '__vanilla__' ? 'Base game' : m ? m.name : id; };
const KINDS = {file: 'File', definition: 'Definition', patch: 'Patch', replace: 'Replace path', localization: 'Localization', vanilla: 'Base game'};
let toastT, U = null, T = null, tq = '';
// Workshop folders that exist on disk but were not read as mods: say so and why, instead of leaving them out silently
// Notices the user closed with the x stay closed until the app is restarted (not saved anywhere)
const closedNotes = new Set();
function unreadBox() {
  const u = (S && S.unread) || [], key = 'unread:' + G + ':' + u.map(x => x.id).join(',');
  if (!u.length || closedNotes.has(key)) return '';
  return `<div class="warnbox"><button class="sm" data-closenote="${esc(key)}" title="Hide this until the app is restarted" aria-label="Hide this notice" style="float:right">✕</button><b>${u.length} Workshop folder${u.length > 1 ? 's were' : ' was'} found but not shown as a mod.</b> ` +
    u.map(x => `<div><code>${esc(x.id)}</code>: ${x.empty ? 'empty. Steam has not downloaded this item (it may be removed, or still downloading).' : 'has no descriptor.mod or metadata.json, so it is not a mod this app can read. Files: ' + esc(x.files.join(', '))}</div>`).join('') + '</div>';
}
// Daily mod update alert (Settings > App, off by default): when a game opens the page asks the server, which asks Steam at
// most once a day; mods of the active playset with a newer version on Steam are named above the load order.
let autoUpdG = null;
function autoModUpdates() {
  if (!GI.settings.mod_update_alerts || autoUpdG === G || !S || !S.mods.some(m => m.remote_id)) return;
  const g = G; autoUpdG = g;
  api('mod-updates', {auto: true}).then(r => { if (g === G && !r.skipped) { U = r.items; render(); } }).catch(() => {});   // quiet: a failed daily check is not worth a message
}
function modUpdBox(p) {
  if (!U || !p) return '';
  const live = new Set(p.mods.filter(id => !p.disabled.includes(id))), up = U.filter(x => x.status === 'update' && live.has(x.id));
  const key = 'modupd:' + G + ':' + up.map(x => x.id).join(',');
  if (!up.length || closedNotes.has(key)) return '';
  return `<div class="warnbox"><button class="sm" data-closenote="${esc(key)}" title="Hide this until the app is restarted" aria-label="Hide this notice" style="float:right">✕</button>
    <b>${up.length} mod${up.length === 1 ? '' : 's'} in this playset ${up.length === 1 ? 'has' : 'have'} a newer version on ${up.every(x => x.kind === 'github') ? 'GitHub' : up.some(x => x.kind === 'github') ? 'Steam or GitHub' : 'Steam'}</b>: ${up.slice(0, 8).map(x => esc(x.name)).join(', ')}${up.length > 8 ? ` and ${up.length - 8} more` : ''}.
    <span class="mut">${up.some(x => x.kind !== 'github') ? "Steam normally downloads updates itself; if it has not, the Library tab has a button to open each mod's page. " : ''}${up.some(x => x.kind === 'github') ? 'Mods from GitHub are updated with the Update button in the Library tab.' : ''}</span></div>`;
}
function updPanel() {
  if (!U) return '';
  const up = U.filter(x => x.status === 'update'), unk = U.filter(x => x.status === 'unknown' && x.kind !== 'github').length, errs = U.filter(x => x.error);
  const hasSteam = U.some(x => x.kind !== 'github' && x.kind !== 'steam-error');
  return `<div class="pre"><h3>Mod updates <span class="b ${up.length ? 'warn' : 'ok'}">${up.length ? up.length + ' available' : 'all up to date'}${U.some(x => x.status === 'skipped') ? ` · ${U.filter(x => x.status === 'skipped').length} skipped` : ''}</span></h3>` +
    (up.map(x => x.kind === 'github'
      ? ghUpdateRow(x)
      : `<div class="row static"><span class="nm" style="cursor:default">${esc(x.name)}</span><span class="b">updated ${esc(new Date(x.remote * 1000).toLocaleDateString())}</span>
      <button class="sm" data-dl1="${esc(x.remote_id)}">Open in Steam</button></div>`).join('')) +
    U.filter(x => x.kind === 'github' && x.status === 'skipped').map(x => `<div class="row static"><span class="nm" style="cursor:default">${esc(x.name)}</span><span class="b gh">GitHub · ${esc(x.branch)}</span>
      <span class="b" title="${esc(x.message || '')}">skipped ${esc(String(x.remote).slice(0, 7))}${x.remote_date ? ' · ' + esc(ghDay(x.remote_date)) : ''}</span>
      <button class="sm" data-ghunskip="${esc(x.id)}" title="Offer this version again">Stop skipping</button> <button class="sm" data-ghupd="${esc(x.id)}">Update anyway</button></div>`).join('') +
    errs.map(x => `<p class="warn">${esc(x.name)}: ${esc(x.error)}</p>`).join('') +
    (unk ? `<p class="mut">${unk} mod(s) could not be compared (no Steam record yet, or the item is hidden).</p>` : '') +
    (hasSteam ? '<p class="mut">Steam normally downloads updates itself; open the page only if it has not.</p>' : '') + '</div>';
}
// ---- pictures and loading screens ----
// A mod's own picture (thumbnail.png and the like) comes from /api/<game>/thumb/<id>; a mod without one, or a game that has
// none, gets a coloured tile with its initials, so every card looks finished and nothing jumps when a picture arrives.
const hue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const initials = n => (String(n).match(/[A-Za-z0-9]+/g) || ['?']).slice(0, 2).map(w => w[0].toUpperCase()).join('');
function thumb(m, size = 'sm', i = 0, pick = true) {
  const src = `/api/${encodeURIComponent(G)}/thumb/${encodeURIComponent(m.id)}`;
  return `<span class="th ${size}" style="--h:${hue(m.name)};--i:${i}"${pick ? ` data-sel="${esc(m.id)}"` : ''}><b>${esc(initials(m.name))}</b>${m.exists === false ? '' : `<img alt="" loading="lazy" decoding="async" src="${src}">`}</span>`;
}
document.addEventListener('error', e => { const i = e.target; if (i && i.tagName === 'IMG' && i.closest && i.closest('.th')) i.remove(); }, true);   // no picture: the tile stays
document.addEventListener('load', e => { const i = e.target; if (i && i.tagName === 'IMG' && i.closest && i.closest('.th')) i.classList.add('ok'); }, true);
// The first start covers the whole window; switching games covers the middle only, with the game's own logo.
let bootAt = Date.now();
function bootDone() {
  const b = $('boot'); if (!b || b.classList.contains('gone')) return;
  setTimeout(() => { b.classList.add('gone'); setTimeout(() => b.remove(), 500); }, Math.max(0, 700 - (Date.now() - bootAt)));
}
function bootSay(t) { const m = $('bootmsg'); if (m) m.textContent = t; }
// A blocking card for a rescan: nothing behind it can be clicked or tabbed to until it is closed. pct = null: no number known
function block(on, title, msg, pct) {
  const b = $('block'); if (!b) return;
  $('app').inert = !!on; b.hidden = !on;
  if (!on) return;
  $('blocktitle').textContent = title || 'Working…'; $('blockmsg').textContent = msg || '';
  const bar = $('blockbar'); bar.classList.toggle('det', pct != null);
  bar.firstElementChild.style.width = pct == null ? '' : Math.max(3, Math.min(100, pct)) + '%';
  $('blocknum').textContent = pct == null ? '' : Math.round(pct) + ' %';
}
function busy(on, msg, id) {
  const b = $('busy'); if (!b) return;
  if (on) {
    $('busymsg').textContent = msg || 'Loading…';
    $('busylogo').innerHTML = id ? `<img alt="" src="/api/${encodeURIComponent(id)}/logo">` : '';
    const img = $('busylogo').querySelector('img'); if (img) img.onerror = () => img.remove();
  }
  b.classList.toggle('on', !!on);
}
const tools = open => { $('toolsmenu').hidden = !open; $('toolsbtn').setAttribute('aria-expanded', String(open)); };
$('toolsbtn').onclick = e => { e.stopPropagation(); tools($('toolsmenu').hidden); };
document.addEventListener('click', () => tools(false));
document.addEventListener('keydown', e => { if (e.key === 'Escape') tools(false); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && tab === 'rnw' && RWM && !(($('dlg') || {}).open)) { RWM = null; render(); } });   // Esc closes a map that is open
// ---- file trees ----
function mountTree(box, entries) {
  const root = {d: {}, f: []};
  for (const e of entries) { let n = root; const parts = e.path.split('/'); for (const part of parts.slice(0, -1)) n = n.d[part] ||= {d: {}, f: []}; n.f.push([parts[parts.length - 1], e.tag || '']); }
  const count = n => n.f.length + Object.values(n.d).reduce((a, c) => a + count(c), 0);
  const nodes = new Map();
  const kids = (n, key) => Object.keys(n.d).sort().map(k => { nodes.set(key + k, n.d[k]); return `<details data-k="${esc(key + k)}"><summary>${esc(k)}/ <span class="mut">${count(n.d[k])}</span></summary></details>`; }).join('') +
    n.f.sort((a, b) => a[0].localeCompare(b[0])).map(([nm, tag]) => `<div class="tf">${esc(nm)} ${tag}</div>`).join('');
  box.className = 'tree'; box.innerHTML = kids(root, '');
  box.addEventListener('toggle', e => { const d = e.target; if (d.open && !d.dataset.done) { d.dataset.done = 1; d.insertAdjacentHTML('beforeend', kids(nodes.get(d.dataset.k), d.dataset.k + '/')); } }, true);
}
async function loadFiles() { T = await api(`tree/${S.active}`); if (tab === 'files') render(); }
function viewFiles() {
  if (!T) { $('view').innerHTML = '<div class="empty">Loading…</div>'; loadFiles(); return; }
  const f = tq.toLowerCase(), list = T.files.filter(([p]) => !f || p.toLowerCase().includes(f)).slice(0, 4000);
  $('view').innerHTML = `<div class="bar"><input type="search" id="tq" placeholder="Filter files…" value="${esc(tq)}"></div>
    <p class="mut">What the game sees: every file of the enabled mods in load order, tagged with the mod that wins. ${T.total} files${list.length < T.total ? ` · showing ${list.length}` : ''}${T.truncated ? ' · list cut off' : ''}. <span class="b">2×</span> = more than one mod has this file.</p><div id="ft"></div>`;
  mountTree($('ft'), list.map(([p, w, c]) => ({path: p, tag: `<span class="mut">${esc(nameOf(T.mods[w]))}</span>${c > 1 ? ` <span class="b warn">${c}×</span>` : ''}`})));
  const qi = $('tq'); qi.oninput = () => { tq = qi.value; const pos = qi.selectionStart; viewFiles(); const n = $('tq'); n.focus(); n.setSelectionRange(pos, pos); };
}
function toast(msg, bad) {
  const t = $('toast'); t.textContent = msg; t.className = 'on' + (bad ? ' bad' : '');
  clearTimeout(toastT); toastT = setTimeout(() => t.className = '', 4500);
}
// Every click answers: the control that was used shows it is working (and a second click on it says so instead of doing
// nothing), and anything that takes longer than a moment shows "Working…" with the seconds, so nothing looks dead.
const ACTIVE = 'button, select, input[type=checkbox], input[type=radio], [data-add], [data-tog], [data-sel], [data-fix]';
let workN = 0, workT0 = 0, workTimer = null;
function working(on, what) {
  workN = Math.max(0, workN + (on ? 1 : -1));
  let pill = $('working');
  if (!pill) { pill = document.createElement('div'); pill.id = 'working'; pill.setAttribute('role', 'status'); pill.setAttribute('aria-live', 'polite'); document.body.appendChild(pill); }
  if (on && workN === 1) {
    workT0 = performance.now(); clearInterval(workTimer);
    const tick = () => {
      const dlg = $('dlg'), big = $('busy');
      if ((dlg && dlg.open) || (big && big.classList.contains('on'))) { workT0 = performance.now(); pill.className = ''; return; }   // waiting on the user, or the big loading screen says it
      const s = (performance.now() - workT0) / 1000;
      if (s < 0.35) return;
      pill.className = 'on';
      pill.textContent = s < 4 ? `Working${what ? ': ' + what : ''}…` : `Still working${what ? ': ' + what : ''}… ${Math.floor(s)} s. The app may be reading mods or checking playsets; it answers when that is done.`;
    };
    workTimer = setInterval(tick, 250);
  }
  if (!workN) { clearInterval(workTimer); workTimer = null; pill.className = ''; }
}
const label = el => !el ? '' : (el.tagName === 'SELECT' ? (el.selectedOptions[0] || {}).textContent || ''
  : el.getAttribute('aria-label') || el.textContent || el.title || '').replace(/\s+/g, ' ').trim().slice(0, 40);
// One click can reach several guarded handlers (the button's own and the page's): it is checked once, and the control stays
// marked until the last of them is done (el._wk counts them).
const seenEv = new WeakSet(), refusedEv = new WeakSet();
const guard = fn => async (...a) => {
  const ev = a[0] && a[0].target && a[0].type ? a[0] : null;
  if (ev && refusedEv.has(ev)) return;
  const first = !!ev && !seenEv.has(ev);
  if (ev) seenEv.add(ev);
  const el = ev && ev.target.closest ? ev.target.closest(ACTIVE) : null;
  if (first && el && el._wk) {   // a second click while the first is still running
    refusedEv.add(ev);
    if (el.type === 'checkbox' || el.type === 'radio') el.checked = !el.checked;   // the click flipped it; nothing was done
    toast(`Still working on "${label(el) || 'that'}"…`);
    return;
  }
  if (el) { el._wk = (el._wk || 0) + 1; el.classList.add('working'); el.setAttribute('aria-busy', 'true'); }
  working(true, el && ev.type === 'click' ? label(el) : '');
  try { await fn(...a); } catch (e) { if (!(e instanceof Stale)) fail(e, fn.name); }
  finally { working(false); if (el && !--el._wk) { el.classList.remove('working'); el.removeAttribute('aria-busy'); } }
};
// Show the real error where the user can see it, and keep a copy in the log file (see the Documents folder).
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// Steam said "too many requests": a bar counts down until the app may ask Steam again (the server refuses until then)
let rlTimer = null;
function showRateLimit(seconds) {
  let bar = $('ratelimit');
  if (!bar) { bar = document.createElement('div'); bar.id = 'ratelimit'; bar.setAttribute('role', 'status'); document.body.appendChild(bar); }
  const end = Date.now() + seconds * 1000;
  clearInterval(rlTimer);
  const tick = () => {
    const left = Math.max(0, Math.round((end - Date.now()) / 1000));
    bar.innerHTML = left ? `Steam is limiting requests (rate limit). You can try again in <b>${mmss(left)}</b>.` : 'Steam can be asked again now. <button class="sm" id="rl-x">OK</button>';
    if (!left) { clearInterval(rlTimer); $('rl-x').onclick = () => bar.remove(); }
  };
  tick(); rlTimer = setInterval(tick, 1000);
}
function fail(e, where) {
  if (e instanceof Stale) return;
  if (e.body && e.body.rate_limit) { showRateLimit(e.body.retry_in || 60); return; }
  toast(e.message, true);
  if (e.status >= 500 || !e.status) report(e.message, e.stack, where);
  if (e.status >= 500 || e.network) showFatal(e);
}
function showFatal(e) {
  const b = $('banner'); if (!b) return;
  b.hidden = false; b.className = 'bad';
  b.innerHTML = `<b>Something went wrong:</b> ${esc(e.message)}<br><span class="mut">Details were saved to <code>${esc(logFile || 'your Documents folder (Ronin Mod Manager/RoninModManager-errors.log)')}</code>.</span> <button class="sm" id="bn-x">Hide</button>`;
  $('bn-x').onclick = () => { b.hidden = true; };
}
window.addEventListener('error', ev => { if (ev.error instanceof Stale) return; report(ev.message, ev.error && ev.error.stack, `${ev.filename}:${ev.lineno}`); showFatal(new Error(ev.message)); });
window.addEventListener('unhandledrejection', ev => { const e = ev.reason; if (e instanceof Stale) { ev.preventDefault(); return; } report((e && e.message) || e, e && e.stack, 'promise'); });

async function load(rescanMsg) {
  T = null; P = null;
  S = await api('state');
  if (!cur()) { S.active = S.playsets.length ? S.playsets[0].id : S.no_mods.id; await api(`playsets/${S.active}/activate`, {}); }
  if (rescanMsg) {
    const d = S.diff, bits = [d.added && `${d.added} new`, d.updated && `${d.updated} updated`, d.removed && `${d.removed} removed`].filter(Boolean);
    const sc = rescanMsg.steamcmd_found;   // Refresh also looks for steamcmd when Settings has none
    toast((bits.length ? `Scan: ${bits.join(', ')} (${d.total} mods)` : `Scan: no changes (${d.total} mods)`) +
      (sc ? `. Found steamcmd: ${sc.steamcmd}${sc.steam_user ? ` (account ${sc.steam_user})` : ''}; it is now set in Settings` : ''));
  }
  setLogo(G); showImportButton(); applyUI();
  $('ghbtn').hidden = !S.game || S.game.kind !== 'paradox';
  if (S.github && S.github.job && S.github.job.state === 'running' && !ghBusy) ghJob(S.github.job.label, null).then(j => ghFinish(j, r => r.changed === false ? 'Already the newest version.' : 'Done.')).catch(() => {});   // the page was reloaded while a download ran
  document.title = GNAME() + ' · Ronin Mod Manager';
  render(); analyse(); banner(); pollUpdate(); autoModUpdates();
  if (S.setup_needed && !setupShown) { setupShown = true; openPaths(true); }
}
let polls = 0, setupShown = false;
function pollDownload(id) {
  setTimeout(guard(async () => {
    const job = (await api('downloads')).find(j => j.id === id), el = $('dlstat');
    if (!job) return;
    const items = Object.entries(job.items), done = items.filter(([, i]) => i.state === 'done').length;
    const failed = new Map();   // one line per reason: a missing login fails every item the same way
    items.filter(([, i]) => i.state === 'failed').forEach(([k, i]) => failed.set(i.message, [...(failed.get(i.message) || []), k]));
    const wait = job.state === 'waiting' ? `<div class="warn ratelimit">Steam is limiting downloads (rate limit). Trying again in <b>${mmss(job.retry_in || 0)}</b>.
      <button class="sm" data-dlretry="${esc(job.id)}">Retry now</button></div>` : '';
    if (el) el.innerHTML = `steamcmd: ${done}/${items.length} downloaded` + wait + [...failed].map(([msg, ks]) => `<div class="err">${ks.length > 3 ? `${ks.length} items` : ks.map(k => '#' + esc(k)).join(', ')}: ${esc(msg)}</div>`).join('') +
      (job.state === 'done' ? (S.game.kind === 'modules' ? `<div class="ok">Done. Installed into the game's <code>Modules</code> folder.</div>`
        : `<div class="ok">Done. Files are in <code>${esc(job.dir)}</code>${S.workshop_dir === job.dir ? '' : ' — add that folder as your Workshop folder in Settings so they are found.'}</div>`) : '');
    if (job.state === 'queued' || job.state === 'running' || job.state === 'waiting') pollDownload(id);
    else if (done) { await load(true); }
  }), 1500);
}
function pollUpdate() {
  if (!GI.update_pending || polls >= 15) return;
  polls++;
  setTimeout(guard(async () => { const st = await app('games'); GI.update = st.update; GI.update_pending = st.update_pending; GI.settings = st.settings; banner(); pollUpdate(); }), 1000);
}
// CK3: every change to the active playset goes straight into the game's files and the Paradox launcher's playset
function syncNote() {
  const g = A && A.game_sync; if (!g) return '';   // null for games that are only written at Play
  const miss = g.missing && g.missing.length ? ` <span class="warn" title="${esc(g.missing.join(', '))}">(${g.missing.length} not in the Paradox launcher yet: start it once so it finds them)</span>` : '';
  if (g.status === 'synced') return ` · <span class="ok" title="Written to dlc_load.json and to the Paradox launcher's playset &quot;${esc(g.playset)}&quot;, now its active one">✓ ${esc(GNAME())} and its launcher have this playset</span>` + miss;
  if (g.status === 'launcher_open') return ` · <span class="warn" title="The Paradox launcher keeps its own copy of its playsets while it runs">Close the Paradox launcher, then change something here: it still has its old playset</span>`;
  if (g.status === 'no_db') return ` · <span class="ok" title="No Paradox launcher database was found; the game reads dlc_load.json">✓ written to dlc_load.json</span>`;
  if (g.status === 'error') return ` · <span class="err" title="${esc(g.message || '')}">Could not update the game's playset (Play still works)</span>`;
  return '';
}
async function analyse() {
  const id = S.active, r = await api('analyse/' + id + '?fast=1');   // load-order problems: quick
  if (!S || id !== S.active) return;
  const keep = A && A.pid === id ? A : null;
  A = {...r, pid: id, conflicts: keep ? keep.conflicts : [], counts: keep ? keep.counts : {}, pending: true};
  render();
  const c = await api('conflicts/' + id);                          // file/definition conflicts: slow the first time, then kept by the app
  if (c.cancelled || !S || id !== S.active || !A) return;          // cancelled: a newer request replaced this scan
  Object.assign(A, c, {pending: false}); render();
}
let patchQ = Promise.resolve(), activateQ = Promise.resolve();
// Changes to the playset run one after another, each building on the answer to the previous one: a quick second click
// must add to the first click's result, not overwrite it. `fields` may be a function of the current playset.
function patch(fields) {
  const run = async () => {
    const p = cur(); if (!p) return;
    Object.assign(p, await api(`playsets/${p.id}/update`, typeof fields === 'function' ? fields(p) : fields));
    render(); analyse();
    if (tab === 'compare') loadCompare();
  };
  patchQ = patchQ.then(run, run);
  return patchQ;
}
// What mod `id` needs, and what those need in turn: {add: [ids not enabled in playset p], missing: [names/ids not installed]}.
const depMod = dep => S.mods.find(o => o.name === dep || String(o.remote_id) === dep || 'ugc_' + o.remote_id === dep);
function neededBy(id, p) {
  const on = x => p.mods.includes(x) && !p.disabled.includes(x);
  const add = [], missing = [], seen = new Set([id]), todo = [id];
  while (todo.length) {
    const m = M(todo.shift()); if (!m) continue;
    (m.dependencies || []).forEach(dep => {
      const dm = depMod(dep);
      if (!dm) { if (!missing.includes(dep)) missing.push(dep); return; }
      if (seen.has(dm.id)) return;
      seen.add(dm.id); todo.push(dm.id);
      if (!on(dm.id)) add.push(dm.id);
    });
  }
  return {add, missing};
}
// Ask whether to bring in what a mod needs. -> the ticked ids to add with it ([] = only the mod), or null (cancelled).
function askDeps(id, add, missing) {
  return new Promise(done => {
    const d = $('dlg');
    d.className = 'mid';
    const steamLink = x => /^\d{6,12}$/.test(x) ? ` <button class="sm" data-dep-steam="${esc(x)}">Open in Steam</button>` : '';
    d.innerHTML = `<h2 style="margin-top:0">${esc(nameOf(id))} needs other mods</h2>
      ${add.length ? `<p class="mut">Add these too? They are put before it in the load order.</p>
      <div style="max-height:40vh;overflow:auto">${add.map(x => `<label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:14px;margin:4px 0"><input type="checkbox" data-dep="${esc(x)}" checked> ${esc(nameOf(x))}</label>`).join('')}</div>` : ''}
      ${missing.length ? `<p class="warn">Not installed (subscribe in Steam, then Rescan):</p>${missing.map(x => `<p>${esc(x)}${steamLink(x)}</p>`).join('')}` : ''}
      <div class="dlg-btns"><button id="dep-cancel">Cancel</button><span><button id="dep-only">Only this mod</button>
      ${add.length ? ' <button id="dep-all" class="pri">Add with needed mods</button>' : ''}</span></div>`;
    const finish = v => { d.onclose = null; d.close(); done(v); };
    d.onclose = () => done(null);
    $('dep-cancel').onclick = () => finish(null);
    $('dep-only').onclick = () => finish([]);
    if (add.length) $('dep-all').onclick = () => finish([...d.querySelectorAll('[data-dep]')].filter(b => b.checked).map(b => b.dataset.dep));
    d.querySelectorAll('[data-dep-steam]').forEach(b => { b.onclick = () => api('downloads', {ids: [b.dataset.depSteam], method: 'steam'}).catch(() => {}); });
    d.showModal();
  });
}
// Add or switch on a mod; when it needs mods that are not enabled (or not installed), ask first.
async function addWithDeps(id) {
  const p = cur(); if (!p) return;
  const {add, missing} = neededBy(id, p);
  let extra = [];
  if (add.length || missing.length) { extra = await askDeps(id, add, missing); if (extra === null) { render(); return; } }
  const ids = [...extra, id];
  await patch(q => {
    const mods = q.mods.filter(x => x === id || !extra.includes(x) || q.mods.indexOf(x) < q.mods.indexOf(id));   // a needed mod listed after it moves before it
    const fresh = extra.filter(x => !mods.includes(x)), at = mods.indexOf(id);
    if (at >= 0) mods.splice(at, 0, ...fresh); else mods.push(...fresh, id);
    return {mods, disabled: q.disabled.filter(x => !ids.includes(x))};
  });
  if (extra.length) toast(`Added ${nameOf(id)} with ${extra.length} needed mod${extra.length === 1 ? '' : 's'}.`);
}
const WARN_CODES = {missing_module: 'Mod files missing', version_mismatch: 'Game version mismatch', metadata_error: 'Damaged mod metadata',
  missing_dependency: 'Missing dependency', disabled_dependency: 'Disabled dependency', incompatible: 'Incompatible mods',
  duplicate: 'Duplicate mod names', same_id: 'Same mod twice (same id)', cycle: 'Dependency cycle', wrong_order: 'Wrong load order'};
const wkey = () => 'mm-warn-' + G;
const hiddenCodes = () => { try { return JSON.parse(localStorage.getItem(wkey()) || '[]'); } catch { return []; } };
const visIssues = () => { const h = hiddenCodes(); return A ? A.issues.filter(i => !h.includes(i.code)) : []; };
const issuesOf = id => visIssues().filter(i => i.module === id);   // the warnings you have not hidden, like the Warnings tab
// TIP-PURE-START
const TIP_MAX = 8;
function fixLabel(f, nameFn) {   // the same words as the fix button on the Warnings tab
  if (!f) return '';
  return f.kind === 'enable' ? 'Enable ' + nameFn(f.id) : f.kind === 'disable' ? 'Switch off ' + nameFn(f.id) : 'Auto-sort';
}
function issueTip(list, nameFn, o = {}) {   // the full text of some warnings: severity, what is wrong, which mod, the fix; at most TIP_MAX, then "and N more"
  const L = Array.isArray(list) ? list : [];
  if (!L.length) return '';
  const part = L.slice(0, TIP_MAX).map(i => {
    const lines = [(i.severity === 'error' ? 'Error: ' : 'Warning: ') + String(i.message == null ? '' : i.message).slice(0, 600)];
    if (i.module) lines.push('Mod: ' + nameFn(i.module));
    const f = fixLabel(i.fix, nameFn);
    if (f) lines.push('Suggested fix: ' + f);
    return lines.join('\n');
  });
  const more = L.length - part.length;
  return (o.head ? o.head + '\n\n' : '') + part.join('\n\n') + (more > 0 ? '\n\n...and ' + more + ' more. Open the Warnings tab to see all of them.' : '');
}
// TIP-PURE-END
// ---- tooltips for warning indicators: a title attribute is not shown on keyboard focus, so these are a small popup ----
const tipAttr = t => `data-tip="${esc(t)}"`;
const tipFocus = t => `${tipAttr(t)} tabindex="0" role="note" aria-label="${esc(t.replace(/\n+/g, '. '))}"`;   // for things that are not buttons
const tipEl = document.createElement('div');
tipEl.id = 'tip'; tipEl.setAttribute('role', 'tooltip'); tipEl.hidden = true; document.body.appendChild(tipEl);
let tipFor = null, tipTimer = 0;
function tipHide() { clearTimeout(tipTimer); tipFor = null; tipEl.hidden = true; }
function tipShow(el) {
  const t = el.getAttribute('data-tip'); if (!t || !el.isConnected) return;
  tipFor = el; tipEl.textContent = t; tipEl.style.left = '0px'; tipEl.style.top = '0px'; tipEl.hidden = false;
  const r = el.getBoundingClientRect(), w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  let y = r.bottom + 6; if (y + h > innerHeight - 8 && r.top - h - 6 >= 8) y = r.top - h - 6;
  y = Math.max(8, Math.min(y, innerHeight - h - 8));   // a long list on a short window: as high as it needs, never off the bottom
  tipEl.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + 'px'; tipEl.style.top = y + 'px';
}
document.addEventListener('mouseover', e => {
  const el = e.target.closest ? e.target.closest('[data-tip]') : null;
  if (el === tipFor && el) return;
  clearTimeout(tipTimer); if (!el) { tipHide(); return; }
  tipFor = null; tipEl.hidden = true; tipTimer = setTimeout(() => tipShow(el), 250);
});
document.addEventListener('mouseout', e => { if (!e.relatedTarget) tipHide(); });
document.addEventListener('focusin', e => { const el = e.target.closest ? e.target.closest('[data-tip]') : null; if (el) { clearTimeout(tipTimer); tipShow(el); } else tipHide(); });
document.addEventListener('focusout', tipHide);
document.addEventListener('keydown', e => { if (e.key === 'Escape') tipHide(); });
['pointerdown', 'dragstart', 'wheel'].forEach(t => document.addEventListener(t, tipHide, true));
window.addEventListener('scroll', tipHide, true);
function warnBadge(id, w) {   // the badge on a mod row: hover or focus shows the warnings of that mod
  const t = issueTip(issuesOf(id), nameOf);
  return `<span class="b ${w}"${t ? ' ' + tipFocus(t) : ''}>${w === 'err' ? 'error' : 'warning'}</span>`;
}
function worst(id) {
  const is = issuesOf(id);
  return is.some(i => i.severity === 'error') ? 'err' : is.length ? 'warn' : '';
}
// "Outdated" means made for another major.minor game version ('1.13.*' on a 1.15.2 game). Looser than
// order.version_matches on purpose: a patch behind ('1.15.1' on 1.15.2) is not outdated, and '1.15*' (no dot) counts as
// '1.15.*'. '*' matches the rest; an empty side (mod states no version, or the game version was not read) matches.
function versionMatches(sup, game) {
  if (!sup || !game) return true;
  const s = String(sup).trim().replace(/^v/, '').split('.').slice(0, 2), g = String(game).trim().replace(/^v/, '').split('.');
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '*') return true;
    if (s[i].endsWith('*')) return (g[i] || '').startsWith(s[i].slice(0, -1));
    if (i >= g.length || g[i] !== s[i]) return false;
  }
  return true;
}
const isOutdated = m => !!(m && m.supported_version && S && S.game_version && !versionMatches(m.supported_version, S.game_version));
function outdatedBadge(m) {   // "outdated · 1.13.*": the mod names an older (or other) game version than the one installed
  return isOutdated(m) ? `<span class="b old" title="${esc(`Made for game version ${m.supported_version}; the game is ${S.game_version}`)}">outdated · ${esc(m.supported_version)}</span>` : '';
}
function badges(m, before = '') {   // `before` (a warning or error) sits just left of the Workshop/Local tag so that tag always ends the row
  return outdatedBadge(m) + (m.change === 'new' ? '<span class="b new">NEW</span>' : m.change === 'updated' ? '<span class="b new">UPDATED</span>' : '') +
    (m.multiplayer_synchronized === false ? '<span class="b warn" title="Not multiplayer synchronized">MP-unsafe</span>' : '') +
    (m.exists ? '' : '<span class="b err" title="This mod\'s folder was not found on disk">missing</span>') + before + ghBadge(m) + `<span class="b">${esc(m.source)}</span>`;
}
// ---- mods that come from GitHub (docs/27) ----
const ghOf = id => (S && S.github && S.github.mods && S.github.mods[id]) || null;
const ghDay = d => { const x = new Date(d || ''); return isNaN(x) ? '' : x.toLocaleDateString([], {dateStyle: 'medium'}); };
function ghBadge(m) {   // branch, short commit id and date of the installed copy
  const g = ghOf(m.id); if (!g) return '';
  const day = ghDay(g.date);
  return `<span class="b gh" title="${esc(`${g.repo} · branch ${g.branch} · commit ${g.commit}${day ? ' · ' + day : ''}${g.newer ? ' · a newer commit is on GitHub' : ''}`)}">GitHub · ${esc(g.branch)} · ${esc(g.commit.slice(0, 7))}${day ? ' · ' + esc(day) : ''}${g.newer ? ' · update' : ''}</span>`;
}
// A newer version of a GitHub mod: what it is, and three choices. Nothing is installed until Update now is pressed.
function ghUpdateRow(x) {
  const rel = x.release;
  return `<div class="row static" style="flex-wrap:wrap"><span class="nm" style="cursor:default">${esc(x.name)}</span><span class="b gh">GitHub · ${esc(x.branch)}</span>
    <span class="b">${esc(String(x.local).slice(0, 7))} → ${esc(String(x.remote).slice(0, 7))}${x.remote_date ? ' · ' + esc(ghDay(x.remote_date)) : ''}</span>${rel ? `<span class="b new" title="${esc(rel.name || '')}">${rel.kind === 'tag' ? 'tag' : 'release'} ${esc(rel.tag)}</span>` : ''}
    <button class="sm pri" data-ghupd="${esc(x.id)}">Update now</button><button class="sm" data-ghskip="${esc(x.id)}" data-ghcommit="${esc(x.remote)}" title="Do not offer this version again; a newer one will be offered">Skip this version</button><button class="sm" data-ghopen="${esc(x.open_url)}" title="${rel ? 'The release page' : 'The commit page'} on GitHub, in your browser">Open on GitHub</button>
    ${x.message ? `<div class="mut" style="flex-basis:100%;padding-left:2px">Newest change: “${esc(x.message)}”</div>` : ''}</div>`;
}
// A Steam copy in this playset that has a GitHub copy in the library: offer to swap (never done by itself)
function ghSwapBox(p) {
  const sw = ((S.github && S.github.swaps) || []).filter(s => p && p.mods.includes(s.from) && !p.mods.includes(s.to));
  const key = 'ghswap:' + G + ':' + (p ? p.id : '') + ':' + sw.map(s => s.from).join(',');
  if (!sw.length || closedNotes.has(key)) return '';
  return `<div class="warnbox"><button class="sm" data-closenote="${esc(key)}" title="Hide this until the app is restarted" aria-label="Hide this notice" style="float:right">✕</button>` +
    sw.map(s => { const g = ghOf(s.to); return `<div><b>${esc(s.to_name)}</b>: this playset uses ${s.from_source === 'workshop' ? 'the Steam copy' : 'another copy'}, and a GitHub copy${g ? ` (${esc(g.branch)}, ${esc(g.commit.slice(0, 7))})` : ''} is in your library.
      <button class="sm" data-ghswap="${esc(s.to)}" data-ghfrom="${esc(s.from)}" title="Takes the Steam copy's place in this playset, at the same position. The Steam subscription and its folder are left alone.">Use the GitHub copy in this playset</button></div>`; }).join('') + '</div>';
}
function ghDrawer(m, p) {
  const g = ghOf(m.id), swaps = (S.github && S.github.swaps) || [];
  let h = '';
  if (g) {
    const day = ghDay(g.date), lat = g.latest && g.latest.commit ? g.latest : null;
    h += `<h3>From GitHub</h3><p><a href="${esc(g.url)}" target="_blank" rel="noopener noreferrer">${esc(g.repo)}</a> · branch <b>${esc(g.branch)}</b> · ${g.method === 'git' ? 'git' : 'downloaded as an archive'}</p>
      <p class="mut">Installed commit <code>${esc(g.commit.slice(0, 7))}</code>${day ? ' from ' + esc(day) : ''}${g.message ? `: “${esc(g.message)}”` : ''}</p>
      ${g.newer && lat ? `<p class="warn">Newer on GitHub: <code>${esc(lat.commit.slice(0, 7))}</code>${lat.date ? ' from ' + esc(ghDay(lat.date)) : ''}${lat.message ? `: “${esc(lat.message)}”` : ''}${g.release ? ` (${g.release.kind === 'tag' ? 'tag' : 'release'} ${esc(g.release.tag)})` : ''}</p>
        <p><button class="sm pri" data-ghupd="${esc(m.id)}">Update now</button> <button class="sm" data-ghskip="${esc(m.id)}" data-ghcommit="${esc(lat.commit)}">Skip this version</button> <button class="sm" data-ghopen="${esc(g.open_url)}">Open on GitHub</button></p>` : ''}
      ${g.skipped ? `<p class="mut">Skipped version: <code>${esc(g.skipped.commit.slice(0, 7))}</code>${g.skipped.date ? ' from ' + esc(ghDay(g.skipped.date)) : ''}${g.skipped.message ? `: “${esc(g.skipped.message)}”` : ''} <button class="sm" data-ghunskip="${esc(m.id)}">Stop skipping</button> <button class="sm" data-ghopen="${esc(g.open_url)}">Open on GitHub</button></p>` : ''}
      <p><button class="sm" data-ghupd="${esc(m.id)}">Update from GitHub</button> ${g.can_undo ? `<button class="sm" data-ghundo="${esc(m.id)}" title="Goes back to the version before the last update; pressing it again goes forward again">Undo the last update (${esc(g.previous.commit.slice(0, 7))})</button> ` : ''}<button class="sm" data-ghforget="${esc(m.id)}" title="The files stay; this app stops comparing them with GitHub">Stop following GitHub</button></p>`;
    h += swaps.filter(s => s.to === m.id && p.mods.includes(s.from)).map(s =>
      `<p><button class="sm" data-ghswap="${esc(m.id)}" data-ghfrom="${esc(s.from)}">Use this instead of ${esc(s.from_source === 'workshop' ? 'the Steam copy' : 'the other copy')} in this playset</button></p>`).join('');
  }
  h += swaps.filter(s => s.from === m.id).map(s => {
    const x = ghOf(s.to);
    return `<h3>A GitHub copy exists</h3><p class="mut">${esc(s.to_name)}${x ? ` (${esc(x.branch)}, ${esc(x.commit.slice(0, 7))})` : ''} has the same id as this mod.</p>` +
      (p.mods.includes(m.id) && !p.mods.includes(s.to) ? `<p><button class="sm" data-ghswap="${esc(s.to)}" data-ghfrom="${esc(m.id)}">Use the GitHub copy in this playset</button></p>` : '');
  }).join('');
  return h;
}
// A GitHub job (add, update, undo) runs on the server; this window shows how far it is and can cancel it.
// `start` makes the request that starts it (null: only follow one that is already running).
let ghBusy = false;
async function ghJob(title, start) {
  if (start) await start();
  const d = $('dlg'); d.className = 'mid'; ghBusy = true;
  d.innerHTML = `<h2 style="margin-top:0">${esc(title)}</h2><p id="gh-stage" class="mut">Starting…</p><div class="pbar det" id="gh-bar"><i style="width:3%"></i></div><div class="mut" id="gh-num"></div>
    <p class="mut">This can take a while for a big mod. Closing this window does not stop it; Cancel does.</p>
    <div class="dlg-btns"><span></span><span><button id="gh-cancel">Cancel</button></span></div>`;
  d.showModal();
  $('gh-cancel').onclick = () => { $('gh-cancel').disabled = true; api('github/cancel', {}).catch(() => {}); };
  try {
    for (;;) {
      await new Promise(r => setTimeout(r, 700));
      const j = (await api('github/job')).job;
      if (!j) return null;
      if (j.state !== 'running') return j;
      const st = $('gh-stage'); if (!st) continue;
      st.textContent = j.stage || ''; $('gh-bar').firstElementChild.style.width = Math.max(3, j.percent) + '%'; $('gh-num').textContent = `${j.percent} %  ·  ${mmss(j.elapsed)}`;
    }
  } finally { ghBusy = false; if (d.open) d.close(); }
}
async function ghFinish(j, ok) {
  if (!j) return;
  await load();
  if (j.state === 'done') toast(ok(j.result || {}));
  else if (j.state === 'cancelled') toast('Cancelled. Nothing was changed.');
  else toast(j.error || 'That did not work.', true);
}
async function ghUpdateMod(id, discard) {
  const name = nameOf(id);
  let j;
  try { j = await ghJob(`Updating ${name}`, () => api('github/update', {id, discard_changes: !!discard})); }
  catch (e) {
    if (e.status === 409 && e.body && e.body.needs_discard) {
      if (confirm(`${e.message}\n\nFiles: ${(e.body.dirty || []).slice(0, 8).join(', ')}\n\nUpdate anyway and lose those changes?`)) return ghUpdateMod(id, true);
      return;
    }
    throw e;
  }
  if (U && j && j.state === 'done') U = U.map(x => x.id === id ? {...x, status: 'current'} : x);
  await ghFinish(j, r => r.changed ? `Updated ${name} to ${String(r.commit).slice(0, 7)}. Its details panel has an Undo button.` : `${name} is already the newest version.`);
}
async function ghUndoMod(id) {
  const name = nameOf(id);
  await ghFinish(await ghJob(`Going back: ${name}`, () => api('github/undo', {id})), r => `${name} is back at ${String(r.commit).slice(0, 7)}.`);
}
function openGithubAdd() {
  const d = $('dlg'); d.className = 'mid'; let info = null;
  d.innerHTML = `<h2 style="margin-top:0">Add a mod from GitHub</h2>
    <p class="mut">Paste the address of a public repository. It is downloaded into ${esc(GNAME())}'s mod folder as a local mod, and <b>Check mod updates</b> then tells you when the author has pushed a newer version. Nothing is downloaded until you press <b>Download</b>.</p>
    <label>Repository</label><input type="text" id="gh-repo" placeholder="https://github.com/owner/repo" maxlength="300" autocomplete="off" spellcheck="false">
    <label>Branch (empty: the repository's main branch)</label><input type="text" id="gh-branch" maxlength="100" autocomplete="off" spellcheck="false">
    <div id="gh-info" style="margin-top:12px"></div>
    <div class="dlg-btns"><span></span><span><button id="gh-x">Cancel</button> <button id="gh-look">Look up</button> <button id="gh-go" class="pri" disabled>Download</button></span></div>`;
  d.showModal();
  const reset = () => { info = null; $('gh-go').disabled = true; $('gh-info').innerHTML = ''; };
  $('gh-repo').oninput = reset; $('gh-branch').oninput = reset;
  $('gh-x').onclick = () => d.close();
  $('gh-look').onclick = guard(async () => {
    $('gh-look').disabled = true; $('gh-info').innerHTML = '<span class="mut">Asking GitHub…</span>';
    try { info = await api('github/lookup', {repo: $('gh-repo').value, branch: $('gh-branch').value}); }
    catch (e) { reset(); $('gh-info').innerHTML = `<div class="warnbox">${esc(e.message)}</div>`; return; }
    finally { $('gh-look').disabled = false; }
    const c = info.commit, sz = info.size_mb ? `about ${info.size_mb} MB on GitHub (with its history)` : 'small';
    $('gh-info').innerHTML = `<div class="pre"><div><b>${esc(info.owner)}/${esc(info.repo)}</b> · branch <b>${esc(info.branch)}</b></div>${info.description ? `<div class="mut">${esc(info.description)}</div>` : ''}
      <div>Newest commit <code>${esc(c.sha.slice(0, 7))}</code>${c.date ? ' from ' + esc(ghDay(c.date)) : ''}${c.message ? `: “${esc(c.message)}”` : ''}</div>
      <div class="mut">Size: ${esc(sz)}. License: ${esc(info.license || 'none stated')}. ${info.method === 'git' ? 'Downloaded with git: only the newest files, and updates are small.' : 'Git was not found on this PC, so it is downloaded as one archive.'}</div>
      ${info.notes.map(n => `<div class="warn" style="margin-top:6px">${esc(n)}</div>`).join('')}
      ${info.tracked.length ? `<div class="warn" style="margin-top:6px">Already added as '${esc(info.tracked[0])}'.</div>` : ''}
      <div><label>Folder name in the mod folder</label><input type="text" id="gh-folder" maxlength="80" value="${esc(info.folder)}"></div></div>`;
    $('gh-go').disabled = info.tracked.length > 0;
  });
  $('gh-go').onclick = guard(async () => {
    if (!info) return;
    const i = info, folder = $('gh-folder').value.trim();
    d.close();
    await ghFinish(await ghJob(`Adding ${i.owner}/${i.repo}`, () => api('github/add', {repo: i.url, branch: i.branch, folder})),
      r => `Added ${r.name}. It is in the Library; add it to a playset, or swap it in for the Steam copy.`);
  });
}
$('ghbtn').onclick = () => openGithubAdd();


// A redraw between mouse-down and mouse-up replaces the element under the pointer and the click is lost (the late
// analysis result and the window-focus rescan both redraw). So a redraw asked for while a button is held waits for the
// release; the click that follows the release draws by itself, and a redraw still waiting runs just after it.
let pressed = false, redrawLater = false;
const release = () => {
  pressed = false;
  if (redrawLater) setTimeout(() => { if (redrawLater && !pressed) render(); }, 30);
};
document.addEventListener('pointerdown', () => { pressed = true; setTimeout(release, 4000); }, true);   // the timer: never wait forever
['pointerup', 'pointercancel', 'dragend'].forEach(t => document.addEventListener(t, release, true));
function render() {
  if (pressed || drag !== null) { redrawLater = true; return; }   // not under a button being held, nor in the middle of a drag
  redrawLater = false;
  if (!S || !cur()) return;
  const p = cur(), errs = visIssues().filter(i => i.severity === 'error').length; if (!p) return;
  tipHide();   // the elements under a tooltip are drawn again
  renderPlaysets();
  $('psfixed').innerHTML = `<div class="ps fixed ${S.no_mods.id === S.active ? 'on' : ''}" data-ps="${esc(S.no_mods.id)}" title="Starts the game with no mods: use it to check whether a problem comes from a mod or from the game"><span>No mods</span><span class="mut">${S.no_mods.mods.length || ''}</span></div>`;
  document.body.classList.toggle('nomods', !!p.virtual);
  $('title').textContent = p.name;
  $('auto').checked = p.auto_sort;
  $('undo').disabled = !!p.virtual || !p.can_undo; $('redo').disabled = !!p.virtual || !p.can_redo;
  $('undo').title = p.can_undo ? `Undo the last change to this playset (Ctrl+Z, ${p.can_undo} step${p.can_undo === 1 ? '' : 's'} back)` : 'Nothing to undo';
  const nIss = visIssues().length, nCon = A && !A.pending ? A.conflicts.filter(x => x.severity !== 'info' && !x.vanilla).length : 0;
  $('tabs').innerHTML = [['order', 'Load order', ''], ['library', 'Library', ` (${S.mods.length})`], ['problems', 'Warnings', nIss ? ` (${nIss})` : ''], ['conflicts', 'Conflicts', A && A.pending ? ' …' : nCon ? ` (${nCon})` : ''], ['files', 'Files', ''], ['compare', 'Compare', ''], ['presets', 'Presets', ''], ['crash', 'Crash help (beta)', ''], ['rnw', 'Random New World (beta)', '']].filter(([k]) => tabAvailable(k))
    .map(([k, l, c]) => TAB_ICONS[k]   // Crash help and Random New World (beta) have no icon
      ? `<button data-tab="${k}" class="${tab === k ? 'on' : ''}" ${k === 'problems' && nIss ? tipAttr(issueTip(visIssues(), nameOf, {head: `Warnings (${nIss})`})) : `title="${l}${c}"`}>${ico(k, 'tic')}<span class="tl">${l}</span><span class="tc">${c}</span></button>`
      : `<button data-tab="${k}" class="${tab === k ? 'on' : ''}">${l}</button>`).join('');
  const active = p.mods.length - p.disabled.length;
  $('status').innerHTML = `${esc(GNAME())}${S.game_version ? ` ${esc(S.game_version)}` : ''} · ${active} mod${active === 1 ? '' : 's'} active` +
    (errs ? ` · <span class="err" ${tipFocus(issueTip(visIssues().filter(i => i.severity === 'error'), nameOf))}>${errs} error${errs === 1 ? '' : 's'}</span>` : A && nIss ? ` · <span class="warn" ${tipFocus(issueTip(visIssues(), nameOf))}>${nIss} warning${nIss === 1 ? '' : 's'}</span>` : '') + syncNote();
  ({order: viewOrder, library: viewLibrary, problems: viewProblems, conflicts: viewConflicts, compare: viewCompare, presets: viewPresets, files: viewFiles, crash: viewCrash, rnw: viewRnw})[tab](p);
  drawer();
  navSync();
}

function viewOrder(p) {
  if (p.virtual) {
    $('view').innerHTML = `<div class="empty">${esc(p.notes)}<br><span class="mut">Press ▶ Play to start ${esc(GNAME())} without mods.${p.mods.length ? ' (The game\'s own required modules are still loaded.)' : ''}</span></div>`;
    return;
  }
  const bar = `<div class="bar"><span class="mut">Top loads first, bottom wins.</span><span class="grow"></span>
    <button class="sm" data-bulk="enable_all">Enable all</button><button class="sm" data-bulk="disable_all">Disable all</button>
    <button class="sm" data-bulk="prune" title="Remove mods that are no longer installed">Prune</button></div>`;
  const live = p.mods.filter(id => !p.disabled.includes(id)).map(M).filter(Boolean);
  const hero = live.length ? `<div class="hero"><div class="hero-t"><b>${live.length} active mod${live.length === 1 ? '' : 's'}</b><span class="mut">${esc(GNAME())}${S.game_version ? ' ' + esc(S.game_version) : ''}</span></div>
    <div class="hero-strip">${live.slice(0, 16).map((m, i) => thumb(m, 'md', i, false)).join('')}${live.length > 16 ? `<span class="more">+${live.length - 16}</span>` : ''}</div></div>` : '';
  $('view').innerHTML = hero + modUpdBox(p) + ghSwapBox(p) + bar + p.mods.map((id, i) => {
    const m = M(id), off = p.disabled.includes(id), w = worst(id);
    return `<div class="row ${off ? 'off' : ''} ${id === sel ? 'sel' : ''}" data-i="${i}">
      <span class="h" draggable="true">⠿</span><span class="n">${i + 1}</span>
      <label class="tick"><input type="checkbox" data-tog="${esc(id)}" ${off ? '' : 'checked'}></label>${m ? thumb(m, 'sm') : ''}
      <span class="nm" data-sel="${esc(id)}">${esc(m ? m.name : id + ' (not installed)')}</span>${(p.mod_notes || {})[id] ? `<span class="mnote" title="Your note: ${esc(p.mod_notes[id])}" aria-label="Has a note">✎</span>` : ''}
      ${m ? badges(m, w && !off ? warnBadge(id, w) : '') : (w && !off ? warnBadge(id, w) : '')}
      <button class="sm" data-mv="${i},-1">↑</button><button class="sm" data-mv="${i},1">↓</button><button class="sm" data-rm="${esc(id)}">✕</button></div>`;
  }).join('') || '<div class="empty">This playset is empty.<br>Add mods from the Library tab.</div>';
}

// Library sorting: by name, by where the mod comes from (Workshop / Local), by its tags, or source then tag.
// The tags come from each mod's own descriptor or metadata, read at every scan and kept in the library file.
const SORTS = {name: 'Name', source: 'Workshop, then Local', 'source-tag': 'Workshop / Local, then tag', tag: 'Tag', used: 'Most playsets first', fav: 'Favourites first'};
let libUse = {}, favOnly = false;
// "Up to date only": Workshop mods their author updated on or after the day a game version came out (dates from the game's
// Steam patch notes, asked for when the filter is first turned on; mod dates come from Steam's own install record).
let upOnly = false, upKey = 'year', GVER = null;
const YEAR = 365 * 86400, dayOf = t => t - (t % 86400), shortDate = t => new Date(t * 1000).toLocaleDateString([], {dateStyle: 'medium'});
const upVersions = () => (GVER && GVER.g === G ? GVER.versions : []);
function upCut() {
  const v = upVersions().find(x => 'v:' + x.version === upKey);
  return v ? dayOf(v.date) : Date.now() / 1000 - YEAR;
}
const upLabel = () => { const v = upVersions().find(x => 'v:' + x.version === upKey); return v ? `game ${v.version} (${shortDate(v.date)})` : 'the last 12 months'; };
const updDate = m => upOnly && m.updated ? `<span class="mut" title="When its author last updated it on the Workshop">upd. ${esc(shortDate(m.updated))}</span>` : '';
let libSort = 'source-tag', libTag = '', libView = 'cards';
try { libSort = localStorage.getItem('libSort') || libSort; } catch (e) { /* storage blocked: the default is fine */ }
try { libView = localStorage.getItem('libView') === 'list' ? 'list' : 'cards'; } catch (e) { /* default */ }
if (!SORTS[libSort]) libSort = 'source-tag';
const SRC_ORDER = {workshop: 0, local: 1};
const SRC_NAME = {workshop: 'Workshop', local: 'Local'};
const byName = (a, b) => a.name.localeCompare(b.name, undefined, {sensitivity: 'base'});
const firstTag = m => ((m.tags || []).slice().sort((a, b) => a.localeCompare(b, undefined, {sensitivity: 'base'}))[0]) || '';
function libGroups(list) {
  // -> [{h: header text, sub: [...]|null, mods}] in display order
  const srcKey = m => (m.source in SRC_ORDER ? m.source : 'local');
  const cmpTag = (a, b) => (firstTag(a) === '' ? 1 : 0) - (firstTag(b) === '' ? 1 : 0) || firstTag(a).localeCompare(firstTag(b), undefined, {sensitivity: 'base'}) || byName(a, b);
  const grp = (items, key, label, order) => {
    const m = new Map();
    items.forEach(x => { const k = key(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); });
    return [...m.entries()].sort(order).map(([k, v]) => ({key: k, h: label(k), mods: v}));
  };
  if (libSort === 'name') return [{h: '', mods: list.slice().sort(byName)}];
  if (libSort === 'used') return [{h: '', mods: list.slice().sort((a, b) => (libUse[b.id] || 0) - (libUse[a.id] || 0) || byName(a, b))}];
  if (libSort === 'fav') { const fav = new Set(S.fav_mods || []), f = list.filter(m => fav.has(m.id)).sort(byName), o = list.filter(m => !fav.has(m.id)).sort(byName); return [f.length && {h: '★ Favourites', mods: f}, o.length && {h: f.length ? 'Everything else' : '', mods: o}].filter(Boolean); }
  if (libSort === 'tag') return grp(list.slice().sort(cmpTag), firstTag, k => k || 'No tags', (a, b) => (a[0] === '') - (b[0] === '') || a[0].localeCompare(b[0], undefined, {sensitivity: 'base'}));
  const bySrc = grp(list, srcKey, k => SRC_NAME[k], (a, b) => SRC_ORDER[a[0]] - SRC_ORDER[b[0]]);
  if (libSort === 'source') return bySrc.map(g => ({...g, mods: g.mods.sort(byName)}));
  return bySrc.map(g => ({...g, sub: grp(g.mods.sort(cmpTag), firstTag, k => k || 'No tags', (a, b) => (a[0] === '') - (b[0] === '') || a[0].localeCompare(b[0], undefined, {sensitivity: 'base'}))}));
}
function libRow(m, p) {
  const inn = p.mods.includes(m.id), tags = (m.tags || []).slice(0, 4);
  const fav = (S.fav_mods || []).includes(m.id), n = libUse[m.id] || 0;
  return `<div class="row ${m.id === sel ? 'sel' : ''}"><button class="star ${fav ? 'on' : ''}" data-favmod="${esc(m.id)}" title="${fav ? 'Remove from favourites' : 'Add to favourites'}" aria-label="Favourite">${fav ? '★' : '☆'}</button><span class="nm" data-sel="${esc(m.id)}" title="${esc(m.root)}">${esc(m.name)}</span><span class="mut" title="How many of your playsets contain this mod">${n} playset${n === 1 ? '' : 's'}</span>${updDate(m)}${tags.map(t => `<span class="tg">${esc(t)}</span>`).join('')}${badges(m)}
        <button class="sm" data-add="${esc(m.id)}" ${inn || !m.exists ? 'disabled' : ''}>${inn ? '✓ Added' : '+ Add'}</button></div>`;
}
function libCard(m, p) {
  const inn = p.mods.includes(m.id), tags = (m.tags || []).slice(0, 2), fav = (S.fav_mods || []).includes(m.id), n = libUse[m.id] || 0;
  return `<div class="mc ${m.id === sel ? 'sel' : ''}">${thumb(m, 'cover')}
    <button class="star ${fav ? 'on' : ''}" data-favmod="${esc(m.id)}" title="${fav ? 'Remove from favourites' : 'Add to favourites'}" aria-label="Favourite">${fav ? '★' : '☆'}</button>
    <div class="mc-b"><span class="nm" data-sel="${esc(m.id)}" title="${esc(m.root)}">${esc(m.name)}</span>
      <div class="mc-m">${badges(m)}${tags.map(t => `<span class="b">${esc(t)}</span>`).join('')}</div>
      <div class="mc-f"><span class="mut">${n} playset${n === 1 ? '' : 's'}</span>${updDate(m)}<button class="sm" data-add="${esc(m.id)}" ${inn || !m.exists ? 'disabled' : ''}>${inn ? '✓ Added' : '+ Add'}</button></div></div></div>`;
}
const libItems = (mods, p) => libView === 'cards' ? `<div class="mcs">${mods.map(m => libCard(m, p)).join('')}</div>` : mods.map(m => libRow(m, p)).join('');
function viewLibrary(p) {
  if (libTag && !(libTag in (S.tag_counts || {}))) libTag = '';   // a tag of another game
  const f = q.toLowerCase();
  libUse = {}; S.playsets.forEach(ps => ps.mods.forEach(id => { libUse[id] = (libUse[id] || 0) + 1; }));
  const fv = new Set(S.fav_mods || []);
  if (upOnly && !(GVER && GVER.g === G)) upOnly = false;   // another game: its versions were never asked for
  const cut = upOnly ? upCut() : 0;
  const shown = S.mods.filter(m => (!f || m.name.toLowerCase().includes(f) || (m.tags || []).some(t => t.toLowerCase().includes(f))) && (!libTag || (m.tags || []).includes(libTag)) && (!favOnly || fv.has(m.id)));
  const list = upOnly ? shown.filter(m => m.updated && m.updated >= cut) : shown;
  const old = upOnly ? shown.filter(m => m.updated && m.updated < cut).length : 0, undated = upOnly ? shown.filter(m => !m.updated).length : 0;
  const upOpts = upOnly ? upVersions().map(v => `<option value="v:${esc(v.version)}" ${'v:' + v.version === upKey ? 'selected' : ''}>Since game ${esc(v.version)} (${esc(shortDate(v.date))})</option>`).join('') +
    `<option value="year" ${upKey === 'year' ? 'selected' : ''}>Updated in the last 12 months</option>` : '';
  const upNote = upOnly ? `<div class="row static"><span class="mut" style="white-space:normal">Showing ${list.length} mod${list.length === 1 ? '' : 's'} updated on the Workshop since ${esc(upLabel())}${upVersions().length ? ', the first patch note naming that version' : ''}. Hidden: ${old} older${undated ? `, ${undated} with no Workshop date (local mods)` : ''}. An older mod often still works: this only shows which ones their authors updated.</span></div>` : '';
  const rem = S.removed.length ? `<div class="row static"><span class="warn">Removed since last scan:</span> ${S.removed.map(r => esc(r.name)).join(', ')}</div>` : '';
  const tagOpts = Object.entries(S.tag_counts || {}).map(([t, n]) => `<option value="${esc(t)}" ${t === libTag ? 'selected' : ''}>${esc(t)} (${n})</option>`).join('');
  const rows = libGroups(list).map(g => (g.h ? `<div class="grp">${esc(g.h)} <span class="mut">${g.sub ? g.sub.reduce((n, s) => n + s.mods.length, 0) : g.mods.length}</span></div>` : '') +
    (g.sub ? g.sub.map(s => `<div class="grp sub">${esc(s.h)} <span class="mut">${s.mods.length}</span></div>` + libItems(s.mods, p)).join('') : libItems(g.mods, p))).join('');
  $('view').innerHTML = `<div class="bar"><input type="search" id="q" placeholder="Search name or tag…" value="${esc(q)}">
    <select id="lib-sort" title="Sort the library" aria-label="Sort">${Object.entries(SORTS).map(([k, n]) => `<option value="${k}" ${k === libSort ? 'selected' : ''}>Sort: ${n}</option>`).join('')}</select>
    <select id="lib-tag" title="Show only mods with this tag" aria-label="Tag"><option value="">All tags</option>${tagOpts}</select>
    <button id="libview" title="Switch between pictures and a plain list">${libView === 'cards' ? '☰ List' : '▦ Pictures'}</button><button id="favonly" class="${favOnly ? 'on' : ''}" title="Show only your favourite mods">★ Favourites only</button><button id="uponly" class="${upOnly ? 'on' : ''}" title="Show only Workshop mods their authors updated since the newest game version (the first time, asks Steam for the dates of the game's versions)">✓ Up to date only</button>${upOnly ? `<select id="upsince" title="Updated since" aria-label="Updated since">${upOpts}</select>` : ''}<button id="addall">Add all shown</button><button id="modupd" title="Ask Steam which Workshop mods, and GitHub which mods added from GitHub, have a newer version">Check mod updates</button></div>${upNote}${updPanel()}${ghSwapBox(p)}${unreadBox()}${rem}` +
    (rows || `<div class="empty">No mods found.<br>${S.user_dir ? 'Drop a mod archive (.zip, .tar.gz) here to install one, or check the folders in Settings.' : esc(GNAME()) + ' user folder not found. Set it in Settings → Game folders.'}</div>`);
  $('lib-sort').onchange = () => { libSort = $('lib-sort').value; try { localStorage.setItem('libSort', libSort); } catch (e) { /* only a convenience */ } viewLibrary(cur()); };
  $('libview').onclick = () => { libView = libView === 'cards' ? 'list' : 'cards'; try { localStorage.setItem('libView', libView); } catch (e) { /* only a convenience */ } viewLibrary(cur()); };
  $('favonly').onclick = () => { favOnly = !favOnly; viewLibrary(cur()); };
  $('uponly').onclick = guard(async () => {
    if (!upOnly && !(GVER && GVER.g === G)) {
      const g = G;
      let vs = [];
      try { vs = (await api('game-versions', {})).versions || []; } catch (e) {
        if (e instanceof Stale) throw e;
        toast(`Could not get ${GNAME()}'s version dates from Steam (${e.message}). Showing mods updated in the last 12 months.`, true);
      }
      GVER = {g, versions: vs};
      upKey = vs.length ? 'v:' + vs[0].version : 'year';
    }
    upOnly = !upOnly; viewLibrary(cur());
  });
  if ($('upsince')) $('upsince').onchange = () => { upKey = $('upsince').value; viewLibrary(cur()); };
  $('lib-tag').onchange = () => { libTag = $('lib-tag').value; viewLibrary(cur()); };
  $('modupd').onclick = guard(async () => { $('modupd').disabled = true; try { U = await api('mod-updates', {}); } finally { $('modupd').disabled = false; } viewLibrary(cur()); });
  const qi = $('q');
  qi.oninput = () => { q = qi.value; const pos = qi.selectionStart; viewLibrary(cur()); const n = $('q'); n.focus(); n.setSelectionRange(pos, pos); };
  $('addall').onclick = guard(async () => {
    const add = list.filter(m => m.exists && !p.mods.includes(m.id)).map(m => m.id);
    if (add.length) await patch(q => ({mods: [...q.mods, ...add.filter(id => !q.mods.includes(id))]}));
  });
}

function fixBtn(i) {
  if (!i.fix) return '';
  return i.fix.kind === 'enable' ? `<button class="sm" data-fix="enable" data-id="${esc(i.fix.id)}">Enable ${esc(nameOf(i.fix.id))}</button>`
    : i.fix.kind === 'disable' ? `<button class="sm" data-fix="disable" data-id="${esc(i.fix.id)}">Switch off ${esc(nameOf(i.fix.id))}</button>`
    : `<button class="sm" data-fix="autosort">Auto-sort</button>`;
}
function viewProblems() {
  if (!A) return;
  const vis = visIssues(), hid = A.issues.length - vis.length;
  const head = `<div class="cmp-bar"><span class="mut">Everything wrong with the load order of <b>${esc(cur().name)}</b>${hid ? ` · ${hid} hidden by your warning settings` : ''}</span>
    <span class="grow"></span><button class="sm" id="warn-cfg" title="Choose which warnings are shown" aria-label="Warning settings">⚙</button></div>`;
  $('view').innerHTML = head + (vis.map(i => `<div class="row static"><span class="${i.severity === 'error' ? 'err' : 'warn'}">${i.severity === 'error' ? '✖' : '▲'}</span>
    <span class="nm" style="white-space:normal;cursor:default">${esc(i.message)}</span>${fixBtn(i)}</div>`).join('') || '<div class="empty ok">No problems found. Ready to play.</div>');
}
// Who should win: every pair of mods that overwrite each other, with the one that wins now and a button to make the other
// win. The choice moves the winner to load after the loser and is remembered, so Sort now keeps it.
function pairBox() {
  const p = cur(), pairs = (A && A.pairs) || [];
  if (!p || !pairs.length) return '';
  const pos = new Map(p.mods.filter(id => !p.disabled.includes(id)).map((id, i) => [id, i]));
  const mine = new Set((p.winners || []).map(x => x[0] + '\u0001' + x[1]));
  const live = pairs.filter(x => pos.has(x.a) && pos.has(x.b));
  const rows = live.slice(0, 80).map(x => {
    const w = pos.get(x.b) > pos.get(x.a) ? x.b : x.a, l = w === x.b ? x.a : x.b, n = x.files + x.defs;
    const chosen = mine.has(w + '\u0001' + l);
    const what = [x.files ? `${x.files} file${x.files === 1 ? '' : 's'}` : '', x.defs ? `${x.defs} definition${x.defs === 1 ? '' : 's'}` : ''].filter(Boolean).join(', ');
    return `<div class="row static pair" title="${esc(x.examples.join('\n'))}"><span class="nm" style="white-space:normal;cursor:default"><b class="ok">${esc(nameOf(w))}</b> <span class="mut">wins over</span> ${esc(nameOf(l))}</span>
      <span class="mut">${esc(what)}</span>${chosen ? `<span class="b ok" title="You chose this. Sort now keeps it.">your choice <button class="x" data-unwin="${esc(JSON.stringify([w, l]))}" title="Forget this choice" aria-label="Forget this choice">✕</button></span>` : ''}
      <button class="sm" data-win="${esc(JSON.stringify([l, w]))}" title="Moves ${esc(nameOf(l))} to load after ${esc(nameOf(w))}">Make ${esc(nameOf(l))} win</button></div>`;
  }).join('');
  if (!rows) return '';
  return `<div class="pairs"><h3>Mods that overwrite each other (${live.length})</h3>
    <p class="mut">Where two mods change the same thing, the one lower in the load order wins. Pick the one you want to win and the load order is changed for you. Hover a line to see example files.</p>${rows}
    ${live.length > 80 ? `<div class="mut">…and ${live.length - 80} more pairs.</div>` : ''}<h3>Every clash</h3></div>`;
}
// The script folder a conflict is in ("common/traits", "events", "gfx/models"): the first two parts of its path
const cfolder = path => { const parts = String(path || '').split('/'); return parts.length > 2 ? parts.slice(0, 2).join('/') : parts[0]; };
let cfFolder = '';
function conflictText(list) {   // the shown conflicts as plain text, for a mod author or a forum post
  const lines = list.map(x => `${x.vanilla ? 'Base game' : KINDS[x.kind]}\t${x.path}\t${x.mods.map(i => nameOf(i) + (i === x.winner ? ' (wins)' : '')).join(' -> ')}`);
  const p = cur();
  return [`${GNAME()}${S.game_version ? ' ' + S.game_version : ''}, playset "${p ? p.name : ''}": ${list.length} conflict${list.length === 1 ? '' : 's'}`,
    'Kind\tPath\tMods in load order (the last one wins)', ...lines].join('\n');
}
function viewConflicts() {
  if (!A) return;
  if (A.pending) { $('view').innerHTML = '<div class="empty">Reading mod files to look for conflicts…<br><span class="mut">This can take a little while the first time with many mods.</span></div>'; return; }
  const ct = A.counts || {};
  const chips = [['all', 'All'], ...Object.keys(KINDS).filter(k => ct[k]).map(k => [k, `${KINDS[k]} (${ct[k]})`])]
    .map(([k, l]) => `<button data-f="${k}" class="${flt === k ? 'on' : ''}">${l}</button>`).join('');
  const kindOk = A.conflicts.filter(x => flt === 'all' || (flt === 'vanilla' ? x.vanilla : flt === x.kind && !x.vanilla));
  const folders = {};
  kindOk.forEach(x => { const f = cfolder(x.path); folders[f] = (folders[f] || 0) + 1; });
  if (cfFolder && !folders[cfFolder]) cfFolder = '';
  const shown = kindOk.filter(x => !cfFolder || cfolder(x.path) === cfFolder);
  const tools = kindOk.length ? `<div class="cf-tools"><label>Folder <select id="cf-folder"><option value="">All folders (${kindOk.length})</option>${Object.keys(folders).sort().map(f => `<option value="${esc(f)}" ${f === cfFolder ? 'selected' : ''}>${esc(f)} (${folders[f]})</option>`).join('')}</select></label>
    <button class="sm" id="cf-copy" title="Copy the conflicts shown here as text (kind, path, mods in load order)">Copy as text</button></div>` : '';
  const rows = shown.map(x => `<div class="row static"><span class="${x.severity}">${x.vanilla ? 'Base game' : KINDS[x.kind]}</span>
    <span class="nm" style="white-space:normal;cursor:default"><code>${esc(x.path)}</code> — ${x.mods.map(i => (i === x.winner ? `<b class="ok">${esc(nameOf(i))}</b>` : esc(nameOf(i))) + (x.files && x.files[i] ? ` <span class="mut">(${x.files[i].map(f => esc(f.split('/').pop())).join(', ')})</span>` : '')).join(' → ')}</span></div>`).join('');
  $('view').innerHTML = `<div class="chips">${chips}</div>` + tools + (flt === 'all' && !cfFolder ? pairBox() : '') + (rows || `<div class="empty ok">No conflicts.${S.include_vanilla ? '' : '<br><span class="mut">Comparison with the base game is off (Settings → Game folders).</span>'}</div>`) + (A.truncated ? '<div class="mut">List truncated.</div>' : '');
  if ($('cf-folder')) $('cf-folder').onchange = () => { cfFolder = $('cf-folder').value; render(); };
  if ($('cf-copy')) $('cf-copy').onclick = () => {
    const text = conflictText(shown);
    try { navigator.clipboard.writeText(text).then(() => toast(`${shown.length} conflict${shown.length === 1 ? '' : 's'} copied.`), () => toast('Could not copy. Select the text instead.', true)); }
    catch (e) { toast('Could not copy. Select the text instead.', true); }
  };
}

// Crash help (beta): the server reads the game's logs and ranks the mods that look responsible (crash.py).
async function runCrash() {
  const id = S.active; CR = {pid: id, busy: true}; render();
  try { const r = await api('crash/' + id); if (S && id === S.active) CR = {...r, pid: id}; } catch (e) { CR = null; render(); throw e; }
  render();
}
const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? 'just now' : s < 5400 ? Math.round(s / 60) + ' min ago' : s < 129600 ? Math.round(s / 3600) + ' hours ago' : Math.round(s / 86400) + ' days ago'; };
function viewCrash(p) {
  const head = `<div class="crash"><h3>Crash help <span class="b warn">beta</span></h3>
    <p class="mut">After the game crashes or will not start, press the button. The app reads the game's own logs and crash folder, names the likely cause, and ranks the mods that look responsible. These are clues, not proof: the game does not say which mod broke it. It only reads files; nothing is changed until you press Disable.</p>
    <p><button class="pri" data-crash="go" ${CR && CR.busy ? 'disabled' : ''}>${CR && CR.busy ? 'Reading the logs…' : 'Diagnose last crash'}</button></p>`;
  if (!CR || CR.pid !== S.active || CR.busy) { $('view').innerHTML = head + '</div>'; return; }
  const lvl = {high: ['Most likely', 'err'], medium: ['Possible', 'warn'], low: ['Weak clue', 'mut']};
  const off = id => p.disabled.includes(id);
  const reasons = CR.reasons.map(r => `<div class="row static crash-r"><span class="nm" style="white-space:normal;cursor:default"><b>${esc(r.title)}</b><div>${esc(r.advice)}</div><code class="mut">${esc(r.evidence)}</code></span></div>`).join('');
  const likely = CR.suspects.filter(s => s.level !== 'low' && !off(s.id));
  const sus = CR.suspects.map(s => `<div class="row static crash-s"><span class="b ${lvl[s.level][1]}">${lvl[s.level][0]}</span>
      <span class="nm" style="white-space:normal;cursor:default"><b data-sel="${esc(s.id)}" style="cursor:pointer;${off(s.id) ? 'text-decoration:line-through' : ''}">${esc(s.name)}</b>
      <div class="mut">${s.why.map(esc).join(' · ')}</div>
      ${s.samples.length ? `<details><summary class="mut">Lines from the logs</summary>${s.samples.map(x => `<code class="mut" style="display:block;white-space:pre-wrap">${esc(x)}</code>`).join('')}</details>` : ''}</span>
      <button class="sm" data-crashoff="${esc(s.id)}" data-on="${off(s.id) ? 1 : ''}">${off(s.id) ? 'Enable again' : 'Disable'}</button></div>`).join('');
  const logs = CR.logs.map(l => `<div class="mut" title="${esc(l.where)}">${esc(l.name)} · ${l.kind} · ${ago(l.modified)} · ${l.lines} lines</div>`).join('');
  $('view').innerHTML = head + CR.notes.map(n => `<div class="row static warn">${esc(n)}</div>`).join('') +
    (reasons ? '<h3>What the logs say</h3>' + reasons : '') +
    (sus ? `<h3>Mods to look at (${CR.suspects.length})</h3>` + (likely.length ? `<p><button class="sm" data-crash="offlikely">Disable the ${likely.length} likely mod${likely.length === 1 ? '' : 's'}</button> <span class="mut">then press Play and see if it still crashes; Diagnose again if it does.</span></p>` : '') + sus : '') +
    (logs ? '<h3>Files read</h3>' + logs : '') + '</div>';
}
// Random New World (beta), Europa Universalis V only (rnw.py). The generator is a separate program: this tab finds it, starts
// it, lists the worlds you have with their settings, makes new ones through its command line, and turns one on in the playset.
// The tab starts on a menu. It reads the list of your maps (rnw/files: your mod folder and this app's own records, no program is
// started) so the menu already shows them; the generator's command line runs only when a choice needs it. Every step that
// follows is written in a "What I'm doing" box, so it is always clear what the app is doing and where it is going.
// RW.log is the "What I'm doing" box: rnwSay adds a line when a step starts, rnwOk ticks the last line and adds its result.
function rnwSay(t, bad) { RW.log = [...(RW.log || []), {t, done: false, bad: !!bad}]; }
function rnwOk(t) { const l = RW.log || []; if (l.length) { l[l.length - 1].done = true; if (t) l[l.length - 1].t += ' — ' + t; } }
async function rnwEnter() {
  if (!RW) {
    RW = {step: 'menu', log: [], worlds: []};
    try { const r = await api('rnw/job'); RW.job = r.job; } catch (e) { if (e instanceof Stale) return; }   // only asks whether a job is still running
    rnwPoll();
    render();
    return loadRnw(true, false);   // the maps show on the menu; nothing is started
  }
  render();
}
async function loadRnw(quiet, cli) {
  const g = gen;
  if (!RW) RW = {step: 'menu', log: [], worlds: []};
  const useCli = cli === undefined ? !!RW.cli : cli;
  if (!quiet) { RW.busy = true; render(); }
  try {
    const r = await api(useCli ? 'rnw/list' : 'rnw/files');
    if (g !== gen) return;
    Object.assign(RW, r, {busy: false, error: null, cli: useCli});
  } catch (e) { if (e instanceof Stale) return; Object.assign(RW, {busy: false, error: e.message}); }
  if (g !== gen) return;
  render(); rnwPoll();
}
// A choice on the menu. 'import' only reads the mod folder; 'make' only looks for the generator's folder. Neither starts a program
// (rnw/files); the generator's command line is started only by Make map, or by the button that asks for its own list.
async function rnwGo(step) {
  RW.step = step; RW.log = []; RW.cli = false; RW.error = null;
  if (step === 'import') rnwSay('Reading your mod folder for Random New World maps (no program is started)…');
  else rnwSay('Checking whether you already pointed me to the Random New World folder (your whole disk is not searched)…');
  await loadRnw(false, false);
  if (RW.error) return;
  if (step === 'import') rnwOk(`found ${RW.worlds.length} map${RW.worlds.length === 1 ? '' : 's'}`);
  else rnwOk(RW.generator ? `using ${RW.generator.folder}` : 'none yet. Point me to the folder below and I will check it');
  if (step === 'make' && RW.generator && !RW.generator.can_run) rnwSay('That folder has no rnw.cmd, so maps cannot be made from here. Only the GitHub version of Random New World includes rnw.cmd.', true);
  render();
}
// The one place a command is run just to read: the generator's own list (kept and code-only maps). The server stops it after 25 s.
// The user pointed to a folder: the server looks in that folder only and the answer is written into the log box.
async function rnwCheck(path) {
  if (!path) return toast('Choose or paste the folder of Random New World first.', true);
  rnwSay(`Looking in ${path}…`); RW.busy = true; render();
  let r;
  try { r = await api('rnw/folder', {path}); } finally { RW.busy = false; }
  rnwOk();
  for (const x of r.report) rnwSay(x.text, !x.ok);
  if (r.generator) { RW.generator = r.generator; RW.pick = false; RWF.gpath = ''; }   // a folder that fails the check does not forget the one that works
  await loadRnw(true, false);
}
async function rnwReadLibrary() {
  rnwSay('Asking Random New World for its own list of maps (starts its command line, waits up to 25 seconds)…');
  render();
  await loadRnw(true, true);
  if (RW.error) return;
  if (RW.cli && RW.cli.ok) rnwOk(`it lists ${RW.worlds.length} map${RW.worlds.length === 1 ? '' : 's'} in all`);
  else rnwOk('no answer: ' + ((RW.cli && RW.cli.error) || (RW.notes[0]) || 'unknown'));
  render();
}
function rnwPoll() {
  if (RWT || !RW || !RW.job || RW.job.state !== 'running') return;
  const g = gen;
  RWT = setInterval(async () => {
    if (g !== gen) { clearInterval(RWT); RWT = null; return; }
    try { const r = await api('rnw/job'); RW.job = r.job; } catch (e) { return; }
    if (RW.job && RW.job.state === 'running') return rnwDrawJob();
    clearInterval(RWT); RWT = null;
    const j = RW.job;
    const what = j.kind === 'import' ? 'import' : 'build';
    const ap = j.applied;
    const doneText = j.kind === 'import' ? 'The map was copied into your mod folder. Press Use this world.'
      : ap ? `Done. You will now be playing on ${ap.world} (it is on in your playset "${ap.playset}", the generator is off). Start a NEW 1337 campaign with it.`
      : 'The world is made and installed. Press Use this world.' + (j.applied_error ? ' It could not be turned on by itself: ' + j.applied_error : '');
    toast(j.state === 'done' ? doneText : j.state === 'cancelled' ? 'Cancelled.' : `Random New World ${what} failed: ` + j.error, j.state === 'failed');
    if (j.state === 'done') {
      try { await load(); } catch (e) { /* the list below still reloads */ }
      if (ap && RW) { rnwSay(`${ap.world} is now on in your playset "${ap.playset}": ${ap.did.join(' ')}`); rnwOk(); }
    }
    if (RW.step !== 'menu') loadRnw(true);
  }, 2000);
}
const rnwTime = s => s < 90 ? s + ' s' : Math.floor(s / 60) + ' min ' + String(s % 60).padStart(2, '0') + ' s';
function rnwJobHtml() {
  const j = RW && RW.job; if (!j) return '';
  const run = j.state === 'running', bad = j.state === 'failed';
  return `<div class="rnw-job ${bad ? 'bad' : ''}"><b>${esc(j.label)}</b> · ${run ? 'working' : esc(j.state)} · ${rnwTime(j.elapsed)}
    ${run ? `<div class="pbar det"><i style="width:${Math.max(3, j.percent)}%"></i></div><div class="mut">${j.percent}% · ${esc(j.stage)}</div>` : ''}
    ${j.error ? `<div class="err">${esc(j.error)}</div>` : ''}
    ${j.log.length ? `<details><summary class="mut">What the generator says</summary>${j.log.map(l => `<code class="mut" style="display:block;white-space:pre-wrap">${esc(l)}</code>`).join('')}</details>` : ''}
    ${run ? '<p><button class="sm" data-rnw="cancel">Cancel</button></p>' : ''}</div>`;
}
function rnwDrawJob() { const b = document.getElementById('rnwjob'); if (b && tab === 'rnw') b.innerHTML = rnwJobHtml(); }
function rnwWorld(w, p, can) {
  const on = w.in_playset === 'on';
  const st = on ? ['On in this playset', 'ok'] : w.in_playset === 'off' ? ['Off in this playset', 'warn'] : w.installed ? ['Installed', 'new'] :
    w.place === 'kept' ? ['Kept, not installed', ''] : ['Code only', ''];
  const facts = [w.preset_title, w.seed !== '' ? 'seed ' + w.seed : '', w.generator ? 'generator ' + w.generator : '', w.game_build ? 'game build ' + w.game_build : '',
    w.created ? ago(w.created) : '', w.seconds ? 'took ' + rnwTime(Math.round(w.seconds)) : '', w.made_here ? (/^imported/.test(w.how || '') ? 'imported here' : 'made here') : ''].filter(Boolean).join(' · ');
  const ch = w.changes.map(c => `<div><span class="mut">${esc(c.label)}</span> ${esc(c.value)}</div>`).join('');
  const dt = w.details.map(c => `<div><span class="mut">${esc(c.key)}</span> ${esc(c.value)}</div>`).join('');
  const key = rnwKey(w), open = RWOPEN.has(key);
  const label = `Settings${w.changes.length ? ` (${w.changes.length} changed from the defaults)` : ' (the defaults of its type)'}${w.specs_from.length ? ' · read from ' + esc(w.specs_from.join(', ')) : ''}`;
  const specs = `<div class="rnw-info"><button class="lnk" data-rnw="info" data-k="${esc(key)}" aria-expanded="${open}">${open ? '▾' : '▸'} ${label}</button>${open ? `<div class="rnw-infobody">
      ${w.code ? `<div><span class="mut">World code</span> <code>${esc(w.code)}</code></div>` : ''}${ch}${dt ? '<div class="mut" style="margin-top:6px">As recorded by the generator</div>' + dt : ''}
      ${!ch && !dt && !w.code ? '<div class="mut">Nothing could be read for this world.</div>' : ''}
      <p><button class="sm" data-rnw="info" data-k="${esc(key)}">Hide settings</button></p></div>` : ''}</div>`;
  return `<div class="row static rnw-w">${thumb({id: w.mod_id || '', name: w.name, exists: !!w.mod_id}, 'md', 0, false)}
    <span class="nm" style="white-space:normal;cursor:default"><b>${esc(w.name)}</b> ${w.tag ? `<span class="b">${esc(w.tag)}</span>` : ''} <span class="b ${st[1]}">${st[0]}</span>${w.starred ? ' ★' : ''}
      <div class="mut">${esc(facts)}</div>${w.notes ? `<div class="mut">Notes: ${esc(w.notes)}</div>` : ''}${w.problem ? `<div class="warn">${esc(w.problem)}</div>` : ''}${!w.map && /^imported from a \.rnworld/.test(w.how || '') ? '<div class="mut">No map picture is kept for this one (it was imported before the app kept map files). Import its .rnworld file again under Import my maps to see the map.</div>' : ''}${specs}</span>
    <span class="rnw-btn">${w.installed && w.mod_id ? (on ? `<button class="sm" data-rnw="useoff" data-f="${esc(w.folder)}">Turn off</button>` : `<button class="pri sm" data-rnw="use" data-f="${esc(w.folder)}" title="Turns this world on in the current playset, turns the other worlds and the generator itself off, and puts it last">Use this world</button>`) : ''}
      ${!w.installed && can && w.id ? `<button class="sm" data-rnw="add" data-id="${esc(w.id)}" title="Installs it into your mod folder (the generator builds it again from its code if it must)">Add to game</button>` : ''}
      ${w.installed && can && w.id ? `<button class="danger sm" data-rnw="remove" data-id="${esc(w.id)}" data-f="${esc(w.name)}">Remove from game</button>` : ''}
      ${w.map ? (RWM && RWM.key === w.map ? `<button class="sm" data-rnw="closemap">Hide map</button>` : `<button class="pri sm" data-rnw="openmap" data-key="${esc(w.map)}">Show map</button>`) : ''}
      ${!w.installed && can && w.code && w.valid_code ? `<button class="sm" data-rnw="fromcode" data-code="${esc(w.code)}" title="Opens Make a new map with this world code filled in">Make this map</button>` : ''}
      ${w.code ? `<button class="sm" data-rnw="copy" data-code="${esc(w.code)}">Copy code</button>` : ''}</span></div>`;
}
// The map of an imported .rnworld file. The file holds a picture in which every pixel is the number of its location (red*65536 +
// green*256 + blue, minus 1; black = open sea) and a table of what each location and country is. The picture is never shown as it
// is (it looks like noise); the browser paints a real map from it: each location gets the colour of its country, terrain, vegetation,
// climate, culture or religion. The data comes from the app's own data folder (rnw/map/<key>), never from outside.
const RWOPEN = new Set();   // maps whose settings are open: kept here, so a redraw of the list does not close them
const rnwKey = w => w.code || w.folder || w.id || w.name;
let RWM = null;   // the map being looked at: {key, layer, ready, error, data, canvas, ids, w, h}
const RWM_LAYERS = [['countries', 'Countries'], ['topography', 'Terrain'], ['vegetation', 'Vegetation'], ['climate', 'Climate'], ['culture', 'Cultures'], ['religion', 'Religions']];
const RWM_FIXED = {flatland: [150, 190, 110], hills: [170, 160, 100], plateau: [205, 150, 90], mountains: [140, 140, 150], wetlands: [90, 150, 140], hills_wasteland: [120, 115, 100], mountain_wasteland: [105, 105, 110], plateau_wasteland: [130, 115, 95],
  desert: [226, 200, 130], forest: [50, 120, 60], woods: [100, 160, 80], grasslands: [160, 200, 90], jungle: [20, 100, 50], sparse: [190, 175, 130]};
function rnwHsl(name) {   // a steady colour for a name (cultures and religions have hundreds)
  let h = 0; for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const hh = (h % 360) / 360, ss = 0.55, l = 0.55 + ((h >>> 9) % 20) / 100 - 0.1, q = l < 0.5 ? l * (1 + ss) : l + ss - l * ss, pp = 2 * l - q;
  const f = t => { t = (t + 1) % 1; return Math.round(255 * (t < 1 / 6 ? pp + (q - pp) * 6 * t : t < 0.5 ? q : t < 2 / 3 ? pp + (q - pp) * (2 / 3 - t) * 6 : pp)); };
  return [f(hh + 1 / 3), f(hh), f(hh - 1 / 3)];
}
function rnwLayerColour(layer, name) { return RWM_FIXED[name] || rnwHsl(layer + name); }
function rnwMapColours(layer) {   // one colour per location for the chosen layer
  const D = RWM.data, L = D.locations, n = L.kind.length, out = new Uint8Array(n * 3), voc = D.vocabulary[layer] || [];
  for (let i = 0; i < n; i++) {
    let c; const k = L.kind[i];
    if (k === 2) c = [30, 70, 130]; else if (k === 3) c = [90, 140, 190];
    else if (layer === 'countries') c = L.owner[i] >= 0 && D.countries[L.owner[i]] ? D.countries[L.owner[i]].color : k === 1 ? [110, 100, 90] : [150, 150, 140];
    else { const v = L[layer][i]; c = v >= 0 && voc[v] ? rnwLayerColour(layer, voc[v]) : [120, 120, 120]; }
    out[i * 3] = c[0]; out[i * 3 + 1] = c[1]; out[i * 3 + 2] = c[2];
  }
  return out;
}
function rnwPaintMap() {
  const M = RWM; if (!M || !M.ready) return;
  const col = rnwMapColours(M.layer), ctx = M.canvas.getContext('2d'), img = ctx.createImageData(M.w, M.h), d = img.data, ids = M.ids;
  for (let p = 0, n = ids.length; p < n; p++) {
    const id = ids[p], q = p * 4;
    if (id < 0) { d[q] = 20; d[q + 1] = 40; d[q + 2] = 70; } else { d[q] = col[id * 3]; d[q + 1] = col[id * 3 + 1]; d[q + 2] = col[id * 3 + 2]; }
    d[q + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
}
async function rnwOpenMap(key) {
  if (RWM && RWM.key === key) { RWM = null; return render(); }   // pressing it again closes it
  const M = RWM = {key, layer: 'countries', ready: false, error: ''}; render();
  const box = document.querySelector('.rnw-map'); if (box) box.scrollIntoView({block: 'start'});   // the map opens above the list: bring it into view
  try {
    const [data, blob] = await Promise.all([api(`rnw/map/${key}`), fetch(`/api/${G}/rnw/map/${key}.png`).then(r => { if (!r.ok) throw new Error('The map picture could not be loaded.'); return r.blob(); })]);
    const bmp = await createImageBitmap(blob, {colorSpaceConversion: 'none'});
    if (bmp.width * bmp.height > 40e6) throw new Error('The map picture is larger than expected.');
    const cv = document.createElement('canvas'); cv.width = bmp.width; cv.height = bmp.height;
    const cx = cv.getContext('2d', {willReadFrequently: true}); cx.drawImage(bmp, 0, 0);
    const src = cx.getImageData(0, 0, cv.width, cv.height).data, ids = new Int32Array(cv.width * cv.height);
    for (let p = 0; p < ids.length; p++) ids[p] = ((src[p * 4] << 16) | (src[p * 4 + 1] << 8) | src[p * 4 + 2]) - 1;
    if (RWM !== M) return;
    Object.assign(M, {data, canvas: cv, ids, w: cv.width, h: cv.height, ready: true});
    cv.style.cssText = 'width:100%;max-width:920px;height:auto;display:block;border-radius:6px;cursor:crosshair';
    cv.onmousemove = e => {
      const r = cv.getBoundingClientRect(), x = Math.floor((e.clientX - r.left) * M.w / r.width), y = Math.floor((e.clientY - r.top) * M.h / r.height), tip = $('rnwmaptip');
      if (!tip || x < 0 || y < 0 || x >= M.w || y >= M.h) return;
      const i = ids[y * M.w + x], L = data.locations, V = data.vocabulary;
      if (i < 0) { tip.textContent = 'Open sea'; return; }
      const nm = L.name[i], k = L.kind[i], o = L.owner[i] >= 0 ? data.countries[L.owner[i]] : null, bits = [nm || '(unnamed)', ['', 'wasteland', 'sea zone', 'lake'][k] || ''];
      if (k === 0) { if (o) bits.push(`${o.name} (${o.tag}, ${o.kind})`); if (L.culture[i] >= 0) bits.push((V.culture || [])[L.culture[i]]); if (L.religion[i] >= 0) bits.push((V.religion || [])[L.religion[i]]); bits.push('population ' + (L.population[i] || 0).toLocaleString()); }
      tip.textContent = bits.filter(Boolean).join(' · ');
    };
    rnwPaintMap();
  } catch (e) { if (RWM === M) M.error = e.message || 'The map could not be shown.'; }
  if (RWM === M) render();
}
function rnwMapHtml() {
  const M = RWM; if (!M) return '';
  const w = (RW.worlds || []).find(x => x.map === M.key), title = w ? (w.name || w.folder || 'Map') : 'Map';
  const head = `<div class="rnw-map"><div class="rnw-maphead"><b>${esc(title)}</b><button class="pri sm" data-rnw="closemap">✕ Close the map</button></div>`;
  if (M.error) return head + `<div class="row static err">${esc(M.error)}</div></div>`;
  if (!M.ready) return head + '<p class="mut">Loading the map…</p></div>';
  const S = M.data.summary, n = x => (x || 0).toLocaleString(), lay = M.layer, voc = M.data.vocabulary;
  const chip = (layer, name, count) => `<div class="rnw-key"><i style="background:rgb(${rnwLayerColour(layer, name).join(',')})"></i>${esc(name.replace(/_/g, ' '))} <span class="mut">${n(count)}</span></div>`;
  const list = (title2, arr, layer) => arr && arr.length ? `<h4>${title2}</h4>${arr.map(([a, b]) => chip(layer, a, b)).join('')}` : '';
  const legend = lay === 'countries' ? `<h4>Largest countries</h4>${S.largest.map(c => `<div class="rnw-key">${esc(c.name)} <span class="mut">${esc(c.tag)} · ${c.kind} · ${n(c.locations)} locations · ${n(c.population)} people</span></div>`).join('')}`
    : list(RWM_LAYERS.find(x => x[0] === lay)[1], lay === 'culture' ? S.cultures : lay === 'religion' ? S.religions : S[lay], lay);
  const loc = S.locations;
  return head + `<div class="rnw-layers">${RWM_LAYERS.map(([k, t]) => `<button class="sm ${k === lay ? 'pri' : ''}" data-rnw="layer" data-l="${k}">${t}</button>`).join('')}</div>
    <div class="rnw-mapbox"><div class="rnw-canvas" id="rnwmapcv"></div><div class="rnw-mapside">
      <div class="mut" id="rnwmaptip">Move over the map to see a place.</div>
      <h4>What this map contains</h4>
      <div class="rnw-key">${n(loc.land)} land locations, ${n(S.settled_locations)} of them settled</div>
      <div class="rnw-key">${n(loc.wasteland)} wasteland, ${n(loc.sea)} sea zones, ${n(loc.lake)} lakes</div>
      <div class="rnw-key">${n(S.countries.state)} states and ${n(S.countries.tribe)} tribes</div>
      <div class="rnw-key">Population ${n(S.population)}</div>
      ${legend}${lay === 'countries' ? list('Terrain', S.topography, 'topography') + list('Vegetation', S.vegetation, 'vegetation') + list('Climate', S.climate, 'climate') + list('Most common cultures', S.cultures, 'culture') + list('Most common religions', S.religions, 'religion') : ''}
    </div></div><p><button class="sm" data-rnw="closemap">Close the map</button></p></div>`;
}
function rnwLogHtml() {
  const l = (RW && RW.log) || []; if (!l.length) return '';
  return `<div class="rnw-log"><b>What I'm doing</b>${l.map((x, i) => `<div>${x.bad ? '✗' : x.done ? '✓' : i === l.length - 1 && RW.busy ? '…' : '•'} ${esc(x.t)}</div>`).join('')}</div>`;
}
function rnwMenu(head, p) {
  const n = (RW.worlds || []).length, can = !!(RW.generator && RW.generator.can_run);
  const maps = RW.error ? `<p class="warn">The list of your maps could not be read: ${esc(RW.error)} <button class="sm" data-rnw="refresh">Try again</button></p>`
    : `<h3>Your maps (${n})</h3>` + (n ? RW.worlds.map(w => rnwWorld(w, p, can)).join('') : '<div class="empty">No Random New World maps yet. Import a map file, or make a new map.</div>');
  $('view').innerHTML = head + `<h3>What do you want to do?</h3><div class="rnw-menu">
      <div class="rnw-card"><b>Import my maps</b>
        <p class="mut">Lists the Random New World maps you already have, with their names and settings. Reads your mod folder only: no program is started and nothing is built. From there you can also copy in a map folder from somewhere else, or paste a world code.</p>
        <button class="pri" data-rnw="goimport">Import my maps</button></div>
      <div class="rnw-card"><b>Make a new map</b>
        <p class="mut">You point me to the folder where Random New World is installed, I check that folder and tell you what I found, then I build a new map with its command line. On the next screen, <b>Browse…</b> opens the file explorer for that folder. Needs the <b>GitHub version</b> of Random New World, the only one that includes rnw.cmd. Takes some minutes, needs about 7.5 GB of free memory and about 1.2 GB of disk. The map is installed into your mod folder when it is done.</p>
        <button class="pri" data-rnw="gomake">Make a new map</button></div></div>
    <div id="rnwjob">${rnwJobHtml()}</div>${rnwMapHtml()}${maps}</div>`;
  if (RWM && RWM.ready && $('rnwmapcv')) $('rnwmapcv').appendChild(RWM.canvas);
}
function viewRnw(p) {
  const R = RW;
  const head = `<div class="rnw"><h3>Random New World <span class="b warn">beta</span></h3>
    <p class="mut">Random New World is a separate program that builds a new map for Europa Universalis V: the Old World stays, the Americas become new continents. Each map it makes is a mod. Start a <b>new 1337 campaign</b> with it, enable only one map, and restart the game before switching maps.</p>`;
  if (!R) { $('view').innerHTML = head + '</div>'; return; }
  if (R.step === 'menu') return rnwMenu(head, p);
  const back = '<p><button class="sm" data-rnw="menu">← Back to the menu</button></p>';
  const say = rnwLogHtml();
  if (R.error) { $('view').innerHTML = head + back + say + `<div class="row static err">${esc(R.error)}</div><p><button class="sm" data-rnw="refresh">Try again</button></p></div>`; return; }
  if (R.busy && !R.generator && !(R.worlds && R.worlds.length)) { $('view').innerHTML = head + back + say + '</div>'; return; }
  const g = R.generator, can = !!(g && g.can_run), busy = !!(R.job && R.job.state === 'running');
  // The folder box is ALWAYS on this screen (also when a folder is already remembered): a text box and a Browse… button that
  // opens the system's file explorer. The line above it says which folder is in use and what was found there.
  const gstat = g ? `<div class="row static"><span class="nm" style="white-space:normal;cursor:default">Using <code>${esc(g.folder)}</code>
        <div class="mut">${g.cmd ? 'Command line: ' + esc(g.cmd.split(/[\\/]/).pop()) : 'No command line (rnw.cmd) found: maps cannot be made from here. Get the GitHub version, which includes it.'}</div></span></div>` : '';
  const need = g && g.cmd ? '' : `<div class="rnw-need"><b>To make maps you need the GitHub version of Random New World.</b> Only that version includes <code>rnw.cmd</code>, the command line this app uses to build maps.
        <a href="https://github.com/Sir-Starch/eu5-random-new-world/releases" target="_blank" rel="noopener">Download it from GitHub</a>, unpack it, then press <b>Browse…</b> below and choose its folder.</div>`;
  const gbox = `${need}<div class="rnw-drop"><b>Where is Random New World?</b>
        <div class="mut">${g ? 'A folder is in use (shown below the box).' : 'The app does not search your whole disk.'} Press <b>Browse…</b> to open the file explorer and choose the folder where Random New World is installed (the one that holds <code>rnw.cmd</code>), or paste the path. I search that folder and every folder inside it for <code>rnw.cmd</code> (and, if it is not there, the two folders above it), and tell you what I find.</div>
        <div class="rnw-form" style="margin-top:8px"><label>Folder of Random New World<input data-rnwf="gpath" value="${esc(RWF.gpath || (g ? g.folder : ''))}" placeholder="C:\\…\\RandomNewWorld" size="52"></label>
          <button class="pri" data-rnw="browse" data-what="generator">Browse…</button><button class="sm" data-rnw="check">Check this folder</button></div>
        </div>`;
  const notes = (R.notes || []).filter(n => g).map(n => `<div class="row static warn">${esc(n)}</div>`).join('');
  const hub = '';   // a world that is made or added is turned on in the playset by itself (the generator is switched off then), so there is nothing to warn about
  const list = (R.worlds || []).map(w => rnwWorld(w, p, can)).join('');
  const jobbox = `<div id="rnwjob">${rnwJobHtml()}</div>`;
  const worlds = `<h3>Your maps (${(R.worlds || []).length})</h3>` + (list || '<div class="empty">No Random New World maps in your mod folder yet.</div>');
  let body;
  if (R.step === 'import') {
    body = `<h3>Import my maps</h3>
      <div class="rnw-drop" id="rnwdrop"><b>Add a map you have somewhere else</b>
        <div class="rnw-form">
          <label>Map file (.rnworld), or the folder of a map<input data-rnwf="path" value="${esc(RWF.path || '')}" placeholder="C:\\…\\world.rnworld" size="46"></label>
          <button class="pri" data-rnw="browse" data-what="file">Choose a .rnworld file…</button><button class="sm" data-rnw="browse" data-what="map">Choose a folder…</button>
          <button class="pri" data-rnw="importdir" ${busy ? 'disabled' : ''}>Import</button></div>
        <div class="mut">A <b>.rnworld</b> file is a map exported from Random New World: the app remembers the map and shows its settings (nothing is built). A map <b>folder</b> (rnw_exp_world_…) is copied into your mod folder, never moved. You can also drop a .rnworld file anywhere in this window.</div>
        <div class="rnw-form" style="margin-top:8px">
          <label>or a world code<input data-rnwf="code" value="${esc(RWF.code)}" placeholder="RNW1-…" size="40"></label>
          <button class="sm" data-rnw="importcode">Remember this code</button></div>
        <div class="mut">A code is only the recipe: it shows the map's settings here, and Add to game rebuilds it with the generator.</div></div>
      ${R.cli && R.cli.ok ? '' : can ? `<p><button class="sm" data-rnw="library" ${busy || R.busy ? 'disabled' : ''}>Also ask Random New World for its own list</button> <span class="mut">(shows maps it keeps that are not installed; starts its command line)</span></p>` : '<p class="mut">To also read Random New World’s own list of maps, point me to its folder under Make a new map first.</p>'}`;
  } else {
    body = `${gbox}${gstat}${notes}${hub}<h3>Make a new map</h3><div class="rnw-form">
      <label>World type <select data-rnwf="preset">${(R.presets || []).map(x => `<option value="${x.id}" ${RWF.preset === x.id ? 'selected' : ''}>${esc(x.title)} - ${esc(x.about)}</option>`).join('')}</select></label>
      <label>Seed <input data-rnwf="seed" value="${esc(RWF.seed)}" placeholder="empty = random" inputmode="numeric" size="22"></label>
      <label>or a world code <input data-rnwf="code" value="${esc(RWF.code)}" placeholder="RNW1-…" size="30"></label>
      <button class="pri" data-rnw="new" ${can && !busy ? '' : 'disabled'}>Make map</button></div>
      ${rnwSettingsHtml()}
      <p class="mut">Takes some minutes and about 7.5 GB of free memory; the map needs about 1.2 GB of disk${R.free_gb != null ? ` (${R.free_gb} GB free here)` : ''}. A world code makes the same map again (with the same game and generator version).</p>`;
  }
  $('view').innerHTML = head + back + say + body + jobbox + rnwMapHtml() + worlds + '</div>';
  if (RWM && RWM.ready && $('rnwmapcv')) $('rnwmapcv').appendChild(RWM.canvas);   // the painted map is kept between redraws
}
// The settings menu of the Make screen: everything is done here, Random New World's own window is never opened. A box left empty keeps
// the world type's own value; the numbers go to the server with Make map, which writes them into the world code.
function rnwSettingsHtml() {
  const list = ((RW && RW.settings) || []).filter(x => !x.preset || x.preset === RWF.preset);
  if (!list.length) return '';
  const open = RWF.adv;
  const rows = list.map(x => `<label title="${esc(x.about)}">${esc(x.label)}${x.unit === '%' ? ' (%)' : ''}
      <input data-rnwset="${esc(x.id)}" value="${esc(RWF.set[x.id] == null ? '' : RWF.set[x.id])}" placeholder="${x.min}–${x.max}" inputmode="numeric" size="8"></label>`).join('');
  return `<div class="rnw-adv"><button class="lnk" data-rnw="adv">${open ? '▾ Hide settings' : '▸ Settings (optional)'}</button>
    ${open ? `<div class="mut">Leave a box empty to keep the world type's own value. These are written into the world code, which Random New World then builds; you never open its window.</div>
    <div class="rnw-form" style="margin-top:6px">${rows}<button class="sm" data-rnw="advclear">Clear all</button></div>` : ''}</div>`;
}
async function loadCompare() {
  const others = S.playsets.filter(x => x.id !== S.active);
  if (!others.some(x => x.id === cmpWith)) cmpWith = others.length ? others[0].id : null;
  C = cmpWith ? await api(`compare/${S.active}/${cmpWith}`) : null;
  if (tab === 'compare') render();
}
function viewCompare(p) {
  const others = S.playsets.filter(x => x.id !== S.active), o = S.playsets.find(x => x.id === cmpWith);
  if (!others.length) { $('view').innerHTML = '<div class="empty">Create or import a second playset to compare it with this one.</div>'; return; }
  const bar = `<div class="cmp-bar"><span class="mut">Compare <b>${esc(p.name)}</b> with</span><select id="cmpsel">${others.map(x => `<option value="${esc(x.id)}" ${x.id === cmpWith ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></div>`;
  if (!C || !o) { $('view').innerHTML = bar + '<div class="empty">Loading…</div>'; wireCmp(); return; }
  const sm = k => `${C.summary[k].errors} errors, ${C.summary[k].warnings} warnings, ${C.summary[k].conflicts} conflicts`;
  const here = esc(p.name), there = esc(o.name);
  const row = (id, extra, btn) => `<div class="row static"><span class="nm" style="cursor:default">${esc(nameOf(id))}</span>${extra || ''}${btn || ''}</div>`;
  const head = (t, n, btn) => n ? `<div class="cmp-h"><span>${t} <span class="mut">(${n})</span></span>${btn || ''}</div>` : '';
  let h = bar;
  if (C.identical) h += '<div class="row static ok">These playsets are identical.</div>';
  h += `<div class="cmp-bar"><button class="sm" data-cmp="merge" title="Make a new playset with every mod of both (this one's order first); neither playset is changed">Merge both into a new playset</button></div>`;
  h += `<div class="cmp-sum"><span>${here}: ${sm('a')}</span><span>${there}: ${sm('b')}</span></div>`;
  h += head(`Only in ${here}`, C.only_a.length) + C.only_a.map(id => row(id)).join('');
  h += head(`Only in ${there}`, C.only_b.length, '<button class="sm" data-cmp="addall">Add all to ' + here + '</button>') +
    C.only_b.map(id => row(id, '', `<button class="sm" data-cmp="add" data-id="${esc(id)}">+ Add</button>`)).join('');
  h += head('Enabled in one, disabled in the other', C.state.length) +
    C.state.map(s => row(s.id, `<span class="b">${here}: ${s.a}</span><span class="b">${there}: ${s.b}</span>`,
      `<button class="sm" data-cmp="state" data-id="${esc(s.id)}" data-to="${s.b}">Match ${there}</button>`)).join('');
  h += head('Loaded in a different order', C.moved.length, '<button class="sm" data-cmp="order">Match ' + there + '\'s order</button>') +
    C.moved.map(m => row(m.id, `<span class="b">#${m.a} in ${here}</span><span class="b">#${m.b} in ${there}</span>`)).join('');
  h += head('Settings that differ', C.settings.length) + C.settings.map(s => {
    const f = v => esc(Array.isArray(v) ? (v.join(' ') || '—') : typeof v === 'boolean' ? (v ? 'on' : 'off') : (v || '—'));
    return `<div class="row static"><span class="nm" style="cursor:default">${esc(s.field.replace('_', ' '))}</span><span class="b">${here}: ${f(s.a)}</span><span class="b">${there}: ${f(s.b)}</span></div>`;
  }).join('');
  $('view').innerHTML = h;
  wireCmp();
}
function wireCmp() {
  const sel = $('cmpsel');
  if (sel) sel.onchange = guard(async () => { cmpWith = sel.value; C = null; render(); await loadCompare(); });
}
document.addEventListener('click', guard(async e => {
  const t = e.target, act = t.dataset && t.dataset.cmp, p = cur(); if (!p) return;
  if (!act) return;
  if (act === 'merge') {
    const o = S.playsets.find(x => x.id === cmpWith); if (!o) return;
    const n = prompt('Name for the merged playset', `${p.name} + ${o.name}`); if (!n) return;
    const r = await api(`playsets/${p.id}/merge`, {with: o.id, name: n});
    await api(`playsets/${r.id}/activate`, {}); tab = 'order'; return load();
  }
  if (act === 'add') await patch(q => ({mods: q.mods.includes(t.dataset.id) ? q.mods : [...q.mods, t.dataset.id]}));
  if (act === 'addall') await patch(q => ({mods: [...q.mods, ...C.only_b.filter(id => !q.mods.includes(id))]}));
  if (act === 'state') {
    const id = t.dataset.id, on = t.dataset.to === 'enabled';
    await patch(q => ({disabled: on ? q.disabled.filter(x => x !== id) : [...q.disabled, id]}));
  }
  if (act === 'order') {
    const common = new Set([...C.same, ...C.moved.map(m => m.id)]);
    const slots = p.mods.map((m, i) => common.has(m) && !p.disabled.includes(m) ? i : -1).filter(i => i >= 0);
    const next = [...p.mods];
    C.common_order_b.forEach((id, k) => { next[slots[k]] = id; });
    await patch({mods: next});
  }
}));

// Replace this app with the newest release (downloaded app only), then reload once the new copy answers.
async function selfUpdate(say, ask = true, channel = 'stable') {
  say = say || toast;
  if (ask && !confirm(channel === 'nightly' ? 'Install the newest NIGHTLY build and restart Ronin Mod Manager? It may contain bugs. Your playsets and settings are kept.' : 'Download the newest version and restart Ronin Mod Manager? Your playsets and settings are kept.')) return;
  let st = await app('self-update', {channel});
  for (let i = 0; i < 600 && ['working', 'restarting'].includes(st.status); i++) {
    say(st.message || 'Updating…');
    await new Promise(r => setTimeout(r, 1000));
    try { st = await app('self-update'); } catch (e) { if (st.status === 'restarting') break; throw e; }  // old copy exited
  }
  if (st.status === 'error') throw new Error(st.message);
  if (st.status === 'current') return say(st.message);
  say('Restarting…');
  for (let i = 0; i < 600; i++) {   // wait for the new copy (it first does its start-up work), then hand over
    await new Promise(r => setTimeout(r, 1000));
    try {
      const r = await fetch('/api/games'); if (!r.ok) continue;
      const g = await r.json(); if (g.ready === false) { say('The new version is getting ready…'); continue; }
      if (g.mode === 'window') {   // the new copy opened its own window: this old one goes away (it must not become a second one)
        await new Promise(r2 => setTimeout(r2, 4000)); window.close();
        await new Promise(r2 => setTimeout(r2, 1500));
        document.body.innerHTML = '<p style="font:16px sans-serif;padding:32px">Ronin Mod Manager was updated and has opened in a new window. You can close this one.</p>';
        return;
      }
      return location.reload();    // a browser tab: the same tab shows the new version
    } catch (e) { /* not up yet */ }
  }
  throw new Error('Ronin Mod Manager did not come back. Start it again from its icon; the update itself was installed.');
}
function banner() {
  const b = $('banner'), u = GI.update; b.className = '';
  if (!u || !u.update_available || GI.settings.dismissed_update === u.latest) { b.hidden = true; b.innerHTML = ''; return; }
  const link = u.url.startsWith(REPO_LINK) ? u.url : REPO_LINK + 'releases';
  b.hidden = false;
  b.innerHTML = `<span class="grow">${u.build ? `<b>Nightly build ${esc(u.build)} is available</b> <span class="mut">(you have ${GI.build ? 'nightly build ' + esc(GI.build) : esc(GI.version)})</span>`
      : `<b>Version ${esc(u.latest)} is available</b> <span class="mut">(you have ${esc(GI.version)}${GI.build ? ', nightly build ' + esc(GI.build) : ''})</span>`}</span>
    ${GI.can_self_update ? '<button class="sm pri" id="bn-now">Update now</button>' : ''}
    <a href="${esc(link)}" target="_blank" rel="noopener noreferrer">View release</a><button class="sm" id="bn-dismiss">Dismiss</button>`;
  if ($('bn-now')) $('bn-now').onclick = guard(() => selfUpdate(undefined, true, u.build ? 'nightly' : 'stable'));
  $('bn-dismiss').onclick = guard(async () => { GI.settings = await app('settings', {dismissed_update: u.latest}); banner(); });
}
$('dlg').addEventListener('close', () => { $('dlg').className = ''; });
$('appcfg').onclick = () => openPaths(false);
let inspectT;
async function inspect() {
  const v = $('p-game').value.trim(), el = $('p-gst');
  if (!v) { el.textContent = ''; return; }
  const r = await api('inspect?path=' + encodeURIComponent(v)), i = r.install;
  el.innerHTML = i ? `<span class="ok">✔ ${esc(GNAME())} found${i.version ? ' · version ' + esc(i.version) : ''} · ${esc(i.path)}</span>`
    : `<span class="err">✖ No ${esc(GNAME())} install here (expected a ${esc(S.game.install_marker || 'game')} folder)</span>`;
  if (i && !$('p-ws').value) $('p-ws').value = i.workshop_dir || '';
}
// W&R: Speed256x (fast-forward up to 300x with auto-pause), started by the manager after Play without any loader
const S256_LABELS = {turbo: 'Turbo (off = the game\'s own ~2.9x)', auto_stop: 'Auto-stop', stop_to_normal: 'Drop to 1x instead of pausing',
  stop_month: 'Stop on a new month', stop_season: 'Stop on a new season', stop_year: 'Stop on a new year', stop_research: 'Stop when research finishes',
  stop_construction: 'Stop when construction finishes', stop_fire: 'Stop on fire', stop_disaster: 'Stop on disasters'};
function s256Result(l) { return !l ? 'not started since the manager opened' : `${l.done ? '' : '… '}${l.msg} (${new Date(l.at * 1000).toLocaleTimeString()})`; }
async function s256Panel(r) {
  const box = $('s256'); if (!box) return;
  r = r || await api('speed256x', {action: 'status'});
  const sp = r.speeds.includes(r.ini.speed) ? r.speeds : [...r.speeds, r.ini.speed].sort((a, b) => a - b);
  box.innerHTML = `<h3>Speed256x</h3>
    <p class="desc">The game's fast-forward (&gt;&gt;) runs at up to 300x and pauses itself on the events you tick. After Play, once the game window is open, the manager loads <code>Speed256x.dll</code> from its own folder into the game (no TesmioLoader, nothing written to the game folder).</p>
    <label class="srow"><span class="rt"><b>Speed256x (fast-forward up to 300x)</b><span class="hint">${r.installed ? 'Installed' : 'Not installed'}${r.sha256 ? ' · SHA-256 ' + esc(r.sha256) : ''}<br>Last start: ${esc(s256Result(r.last))}</span></span><input type="checkbox" class="sw" id="s256-on" ${r.on ? 'checked' : ''}></label>
    <label class="fld" for="s256-src">Install from (folder with Speed256x.dll, e.g. the Speed256x build's dist\Speed256x\plugins)</label><input type="text" id="s256-src" value="${esc(r.source)}">
    <div class="acts"><button id="s256-inst">${r.installed ? 'Update' : 'Install'}</button></div>
    ${r.installed ? `<div class="s256-ini"><label class="fld" for="s256-speed">Fast-forward speed</label><select id="s256-speed">${sp.map(v => `<option value="${v}" ${v === r.ini.speed ? 'selected' : ''}>${v}x</option>`).join('')}</select>
      ${Object.entries(S256_LABELS).map(([k, t]) => `<label class="srow"><span class="rt"><b>${esc(t)}</b></span><input type="checkbox" class="sw" data-s256="${k}" ${r.ini[k] ? 'checked' : ''}></label>`).join('')}
      <div class="acts"><button id="s256-save">Save Speed256x settings</button></div><p class="hint">Saved to ${esc(r.folder)}\\Speed256x.ini; a running game picks changes up within a second. Other keys in the file are left as they are.</p></div>` : ''}`;
  $('s256-on').onchange = guard(async () => { s256Panel(await api('speed256x', {action: 'set', on: $('s256-on').checked})); toast($('s256-on').checked ? 'Speed256x starts with the game after Play.' : 'Speed256x is off.'); });
  $('s256-inst').onclick = guard(async () => {
    await api('speed256x', {action: 'set', source: $('s256-src').value.trim()});
    const n = await api('speed256x', {action: 'install'}); s256Panel(n); toast('Speed256x installed (your settings were kept if you had any).');
  });
  if ($('s256-save')) $('s256-save').onclick = guard(async () => {
    const values = {speed: +$('s256-speed').value};
    box.querySelectorAll('[data-s256]').forEach(c => { values[c.dataset.s256] = c.checked; });
    s256Panel(await api('speed256x', {action: 'ini', values})); toast('Speed256x settings saved.');
  });
}
// after Play: wait for the injector's answer and show it
async function s256Follow(since) {
  for (let i = 0; i < 200; i++) {
    await new Promise(res => setTimeout(res, 3000));
    let r; try { r = await api('speed256x', {action: 'status'}); } catch (e) { return; }
    if (r.last && r.last.done && r.last.at >= since) { toast(r.last.msg, !/attach code 0:/.test(r.last.msg)); return; }
  }
}
async function openPaths(first) {
  const d = $('dlg'), st = GI.settings;
  d.className = 'wide';
  d.innerHTML = `<div class="st-head"><h2>${first ? 'Set up ' + esc(GNAME()) : 'Settings'}</h2>
      <span class="mut">Ronin Mod Manager v${esc(GI.version)}${GI.build ? ' (nightly build ' + esc(GI.build) + ')' : ''}${S.game.verified ? '' : ' · launching is <b>not yet verified</b> on a real ' + esc(GNAME()) + ' install'}</span>
    </div>
    <div class="st-body">
    <nav class="st-tabs" id="st-tabs"><button data-st="game" class="on"><i>🎮</i>Game</button><button data-st="store"><i>📁</i>Storage</button><button data-st="play"><i>▶</i>Playing</button><button data-st="ui"><i>🎨</i>UI</button><button data-st="dl"><i>⬇</i>Downloads</button><button data-st="app"><i>⟳</i>App &amp; updates</button></nav>
    <div class="st-panes">
    <section data-pane="game">
      <div class="card">
        <h3>${esc(GNAME())} install</h3>
        <p class="desc">Where the game is installed. Paste any path inside the install folder and the manager finds the right one.</p>
        <div id="p-found" class="mut"></div>
        <label class="fld" for="p-game">Game folder</label><input type="text" id="p-game" value="${esc(S.game_root)}"><div class="st" id="p-gst"></div>
      </div>
      <div class="card">
        <h3>Check this game <span class="b warn">beta</span></h3>
        <p class="desc">Shows step by step what the app found for ${esc(GNAME())} (install, folders, mods, launcher) and what it was looking for where something is missing.</p>
        <div class="acts"><button id="dg-run">Check now</button><button id="dg-copy" hidden>Copy report</button></div>
        <div id="dg-out"></div>
      </div>
      ${S.game.custom ? `<div class="card">
        <h3>Added game <span class="b warn">beta</span></h3>
        <p class="desc">You added this game yourself, so nothing about it is checked against a real install. If something does not work, use "Check this game" above and fix the field it points to.</p>
        <div class="acts"><button id="cg-edit">Edit this game…</button><button id="cg-remove" class="danger">Remove from the list…</button></div>
      </div>` : ''}
    </section>
    <section data-pane="ui" hidden>
      <div class="card">
        <h3>Colour scheme</h3>
        <p class="desc">How ${esc(GNAME())} looks in this app. "Game look" is the game's own colours. Changes apply straight away.</p>
        <div class="schemes">${[['default', 'Game look', null], ...Object.entries(SCHEMES).map(([k, x]) => [k, x.name, x.v])].map(([k, n, v]) => {
          const c = v || (G && GI.games.find(g => g.id === G).theme) || {};
          return `<button class="scheme ${S.ui_scheme === k ? 'on' : ''}" data-scheme="${k}"><b>${esc(n)}</b><span class="chips">${['--bg', '--panel', '--acc', '--p2'].map(x => `<i style="background:${esc(c[x] || '#444')}"></i>`).join('')}</span></button>`;
        }).join('')}</div>
      </div>
      <div class="card">
        <h3>Text size</h3>
        <p class="desc">Makes everything in the app bigger or smaller.</p>
        <select id="ui-text">${Object.entries(TEXT_SIZES).map(([k, [n]]) => `<option value="${k}" ${S.ui_text === k ? 'selected' : ''}>${n}</option>`).join('')}</select>
      </div>
      <div class="card">
        <h3>Picture size</h3>
        <p class="desc">How big the mod pictures and the rows are. They also grow with the text size above.</p>
        <select id="ui-img">${Object.entries(IMG_SIZES).map(([k, [n]]) => `<option value="${k}" ${(S.ui_img || 'normal') === k ? 'selected' : ''}>${n}</option>`).join('')}</select>
      </div>
      <div class="card"><div class="acts"><button id="ui-all">Use these for all games</button><span class="mut" id="ui-msg"></span></div></div>
    </section>
    <section data-pane="store" hidden>
      <div class="card">
        <h3>Mods &amp; saves</h3>
        <p class="desc">${S.game.kind === 'modules' ? 'The game\'s folder in Documents, where it keeps saves and the launcher\'s settings. Mods themselves are read from the install\'s Modules folder and the Steam Workshop folder.' : `The game's own folder in Documents. Your mods, saves and <code>${esc(S.game.load_file)}</code> live here.`}</p>
        <label class="fld" for="p-user">User folder</label><input type="text" id="p-user" value="${esc(S.user_dir)}">
      </div>
      <div class="card">
        <h3>Steam Workshop</h3>
        <p class="desc">Where Steam keeps the Workshop mods you subscribed to.</p>
        <label class="fld" for="p-ws">Workshop folder</label><input type="text" id="p-ws" value="${esc(S.workshop_dir)}">
      </div>
    </section>
    <section data-pane="play" hidden>
      <div class="card">
        <h3>Before you play</h3>
        <p class="desc">Checks the manager runs for you.</p>
        <label class="srow" style="${S.game.has_saves && S.game.kind === 'paradox' ? '' : 'display:none'}"><span class="rt"><b>Warn about save versions</b><span class="hint">Warn if the saves were made on a different game release, for example 1.14 saves with 1.15 installed</span></span><input type="checkbox" class="sw" id="p-svc" ${S.save_version_check ? 'checked' : ''}></label>
        <label class="srow" style="${S.game.has_conflicts ? '' : 'display:none'}"><span class="rt"><b>Compare mods with the base game</b><span class="hint">Shows what each mod overrides from the original game files</span></span><input type="checkbox" class="sw" id="p-van" ${S.include_vanilla ? 'checked' : ''}></label>
      </div>
      ${S.game.kind === 'wrsr' ? '<div class="card" id="s256" style="overflow-wrap:anywhere"><h3>Speed256x</h3><p class="mut">Loading…</p></div>' : ''}
      <div class="card">
        <h3>Playsets</h3>
        <p class="desc">How playsets get into the manager. The Import menu (sidebar) does the same by hand.</p>
        <label class="srow"><span class="rt"><b>Import launcher playsets automatically</b><span class="hint">When the game opens, bring in playsets from the game's own launcher that were never imported before</span></span><input type="checkbox" class="sw" id="s-imp-auto" ${st.auto_import_launcher ? 'checked' : ''}></label>
        <label class="srow"><span class="rt"><b>Show the Import button</b><span class="hint">The Import button above the playset list</span></span><input type="checkbox" class="sw" id="s-imp-show" ${st.show_import_button ? 'checked' : ''}></label>
      </div>
    </section>
    <section data-pane="dl" hidden>
      <div class="card">
        <h3>Downloading Workshop mods</h3>
        <p class="desc">Optional. <b>Open in Steam</b> needs nothing. To download straight from here, give the path to <code>steamcmd</code> and the Steam account name it is already logged in with. No password is ever asked for, stored or sent by this app.
          Get steamcmd from Valve: <a href="${STEAMCMD_URL}" target="_blank" rel="noopener noreferrer">SteamCMD download and setup</a> (unzip it, run <code>steamcmd +login &lt;your account&gt;</code> once yourself, then put the path to <code>steamcmd.exe</code> here). Left empty, <b>Refresh</b> or <b>Rescan</b> looks for it in the usual places, such as <code>C:\steamcmd</code> or Downloads, and fills it in.</p>
        <label class="fld" for="p-cmd">steamcmd executable</label><input type="text" id="p-cmd" value="${esc(S.steamcmd)}">
        <label class="fld" for="p-su">Steam account name</label><input type="text" id="p-su" value="${esc(S.steam_user)}">
      </div>
    </section>
    <section data-pane="app" hidden>
      ${GI.launcher && GI.launcher.supported ? `<div class="card">
        <h3>Start file</h3>
        <p class="desc">${GI.launcher.installed ? `Installed: <code>${esc(GI.launcher.bat)}</code>. Start the app from that .bat (or a shortcut to it).${GI.launcher.here ? '' : ' This window is not that copy; running "Install on this PC" again copies this one over it.'}` : 'Puts a copy of the app and a "Ronin Mod Manager.bat" in a folder of its own (inside your user profile, no admin needed), so you can delete the downloaded file and always start the same place.'}</p>
        <div class="acts">${GI.launcher.can_install ? `<button id="s-launcher">${GI.launcher.installed ? 'Install again' : 'Install on this PC'}</button>` : '<span class="mut">Only the downloaded .pyzw file can do this.</span>'}</div>
        <label class="srow"><span class="rt"><b>Install new versions when it starts</b><span class="hint">When the .bat starts the app it asks GitHub for a newer release, checks its checksum, installs it and then opens. Mods are never updated by this. Off if you are offline: it just opens.</span></span><input type="checkbox" class="sw" id="s-first" ${st.update_first ? 'checked' : ''}></label>
      </div>` : ''}
      ${GI.shortcut && GI.shortcut.supported ? `<div class="card">
        <h3>Desktop icon</h3>
        <p class="desc">${GI.shortcut.exists ? 'There is a Ronin Mod Manager icon on your desktop.' : 'No Ronin Mod Manager icon on your desktop yet.'} Making it again points it at this copy of the app.</p>
        <div class="acts"><button id="s-shortcut">${GI.shortcut.exists ? 'Make it again' : 'Make desktop icon'}</button></div>
      </div>` : ''}
      ${GI.shortcut && GI.shortcut.steam && GI.shortcut.steam.available ? `<div class="card">
        <h3>Steam library</h3>
        <p class="desc">${GI.shortcut.steam.added ? 'Ronin Mod Manager is in your Steam library as a non-Steam game.' : 'Add Ronin Mod Manager to your Steam library as a non-Steam game, so you can start it from Steam.'}
          <b>Close Steam first</b> (Steam &gt; Exit): Steam rewrites that list when it exits. Your other non-Steam games are kept, and the old list is backed up next to it.</p>
        <div class="acts"><button id="s-steam">${GI.shortcut.steam.added ? 'Update it in Steam' : 'Add to Steam'}</button></div>
      </div>` : ''}
      <div class="card">
        <h3>Updates</h3>
        <p class="desc">${GI.can_self_update ? 'This is the downloaded app. When a newer version exists, update from the banner at the top. Your playsets and settings are kept.' : 'This copy runs from source files, so it cannot replace itself. Update it with Git or download the ZIP again. The downloadable app from the Releases page updates itself.'}</p>
        <label class="srow"><span class="rt"><b>Check for updates on start</b><span class="hint">Off by default. Asks api.github.com for the latest release; nothing is installed until you press Update</span></span><input type="checkbox" class="sw" id="s-auto" ${st.auto_update_check ? 'checked' : ''}></label>
        <label class="srow"><span class="rt"><b>Tell me when Workshop mods were updated</b><span class="hint">Off by default. Once a day, when a game opens, asks Steam which Workshop mods in it have a newer version than the one on this PC, and says so above the load order</span></span><input type="checkbox" class="sw" id="s-modalerts" ${st.mod_update_alerts ? 'checked' : ''}></label>
        <div class="acts"><button id="s-check">Check for updates now</button></div>
        <div id="s-result"></div>
      </div>
      <div class="card">
        <h3>Game logos</h3>
        <label class="srow"><span class="rt"><b>Download missing logos</b><span class="hint">Fetches a missing game logo once from Steam's public art server, only when none is found on this PC</span></span><input type="checkbox" class="sw" id="s-logos" ${st.fetch_logos ? 'checked' : ''}></label>
      </div>
      <div class="card">
        <h3>Nightly builds <span class="b warn">experimental</span></h3>
        <p class="desc">Builds made automatically from the version being worked on, before it becomes a release. They may contain bugs; your playsets and settings are kept. A release only contains what was tried here first. You have: <b>v${esc(GI.version)}${GI.build ? ' · nightly build ' + esc(GI.build) : ' (a normal release)'}</b>. ${GI.build ? 'A copy running a nightly build is offered newer nightly builds first, before any release. To go back to the newest release anyway, press "Go back to the release".' : ''}</p>
        <p class="mut" id="nt-status"></p>
        <div class="acts"><button id="nt-check">Check for a nightly build</button><button id="nt-go" class="danger" disabled>Install the nightly build</button>${GI.build && GI.can_self_update ? '<button id="nt-back">Go back to the release</button>' : ''}</div>
      </div>
      <div class="card">
        <h3>Backup</h3>
        <p class="desc">One file with everything this app saved: your playsets (with their Undo steps and recently deleted ones), notes, settings, the games you added and your own presets, for every game. Use it to move to a new PC or before trying something. Mods, saves and logos are not in it.</p>
        <div class="acts"><a class="btn" id="s-backup" href="/api/backup" download>Save a backup</a><button id="s-restore">Restore from a backup…</button><input type="file" id="s-restoref" accept=".zip" hidden><span id="s-bkmsg" class="mut"></span></div>
      </div>
      <div class="card">
        <h3>Erase all data <span class="b warn">experimental</span></h3>
        <p class="desc">Deletes everything this app saved: every playset, the library, backups, logos, your own presets and the settings, for all games. Use it for a completely fresh start. The games' own files, your mods, saves and the error log are not touched.</p>
        <div class="acts"><button id="s-erase">Erase all data…</button></div>
      </div>
      <div class="card">
        <h3>GitHub page</h3>
        <p class="desc">The project's home: downloads (Releases), the changelog, and where to report a problem or ask for a feature. It opens in your browser.</p>
        <div class="acts"><button id="s-github">Open the GitHub page</button></div>
      </div>
      <div class="card">
        <h3>Problems</h3>
        <p class="desc">Errors are saved to <code>${esc(GI.log_file || 'Documents/Ronin Mod Manager/RoninModManager-errors.log')}</code>. What the app did with this game (what it found, every Play and the files it wrote) is saved to <code>${esc(S.game_log || 'Documents/Ronin Mod Manager/RoninModManager-' + G + '.log')}</code>. Send that file when a game does not start the way the app said.</p>
      </div>
    </section>
    </div>
    </div>
    <div class="st-foot"><span class="mut">Changes on this window are applied when you press Save.</span><span><button id="p-cancel">${first ? 'Skip' : 'Cancel'}</button> <button id="p-save" class="pri">Save</button></span></div>`;
  if ($('s-steam')) $('s-steam').onclick = guard(async () => {
    const r = await app('add-to-steam', {}); GI.shortcut = r.shortcut;
    toast(r.updated ? 'Updated Ronin Mod Manager in your Steam library. Start Steam to see it.' : 'Added Ronin Mod Manager to your Steam library. Start Steam to see it.');
    $('s-steam').textContent = 'Update it in Steam';
  });
  if ($('s-launcher')) $('s-launcher').onclick = guard(async () => {
    const r = await app('install-launcher', {}); GI.launcher = r; GI.settings = r.settings;
    toast('Installed. Start it from ' + r.bat); $('s-launcher').textContent = 'Install again'; if ($('s-first')) $('s-first').checked = true;
  });
  if ($('s-first')) $('s-first').onchange = guard(async () => { GI.settings = await app('settings', {update_first: $('s-first').checked}); toast($('s-first').checked ? 'New versions install when the app starts.' : 'The app opens without looking for a new version.'); });
  if ($('s-shortcut')) $('s-shortcut').onclick = guard(async () => {
    GI.shortcut = await app('desktop-shortcut', {make: true}); GI.settings.shortcut_asked = true;
    toast('Made "Ronin Mod Manager" on your desktop.'); $('s-shortcut').textContent = 'Make it again';
  });
  // a fixed address (REPO_LINK), opened by the browser itself in a new tab; nothing is sent to the app's server
  $('s-github').onclick = () => { window.open(REPO_LINK, '_blank', 'noopener'); };
  $('st-tabs').onclick = e => {
    const t = e.target.closest && e.target.closest('[data-st]'), k = t && t.dataset.st; if (!k) return;
    d.querySelectorAll('[data-st]').forEach(b => b.classList.toggle('on', b.dataset.st === k));
    d.querySelectorAll('[data-pane]').forEach(x => { x.hidden = x.dataset.pane !== k; });
  };
  $('dg-run').onclick = guard(async () => {
    $('dg-out').innerHTML = '<p class="mut">Checking…</p>';
    const r = await api('diagnose');
    $('dg-out').innerHTML = r.checks.map(c => `<div class="dg ${c.ok ? 'ok' : 'warn'}"><b>${c.ok ? '✓' : '✗'} ${esc(c.label)}</b><div class="mut">${esc(c.detail)}</div></div>`).join('');
    const text = `${r.game} (Ronin Mod Manager v${GI.version})\n` + r.checks.map(c => `${c.ok ? '[ok]' : '[!!]'} ${c.label}: ${c.detail}`).join('\n');
    $('dg-copy').hidden = false;
    $('dg-copy').onclick = () => { try { navigator.clipboard.writeText(text).then(() => toast('Report copied.')); } catch (e) { toast('Could not copy. Select the text instead.', true); } };
  });
  if ($('cg-edit')) {
    $('cg-edit').onclick = () => { d.close(); openGameDialog(G); };
    $('cg-remove').onclick = guard(async () => {
      if (!confirm(`Remove ${GNAME()} from the list?\n\nThe game's own files are never touched. Your playsets for it stay saved here unless you choose to erase them next.`)) return;
      const erase = confirm('Also erase the playsets and settings this app saved for this game?\n\nOK = erase them, Cancel = keep them.');
      const r = await app('custom-games/remove', {id: G, erase_data: erase});
      d.close(); await adoptGames(r); await useGame(GI.games[0].id, true);
    });
  }
  $('s-imp-auto').onchange = guard(async () => { GI.settings = await app('settings', {auto_import_launcher: $('s-imp-auto').checked}); });
  $('s-imp-show').onchange = guard(async () => { GI.settings = await app('settings', {show_import_button: $('s-imp-show').checked}); showImportButton(); });
  const saveUI = async (b, all) => {
    for (const g of all ? GI.games.map(x => x.id) : [G]) { const r = await call(`/api/${g}/ui`, b); if (g === G) S = r; }
    applyUI(); render();
  };
  d.querySelectorAll('[data-scheme]').forEach(b => { b.onclick = guard(async () => {
    await saveUI({ui_scheme: b.dataset.scheme});
    d.querySelectorAll('[data-scheme]').forEach(x => x.classList.toggle('on', x === b));
  }); });
  $('ui-text').onchange = guard(() => saveUI({ui_text: $('ui-text').value}));
  $('ui-img').onchange = guard(() => saveUI({ui_img: $('ui-img').value}));
  $('ui-all').onclick = guard(async () => { await saveUI({ui_scheme: S.ui_scheme, ui_text: S.ui_text, ui_img: S.ui_img || 'normal'}, true); $('ui-msg').textContent = 'Done.'; });
  $('nt-check').onclick = guard(async () => {
    $('nt-status').textContent = 'Checking…'; $('nt-go').disabled = true;
    const r = await app('nightly');
    $('nt-status').textContent = r.message + (r.published ? ` (built ${when(r)})` : '') + (r.update_available && !GI.can_self_update ? ' This copy runs from source files, so it cannot replace itself.' : '');
    $('nt-go').disabled = !(r.update_available && GI.can_self_update);
  });
  if ($('nt-back')) $('nt-back').onclick = guard(async () => {
    if (!confirm('Replace this nightly build with the newest release and restart Ronin Mod Manager? Your playsets and settings are kept.')) return;
    $('nt-back').disabled = true;
    try { await selfUpdate(m => { $('nt-status').textContent = m; }, false, 'release'); } finally { $('nt-back').disabled = false; }
  });
  $('nt-go').onclick = guard(async () => {
    $('nt-go').disabled = true;
    try { await selfUpdate(m => { $('nt-status').textContent = m; }, true, 'nightly'); } finally { $('nt-go').disabled = false; }
  });
  $('s-restore').onclick = () => $('s-restoref').click();
  $('s-restoref').onchange = guard(async () => {
    const f = $('s-restoref').files[0]; $('s-restoref').value = ''; if (!f) return;
    if (!confirm(`Restore "${f.name}"?\n\nThe playsets and settings in it replace the ones you have now, for every game in the backup. A copy of what you have now is saved first (in the app's data folder, app-backups), so this can be undone.`)) return;
    $('s-bkmsg').textContent = 'Restoring…';
    let r;
    try { r = await call('/api/restore-backup', undefined, f); } catch (e) { $('s-bkmsg').textContent = ''; throw e; }
    alert(`Restored ${r.restored.length} file${r.restored.length === 1 ? '' : 's'}.\n\nWhat you had before is saved as:\n${r.safety_copy}`);
    location.reload();
  });
  $('s-erase').onclick = guard(async () => {
    const t = prompt('This deletes ALL playsets and settings saved by this app, for every game. Your games and mods are not touched.\n\nType ERASE to continue.');
    if (t === null) return;
    const r = await app('erase-all', {confirm: t.trim()});
    if (r.failed.length) { alert('Some data could not be deleted:\n' + r.failed.join('\n')); }
    location.reload();
  });
  $('s-logos').onchange = guard(async () => { GI.settings = await app('settings', {fetch_logos: $('s-logos').checked}); });
  d.showModal();
  if (S.game.kind === 'wrsr') s256Panel().catch(e => { if ($('s256')) $('s256').innerHTML = `<h3>Speed256x</h3><div class="warn">${esc(e.message)}</div>`; });
  $('p-cancel').onclick = guard(async () => { if (first) { S = await api('skip-setup', {}); } d.close(); });
  $('p-game').oninput = () => { clearTimeout(inspectT); inspectT = setTimeout(guard(inspect), 250); };
  $('p-save').onclick = guard(async () => {
    S = await api('paths', {game_dir: $('p-game').value.trim(), user_dir: $('p-user').value.trim(), workshop_dir: $('p-ws').value.trim(),
      include_vanilla: $('p-van').checked, save_version_check: $('p-svc').checked, steamcmd: $('p-cmd').value.trim(), steam_user: $('p-su').value.trim()});
    d.close(); await load(true);
  });
  $('s-modalerts').onchange = guard(async () => {
    GI.settings = await app('settings', {mod_update_alerts: $('s-modalerts').checked});
    toast($('s-modalerts').checked ? 'Will ask Steam once a day which Workshop mods were updated.' : 'Mod update alerts are off.');
    if ($('s-modalerts').checked) autoModUpdates();
  });
  $('s-auto').onchange = guard(async () => { GI.settings = await app('settings', {auto_update_check: $('s-auto').checked}); toast($('s-auto').checked ? 'Will check for updates on start.' : 'Automatic update checks are off.'); });
  $('s-check').onclick = guard(async () => {
    $('s-result').innerHTML = '<span class="mut">Checking…</span>';
    const u = await app('update-check', {force: true});
    GI.update = u; banner();
    const link = u.url.startsWith(REPO_LINK) ? u.url : REPO_LINK + 'releases';
    $('s-result').innerHTML = `<div class="${u.status === 'update' ? 'ok' : u.status === 'current' ? 'ok' : 'warn'}"><b>${esc(u.message)}</b></div>` +
      (u.latest ? `<div class="mut">Running ${esc(u.current)} · latest ${esc(u.latest)}${u.published ? ' · ' + esc(when(u)) : ''}</div>` : '') +
      (u.notes ? `<div class="notes">${esc(u.notes)}</div>` : '') +
      (u.status === 'update' ? `<div class="acts">${GI.can_self_update ? '<button class="pri" id="s-now">Download and restart</button> ' : ''}<a href="${esc(link)}" target="_blank" rel="noopener noreferrer">Release page</a></div><div id="s-prog" class="mut"></div>` : '');
    if ($('s-now')) $('s-now').onclick = guard(async () => {
      $('s-now').disabled = true; $('s-check').disabled = true;
      try { await selfUpdate(m => { $('s-prog').textContent = m; }, false, u.build ? 'nightly' : 'stable'); }
      catch (e) { $('s-now').disabled = false; $('s-check').disabled = false; throw e; }
    });
  });
  inspect();
  const {installs} = await api('detect');
  $('p-found').innerHTML = installs.length ? '<b>Found on this PC:</b>' + installs.map(i => `<div><label class="chk" style="margin:4px 0;color:var(--ink)"><input type="radio" name="inst" value="${esc(i.path)}" ${i.path === S.game_root ? 'checked' : ''}> ${esc(i.path)}${i.version ? ' <span class="mut">v' + esc(i.version) + '</span>' : ''}</label></div>`).join('')
    : `<span class="warn">Could not find ${esc(GNAME())} automatically — paste the folder below.</span>`;
  $('p-found').onchange = e => { if (e.target.name === 'inst') { $('p-game').value = e.target.value; $('p-ws').value = ''; guard(inspect)(); } };
}

// ---- presets ----
// "Open in Steam" goes through the missing mods one at a time: open one page, Subscribe there, then Next.
let steamQ = null;   // {list: [{workshop_id, name}], i: index of the page opened last}
function steamStepHtml() {
  if (!steamQ) return '';
  const {list, i} = steamQ, m = list[i], last = i >= list.length - 1;
  return `<div class="steam-step"><b>${i + 1} of ${list.length}:</b> ${esc(m.name)} <span class="mut">#${esc(m.workshop_id)}</span> is open in Steam. Press Subscribe there, then
    ${last ? '' : `<button data-dl="steam-next" class="pri">Next mod →</button>`}
    <button data-dl="steam-again">Open it again</button> <button data-dl="steam-stop">${last ? 'Done' : 'Stop'}</button>
    ${last ? '<div>That was the last one. Press <b>Refresh</b> once Steam has finished downloading.</div>' : ''}</div>`;
}
async function steamOpen() {
  const el = $('dlstat'); if (el) el.innerHTML = steamStepHtml();   // show the step at once; Steam can take a moment
  await api('downloads', {ids: [steamQ.list[steamQ.i].workshop_id], method: 'steam'});
}
async function loadPresets() { P = await api('presets'); if (tab === 'presets') render(); }
function viewPresets() {
  if (!P) { $('view').innerHTML = '<div class="empty">Loading…</div>'; loadPresets(); return; }
  const miss = lastMissing.length ? `<div class="pre"><h3>Not installed yet (${lastMissing.length})</h3>
    <p>${lastMissing.map(m => `${esc(m.name)} <span class="mut">#${esc(m.workshop_id)}</span>`).join('<br>')}</p>
    <div class="acts"><button data-dl="steam" title="Opens the first missing mod's Steam page; Next opens the one after it">Open in Steam, one by one…</button>${S.steamcmd && S.steam_user ? '<button data-dl="steamcmd" class="pri">Download with steamcmd</button>' : `<span class="mut">Set steamcmd in Settings to download from here (<a href="${STEAMCMD_URL}" target="_blank" rel="noopener noreferrer">get steamcmd</a>).</span>`}
    <button data-dl="rescan">Refresh</button></div>
    <p class="mut dl-ways"><b>Open in Steam</b>: you press Subscribe on each mod's page; Steam installs them and keeps them updated.
    ${S.game.kind === 'modules' ? `<br><b class="warn">⚠ Download with steamcmd</b>: everything comes down in one go and is copied into the game's <code>Modules</code> folder (an older copy there goes to the backup folder first). <b>Steam does not update these copies</b>, and while one is in <code>Modules</code> the game loads it instead of a subscribed copy of the same mod. That is useful to keep a version that works when an update breaks a mod; to go back to Steam's copy, uninstall the mod here.` : '<br><b>Download with steamcmd</b>: everything comes down in one go into the steamcmd folder; Steam does not update those copies.'}</p><div id="dlstat" class="mut">${steamStepHtml()}</div></div>` : '';
  const imp = `<div class="pre"><h3>Import a Workshop collection</h3><p class="mut">Paste a Steam Workshop collection link. Only the list of mods is fetched from Steam (nothing is downloaded) and saved as a preset.</p>
    <div class="acts"><input id="col-url" placeholder="https://steamcommunity.com/sharedfiles/filedetails/?id=…" style="flex:1;min-width:0"><button id="col-go" class="pri">Import</button></div></div>`;
  $('view').innerHTML = imp + miss + (P.map(x => `<div class="pre"><h3>${esc(x.name)} ${x.status === 'verified' ? '<span class="b ok">verified</span>' : '<span class="b warn">unverified</span>'} <span class="b">${x.installed}/${x.total} installed</span></h3>
    <p>${esc(x.description)}</p><p>${x.mods.map(m => esc(m.name)).join(' · ')}</p>
    <div class="acts"><button class="pri" data-preset="${esc(x.id)}">Create playset</button></div></div>`).join('')
    || `<div class="empty">No presets for ${esc(GNAME())}.<br>Save one from a playset's settings, or drop a JSON file in the presets folder.</div>`);
}
function drawer() {
  const typing = $('d-note');
  if (typing && document.activeElement === typing && typing.dataset.mod === sel) return;   // never redraw under a note being written
  const d = $('drawer'), m = sel && M(sel);
  d.className = m ? 'open' : '';
  if (!m) { d.innerHTML = ''; return; }
  const p = cur(); if (!p) return;
  const idx = p.mods.indexOf(m.id), note = A && A.notes[m.id];
  const deps = m.dependencies.map(x => {
    const dm = S.mods.find(o => o.name === x || String(o.remote_id) === x || 'ugc_' + o.remote_id === x);
    const st = !dm ? '<span class="b err">not installed</span>' : p.mods.includes(dm.id) && !p.disabled.includes(dm.id) ? '<span class="b ok">enabled</span>' : '<span class="b warn">not enabled</span>';
    return `<p>${esc(x)} ${st}</p>`;
  }).join('') || '<p class="mut">None</p>';
  d.innerHTML = `<button class="sm" data-close="1" style="float:right">✕</button><div class="d-img">${thumb(m, 'xl')}</div><h2>${esc(m.name)}</h2>
    <p class="mut">${esc(m.version ? 'v' + m.version : '')} ${badges(m)}</p>
    ${m.description ? `<p>${esc(m.description)}</p>` : ''}
    ${m.supported_version ? `<h3>Made for game version</h3><p>${esc(m.supported_version)}${isOutdated(m) ? ` <span class="b old">outdated: the game is ${esc(S.game_version)}</span>` : ''}</p>` : ''}
    ${m.tags.length ? `<h3>Tags</h3><p>${m.tags.map(t => `<span class="b">${esc(t)}</span>`).join(' ')}</p>` : ''}
    ${m.remote_id ? `<p><button class="sm" data-dl1="${esc(m.remote_id)}" title="Opens this mod's Steam Workshop page in Steam">Open in Workshop</button></p>` : ''}
    ${ghDrawer(m, p)}
    ${idx >= 0 && !p.virtual ? `<h3>Your note in this playset</h3><textarea id="d-note" data-mod="${esc(m.id)}" maxlength="300" rows="2" placeholder="Why it is here, or why it is switched off (only you see this; it goes with Export)">${esc((p.mod_notes || {})[m.id] || '')}</textarea>` : ''}
    <h3>Dependencies</h3>${deps}
    ${idx >= 0 && note ? `<h3>Why is it here?</h3><p>${esc(note.reason)}</p>` : ''}
    ${issuesOf(m.id).length ? `<h3>Issues</h3>${issuesOf(m.id).map(i => `<p class="${i.severity === 'error' ? 'err' : 'warn'}">${esc(i.message)} ${fixBtn(i)}</p>`).join('')}` : ''}
    <h3>Location</h3><p class="mut"><code>${esc(m.root || '—')}</code></p>
    <h3>Files</h3><div id="d-files"><button class="sm" data-filesof="${esc(m.id)}">Show file tree</button></div>
    ${m.source === 'local' && m.exists ? `<p><button class="danger sm" data-uninstall="${esc(m.id)}">Uninstall (kept in backups)</button></p>` : ''}`;
  const ta = $('d-note');
  if (ta) ta.onchange = guard(() => {   // saved when the box loses focus (one Undo step per note)
    const id = m.id, text = ta.value.trim();
    return patch(ps => { const n = {...(ps.mod_notes || {})}; if (text) n[id] = text; else delete n[id]; return {mod_notes: n}; });
  });
}

// ---- actions ----
document.addEventListener('click', guard(async e => {
  const t = e.target, p = cur(), ds = t.dataset; if (!p) return;
  const cn = t.closest('[data-closenote]'); if (cn) { closedNotes.add(cn.dataset.closenote); return render(); }
  const starPs = t.closest('[data-favps]'), starMod = t.closest('[data-favmod]');
  if (starPs) { const id = starPs.dataset.favps, ps = S.playsets.find(x => x.id === id); await api(`playsets/${id}/update`, {favorite: !(ps && ps.favorite)}); return load(); }
  if (starMod) { const id = starMod.dataset.favmod, on = !(S.fav_mods || []).includes(id); S.fav_mods = (await api('fav-mod', {id, on})).fav_mods; return render(); }
  const psRow = t.closest('[data-ps]');
  if (psRow) {   // show the playset at once; the app is told in order, and the answers it already has come back from its memory
    const id = psRow.dataset.ps; if (id === S.active) return;
    S.active = id; sel = null; T = null; P = null; render();
    activateQ = activateQ.then(() => api(`playsets/${id}/activate`, {}), () => api(`playsets/${id}/activate`, {}));
    await activateQ; return analyse();
  }
  const tb = t.closest('#tabs [data-tab]');   // a tab holds an icon, a label and a count: a click on any of them counts
  if (tb) { tab = tb.dataset.tab; render(); await enterTab(); return; }
  if (ds.f) { flt = ds.f; render(); }
  const pick = t.closest('[data-sel]');   // a picture's tile holds an image inside it
  if (pick) { const id = pick.dataset.sel; sel = sel === id ? null : id; render(); }
  if (ds.close) { sel = null; render(); }
  if (ds.add) await addWithDeps(ds.add);
  if (ds.rm) await patch(q => ({mods: q.mods.filter(x => x !== ds.rm)}));
  if (ds.mv) {
    const [i, d] = ds.mv.split(',').map(Number), j = i + d;
    if (j >= 0 && j < p.mods.length) { const m = [...p.mods]; [m[i], m[j]] = [m[j], m[i]]; await patch({mods: m}); }
  }
  if (ds.bulk) { Object.assign(p, await api(`playsets/${p.id}/${ds.bulk}`, {})); render(); analyse(); }
  if (e.target.id === 'col-go') {
    const url = $('col-url').value.trim(); if (!url) return;
    try { const r = await api('presets/import-collection', {url}); P = null; toast(`Imported "${r.name}" (${r.mods.length} mods). Create a playset from it below.`); loadPresets(); }
    catch (err) { toast(err.message || String(err)); }
  }
  if (ds.preset) {
    const r = await api(`presets/${ds.preset}/apply`, {});
    lastMissing = r.missing; steamQ = null; await api(`playsets/${r.id}/activate`, {}); await load();
    tab = 'presets'; render();
    toast(r.missing.length ? `Playset created. ${r.missing.length} mod(s) still need downloading.` : 'Playset created. Everything is installed.');
  }
  const rb = t.closest('[data-rnw]');
  if (rb) {
    const act = rb.dataset.rnw;
    if (act === 'refresh') return RW.step === 'menu' ? loadRnw(false, false) : rnwGo(RW.step);
    if (act === 'closemap') { RWM = null; return render(); }
    if (act === 'info') { const k = rb.dataset.k; if (RWOPEN.has(k)) RWOPEN.delete(k); else RWOPEN.add(k); return render(); }
    if (act === 'menu') { RW.step = 'menu'; render(); return loadRnw(true); }
    if (act === 'goimport') return rnwGo('import');
    if (act === 'gomake') return rnwGo('make');
    if (act === 'library') return rnwReadLibrary();
    if (act === 'importdir') {
      const path = (RWF.path || '').trim(); if (!path) return toast('Choose a .rnworld file or a map folder first.', true);
      rnwSay('Checking it and importing (a map file is remembered; a map folder is copied into your mod folder and the original stays where it is)…'); render();
      const r = await api('rnw/import', {path}); RWF.path = '';
      if (r.worlds) {   // map files: done at once
        rnwOk(); for (const w of r.worlds) rnwSay(`Remembered ${w.file}: ${w.preset}, seed ${w.seed}. It is listed below with its settings.`);
        RW.log[RW.log.length - 1].done = true; await loadRnw(true); return toast(r.worlds.length === 1 ? 'Map file imported.' : r.worlds.length + ' map files imported.');
      }
      RW.job = r.job; render(); rnwPoll(); return;
    }
    if (act === 'importcode') {
      const code = RWF.code.trim(); if (!code) return toast('Paste a world code first.', true);
      const r = await api('rnw/import', {code}); RWF.code = ''; rnwSay('Remembered the code: ' + r.preset + ', seed ' + r.seed); rnwOk(); await loadRnw(true); return toast('Code remembered.');
    }
    if (act === 'adv') { RWF.adv = !RWF.adv; return render(); }
    if (act === 'advclear') { RWF.set = {}; return render(); }
    if (act === 'folder') { RW.pick = true; return render(); }
    if (act === 'browse') {
      const what = ['generator', 'file'].includes(rb.dataset.what) ? rb.dataset.what : 'map', key = what === 'generator' ? 'gpath' : 'path';
      rnwSay(what === 'file' ? 'Opening the file window.' : 'Opening the folder window. It can be behind this window: look for it in the taskbar…'); RW.busy = true; render();
      let r;
      try { r = await api('rnw/pick', {what, start: RWF[key] || (what === 'generator' && RW.generator ? RW.generator.folder : '')}); } finally { RW.busy = false; }
      if (r.error) { rnwOk(); rnwSay(r.error, true); return render(); }
      if (r.cancelled || !r.path) { rnwOk('cancelled, nothing changed'); return render(); }
      rnwOk('you chose ' + r.path); RWF[key] = r.path;
      if (what === 'generator') { RWF.gpath = r.path; return rnwCheck(r.path); }   // pointing to the folder is the question: answer at once
      return render();
    }
    if (act === 'openmap') return rnwOpenMap(rb.dataset.key);
    if (act === 'layer') { if (RWM) { RWM.layer = rb.dataset.l; rnwPaintMap(); render(); } return; }
    if (act === 'fromcode') { RWF.code = rb.dataset.code; RW.step = 'make'; return render(); }
    if (act === 'keep') { RW.pick = false; return render(); }
    if (act === 'check') {   // the folder shown in the box (typed, or the one already in use): a remembered folder is not typed, so RWF.gpath may be empty
      const box = document.querySelector('[data-rnwf=gpath]');
      return rnwCheck(((box && box.value) || RWF.gpath || (RW.generator ? RW.generator.folder : '') || '').trim());
    }
    if (act === 'new') {
      const settings = {}; for (const [k, v] of Object.entries(RWF.set || {})) if (String(v).trim() !== '') settings[k] = String(v).trim();
      const r = await api('rnw/new', {preset: RWF.preset, seed: RWF.seed.trim(), code: RWF.code.trim(), settings});
      RW.job = r.job; render(); rnwPoll(); return toast('Making the world. This takes some minutes; you can keep using the app.');
    }
    if (act === 'cancel') { const r = await api('rnw/cancel', {}); RW.job = r.job; return render(); }
    if (act === 'use' || act === 'useoff') {
      const r = await api('rnw/use', {playset: S.active, folder: rb.dataset.f, on: act === 'use'});
      Object.assign(cur(), r.playset); render(); analyse(); loadRnw(true);
      return toast(r.did.join(' ') || 'Nothing to change.');
    }
    if (act === 'add') { const r = await api('rnw/add', {id: rb.dataset.id}); RW.job = r.job; render(); rnwPoll(); return toast('Adding the world to the game…'); }
    if (act === 'remove') {
      if (!confirm(`Remove "${rb.dataset.f}" from the game?\n\nIts mod is taken out of your mod folder. Random New World keeps its code and pictures, so you can add it again. A save made with it will not load without it.`)) return;
      block(true, 'Removing', 'Random New World is taking the world out…');
      try { await api('rnw/remove', {id: rb.dataset.id}); } finally { block(false); }
      try { await load(); } catch (e) { /* the list reloads below */ }
      return loadRnw();
    }
    if (act === 'copy') {
      try { await navigator.clipboard.writeText(rb.dataset.code); return toast('World code copied'); } catch (e) { return toast('Select the code in Settings and copy it by hand: ' + rb.dataset.code); }
    }
  }
  const cb = t.closest('[data-crash]'), co = t.closest('[data-crashoff]');
  if (cb && cb.dataset.crash === 'go') return runCrash();
  if (cb && cb.dataset.crash === 'offlikely' && CR) {
    const ids = CR.suspects.filter(s => s.level !== 'low').map(s => s.id);
    await patch(q => ({disabled: [...new Set([...q.disabled, ...ids])]}));
    return toast(`Disabled ${ids.length} mod${ids.length === 1 ? '' : 's'}. Press Play to test.`);
  }
  if (co) {
    const id = co.dataset.crashoff, was = !!co.dataset.on;
    await patch(q => ({disabled: was ? q.disabled.filter(x => x !== id) : [...q.disabled, id]}));
    return toast(was ? 'Enabled again' : 'Disabled. Press Play to test.');
  }
  const win = t.closest('[data-win]'), unwin = t.closest('[data-unwin]');
  if (win) {
    const [w, l] = JSON.parse(win.dataset.win);
    Object.assign(p, await api(`playsets/${p.id}/winner`, {pairs: [[w, l]]})); render(); analyse();
    return toast(`${nameOf(w)} now loads after ${nameOf(l)}, so it wins`);
  }
  if (unwin) {
    Object.assign(p, await api(`playsets/${p.id}/winner`, {pairs: [JSON.parse(unwin.dataset.unwin)], forget: true})); return render();
  }
  if (ds.dl1) { await api('downloads', {ids: [ds.dl1], method: 'steam'}); toast('Opening the Workshop page in Steam…'); }
  if (ds.filesof) {
    const r = await api(`tree/${S.active}/${encodeURIComponent(ds.filesof)}`);
    $('d-files').innerHTML = '<div class="mut">' + r.total + ' files' + (r.truncated ? ' (first ' + r.files.length + ')' : '') + '</div><div id="d-ft"></div>';
    mountTree($('d-ft'), r.files.map(f => ({path: f.path, tag: f.overridden_by ? `<span class="b warn">overridden by ${esc(nameOf(f.overridden_by))}</span>` : f.overrides.length ? `<span class="b ok">wins over ${f.overrides.length}</span>` : ''})));
  }
  if (ds.dl === 'rescan') { await load(await api('rescan', {})); lastMissing = lastMissing.filter(m => !S.mods.some(x => String(x.remote_id) === m.workshop_id)); render(); }
  if (ds.dl === 'steam') { steamQ = {list: lastMissing.slice(), i: 0}; await steamOpen(); }
  if (ds.dl === 'steam-next' && steamQ) { steamQ.i = Math.min(steamQ.i + 1, steamQ.list.length - 1); await steamOpen(); }
  if (ds.dl === 'steam-again' && steamQ) await steamOpen();
  if (ds.dlretry) { await api('downloads/retry', {id: ds.dlretry}); }
  if (ds.dl === 'steam-stop') { steamQ = null; const el = $('dlstat'); if (el) el.innerHTML = ''; }
  if (ds.dl === 'steamcmd') { steamQ = null; pollDownload((await api('downloads', {ids: lastMissing.map(m => m.workshop_id), method: 'steamcmd'})).job.id); }
  if (ds.fix === 'enable') { Object.assign(p, await api(`playsets/${p.id}/enable`, {id: ds.id})); render(); analyse(); }
  if (ds.fix === 'disable') await patch(q => ({disabled: [...new Set([...q.disabled, ds.id])]}));
  if (ds.ghupd) return ghUpdateMod(ds.ghupd);
  if (ds.ghopen) {   // only a github.com page of a repository: the address was built by the app from the checked owner and repository names
    if (/^https:\/\/github\.com\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+(\/[A-Za-z0-9._%+\/-]*)?$/.test(ds.ghopen)) window.open(ds.ghopen, '_blank', 'noopener,noreferrer');
    return;
  }
  if (ds.ghskip) {
    await api('github/skip', {id: ds.ghskip, commit: ds.ghcommit});
    if (U) U = U.map(x => x.id === ds.ghskip ? {...x, status: 'skipped'} : x);
    await load(); return toast(`Skipped ${String(ds.ghcommit).slice(0, 7)} of ${nameOf(ds.ghskip)}. A newer version will be offered when there is one; "Stop skipping" is in its details.`);
  }
  if (ds.ghunskip) {
    await api('github/unskip', {id: ds.ghunskip});
    if (U) U = U.map(x => x.id === ds.ghunskip && x.status === 'skipped' ? {...x, status: 'update'} : x);
    await load(); return toast('This version is offered again.');
  }
  if (ds.ghundo) return ghUndoMod(ds.ghundo);
  if (ds.ghforget && confirm(`Stop following GitHub for "${nameOf(ds.ghforget)}"? Its files stay where they are; it becomes an ordinary local mod.`)) {
    await api('github/forget', {id: ds.ghforget}); await load(); return toast('No longer followed on GitHub.');
  }
  if (ds.ghswap) {
    const to = ds.ghswap, from = ds.ghfrom;
    Object.assign(p, await api(`playsets/${p.id}/swap-mod`, {from, to})); sel = to; render(); analyse();
    return toast(`The GitHub copy of ${nameOf(to)} now takes the place of ${(M(from) || {}).source === 'workshop' ? 'the Steam copy' : 'the other copy'} in "${p.name}", at the same position. Nothing was removed from Steam; Undo puts it back.`);
  }
  if (ds.fix === 'autosort') { Object.assign(p, await api(`playsets/${p.id}/autosort`, {})); render(); analyse(); }
  if (ds.uninstall && confirm(`Uninstall "${nameOf(ds.uninstall)}"? Its files are moved to the backups folder, not deleted.`)) {
    const r = await api(`mods/${encodeURIComponent(ds.uninstall)}/uninstall`, {});
    sel = null; await load(); toast('Moved to ' + r.backup);
  }
}));
document.addEventListener('change', guard(async e => {
  const t = e.target, p = cur(); if (!p) return;
  if (t.dataset.tog) { const id = t.dataset.tog; if (t.checked) await addWithDeps(id); else await patch(q => ({disabled: [...q.disabled, id]})); }
}));
const view = $('view');
// Drag to reorder: a line shows the gap the mod will drop into, a chip names the new position, the list scrolls when the
// pointer nears its edge, and the list is reordered on the spot (the server's answer follows) instead of after a wait.
let dropSlot = null, dragScroll = 0, dragRaf = 0;
const dragRows = () => [...view.querySelectorAll('.row[data-i]')];
function clearDrop() {
  view.querySelectorAll('.dropb, .dropa').forEach(r => r.classList.remove('dropb', 'dropa'));
  const c = $('dropchip'); if (c) c.remove();
  dropSlot = null; dragScroll = 0;
}
function slotAt(y) {   // 0..n: the gap before row k; counted from the middles of the rows, so it works anywhere over the list
  const rows = dragRows(); let s = 0;
  for (const r of rows) { const b = r.getBoundingClientRect(); if (y > b.top + b.height / 2) s++; else break; }
  return s;
}
function showDrop(slot) {
  const rows = dragRows(), n = rows.length;
  const to = slot > drag ? slot - 1 : slot;   // where the mod ends up once it has left its old place
  if (slot === dropSlot) return;
  view.querySelectorAll('.dropb, .dropa').forEach(r => r.classList.remove('dropb', 'dropa'));
  dropSlot = slot;
  if (to === drag) return;   // dropping it where it already is
  if (slot < n) rows[slot].classList.add('dropb'); else if (n) rows[n - 1].classList.add('dropa');
  let c = $('dropchip'); if (!c) { c = document.createElement('div'); c.id = 'dropchip'; document.body.appendChild(c); }
  c.textContent = `Position ${to + 1} of ${n}`;
}
function dragLoop() {   // scroll the list while the pointer is held near its top or bottom edge
  dragRaf = 0; if (drag === null || !dragScroll) return;
  view.scrollTop += dragScroll;
  dragRaf = requestAnimationFrame(dragLoop);
}
view.addEventListener('dragstart', e => {
  const r = e.target.closest('[data-i]'); if (!r) return;
  drag = +r.dataset.i; dropSlot = null;
  if (e.dataTransfer) { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(drag)); e.dataTransfer.setDragImage(r, 10, 10); }
  setTimeout(() => r.classList.add('drag'), 0);   // after the browser has taken its drag picture, so the picture is not faded
});
view.addEventListener('dragover', e => {
  if (drag === null) return;
  e.preventDefault(); if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
  showDrop(slotAt(e.clientY));
  const b = view.getBoundingClientRect(), edge = 60;
  dragScroll = e.clientY < b.top + edge ? -Math.ceil((b.top + edge - e.clientY) / 4) : e.clientY > b.bottom - edge ? Math.ceil((e.clientY - (b.bottom - edge)) / 4) : 0;
  if (dragScroll && !dragRaf) dragRaf = requestAnimationFrame(dragLoop);
  const c = $('dropchip'); if (c) { c.style.left = Math.min(e.clientX + 16, innerWidth - 150) + 'px'; c.style.top = (e.clientY + 18) + 'px'; }
});
view.addEventListener('drop', guard(async e => {
  const p = cur(); if (!p || drag === null) return;
  e.preventDefault();
  const from = drag, slot = dropSlot === null ? slotAt(e.clientY) : dropSlot, to = slot > from ? slot - 1 : slot;
  drag = null; clearDrop(); pressed = false;
  if (to === from) { render(); return; }
  const m = [...p.mods], [x] = m.splice(from, 1); m.splice(to, 0, x);
  p.mods = m; render();   // show the new order at once
  try { await patch({mods: m}); } catch (err) { await load(); throw err; }
}));
view.addEventListener('dragend', () => { drag = null; clearDrop(); render(); });
view.addEventListener('dragleave', e => { if (!view.contains(e.relatedTarget)) clearDrop(); });

$('auto').onchange = guard(() => patch({auto_sort: $('auto').checked}));
// Undo / Redo: the server keeps the playset as it was before each change (its mods, order, switches, notes and settings)
async function stepHistory(dir) {
  const p = cur(); if (!p || p.virtual || !(dir === 'undo' ? p.can_undo : p.can_redo)) return;
  await patchQ;   // after any change still on its way
  Object.assign(cur(), await api(`playsets/${p.id}/${dir}`, {}));
  render(); analyse();
  if (tab === 'compare') loadCompare();
  toast(dir === 'undo' ? 'Undone' : 'Redone');
}
$('undo').onclick = guard(() => stepHistory('undo'));
$('redo').onclick = guard(() => stepHistory('redo'));
document.addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
  const t = e.target, typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  if (typing || ($('dlg') && $('dlg').open)) return;   // text boxes keep their own undo
  const k = e.key.toLowerCase();
  if (k === 'z' && !e.shiftKey) { e.preventDefault(); $('undo').click(); }
  else if (k === 'y' || (k === 'z' && e.shiftKey)) { e.preventDefault(); $('redo').click(); }
});
// Sort now: dependencies first, then who overwrites whom (the server reads the mods' files for it). A report says what
// was decided and why, and which mods overwrite each other with nothing to decide the winner.
$('sortnow').onclick = guard(async () => {
  const p = cur(); if (!p || p.virtual) return;
  block(true, 'Sorting', 'Checking which mods overwrite each other…');
  let r;
  try { r = await api(`playsets/${p.id}/smartsort`, {}); } finally { block(false); }
  Object.assign(cur(), r.playset); render(); analyse();
  sortReport(r.report);
});
function sortReport(rep) {
  const nm = (id, n) => esc(n || nameOf(id));
  if (rep.no_conflicts) { toast(rep.moved ? `Sorted by dependencies (${rep.moved} moved)` : 'Already in a good order'); return; }
  if (!rep.rules.length && !rep.tie_count) { toast(rep.moved ? `Sorted: ${rep.moved} moved` : 'Already in a good order: no mods overwrite each other'); return; }
  const d = $('dlg'); d.className = 'mid';
  d.innerHTML = `<h2 style="margin-top:0">Sorted</h2>
    <p>${rep.moved ? `<b>${rep.moved}</b> mod${rep.moved === 1 ? '' : 's'} moved.` : 'Nothing had to move.'} Dependencies come first; after that, mods that overwrite each other are ordered by the rules below. These are rules of thumb (the game cannot say which mod should win), so check the Conflicts tab for anything you care about.</p>
    ${rep.rules.length ? `<h3>What decided the order (${rep.rules.length})</h3><ul class="srt">${rep.rules.slice(0, 40).map(x => `<li>${nm(x.first, x.first_name)} <span class="mut">before</span> ${nm(x.second, x.second_name)}<div class="mut">${esc(x.why)}${x.clashes > 1 && x.clashes < 1000 ? ` (${x.clashes} clashes)` : ''}</div></li>`).join('')}</ul>${rep.rules.length > 40 ? `<p class="mut">…and ${rep.rules.length - 40} more.</p>` : ''}` : ''}
    ${rep.tie_count ? `<h3>Overwrite each other, nothing decides (${rep.tie_count})</h3><p class="mut">Your order is kept for these. Whichever is lower in the list wins.</p><ul class="srt">${rep.ties.map(x => `<li>${nm(x.a, x.a_name)} <span class="mut">and</span> ${nm(x.b, x.b_name)}<div class="mut">${x.clashes} clash${x.clashes === 1 ? '' : 'es'}</div></li>`).join('')}</ul>${rep.tie_count > rep.ties.length ? `<p class="mut">…and ${rep.tie_count - rep.ties.length} more pairs.</p>` : ''}` : ''}
    ${rep.dropped ? `<p class="mut">${rep.dropped} rule${rep.dropped === 1 ? ' was' : 's were'} skipped because it would break a dependency or a stronger rule.</p>` : ''}
    <div class="dlg-btns"><button id="srt-conf">Open Conflicts</button><span><button id="srt-ok" class="pri">Done</button></span></div>`;
  $('srt-ok').onclick = () => d.close();
  $('srt-conf').onclick = () => { d.close(); const b = document.querySelector('[data-tab=conflicts]'); if (b) b.click(); };
  d.showModal();
}
$('rescan').onclick = guard(async () => {
  tools(false); block(true, 'Refreshing', 'Reading this game\'s mod folders again…');
  try { await load(await api('rescan', {})); } finally { block(false); }
});
// Rescan: start-up's work again for every game, while the app keeps running (folders found again on every drive, every
// mod read again, steamcmd looked for, every playset's conflicts worked out again)
$('fullscan').onclick = guard(async () => {
  const b = $('fullscan'); if (b.disabled) return;
  b.disabled = true; b.textContent = 'Rescanning…'; tools(false);
  block(true, 'Rescanning every game', 'Looking for folders and reading every mod. This takes about as long as starting the app.', 0);
  let alive = true;
  (async () => {   // the server says how far it is; the bar follows it
    while (alive) {
      try { const p = await (await fetch('/api/rescan-progress')).json(); if (alive && p.of) block(true, 'Rescanning every game', p.text || '', 100 * p.step / p.of); } catch (e) { /* keep waiting */ }
      await new Promise(r => setTimeout(r, 600));
    }
  })();
  try {
    const r = await app('full-rescan', {});
    alive = false; block(true, 'Rescanning every game', 'Reading the result…', 100);
    await load();
    const lines = r.games.map(g => {
      const bits = [g.added && `${g.added} new`, g.updated && `${g.updated} updated`, g.removed && `${g.removed} removed`].filter(Boolean);
      return `${g.game}: ${g.mods} mods${bits.length ? ' (' + bits.join(', ') + ')' : ''}${g.notes.length ? '; ' + g.notes.join('; ') : ''}`;
    });
    toast(`Rescan done in ${r.seconds} s. ` + lines.join(' · '));
  } finally { alive = false; block(false); b.disabled = false; b.textContent = 'Rescan'; }
});
// Tools > Check for updates: the same check as Settings, but one click away; installs the newest release after a yes
$('updbtn').onclick = guard(async () => {
  const b = $('updbtn'); if (b.disabled) return;
  b.disabled = true; tools(false); toast('Checking for a newer version…');
  try {
    const u = await app('update-check', {force: true});
    GI.update = u; banner();
    if (u.status !== 'update') return toast(u.message || 'You are up to date.');
    if (!GI.can_self_update) return toast(`Version ${u.latest} is out. This copy runs from source files, so it cannot replace itself: see Settings > App & updates.`);
    await selfUpdate(undefined, true, u.build ? 'nightly' : 'stable');
  } finally { b.disabled = false; }
});
// Where a playset's saves are: the game's normal folder, a new empty folder the app keeps, or a folder the user chooses.
// Used by the New playset window and Playset settings. `p` is the playset (or null for a new one).
function savesChoice(p) {
  const sd = esc(S.game.saves_dir || 'save games');
  const keep = !!S.game.saves_prompt;   // this game always keeps a save folder for every playset; Play only switches the link
  const mode = !p ? 'own' : !p.separate_saves && !keep ? 'shared' : p.saves_folder ? 'folder' : 'own';
  const opt = (v, title, hint) => `<label class="srow"><span class="rt"><b>${title}</b><span class="hint">${hint}</span></span><input type="radio" name="sv-mode" value="${v}" ${mode === v ? 'checked' : ''}></label>`;
  return `<div class="card" id="sv-card"><h3>Saves</h3>
    ${opt('own', p ? 'Its own saves' : 'Start with no saves', 'A save folder of its own, kept by this app (empty at first). The game shows only the saves made with this playset.')}
    ${opt('folder', 'Its own saves, in a folder I choose', 'The same, but the saves are kept in a folder you pick, for example on another drive. A folder that already holds saves brings them with it.')}
    <div id="sv-pick" class="acts" style="margin:4px 0 8px;${mode === 'folder' ? '' : 'display:none'}"><input id="sv-path" style="flex:1;min-width:0" placeholder="Folder path, for example D:\\Saves\\My campaign" value="${esc(p && p.saves_folder || '')}"><button id="sv-browse">Browse…</button></div>
    ${keep ? '' : opt('shared', 'Use my existing saves', `The game's normal "${sd}" folder, like playing without this app.`)}
    ${keep && p ? `<label class="srow"><span class="rt"><b>Ask where the saves come from when I press Play</b><span class="hint">A short menu: play with this playset's own saves, or copy saves in from another playset first.</span></span><input type="checkbox" id="sv-ask" ${p.ask_saves === false ? '' : 'checked'}></label>
    <div class="acts" style="margin:4px 0 8px"><button id="sv-import" title="Copy saves from another playset, the game's own saves or a folder into this playset's save folder">Import saves now…</button></div>` : ''}
    <p class="mut" style="font-size:12px">Nothing is ever deleted: while a playset with its own saves plays, your "${sd}" folder waits next to it as "${sd} (shared)" and comes back when a playset that uses it plays. Applies when the game is started from this app.</p></div>`;
}
function wireSavesChoice() {
  if ($('sv-import')) $('sv-import').onclick = guard(async () => { const p = cur(); if (!p) return; $('dlg').close(); await savesMenu(p, false); load(); });
  const sync = () => { $('sv-pick').style.display = savesMode() === 'folder' ? '' : 'none'; };
  document.querySelectorAll('[name=sv-mode]').forEach(r => r.onchange = sync);
  $('sv-browse').onclick = guard(async () => {
    $('sv-browse').disabled = true;
    try {
      const r = await api('pick-saves-folder', {start: $('sv-path').value.trim()});
      if (r.error) toast(r.error, true);
      else if (r.path) $('sv-path').value = r.path;
    } finally { $('sv-browse').disabled = false; }
  });
}
function savesMode() { const r = document.querySelector('[name=sv-mode]:checked'); return r ? r.value : 'own'; }
function savesFields() {   // -> {separate_saves, saves_folder} from the choice; throws when a folder is wanted but not given
  const m = savesMode(), path = $('sv-path').value.trim();
  if (m === 'folder' && !path) { $('sv-path').focus(); throw new Error('Choose the folder for this playset\'s saves (Browse…), or pick another option.'); }
  return {separate_saves: m !== 'shared', saves_folder: m === 'folder' ? path : '', ...($('sv-ask') ? {ask_saves: $('sv-ask').checked} : {})};
}

// Where this playset's saves come from. Victoria 3 shows it on Play; Playset settings has "Import saves now…".
// The playset always keeps its own save folder: "own" just plays; "import" first copies saves in (never moves them).
// Resolves true to carry on (start the game), false when cancelled.
async function savesMenu(p, launching) {
  const sources = (await api(`playsets/${p.id}/saves-sources`, {})).sources;
  const d = $('dlg'); if (d.open) d.close();
  d.className = 'mid';
  const opts = [...sources.map((s, i) => `<option value="${i}">${esc(s.kind === 'game' ? s.name : 'Playset: ' + s.name)} (${s.count} save${s.count === 1 ? '' : 's'})</option>`), '<option value="folder">A folder I choose…</option>'];
  d.innerHTML = `<h2 style="margin-top:0">Saves for "${esc(p.name)}"</h2>
    <p class="mut">This playset keeps a save folder of its own, and the game uses it while this playset plays.</p>
    <label class="srow"><span class="rt"><b>${launching ? 'Play with its own saves' : 'Keep its own saves'}</b><span class="hint">Nothing is copied.</span></span><input type="radio" name="sm-mode" value="own" checked></label>
    <label class="srow"><span class="rt"><b>Bring saves in from somewhere else first</b><span class="hint">They are copied into this playset's folder. The originals stay where they are.</span></span><input type="radio" name="sm-mode" value="import"></label>
    <div id="sm-imp" style="display:none">
      <select id="sm-src" style="width:100%">${opts.join('')}</select>
      <div id="sm-pick" class="acts" style="margin:6px 0;display:none"><input id="sm-path" style="flex:1;min-width:0" placeholder="Folder path, for example D:\Old saves"><button id="sm-browse">Browse…</button></div>
      <div class="acts" style="margin-top:6px"><label style="color:var(--ink);font-size:14px"><input type="checkbox" id="sm-all" checked> All saves</label><span id="sm-info" class="mut"></span></div>
      <div id="sm-list" style="max-height:30vh;overflow:auto;margin:4px 0"></div>
      <p class="mut" style="margin:6px 0 2px">If a save with the same name is already in this playset:</p>
      <label class="srow"><span class="rt">Keep mine, skip the new one</span><input type="radio" name="sm-clash" value="skip" checked></label>
      <label class="srow"><span class="rt">Keep both</span><input type="radio" name="sm-clash" value="both"></label>
      <label class="srow"><span class="rt">Replace mine <span class="hint">(mine is kept in a backup folder, not deleted)</span></span><input type="radio" name="sm-clash" value="replace"></label>
    </div>
    ${launching ? `<label style="display:block;margin-top:10px;color:var(--ink);font-size:14px"><input type="checkbox" id="sm-noask"> Don't ask again for this playset <span class="mut">(Playset settings turns it back on)</span></label>` : ''}
    <div class="dlg-btns"><span></span><span><button id="sm-cancel">Cancel</button> <button id="sm-go" class="pri">${launching ? '▶ Play' : 'Import'}</button></span></div>`;
  d.showModal();
  let files = {count: 0, files: []};
  const mode = () => document.querySelector('[name=sm-mode]:checked').value;
  const source = () => { const v = $('sm-src').value; return v === 'folder' ? {kind: 'folder', path: $('sm-path').value.trim()} : sources[+v]; };
  const draw = () => {
    $('sm-list').innerHTML = files.files.map((f, i) => `<label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:13px;margin:2px 0"><input type="checkbox" data-sm="${i}" ${$('sm-all').checked ? 'checked' : ''}> ${esc(f.path)} <span class="mut">${new Date(f.mtime * 1000).toLocaleDateString()}</span></label>`).join('');
    $('sm-info').textContent = files.count ? `${files.count} save${files.count === 1 ? '' : 's'}${files.count > files.files.length ? `, newest ${files.files.length} listed` : ''}` : 'No saves found there.';
  };
  const look = guard(async () => {
    $('sm-pick').style.display = $('sm-src').value === 'folder' ? '' : 'none';
    if ($('sm-src').value === 'folder' && !$('sm-path').value.trim()) { files = {count: 0, files: []}; return draw(); }
    files = await api(`playsets/${p.id}/saves-files`, {source: source()}); draw();
  });
  const sync = () => { $('sm-imp').style.display = mode() === 'import' ? '' : 'none'; if (mode() === 'import') look(); };
  document.querySelectorAll('[name=sm-mode]').forEach(r => r.onchange = sync);
  $('sm-src').onchange = look;
  $('sm-path').onchange = look;
  $('sm-all').onchange = () => d.querySelectorAll('[data-sm]').forEach(b => b.checked = $('sm-all').checked);
  $('sm-browse').onclick = guard(async () => {
    const r = await api('pick-saves-folder', {start: $('sm-path').value.trim(), title: 'Choose the folder that holds the saves'});
    if (r.path) { $('sm-path').value = r.path; look(); }
  });
  return new Promise(resolve => {
    let over = false;
    const end = v => { if (!over) { over = true; resolve(v); } if (d.open) d.close(); };
    // closing the menu any other way (Esc) cancels; a 'close' still queued from the dialog that was open before is ignored: this one is open
    const onClose = () => { if (d.open) return; d.removeEventListener('close', onClose); end(false); };
    d.addEventListener('close', onClose);
    $('sm-cancel').onclick = () => end(false);
    $('sm-go').onclick = guard(async () => {
      $('sm-go').disabled = true;
      try {
        if (mode() === 'import') {
          if (!files.count) throw new Error('There are no saves to bring in from there.');
          const boxes = [...d.querySelectorAll('[data-sm]')], some = boxes.filter(b => b.checked);
          if (!some.length) throw new Error('Tick at least one save, or choose "Keep its own saves".');
          const everything = some.length === boxes.length;   // every listed save ticked: take all of them, listed or not
          const r = await api(`playsets/${p.id}/import-saves`, {source: source(), files: everything ? null : some.map(b => files.files[+b.dataset.sm].path),
            on_clash: document.querySelector('[name=sm-clash]:checked').value});
          toast(`Copied ${r.copied} save${r.copied === 1 ? '' : 's'} into "${p.name}"` + (r.skipped ? ` (${r.skipped} already there, kept)` : '') + (r.replaced ? `. ${r.replaced} replaced: the old ones are in ${r.backup}` : '') + '.');
        }
        if (launching && $('sm-noask').checked) await patch({ask_saves: false});
        end(true);
      } finally { $('sm-go').disabled = false; }
    });
  });
}

// New playset: a name, and (for games whose saves this app can switch) which saves it starts with.
$('new').onclick = guard(async () => {
  if (!S.game.has_saves) {
    const n = prompt('Playset name'); if (!n) return;
    const r = await api('playsets', {name: n}); await api(`playsets/${r.id}/activate`, {}); return load();
  }
  const d = $('dlg'); d.className = 'menu';
  d.innerHTML = `<h2>New playset</h2>
    <div class="card"><label class="rt"><b>Name</b></label><input id="np-name" maxlength="60" style="width:100%;margin-top:6px" placeholder="Playset name"></div>
    ${savesChoice(null)}
    <div class="dlg-btns"><span></span><span><button id="np-cancel">Cancel</button> <button id="np-go" class="pri">Create</button></span></div>`;
  d.showModal();
  wireSavesChoice();
  $('np-name').focus();
  $('np-cancel').onclick = () => d.close();
  const go = guard(async () => {
    const n = $('np-name').value.trim(); if (!n) { $('np-name').focus(); return; }
    const r = await api('playsets', {name: n, ...savesFields()});
    d.close(); await api(`playsets/${r.id}/activate`, {}); load();
  });
  $('np-go').onclick = go;
  $('np-name').onkeydown = e => { if (e.key === 'Enter') go(); };
});
$('imp').onclick = guard(() => openImport());
function showImportButton() { $('imp').hidden = GI.settings.show_import_button === false; }
// The Import menu: playsets from the game's own launcher, a file, and the two preferences.
async function openImport() {
  const d = $('dlg'); d.className = 'menu';
  d.innerHTML = '<h2>Import playsets</h2><p class="mut">Loading…</p>';
  d.showModal();
  const g = gen; let L;
  try { L = await api('launcher'); } catch (e) { d.close(); throw e; }
  if (g !== gen) return d.close();
  const st = GI.settings, fresh = L.playsets.filter(p => !p.imported);
  const rows = L.playsets.map(p => `<label class="srow"><span class="rt"><b>${esc(p.name)}</b><span class="hint">${p.mods} mod${p.mods === 1 ? '' : 's'}${p.active ? ' · active in the launcher' : ''} · ${p.imported ? 'already here' : 'not imported yet'}</span></span>
      <input type="checkbox" class="sw" data-lp="${esc(p.id)}" ${p.imported ? '' : 'checked'}></label>`).join('');
  d.innerHTML = `<h2>Import playsets</h2>
    <div class="card"><h3>From the ${esc(GNAME())} launcher</h3>
      ${L.error ? `<p class="warn">${esc(L.error)}</p>` : !L.found ? `<p class="desc">${esc(L.message)}</p>` : L.playsets.length ? `<p class="desc">Playsets already in the game's own launcher. Switch off the ones you do not want. The launcher itself is only read, never changed.</p>${rows}` : '<p class="desc">The launcher has no playsets yet.</p>'}
      <div class="acts"><button class="pri" id="lp-go" ${L.playsets.length ? '' : 'disabled'}>Import ${fresh.length ? fresh.length + ' new' : 'selected'}</button><span id="lp-msg" class="mut"></span></div></div>
    <div class="card"><h3>From a file</h3><p class="desc">A playset file someone shared with you (Playset settings → Export), or a text file with one mod per line.</p>
      <div class="acts"><button id="lp-file">Choose a file…</button></div></div>
    <div class="card"><h3>From a list</h3><p class="desc">Paste a mod list: one mod per line, as a Steam Workshop link, a Workshop id or the mod's name. Lines starting with # are skipped; <code>[off]</code> in front adds a mod switched off.</p>
      <input id="lt-name" placeholder="Playset name" maxlength="60" style="width:100%;margin-bottom:6px">
      <textarea id="lt-text" rows="6" style="width:100%" placeholder="https://steamcommunity.com/sharedfiles/filedetails/?id=2217567218&#10;2216670956  Community Flavor Pack&#10;My local mod"></textarea>
      <div class="acts"><button id="lt-go">Import list</button></div></div>
    ${(S.trash || []).length ? `<div class="card"><h3>Recently deleted</h3><p class="desc">The last ${S.trash.length === 1 ? 'playset' : S.trash.length + ' playsets'} you deleted. Restore brings one back as it was.</p>
      ${S.trash.map(t => `<div class="srow"><span class="rt"><b>${esc(t.name)}</b><span class="hint">${t.mods} mod${t.mods === 1 ? '' : 's'} · deleted ${esc(new Date(t.deleted * 1000).toLocaleString())}</span></span><button class="sm" data-restore="${esc(t.id)}">Restore</button></div>`).join('')}</div>` : ''}
    <div class="card"><h3>Preferences</h3>
      <label class="srow"><span class="rt"><b>Import launcher playsets automatically</b><span class="hint">When the game opens, bring in launcher playsets that were never imported before. One you deleted here does not come back by itself.</span></span><input type="checkbox" class="sw" id="im-auto" ${st.auto_import_launcher ? 'checked' : ''}></label>
      <label class="srow"><span class="rt"><b>Show this Import button</b><span class="hint">Hide it if you do not need it. You can bring it back under Settings → Playing.</span></span><input type="checkbox" class="sw" id="im-show" ${st.show_import_button ? 'checked' : ''}></label></div>
    <div class="dlg-btns"><span></span><button id="lp-close">Close</button></div>`;
  $('lp-close').onclick = () => d.close();
  $('lp-file').onclick = () => { d.close(); $('impf').click(); };
  $('lt-go').onclick = guard(async () => {
    const text = $('lt-text').value;
    if (!text.trim()) { $('lt-text').focus(); return; }
    d.close(); await importDone(await api('import', {text, name: $('lt-name').value.trim() || 'Imported'}));
  });
  d.querySelectorAll('[data-restore]').forEach(b => { b.onclick = guard(async () => {
    const r = await api(`playsets/${b.dataset.restore}/restore`, {});
    d.close(); await api(`playsets/${r.id}/activate`, {}); tab = 'order'; await load();
    toast('Playset restored');
  }); });
  $('im-auto').onchange = guard(async () => { GI.settings = await app('settings', {auto_import_launcher: $('im-auto').checked}); });
  $('im-show').onchange = guard(async () => { GI.settings = await app('settings', {show_import_button: $('im-show').checked}); showImportButton(); });
  $('lp-go').onclick = guard(async () => {
    const ids = [...d.querySelectorAll('[data-lp]')].filter(c => c.checked).map(c => c.dataset.lp);
    if (!ids.length) { $('lp-msg').textContent = 'Nothing is switched on.'; return; }
    $('lp-go').disabled = true;
    try {
      const r = await api('launcher/import', {ids});
      await load();
      d.close();
      const n = r.imported.length, miss = r.imported.reduce((a, i) => a + i.missing, 0);
      toast(n ? `Imported ${n} playset${n === 1 ? '' : 's'}${miss ? ` (${miss} mod${miss === 1 ? '' : 's'} not installed yet)` : ''}${r.lost.length ? `; ${r.lost.length} could not be matched` : ''}.` : 'Everything selected is already here.');
    } finally { $('lp-go').disabled = false; }
  });
}
$('impf').onchange = guard(async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  if (f.size > 1024 * 1024) throw new Error('That file is too large to be a playset.');
  const t = await f.text();
  let doc;   // a playset file (Export) is JSON; anything else is read as a text list, one mod per line
  try { doc = JSON.parse(t); } catch (err) { doc = null; }
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) doc = {text: t, name: f.name.replace(/\.[^.]*$/, '').replace(/[._]+/g, ' ').trim() || 'Imported'};
  await importDone(await api('import', doc));
});
async function importDone(r) {
  await api(`playsets/${r.id}/activate`, {}); await load();
  toast(r.missing.length ? `Imported. Not installed (skipped): ${r.missing.join(', ')}` : 'Imported.', r.missing.length > 0);
}
$('installbtn').onclick = () => $('installf').click();
$('installf').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) install(f); };
const install = guard(async f => {
  toast(`Installing ${f.name}…`);
  const r = await fetch(`/api/${G}/install`, {method: 'POST', headers: {'X-Filename': f.name}, body: f});
  const j = await r.json(); if (!r.ok) throw new Error(j.error);
  if (j.rnworld) {   // a Random New World map file, not a mod
    toast(`Remembered the map in ${f.name}: ${j.worlds[0].preset}, seed ${j.worlds[0].seed}. Open the Random New World tab (Import my maps) to see it.`);
    if (RW && tab === 'rnw' && RW.step !== 'menu') loadRnw(true);
    return;
  }
  await load();
  toast('Installed: ' + j.installed.map(i => i.name + (i.upgraded ? ' (upgraded, old version backed up)' : '')).join(', '));
});
window.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); $('drop').className = 'on'; } });
window.addEventListener('dragleave', e => { if (!e.relatedTarget) $('drop').className = ''; });
window.addEventListener('drop', e => {
  $('drop').className = '';
  const it = e.dataTransfer && e.dataTransfer.items && e.dataTransfer.items[0], ent = it && it.webkitGetAsEntry && it.webkitGetAsEntry();
  if (ent && ent.isDirectory) {   // a web page is never told where a dropped folder is on the disk
    e.preventDefault(); return toast('A browser cannot tell the app where a folder is. In Explorer, Shift + right-click the map folder, choose “Copy as path”, and paste it into the box on the Random New World tab (Import my maps).', true);
  }
  const f = e.dataTransfer && e.dataTransfer.files[0];
  if (f) { e.preventDefault(); install(f); }
});
window.addEventListener('focus', () => { if (S) api('rescan', {light: true}).then(s => {   // only redraw when a mod was added, changed or removed
  if (s.scan_gen === S.scan_gen) return;
  S = s; render(); analyse(); }).catch(() => {}); });
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'n') { e.preventDefault(); $('new').click(); }
});

$('cfg').onclick = () => {
  const p = cur(), d = $('dlg'); if (!p) return;
  d.className = 'mid';
  d.innerHTML = `<h2 style="margin-top:0">Playset settings</h2>
    <label>Name</label><input type="text" id="c-name" maxlength="60" value="${esc(p.name)}">
    <label>Notes</label><textarea id="c-notes" maxlength="2000">${esc(p.notes)}</textarea>
    <label>Extra launch arguments (one per line, e.g. -debug_mode)</label><textarea id="c-args">${esc(p.launch_args.join('\n'))}</textarea>
    ${S.game.has_saves ? savesChoice(p) + `<div class="mut" style="font-size:12px"><button id="c-home" ${S.game.saves_prompt ? 'hidden' : ''} title="This playset keeps the game's existing saves; every other playset of this game gets a save folder of its own">Keep the game's saves with this playset only</button></div>` : ''}
    <div class="dlg-btns"><span><button id="c-dup">Duplicate</button> <button id="c-exp" title="A playset file another copy of this app can import">Export</button> <button id="c-txt" title="The mod list as plain text: one mod per line, readable by people and by Import">Export as text</button> <button id="c-lnk" title="A desktop icon that starts the game with this playset straight away, without opening this app" ${S.game.custom ? 'hidden' : ''}>Desktop shortcut</button> <button id="c-pre" title="Keep this Workshop mod list as a reusable preset">Save as preset</button> <button id="c-del" class="danger">Delete</button></span>
    <span><button id="c-cancel">Cancel</button> <button id="c-save" class="pri">Save</button></span></div>`;
  d.showModal();
  if (S.game.has_saves) wireSavesChoice();
  $('c-cancel').onclick = () => d.close();
  if ($('c-home')) $('c-home').onclick = guard(async () => {
    if (!confirm(`"${p.name}" will play with the game's existing saves. Every other playset gets a save folder of its own (empty until you save there). Nothing is moved or deleted.`)) return;
    await api(`playsets/${p.id}/saves-home`, {}); d.close(); load();
  });
  $('c-save').onclick = guard(async () => {
    await patch({name: $('c-name').value, notes: $('c-notes').value, ...(S.game.has_saves ? savesFields() : {}),
      launch_args: $('c-args').value.split('\n').map(s => s.trim()).filter(Boolean)});
    d.close();
  });
  $('c-dup').onclick = guard(async () => {
    const n = prompt('Name for the copy', p.name + ' copy'); if (!n) return;
    const r = await api(`playsets/${p.id}/duplicate`, {name: n}); await api(`playsets/${r.id}/activate`, {}); d.close(); load();
  });
  $('c-lnk').onclick = guard(async () => {
    const r = await api(`playsets/${p.id}/shortcut`, {});
    if (r.made) toast(`Made "${r.path.split(/[\\/]/).pop()}" on your desktop: it starts ${GNAME()} with this playset.`);
    else prompt('Shortcuts are made on Windows. On this system, this command starts the game with this playset:', r.command);
  });
  $('c-exp').onclick = guard(async () => {
    const x = await api(`playsets/${p.id}/share`), a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(x, null, 2)], {type: 'application/json'}));
    a.download = x.name.replace(/[^\w.-]+/g, '_') + `.${G}playset.json`; a.click();
  });
  $('c-txt').onclick = guard(async () => {
    const x = await api(`playsets/${p.id}/share-text`), a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([x.text], {type: 'text/plain'}));
    a.download = x.name.replace(/[^\w.-]+/g, '_') + '.txt'; a.click();
  });
  $('c-pre').onclick = guard(async () => {
    const n = prompt('Preset name', p.name); if (!n) return;
    const id = n.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60) || 'preset';
    await api(`playsets/${p.id}/save-preset`, {id, name: n}); P = null; toast('Saved. Find it in the Presets tab.');
  });
  $('c-del').onclick = guard(async () => {
    if (!confirm(`Delete playset "${p.name}"? Mods are not touched.`)) return;
    await api(`playsets/${p.id}/delete`, {}); d.close(); load();
  });
};

// ---- playset groups (docs/28): the app's own file; nothing here reaches a game, the launcher or a shared playset ----
// Icons: small generic drawings on a 24 x 24 grid (stroke only, so they take the colour of the text or of the group).
const ICONS = {
  folder: '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18z"/>',
  star: '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 17l-5.2 2.7 1-5.9L3.5 9.7l5.9-.8z"/>',
  calendar: '<path d="M4 6.5h16V20H4z M4 10.5h16 M8 3.5v5 M16 3.5v5"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17 M12 3.5c3 3 3 14 0 17 M12 3.5c-3 3-3 14 0 17"/>',
  wand: '<path d="M5 19L15 9 M14 6.5l3.5 3.5 M18.5 3v3 M17 4.5h3 M6 6v2.5 M4.75 7.25h2.5 M19 14v2.5 M17.75 15.25h2.5"/>',
  flask: '<path d="M9.5 3.5h5 M10.5 3.5v6L5 19a1.2 1.2 0 0 0 1 1.8h12a1.2 1.2 0 0 0 1-1.8l-5.5-9.5v-6 M7.5 15h9"/>',
  sword: '<path d="M19.5 4.5l-9 9 M15 4.5h4.5V9 M8.5 11.5l4 4 M5.5 18.5l-2 2 M7 14l3 3"/>',
  shield: '<path d="M12 3.5l7 2.5v5.5c0 4.2-2.8 7.2-7 9-4.2-1.8-7-4.8-7-9V6z"/>',
  crown: '<path d="M4 19h16 M4.5 17l-1-9 5 4 3.5-6 3.5 6 5-4-1 9z"/>',
  castle: '<path d="M4 20V8h3v2h2V8h2v2h2V8h2v2h2V8h3v12z M10 20v-4.5a2 2 0 0 1 4 0V20"/>',
  book: '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H12v16H5.5A1.5 1.5 0 0 1 4 18.5z M12 4h6.5A1.5 1.5 0 0 1 20 5.5v13a1.5 1.5 0 0 1-1.5 1.5H12"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M10.4 3.5h3.2l.5 2.4 1.7.7 2.1-1.3 2.2 2.2-1.3 2.1.7 1.7 2.4.5v3.2l-2.4.5-.7 1.7 1.3 2.1-2.2 2.2-2.1-1.3-1.7.7-.5 2.4h-3.2l-.5-2.4-1.7-.7-2.1 1.3-2.2-2.2 1.3-2.1-.7-1.7-2.4-.5v-3.2l2.4-.5.7-1.7-1.3-2.1 2.2-2.2 2.1 1.3 1.7-.7z"/>',
  tank: '<rect x="3" y="14.5" width="18" height="5" rx="2.5"/><path d="M7 14.5V11h8v3.5 M15 12.6h6 M7.5 17h.01 M12 17h.01 M16.5 17h.01"/>',
  plane: '<path d="M12 3l2 7 7 3.5v2l-7-1.5-.5 4 2.5 1.8V21l-4-1-4 1v-1.2l2.5-1.8-.5-4-7 1.5v-2L10 10z"/>',
  ship: '<path d="M3 15l2 4h14l2-4z M12 4v11 M12 5l6 7h-6 M12 7l-5 5h5"/>',
  flag: '<path d="M5 21V4 M5 4.5h12l-2.5 4 2.5 4H5"/>',
  leaf: '<path d="M5 19C5 10 10 5 20 4c0 10-5 15-14 15z M5 19l8-8"/>',
  flame: '<path d="M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .3 1.5 1 2 2 2 0-3-1-5 1-8z"/>',
  skull: '<path d="M12 3.5a7 7 0 0 0-7 7c0 2.5 1.2 4 3 5V19h2v-2h4v2h2v-3.5c1.8-1 3-2.5 3-5a7 7 0 0 0-7-7z"/><circle cx="9" cy="11" r="1.3"/><circle cx="15" cy="11" r="1.3"/>',
  heart: '<path d="M12 20s-7.5-4.5-7.5-10A4.2 4.2 0 0 1 12 7.5 4.2 4.2 0 0 1 19.5 10C19.5 15.5 12 20 12 20z"/>',
  bolt: '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
  bookmark: '<path d="M6.5 3.5h11V21L12 17l-5.5 4z"/>',
  puzzle: '<path d="M10 4a2 2 0 0 1 4 0v1.5h4.5V10H20a2 2 0 0 1 0 4h-1.5v5.5H14V18a2 2 0 0 0-4 0v1.5H5.5V14H7a2 2 0 0 0 0-4H5.5V5.5H10z"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
  home: '<path d="M3.5 11.5L12 4l8.5 7.5 M6 10v10h12V10 M10 20v-5h4v5"/>',
  coin: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v10 M9.5 9.5h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4.5"/>',
  anchor: '<circle cx="12" cy="4.8" r="1.8"/><path d="M12 6.6V21 M7.5 10.5h9 M4.5 14c.5 4 3.5 7 7.5 7s7-3 7.5-7 M3.5 14h2 M18.5 14h2"/>',
};
// the main tabs' icons (same style; Crash help (beta) has none)
const TAB_ICONS = {
  order: '<path d="M9 6.5h11 M9 12h11 M9 17.5h11 M4.5 6.5h.01 M4.5 12h.01 M4.5 17.5h.01"/>',
  library: '<path d="M3 5h4.5v14H3z M9.5 5H14v14H9.5z M15.8 6.2l3.9-1 2.1 13.4-3.9 1z"/>',
  problems: '<path d="M12 3.8l9 15.7H3z M12 10v4.5 M12 17.2h.01"/>',
  conflicts: '<path d="M4 7h12 M13 4l3 3-3 3 M20 17H8 M11 14l-3 3 3 3"/>',
  files: '<path d="M6 3.5h8l4.5 4.5v12.5H6z M14 3.5V8h4.5 M9 13h6 M9 16.5h6"/>',
  compare: '<path d="M3.5 5h7v14h-7z M13.5 5h7v14h-7z M6 9h2.5 M16 9h2.5 M6 12.5h2.5 M16 12.5h2.5"/>',
  presets: '<path d="M4 7h9.5 M16.5 7H20 M15 4.5v5 M4 17h2.5 M9.5 17H20 M8 14.5v5"/>',
};
const ico = (name, cls = '') => `<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || TAB_ICONS[name] || ICONS.folder}</svg>`;
// the icon a group shows when its owner has not picked one: by its name (a suggestion; nothing is written to the file for it)
const DEFAULT_ICONS = {'alternate start dates': 'calendar', 'magic': 'wand', 'total conversions': 'globe', 'tech mods': 'gear', 'flavor': 'flag', 'flavour': 'flag',
  'testing mods': 'flask', 'general (1836 setups)': 'home', 'unsorted': 'folder'};
const groupIcon = g => (g.icon && ICONS[g.icon] ? g.icon : DEFAULT_ICONS[String(g.name || '').trim().toLowerCase()] || 'folder');
const PS_COLORS = {red: '#e0605a', orange: '#e39345', gold: '#d9b95c', green: '#6fb56a', teal: '#4fb3a8', blue: '#5b9bd5', purple: '#a07bd6', pink: '#d97aa8', grey: '#9a9a9a'};
const groupColor = g => (/^#[0-9a-fA-F]{6}$/.test(g.color || '') ? g.color : PS_COLORS[g.color] || '');

let psQ = '', psDrag = null, psSuppressClick = false;
const starredOpen = () => { try { return localStorage.getItem('psStarredClosed') !== '1'; } catch (e) { return true; } };
function applySideWidth() {   // the width the user chose (Settings file, 0 = the default); the page remembers nothing else about it
  const w = (GI && GI.settings && GI.settings.sidebar_width) || 0;
  if ($('app').style.getPropertyValue('--side-w') !== (w ? w + 'px' : '')) { if (w) $('app').style.setProperty('--side-w', w + 'px'); else $('app').style.removeProperty('--side-w'); }
}
function psRowHtml(x, o = {}) {
  const cls = ['ps', 'in-group', x.id === S.active ? 'on' : '', o.dim ? 'dim' : ''].filter(Boolean).join(' ');
  return `<div class="${cls}" data-ps="${esc(x.id)}"${o.starred ? ' data-starred="1"' : ''} title="${esc(x.name)}"><button class="star ${x.favorite ? 'on' : ''}" data-favps="${esc(x.id)}" title="${x.favorite ? 'Remove from Starred' : 'Star: also list it under Starred at the top'}" aria-label="${x.favorite ? 'Unstar' : 'Star'}">${x.favorite ? '★' : '☆'}</button><span class="grow">${esc(x.name)}</span><span class="mut">${x.mods.length - x.disabled.length}</span></div>`;
}
function renderPlaysets() {
  applySideWidth();
  const byId = new Map(S.playsets.map(x => [x.id, x])), q = psQ.trim().toLowerCase(), f = $('psq');
  f.hidden = S.playsets.length <= 6 && !psQ; if (f.value !== psQ) f.value = psQ;
  const act = byId.get(S.active), dr = psDrag && psDrag.started ? psDrag : null, match = x => !q || x.name.toLowerCase().includes(q);
  const out = [];
  const starred = S.playsets.filter(x => x.favorite && match(x));   // a view, not a group: the playsets stay in their own groups too
  if (starred.length) {
    const open = starredOpen() || !!q;
    out.push(`<div class="psg starredh" data-psg-starred="1" title="The playsets you starred. Click to ${open ? 'collapse' : 'expand'}"><span class="tw">${open ? '▾' : '▸'}</span>${ico('star', 'gic')}<span class="grow">Starred</span><span>${starred.length}</span></div>`);
    if (open) out.push(...starred.map(x => psRowHtml(x, {starred: true, dim: dr && dr.id === x.id})));
  }
  for (const g of S.groups || []) {
    let items = g.playsets.map(id => byId.get(id)).filter(Boolean);
    const total = items.length;
    if (q) { items = items.filter(match); if (!items.length) continue; }
    const open = !g.collapsed || !!q, here = act && g.playsets.includes(act.id), target = dr && dr.gid === g.id, col = groupColor(g);
    out.push(`<div class="psg ${here && !open ? 'has-on' : ''} ${target && !open ? 'over' : ''}" data-psg="${esc(g.id)}" title="${esc(g.name)}: click to ${open ? 'collapse' : 'expand'}; right-click for more"><span class="tw">${open ? '▾' : '▸'}</span>` +
      `<span class="gic" ${col ? `style="color:${col}"` : ''}>${ico(groupIcon(g))}</span><span class="grow">${esc(g.name)}</span>` +
      (here && !open ? `<span class="on-name" title="Open playset: ${esc(act.name)}">● ${esc(act.name)}</span>` : '') + `<span>${total}</span></div>`);
    if (!open) continue;
    const rows = items.map(x => psRowHtml(x, {dim: dr && dr.id === x.id}));
    if (target) {   // the slot the dragged playset will land in: a copy of its row, with the others making room
      const others = items.filter(x => x.id !== dr.id), at = Math.min(dr.index, others.length), p = byId.get(dr.id);
      const ph = `<div class="ps in-group ph" data-ph="1"><span class="grow">${esc(p.name)}</span><span class="mut">${p.mods.length - p.disabled.length}</span></div>`;
      if (at >= others.length) rows.push(ph); else rows.splice(items.indexOf(others[at]), 0, ph);
    }
    out.push(...(rows.length ? rows : [`<div class="psg-empty" data-empty-of="${esc(g.id)}">Empty. Drag a playset here, or right-click one.</div>`]));
  }
  $('pslist').innerHTML = out.join('');
}
async function groupCall(act, body) {
  const r = await api('playset-groups/' + act, body); S.groups = r.groups; renderPlaysets(); return r;
}
$('psq').oninput = () => { psQ = $('psq').value; renderPlaysets(); };

// ---- the window to make or edit a group: name, icon, colour ----
function openGroupDialog(g, done) {
  const d = $('dlg'); d.className = 'mid';
  let icon = g ? g.icon || '' : '', color = g ? g.color || '' : '';
  d.innerHTML = `<h2 style="margin-top:0">${g ? 'Edit group' : 'New group'}</h2>
    <label>Name</label><input type="text" id="gd-name" maxlength="60" autocomplete="off" value="${esc(g ? g.name : '')}" placeholder="For example: Alternate start dates">
    <label>Icon</label><div class="icopick" id="gd-icons">${Object.keys(ICONS).map(k => `<button type="button" class="ib" data-ic="${k}" title="${k}" aria-label="${k}">${ico(k)}</button>`).join('')}</div>
    <div class="mut" style="font-size:12px">Not picking one lets the app choose from the name (a calendar for "start dates", a wand for "magic", and so on).</div>
    <label>Colour (optional)</label><div class="swatches" id="gd-colors"><button type="button" class="sw none" data-co="" title="No colour" aria-label="No colour">∅</button>${Object.entries(PS_COLORS).map(([k, v]) => `<button type="button" class="sw" data-co="${k}" style="background:${v}" title="${k}" aria-label="${k}"></button>`).join('')}</div>
    <div id="gd-err" class="warn" style="margin-top:8px"></div>
    <div class="dlg-btns"><span></span><span><button type="button" id="gd-x">Cancel</button> <button type="button" class="pri" id="gd-ok">${g ? 'Save' : 'Create'}</button></span></div>`;
  d.showModal();
  const paint = () => {
    const sug = !icon ? groupIcon({name: $('gd-name').value}) : '';
    d.querySelectorAll('#gd-icons .ib').forEach(b => { b.classList.toggle('on', b.dataset.ic === icon); b.classList.toggle('sug', b.dataset.ic === sug); });
    d.querySelectorAll('#gd-colors .sw').forEach(b => b.classList.toggle('on', b.dataset.co === color));
  };
  $('gd-icons').onclick = e => { const b = e.target.closest('.ib'); if (!b) return; icon = icon === b.dataset.ic ? '' : b.dataset.ic; paint(); };
  $('gd-colors').onclick = e => { const b = e.target.closest('.sw'); if (!b) return; color = b.dataset.co; paint(); };
  $('gd-name').oninput = paint; paint();
  $('gd-x').onclick = () => d.close();
  const save = async () => {
    const name = $('gd-name').value.trim(), err = $('gd-err');
    if (!name) { err.textContent = 'Give the group a name.'; $('gd-name').focus(); return; }
    $('gd-ok').disabled = true;
    try {
      if (g) { await groupCall('edit', {id: g.id, name, icon, color}); d.close(); }
      else { const r = await groupCall('create', {name, ...(icon ? {icon} : {}), ...(color ? {color} : {})}); d.close(); if (done) await done(r.id); }
    } catch (e) { if (e instanceof Stale) { d.close(); return; } err.textContent = e.message; $('gd-ok').disabled = false; }
  };
  $('gd-ok').onclick = save;
  $('gd-name').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); save(); } };
  $('gd-name').focus(); $('gd-name').select();
}
$('newgrp').onclick = () => openGroupDialog(null);

// ---- menus on a group's heading ----
function ctxAt(e, html) {
  closePsMenu();
  const m = document.createElement('div');
  m.id = 'psmenu'; m.className = 'ctx'; m.setAttribute('role', 'menu'); m.innerHTML = html;
  document.body.appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(4, Math.min(e.clientX, innerWidth - r.width - 4)) + 'px';
  m.style.top = Math.max(4, Math.min(e.clientY, innerHeight - r.height - 4)) + 'px';
  m.querySelector('button').focus();
  return m;
}
document.addEventListener('contextmenu', e => {   // right-click on a group's heading
  const h = e.target.closest && e.target.closest('#pslist [data-psg]');
  if (!h) return;
  e.preventDefault();
  const gs = S.groups || [], g = gs.find(x => x.id === h.dataset.psg); if (!g) return;
  const named = gs.filter(x => !x.default), i = named.indexOf(g);
  const m = ctxAt(e, `<div class="ctx-h">${esc(g.name)}</div>
    <button data-gm="edit" role="menuitem">Edit group…</button>
    ${g.default ? '' : `<button data-gm="up" role="menuitem" ${i === 0 ? 'disabled' : ''}>Move up</button><button data-gm="down" role="menuitem" ${i === named.length - 1 ? 'disabled' : ''}>Move down</button>`}
    <button data-gm="new" role="menuitem">New group…</button>
    ${g.default ? '' : '<hr><button data-gm="del" class="danger" role="menuitem">Delete group…</button>'}`);
  m.onclick = guard(async ev => {
    const k = ev.target.dataset && ev.target.dataset.gm; if (!k || ev.target.disabled) return;
    closePsMenu();
    if (k === 'edit') return openGroupDialog(g);
    if (k === 'new') return openGroupDialog(null);
    if (k === 'up' || k === 'down') {
      const ids = named.map(x => x.id), j = ids.indexOf(g.id), t = k === 'up' ? j - 1 : j + 1;
      [ids[j], ids[t]] = [ids[t], ids[j]]; return void await groupCall('reorder', {ids});
    }
    if (k === 'del') {
      if (!confirm(`Delete the group "${g.name}"?` + (g.playsets.length ? `\n\nIts ${g.playsets.length} playset${g.playsets.length === 1 ? '' : 's'} are not deleted; they move to "${gs.find(x => x.default).name}".` : ''))) return;
      await groupCall('delete', {id: g.id}); toast(`Deleted the group "${g.name}".`);
    }
  });
});
// click a heading: collapse or expand (kept in the app's file; Starred, which is not a stored group, is remembered by this page)
document.addEventListener('click', e => { if (psSuppressClick) { e.stopPropagation(); e.preventDefault(); } }, true);   // the click that ends a drag opens nothing
document.addEventListener('click', guard(async e => {
  if (!S) return;
  const sh = e.target.closest && e.target.closest('#pslist [data-psg-starred]');
  if (sh) { try { localStorage.setItem('psStarredClosed', starredOpen() ? '1' : '0'); } catch (x) { /* a convenience only */ } return renderPlaysets(); }
  const h = e.target.closest && e.target.closest('#pslist [data-psg]'); if (!h) return;
  const g = (S.groups || []).find(x => x.id === h.dataset.psg); if (!g) return;
  g.collapsed = !g.collapsed; renderPlaysets();
  await api('playset-groups/collapse', {id: g.id, collapsed: g.collapsed});
}));

// ---- drag a playset: it follows the pointer, a copy of its row marks the slot it will land in, the other rows make room ----
// Dropping on a heading puts it last in that group; a collapsed group opens after a second of hovering; Esc cancels; the list
// scrolls when the pointer is near its edge. Pointer events (not the browser's own drag) so every part can be shown and tested.
const dragSlot = (x, y) => {   // -> {gid, index, expand?} | 'keep' | null (a drop here does nothing)
  const side = $('side').getBoundingClientRect();
  if (x < side.left || x > side.right || y < side.top || y > side.bottom) return null;
  const el = document.elementFromPoint(x, y), list = $('pslist');
  if (!el || !list.contains(el)) return el && $('side').contains(el) && !el.closest('.side-btns, .side-foot') ? 'keep' : null;
  const gs = S.groups || [], d = psDrag;
  if (el.closest('[data-ph]')) return 'keep';
  const row = el.closest('[data-ps]');
  if (row) {
    if (row.dataset.starred) return null;
    const g = gs.find(z => z.playsets.includes(row.dataset.ps)); if (!g) return null;
    const others = g.playsets.filter(p => p !== d.id);
    if (row.dataset.ps === d.id) return {gid: g.id, index: g.playsets.indexOf(d.id)};
    const r = row.getBoundingClientRect(), pos = others.indexOf(row.dataset.ps);
    return {gid: g.id, index: y < r.top + r.height / 2 ? pos : pos + 1};
  }
  const head = el.closest('[data-psg]');
  if (head) { const g = gs.find(z => z.id === head.dataset.psg); return g ? {gid: g.id, index: g.playsets.filter(p => p !== d.id).length, expand: g.collapsed} : null; }
  const empty = el.closest('[data-empty-of]');
  if (empty) return {gid: empty.dataset.emptyOf, index: 0};
  return el.closest('[data-psg-starred]') ? null : 'keep';
};
function dragStart(e) {
  const row = document.querySelector(`#pslist [data-ps="${CSS.escape(psDrag.id)}"]:not([data-starred])`); if (!row) return dragEnd(true);
  const r = row.getBoundingClientRect(), d = psDrag, g = (S.groups || []).find(z => z.playsets.includes(d.id));
  d.started = true; d.dx = e.clientX - r.left; d.dy = e.clientY - r.top; d.og = g.id; d.oi = g.playsets.indexOf(d.id); d.gid = g.id; d.index = d.oi; d.x = e.clientX; d.y = e.clientY;
  const gh = row.cloneNode(true); gh.className = 'ps in-group ps-ghost'; gh.removeAttribute('data-ps'); gh.style.width = r.width + 'px';
  document.body.appendChild(gh); d.ghost = gh;
  document.body.classList.add('psdragging');
  renderPlaysets();
  d.raf = setTimeout(dragTick, 30);
}
function dragMove(x, y) {
  const d = psDrag; d.x = x; d.y = y;
  d.ghost.style.left = (x - d.dx) + 'px'; d.ghost.style.top = (y - d.dy) + 'px';
  const s = dragSlot(x, y);
  document.body.classList.toggle('psnodrop', s === null);
  if (s === 'keep') return;
  clearTimeout(d.hoverT); d.hoverT = null;
  if (s && s.expand) d.hoverT = setTimeout(() => {   // a collapsed group opens while a playset hovers over its heading
    const g = (S.groups || []).find(z => z.id === s.gid); if (!g || !psDrag) return;
    g.collapsed = false; api('playset-groups/collapse', {id: g.id, collapsed: false}).catch(() => {}); renderPlaysets();
  }, 900);
  const gid = s ? s.gid : null, index = s ? s.index : 0;
  if (gid !== d.gid || index !== d.index) { d.gid = gid; d.index = index; renderPlaysets(); }
}
function dragTick() {   // scroll the sidebar while the pointer is near its top or bottom edge
  const d = psDrag; if (!d || !d.started) return;
  const side = $('pslist'), r = side.getBoundingClientRect(), edge = 48;
  const v = d.y < r.top + edge ? -Math.ceil((r.top + edge - d.y) / 4) : d.y > r.bottom - edge ? Math.ceil((d.y - (r.bottom - edge)) / 4) : 0;
  if (v && d.y >= r.top - 40 && d.y <= r.bottom + 40) { const before = side.scrollTop; side.scrollTop += v; if (side.scrollTop !== before) dragMove(d.x, d.y); }
  d.raf = setTimeout(dragTick, 30);
}
async function dragEnd(cancel) {
  const d = psDrag; psDrag = null;
  if (!d) return;
  clearTimeout(d.hoverT); clearTimeout(d.raf);
  if (d.ghost) d.ghost.remove();
  document.body.classList.remove('psdragging', 'psnodrop');
  if (!d.started) return;
  psSuppressClick = true; setTimeout(() => { psSuppressClick = false; }, 0);
  const moved = !cancel && d.gid && !(d.gid === d.og && d.index === d.oi);
  renderPlaysets();
  if (moved) await groupCall('move', {playset: d.id, group: d.gid, index: d.index});
}
document.addEventListener('pointerdown', e => {
  if (e.button !== 0 || psDrag || psQ.trim() || !S) return;
  const row = e.target.closest && e.target.closest('#pslist .ps[data-ps]:not([data-starred])');
  if (!row || e.target.closest('button') || !(S.groups || []).some(g => g.playsets.includes(row.dataset.ps))) return;
  psDrag = {id: row.dataset.ps, sx: e.clientX, sy: e.clientY, started: false};
});
document.addEventListener('pointermove', e => {
  const d = psDrag; if (!d) return;
  if (!d.started) { if (Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 6) return; dragStart(e); if (!psDrag) return; }
  dragMove(e.clientX, e.clientY);
});
document.addEventListener('pointerup', guard(async () => { if (psDrag) await dragEnd(false); }));
document.addEventListener('pointercancel', () => { if (psDrag) dragEnd(true); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && psDrag && psDrag.started) { e.preventDefault(); e.stopPropagation(); dragEnd(true); } }, true);
window.addEventListener('blur', () => { if (psDrag) dragEnd(true); });

// ---- a wider sidebar, and an edge to drag (the width is kept in the app's settings) ----
(function sideGrip() {
  const grip = $('sidegrip'); let drag = null;
  grip.onpointerdown = e => { e.preventDefault(); grip.setPointerCapture(e.pointerId); drag = {x: e.clientX, w: $('side').getBoundingClientRect().width}; document.body.classList.add('sizing'); };
  grip.onpointermove = e => { if (drag) $('app').style.setProperty('--side-w', Math.max(220, Math.min(560, Math.round(drag.w + e.clientX - drag.x))) + 'px'); };
  grip.onpointerup = guard(async e => {
    if (!drag) return; drag = null; document.body.classList.remove('sizing');
    const w = Math.round($('side').getBoundingClientRect().width);
    GI.settings = await app('settings', {sidebar_width: Math.max(220, Math.min(560, w))});
  });
  grip.ondblclick = guard(async () => { GI.settings = await app('settings', {sidebar_width: 0}); applySideWidth(); });   // double-click: the default width again
})();

// ---- right-click menu on a playset in the list ("No mods" is built in: it has none) ----
function closePsMenu() { const m = $('psmenu'); if (m) m.remove(); }
document.addEventListener('contextmenu', e => {
  const row = e.target.closest && e.target.closest('#pslist [data-ps]');
  closePsMenu();
  if (!row) return;
  e.preventDefault();
  const p = S.playsets.find(x => x.id === row.dataset.ps); if (!p) return;
  const m = document.createElement('div');
  m.id = 'psmenu'; m.className = 'ctx'; m.setAttribute('role', 'menu');
  m.innerHTML = `<div class="ctx-h">${esc(p.name)}</div>
    ${p.id === S.active ? '' : '<button data-pm="open" role="menuitem">Open</button>'}
    <button data-pm="rename" role="menuitem">Rename…</button>
    <button data-pm="dup" role="menuitem">Duplicate…</button>
    <button data-pm="fav" role="menuitem">${p.favorite ? 'Remove from Starred' : 'Star this playset'}</button>
    <button data-pm="cfg" role="menuitem">Settings…</button>
    <hr><div class="ctx-h">Move to group</div>${(S.groups || []).map(g => `<button data-pm="grp:${esc(g.id)}" role="menuitem">${g.playsets.includes(p.id) ? '✓ ' : ''}${esc(g.name)}</button>`).join('')}<button data-pm="grpnew" role="menuitem">New group…</button>
    <hr><button data-pm="del" class="danger" role="menuitem">Delete…</button>`;
  document.body.appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(4, Math.min(e.clientX, innerWidth - r.width - 4)) + 'px';
  m.style.top = Math.max(4, Math.min(e.clientY, innerHeight - r.height - 4)) + 'px';
  m.querySelector('button').focus();
  const open = async () => { if (p.id !== S.active) { S.active = p.id; render(); await api(`playsets/${p.id}/activate`, {}); await load(); } };
  m.onclick = guard(async ev => {
    const k = ev.target.dataset && ev.target.dataset.pm; if (!k) return;
    closePsMenu();
    if (k === 'open') { await open(); return analyse(); }
    if (k === 'rename') {
      const n = prompt('New name', p.name); if (!n || !n.trim() || n === p.name) return;
      await api(`playsets/${p.id}/update`, {name: n.trim().slice(0, 60)}); return load();
    }
    if (k === 'dup') {
      const n = prompt('Name for the copy', p.name + ' copy'); if (!n) return;
      const x = await api(`playsets/${p.id}/duplicate`, {name: n}); await api(`playsets/${x.id}/activate`, {}); return load();
    }
    if (k === 'fav') { await api(`playsets/${p.id}/update`, {favorite: !p.favorite}); return load(); }
    if (k === 'cfg') { await open(); return $('cfg').click(); }
    if (k.startsWith('grp:')) { const gid = k.slice(4); if ((S.groups || []).some(g => g.id === gid && g.playsets.includes(p.id))) return; return void await groupCall('move', {playset: p.id, group: gid}); }
    if (k === 'grpnew') return openGroupDialog(null, id => groupCall('move', {playset: p.id, group: id}));   // the playset moves into the new group
    if (k === 'del') {
      if (!confirm(`Delete playset "${p.name}"? Mods are not touched.` + (p.separate_saves ? `\n\nIts own saves stay on disk${p.saves_folder ? ' in ' + p.saves_folder : ' in the app folder'}.` : ''))) return;
      await api(`playsets/${p.id}/delete`, {}); toast(`Deleted "${p.name}".`); return load();
    }
  });
});
document.addEventListener('mousedown', e => { if (!e.target.closest || !e.target.closest('#psmenu')) closePsMenu(); });
document.addEventListener('keydown', e => {
  const m = $('psmenu'); if (!m) return;
  if (e.key === 'Escape') { closePsMenu(); return; }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    const b = [...m.querySelectorAll('button')], i = b.indexOf(document.activeElement);
    b[(i + (e.key === 'ArrowDown' ? 1 : b.length - 1)) % b.length].focus(); e.preventDefault();
  }
});
addEventListener('blur', closePsMenu);
addEventListener('resize', closePsMenu);
document.addEventListener('scroll', closePsMenu, true);

document.addEventListener('click', e => { if (e.target.id === 'warn-cfg') openWarnCfg(); });
function openWarnCfg() {
  const d = $('dlg'), h = hiddenCodes();
  d.className = 'mid';
  d.innerHTML = `<h2 style="margin-top:0">Warning settings</h2><p class="mut">Untick a kind of warning to hide it for ${esc(GNAME())}. Hidden warnings are still real; they just stop counting and showing. Saved in this browser.</p>
    ${Object.entries(WARN_CODES).map(([c, l]) => `<label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:14px"><input type="checkbox" data-wc="${c}" ${h.includes(c) ? '' : 'checked'}> ${esc(l)}</label>`).join('')}
    <div class="dlg-btns"><button id="w-all">Show all</button><span><button id="w-close" class="pri">Done</button></span></div>`;
  d.querySelectorAll('[data-wc]').forEach(c => c.onchange = () => {
    const hid = [...d.querySelectorAll('[data-wc]')].filter(x => !x.checked).map(x => x.dataset.wc);
    try { localStorage.setItem(wkey(), JSON.stringify(hid)); } catch {}
    render();
  });
  $('w-all').onclick = () => { d.querySelectorAll('[data-wc]').forEach(c => c.checked = true); try { localStorage.removeItem(wkey()); } catch {} render(); };
  $('w-close').onclick = () => d.close();
  d.showModal();
}

$('launchpart').onclick = guard(async () => {
  const p = cur(); if (!p) return;
  const ids = p.mods.filter(id => !p.disabled.includes(id) && M(id));
  if (!ids.length) return toast('This playset has no enabled mods.');
  const d = $('dlg');
  d.className = 'mid';
  d.innerHTML = `<h2 style="margin-top:0">Launch part of this playset</h2><p class="mut">Choose which mods to start ${esc(GNAME())} with. The playset itself is not changed.</p>
    <div class="acts"><button class="sm" id="lp-all">All</button><button class="sm" id="lp-none">None</button>
    <button class="sm" id="lp-deps" title="Also tick everything the ticked mods need">+ Their dependencies</button></div>
    <div style="max-height:46vh;overflow:auto;margin-top:8px">${ids.map(id => `<label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:14px;margin:4px 0"><input type="checkbox" data-lp="${esc(id)}" checked> ${esc(nameOf(id))}</label>`).join('')}</div>
    <div id="lp-warn" class="warn" style="margin-top:8px"></div>
    <div class="dlg-btns"><button id="lp-cancel">Cancel</button><button id="lp-go" class="pri">▶ Launch selected</button></div>`;
  const boxes = () => [...d.querySelectorAll('[data-lp]')];
  const chosen = () => boxes().filter(b => b.checked).map(b => b.dataset.lp);
  const check = () => {
    const have = new Set(chosen()), miss = [];
    have.forEach(id => (M(id).dependencies || []).forEach(dep => {
      const dm = S.mods.find(o => o.name === dep || String(o.remote_id) === dep || 'ugc_' + o.remote_id === dep);
      if (dm && !have.has(dm.id) && !miss.includes(dm.name)) miss.push(dm.name);
    }));
    $('lp-warn').textContent = miss.length ? `Needed but not ticked: ${miss.join(', ')}` : '';
  };
  d.onchange = check;
  $('lp-all').onclick = () => { boxes().forEach(b => b.checked = true); check(); };
  $('lp-none').onclick = () => { boxes().forEach(b => b.checked = false); check(); };
  $('lp-deps').onclick = () => {
    for (let n = 0; n < 20; n++) { const before = chosen().length;
      chosen().forEach(id => (M(id).dependencies || []).forEach(dep => { const dm = S.mods.find(o => o.name === dep || String(o.remote_id) === dep || 'ugc_' + o.remote_id === dep); const b = dm && boxes().find(x => x.dataset.lp === dm.id); if (b) b.checked = true; }));
      if (chosen().length === before) break; }
    check();
  };
  $('lp-cancel').onclick = () => d.close();
  $('lp-go').onclick = guard(async () => {
    const only = chosen(); if (!only.length) return toast('Tick at least one mod.');
    d.close();
    const r = await launchCall(p, {only}); if (!r) return;
    toast(`Started ${GNAME()} with ${r.written} of ${ids.length} mods.` + (r.problems ? ` ${r.problems} problem(s) in that selection.` : ''));
  });
  check(); d.showModal();
});

// W&R: Play starts the game's program directly, so the game's own setup menu (SETUPAPPLICATION SOVIET.exe, what Steam
// shows) is skipped. This dialog offers the same choices and writes them to media_soviet/config.ini (wrgraphics.py).
const GFX_QUICK = {   // the in-game "Quick quality settings" idea: one click sets every quality list
  Low: {GRAPHIC_DRAWDISTANCE: 3000, GRAPHIC_SHADOWDETAIL: 1, GRAPHIC_SMOOTHPARTICLES: 0, GRAPHIC_TREEDETAIL: 0, GRAPHIC_TERRAINDETAIL: 0, GRAPHIC_DOFDETAIL: 0, GRAPHIC_CLOUDSDETAIL: 1, GRAPHIC_SSAO: 0, GRAPHIC_GRASS: 0, GRAPHIC_AA: 0},
  Normal: {GRAPHIC_DRAWDISTANCE: 4500, GRAPHIC_SHADOWDETAIL: 2, GRAPHIC_SMOOTHPARTICLES: 0, GRAPHIC_TREEDETAIL: 1, GRAPHIC_TERRAINDETAIL: 1, GRAPHIC_DOFDETAIL: 1, GRAPHIC_CLOUDSDETAIL: 2, GRAPHIC_SSAO: 1, GRAPHIC_GRASS: 1, GRAPHIC_AA: -1},
  High: {GRAPHIC_DRAWDISTANCE: 7000, GRAPHIC_SHADOWDETAIL: 3, GRAPHIC_SMOOTHPARTICLES: 1, GRAPHIC_TREEDETAIL: 2, GRAPHIC_TERRAINDETAIL: 2, GRAPHIC_DOFDETAIL: 1, GRAPHIC_CLOUDSDETAIL: 2, GRAPHIC_SSAO: 2, GRAPHIC_GRASS: 1, GRAPHIC_AA: -1},
  'Very High': {GRAPHIC_DRAWDISTANCE: 7000, GRAPHIC_SHADOWDETAIL: 4, GRAPHIC_SMOOTHPARTICLES: 1, GRAPHIC_TREEDETAIL: 2, GRAPHIC_TERRAINDETAIL: 2, GRAPHIC_DOFDETAIL: 1, GRAPHIC_CLOUDSDETAIL: 3, GRAPHIC_SSAO: 2, GRAPHIC_GRASS: 2, GRAPHIC_AA: -1},
};
async function wrGraphics() {
  const g = await api('wrsr-graphics', {action: 'read'});
  const d = $('dlg'); if (d.open) d.close();
  d.className = 'mid'; d.style.width = 'min(860px,96vw)';
  const sel = (id, opts, v) => `<select id="${id}">${opts.map(o => `<option value="${esc(String(o.value))}" ${String(o.value) === String(v) ? 'selected' : ''}${o.found === false ? ' disabled' : ''}>${esc(o.label)}${o.found === false ? ' (not in the game folder)' : ''}</option>`).join('')}</select>`;
  const row = (label, ctl) => `<label class="gfx-row"><span>${esc(label)}</span>${ctl}</label>`;
  const one = s => row(s.label, s.kind === 'check' ? `<input type="checkbox" data-gfx="${s.key}" ${s.value ? 'checked' : ''}>`
    : sel('gfx-' + s.key, s.choices, s.value).replace('<select ', `<select data-gfx="${s.key}" `));
  const part = sec => g.settings.filter(s => s.section === sec).map(one).join('');
  d.innerHTML = `<h2 style="margin-top:0">Workers &amp; Resources: Soviet Republic setup</h2>
    <p class="mut" style="margin-top:0">The same choices as the game's own setup menu. ▶ Play starts the game directly, so that menu no longer shows; change them here.${g.made ? ' (The game has not made its config.ini yet: saving makes it from the defaults.)' : ''}</p>
    <div class="gfx-cols">
      <fieldset class="gfx-grp"><legend>Display Settings</legend>
        ${row('Version', sel('gfx-exe', g.exes, g.exe))}
        ${row('Resolution', sel('gfx-res', g.resolutions.map(r => ({value: r, label: r.replace('x', ' × ')})), g.resolution))}
        ${part('display')}
        ${row('Language', sel('gfx-lang', g.languages, g.language))}
      </fieldset>
      <fieldset class="gfx-grp"><legend>Quality Settings</legend>
        <div class="gfx-quick"><span class="mut">Quick:</span>${Object.keys(GFX_QUICK).map(k => `<button type="button" class="sm" data-quick="${k}">${k}</button>`).join('')}</div>
        ${part('quality')}
      </fieldset>
    </div>
    <p class="mut" style="font-size:13px;margin:10px 0 0">Saved to <code>${esc(g.file)}</code>. Only these lines change. Close the game first: it writes the file again when it quits.</p>
    <div class="dlg-btns"><span></span><span><button id="gfx-x">Cancel</button> <button id="gfx-save">Save</button> <button id="gfx-play" class="pri">▶ Play and save</button></span></div>`;
  d.querySelectorAll('[data-quick]').forEach(b => b.onclick = () => Object.entries(GFX_QUICK[b.dataset.quick]).forEach(([k, v]) => { const e = d.querySelector(`select[data-gfx="${k}"]`); if (e) e.value = String(v); }));
  const save = async () => {
    const values = {RESOLUTION: $('gfx-res').value, LANGUAGE2: $('gfx-lang').value};
    d.querySelectorAll('[data-gfx]').forEach(e => values[e.dataset.gfx] = e.type === 'checkbox' ? (e.checked ? 1 : 0) : Number(e.value));
    return api('wrsr-graphics', {action: 'save', exe: $('gfx-exe').value, values});
  };
  $('gfx-x').onclick = () => d.close();
  $('gfx-save').onclick = guard(async () => { await save(); d.close(); toast('Graphics settings saved. Play uses them.'); });
  $('gfx-play').onclick = guard(async () => { await save(); d.close(); $('launch').click(); });
  d.addEventListener('close', () => { d.style.width = ''; }, {once: true});
  d.showModal();
}
$('wrgfx').onclick = guard(wrGraphics);

// Play asks where the saves come from: always for games that prompt (Victoria 3), and for any other game when this playset
// has a save folder of its own that is still empty while saves exist elsewhere (otherwise the game starts with no saves).
async function asksAboutSaves(p) {
  if (!S.game.has_saves) return false;
  if (S.game.saves_prompt) return true;
  if (!p.separate_saves) return false;
  try { const r = await api(`playsets/${p.id}/saves-sources`, {}); return !r.own && r.sources.length > 0; }
  catch (e) { return false; }
}

async function launchCall(p, body) {
  if (!p.virtual && p.ask_saves !== false && await asksAboutSaves(p) && !(await savesMenu(p, true))) return null;
  try { return await api(`playsets/${p.id}/launch`, body); }
  catch (e) {
    if (e.body && e.body.code === 'save_version') {
      if (!confirm(e.message + '\n\nLaunch anyway?')) return null;
      return api(`playsets/${p.id}/launch`, {...body, ack_version: true});
    }
    throw e;
  }
}
$('launch').onclick = guard(async () => {
  const p = cur(), errs = visIssues().filter(i => i.severity === 'error').length; if (!p) return;
  if (errs && !confirm(`This playset has ${errs} error${errs === 1 ? '' : 's'} (see Warnings). Launch anyway?`)) return;
  const r = await launchCall(p, {}); if (!r) return;
  if (r.speed256x) s256Follow(Date.now() / 1000 - 2);
  toast((r.file === 'command line' ? `Started ${GNAME()} with ${r.written} module${r.written === 1 ? '' : 's'}.` : `Wrote ${r.written} mods to ${r.file} and started ${GNAME()}${r.via === 'steam' ? ' through Steam' : ''}.`) + (r.notes && r.notes.length && S.game.kind === 'wrsr' ? ' ' + r.notes.join(' ') : '') +
    (!r.saves ? '' : r.saves.startsWith('linked_after_backup') ? ' Your old save folder was kept as a backup.'
      : r.saves.startsWith('linked') || r.saves === 'already' ? ' This playset uses its own saves.'
      : r.saves.startsWith('unlinked') || r.saves === 'restored' ? " Back on the game's own saves." : ''));
});
function applyTheme(g) {
  const root = document.documentElement.style;
  Object.entries(g.theme || {}).forEach(([k, v]) => root.setProperty(k, v));
  root.colorScheme = 'dark';
}
// The player's own colours and text size (Settings -> UI), kept per game. "default" is the game's own look.
const SCHEMES = {
  midnight: {name: 'Midnight', dark: true, v: {'--bg': '#0b0f1a', '--side': '#0f1524', '--panel': '#151d30', '--line': '#26324d', '--ink': '#e6ecf8', '--mut': '#93a0bb', '--acc': '#6cb0ff', '--accink': '#06121f', '--p1': '#2b4d86', '--p2': '#3a66ad', '--p3': '#244070'}},
  parchment: {name: 'Parchment (light)', dark: false, v: {'--bg': '#f3ead6', '--side': '#e9dcc0', '--panel': '#fbf5e6', '--line': '#cdbd98', '--ink': '#2a2116', '--mut': '#6b5c45', '--acc': '#8a5a1c', '--accink': '#fffaf0', '--p1': '#b07a2a', '--p2': '#9a6620', '--p3': '#7a4f14'}},
  forest: {name: 'Forest', dark: true, v: {'--bg': '#0c130e', '--side': '#101a13', '--panel': '#16231a', '--line': '#2a3d2f', '--ink': '#e3efe0', '--mut': '#8fa591', '--acc': '#8fd08a', '--accink': '#0a1a0c', '--p1': '#2f6b3a', '--p2': '#3f8a4c', '--p3': '#25532e'}},
  slate: {name: 'Slate', dark: true, v: {'--bg': '#14161a', '--side': '#101215', '--panel': '#1c1f25', '--line': '#2f343d', '--ink': '#e8eaee', '--mut': '#9199a6', '--acc': '#c9ced8', '--accink': '#14161a', '--p1': '#454c5a', '--p2': '#5a6374', '--p3': '#3a404c'}},
  rose: {name: 'Rose', dark: true, v: {'--bg': '#150d12', '--side': '#1b1018', '--panel': '#241520', '--line': '#43263a', '--ink': '#f6e6ee', '--mut': '#b496a6', '--acc': '#f08cb4', '--accink': '#2a0c1a', '--p1': '#8a2f5c', '--p2': '#ad3f75', '--p3': '#6a2247'}},
  contrast: {name: 'High contrast', dark: true, v: {'--bg': '#000000', '--side': '#000000', '--panel': '#0d0d0d', '--line': '#8a8a8a', '--ink': '#ffffff', '--mut': '#d0d0d0', '--acc': '#ffd400', '--accink': '#000000', '--p1': '#1f3fd0', '--p2': '#2f55f0', '--p3': '#1a34a8'}},
};
const IMG_SIZES = {small: ['Small', .75], normal: ['Normal', 1], large: ['Large', 1.3], xlarge: ['Huge', 1.7]};
const TEXT_SIZES = {small: ['Small', .9], normal: ['Normal', 1], large: ['Large', 1.15], xlarge: ['Extra large', 1.3]};
function applyUI() {
  const root = document.documentElement.style, sc = S && SCHEMES[S.ui_scheme];
  if (sc) { Object.entries(sc.v).forEach(([k, v]) => root.setProperty(k, v)); root.colorScheme = sc.dark ? 'dark' : 'light'; }
  else if (G && GI) applyTheme(GI.games.find(g => g.id === G) || {});
  root.setProperty('--zoom', String((TEXT_SIZES[S && S.ui_text] || TEXT_SIZES.normal)[1]));
  // pictures and rows grow with the text size on top of the page zoom, and with their own size setting
  const t = (TEXT_SIZES[S && S.ui_text] || TEXT_SIZES.normal)[1], im = (IMG_SIZES[S && S.ui_img] || IMG_SIZES.normal)[1];
  root.setProperty('--imgk', String(+(im * t).toFixed(3))); root.setProperty('--rowk', String(+t.toFixed(3)));
}
// The header shows the game's own logo (its picture with the name in it) and nothing else: no stand-in while it loads, and
// nothing at all when there is none. The app keeps the file and the browser revalidates it, so it is there as the page is.
let logoTry = 0;
function setLogo(id) {
  const box = $('logo');
  if (box.dataset.k === id) return;
  box.dataset.k = id; logoTry = 0;
  box.innerHTML = `<div class="logo-box" hidden><img alt="" src="/api/${encodeURIComponent(id)}/logo"></div><span class="sub">Ronin Mod Manager</span>`;
  const img = box.querySelector('img'), wrap = box.querySelector('.logo-box');
  img.onload = () => {   // a dark logo (e.g. black lettering) would vanish on the dark theme: lighten it
    try {
      const c = document.createElement('canvas'); c.width = c.height = 48;
      const x = c.getContext('2d', {willReadFrequently: true}); x.drawImage(img, 0, 0, 48, 48);
      const d = x.getImageData(0, 0, 48, 48).data; let sum = 0, n = 0;
      for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 128) { sum += (d[i] + d[i + 1] + d[i + 2]) / 3; n++; }
      if (n > 20 && sum / n < 70) img.style.filter = 'invert(1) brightness(.92) drop-shadow(0 2px 6px rgba(0,0,0,.6))';
    } catch (e) { /* cross-origin or blocked canvas: leave as is */ }
    wrap.hidden = false; img.classList.add('ok');
  };
  img.onerror = () => { if (logoTry++ < 2 && box.dataset.k === id) setTimeout(() => { if (box.dataset.k === id) img.src = `/api/${encodeURIComponent(id)}/logo?r=${logoTry}`; }, 1500); };
}
async function useGame(id, first) {
  gen++; G = id; S = A = C = P = CR = RW = RWM = null; clearInterval(RWT); RWT = null; sel = null; tab = 'order'; cmpWith = null; lastMissing = []; steamQ = null; setupShown = false;
  try { localStorage.setItem('mm-game', id); } catch (e) { /* storage may be blocked */ }
  if (!navCur && location.hash.slice(1) !== id) history.replaceState(history.state, '', '#' + id);   // later moves between games get their own entry (navSync), the one being left keeps its state
  const g = GI.games.find(x => x.id === id);
  applyTheme(g);
  $('game').value = id;
  setLogo(g.id);
  document.title = g.name + ' · Ronin Mod Manager' + (GI.build ? ' (nightly build)' : '');
  $('view').innerHTML = ''; $('pslist').innerHTML = ''; $('psfixed').innerHTML = ''; $('title').textContent = g.name; $('drawer').className = '';   // nothing of the game just left stays on screen
  const owned = !(GI.installed && GI.installed[id] === false && !openAnyway.has(id));
  document.body.classList.toggle('notowned', !owned);   // no Play, tabs or playset buttons for a game that is not here
  $('wrgfx').hidden = (g.kind || '') !== 'wrsr';
  if (!owned) { $('tabs').innerHTML = ''; $('status').textContent = ''; return notOwned(g); }
  busy(true, `Opening ${g.name}…`, g.id);
  try { await load(first); } finally { busy(false); }
}
// The start-up scan did not find this game on any Steam library, and no folder is set for it.
const openAnyway = new Set();
function notOwned(g) {
  const store = /^\d+$/.test(g.app_id) && g.app_id !== '0' ? `https://store.steampowered.com/app/${g.app_id}/` : '';
  $('view').innerHTML = `<div class="empty"><h2 style="margin-top:0">You don't own ${esc(g.name)}</h2>
    <p class="mut">It was not found on any Steam library on this PC, and no game folder is set for it.</p>
    <p>${store ? `<a class="btn pri" href="${esc(store)}" target="_blank" rel="noopener">Steam store page</a> ` : ''}<button id="no-again">Look again</button>
    <button id="no-open" title="Open it anyway, then set its folder under Settings">It is installed somewhere else</button></p></div>`;
  $('no-again').onclick = guard(async () => {
    GI.installed = await app('installs');
    if (GI.installed[g.id] === false) return toast(`${g.name} is still not found.`);
    await useGame(g.id, true);
  });
  $('no-open').onclick = guard(async () => { openAnyway.add(g.id); await useGame(g.id, true); });
}
// ---- Back / Forward ----
// Every move to another game, playset or tab is one history entry (pushState); opening a mod only updates the entry (replaceState), so
// a click inside a list never fills the history. The entry holds plain strings; nothing in it is trusted: navClean checks every id
// against what is on screen now and falls back to the area itself. The first entry is a marker that only sends you forward again, so
// Back can never leave the app. (The block between the two NAV-PURE lines has no page access: tests/test_navstate.py runs it in Node.)
// NAV-PURE-START
const NAV_TABS = ['order', 'library', 'problems', 'conflicts', 'files', 'compare', 'presets', 'crash', 'rnw'];
const navStr = (v, n) => typeof v === 'string' && v.length > 0 && v.length <= n && !/[\u0000-\u001f]/.test(v) ? v : '';
function navClean(raw, ctx) {   // raw: whatever the history entry held; ctx: {game, games, playsets, mods, tabs} -> {g, p, t, m}
  const r = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const g = navStr(r.g, 64), game = ctx.games.includes(g) ? g : ctx.game, here = game === ctx.game;   // playset and mod ids only mean something in the open game
  const p = navStr(r.p, 100), t = navStr(r.t, 32), m = navStr(r.m, 300);
  return {g: game, p: here && ctx.playsets.includes(p) ? p : '', t: ctx.tabs.includes(t) ? t : 'order', m: here && ctx.mods.includes(m) ? m : ''};
}
function navPlan(prev, next) {   // -> 'push' (a new place), 'replace' (the same place, something small changed) or 'none'
  if (!prev) return 'replace';
  if (prev.g !== next.g || prev.p !== next.p || prev.t !== next.t) return 'push';
  return prev.m !== next.m ? 'replace' : 'none';
}
// NAV-PURE-END
let navCur = null, navBusy = 0, navTok = 0;
const tabAvailable = k => (k !== 'conflicts' || S.game.has_conflicts) && (k !== 'rnw' || S.game.id === 'eu5');
const navNow = () => ({g: G, p: S.active, t: tab, m: sel || ''});
function navSync() {   // called after every draw: record where the user is
  if (navBusy || !S || !G || !S.active) return;
  const now = navNow(), plan = navPlan(navCur, now);
  navCur = now;
  if (plan === 'none') return;
  try { plan === 'push' ? history.pushState(now, '', '#' + G) : history.replaceState(now, '', '#' + G); } catch (e) { /* a browser may refuse: Back then simply does less */ }
}
async function enterTab() {   // what a tab needs when it is opened
  if (tab === 'compare') { C = null; render(); await loadCompare(); }
  if (tab === 'files') await loadFiles();
  if (tab === 'rnw') await rnwEnter();
}
async function navApply(raw) {   // show the place a history entry names
  const tok = ++navTok; navBusy++;
  try {
    const games = GI.games.map(x => x.id);
    const first = navClean(raw, {game: G, games, playsets: [], mods: [], tabs: NAV_TABS});
    if (first.g !== G) { await useGame(first.g, true); if (tok !== navTok) return; }
    if (!S || !cur()) return;
    const want = navClean(Object.assign({}, raw && typeof raw === 'object' ? raw : {}, {g: G}), {game: G, games: [G], playsets: [S.no_mods.id, ...S.playsets.map(x => x.id)], mods: S.mods.map(m => m.id), tabs: NAV_TABS.filter(tabAvailable)});
    const now = navCur;
    if (now && now.g === G && now.t === want.t && (!want.p || now.p === want.p) && now.m === want.m) return;   // already there
    const change = want.p && want.p !== S.active;
    if (change) { S.active = want.p; T = null; P = null; }
    tab = want.t; sel = want.m || null;
    render();
    if (change) { activateQ = activateQ.then(() => api(`playsets/${want.p}/activate`, {}), () => api(`playsets/${want.p}/activate`, {})); await activateQ; if (tok !== navTok) return; analyse(); }
    await enterTab();
  } finally {
    if (tok === navTok && S && S.active) {
      navCur = navNow();
      try { history.replaceState(navCur, '', '#' + G); } catch (e) { /* ignore */ }   // the entry now says what is really shown
    }
    navBusy--;
  }
}
window.addEventListener('popstate', e => {
  const st = e.state;
  if (st && st.root) { history.go(1); return; }   // the start marker: Back stops here
  if (!st || !GI || !S) return;                   // an entry this code did not make: the hash handler deals with it
  const b = $('block'); if (b && !b.hidden) return;   // a job is running: leave the screen alone
  const d = $('dlg'); if (d.open) d.close();
  navApply(st).catch(err => fail(err, 'back'));
});
function navStart() {   // once, before the first game opens
  try {
    const st = history.state;
    if (st && (st.root || st.g)) return;   // a reload of an entry that already has its marker below it
    history.replaceState({root: 1}, '', location.href);
    history.pushState({g: location.hash.slice(1)}, '', location.href);
  } catch (e) { /* ignore */ }
}

// ---- games the user adds (beta) ----
const ADD_GAME = '__add';
function fillGames() {
  $('game').innerHTML = GI.games.map(g => `<option value="${esc(g.id)}">${esc(g.name)}${g.custom ? ' (beta)' : ''}</option>`).join('') +
    `<option value="${ADD_GAME}">＋ Add a game (beta)…</option>`;
  if (G) $('game').value = G;
}
async function adoptGames(r) {   // the answer carries the whole game list
  GI.games = r.games; GI.custom_games = r.custom_games; GI.game_templates = r.game_templates;
  fillGames();
}
const GAME_FORM = [   // [key, label, hint, only for kind]
  ['name', 'Game name', 'Shown in the game list.'],
  ['app_id', 'Steam app id', 'The number in the game\'s Steam store address (store.steampowered.com/app/<number>). Used to start the game and to find its Workshop folder. Leave empty if it is not on Steam.'],
  ['user_dir_name', 'Folder in Documents', 'The game\'s own folder, where it keeps saves and mods, for example "Stellaris".'],
  ['user_parent', 'Inside which folder', 'The folder that holds it. Paradox games use "Paradox Interactive"; leave empty if it is straight in Documents.'],
  ['install_dir_name', 'Install folder name', 'The folder under steamapps/common, for example "Stellaris".'],
  ['install_marker', 'Folder that proves it is the game', 'A folder inside the install, for example "common" or "game/common". Used to recognise the install when you point to it.'],
  ['content_dir', 'Base content folder', 'Where the game\'s own files live inside the install: "game" for most Paradox games, empty if they are straight in the install folder.'],
  ['load_file', 'Mod list file', 'The file in the Documents folder the game reads its mods from, usually dlc_load.json.', 'paradox'],
  ['load_style', 'How mods are listed', '"descriptor" = mod/ugc_<id>.mod files; "path" = folder paths in the list; "enabled_paths" = {"path": folder} entries under enabledMods (Victoria 3).', 'paradox'],
  ['def_dirs', 'Folders to check for conflicts', 'Script folders inside a mod where two mods can clash, comma separated.', 'paradox'],
  ['vanilla_only', 'Base game folders to compare', 'Optional. Only these folders of the base game are compared with mods (comma separated). Empty = all.', 'paradox'],
  ['seed_mods', 'Modules every playset starts with', 'Comma separated module ids.', 'modules'],
  ['exe_rel', 'Game executable', 'Inside the install folder, for example bin/Win64_Shipping_Client/Game.exe.', 'modules'],
  ['launch_prefix', 'Arguments before the module list', 'For example /singleplayer.', 'modules'],
];
function openGameDialog(editId) {
  const d = $('dlg'), def = editId ? GI.custom_games[editId] : null, T = GI.game_templates;
  d.className = 'wide gform';
  d.innerHTML = `<div class="st-head"><h2>${def ? 'Edit ' + esc(def.name) : 'Add a game'} <span class="b warn">beta</span></h2>
      <span class="mut">For games that work like Paradox\'s or like Bannerlord. Nothing here is checked against a real install.</span></div>
    <div class="st-form">
      <div class="card">
        ${def ? '' : `<div><label class="fld" for="gf-tpl">Start from<span class="hint">Fills in the fields below. Check them against your game.</span></label>
          <select id="gf-tpl">${T.map((t, i) => `<option value="${i}">${esc(t.label)}</option>`).join('')}</select></div>`}
        <div><label class="fld" for="gf-kind">Type of game<span class="hint">"paradox": mods are listed in a file in the game\'s Documents folder. "modules": Bannerlord style, mods are module folders and the game is started with the list.</span></label>
        <select id="gf-kind"><option value="paradox">Paradox style (mod list file)</option><option value="modules">Bannerlord style (modules)</option></select></div>
        ${GAME_FORM.map(([k, l, h, only]) => `<div data-only="${only || ''}"><label class="fld" for="gf-${k}">${esc(l)}<span class="hint">${esc(h)}</span></label><input type="text" id="gf-${k}"></div>`).join('')}
        <div><label class="fld" for="gf-accent">Colour<span class="hint">The accent colour of the app for this game.</span></label>
        <input type="color" id="gf-accent" value="#8fa8d0"></div>
        <p class="warn" id="gf-msg"></p>
      </div></div>
    <div class="st-foot"><span class="mut">The game\'s folders are chosen afterwards under Settings &gt; Game and Storage. The game\'s own files are never changed by this form.</span><span><button id="gf-cancel">Cancel</button> <button id="gf-save" class="pri">${def ? 'Save' : 'Add game'}</button></span></div>`;
  const fill = v => {
    $('gf-kind').value = v.kind || 'paradox';
    GAME_FORM.forEach(([k]) => { $('gf-' + k).value = v[k] == null ? '' : v[k]; });
    $('gf-accent').value = v.accent || '#8fa8d0';
    show();
  };
  const show = () => d.querySelectorAll('[data-only]').forEach(x => { x.hidden = !!x.dataset.only && x.dataset.only !== $('gf-kind').value; });
  $('gf-kind').onchange = show;
  if (def) fill(def); else { fill(T[0]); $('gf-tpl').onchange = () => fill(T[+$('gf-tpl').value]); }
  $('gf-cancel').onclick = () => d.close();
  $('gf-save').onclick = guard(async () => {
    const game = {kind: $('gf-kind').value, accent: $('gf-accent').value};
    GAME_FORM.forEach(([k, , , only]) => { if (!only || only === game.kind) game[k] = $('gf-' + k).value; });
    $('gf-msg').textContent = '';
    let r;
    try { r = await app('custom-games', {game, ...(def ? {id: editId} : {})}); } catch (e) { $('gf-msg').textContent = e.message; return; }
    d.close(); await adoptGames(r);
    if (def) { await useGame(editId, true); } else { await useGame(r.id, true); toast('Added. Set its folders under Settings, then use "Check this game".'); }
  });
  d.showModal();
}
$('game').onchange = guard(async () => {
  if ($('game').value === ADD_GAME) { $('game').value = G; return openGameDialog(); }
  await useGame($('game').value, true);
});
window.addEventListener('hashchange', () => { const w = location.hash.slice(1); if (GI && w !== G && GI.games.some(g => g.id === w)) useGame(w, true).catch(e => fail(e, 'hash')); });
document.addEventListener('input', e => { const f = e.target.closest && e.target.closest('[data-rnwf]'); if (f) RWF[f.dataset.rnwf] = f.value;
  const g = e.target.closest && e.target.closest('[data-rnwset]'); if (g) RWF.set[g.dataset.rnwset] = g.value; });
document.addEventListener('change', e => { if (e.target.dataset && e.target.dataset.rnwf === 'preset' && tab === 'rnw') render(); });   // the wall settings belong to the Wall type only
setInterval(() => { fetch('/api/ping').catch(() => {}); }, 5000);   // "this page is open": lets the app end after its window was closed (see watch_window)
(async () => {
  try {   // ask for the logo of the game most likely to open while the game list is still on its way
    const early = location.hash.slice(1) || localStorage.getItem('mm-game') || '';
    if (/^[A-Za-z0-9_.-]{1,64}$/.test(early)) setLogo(early);
  } catch (e) { /* storage may be blocked */ }
  bootSay('Finding your games…');
  GI = await app('games');
  bootSay('Reading your mods…');
  $('ver').innerHTML = 'v' + esc(GI.version) + (GI.build ? `<br><b class="nightlybuild" title="A nightly build of the next version. Settings > App &amp; updates shows how to go back to a release.">NIGHTLY BUILD ${esc(GI.build)}</b>` : '');
  fillGames();
  let want = location.hash.slice(1);
  try { want = want || localStorage.getItem('mm-game') || ''; } catch (e) { /* ignore */ }
  want = GI.games.some(g => g.id === want) ? want : (GI.games.some(g => g.id === GI.last_game) ? GI.last_game : GI.games[0].id);
  navStart();
  await useGame(want, true);
  bootSay('Ready');
  bootDone();
  askShortcut();
})().catch(e => { bootDone(); fail(e, 'startup'); });

// Once, at start-up: offer a desktop icon that starts this copy (Windows; not asked again after either answer)
function askShortcut() {
  const sc = GI.shortcut;
  if (!sc || !sc.supported || sc.exists || GI.settings.shortcut_asked) return;
  const d = $('dlg');
  if (d.open) { d.addEventListener('close', () => setTimeout(askShortcut, 300), {once: true}); return; }   // after the setup dialog
  d.className = 'mid';
  d.innerHTML = `<h2 style="margin-top:0">Desktop icon?</h2>
    <p>Make an icon for Ronin Mod Manager on your desktop, so you can start it from there? It starts this copy of the app.</p>
    <p class="mut">You can make it later in Settings &gt; App &amp; updates. This is only asked once.</p>
    <div class="dlg-btns"><button id="sc-no">No thanks</button><button id="sc-yes" class="pri">Make the desktop icon</button></div>`;
  d.showModal();
  const answer = make => guard(async () => {
    d.close();
    GI.shortcut = await app('desktop-shortcut', {make});
    GI.settings.shortcut_asked = true;
    if (make) toast('Made "Ronin Mod Manager" on your desktop.');
  });
  $('sc-yes').onclick = answer(true);
  $('sc-no').onclick = answer(false);
}
