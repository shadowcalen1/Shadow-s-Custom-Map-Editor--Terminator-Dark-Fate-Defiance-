"use strict";
// Script editor (📄5.2g §5): the right panel (properties of what is selected, with the parameter pickers of 📄5.2j §3),
// Test logic (§5), the Messages menu, and View map (the map below the graph; a picker lights what fits and a click fills it).

// ---------- pickers: what a parameter of a given type can be ----------
function scVarNames() { return (SC.M.variables || []).map(v => v.name).concat((SC.CAT && SC.CAT.game_variables || []).map(v => typeof v === 'string' ? v : v.name)); }
function scOptions(p) {
  const T = (SC.CAT && SC.CAT.tables) || {}, X = (SC.CAT && SC.CAT.text) || {}, own = SC.MSG || {}, uniq = a => [...new Set(a.filter(Boolean))];
  const fromScript = re => { const s = new Set(); for (const G of Object.values(SC.M.graphs)) for (const n of G.nodes) for (const v of n.params || []) if (re.test(String(v))) s.add(xmlDec(v)); return [...s]; };
  switch (p.type) {
    case 'zone_name': return uniq(((SC.info && SC.info.zones) || []).concat(p.stock || []));
    case 'team_name': return uniq((T.teams || []).concat(p.stock || []));
    case 'variable_name': return p.hud ? ((SC.CAT && SC.CAT.hud_variables) || []) : scVarNames();
    case 'message_name': return uniq((own.messages || []).map(m => m.key).concat(X.messages || [], p.stock || []));
    case 'dialog_name': return uniq((own.dialogs || []).map(m => m.key).concat(X.dialogs || [], p.stock || []));
    case 'task_name': case 'tooltip_name': return uniq((own.objectives || []).map(m => m.key).concat(X.tasks || [], p.stock || []));
    case 'reinforcement_name': return uniq((T.reinforcements || []).concat(p.stock || []));
    case 'ammunition': return uniq((T.ammunition || []).concat(p.stock || []));
    case 'console_message': return uniq((T.console_messages || []).concat(p.stock || []));
    case 'airstrike': return uniq((T.airstrikes || []).concat(p.stock || []));
    case 'item': return uniq((T.items || []).concat(p.stock || []));
    case 'theme_name': return uniq((T.themes || []).concat(p.stock || []));
    case 'difficult_mode': return uniq((T.difficulty_modes || []).concat(p.stock || []));
    case 'icon_name': return uniq((T.icons || []).concat(p.stock || []));
    case 'trigger_name': return SC.M.triggers.map(t => t.name);
    default: return uniq(p.stock || []);
  }
}
const PICKABLE = new Set(['zone_name', 'zones', 'building_name', 'unit_name', 'decal_name']);
// For player (📄5.2g §12.7): actions with a multiplayer twin; the note says what the twin cannot carry
const SC_PLAYER = {a_setIcon: '', a_showMessage: 'The display-text switch is not sent for one player.', a_setCamera: 'The move time and easing are not sent for one player.',
  a_callReinforcement: '', a_addDelayedReinforcement: '', a_clearReinforcement: '', a_clearDelayedReinforcement: ''};
const SC_PLAYERS = [['player', 'Player 1'], ['player2', 'Player 2'], ['player3', 'Player 3'], ['player4', 'Player 4']];
function scPlayerName(p) { return (SC_PLAYERS.find(q => q[0] === p) || [p, p])[1]; }
function scPlayerField(n, plays) {
  return `<label class="f">For player<select class="fld" id="pPl"><option value="">Everyone</option>${SC_PLAYERS.map(([k, t]) => `<option value="${k}" ${n.player === k ? 'selected' : ''}>${t} (${k})</option>`).join('')}</select></label>` +
    (n.player ? `<div class="hint">Written as the game's multiplayer form of this action, for that seat only.${SC_PLAYER[n.action || 'a_setIcon'] ? ' ' + SC_PLAYER[n.action || 'a_setIcon'] : ''}${plays !== 'skirmish' ? ' The stock scripts use it in skirmish and co-op maps.' : ''}</div>` : ''); }
function scWirePlayer(n) { const e = scEl('pPl'); if (e) e.onchange = ev => { scSnap(); if (ev.target.value) n.player = ev.target.value; else delete n.player; scChanged(); scSide(); }; }
const SC_ICONS = [['attention', 'Attention (!)'], ['attack', 'Attack'], ['protect', 'Protect'], ['question', 'Question (?)'], ['explode', 'Destroy'], ['extraction', 'Extraction'], ['exit', 'Exit'], ['ammo', 'Ammunition']];
// a variable renamed: its uses follow (nodes' variable fields, parameters naming it or #it, expressions)
function scRenameVar(old, nw) {
  const re = new RegExp('(^|[^A-Za-z0-9_#])(#?)' + old.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![A-Za-z0-9_])', 'g'), fix = v => typeof v === 'string' ? xmlEnc(xmlDec(v).replace(re, (m, a, h) => a + h + nw)) : v;
  const each = n => { if (n.var === old) n.var = nw; if (n.params) n.params = n.params.map(fix); if (n.expr != null) n.expr = fix(n.expr); if (n.value != null && xmlDec(n.value) === old) n.value = nw; };
  for (const G of Object.values(SC.M.graphs)) (G.nodes || []).forEach(each); SC.M.tgraph.nodes.forEach(each);
}
function scParamField(e, i, val, id) {
  const p = (e && e.params && e.params[i]) || {type: 'text'}, label = paramLabel(e, i), v = xmlDec(val), unset = v === 'prm=?';
  let f;
  if (p.type === 'select' && p.choices) f = `<select class="fld" id="${id}" data-i="${i}">${unset ? '<option value="prm=?" selected>(not set)</option>' : ''}${p.choices.map(c => `<option ${c === v ? 'selected' : ''}>${esc(c)}</option>`).join('')}${!unset && !p.choices.includes(v) ? `<option selected>${esc(v)}</option>` : ''}</select>`;
  else { const opts = scOptions(e && e === SC.E.a_activateTriggerVariableAction && p.type === 'variable_name' ? Object.assign({hud: true}, p) : p); f = `<div class="pf"><input class="fld" id="${id}" data-i="${i}" list="${id}L" value="${unset ? '' : esc(v)}" placeholder="${esc(p.type.replace(/_/g, ' '))}${unset ? ' · not set' : ''}">${opts.length ? `<datalist id="${id}L">${opts.slice(0, 400).map(o => `<option value="${esc(o)}">`).join('')}</datalist>` : ''}${PICKABLE.has(p.type) && p.type === 'zone_name' ? `<button class="btn sm" data-pick="${i}" title="Pick a zone on the map">⌖</button>` : ''}</div>`; }
  const varNote = p.variable ? '<span class="dim" title="The game also takes a variable here: #name">· #variable</span>' : '';
  return `<label class="f">${esc(label)} <span class="dim">${esc(p.type)}</span> ${varNote}${f}</label>`;
}
function scWireParams(el, obj, key) {
  el.querySelectorAll('[data-i]').forEach(inp => { const i = +inp.dataset.i;
    inp.onchange = () => { scSnap(); const v = inp.value.trim(); obj[key][i] = v === '' ? 'prm=?' : xmlEnc(v); scChanged(); };
  });
  el.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => { SC.pick = {obj, key, i: +b.dataset.pick}; if (!SC.mapOn) scToggleMap(); else app.render(); flash('Click a zone on the map below (Esc cancels)'); scSide(); });
}

// ---------- the right panel ----------
function scSide() {
  const el = scEl('scSide'); if (!el) return; const M = SC.M;
  if (S.tool === 'messages') { scMsgSide(el); return; }
  if (!M) { el.innerHTML = `<h2>Script</h2><div class="hint">${SC.loading ? 'Reading…' : 'No script open.'}</div>`; return; }
  if (SC.testing) { el.innerHTML = scTestSide(); const b = scEl('tsRestart'); if (b) b.onclick = () => { SC.T = scTestFresh(); scTestSettle(); scAll(); }; return; }
  const keys = [...SC.sel];
  if (keys.length > 1) { el.innerHTML = `<h2>${keys.length} selected</h2><div class="hint">Drag to move them together; Delete removes them; Ctrl+C / Ctrl+V copies them (also into another trigger's graph).</div><button class="btn" id="pDel">Delete</button>`; scEl('pDel').onclick = scDelete; return; }
  if (!keys.length) { el.innerHTML = scOverview(); scWireOverview(el); return; }
  const k = keys[0];
  if (k.startsWith('v:')) { scVarPanel(el, k.slice(2)); return; }
  if (k.startsWith('w:')) { const w = SG.W.find(q => wireKey(q) === k); if (!w) { el.innerHTML = ''; return; }
    el.innerHTML = `<h2>Wire</h2><div>${esc(w.a.title)} · <b>${esc(w.op.label || w.op.pin)}</b> → ${esc(w.b.title)} · <b>${esc(w.ip.label || w.ip.pin)}</b></div>
      <div class="hint">${w.kind === 'moment' ? (w.ip.pin === 'stop' ? 'Switches the trigger off at that moment (and cuts a run short).' : 'Switches the trigger on at that moment (and on again after it has run).') : w.kind === 'bool' ? 'Carries true/false.' : w.kind === 'exec' ? 'The order the actions run in.' : 'Carries a condition into the node.'}${w.via ? ' It stands for a switch action in the source trigger\'s graph, where it sits.' : ''}</div>
      <button class="btn" id="pDel">Delete wire</button>`; scEl('pDel').onclick = scDelete; return; }
  const id = k.slice(2), d = SG.N.find(q => q.id === id);
  if (!d) { el.innerHTML = ''; return; }
  if (d.kind === 'trigger') { scTrigPanel(el, d.ref); return; }
  if (d.kind === 'group') { el.innerHTML = `<h2>${esc(d.ref.name)}</h2><div class="hint">A family of ${d.ref.members.length} triggers of the same shape, folded into one node. Double-click it to unfold; its triggers are edited one by one.</div><button class="btn" id="pUnf">Unfold</button>`; scEl('pUnf').onclick = () => scToggleGroup(d.ref); return; }
  if (d.kind === 'frame') { el.innerHTML = `<h2>${esc(d.ref.name)}</h2><div class="hint">A family of triggers, unfolded.</div><button class="btn" id="pF">Fold</button>`; scEl('pF').onclick = () => scToggleGroup(d.ref); return; }
  if (d.kind === 'comment') { el.innerHTML = `<h2>Comment</h2><label class="f">Title<input class="fld" id="pCT" value="${esc(d.ref.title || '')}"></label><label class="f">Colour<input type="color" id="pCC" value="${d.ref.color || '#3a4046'}"></label><div class="hint">Drag its title to move it with what is inside; drag its bottom-right corner to resize.</div><button class="btn" id="pDel">Delete</button>`;
    scEl('pCT').onchange = e => { scSnap(); d.ref.title = e.target.value; scChanged(); }; scEl('pCC').onchange = e => { scSnap(); d.ref.color = e.target.value; scChanged(); }; scEl('pDel').onclick = scDelete; return; }
  scNodePanel(el, d);
}
function scOverview() {
  const M = SC.M, t = SC.view !== 'tg' && trigById(SC.view), c = cfgById(SC.cfg) || {};
  if (t) return `<h2>${esc(t.name)}</h2><div class="hint">This trigger's graph: its actions run ${SC.vert ? 'top to bottom' : 'left to right'} from the start node (Vertical in the bar switches). A Branch sends the run on by True or False; Signal nodes become outputs on the trigger node, so other triggers can be switched on or off from there.</div>
    <div class="hint">Add a node: Tab, or drag from a pin into empty space. Delete removes; Ctrl+Z undoes. Space+drag or the middle mouse pans; the wheel zooms.</div><button class="btn" id="pTrig">Trigger settings</button>`;
  return `<h2>Trigger Graph</h2><div>${M.triggers.length} triggers · ${M.variables.length} variables · plays as ${c.plays_as === 'skirmish' ? 'Skirmish' : c.plays_as === 'campaign' ? 'Campaign mission' : 'Uprising sector battle'}</div>
    <div class="hint">Each trigger node is an event. White wires are switches: Start, Started, Finished and Signals switch triggers on (Listen) or off (Stop). Blue wires carry true/false from conditions and logic into Run when: a trigger runs when it is listening and its Run when holds.</div>
    <div class="hint">Double-click a trigger to open its graph. Tab adds a node; drag from a pin into empty space to add one already wired.</div>
    ${M.report && (M.report.left_out || []).length ? `<h3>From the import</h3><div class="hint">${M.report.left_out.length} switch${M.report.left_out.length > 1 ? 'es' : ''} to triggers the script lacks were left out (the game ignores them too):</div><div class="mut" style="font-size:12px">${M.report.left_out.slice(0, 8).map(esc).join('<br>')}</div>` : ''}`;
}
function scWireOverview(el) { const b = scEl('pTrig'); if (b) b.onclick = () => { const id = SC.view; scOpen(null); SC.sel = new Set(['n:' + id]); const d = SG.by[id]; if (d) sgCentre(d); scAll(); }; }

function scTrigPanel(el, t) {
  const M = SC.M, f = t.fires || {mode: 'once'}, p = t.pins || {}, startIds = M.tgraph.nodes.filter(n => n.kind === 'start').map(n => n.id);
  const atStart = M.tgraph.wires.some(w => w.to[0] === t.id && w.to[1] === 'listen' && startIds.includes(w.from[0]));
  const nameOf = id => { const x = trigById(id); if (x) return x.name; const n = M.tgraph.nodes.find(q => q.id === id); return n ? (n.kind === 'start' ? 'Start' : n.kind === 'condition' ? entryTitle(n.cond) : n.kind === 'logic' ? (n.op === 'FIRST' ? 'First of' : n.op) : n.kind) : id; };
  const ins = M.tgraph.wires.filter(w => w.to[0] === t.id && !w.race), outs = M.tgraph.wires.filter(w => w.from[0] === t.id && !w.race);
  const pinName = pin => pin.startsWith('sig:') ? ((sigNodes(t.id).find(s => 'sig:' + s.id === pin) || {}).name || 'signal') : {listen: 'Listen', run_when: 'Run when', stop: 'Stop', until: 'Until', started: 'Started', finished: 'Finished', listening: 'Listening'}[pin] || pin;
  const G = M.graphs[t.id] || {nodes: []}, nAct = G.nodes.filter(n => n.kind !== 'start' && n.kind !== 'switch').length, dup = M.triggers.filter(x => x.name === t.name).length > 1;
  el.innerHTML = `<h2>Trigger</h2><label class="f">Name<input class="fld" id="pName" value="${esc(t.name)}"></label>${dup ? '<div class="err" style="font-size:12px">Another trigger has this name.</div>' : ''}
    <div class="two"><label class="f">Fires<select class="fld" id="pFires"><option value="once" ${f.mode === 'once' ? 'selected' : ''}>Once</option><option value="times" ${f.mode === 'times' ? 'selected' : ''}>N times</option><option value="repeat" ${f.mode === 'repeat' ? 'selected' : ''}>Repeat</option></select></label>
    ${f.mode === 'times' ? `<label class="f">Times<input class="fld" id="pN" type="number" min="1" value="${f.n || 2}"></label>` : f.mode === 'repeat' ? `<label class="f">Delay between runs (s)<input class="fld" id="pDelay" type="number" min="0" value="${f.delay || 0}"></label>` : '<span></span>'}</div>
    <label class="chk"><input type="checkbox" id="pStart" ${atStart ? 'checked' : ''}> Listening at the start of the battle <span class="dim">(Start → Listen)</span></label>
    <h3>Pins</h3><div class="pins">${[['stop', 'Stop'], ['until', 'Until'], ['started', 'Started'], ['finished', 'Finished'], ['listening', 'Listening']].map(([k, n]) => `<label class="chk"><input type="checkbox" data-pin="${k}" ${p[k] ? 'checked' : ''}> ${n}</label>`).join('')}</div>
    <div class="hint">Listen and Run when are always there. Signals appear as outputs for each Signal node in the trigger's graph.</div>
    <h3>Wired</h3><div class="wl">${ins.map(w => `<div>← <b>${esc(pinName(w.to[1]))}</b> from ${esc(nameOf(w.from[0]))}${w.from[1] !== 'out' ? ' · ' + esc(pinName(w.from[1])) : ''}</div>`).join('') || '<div class="dim">Nothing comes in: it never runs.</div>'}
      ${outs.map(w => `<div>→ <b>${esc(pinName(w.from[1]))}</b> into ${esc(nameOf(w.to[0]))} · ${esc(pinName(w.to[1]))}</div>`).join('')}</div>
    <h3>Its graph</h3><div>${nAct} node${nAct === 1 ? '' : 's'}</div><div class="rowb"><button class="btn go" id="pOpen">Open graph</button><button class="btn" id="pDel">Delete trigger</button></div>
    ${t.attrs ? `<div class="dim" style="font-size:11px">From the stock script: guid ${esc(t.guid)}</div>` : ''}`;
  scEl('pName').onchange = e => { const v = e.target.value.trim(); if (!v) return; if (v.startsWith('ed_')) { flash('Names starting ed_ are kept for the editor\'s helpers'); return; } scSnap(); t.name = v; scChanged(); scCrumb(); };
  scEl('pFires').onchange = e => { scSnap(); t.fires = Object.assign({n: 1, delay: 0}, t.fires, {mode: e.target.value}); if (e.target.value === 'times' && (t.fires.n || 0) < 2) t.fires.n = 2; scChanged(); };
  if (scEl('pN')) scEl('pN').onchange = e => { scSnap(); t.fires.n = Math.max(1, +e.target.value || 1); scChanged(); };
  if (scEl('pDelay')) scEl('pDelay').onchange = e => { scSnap(); t.fires.delay = Math.max(0, +e.target.value || 0); scChanged(); };
  scEl('pStart').onchange = e => { scSnap(); if (e.target.checked) { let s = startIds[0]; if (!s) { s = scNewId('n', tgIds()); M.tgraph.nodes.push({id: s, kind: 'start', x: (t.x || 0) - 160, y: t.y || 0}); } M.tgraph.wires.push({from: [s, 'out'], to: [t.id, 'listen']}); }
    else M.tgraph.wires = M.tgraph.wires.filter(w => !(w.to[0] === t.id && w.to[1] === 'listen' && startIds.includes(w.from[0]))); scChanged(); };
  el.querySelectorAll('[data-pin]').forEach(c => c.onchange = () => { scSnap(); t.pins = Object.assign({}, t.pins, {[c.dataset.pin]: c.checked}); scChanged(); });
  scEl('pOpen').onclick = () => scOpen(t.id); scEl('pDel').onclick = scDelete;
}

function scNodePanel(el, d) {
  const n = d.ref, M = SC.M, tg = SC.view === 'tg';
  const vsel = (id, cur, filt) => `<select class="fld" id="${id}">${(M.variables || []).filter(filt || (() => true)).map(v => `<option ${v.name === cur ? 'selected' : ''}>${esc(v.name)}</option>`).join('')}${cur && !M.variables.some(v => v.name === cur) ? `<option selected>${esc(cur)}</option>` : ''}</select>`;
  let h = '', after = null;
  const del = `<div class="rowb"><button class="btn" id="pDel">Delete</button></div>`;
  if (n.kind === 'condition' || n.kind === 'action') {
    const nm = n.kind === 'action' ? n.action : n.cond, e = SC.E[nm], key = 'params';
    h = `<h2>${esc(entryTitle(nm))}</h2><div class="dim" style="font-size:12px">${esc(nm)} · ${esc((e && e.category) || 'not in the catalogue')}${e && e.untested ? ' · <span class="warn">untested</span>' : ''}</div>
      ${e ? `<div class="hint">${esc(e.text)}</div>` : '<div class="warn">This entry is not in the catalogue: its parameters are shown as written.</div>'}
      ${e && e.untested ? '<div class="hint warn">No stock script uses it in this kind of map, so how the game takes it here is not known.</div>' : ''}
      ${(n.params || []).map((v, i) => scParamField(e, i, v, 'pp' + i)).join('')}
      ${e && e.params && e.params.length !== (n.params || []).length ? `<div class="warn" style="font-size:12px">It has ${(n.params || []).length} parameters; the game expects ${e.params.length}.</div><button class="btn sm" id="pFix">Match the game's parameters</button>` : ''}
      ${n.kind === 'action' && n.action in SC_PLAYER && !tg ? scPlayerField(n, (cfgById(SC.cfg) || {}).plays_as) : ''}
      <label class="chk"><input type="checkbox" id="pDis" ${n.disabled ? 'checked' : ''}> Disabled <span class="dim">(kept in the file, skipped by the game)</span></label>` + del;
    after = () => { scWireParams(el, n, key); scWirePlayer(n); scEl('pDis').onchange = ev => { scSnap(); n.disabled = ev.target.checked; if (!n.disabled) delete n.disabled; scChanged(); };
      const fx = scEl('pFix'); if (fx) fx.onclick = () => { scSnap(); const want = scDefaults(e); n.params = want.map((v, i) => i < n.params.length ? n.params[i] : v); scChanged(); }; };
  } else if (n.kind === 'compare') {
    h = `<h2>Compare a variable</h2><label class="f">Variable${vsel('pVar', n.var)}</label><div class="two"><label class="f">Is<select class="fld" id="pOp">${['==', '!=', '>', '<', '>=', '<='].map(o => `<option ${o === (n.op || '==') ? 'selected' : ''}>${o}</option>`).join('')}</select></label>
      <label class="f">Value<input class="fld" id="pVal" value="${esc(xmlDec(n.value))}"></label></div><div class="hint">A number, true/false, text, or another variable's name.</div>` + del;
    after = () => { scEl('pVar').onchange = ev => { scSnap(); n.var = ev.target.value; scChanged(); }; scEl('pOp').onchange = ev => { scSnap(); n.op = ev.target.value; scChanged(); }; scEl('pVal').onchange = ev => { scSnap(); n.value = xmlEnc(ev.target.value); scChanged(); }; };
  } else if (n.kind === 'var') {
    h = `<h2>Variable is true</h2><label class="f">Variable${vsel('pVar', n.var)}</label><div class="hint">True while the variable holds true.</div>` + del;
    after = () => { scEl('pVar').onchange = ev => { scSnap(); n.var = ev.target.value; scChanged(); }; };
  } else if (n.kind === 'pulse') {
    h = `<h2>Pulse</h2><label class="f">Seconds<input class="fld" id="pSec" type="number" min="1" value="${esc(xmlDec(n.seconds))}"></label><div class="hint">True N seconds after the trigger it feeds is switched on, then N seconds after each of its runs ends (the game's trigger timer). It feeds one trigger only.</div>` + del;
    after = () => { scEl('pSec').onchange = ev => { scSnap(); n.seconds = String(Math.max(1, +ev.target.value || 1)); scChanged(); }; };
  } else if (n.kind === 'logic') {
    const fixed = n.op === 'NOT';
    h = `<h2>${n.op === 'FIRST' ? 'First of' : n.op === 'LATCH' ? 'Latch' : esc(n.op)}</h2>${n.race ? '<div class="hint">From the import: these triggers switch each other off, so whichever runs first wins. The switch-off wires are kept, hidden behind this node.</div>' : ''}
      <label class="f">Logic<select class="fld" id="pOp">${['AND', 'OR', 'NOT', 'NAND', 'NOR', 'XOR', 'XNOR', 'FIRST', 'LATCH'].map(o => `<option value="${o}" ${o === n.op ? 'selected' : ''}>${o === 'FIRST' ? 'First of' : o === 'LATCH' ? 'Latch' : o}</option>`).join('')}</select></label>
      ${fixed ? '' : `<label class="f">Inputs<input class="fld" id="pIn" type="number" min="1" max="12" value="${n.inputs || 2}"></label>`}
      <div class="hint">${{FIRST: 'Whichever input turns true first wins and stays; one output per input, so each tells its trigger that its input won.', LATCH: 'Once its input is true it stays true.', XOR: 'True when exactly one of two inputs is true.', XNOR: 'True when both are the same.'}[n.op] || ''}</div>` + del;
    after = () => { scEl('pOp').onchange = ev => { scSnap(); n.op = ev.target.value; if (n.op === 'NOT') n.inputs = 1; scChanged(); };
      const pi = scEl('pIn'); if (pi) pi.onchange = ev => { scSnap(); const k = Math.max(1, Math.min(12, +ev.target.value || 2)); n.inputs = k;
        if (tg) M.tgraph.wires = M.tgraph.wires.filter(w => !(w.to[0] === n.id && /^in\d+$/.test(w.to[1]) && +w.to[1].slice(2) > k)); scChanged(); }; };
  } else if (n.kind === 'start' && tg) {
    h = `<h2>Start</h2><div class="hint">A moment at the start of the battle. Wired into a trigger's Listen, the trigger is listening from the start.</div>` + del;
  } else if (n.kind === 'start') {
    const t = trigById(SC.view); h = `<h2>${esc(t ? t.name : '')}</h2><div class="hint">Where this trigger's run begins.</div><button class="btn" id="pTrig">Trigger settings</button>`; after = () => scWireOverview(el);
  } else if (n.kind === 'set') {
    const ex = n.expr != null;
    h = `<h2>Set variable</h2><label class="f">Variable${vsel('pVar', n.var)}</label><label class="f">How<select class="fld" id="pMode">${[['set', 'Set to'], ['increase', 'Add'], ['decrease', 'Subtract'], ['random', 'Random 0 to'], ['expr', 'Expression']].map(([k, t]) => `<option value="${k}" ${(ex ? 'expr' : n.mode || 'set') === k ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
      <label class="f">${ex ? 'Expression (the right side of var = …)' : 'Value'}<input class="fld" id="pVal" value="${esc(xmlDec(ex ? n.expr : n.value))}"></label><div class="hint">${ex ? 'Uses the game\'s calculate: + - * / and variable names.' : 'Random N gives 0 to N.'}</div>` + del;
    after = () => { scEl('pVar').onchange = ev => { scSnap(); n.var = ev.target.value; scChanged(); };
      scEl('pMode').onchange = ev => { scSnap(); if (ev.target.value === 'expr') { n.expr = n.expr || (n.var + '+1'); delete n.mode; delete n.value; } else { n.mode = ev.target.value; if (n.value == null) n.value = '1'; delete n.expr; } scChanged(); };
      scEl('pVal').onchange = ev => { scSnap(); if (n.expr != null) n.expr = xmlEnc(ev.target.value); else n.value = xmlEnc(ev.target.value); scChanged(); }; };
  } else if (n.kind === 'wait') {
    h = `<h2>Wait</h2><label class="f">Seconds<input class="fld" id="pSec" value="${esc(xmlDec(n.seconds))}"></label><div class="hint">A number, or #variable.</div>` + del;
    after = () => { scEl('pSec').onchange = ev => { scSnap(); n.seconds = xmlEnc(ev.target.value.trim() || '1'); scChanged(); }; };
  } else if (n.kind === 'waituntil') {
    h = `<h2>Wait until</h2><div class="hint">Wire a condition (green) into it. The rest of the chain runs once the condition holds (exported as a second trigger the chain switches on).</div>` + del;
  } else if (n.kind === 'loop') {
    h = `<h2>Loop</h2><label class="f">Kind<select class="fld" id="pMode"><option value="times" ${n.mode !== 'while' ? 'selected' : ''}>N times</option><option value="while" ${n.mode === 'while' ? 'selected' : ''}>While a condition holds</option></select></label>
      ${n.mode !== 'while' ? `<label class="f">Times<input class="fld" id="pN" type="number" min="1" value="${n.n || 3}"></label>` : '<div class="hint">Wire a condition (green) into it.</div>'}<div class="hint">Body runs each time round; Done carries on after.</div>` + del;
    after = () => { scEl('pMode').onchange = ev => { scSnap(); n.mode = ev.target.value; scChanged(); }; const pn = scEl('pN'); if (pn) pn.onchange = ev => { scSnap(); n.n = Math.max(1, +ev.target.value || 1); scChanged(); }; };
  } else if (n.kind === 'branch') {
    if (n.test) { h = `<h2>Branch</h2><div class="dim" style="font-size:12px">${esc(n.test)} (from the stock script)</div>` + (n.test === 'a_gotoIf' ? `<label class="f">If<input class="fld" id="pX" value="${esc(xmlDec((n.params || [])[0] || ''))}"></label><div class="hint">The game's expression: variables, numbers, == != > < >= <=, && and ||.</div>` : (n.params || []).map((v, i) => scParamField(SC.E[n.test], i, v, 'pp' + i)).join('')) + del;
      after = () => { const px = scEl('pX'); if (px) px.onchange = ev => { scSnap(); n.params[0] = xmlEnc(ev.target.value); scChanged(); }; else scWireParams(el, n, 'params'); }; }
    else h = `<h2>Branch</h2><div class="hint">Wire a condition (green) into it: compares, logic, or a condition the game can test mid-chain. True and False carry on from its right side.</div>` + del;
  } else if (n.kind === 'objective') {
    const own = (SC.MSG || {}).objectives || [], X = (SC.CAT && SC.CAT.text) || {}, o = own.find(q => q.key === n.key), ic = (n.icon || '').match(/objective_(primary|secondary)_(\w+)$/);
    h = `<h2>Objective</h2><label class="f">Do<select class="fld" id="pOM"><option value="show" ${n.mode !== 'hide' ? 'selected' : ''}>Show it</option><option value="hide" ${n.mode === 'hide' ? 'selected' : ''}>Hide it (done or no longer needed)</option></select></label>
      <label class="f">Objective <span class="dim">its text and description, from Messages</span><div class="pf"><input class="fld" id="pOK" list="pOKL" value="${esc(n.key || '')}" placeholder="an objective key"><datalist id="pOKL">${[...new Set(own.map(q => q.key).concat(X.tasks || []))].slice(0, 400).map(k => `<option value="${esc(k)}">`).join('')}</datalist></div></label>
      ${o ? `<div class="mut" style="font-size:12px">${esc(o.text || '')}${o.description ? ' · ' + esc(o.description) : ''}</div>` : n.key ? '<div class="dim" style="font-size:12px">Not one of this map\'s objectives: the game\'s own, or not written yet (Script › Messages).</div>' : ''}
      <div class="two"><label class="f">Marker on<select class="fld" id="pOT">${['zone', 'building', 'unit', 'group', 'group_member', 'unit_set'].map(k => `<option ${k === (n.target || 'zone') ? 'selected' : ''}>${k}</option>`).join('')}</select></label>
      <label class="f">Named<div class="pf"><input class="fld" id="pON" list="pONL" value="${esc(n.name || '')}">${(n.target || 'zone') === 'zone' ? `<datalist id="pONL">${((SC.info && SC.info.zones) || []).map(z => `<option value="${esc(z)}">`).join('')}</datalist><button class="btn sm" id="pOP" title="Pick a zone on the map">⌖</button>` : ''}</div></label></div>
      <div class="two"><label class="f">Icon<select class="fld" id="pOI">${SC_ICONS.map(([k, t]) => `<option value="${k}" ${ic && ic[2] === k ? 'selected' : ''}>${t}</option>`).join('')}${!ic && n.icon ? `<option value="" selected>${esc(n.icon)}</option>` : ''}</select></label>
      <label class="f">Kind<select class="fld" id="pOR">${[['Priority', 'Main'], ['Additional', 'Secondary'], ['None', 'Marker only']].map(([k, t]) => `<option value="${k}" ${k === (n.priority || 'Priority') ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
      <label class="chk"><input type="checkbox" id="pOS" ${n.marker !== false ? 'checked' : ''}> Signal the marker when it appears</label>
      ${scPlayerField(n, (cfgById(SC.cfg) || {}).plays_as)}
      <div class="hint">Written as the game's Set icon with the objective's text keys (key and key_task). An objective's timer, if it has one, is read by the condition "Objective timer ran out".</div>` + del;
    after = () => { const set = (f, v) => { scSnap(); n[f] = v; scChanged(); scSide(); };
      scEl('pOM').onchange = ev => set('mode', ev.target.value); scEl('pOK').onchange = ev => set('key', ev.target.value.trim()); scEl('pOT').onchange = ev => set('target', ev.target.value);
      scEl('pON').onchange = ev => set('name', ev.target.value.trim()); scEl('pOS').onchange = ev => set('marker', ev.target.checked);
      scEl('pOR').onchange = ev => { scSnap(); n.priority = ev.target.value; const m = (n.icon || '').match(/objective_(primary|secondary)_(\w+)$/); if (m) n.icon = `ui/pictures/trigger_pic/objective_${n.priority === 'Priority' ? 'primary' : 'secondary'}_${m[2]}`; scChanged(); scSide(); };
      scEl('pOI').onchange = ev => { if (!ev.target.value) return; set('icon', `ui/pictures/trigger_pic/objective_${(n.priority || 'Priority') === 'Priority' ? 'primary' : 'secondary'}_${ev.target.value}`); };
      const pk = scEl('pOP'); if (pk) pk.onclick = () => { SC.pick = {obj: n, field: 'name'}; if (!SC.mapOn) scToggleMap(); else app.render(); flash('Click a zone on the map below (Esc cancels)'); };
      scWirePlayer(n); };
  } else if (n.kind === 'random') {
    h = `<h2>Random</h2><label class="f">Outcomes<input class="fld" id="pRN" type="number" min="1" max="20" value="${n.n || 2}"></label>
      <div class="hint">The run carries on from one of the outputs, each equally likely. Written as a random number and a jump per outcome.</div>` + del;
    after = () => { scEl('pRN').onchange = ev => { scSnap(); const k = Math.max(1, Math.min(20, +ev.target.value || 2)); n.n = k; const G = graphOf(SC.view); G.exec = G.exec.filter(e => !(e.from[0] === n.id && /^c\d+$/.test(e.from[1]) && +e.from[1].slice(1) > k)); scChanged(); }; };
  } else if (n.kind === 'cases') {
    const v = M.variables.find(q => q.name === n.var);
    h = `<h2>Switch</h2><label class="f">On variable${vsel('pVar', n.var)}</label>
      <label class="f">Cases <span class="dim">one value per line</span><textarea class="fld" id="pCs" rows="${Math.max(3, (n.cases || []).length + 1)}">${esc((n.cases || []).map(xmlDec).join('\n'))}</textarea></label>
      <div class="hint">The run carries on from the first case the variable equals${v && v.type === 'string' ? ' (text, compared as written)' : ''}, or from Default when none does.</div>` + del;
    after = () => { scEl('pVar').onchange = ev => { scSnap(); n.var = ev.target.value; scChanged(); scSide(); };
      scEl('pCs').onchange = ev => { scSnap(); const cs = ev.target.value.split('\n').map(x => x.trim()).filter(Boolean); n.cases = cs.map(xmlEnc); const G = graphOf(SC.view);
        G.exec = G.exec.filter(e => !(e.from[0] === n.id && /^c\d+$/.test(e.from[1]) && +e.from[1].slice(1) > cs.length)); scChanged(); }; };
  } else if (n.kind === 'choice') {
    const own = (SC.MSG || {}).dialogs || [], X = (SC.CAT && SC.CAT.text) || {}, keys = [...new Set(own.map(q => q.key).concat(X.dialogs || []))];
    const dl = `<datalist id="pChL">${keys.slice(0, 400).map(k => `<option value="${esc(k)}">`).join('')}</datalist>`, plays = (cfgById(SC.cfg) || {}).plays_as;
    h = `<h2>Choice</h2><label class="f">Question <span class="dim">a dialog</span><input class="fld" id="pChQ" list="pChL" value="${esc(n.dialog || '')}" placeholder="dialog key"></label>${dl}
      <label class="f">Answers <span class="dim">one dialog key per line, in order</span><textarea class="fld" id="pChA" rows="${Math.max(3, (n.answers || []).length + 1)}">${esc((n.answers || []).join('\n'))}</textarea></label>
      <div class="hint">Shows the question with the answers to pick from; the run carries on from the picked answer's output. Each answer is a dialog of its own (its text is the answer), written in Script › Messages.</div>
      ${plays === 'skirmish' ? '<div class="hint warn">The stock battles ask questions in campaign and Uprising battles only: in a Skirmish it is untested.</div>' : ''}` + del;
    after = () => { scEl('pChQ').onchange = ev => { scSnap(); n.dialog = ev.target.value.trim(); scChanged(); };
      scEl('pChA').onchange = ev => { scSnap(); const as = ev.target.value.split('\n').map(x => x.trim()).filter(Boolean); n.answers = as; const G = graphOf(SC.view);
        G.exec = G.exec.filter(e => !(e.from[0] === n.id && /^c\d+$/.test(e.from[1]) && +e.from[1].slice(1) > as.length)); scChanged(); scSide(); }; };
  } else if (n.kind === 'signal') {
    h = `<h2>Signal</h2><label class="f">Name<input class="fld" id="pName2" value="${esc(n.name || '')}"></label><div class="hint">A named point in the chain. It shows as an output on the trigger node, so other triggers can be switched on or off from here.</div>` + del;
    after = () => { scEl('pName2').onchange = ev => { scSnap(); n.name = ev.target.value; scChanged(); }; };
  } else if (n.kind === 'switch') {
    const tt = trigById(n.target);
    h = `<h2>Switch ${n.on ? 'on' : 'off'}</h2><div>${esc(tt ? tt.name : '?')}</div><div class="hint">A switch from the stock script, kept where it sits. It is drawn as a wire on the Trigger Graph (from this trigger's ${n.signal ? 'Signal' : 'Started or Finished'} into ${n.on ? 'Listen' : 'Stop'}). Deleting it deletes the wire.</div>` + del;
  } else if (n.kind === 'victory' || n.kind === 'defeat') {
    const plays = (cfgById(SC.cfg) || {}).plays_as;
    h = `<h2>${n.kind === 'victory' ? 'Victory' : 'Defeat'}</h2><div class="hint">${plays === 'skirmish' ? 'Skirmish: written as the stock seat check. Victory: side 1 (seats 1 and 4) wins and side 2 loses; Defeat: the other way round. To pick the side, use Side wins.' : 'Ends the battle.'}</div>` +
      (plays !== 'skirmish' ? `<label class="chk"><input type="checkbox" id="pFin" ${n.final ? 'checked' : ''}> Final (the campaign ends)</label><label class="chk"><input type="checkbox" id="pSt" ${n.stats === false ? '' : 'checked'}> Show the statistics</label>` : '') + del;
    after = () => { const f = scEl('pFin'); if (f) { f.onchange = ev => { scSnap(); n.final = ev.target.checked; scChanged(); }; scEl('pSt').onchange = ev => { scSnap(); n.stats = ev.target.checked; scChanged(); }; } };
  } else if (n.kind === 'sidewins') {
    h = `<h2>Side wins</h2><label class="f">Side<select class="fld" id="pSide"><option value="1" ${n.side != 2 ? 'selected' : ''}>Side 1 (seats 1 and 4)</option><option value="2" ${n.side == 2 ? 'selected' : ''}>Side 2 (seats 2 and 3)</option></select></label><div class="hint">Skirmish only: the stock seat check.</div>` + del;
    after = () => { scEl('pSide').onchange = ev => { scSnap(); n.side = +ev.target.value; scChanged(); }; };
  } else if (n.kind === 'end') {
    h = `<h2>End</h2><div class="hint">${n.missing_label ? 'From the stock script: a jump to a label that does not exist, which ends the run in the game.' : 'Stops this run here.'}</div>` + del;
  } else h = `<h2>${esc(n.kind)}</h2>` + del;
  el.innerHTML = h; const pd = scEl('pDel'); if (pd) pd.onclick = scDelete; if (after) after();
}

function scVarPanel(el, name) {
  const M = SC.M, v = M.variables.find(q => q.name === name); if (!v) { el.innerHTML = ''; return; }
  const uses = []; const re = new RegExp('(^|[^A-Za-z0-9_])#?' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^A-Za-z0-9_])');
  for (const t of M.triggers) { const G = M.graphs[t.id] || {nodes: []}; if (G.nodes.some(n => n.var === name || (n.params || []).some(p => re.test(xmlDec(p))) || (n.expr && re.test(xmlDec(n.expr))))) uses.push(t.name); }
  for (const n of M.tgraph.nodes) if (n.var === name || (n.params || []).some(p => re.test(xmlDec(p)))) { const t = trigById(n.owner); if (t && !uses.includes(t.name)) uses.push(t.name); }
  el.innerHTML = `<h2>Variable</h2><label class="f">Name<input class="fld" id="pVName" value="${esc(v.name)}"></label>
    <div class="two"><label class="f">Type<select class="fld" id="pVT">${['int', 'float', 'bool', 'string'].map(k => `<option value="${k}" ${k === v.type ? 'selected' : ''}>${{int: 'whole number', float: 'number', bool: 'true/false', string: 'text'}[k]}</option>`).join('')}</select></label>
    <label class="f">Starts as<input class="fld" id="pVD" value="${esc(xmlDec(v.default))}"></label></div>
    <label class="f">Show on HUD<select class="fld" id="pVH"><option value="">No</option>${((SC.CAT && SC.CAT.hud_variables) || []).map(k => `<option value="${k}" ${v.name === k ? 'selected' : ''}>${k}</option>`).join('')}</select></label>
    <div class="hint">The game's variables window has a line for six names only; picking one renames the variable to it. Show it with "Variable on HUD" (Uprising battles; the stock skirmishes do not use it).</div>
    <label class="f">Scope<select class="fld" id="pVS"><option value="mission" ${v.scope !== 'game' ? 'selected' : ''}>Mission (this battle)</option><option value="game" ${v.scope === 'game' ? 'selected' : ''}>Game (g_*, kept across the campaign)</option></select></label>
    ${v.scope === 'game' ? '<div class="hint warn">A new game variable goes into globalvariables.swt: two map mods that add game variables overwrite each other\'s file unless the Mod Manager merges it.</div>' : ''}
    <h3>Used by</h3><div class="mut" style="font-size:12px">${uses.length ? uses.map(esc).join(', ') : 'nothing yet'}</div><div class="rowb"><button class="btn" id="pDel">Delete variable</button></div>`;
  const rename = nv => { if (!nv || M.variables.some(q => q !== v && q.name === nv)) { flash('That name is taken or empty'); scSide(); return; } if (nv.startsWith('ed_')) { flash('Names starting ed_ are kept for the editor'); scSide(); return; }
    scSnap(); scRenameVar(v.name, nv); v.name = nv; SC.sel = new Set(['v:' + nv]); scChanged(false); scLeft(); scSide(); };
  scEl('pVName').onchange = e => rename(e.target.value.trim());
  scEl('pVH').onchange = e => { if (e.target.value) rename(e.target.value); };
  scEl('pVT').onchange = e => { scSnap(); v.type = e.target.value; scChanged(false); scLeft(); };
  scEl('pVD').onchange = e => { scSnap(); v.default = xmlEnc(e.target.value); scChanged(false); scLeft(); };
  scEl('pVS').onchange = e => { scSnap(); v.scope = e.target.value; scChanged(false); scLeft(); scSide(); };
  scEl('pDel').onclick = scDelete;
}

// ---------- Test logic (§5): conditions become switches, triggers run by themselves ----------
function scToggleTest() { SC.testing = !SC.testing; if (SC.testing) { SC.sel = new Set(); SC.T = scTestFresh(); scTestSettle(); if (SC.view !== 'tg') scTestTr(); } scAll(); scTestBar(); }
function scTestBar() { const b = scEl('scTestBar'); if (!b) return; b.hidden = !SC.testing; if (!SC.testing) return; const T = SC.T;
  b.innerHTML = `<b>Testing logic</b><span class="mut">${T.end ? esc(T.end) + '!' : SC.view === 'tg' ? 'click a condition to flip it, PULSE for an event' : 'click a Branch or condition to flip it, a Random, Switch or Choice to pick its outcome'}</span><button class="btn sm" id="tbR">Restart</button><button class="btn sm" id="tbS">Stop testing</button>`;
  scEl('tbR').onclick = () => { SC.T = scTestFresh(); scTestSettle(); if (SC.view !== 'tg') scTestTr(); scAll(); scTestBar(); }; scEl('tbS').onclick = scToggleTest; }
function scTestFresh() { return {vals: {}, on: {}, ran: {}, running: {}, stopped: {}, ev: {}, latch: {}, first: {}, end: null, runs: 0}; }
function scTestIn(id, pin) { return SC.M.tgraph.wires.filter(w => w.to[0] === id && w.to[1] === pin); }
function scTestVal(id, pin, depth) {
  const T = SC.T, M = SC.M; if ((depth || 0) > 40) return false;
  const t = trigById(id); if (t) return pin === 'listening' ? !!T.on[id] : false;
  const n = M.tgraph.nodes.find(q => q.id === id); if (!n) return false;
  if (['condition', 'compare', 'var', 'pulse'].includes(n.kind)) return !!T.vals[id];
  if (n.kind === 'start') return true;
  if (n.kind !== 'logic') return false;
  const k = n.inputs || 1, ins = []; for (let i = 1; i <= k; i++) { const w = scTestIn(id, 'in' + i)[0]; ins.push(w ? scTestVal(w.from[0], w.from[1], (depth || 0) + 1) : false); }
  switch (n.op) { case 'AND': return ins.every(Boolean); case 'OR': return ins.some(Boolean); case 'NOT': return !ins[0]; case 'NAND': return !ins.every(Boolean); case 'NOR': return !ins.some(Boolean);
    case 'XOR': return ins.filter(Boolean).length % 2 === 1; case 'XNOR': return ins.filter(Boolean).length % 2 === 0;
    case 'LATCH': return !!T.latch[id] || ins[0];
    case 'FIRST': { if (T.first[id] == null) { const i = ins.findIndex(Boolean); if (i >= 0) return pin === 'out' + (i + 1); return false; } return pin === 'out' + (T.first[id] + 1); } }
  return false;
}
function scTestMem() { const T = SC.T; let ch = false;
  for (const n of SC.M.tgraph.nodes) if (n.kind === 'logic' && (n.op === 'LATCH' || n.op === 'FIRST')) {
    const k = n.inputs || 1, ins = []; for (let i = 1; i <= k; i++) { const w = scTestIn(n.id, 'in' + i)[0]; ins.push(w ? scTestVal(w.from[0], w.from[1]) : false); }
    if (n.op === 'LATCH' && ins[0] && !T.latch[n.id]) { T.latch[n.id] = true; ch = true; }
    if (n.op === 'FIRST' && T.first[n.id] == null) { const i = ins.findIndex(Boolean); if (i >= 0) { T.first[n.id] = i; ch = true; } } }
  return ch; }
function scTestRunWhen(t) { const w = scTestIn(t.id, 'run_when')[0]; return w ? scTestVal(w.from[0], w.from[1]) : true; }
function scTestMoment(tid, pin) {                    // a moment happens: the switches wired from it (hidden race wires too)
  const T = SC.T; T.ev[tid + '|' + pin] = true;
  for (const w of SC.M.tgraph.wires) if (w.from[0] === tid && w.from[1] === pin) {
    const b = w.to[0]; if (!trigById(b)) continue;
    if (w.to[1] === 'listen') { T.on[b] = true; delete T.stopped[b]; }
    else if (w.to[1] === 'stop') { if (T.on[b] || T.running[b]) T.stopped[b] = true; T.on[b] = false; T.running[b] = false; } }
}
function scTestSettle() {
  const T = SC.T, M = SC.M; if (!T) return;
  if (!T.started) { T.started = true; for (const n of M.tgraph.nodes) if (n.kind === 'start') scTestMoment(n.id, 'out'); }
  for (let pass = 0; pass < 300 && !T.end; pass++) {
    let moved = scTestMem();
    for (const t of M.triggers) {
      const uw = scTestIn(t.id, 'until')[0]; if (T.on[t.id] && uw && scTestVal(uw.from[0], uw.from[1])) { T.on[t.id] = false; T.running[t.id] = false; T.stopped[t.id] = 'until'; moved = true; continue; }
      const rw = scTestRunWhen(t);
      if (T.running[t.id] && !rw) { T.running[t.id] = false; moved = true; }
      if (!T.on[t.id] || !rw || T.running[t.id] || (T.ran[t.id] || 0) > 30) continue;
      T.ran[t.id] = (T.ran[t.id] || 0) + 1; moved = true; T.runs++;
      const f = t.fires || {}; if (f.mode === 'repeat') T.running[t.id] = true; else if (f.mode !== 'times' || T.ran[t.id] >= (f.n || 1)) T.on[t.id] = false;
      scTestMoment(t.id, 'started'); const G = M.graphs[t.id] || {nodes: []};
      for (const s of G.nodes.filter(n => n.kind === 'signal')) scTestMoment(t.id, 'sig:' + s.id);
      for (const w of M.tgraph.wires.filter(w => w.from[0] === t.id && w.via && w.from[1] !== 'started' && w.from[1] !== 'finished' && !w.from[1].startsWith('sig:'))) scTestMoment(t.id, w.from[1]);
      scTestMoment(t.id, 'finished');
      const end = G.nodes.find(n => ['victory', 'defeat', 'sidewins'].includes(n.kind)); if (end) { T.end = (end.kind === 'victory' ? 'Victory' : end.kind === 'defeat' ? 'Defeat' : 'Side ' + (end.side || 1) + ' wins') + ' (' + t.name + ')'; break; }
    }
    if (!moved) break;
  }
}
function sgTestVal(id, pin) { if (SC.view !== 'tg') return !!SC.T.vals[SC.view + ':' + id]; return scTestVal(id, pin); }
function sgTestWire(w) {
  if (SC.view !== 'tg') { const P = SC.T.path || {}; if (w.ex) return !!P.edges && P.edges.has(w.from[0] + '|' + w.from[1]); return !!SC.T.vals[SC.view + ':' + w.from[0]]; }
  if (w.kind === 'moment') { const src = w.a.kind === 'group' ? w.a.ref.members.some(m => SC.T.ev[m + '|' + w.op.pin]) : SC.T.ev[w.from[0] + '|' + w.from[1]]; return !!src; }
  return scTestVal(w.from[0], w.from[1]);
}
function sgTestNode(d) {
  const T = SC.T;
  if (SC.view !== 'tg') { const P = T.path || {}; const on = P.nodes && P.nodes.has(d.id);
    if (d.kind === 'branch' && (d.ref.test || !SG.W.some(w => w.b === d && w.ip.pin === 'condition'))) { const v = !!T.vals[SC.view + ':' + d.id]; return {flip: true, v, col: on ? COL.T : null}; }
    if (['condition', 'compare', 'var'].includes(d.kind)) { const v = !!T.vals[SC.view + ':' + d.id]; return {flip: true, v}; }
    if (['random', 'choice', 'cases'].includes(d.kind)) { const k = T.vals[SC.view + ':' + d.id] || (d.kind === 'cases' ? 0 : 1), o = d.outs.find(q => q.pin === (k ? 'c' + k : 'next'));
      return {pick: (o && o.label ? o.label : String(k)) + ' ▸', top: true, col: on ? COL.T : null}; }
    return on ? {col: COL.T} : null; }
  if (d.kind === 'condition' && (SC.E[d.ref.cond] || {}).kind === 'event') return {pick: 'PULSE ⚡'};
  if (['condition', 'compare', 'var', 'pulse'].includes(d.kind)) return {flip: true, v: !!T.vals[d.id]};
  const st = id => { const t = trigById(id), rw = t && scTestRunWhen(t);
    if (T.stopped[id]) return [T.stopped[id] === 'until' ? 'stopped (Until)' : 'stopped (switched off)', '#f0c060'];
    if (T.running[id]) return ['running ↻ while Run when holds', COL.T];
    if (T.ran[id] && T.on[id]) return [`ran ${T.ran[id] > 1 ? T.ran[id] + '× ' : ''}· listening again${rw ? '' : ' · Run when is false'}`, COL.T];
    if (T.ran[id]) return [`ran${T.ran[id] > 1 ? ' ' + T.ran[id] + '×' : ''} · off`, COL.T];
    if (T.on[id]) return ['listening · Run when is false', '#9aa3ab'];
    return ['off · nothing has switched it on', '#6b737b']; };
  if (d.kind === 'trigger') { const [t, col] = st(d.id); return {t, col: col === '#6b737b' ? null : col}; }
  if (d.kind === 'group') { const ms = d.ref.members, n = ms.filter(m => T.ran[m]).length; return {t: `${n} of ${ms.length} ran`, col: n ? COL.T : null}; }
  return null;
}
function scTestClick(d) {
  const T = SC.T;
  if (SC.view === 'tg') { if (!['condition', 'compare', 'var', 'pulse'].includes(d.kind)) return;
    if (d.kind === 'condition' && (SC.E[d.ref.cond] || {}).kind === 'event') { T.vals[d.id] = true; scTestSettle(); T.vals[d.id] = false; scTestSettle(); flash(entryTitle(d.ref.cond) + ': happened (an event is true only at that moment)'); }
    else { T.vals[d.id] = !T.vals[d.id]; scTestSettle(); } }
  else { const k = SC.view + ':' + d.id; if (d.kind === 'branch' || ['condition', 'compare', 'var'].includes(d.kind)) { T.vals[k] = !T.vals[k]; scTestTr(); }
    else if (['random', 'choice', 'cases'].includes(d.kind)) { const m = d.outs.filter(o => /^c\d+$/.test(o.pin)).length; if (!m && d.kind !== 'cases') return;
      const cur = T.vals[k] || (d.kind === 'cases' ? 0 : 1); T.vals[k] = d.kind === 'cases' ? (cur + 1) % (m + 1) : cur % m + 1; scTestTr(); }
    else return; }
  sgRender(); scSide(); scTestBar();
}
function scTestTr() {                                // the path a run would take through this trigger's graph
  const T = SC.T, G = graphOf(SC.view), out = {}; for (const e of G.exec) (out[e.from[0]] = out[e.from[0]] || {})[e.from[1]] = e.to;
  const N = {}; G.nodes.forEach(n => N[n.id] = n); const val = id => { const n = N[id]; if (!n) return false;
    if (n.kind === 'branch' && !n.test) { const dw = (G.data || []).find(x => x.to[0] === id && x.to[1] === 'condition'); if (dw) return cond(dw.from[0]); }
    return !!T.vals[SC.view + ':' + id]; };
  const cond = id => { const n = N[id]; if (!n) return false; if (n.kind !== 'logic') return !!T.vals[SC.view + ':' + id];
    const ins = []; for (let i = 1; i <= (n.inputs || 1); i++) { const dw = (G.data || []).find(x => x.to[0] === id && x.to[1] === 'in' + i); ins.push(dw ? cond(dw.from[0]) : false); }
    return {AND: ins.every(Boolean), OR: ins.some(Boolean), NOT: !ins[0], NAND: !ins.every(Boolean), NOR: !ins.some(Boolean), XOR: ins.filter(Boolean).length % 2 === 1, XNOR: ins.filter(Boolean).length % 2 === 0}[n.op] ?? false; };
  const P = {nodes: new Set(), edges: new Set()}; let cur = 's', guard = 0; const loops = {};
  while (cur && guard++ < 500) { P.nodes.add(cur); const n = N[cur], o = out[cur] || {}; let pin = 'next';
    if (n && n.kind === 'branch') pin = val(cur) ? 'true' : 'next';
    else if (n && ['random', 'choice'].includes(n.kind)) pin = 'c' + (T.vals[SC.view + ':' + cur] || 1);
    else if (n && n.kind === 'cases') { const k = T.vals[SC.view + ':' + cur] || 0; pin = k ? 'c' + k : 'next'; }
    else if (n && n.kind === 'loop') { loops[cur] = (loops[cur] || 0) + 1; pin = loops[cur] === 1 && o.body ? 'body' : 'next'; }
    if (!o[pin]) break; P.edges.add(cur + '|' + pin); cur = o[pin]; if (P.nodes.has(cur) && !(N[cur] && N[cur].kind === 'loop')) { P.nodes.add(cur); break; } }
  T.path = P;
}
function scTestSide() {
  const tg = SC.view === 'tg';
  return `<h2>Test logic</h2><div class="hint">${tg ? 'Click a condition to flip it; an event (a kill, a dialog that ended…) is a moment: click PULSE to make it happen once. Triggers then run by themselves: a trigger runs when it is listening and its Run when is true, and its Started, Finished and Signals switch other triggers on or off.' : 'Click a Branch (or the condition wired into it) to flip it, or a Random, Switch or Choice to pick its outcome: the path a run would take lights up.'}</div>
    <div class="key2"><span><i style="border-top:2px solid #7fd08a"></i>true</span><span><i style="border-top:2px dashed #f08a7a"></i>false</span><span><i style="border-top:2px solid #f4f6f8"></i>${tg ? 'switch has happened' : 'the run goes here'}</span><span><i style="border-top:2px dashed #5a6068"></i>${tg ? 'not yet' : 'not taken'}</span></div>
    ${SC.T && SC.T.end ? `<div class="ok"><b>${esc(SC.T.end)}</b></div>` : ''}<button class="btn" id="tsRestart">Restart</button>
    <div class="hint">This tests the script's logic only. What units do in the game, and timing, are not part of it.</div>`;
}

// ---------- View map: the map below the graph ----------
function scToggleMap() { SC.mapOn = !SC.mapOn; scMapPlace(); scBar(); }
function scMapPlace() {
  const pane = scEl('scMapPane'), w = scEl('wrap'); if (!pane || !w) return;
  if (SC.on && SC.mapOn) { pane.hidden = false; if (w.parentElement !== pane) pane.appendChild(w); }
  else { pane.hidden = true; if (w.parentElement === pane) scEl('main').insertBefore(w, scEl('side')); }
  sgRender(); app.render();
}
// the names the selected nodes use, lit on the map; while a picker is active, a click on a zone fills it
app.scriptZoneLit = function (zn) {
  if (!SC.on) return 1; const name = SC.info && SC.info.zone_map ? SC.info.zone_map[zn.id] : zn.stock_name || zn.name;
  if (SC.pick) return 1; const used = scUsedNames(); if (!used.size) return 0.75; return used.has(name) ? 1 : 0.25;
};
function scUsedNames() { const s = new Set(); for (const d of scSelNodes()) { for (const v of d.ref.params || []) s.add(xmlDec(v)); if (d.ref.kind === 'objective' && d.ref.name) s.add(d.ref.name); } return s; }
app.scriptMapClick = function (w) {
  if (!SC.pick) return false; const h = zHit(w); if (!h) { flash('Click a zone'); return true; }
  const name = SC.info && SC.info.zone_map ? SC.info.zone_map[h.id] : (zById(h.id) || {}).name; if (!name) return true;
  scSnap(); if (SC.pick.field) SC.pick.obj[SC.pick.field] = name; else SC.pick.obj[SC.pick.key][SC.pick.i] = xmlEnc(name); SC.pick = null; flash('Zone ' + name + ' picked'); scChanged(); app.render(); return true;
};

// ---------- the Messages menu: messages (lines with speaker, portrait, text, seconds, .wav), objectives, dialogs ----------
let msgT = null;
function scMsgSave() { clearTimeout(msgT); msgT = setTimeout(async () => { const r = await scReq('/api/v2/script/messages', {method: 'PUT', body: JSON.stringify(SC.MSG)}); if (r.error) flash('Messages not saved: ' + r.error); }, 600); }
// the game's own texts the script names (read-only; Edit a copy overrides one in the mod), fetched once per script
async function scStockText(force) {
  if (!SC.mFor || (SC.stockFor === SC.mFor + '|' + SC.ver && !force)) return; SC.stockFor = SC.mFor + '|' + SC.ver;
  const r = await scReq('/api/v2/script/stock_text?used=1&config=' + encodeURIComponent(SC.mFor)); SC.stock = r.error ? {text: {}, missing: [], error: r.error} : r;
  if (S.tool === 'messages') { scMsgView(); scSide(); }
}
const STOCK_KIND = {messages: 'messages', dialogs: 'dialogs', objectives: 'objectives'};
function scMsgView() {
  const el = scEl('scMsg'); if (!el || !SC.MSG) return; scStockText(); const D = SC.MSG, pre = D.prefix || (S.proj && S.proj.game_name) || 'map';
  const ST = (SC.stock && SC.stock.text) || {}, own = new Set(['messages', 'objectives', 'dialogs'].flatMap(k => (D[k] || []).map(m => m.key)));
  const stockOf = k => Object.entries(ST).filter(([key, v]) => (v.table === k || (k === 'objectives' && v.table === 'objectives')) && !own.has(key));
  const stockSec = k => { const L = stockOf(k); if (!L.length) return '';
    return `<div class="sub2">From the game, used by this script <span class="dim">${L.length}</span></div>` + L.map(([key, v]) => `<button class="mi stock${SC.msgSel && SC.msgSel[0] === 'stock' && SC.msgSel[1] === key ? ' on' : ''}" data-stock="${esc(key)}"><b>${esc(key)}</b><span class="mut">${esc(v.lines ? v.lines.map(l => (l.speaker ? l.speaker + ': ' : '') + l.text).join(' / ') : (v.text || '') + (v.description ? ' · ' + v.description : ''))}</span></button>`).join(''); };
  const sec = (k, title, items, hint) => `<section><h3>${title} <span class="dim">${items.length}</span><button class="btn sm" data-new="${k}">+ New</button></h3><div class="hint">${hint}</div>
    ${items.map((m, i) => `<button class="mi${SC.msgSel && SC.msgSel[0] === k && SC.msgSel[1] === i ? ' on' : ''}" data-k="${k}" data-i="${i}"><b>${esc(m.key)}</b>${m.stock_copy ? ' <span class="warn" style="font-size:11px">replaces the game\'s</span>' : ''}<span class="mut">${esc(k === 'objectives' ? m.text || '' : (m.lines || []).map(l => l.text).join(' / '))}</span></button>`).join('') || '<div class="dim">None of your own yet.</div>'}${stockSec(k)}</section>`;
  el.innerHTML = `<div class="msgCols">${sec('messages', 'Messages', D.messages || [], 'Shown by Show message: each line has a speaker, a portrait, its text, how long it stays, and an optional .wav.')}
    ${sec('objectives', 'Objectives', D.objectives || [], 'Objective text and description (tasks.xml), with an optional timer.')}
    ${sec('dialogs', 'Dialogs', D.dialogs || [], 'Conversations shown by Show dialog: lines with speaker, portrait and sound.')}</div>
    <div class="hint" style="padding:0 16px 16px">Your keys start with the map's prefix <b>${esc(pre)}_</b>. The game's own texts the script uses are listed under each kind, read-only: Edit a copy makes one yours (same key, so it replaces the game's text while your mod is on).${SC.stock && SC.stock.missing && SC.stock.missing.length ? ` Not in the game's text tables: ${SC.stock.missing.map(esc).join(', ')}.` : ''}${SC.stock && SC.stock.error ? ` <span class="warn">${esc(SC.stock.error)}</span>` : ''}</div>`;
  el.querySelectorAll('[data-new]').forEach(b => b.onclick = () => { const k = b.dataset.new, L = D[k] = D[k] || []; let n = 1; while (L.some(m => m.key === `${pre}_${k.slice(0, -1)}_${n}`)) n++;
    const m = {key: `${pre}_${k.slice(0, -1)}_${n}`}; if (k === 'objectives') Object.assign(m, {text: '', description: '', timer: ''}); else m.lines = [{speaker: '', portrait: '', text: '', seconds: 5, wav: ''}];
    L.push(m); SC.msgSel = [k, L.length - 1]; scMsgSave(); scMsgView(); scSide(); });
  el.querySelectorAll('[data-k]').forEach(b => b.onclick = () => { SC.msgSel = [b.dataset.k, +b.dataset.i]; scMsgView(); scSide(); });
  el.querySelectorAll('[data-stock]').forEach(b => b.onclick = () => { SC.msgSel = ['stock', b.dataset.stock]; scMsgView(); scSide(); });
}
function scStockSide(el, key) {
  const v = ((SC.stock && SC.stock.text) || {})[key]; if (!v) { el.innerHTML = ''; return; }
  const kind = v.table === 'objectives' ? 'objectives' : v.table;
  el.innerHTML = `<h2>${esc(key)}</h2><div class="dim" style="font-size:12px">The game's ${kind === 'objectives' ? 'objective' : kind === 'dialogs' ? 'dialog' : 'message'} · read-only</div>` +
    (v.lines ? v.lines.map((l, i) => `<h3>Line ${i + 1}</h3><div><b>${esc(l.speaker || '')}</b> <span class="dim">${esc(l.portrait || '')}</span></div><div>${esc(l.text)}</div><div class="dim" style="font-size:12px">${l.seconds ? esc(l.seconds) + ' s · ' : ''}${l.sound ? 'voice ' + esc(l.sound.split('\\').pop()) : 'no voice'}</div>`).join('')
      : `<h3>Text</h3><div>${esc(v.text || '')}</div><h3>Description</h3><div>${esc(v.description || '')}</div>${v.timer ? `<div class="dim">timer ${esc(v.timer)}</div>` : ''}`) +
    `<div class="rowb"><button class="btn go" id="mCopy">Edit a copy</button></div><div class="hint">The copy keeps this key, so it replaces the game's text while your mod is on, in every mission that uses the key. Its lines keep their portraits and voice lines unless you give one a new .wav.</div>`;
  scEl('mCopy').onclick = () => { const D = SC.MSG, L = D[kind] = D[kind] || [];
    const m = kind === 'objectives' ? {key, text: v.text || '', description: v.description || '', timer: v.timer || '', stock_copy: true}
      : {key, stock_copy: true, lines: v.lines.map(l => ({speaker: l.speaker || '', portrait: l.portrait || '', text: l.text || '', seconds: +l.seconds || 5, wav: '', sound_stock: l.sound || ''}))};
    L.push(m); SC.msgSel = [kind, L.length - 1]; scMsgSave(); scMsgView(); scSide(); flash(key + ': your copy now replaces the game\'s text'); };
}
function scMsgSide(el) {
  if (SC.msgSel && SC.msgSel[0] === 'stock') { scStockSide(el, SC.msgSel[1]); return; }
  const D = SC.MSG || {}, s = SC.msgSel, m = s && (D[s[0]] || [])[s[1]];
  if (!m) { el.innerHTML = `<h2>Messages</h2><div class="hint">Pick a message, objective or dialog to edit it, or make a new one.</div>`; return; }
  const k = s[0];
  if (k === 'objectives') el.innerHTML = `<h2>Objective</h2><label class="f">Key<input class="fld" id="mKey" value="${esc(m.key)}"></label><label class="f">Text<input class="fld" id="mText" value="${esc(m.text || '')}"></label>
    <label class="f">Description<textarea class="fld" id="mDesc" rows="4">${esc(m.description || '')}</textarea></label><label class="f">Timer (seconds, optional)<input class="fld" id="mTimer" value="${esc(m.timer || '')}"></label><button class="btn" id="mDel">Delete</button>`;
  else el.innerHTML = `<h2>${k === 'messages' ? 'Message' : 'Dialog'}</h2><label class="f">Key<input class="fld" id="mKey" value="${esc(m.key)}"></label>
    ${(m.lines || []).map((l, i) => `<h3>Line ${i + 1}</h3><div class="two"><label class="f">Speaker<input class="fld" data-l="${i}" data-f="speaker" value="${esc(l.speaker || '')}"></label><label class="f">Portrait<input class="fld" data-l="${i}" data-f="portrait" list="mPort" value="${esc(l.portrait || '')}" placeholder="Portrait_Captain.dds"></label></div>
      <label class="f">Text<textarea class="fld" rows="3" data-l="${i}" data-f="text">${esc(l.text || '')}</textarea></label>
      <div class="two">${k === 'messages' ? `<label class="f">Seconds<input class="fld" type="number" min="1" data-l="${i}" data-f="seconds" value="${esc(l.seconds || 5)}"></label>` : '<span></span>'}<label class="f">Sound (.wav)<span class="v">${l.wav ? esc(l.wav.split('/').pop()) : l.sound_stock ? 'the game\'s: ' + esc(l.sound_stock.split('\\').pop()) : '<span class="dim">none</span>'}</span></label></div>
      <div class="rowb"><button class="btn sm" data-wav="${i}">${l.wav || l.sound_stock ? 'Replace .wav' : 'Add .wav'}</button>${l.wav || l.sound_stock ? `<button class="btn sm" data-nowav="${i}">No sound</button>` : ''}<button class="btn sm" data-rm="${i}">Remove line</button></div>`).join('')}
    <datalist id="mPort">${['Portrait_Captain.dds', 'Portrait_Hero.dds', 'Portrait_Sarj.dds'].map(p => `<option value="${p}">`).join('')}</datalist>
    <div class="rowb"><button class="btn" id="mAdd">+ Line</button><button class="btn" id="mDel">Delete</button></div><div class="hint">Any .wav is converted to the game's format (48 kHz mono 24-bit) when the map is exported.</div>`;
  const save = () => { scMsgSave(); scMsgView(); };
  scEl('mKey').onchange = e => { m.key = e.target.value.trim().replace(/\s+/g, '_'); save(); };
  if (scEl('mText')) { scEl('mText').onchange = e => { m.text = e.target.value; save(); }; scEl('mDesc').onchange = e => { m.description = e.target.value; save(); }; scEl('mTimer').onchange = e => { m.timer = e.target.value; save(); }; }
  el.querySelectorAll('[data-l]').forEach(inp => inp.onchange = () => { const l = m.lines[+inp.dataset.l]; l[inp.dataset.f] = inp.dataset.f === 'seconds' ? +inp.value || 5 : inp.value; save(); });
  el.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => { m.lines.splice(+b.dataset.rm, 1); save(); scSide(); });
  el.querySelectorAll('[data-nowav]').forEach(b => b.onclick = () => { const l = m.lines[+b.dataset.nowav]; l.wav = ''; l.sound_stock = ''; save(); scSide(); });
  el.querySelectorAll('[data-wav]').forEach(b => b.onclick = () => { const f = document.createElement('input'); f.type = 'file'; f.accept = '.wav,audio/wav'; f.onchange = async () => { const file = f.files[0]; if (!file) return;
    const r = await scReq('/api/v2/script/audio?name=' + encodeURIComponent(m.key + '_' + (+b.dataset.wav + 1)), {method: 'POST', body: await file.arrayBuffer()}); if (r.error) { flash(r.error); return; }
    m.lines[+b.dataset.wav].wav = r.path; save(); scSide(); flash('Sound added'); }; f.click(); });
  const ad = scEl('mAdd'); if (ad) ad.onclick = () => { m.lines.push({speaker: (m.lines[m.lines.length - 1] || {}).speaker || '', portrait: (m.lines[m.lines.length - 1] || {}).portrait || '', text: '', seconds: 5, wav: ''}); save(); scSide(); };
  scEl('mDel').onclick = () => { if (!confirm(m.stock_copy ? 'Remove your copy of ' + m.key + '? The game\'s own text comes back.' : 'Delete ' + m.key + '?')) return; D[k].splice(s[1], 1); SC.msgSel = null; save(); scSide(); };
}
