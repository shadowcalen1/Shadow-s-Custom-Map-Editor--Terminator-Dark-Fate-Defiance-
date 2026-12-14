"use strict";
// Script editor (📄5.2g §5, phase 3): Script mode's screen. Left column (Trigger Graph, triggers, variables), the graph in the
// middle (script_graph.js) with its floating bar, the problems strip under it and View map below that, properties on the right.
// Edits change SC.M (the model of script/model.py) and are saved to /api/v2/script?config= a moment later; the answer carries the check.

const scEl = id => document.getElementById(id);
const scCustom = () => (S.GP ? S.GP.configs : []).filter(c => c.mode === 'custom');
const scOK = r => r && !r.error;
async function scReq(url, opts) { try { const r = await fetch(url, opts); const j = await r.json().catch(() => ({})); return r.ok ? j : {error: j.error || ('error ' + r.status)}; } catch (e) { return {error: 'The editor server is not answering'}; } }

// ---------- entering and leaving Script mode ----------
function scBuildDom() {
  if (scEl('script')) return;
  const el = document.createElement('div'); el.id = 'script';
  el.innerHTML = `<aside id="scLeft"></aside>
    <section id="scMid"><div id="scGraphWrap"><canvas id="sgCv" tabindex="0" aria-label="Script graph"></canvas><div id="scCrumb"></div><div id="scBar"></div><div id="scTestBar" hidden></div><div id="scEmpty" hidden></div><div id="scMsg" hidden></div><div id="scPop" hidden></div></div>
      <div id="scStrip"></div><div id="scMapPane" hidden></div></section>
    <aside id="scSide"></aside>`;
  document.body.insertBefore(el, scEl('menu'));
  sgWire(scEl('sgCv'));
  new ResizeObserver(() => { if (SC.on) { sgRender(); if (SC.mapOn) app.render(); } }).observe(scEl('scMid'));
}
app.scriptEnter = async function () {
  scBuildDom(); SC.on = true; document.body.classList.add('scr');
  if (!S.GP) await loadGP();
  const cs = scCustom(); if (!SC.cfg || !cs.some(c => c.id === SC.cfg)) SC.cfg = (cs.find(c => c.id === S.cfgSel) || cs[0] || {}).id || null;
  if (!SC.CAT) { const c = await scReq('/api/v2/script/catalogue'); SC.CAT = c && !c.missing && !c.error ? c : null; SC.E = SC.CAT ? SC.CAT.entries : {}; }
  if (SC.cfg && (!SC.M || SC.mFor !== SC.cfg)) await scLoad(SC.cfg); else scAll();
  scMapPlace();
};
app.scriptLeave = function () {
  if (!SC.on) return; scSaveNow(); SC.on = false; SC.testing = false; document.body.classList.remove('scr');
  if (SC.mapOn) { const w = scEl('wrap'); scEl('main').insertBefore(w, scEl('side')); } app.render();
};
async function scLoad(cid) {
  SC.loading = true; SC.err = ''; scAll();
  const [M, I] = await Promise.all([scReq('/api/v2/script?config=' + encodeURIComponent(cid)), scReq('/api/v2/script/info?config=' + encodeURIComponent(cid))]);
  SC.loading = false; if (M.error) { SC.err = M.error; SC.M = null; scAll(); return; }
  SC.ver = M._version; delete M._version;
  SC.M = M; SC.mFor = cid; SC.info = scOK(I) ? I : null; SC.undo = []; SC.redo = []; SC.sel = new Set(); SC.view = 'tg'; SC.cams = {}; SC.testing = false; SC.T = null;
  if (!M.tgraph.laid) { tgLayout(); SC.dirty = true; clearTimeout(SC.saveT); SC.saveT = setTimeout(scSaveNow, 1500); }   // the first opening lays the graph out (kept with the script)
  const P = await scReq('/api/v2/script/check?config=' + encodeURIComponent(cid)); SC.problems = scOK(P) ? P.problems : [];
  const MS = await scReq('/api/v2/script/messages'); SC.MSG = scOK(MS) ? MS : {prefix: '', messages: [], objectives: [], dialogs: []};
  sgBuild(); sgFit(); if (sgCam().z < 0.55) sgHome(); scAll();
}
// an assistant (MCP) or another page changed the script file: show it as it is now, keeping the view
async function scReload() {
  if (!SC.mFor) return; const M = await scReq('/api/v2/script?config=' + encodeURIComponent(SC.mFor)); if (M.error) return;
  SC.ver = M._version; delete M._version; SC.M = M; SC.dirty = false;
  if (SC.view !== 'tg' && !trigById(SC.view)) SC.view = 'tg';
  SC.sel = new Set([...SC.sel].filter(k => !k.startsWith('n:') || SC.M.triggers.some(t => 'n:' + t.id === k) || SC.M.tgraph.nodes.some(n => 'n:' + n.id === k)));
  const P = await scReq('/api/v2/script/check?config=' + encodeURIComponent(SC.mFor)); if (P.problems) SC.problems = P.problems;
  const MS = await scReq('/api/v2/script/messages'); if (!MS.error) SC.MSG = MS;
  if (SC.testing) { SC.T = scTestFresh(); scTestSettle(); }
  sgBuild(); scAll();
}
setInterval(async () => {
  if (!SC.on || !SC.mFor || SC.dirty || SC.saving || SG.drag) return;
  const v = await scReq('/api/v2/script/version?config=' + encodeURIComponent(SC.mFor));
  if (v.version && SC.ver && v.version !== SC.ver && !SC.dirty && !SC.saving) await scReload();
}, 2000);
function scAll() { scLeft(); scSide(); scStrip(); scBar(); scCrumb(); scEmptyState(); if (S.tool === 'messages') scMsgView(); sgRender(); }

// row 2: the tools are Triggers and Messages (MODES); on the right, which Custom configuration's script this is
app.scriptRow2 = function () {
  const cs = scCustom(); if (!cs.length) return '';
  return `<span class="tsep"></span><label class="scFor">Script for <select class="fld" id="scFor">${cs.map(c => `<option value="${c.id}" ${c.id === SC.cfg ? 'selected' : ''}>${esc(c.name || c.id)}</option>`).join('')}</select></label>
    <span id="scSave" class="mut" style="margin-left:8px;font-size:12px">${SC.saving ? 'saving…' : SC.dirty ? 'not saved yet' : SC.M ? 'saved' : ''}</span>`;
};
app.scriptRow2Wire = function () { const s = scEl('scFor'); if (s) s.onchange = async () => { await scSaveNow(); SC.cfg = s.value; await scLoad(SC.cfg); }; };
app.scriptTool = function (t) { if (!SC.on) return; scEl('scMsg').hidden = t !== 'messages'; scEl('sgCv').style.visibility = t === 'messages' ? 'hidden' : ''; scAll(); };

function scEmptyState() {
  const e = scEl('scEmpty'); if (!e) return; let h = '';
  if (!scCustom().length) h = `<h2>No Custom configuration yet</h2><p>A script belongs to a Custom configuration: a map built from scratch, or a stock map whose script fits no standard mode.</p>
    <p>Make one in Gameplay › Configurations (mode: Custom), then come back here.</p><button class="btn go" id="scGoCfg">Open Configurations</button>`;
  else if (!SC.CAT) h = `<h2>The script catalogue is not made yet</h2><p>The editor reads the game's actions and conditions, with their descriptions, from your game files once.</p><button class="btn go" id="scMakeCat">Make the script catalogue</button><div id="scCatLog" class="mut"></div>`;
  else if (SC.loading) h = `<h2>Reading the script…</h2>`;
  else if (SC.err) h = `<h2>The script could not be read</h2><p class="err">${esc(SC.err)}</p>`;
  e.innerHTML = h; e.hidden = !h;
  if (scEl('scGoCfg')) scEl('scGoCfg').onclick = () => app.setTool('configs');
  if (scEl('scMakeCat')) scEl('scMakeCat').onclick = async () => { const r = await scReq('/api/v2/script/catalogue/build', {method: 'POST'}); if (r.error) { flash(r.error); return; }
    for (;;) { const j = await scReq('/api/job'); const lg = scEl('scCatLog'); if (lg) lg.textContent = (j.log || '').split('\n').slice(-3).join(' · '); if (j.state !== 'running') break; await new Promise(r_ => setTimeout(r_, 800)); }
    const c = await scReq('/api/v2/script/catalogue'); SC.CAT = c && !c.missing && !c.error ? c : null; SC.E = SC.CAT ? SC.CAT.entries : {}; if (SC.cfg) await scLoad(SC.cfg); else scAll(); };
}

// ---------- saving, undo ----------
function scSnap() { if (!SC.M) return; SC.undo.push(JSON.stringify(SC.M)); if (SC.undo.length > 80) SC.undo.shift(); SC.redo.length = 0; }
function scChanged(rebuild) {
  SC.dirty = true; if (rebuild !== false) sgBuild(); sgRender(); clearTimeout(SC.saveT); SC.saveT = setTimeout(scSaveNow, 700); scSaveLabel();
  if (rebuild !== 'pos') { scLeft(); scSide(); }
}
function scSaveLabel() { const s = scEl('scSave'); if (s) s.textContent = SC.saving ? 'saving…' : SC.dirty ? 'not saved yet' : 'saved'; }
async function scSaveNow() {
  clearTimeout(SC.saveT); if (!SC.M || !SC.dirty || !SC.mFor) return; if (SC.saving) { SC.saveT = setTimeout(scSaveNow, 300); return; }
  SC.saving = true; SC.dirty = false; scSaveLabel();
  const r = await scReq('/api/v2/script?config=' + encodeURIComponent(SC.mFor) + '&base=' + encodeURIComponent(SC.ver || ''), {method: 'PUT', body: JSON.stringify(SC.M)});
  SC.saving = false;
  if (r.error && /changed elsewhere/.test(r.error)) { flash('The script was changed elsewhere (an AI assistant?): it is shown as it is now; your last change was not kept'); await scReload(); scSaveLabel(); return; }
  if (r.error) { SC.dirty = true; flash('The script was not saved: ' + r.error); } else { SC.problems = r.problems || []; SC.ver = r.version || SC.ver; scStrip(); }
  scSaveLabel();
}
function scUndo(redo) { const from = redo ? SC.redo : SC.undo, to = redo ? SC.undo : SC.redo; if (!from.length) return; to.push(JSON.stringify(SC.M)); SC.M = JSON.parse(from.pop());
  if (SC.view !== 'tg' && !trigById(SC.view)) SC.view = 'tg'; SC.sel = new Set(); scChanged(); scCrumb(); scBar(); }
window.addEventListener('beforeunload', () => { if (SC.dirty && SC.M && SC.mFor) navigator.sendBeacon && fetch('/api/v2/script?config=' + encodeURIComponent(SC.mFor), {method: 'PUT', body: JSON.stringify(SC.M), keepalive: true}); });

// positions of moved nodes back into the model
function scSetPos(d) {
  if (d.kind === 'group') { const ms = d.ref.members.map(trigById).filter(Boolean), x0 = Math.min(...ms.map(t => t.x || 0)), y0 = Math.min(...ms.map(t => t.y || 0)), dx = d.x - x0, dy = d.y - y0;
    for (const t of ms) { t.x = (t.x || 0) + dx; t.y = (t.y || 0) + dy; } for (const n of SC.M.tgraph.nodes) if (d.ref.members.includes(n.owner) && !n.race) { n.x = (n.x || 0) + dx; n.y = (n.y || 0) + dy; } return; }
  if (d.kind === 'frame') return;
  if (VERT() && (d.kind !== 'comment' || true)) { d.ref.vx = d.x; d.ref.vy = d.y; return; }
  d.ref.x = d.x; d.ref.y = d.y;
}

// ---------- the view: Trigger Graph or one trigger's graph ----------
function scOpen(tid, nodeId) {
  if (S.tool === 'messages') app.setTool('triggers');
  SC.view = tid || 'tg'; SC.sel = new Set(nodeId ? ['n:' + nodeId] : []); sgBuild();
  const c = sgCam(); if (c.fresh) { sgFit(); if (c.z < 0.55) sgHome(); }
  if (nodeId && SG.by[nodeId]) sgCentre(SG.by[nodeId]);
  if (SC.testing && SC.view !== 'tg') scTestTr(); scAll();
}
function scCrumb() { const el = scEl('scCrumb'); if (!el) return; if (!SC.M || S.tool === 'messages') { el.innerHTML = ''; return; }
  const t = SC.view !== 'tg' && trigById(SC.view);
  el.innerHTML = `<button class="lnk" data-v="tg">Trigger Graph</button>${t ? ` › <b>${esc(t.name)}</b> <span class="dim">${esc(badge(t) || 'once')}</span>` : ''}`;
  el.querySelectorAll('[data-v]').forEach(b => b.onclick = () => scOpen(null)); }

// ---------- left column ----------
function scLeft() {
  const el = scEl('scLeft'); if (!el) return; const M = SC.M;
  if (!M) { el.innerHTML = ''; return; }
  const q = (SC.q || '').toLowerCase(), many = M.triggers.length > 30, inG = {};
  for (const G of M.tgraph.groups || []) for (const m of G.members) inG[m] = G;
  const prob = {}; for (const p of SC.problems) if (p.trigger) prob[p.trigger] = Math.max(prob[p.trigger] || 0, p.level === 'error' ? 2 : 1);
  const row = t => `<button class="scT${SC.view === t.id ? ' on' : ''}${SC.sel.has('n:' + t.id) && SC.view === 'tg' ? ' sel' : ''}" data-t="${t.id}"><span class="nm">${esc(t.name)}</span>${prob[t.id] ? `<span class="${prob[t.id] === 2 ? 'err' : 'warn'}">●</span>` : ''}<span class="bd">${esc(badge(t))}</span></button>`;
  let list = '', shownN = 0;
  const done = new Set();
  for (const t of M.triggers) {
    if (q && !t.name.toLowerCase().includes(q)) continue;
    const G = inG[t.id];
    if (G && !q) { if (done.has(G.id)) continue; done.add(G.id); const open = SC.gq[G.id];
      list += `<button class="scG" data-g="${G.id}">${open ? '▾' : '▸'} ${esc(G.name)} <span class="dim">${G.members.length}</span></button>`;
      if (open) list += `<div class="scGm">${G.members.map(trigById).filter(Boolean).map(row).join('')}</div>`; shownN++; continue; }
    list += row(t); shownN++;
  }
  const vars = M.variables || [], mis = vars.filter(v => v.scope !== 'game'), game = vars.filter(v => v.scope === 'game');
  const vrow = v => `<button class="scV${SC.sel.has('v:' + v.name) ? ' sel' : ''}" data-v="${esc(v.name)}"><span class="nm">${esc(v.name)}</span><span class="dim">${esc(v.type)} · ${esc(xmlDec(v.default))}</span></button>`;
  el.innerHTML = `<section><button class="scTop${SC.view === 'tg' && S.tool !== 'messages' ? ' on' : ''}" id="scTG">Trigger Graph</button></section>
    <section class="grow"><h3>Triggers <span class="dim">${M.triggers.length}</span><button class="add" id="scAddT" title="New trigger">+</button></h3>
      ${many || q ? `<input class="fld" id="scQ" placeholder="Find a trigger" value="${esc(SC.q || '')}">` : ''}
      <div class="scList">${list || '<div class="dim">No triggers match.</div>'}</div></section>
    <section><h3>Variables <span class="dim">${vars.length}</span><button class="add" id="scAddV" title="New variable">+</button></h3>
      <div class="scList short">${mis.length ? '<div class="sub">Mission</div>' + mis.map(vrow).join('') : ''}
      ${game.length ? `<button class="scG" data-gv="1">${SC.gvOpen ? '▾' : '▸'} Game (g_*) <span class="dim">${game.length}</span></button>${SC.gvOpen ? game.map(vrow).join('') : ''}` : ''}
      ${!vars.length ? '<div class="dim">None yet.</div>' : ''}</div></section>`;
  scEl('scTG').onclick = () => scOpen(null);
  el.querySelectorAll('[data-t]').forEach(b => { b.onclick = () => { if (SC.view === 'tg') { SC.sel = new Set(['n:' + b.dataset.t]); const d = SG.by[b.dataset.t] || SG.by['@' + b.dataset.t]; if (d) sgCentre(d); scAll(); } else scOpen(b.dataset.t); };
    b.ondblclick = () => scOpen(b.dataset.t); });
  el.querySelectorAll('[data-g]').forEach(b => b.onclick = () => { SC.gq[b.dataset.g] = !SC.gq[b.dataset.g]; scLeft(); });
  el.querySelectorAll('[data-gv]').forEach(b => b.onclick = () => { SC.gvOpen = !SC.gvOpen; scLeft(); });
  el.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { SC.sel = new Set(['v:' + b.dataset.v]); scSide(); scLeft(); sgRender(); });
  const qi = scEl('scQ'); if (qi) { qi.oninput = () => { SC.q = qi.value; const p = qi.selectionStart; scLeft(); const q2 = scEl('scQ'); if (q2) { q2.focus(); q2.setSelectionRange(p, p); } }; }
  scEl('scAddT').onclick = () => scNewTrigger();
  scEl('scAddV').onclick = () => scNewVariable();
}

// ---------- problems strip ----------
function scStrip() {
  const el = scEl('scStrip'); if (!el) return; if (!SC.M) { el.innerHTML = ''; return; }
  const P = SC.problems || [], ne = P.filter(p => p.level === 'error').length, nn = P.length - ne;
  el.innerHTML = `<div class="hd"><button class="lnk" id="scStripT">${SC.stripOpen ? '▾' : '▸'} Problems</button> <span class="${ne ? 'err' : 'ok'}">${ne ? ne + ' error' + (ne > 1 ? 's' : '') + ' (export stops)' : 'no errors'}</span> · <span class="mut">${nn} note${nn === 1 ? '' : 's'}</span>
    <span class="grow"></span><span class="dim">${SC.saving ? 'checking…' : ''}</span></div>` +
    (SC.stripOpen ? `<div class="ls">${P.map((p, i) => { const t = trigById(p.trigger); return `<button class="pr ${p.level}" data-i="${i}"><b>${p.level === 'error' ? '✖' : 'i'}</b> ${t && !String(p.text).startsWith(t.name) ? `<span class="tn">${esc(t.name)}</span> ` : ''}${esc(p.text)}</button>`; }).join('') || '<div class="dim" style="padding:4px 8px">Nothing to report.</div>'}</div>` : '');
  scEl('scStripT').onclick = () => { SC.stripOpen = !SC.stripOpen; scStrip(); sgRender(); };
  el.querySelectorAll('[data-i]').forEach(b => b.onclick = () => { const p = P[+b.dataset.i]; if (!p.trigger) return;
    if (p.node && p.node !== p.trigger && SC.M.graphs[p.trigger] && SC.M.graphs[p.trigger].nodes.some(n => n.id === p.node)) scOpen(p.trigger, p.node);
    else { scOpen(null); SC.sel = new Set(['n:' + (p.node && SG.by[p.node] ? p.node : p.trigger)]); const d = SG.by[p.node] || SG.by[p.trigger] || SG.by['@' + p.trigger]; if (d) sgCentre(d); scAll(); } });
}

// ---------- the floating bar ----------
function scBar() {
  const el = scEl('scBar'); if (!el) return; if (!SC.M || S.tool === 'messages') { el.innerHTML = ''; return; }
  const tg = SC.view === 'tg';
  el.innerHTML = `<button class="btn sm go" id="sbAdd" title="Add a node (Tab)">+ Add node</button>` +
    (tg ? `<button class="btn sm" id="sbCond" title="Add a condition">Condition</button>` : `<button class="btn sm" id="sbAct" title="Add one of the game's actions">Action</button><button class="btn sm" id="sbFlow">Flow ▾</button>`) +
    `<button class="btn sm" id="sbLogic">Logic ▾</button><button class="btn sm" id="sbVar" title="${tg ? 'A variable as true/false, or a compare' : 'Set a variable'}">Variable</button><button class="btn sm" id="sbCom" title="A comment box">Comment</button>
    <span class="bsep"></span>${tg ? '' : `<button class="btn sm${SC.vert ? ' on' : ''}" id="sbVert" title="Lay trigger graphs out top to bottom (on) or left to right (off); each keeps its own arrangement">Vertical</button>`}<button class="btn sm" id="sbArr" title="Lay the graph out again">Arrange</button><button class="btn sm" id="sbFit" title="Fit the graph (F)">Fit</button>
    <button class="btn sm${SC.mapOn ? ' on' : ''}" id="sbMap" title="Show the map below the graph (M)">View map</button><button class="btn sm${SC.testing ? ' on' : ''}" id="sbTest" title="Try the logic by hand">Test logic</button>`;
  const at = () => { const cv = sgCv(); return S2G(cv.clientWidth / 2 - 100, cv.clientHeight / 2 - 40); };
  scEl('sbAdd').onclick = e => scAddPopup(e.clientX, e.clientY + 20, at());
  if (tg) scEl('sbCond').onclick = e => scAddPopup(e.clientX, e.clientY + 20, at(), null, 'condition');
  else { scEl('sbAct').onclick = e => scAddPopup(e.clientX, e.clientY + 20, at(), null, 'action');
    scEl('sbFlow').onclick = e => scMenu(e.target, [['Branch', 'branch'], ['Random', 'random'], ['Switch', 'cases'], ['Choice', 'choice'], ['Wait', 'wait'], ['Wait until', 'waituntil'], ['Loop N times', 'loop'], ['Loop while', 'loopw'], ['Objective', 'objective'], ['Signal', 'signal'], ['End', 'end'], ['Victory', 'victory'], ['Defeat', 'defeat'], ['Side wins', 'sidewins']], k => scAddKind(k, at())); }
  scEl('sbLogic').onclick = e => scMenu(e.target, ['AND', 'OR', 'NOT', 'NAND', 'NOR', 'XOR', 'XNOR', ['First of', 'FIRST'], ['Latch', 'LATCH']].map(o => Array.isArray(o) ? o : [o, o]), op => scAddKind('logic:' + op, at()));
  scEl('sbVar').onclick = e => tg ? scMenu(e.target, [['Compare a variable', 'compare'], ['Variable is true', 'var'], ['Pulse (every N seconds)', 'pulse']], k => scAddKind(k, at())) : scAddKind('set', at());
  scEl('sbCom').onclick = () => scAddKind('comment', at());
  scEl('sbArr').onclick = () => { scSnap(); if (tg) tgLayout(); else (VERT() ? trLayoutV : trLayout)(graphOf(SC.view), true); scChanged(); sgFit(); sgRender(); };
  if (scEl('sbVert')) scEl('sbVert').onclick = () => { SC.vert = !SC.vert; try { localStorage.setItem('scVert', SC.vert ? '1' : '0'); } catch (e) {}
    for (const k of Object.keys(SC.cams)) if (k !== 'tg') delete SC.cams[k]; sgBuild(); sgFit(); if (sgCam().z < 0.55) sgHome(); scBar(); scSide(); sgRender(); if (SC.M.graphs[SC.view] && SC.M.graphs[SC.view].nodes.some(n => n.vx != null)) scChanged(false); };
  scEl('sbFit').onclick = () => { sgFit(); sgRender(); };
  scEl('sbMap').onclick = () => scToggleMap();
  scEl('sbTest').onclick = () => scToggleTest();
}
function scMenu(anchor, items, pick) {
  const p = scEl('scPop'), r = anchor.getBoundingClientRect(), m = scEl('scGraphWrap').getBoundingClientRect();
  p.innerHTML = `<div class="menu1">${items.map(([t, k]) => `<button data-k="${esc(k)}">${esc(t)}</button>`).join('')}</div>`; p.hidden = false;
  p.style.left = (r.left - m.left) + 'px'; p.style.top = (r.bottom - m.top + 4) + 'px';
  p.querySelectorAll('[data-k]').forEach(b => b.onclick = () => { scClosePop(); pick(b.dataset.k); });
}
function scClosePop() { const p = scEl('scPop'); if (p && !p.hidden) { p.hidden = true; p.innerHTML = ''; } }

// ---------- keyboard ----------
window.addEventListener('keydown', e => {
  if (!SC.on) return; const tg = e.target.tagName; if (tg === 'INPUT' || tg === 'SELECT' || tg === 'TEXTAREA') { if (e.key === 'Escape') e.target.blur(); return; }
  if (S.tool === 'messages') return;
  const k = e.key, ctrl = e.ctrlKey || e.metaKey;
  if (k === ' ') { SC.space = true; e.preventDefault(); return; }
  if (ctrl && k.toLowerCase() === 'z') { e.preventDefault(); scUndo(e.shiftKey); return; }
  if (ctrl && k.toLowerCase() === 'y') { e.preventDefault(); scUndo(true); return; }
  if (ctrl && k.toLowerCase() === 'c') { e.preventDefault(); scCopy(); return; }
  if (ctrl && k.toLowerCase() === 'v') { e.preventDefault(); scPaste(); return; }
  if (ctrl && k.toLowerCase() === 'd') { e.preventDefault(); scCopy(); scPaste(30); return; }
  if (ctrl && k.toLowerCase() === 'a') { e.preventDefault(); SC.sel = new Set(SG.N.filter(d => d.kind !== 'frame').map(d => 'n:' + d.id)); scSelChanged(); sgRender(); return; }
  if (k === 'Delete' || k === 'Backspace') { e.preventDefault(); scDelete(); return; }
  if (k === 'Tab') { e.preventDefault(); const cv = sgCv(), r = cv.getBoundingClientRect(); scAddPopup(r.left + SG.mouse[0], r.top + SG.mouse[1], SG.wmouse.slice()); return; }
  if (k.toLowerCase() === 'f') { const only = SC.sel.size ? SG.N.filter(d => SC.sel.has('n:' + d.id)) : null; sgFit(only && only.length ? only : null); sgRender(); return; }
  if (k.toLowerCase() === 'm') { scToggleMap(); return; }
  if (k === 'Escape') { if (!scEl('scPop').hidden) { scClosePop(); return; } if (SC.testing) { scToggleTest(); return; } if (SC.sel.size) { SC.sel = new Set(); scSelChanged(); sgRender(); return; } if (SC.view !== 'tg') scOpen(null); return; }
  if (k === 'Enter' && SC.sel.size === 1) { const id = [...SC.sel][0].slice(2); if (trigById(id) && SC.view === 'tg') scOpen(id); }
}, true);
window.addEventListener('keyup', e => { if (e.key === ' ') SC.space = false; });

// ---------- selection ----------
function scSelChanged() { scSide(); scLeft(); if (SC.mapOn) app.render(); }
function scSelNodes() { return [...SC.sel].filter(k => k.startsWith('n:')).map(k => SG.N.find(d => 'n:' + d.id === k)).filter(Boolean); }
