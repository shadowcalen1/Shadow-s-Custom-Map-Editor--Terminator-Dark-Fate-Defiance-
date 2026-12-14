"use strict";
// Script editor (📄5.2g, phase 3): the graph canvas. Two kinds of graph share it: the Trigger Graph (start, conditions, logic,
// trigger nodes; switch wires and true/false wires) and each trigger's own graph (its actions, left to right; exec and data wires).
// The model is the JSON of script/model.py; this file turns it into boxes, pins and wires, draws them and handles the mouse.
// script_ui.js owns the panels around it, saving, undo and Test logic's state (SC is shared).

const SC = {
  on: false, cfg: null, M: null, E: {}, CAT: null, info: null, view: 'tg', sel: new Set(), cams: {}, problems: [], undo: [], redo: [],
  saveT: null, saving: false, dirty: false, testing: false, T: null, mapOn: false, pick: null, q: '', gq: {}, loading: false, err: '',
  stripOpen: true, clip: null, space: false, msgSel: null};

const SG = {N: [], by: {}, W: [], drag: null, hover: null, mouse: [0, 0], wmouse: [0, 0], key: ''};
// a trigger's graph laid out top to bottom (user, 13 Dec 20:54; as the first concept): exec in on top, on out of the bottom; the
// other way out of a Branch (False) or a Loop (Body) leaves from the right. Positions are kept apart (vx, vy) so both layouts last.
SC.vert = (() => { try { return localStorage.getItem('scVert') === '1'; } catch (e) { return false; } })();
const VERT = () => SC.vert && SC.view !== 'tg';
const PX = n => VERT() ? n.vx : n.x, PY = n => VERT() ? n.vy : n.y;
const sgCv = () => document.getElementById('sgCv');

// ---------- small helpers ----------
const ROW = 20, HEAD = 24, PADB = 8;
const xmlDec = v => String(v == null ? '' : v).replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&apos;/g, "'").replace(/&amp;/g, '&');
const xmlEnc = v => String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const shown = v => { const d = xmlDec(v); return d === 'prm=?' || d === '' ? '?' : d; };
const trigById = id => SC.M && SC.M.triggers.find(t => t.id === id);
const trigByGuid = g => SC.M && SC.M.triggers.find(t => String(t.guid) === String(g));
const graphOf = tid => (SC.M.graphs[tid] = SC.M.graphs[tid] || {nodes: [{id: 's', kind: 'start'}], exec: [], data: []});
const badge = t => { const f = t.fires || {}; return f.mode === 'repeat' ? '↻' : f.mode === 'times' ? '×' + (f.n || 1) : ''; };
const CATCOL = {'Units': '#3d4a2e', 'Messages and objectives': '#2a4747', 'Movement': '#4a3d2a', 'Zones and map': '#2a3d4a', 'Camera and cut-scenes': '#47304a',
  'Variables': '#3a3d40', 'Reinforcements': '#4a2e2e', 'Mission end': '#5a2a2a', 'Flow and timing': '#30404c', 'Network': '#2e344a', 'Global map': '#3a442e', 'Hidden': '#333'};
const KINDCOL = {trigger: '#2b3a50', condition: '#244055', compare: '#244055', var: '#2c3f3a', pulse: '#244055', logic: '#3b3550', start: '#5a4416', group: '#2b3a50',
  set: '#3a3d40', wait: '#30404c', waituntil: '#30404c', loop: '#30404c', branch: '#30404c', signal: '#4a4220', end: '#3a2a2a', switch: '#25282b',
  victory: '#2e5a35', defeat: '#5a2e2e', sidewins: '#2e4a5a'};
const COL = {moment: '#d9dde1', exec: '#d9dde1', bool: '#5d86b8', data: '#6fbf7a', sel: '#4fc3f7', T: '#7fd08a', F: '#f08a7a', momOff: '#5a6068'};

// the words before each [slot] of a catalogue entry's text: its parameters' labels; and the text with the values filled in
function entryParts(e) {
  if (!e) return [];
  if (e._parts) return e._parts;
  const out = [], re = /\[([^\]]*)\]/g; let m, last = 0;
  while ((m = re.exec(e.text || ''))) { const before = e.text.slice(last, m.index).replace(/^[\s;,.:]+/, ''); out.push({before, slot: m[1]}); last = re.lastIndex; }
  e._tail = (e.text || '').slice(last); e._parts = out; return out;
}
function paramLabel(e, i) { const p = entryParts(e)[i]; if (!p) return 'Parameter ' + (i + 1); let t = p.before.trim().replace(/[:;,]$/, '');
  const words = t.split(/\s+/); if (words.length > 5) t = words.slice(-4).join(' '); return t || (e.params[i] && e.params[i].type) || 'Parameter ' + (i + 1); }
function fillText(e, params) {
  if (!e) return (params || []).map(shown).join(', ');
  const parts = entryParts(e); let s = '';
  parts.forEach((p, i) => { const b = p.before; s += (s && b && !/^[\s;,.:)]/.test(b) ? ' ' : '') + b + (b && !/\s$/.test(b) ? ' ' : '') + (params && i < params.length ? shown(params[i]) : '?'); });
  return (s + (e._tail || '')).replace(/\s+/g, ' ').trim();
}
function entryTitle(name) { const e = SC.E[name]; return (e && e.title) || name; }

// ---------- what each node looks like ----------
function sigNodes(tid) { const G = SC.M.graphs[tid]; return G ? G.nodes.filter(n => n.kind === 'signal') : []; }
function wiredPins() { const s = new Set(); for (const w of SC.M.tgraph.wires) { s.add(w.from[0] + '|' + w.from[1]); s.add(w.to[0] + '|' + w.to[1]); } return s; }

function tgDesc(n, wp) {                    // a Trigger Graph node (not a trigger)
  const d = {id: n.id, kind: n.kind, ref: n, x: n.x || 0, y: n.y || 0, ins: [], outs: [], lines: [], title: ''};
  if (n.kind === 'start') { d.title = '▶ Start'; d.w = 92; d.outs = [{pin: 'out', kind: 'moment', y: HEAD / 2}]; d.h = HEAD; d.pill = true; return d; }
  if (n.kind === 'condition') { const e = SC.E[n.cond]; d.title = entryTitle(n.cond); d.lines = [fillText(e, n.params)]; d.w = 220; d.outs = [{pin: 'out', kind: 'bool', y: HEAD / 2}];
    if (n.disabled) d.dim = true; if (e && e.untested) d.untested = true; }
  else if (n.kind === 'compare') { d.title = 'Compare'; d.lines = [`${n.var || '?'} ${n.op || '=='} ${shown(n.value)}`]; d.w = 170; d.outs = [{pin: 'out', kind: 'bool', y: HEAD / 2}]; }
  else if (n.kind === 'var') { d.title = n.var || 'variable'; d.lines = ['true while it holds']; d.w = 150; d.outs = [{pin: 'out', kind: 'bool', y: HEAD / 2}]; }
  else if (n.kind === 'pulse') { d.title = 'Pulse'; d.lines = [`${shown(n.seconds)} s after switched on, then after each run`]; d.w = 190; d.outs = [{pin: 'out', kind: 'bool', y: HEAD / 2}]; }
  else if (n.kind === 'logic') { const k = n.inputs || (n.op === 'NOT' ? 1 : 2), first = n.op === 'FIRST';
    d.title = first ? 'FIRST OF' : n.op === 'LATCH' ? 'LATCH' : n.op; d.w = first ? 128 : 96;
    for (let i = 1; i <= k; i++) { d.ins.push({pin: 'in' + i, kind: 'bool', y: HEAD + (i - 0.5) * ROW, label: first ? String.fromCharCode(64 + i) : ''}); if (first) d.outs.push({pin: 'out' + i, kind: 'bool', y: HEAD + (i - 0.5) * ROW, label: String.fromCharCode(64 + i) + ' first'}); }
    if (!first) d.outs.push({pin: 'out', kind: 'bool', y: HEAD + 0.5 * ROW});
    d.addRow = n.op !== 'NOT' ? HEAD + (k + 0.5) * ROW : 0; d.h = HEAD + (k + (d.addRow ? 1 : 0)) * ROW + 4; if (n.race) d.race = true; return d; }
  else { d.title = n.kind; d.w = 140; }
  d.h = HEAD + d.lines.length * 15 + PADB; return d;
}
function trigDesc(t, wp) {
  const p = t.pins || {}, has = pin => wp.has(t.id + '|' + pin);
  const d = {id: t.id, kind: 'trigger', ref: t, x: t.x || 0, y: t.y || 0, title: t.name, badge: badge(t), ins: [], outs: []};
  const ins = [['listen', 'Listen', 'moment'], ['run_when', 'Run when', 'bool']];
  if (p.stop || has('stop')) ins.push(['stop', 'Stop', 'moment']);
  if (p.until || has('until')) ins.push(['until', 'Until', 'bool']);
  const outs = [];
  if (p.started || has('started')) outs.push(['started', 'Started', 'moment']);
  for (const s of sigNodes(t.id)) outs.push(['sig:' + s.id, s.name || 'Signal', 'moment']);
  if (p.finished || has('finished')) outs.push(['finished', 'Finished', 'moment']);
  if (p.listening || has('listening')) outs.push(['listening', 'Listening', 'bool']);
  ins.forEach(([pin, label, kind], i) => d.ins.push({pin, label, kind, y: HEAD + (i + 0.5) * ROW}));
  outs.forEach(([pin, label, kind], i) => d.outs.push({pin, label, kind, y: HEAD + (i + 0.5) * ROW}));
  d.w = Math.max(190, Math.min(320, sgText(t.name, 'bold 12px system-ui') + 60), outs.length ? 210 : 0);
  d.h = HEAD + Math.max(ins.length, outs.length) * ROW + 6; return d;
}
let sgMeasure = null;
function sgText(s, font) { if (!sgMeasure) sgMeasure = document.createElement('canvas').getContext('2d'); sgMeasure.font = font; return sgMeasure.measureText(s).width; }

function trDesc(n, tid) { const d = trDesc0(n, tid); d.x = PX(n) || 0; d.y = PY(n) || 0; if (VERT()) vertPins(d); return d; }
function vertPins(d) {
  if (d.data) return;                                                  // conditions feeding a Branch stay sideways
  const hasData = d.ins.some(p => p.kind === 'data'), side = {branch: 'next', loop: 'body'}[d.kind], multi = ['random', 'cases', 'choice'].includes(d.kind);
  d.rows = hasData ? 1 : 0; d.textTop = HEAD + d.rows * ROW;
  d.h = Math.max(HEAD + d.rows * ROW + 6, d.textTop + d.lines.length * 15 + PADB) + (d.outs.length > 1 ? 14 : 0);
  if (multi) { const right = d.outs.filter(p => p.kind === 'exec').length - 1; d.h = Math.max(d.h, d.textTop + d.lines.length * 15 + 8 + right * ROW + 6); }
  for (const p of d.ins) { if (p.kind === 'exec') { p.px = d.w / 2; p.py = 0; p.dir = 'up'; } else p.y = HEAD + 0.5 * ROW; }
  let r = 0;
  for (const p of d.outs) { if (p.kind !== 'exec') continue;
    if (multi) { if (p.pin === 'c1') { p.px = d.w / 2; p.py = d.h; p.dir = 'down'; } else { p.px = d.w; p.py = d.textTop + d.lines.length * 15 + 8 + (r++ + 0.5) * ROW; p.dir = 'right'; } continue; }   // the first output down, the rest on the right
    if (p.pin === side) { p.px = d.w; p.py = d.h - 10; p.dir = 'right'; }                // its label on the bottom row, clear of the text
    else { p.px = d.w / 2; p.py = d.h; p.dir = 'down'; } }
}
function trDesc0(n, tid) {                    // a node of a trigger's own graph
  const d = {id: n.id, kind: n.kind, ref: n, x: n.x || 0, y: n.y || 0, ins: [], outs: [], lines: [], title: ''};
  const execIn = () => d.ins.push({pin: 'in', kind: 'exec', y: HEAD / 2}), next = (label) => d.outs.push({pin: 'next', kind: 'exec', y: HEAD / 2, label: label || ''});
  const t = trigById(tid);
  switch (n.kind) {
    case 'start': d.title = '▶ ' + (t ? t.name : 'start'); d.w = Math.max(200, sgText(d.title, 'bold 12px system-ui') + 40); next(); d.lines = ['runs when listening and Run when holds']; break;
    case 'action': { const e = SC.E[n.action]; d.title = entryTitle(n.action); d.lines = [fillText(e, n.params)]; if (n.player) d.lines.push('for ' + scPlayerName(n.player)); d.w = 240; execIn(); next(); d.cat = e && e.category; if (n.disabled) d.dim = true; if (e && e.untested) d.untested = true; if (!e) d.unknown = true; break; }
    case 'switch': { const tg = trigById(n.target); d.title = (n.on ? 'Switch on ' : 'Switch off ') + (tg ? tg.name : '?'); d.lines = ['a wire on the Trigger Graph']; d.w = 210; execIn(); next(); d.chip = true; break; }
    case 'signal': d.title = '◆ Signal'; d.lines = [n.name || 'signal']; d.w = 160; execIn(); next(); break;
    case 'end': d.title = 'End'; d.lines = [n.missing_label ? 'a jump to a missing label' : 'stops this run']; d.w = 130; execIn(); break;
    case 'set': d.title = 'Set ' + (n.var || '?'); d.lines = [n.expr != null ? '= ' + xmlDec(n.expr) : (n.mode === 'increase' ? '+= ' : n.mode === 'decrease' ? '-= ' : n.mode === 'random' ? '= random 0..' : '= ') + shown(n.value)]; d.w = 180; execIn(); next(); break;
    case 'wait': d.title = 'Wait'; d.lines = [shown(n.seconds) + ' s']; d.w = 120; execIn(); next(); break;
    case 'waituntil': d.title = 'Wait until'; d.w = 150; execIn(); next(); d.ins.push({pin: 'condition', kind: 'data', y: HEAD + 0.5 * ROW, label: 'Condition'}); d.rows = 1; break;
    case 'branch': d.title = 'Branch'; d.w = 200; execIn();
      if (n.test) { d.lines = [n.test === 'a_gotoIf' ? 'if ' + xmlDec((n.params || [])[0] || '') : fillText(SC.E[n.test], n.params)]; d.tested = true; }
      else d.ins.push({pin: 'condition', kind: 'data', y: HEAD + 0.5 * ROW, label: 'Condition'});
      d.outs.push({pin: 'true', kind: 'exec', y: HEAD + 0.5 * ROW, label: 'True'}, {pin: 'next', kind: 'exec', y: HEAD + 1.5 * ROW, label: 'False'}); d.rows = 2; break;
    case 'loop': d.title = n.mode === 'while' ? 'Loop while' : 'Loop ' + (n.n || '?') + ' times'; d.w = 170; execIn();
      if (n.mode === 'while') d.ins.push({pin: 'condition', kind: 'data', y: HEAD + 0.5 * ROW, label: 'Condition'});
      d.outs.push({pin: 'body', kind: 'exec', y: HEAD + 0.5 * ROW, label: 'Body'}, {pin: 'next', kind: 'exec', y: HEAD + 1.5 * ROW, label: 'Done'}); d.rows = 2; break;
    case 'victory': d.title = '★ Victory'; d.w = 130; execIn(); break;
    case 'defeat': d.title = '✖ Defeat'; d.w = 130; execIn(); break;
    case 'sidewins': d.title = 'Side ' + (n.side || 1) + ' wins'; d.lines = ['the seat check (Skirmish)']; d.w = 160; execIn(); break;
    case 'objective': { const o = ((SC.MSG || {}).objectives || []).find(q => q.key === n.key);
      d.title = (n.mode === 'hide' ? 'Hide' : 'Show') + ' objective'; d.lines = [o ? o.text || n.key : n.key || '(no objective text)', 'on ' + (n.target || 'zone') + ' ' + (n.name || '?') + (n.player ? ' · for ' + scPlayerName(n.player) : '')];
      d.w = 240; execIn(); next(); d.cat = 'Messages and objectives'; break; }
    case 'random': { const k = Math.max(1, +n.n || 2); d.title = 'Random'; d.lines = [`one of ${k}, each ${k > 1 ? 'about ' + Math.round(100 / k) + '%' : 'always'}`]; d.w = 180; execIn();
      for (let i = 1; i <= k; i++) d.outs.push({pin: 'c' + i, kind: 'exec', y: HEAD + (i - 0.5) * ROW, label: String(i)}); d.rows = k; break; }
    case 'cases': { const cs = n.cases || []; d.title = 'Switch on ' + (n.var || '?'); d.w = 200; execIn();
      cs.forEach((c, i) => d.outs.push({pin: 'c' + (i + 1), kind: 'exec', y: HEAD + (i + 0.5) * ROW, label: '= ' + shown(c)}));
      d.outs.push({pin: 'next', kind: 'exec', y: HEAD + (cs.length + 0.5) * ROW, label: 'Default'}); d.rows = cs.length + 1; break; }
    case 'choice': { const as = n.answers || [], dl = ((SC.MSG || {}).dialogs || []), txt = k => { const m = dl.find(q => q.key === k); const t = m && m.lines && m.lines[0] && m.lines[0].text; return t ? (t.length > 22 ? t.slice(0, 21) + '…' : t) : k || '?'; };
      d.title = 'Choice'; d.lines = [n.dialog ? 'asks ' + txt(n.dialog) : '(no dialog)']; d.w = 230; execIn();
      as.forEach((a, i) => d.outs.push({pin: 'c' + (i + 1), kind: 'exec', y: HEAD + (i + 0.5) * ROW, label: txt(a)})); d.rows = as.length; break; }
    case 'condition': case 'compare': case 'var': case 'logic': { const x = tgDesc(n, new Set()); x.data = true; x.outs.forEach(o => o.kind = 'data'); x.ins.forEach(o => o.kind = 'data'); return x; }
    default: d.title = n.kind; d.w = 140; execIn(); next();
  }
  d.h = Math.max(HEAD + (d.rows || 0) * ROW + 4, HEAD + d.lines.length * 15 + PADB + (d.rows ? d.rows * ROW : 0));
  if (d.rows && d.lines.length) { d.textTop = HEAD + d.rows * ROW; }
  return d;
}

// ---------- the current graph: nodes, wires, routing (rebuilt when the model or the view changes) ----------
function sgGroups() { const g = SC.M.tgraph.groups || []; const of = {}; for (const G of g) if (G.collapsed) for (const m of G.members) of[m] = G; return of; }
function sgBuild() {
  const M = SC.M; SG.N = []; SG.by = {}; SG.W = []; if (!M) return;
  if (SC.view === 'tg') {
    const wp = wiredPins(), gOf = sgGroups(), hid = new Set();
    for (const t of M.triggers) if (gOf[t.id]) hid.add(t.id);
    for (const n of M.tgraph.nodes) if (n.owner && gOf[n.owner] && !(n.kind === 'logic' && n.race)) hid.add(n.id);
    for (const n of M.tgraph.nodes) if (!hid.has(n.id)) SG.N.push(tgDesc(n, wp));
    for (const t of M.triggers) if (!hid.has(t.id)) SG.N.push(trigDesc(t, wp));
    for (const G of M.tgraph.groups || []) if (G.collapsed && G.members.length) {   // a folded family: one node with the pins its members use
      const ms = G.members.map(trigById).filter(Boolean); if (!ms.length) continue; const d0 = trigDesc(ms[0], wp);
      const d = {id: 'G:' + G.id, kind: 'group', ref: G, x: Math.min(...ms.map(t => t.x || 0)), y: Math.min(...ms.map(t => t.y || 0)), title: `${G.name}  (${ms.length})`, badge: '⊞', ins: d0.ins, outs: d0.outs.filter(o => !o.pin.startsWith('sig:')), w: d0.w + 20, h: d0.h};
      SG.N.push(d); for (const t of ms) SG.by['@' + t.id] = d; }
    for (const d of SG.N) SG.by[d.id] = d;
    M.tgraph.wires.forEach((w, i) => { if (w.race) return;
      const a = SG.by[w.from[0]] || SG.by['@' + w.from[0]], b = SG.by[w.to[0]] || SG.by['@' + w.to[0]]; if (!a || !b || a === b && a.kind === 'group') return;
      const op = a.outs.find(o => o.pin === w.from[1]) || (a.kind === 'group' ? a.outs.find(o => o.pin === w.from[1]) : null), ip = b.ins.find(o => o.pin === w.to[1]);
      if (!op || !ip) return;
      SG.W.push({i, from: w.from, to: w.to, a, b, op, ip, kind: op.kind === 'moment' ? 'moment' : 'bool', via: w.via}); });
    for (const c of M.tgraph.comments || []) SG.N.unshift({id: 'C:' + c.id, kind: 'comment', ref: c, x: c.x, y: c.y, w: c.w || 300, h: c.h || 160, title: c.title || 'Comment', ins: [], outs: []});
    for (const G of M.tgraph.groups || []) if (!G.collapsed) { const ms = G.members.map(trigById).filter(Boolean); if (!ms.length) continue;
      const ds = ms.map(t => SG.by[t.id]).filter(Boolean); if (!ds.length) continue; const x0 = Math.min(...ds.map(d => d.x)) - 14, y0 = Math.min(...ds.map(d => d.y)) - 30;
      SG.N.unshift({id: 'F:' + G.id, kind: 'frame', ref: G, x: x0, y: y0, w: Math.max(...ds.map(d => d.x + d.w)) + 14 - x0, h: Math.max(...ds.map(d => d.y + d.h)) + 14 - y0, title: G.name + '  ⊟', ins: [], outs: []}); }
  } else {
    const G = graphOf(SC.view); if (G.nodes.some(n => (VERT() ? n.vx : n.x) == null)) (VERT() ? trLayoutV : trLayout)(G);
    for (const n of G.nodes) { const d = trDesc(n, SC.view); SG.N.push(d); SG.by[d.id] = d; }
    G.exec.forEach((e, i) => { const a = SG.by[e.from[0]], b = SG.by[e.to]; if (!a || !b) return; const op = a.outs.find(o => o.pin === e.from[1]), ip = b.ins.find(o => o.pin === 'in'); if (!op || !ip) return;
      SG.W.push({i, ex: true, from: e.from, to: [e.to, 'in'], a, b, op, ip, kind: 'exec'}); });
    (G.data || []).forEach((e, i) => { const a = SG.by[e.from[0]], b = SG.by[e.to[0]]; if (!a || !b) return; const op = a.outs.find(o => o.pin === e.from[1]), ip = b.ins.find(o => o.pin === e.to[1]); if (!op || !ip) return;
      SG.W.push({i, dt: true, from: e.from, to: e.to, a, b, op, ip, kind: 'data'}); });
    for (const c of G.comments || []) SG.N.unshift({id: 'C:' + c.id, kind: 'comment', ref: c, x: VERT() && c.vx != null ? c.vx : c.x, y: VERT() && c.vy != null ? c.vy : c.y, w: c.w || 300, h: c.h || 160, title: c.title || 'Comment', ins: [], outs: []});
  }
  SG.hl = null; SG.hlKey = '';
  SG.conn = new Set(); for (const w of SG.W) { SG.conn.add(w.a.id + '|' + w.op.pin); SG.conn.add(w.b.id + '|' + w.ip.pin); }
  sgRoute();
}
function pinXY(d, p, out) { return p.px != null ? [d.x + p.px, d.y + p.py] : [out ? d.x + d.w : d.x, d.y + p.y]; }
const pinDir = (p, out) => p.dir || (out ? 'right' : 'left');
// orthogonal wires: out right, across, in from the left; a wire that runs backwards goes round underneath
function sgRoute() {
  const lane = {};                                                  // spread wires that share a target's left side
  for (const w of SG.W) {
    const [x1, y1] = pinXY(w.a, w.op, true), [x2, y2] = pinXY(w.b, w.ip, false), od = pinDir(w.op, true), id_ = pinDir(w.ip, false);
    if (id_ === 'up') {                                                // into a node's top (a trigger's graph, vertical)
      const right = Math.max(w.a.x + w.a.w, w.b.x + w.b.w) + 18;
      if (od === 'down') w.pts = y2 - y1 >= 24 ? (Math.abs(x2 - x1) < 1 ? [[x1, y1], [x2, y2]] : [[x1, y1], [x1, y1 + 12], [x2, y1 + 12], [x2, y2]]) : [[x1, y1], [x1, y1 + 12], [right, y1 + 12], [right, y2 - 12], [x2, y2 - 12], [x2, y2]];
      else w.pts = x2 - x1 >= 12 && y2 - y1 >= 12 ? [[x1, y1], [x2, y1], [x2, y2]] : [[x1, y1], [x1 + 14, y1], [x1 + 14, y2 - 12], [x2, y2 - 12], [x2, y2]];
      continue;
    }
    if (od === 'down') { w.pts = [[x1, y1], [x1, y1 + 12], [x2 - 14, y1 + 12], [x2 - 14, y2], [x2, y2]]; continue; }
    if (x2 - x1 >= 30) {
      const k = w.b.id + '|' + w.ip.pin, n = lane[k] = (lane[k] || 0) + 1;
      let xm = x1 + Math.min(40, (x2 - x1) / 2); if (Math.abs(y2 - y1) > 1) xm = Math.max(x1 + 14, Math.min(x2 - 14, x2 - 16 - (n - 1) * 0));
      if (w.kind !== 'exec' && SC.view === 'tg') xm = Math.max(x1 + 14, x2 - 18 - ((w.ip.y / ROW) | 0) % 3 * 5);
      w.pts = Math.abs(y2 - y1) < 1 ? [[x1, y1], [x2, y2]] : [[x1, y1], [xm, y1], [xm, y2], [x2, y2]];
    } else {
      const yb = Math.max(w.a.y + w.a.h, w.b.y + w.b.h) + 16;
      w.pts = [[x1, y1], [x1 + 14, y1], [x1 + 14, yb], [x2 - 14, yb], [x2 - 14, y2], [x2, y2]];
    }
  }
  // hops: a horizontal segment that crosses another wire's vertical segment jumps over it
  const H = [], V = [];
  SG.W.forEach((w, wi) => { for (let i = 0; i < w.pts.length - 1; i++) { const [a, b] = [w.pts[i], w.pts[i + 1]];
    if (Math.abs(a[1] - b[1]) < 0.5 && Math.abs(a[0] - b[0]) > 0.5) H.push({wi, i, y: a[1], x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0])});
    else if (Math.abs(a[0] - b[0]) < 0.5 && Math.abs(a[1] - b[1]) > 0.5) V.push({wi, x: a[0], y0: Math.min(a[1], b[1]), y1: Math.max(a[1], b[1])}); } });
  V.sort((p, q) => p.x - q.x);
  for (const w of SG.W) w.hops = {};
  for (const h of H) {
    let lo = 0, hi = V.length; while (lo < hi) { const m = (lo + hi) >> 1; if (V[m].x < h.x0 + 6) lo = m + 1; else hi = m; }
    for (let j = lo; j < V.length && V[j].x <= h.x1 - 6; j++) { const v = V[j]; if (v.wi === h.wi) continue; if (h.y > v.y0 + 3 && h.y < v.y1 - 3) (SG.W[h.wi].hops[h.i] = SG.W[h.wi].hops[h.i] || []).push(v.x); }
  }
}

// a trigger's graph that has no positions yet: left to right along the exec wires, True above False, data nodes to the left below
function trLayout(G, force) {
  const N = {}; G.nodes.forEach(n => N[n.id] = n); const outs = {};
  for (const e of G.exec) (outs[e.from[0]] = outs[e.from[0]] || []).push(e);
  const order = {next: 2, true: 0, body: 0}, rank = p => order[p] ?? (/^c\d+$/.test(p) ? 0.5 + +p.slice(1) / 100 : 1);
  for (const k in outs) outs[k].sort((a, b) => rank(a.from[1]) - rank(b.from[1]));
  const placed = new Set(); let maxRow = 0; const DX = 270, DY = 96;
  const lay = (id, col, row) => { const n = N[id]; if (!n || placed.has(id)) return; placed.add(id); if (force || n.x == null) { n.x = 40 + col * DX; n.y = 40 + row * DY; } maxRow = Math.max(maxRow, row);
    const os = outs[id] || []; os.forEach((e, k) => { if (placed.has(e.to)) return; lay(e.to, col + 1, k === 0 ? row : maxRow + 1); }); };
  lay('s', 0, 0);
  const data = {}; for (const e of G.data || []) (data[e.to[0]] = data[e.to[0]] || []).push(e);
  const placeData = (id, depth) => { for (const e of data[id] || []) { const src = N[e.from[0]]; if (!src || placed.has(src.id)) continue; placed.add(src.id); const tgt = N[id];
    if (force || src.x == null) { src.x = (tgt.x || 0) - 250 - depth * 20; src.y = (tgt.y || 0) + 70 + (data[id].indexOf(e)) * 60; } placeData(src.id, depth + 1); } };
  for (const n of G.nodes.slice()) if (placed.has(n.id)) placeData(n.id, 0);
  let k = 0; for (const n of G.nodes) if (!placed.has(n.id)) { if (force || n.x == null) { n.x = 40 + (k % 5) * DX; n.y = 40 + (maxRow + 2 + Math.floor(k / 5)) * DY; } k++; }
}
function trLayoutV(G, force) {
  const N = {}; G.nodes.forEach(n => N[n.id] = n); const outs = {};
  for (const e of G.exec) (outs[e.from[0]] = outs[e.from[0]] || []).push(e);
  const down = n => n && n.kind === 'loop' ? 'next' : 'true';           // what continues downward from a Branch (True) or a Loop (Done)
  const placed = new Set(); let maxCol = 0; const DX = 290, DY = 96;
  const lay = (id, col, row) => { const n = N[id]; if (!n || placed.has(id)) return row; placed.add(id); if (force || n.vx == null) { n.vx = 40 + col * DX; n.vy = 40 + row * DY; } maxCol = Math.max(maxCol, col);
    const os = (outs[id] || []).slice().sort((a, b) => a.from[1].localeCompare(b.from[1], undefined, {numeric: true})),
      main = n.kind === 'branch' || n.kind === 'loop' ? os.find(e => e.from[1] === down(n)) : ['random', 'cases', 'choice'].includes(n.kind) ? os.find(e => e.from[1] === 'c1') : os.find(e => e.from[1] === 'next');
    let r = row; if (main && !placed.has(main.to)) r = lay(main.to, col, row + 1);
    for (const e of os) { if (e === main || placed.has(e.to)) continue; r = Math.max(r, lay(e.to, maxCol + 1, row + 1)); }
    return r; };
  const last = lay('s', 0, 0);
  const data = {}; for (const e of G.data || []) (data[e.to[0]] = data[e.to[0]] || []).push(e);
  const placeData = (id, depth) => { for (const e of data[id] || []) { const src = N[e.from[0]]; if (!src || placed.has(src.id)) continue; placed.add(src.id); const tgt = N[id];
    if (force || src.vx == null) { src.vx = (tgt.vx || 0) - 260 - depth * 20; src.vy = (tgt.vy || 0) + 10 + data[id].indexOf(e) * 60; } placeData(src.id, depth + 1); } };
  for (const n of G.nodes.slice()) if (placed.has(n.id)) placeData(n.id, 0);
  let k = 0; for (const n of G.nodes) if (!placed.has(n.id)) { if (force || n.vx == null) { n.vx = 40 + (maxCol + 1 + Math.floor(k / 6)) * DX; n.vy = 40 + (k % 6) * DY; } k++; }
}
// the Trigger Graph laid out again: columns by how far each trigger is from Start along switch wires; each trigger's conditions
// and logic to its left, right-aligned in columns; a folded family takes one place
function tgLayout() {
  const M = SC.M, depth = {}, into = {}, wp = wiredPins(), gOf = sgGroups();
  for (const w of M.tgraph.wires) if (w.to[1] === 'listen') (into[w.to[0]] = into[w.to[0]] || []).push(w.from[0]);
  const start = M.tgraph.nodes.filter(n => n.kind === 'start').map(n => n.id);
  const q = []; for (const t of M.triggers) if ((into[t.id] || []).some(s => start.includes(s))) { depth[t.id] = 0; q.push(t.id); }
  const out = {}; for (const w of M.tgraph.wires) if ((w.to[1] === 'listen') && trigById(w.from[0])) (out[w.from[0]] = out[w.from[0]] || []).push(w.to[0]);
  while (q.length) { const a = q.shift(); for (const b of out[a] || []) if (depth[b] == null) { depth[b] = Math.min(depth[a] + 1, 8); q.push(b); } }
  const cols = {}; for (const t of M.triggers) { const d = depth[t.id] ?? 9; (cols[d] = cols[d] || []).push(t); }
  const feeds = {}; for (const w of M.tgraph.wires) if (['run_when', 'until'].includes(w.to[1]) || /^in\d+$/.test(w.to[1])) (feeds[w.to[0]] = feeds[w.to[0]] || []).push(w.from[0]);
  const NB = {}; M.tgraph.nodes.forEach(n => NB[n.id] = n);
  const CW = 250, used = new Set(), groupAt = {};
  // how many condition columns each trigger needs
  const chainOf = t => { const chain = []; const walk = (id, lvl) => { for (const s of feeds[id] || []) { const n = NB[s]; if (!n || used.has(s) || n.kind === 'start') continue; used.add(s); chain.push([n, lvl]); walk(s, lvl + 1); } }; walk(t.id, 0);
    for (const n of M.tgraph.nodes) if (n.owner === t.id && !used.has(n.id) && n.kind !== 'start') { used.add(n.id); chain.push([n, chain.length ? 1 : 0]); }   // kept but unwired (a disabled condition)
    return chain; };
  let X = 300;
  for (const d of Object.keys(cols).map(Number).sort((a, b) => a - b)) {
    const plan = []; let maxL = 0;
    for (const t of cols[d]) { const G = gOf[t.id]; if (G && groupAt[G.id]) { plan.push({t, follow: groupAt[G.id]}); for (const [n] of chainOf(t)) plan.push({n, follow: groupAt[G.id], owned: true}); continue; }
      const ch = chainOf(t); maxL = Math.max(maxL, ...ch.map(c => c[1] + 1), 0); const it = {t, ch}; plan.push(it); if (G) groupAt[G.id] = it; }
    const TX = X + maxL * CW; let y = 60;
    for (const it of plan) {
      if (it.follow) { const f = it.follow; if (it.t) { it.t.x = f.t.x; it.t.y = f.t.y; } else { it.n.x = f.t.x - CW; it.n.y = f.t.y; } continue; }
      const t = it.t, dsc = trigDesc(t, wp); let yy = y;
      const byLvl = {}; for (const [n, lvl] of it.ch) { const nd = tgDesc(n, wp), colRight = TX - 40 - lvl * CW; n.x = Math.round(colRight - nd.w); const y0 = Math.max(yy, byLvl[lvl] || 0); n.y = y0; byLvl[lvl] = y0 + nd.h + 14; if (lvl === 0) yy = byLvl[0]; }
      t.x = TX; t.y = y; y = Math.max(y + dsc.h + 30, ...Object.values(byLvl).map(v => v + 16));
    }
    X = TX + 360;
  }
  for (const n of M.tgraph.nodes) if (n.kind === 'start') { n.x = 40; n.y = 60; }
  let k = 0; for (const n of M.tgraph.nodes) if (n.x == null) { n.x = 40; n.y = 140 + 60 * k++; }
  M.tgraph.laid = true;
}

// ---------- camera ----------
function sgCam() { const k = SC.view; return SC.cams[k] = SC.cams[k] || {x: -40, y: -40, z: 1, fresh: true}; }
const S2G = (sx, sy) => { const c = sgCam(); return [sx / c.z + c.x, sy / c.z + c.y]; };
const G2S = (gx, gy) => { const c = sgCam(); return [(gx - c.x) * c.z, (gy - c.y) * c.z]; };
function sgHome() { const c = sgCam(); c.z = 0.85; c.x = 0; c.y = -10; c.fresh = false; }
function sgFit(only) {
  const cv = sgCv(); if (!cv) return; const ds = (only || SG.N).filter(d => d.kind !== 'comment'); if (!ds.length) return;
  const x0 = Math.min(...ds.map(d => d.x)) - 40, y0 = Math.min(...ds.map(d => d.y)) - 40, x1 = Math.max(...ds.map(d => d.x + d.w)) + 40, y1 = Math.max(...ds.map(d => d.y + d.h)) + 60;
  const c = sgCam(), W = cv.clientWidth || 800, H = (cv.clientHeight || 600) - 56; c.z = Math.max(0.12, Math.min(1.1, Math.min(W / (x1 - x0), H / (y1 - y0)))); c.x = x0; c.y = y0 - 56 / c.z; c.fresh = false;
  if ((y1 - y0) * c.z < H) c.y = y0 - (H / c.z - (y1 - y0)) / 2 * 0;
}
function sgCentre(d) { const cv = sgCv(), c = sgCam(); c.x = d.x + d.w / 2 - cv.clientWidth / 2 / c.z; c.y = d.y + d.h / 2 - cv.clientHeight / 2 / c.z; }

// ---------- drawing ----------
let sgRAF = 0;
function sgRender() { if (sgRAF) return; sgRAF = requestAnimationFrame(() => { sgRAF = 0; sgDraw(); }); }
function sgDraw() {
  const cv = sgCv(); if (!cv || !SC.on) return; const W = cv.clientWidth, H = cv.clientHeight, dpr = window.devicePixelRatio || 1;
  if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const x = cv.getContext('2d'), c = sgCam(), z = c.z;
  x.setTransform(dpr, 0, 0, dpr, 0, 0); x.fillStyle = '#0f1214'; x.fillRect(0, 0, W, H);
  if (z > 0.35) { const g = 24 * z, ox = -c.x * z % g, oy = -c.y * z % g; x.fillStyle = '#242a2f'; for (let px = ox; px < W; px += g) for (let py = oy; py < H; py += g) x.fillRect(px, py, 1.2, 1.2); }
  if (!SC.M) return;
  x.setTransform(dpr * z, 0, 0, dpr * z, -c.x * z * dpr, -c.y * z * dpr);
  const vx0 = c.x - 50, vy0 = c.y - 50, vx1 = c.x + W / z + 50, vy1 = c.y + H / z + 50, inView = d => d.x < vx1 && d.x + d.w > vx0 && d.y < vy1 && d.y + d.h > vy0;
  const T = SC.testing ? SC.T : null;
  for (const d of SG.N) if ((d.kind === 'comment' || d.kind === 'frame') && inView(d)) drawFrame(x, d);
  // wires under the nodes
  const lit = SG.hl && SG.hl.size && !SG.drag ? SG.hl : null;
  for (const w of (lit ? SG.W.filter(q => !lit.has(q)).concat([...lit]) : SG.W)) {
    const p = w.pts; let bx0 = 1e9, bx1 = -1e9, by0 = 1e9, by1 = -1e9; for (const q of p) { bx0 = Math.min(bx0, q[0]); bx1 = Math.max(bx1, q[0]); by0 = Math.min(by0, q[1]); by1 = Math.max(by1, q[1]); }
    if (bx1 < vx0 || bx0 > vx1 || by1 < vy0 || by0 > vy1) continue;
    let col = COL[w.kind] || '#999', dash = null, lw = w.kind === 'exec' || w.kind === 'moment' ? 2 : 1.8;
    if (T) { const v = sgTestWire(w); if (v === true) col = w.kind === 'moment' || w.kind === 'exec' ? '#f4f6f8' : COL.T; else if (v === false) { col = w.kind === 'moment' || w.kind === 'exec' ? COL.momOff : COL.F; dash = [5, 4]; } }
    const selW = SC.sel.has('w:' + (w.ex ? 'e' : w.dt ? 'd' : 't') + w.i); if (selW) { col = COL.sel; lw = 3; }
    if (lit && lit.has(w)) { col = '#8fd8ff'; lw = Math.max(lw, 3); if (!T) dash = null; }
    x.strokeStyle = col; x.lineWidth = lw / Math.min(1, Math.max(z, 0.5)); x.setLineDash(dash || []);
    x.beginPath(); x.moveTo(p[0][0], p[0][1]);
    for (let i = 0; i < p.length - 1; i++) { const a = p[i], b = p[i + 1], hops = w.hops && w.hops[i];
      if (hops && z > 0.3) { const dir = b[0] > a[0] ? 1 : -1, hs = hops.slice().sort((u, v) => dir * (u - v)), r = 4;
        for (const hx of hs) { x.lineTo(hx - dir * r, a[1]); x.arc(hx, a[1], r, dir > 0 ? Math.PI : 0, dir > 0 ? 0 : Math.PI, dir > 0 ? false : true); } }
      x.lineTo(b[0], b[1]); }
    x.stroke(); x.setLineDash([]);
  }
  // the wire being drawn
  const dr = SG.drag;
  if (dr && dr.mode === 'wire') { x.strokeStyle = COL[dr.kind] || '#fff'; x.lineWidth = 2; x.setLineDash([6, 4]); x.beginPath(); x.moveTo(dr.p0[0], dr.p0[1]); const m = SG.wmouse; x.bezierCurveTo((dr.p0[0] + m[0]) / 2, dr.p0[1], (dr.p0[0] + m[0]) / 2, m[1], m[0], m[1]); x.stroke(); x.setLineDash([]); }
  for (const d of SG.N) if (d.kind !== 'comment' && d.kind !== 'frame' && inView(d)) drawNode(x, d, z, T);
  if (dr && dr.mode === 'box') { const [a, b] = [dr.g0, SG.wmouse]; x.strokeStyle = COL.sel; x.lineWidth = 1 / z; x.setLineDash([4 / z, 3 / z]); x.strokeRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])); x.setLineDash([]); x.fillStyle = '#4fc3f715'; x.fillRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])); }
  x.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (SG.N.length > 1 || SC.view === 'tg') drawMini(x, W, H);
}
function rr(x, X, Y, w, h, r) { x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r); x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); }
function drawFrame(x, d) {
  const sel = SC.sel.has('n:' + d.id);
  x.fillStyle = d.kind === 'frame' ? '#2b3a5018' : (d.ref.color || '#3a4046') + '33'; rr(x, d.x, d.y, d.w, d.h, 6); x.fill();
  x.strokeStyle = sel ? COL.sel : d.kind === 'frame' ? '#3d5170' : '#4a5258'; x.lineWidth = sel ? 2 : 1; x.setLineDash(d.kind === 'frame' ? [6, 4] : []); x.stroke(); x.setLineDash([]);
  x.fillStyle = d.kind === 'frame' ? '#9fb6d8' : '#cfd4d8'; x.font = 'bold 13px system-ui'; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(d.title, d.x + 10, d.y + 14);
}
function drawPin(x, X, Y, kind, filled, col, dir) {
  x.fillStyle = filled ? col : '#15181b'; x.strokeStyle = col; x.lineWidth = 1.5;
  if ((kind === 'exec' || kind === 'moment') && (dir === 'up' || dir === 'down')) { x.beginPath(); x.moveTo(X - 6, Y - 5); x.lineTo(X + 6, Y - 5); x.lineTo(X, Y + 5); x.closePath(); x.fill(); x.stroke(); }
  else if (kind === 'exec' || kind === 'moment') { x.beginPath(); x.moveTo(X - 5, Y - 6); x.lineTo(X + 5, Y); x.lineTo(X - 5, Y + 6); x.closePath(); x.fill(); x.stroke(); }
  else { x.beginPath(); x.arc(X, Y, 4.5, 0, 7); x.fill(); x.stroke(); }
}
function drawNode(x, d, z, T) {
  const sel = SC.sel.has('n:' + d.id), hov = SG.hover && SG.hover.d === d;
  const conn = SG.conn || (SG.conn = new Set());
  const st = T ? sgTestNode(d) : null;
  if (d.pill) { x.fillStyle = KINDCOL.start; rr(x, d.x, d.y, d.w, d.h, 12); x.fill(); x.strokeStyle = sel ? COL.sel : '#9a7a35'; x.lineWidth = sel ? 2.5 : 1; x.stroke();
    x.fillStyle = '#ffe2a8'; x.font = 'bold 12px system-ui'; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(d.title, d.x + 12, d.y + d.h / 2);
    for (const p of d.outs) drawPin(x, d.x + d.w, d.y + p.y, p.kind, conn.has(d.id + '|' + p.pin), COL[p.kind]); return; }
  const head = d.kind === 'action' ? (CATCOL[d.cat] || '#30404c') : (KINDCOL[d.kind] || '#30404c');
  x.globalAlpha = d.dim ? 0.5 : 1;
  x.fillStyle = d.chip ? '#1c1f22' : '#1b1e21'; rr(x, d.x, d.y, d.w, d.h, 6); x.fill();
  x.save(); rr(x, d.x, d.y, d.w, d.h, 6); x.clip(); x.fillStyle = head; x.fillRect(d.x, d.y, d.w, HEAD); x.restore();
  x.strokeStyle = sel ? COL.sel : st && st.col ? st.col : hov ? '#5a646d' : d.chip ? '#33383d' : '#3a4046'; x.lineWidth = sel ? 2.5 : st && st.col ? 2 : 1; rr(x, d.x, d.y, d.w, d.h, 6); x.stroke();
  // header: title and badge
  x.textBaseline = 'middle'; x.textAlign = 'left'; x.font = 'bold 12px system-ui'; x.fillStyle = d.chip ? '#9aa3ab' : '#f2f4f6';
  const tx = d.x + (d.ins.some(p => p.y === HEAD / 2) ? 16 : 10), maxT = d.w - (tx - d.x) - (d.badge ? 34 : 14) - (d.outs.some(p => p.y === HEAD / 2) ? 10 : 0);
  x.fillText(clip(x, d.title, maxT), tx, d.y + HEAD / 2);
  if (d.badge) { x.font = 'bold 12px system-ui'; x.textAlign = 'right'; x.fillStyle = '#ffd27a'; x.fillText(d.badge, d.x + d.w - 10, d.y + HEAD / 2); x.textAlign = 'left'; }
  if (d.untested && z > 0.4) { x.fillStyle = '#f0c060'; x.font = '10px system-ui'; x.textAlign = 'right'; x.fillText('untested', d.x + d.w - (d.outs.some(p => p.y === HEAD / 2) ? 14 : 8), d.y + HEAD + 9); x.textAlign = 'left'; }
  if (d.unknown && z > 0.4) { x.fillStyle = '#f08a7a'; x.font = '10px system-ui'; x.textAlign = 'right'; x.fillText('not in the catalogue', d.x + d.w - 10, d.y + HEAD + 9); x.textAlign = 'left'; }
  // pins with labels
  if (z > 0.3) { x.font = '11px system-ui';
    for (const p of d.ins) { if (p.px == null && p.y !== HEAD / 2 && p.label) { x.fillStyle = '#c2c8cd'; x.textAlign = 'left'; x.fillText(p.label, d.x + 12, d.y + p.y); } }
    for (const p of d.outs) { if (!p.label) continue; x.fillStyle = '#c2c8cd';
      if (p.dir === 'down') { x.textAlign = 'right'; x.fillText(p.label, d.x + p.px - 10, d.y + p.py - 8); }
      else if (p.px != null || p.y !== HEAD / 2) { x.textAlign = 'right'; x.fillText(p.label, d.x + d.w - 12, d.y + (p.py != null ? p.py : p.y)); } }
    x.textAlign = 'left'; }
  for (const p of d.ins) { const [X, Y] = pinXY(d, p, false); drawPin(x, X, Y, p.kind, conn.has(d.id + '|' + p.pin), COL[p.kind], p.dir); }
  for (const p of d.outs) { const [X, Y] = pinXY(d, p, true); drawPin(x, X, Y, p.kind, conn.has(d.id + '|' + p.pin), T && p.kind === 'bool' ? (sgTestVal(d.id, p.pin) ? COL.T : COL.F) : COL[p.kind], p.dir); }
  if (d.addRow && z > 0.4) { x.fillStyle = '#7d868e'; x.font = '11px system-ui'; x.fillText('+ add input', d.x + 10, d.y + d.addRow); }
  // body text
  if (d.lines && d.lines.length && z > 0.42) { x.font = '11px system-ui'; x.fillStyle = d.chip ? '#7d868e' : '#aeb6bd'; let y = d.y + (d.textTop || HEAD) + 11;
    for (const l of d.lines) { x.fillText(clip(x, l, d.w - 20), d.x + 10, y); y += 15; } }
  x.globalAlpha = 1;
  if (st && st.t && z > 0.3) { x.font = '11px system-ui'; x.fillStyle = st.col || '#9aa3ab'; x.fillText(st.t, d.x + 2, d.y + d.h + 12); }
  if (T && st && st.pick) { x.font = 'bold 10px system-ui'; const tw = Math.min(d.w - 12, x.measureText(st.pick).width + 14); const py = st.top ? d.y + 3 : d.y + d.h - 20; x.fillStyle = '#23303a'; rr(x, d.x + d.w - tw - 6, py, tw, 16, 4); x.fill(); x.fillStyle = '#cfe6ff'; x.textAlign = 'center'; x.fillText(st.pick, d.x + d.w - tw / 2 - 6, py + 8, tw - 6); x.textAlign = 'left'; }
  if (T && st && st.flip) { x.fillStyle = st.v ? '#1f3a25' : '#3a2020'; rr(x, d.x + d.w - 56, d.y + d.h - 20, 50, 16, 4); x.fill(); x.fillStyle = st.v ? COL.T : COL.F; x.font = 'bold 10px system-ui'; x.textAlign = 'center'; x.fillText(st.v ? 'TRUE' : 'FALSE', d.x + d.w - 31, d.y + d.h - 12); x.textAlign = 'left'; }
}
function clip(x, s, w) { s = String(s); if (w <= 10) return ''; if (x.measureText(s).width <= w) return s; let lo = 0, hi = s.length; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (x.measureText(s.slice(0, m) + '…').width <= w) lo = m; else hi = m - 1; } return s.slice(0, lo) + '…'; }
function drawMini(x, W, H) {                // a small overview in the corner once the graph is bigger than the screen
  const ds = SG.N.filter(d => d.kind !== 'comment' && d.kind !== 'frame'); if (ds.length < 8) return;
  const x0 = Math.min(...ds.map(d => d.x)), y0 = Math.min(...ds.map(d => d.y)), x1 = Math.max(...ds.map(d => d.x + d.w)), y1 = Math.max(...ds.map(d => d.y + d.h));
  const c = sgCam(), vw = W / c.z, vh = H / c.z; if (vw >= x1 - x0 && vh >= y1 - y0) return;
  const mw = 150, mh = Math.max(40, Math.min(100, mw * (y1 - y0) / (x1 - x0))), s = Math.min(mw / (x1 - x0), mh / (y1 - y0)), ox = W - mw - 12, oy = H - mh - 12;
  x.fillStyle = '#15181bd0'; x.fillRect(ox - 4, oy - 4, mw + 8, mh + 8); x.strokeStyle = '#2c3135'; x.strokeRect(ox - 4, oy - 4, mw + 8, mh + 8);
  for (const d of ds) { x.fillStyle = d.kind === 'trigger' || d.kind === 'group' ? '#5d7fae' : d.kind === 'action' ? '#6b7a5a' : '#4a5258'; x.fillRect(ox + (d.x - x0) * s, oy + (d.y - y0) * s, Math.max(1.5, d.w * s), Math.max(1.5, d.h * s)); }
  x.strokeStyle = '#e0a040'; x.lineWidth = 1.2; x.strokeRect(ox + (c.x - x0) * s, oy + (c.y - y0) * s, vw * s, vh * s);
  SG.mini = {ox, oy, s, x0, y0, mw, mh};
}

// ---------- hit testing ----------
function sgHit(g) {
  const z = sgCam().z, tol = 7 / Math.max(z, 0.4);
  for (let k = SG.N.length - 1; k >= 0; k--) { const d = SG.N[k]; if (d.kind === 'comment' || d.kind === 'frame') continue;
    if (g[0] < d.x - tol || g[0] > d.x + d.w + tol || g[1] < d.y - tol || g[1] > d.y + d.h + tol) continue;
    for (const p of d.ins) { const q = pinXY(d, p, false); if (Math.hypot(g[0] - q[0], g[1] - q[1]) < tol + 2) return {d, pin: p, out: false}; }
    for (const p of d.outs) { const q = pinXY(d, p, true); if (Math.hypot(g[0] - q[0], g[1] - q[1]) < tol + 2) return {d, pin: p, out: true}; }
    if (g[0] >= d.x && g[0] <= d.x + d.w && g[1] >= d.y && g[1] <= d.y + d.h) { if (d.addRow && g[1] > d.y + d.addRow - ROW / 2 && g[1] < d.y + d.addRow + ROW / 2) return {d, add: true}; return {d}; }
  }
  for (const w of SG.W) { const p = w.pts; for (let i = 0; i < p.length - 1; i++) { const [a, b] = [p[i], p[i + 1]]; const dd = segDist(g, a, b)[0]; if (dd < tol) return {w}; } }
  for (let k = SG.N.length - 1; k >= 0; k--) { const d = SG.N[k]; if (d.kind !== 'comment' && d.kind !== 'frame') continue;
    if (g[0] >= d.x && g[0] <= d.x + d.w && g[1] >= d.y && g[1] <= d.y + 28) return {d, frameHead: true};
    if (d.kind === 'comment' && Math.abs(g[0] - (d.x + d.w)) < 10 && Math.abs(g[1] - (d.y + d.h)) < 10) return {d, resize: true}; }
  return null;
}
// hovering lights the wires attached to what is under the mouse: a pin's wires, a node's wires, or a wire with every wire
// sharing one of its ends (wires that run on top of each other then show as one lit group)
function sgHlKey(h) { if (!h) return ''; if (h.pin) return 'p:' + h.d.id + '|' + h.pin.pin + '|' + h.out; if (h.w) return 'w:' + SG.W.indexOf(h.w); if (h.d && h.d.kind !== 'comment' && h.d.kind !== 'frame') return 'n:' + h.d.id; return ''; }
function sgHlWires(h) {
  const s = new Set(); if (!h) return s;
  if (h.pin) { for (const w of SG.W) if (h.out ? (w.a === h.d && w.op.pin === h.pin.pin) : (w.b === h.d && w.ip.pin === h.pin.pin)) s.add(w); }
  else if (h.w) { const w0 = h.w; for (const w of SG.W) if ((w.a === w0.a && w.op.pin === w0.op.pin) || (w.b === w0.b && w.ip.pin === w0.ip.pin)) s.add(w); }
  else if (h.d) { for (const w of SG.W) if (w.a === h.d || w.b === h.d) s.add(w); }
  return s;
}
const wireKey = w => 'w:' + (w.ex ? 'e' : w.dt ? 'd' : 't') + w.i;

// ---------- mouse ----------
function sgWire(cv) {
  cv.addEventListener('contextmenu', e => e.preventDefault());
  cv.addEventListener('mouseleave', () => { if (SG.hl || SG.hover) { SG.hl = null; SG.hlKey = ''; SG.hover = null; sgRender(); } });
  cv.addEventListener('wheel', e => { e.preventDefault(); const c = sgCam(), g0 = S2G(e.offsetX, e.offsetY); c.z = Math.max(0.1, Math.min(2.5, c.z * Math.exp(-e.deltaY * 0.0015))); const g1 = S2G(e.offsetX, e.offsetY); c.x += g0[0] - g1[0]; c.y += g0[1] - g1[1]; sgRender(); }, {passive: false});
  cv.addEventListener('mousedown', e => {
    cv.focus(); scClosePop(); const g = S2G(e.offsetX, e.offsetY); SG.wmouse = g;
    const mi = SG.mini; if (mi && e.button === 0 && e.offsetX > mi.ox && e.offsetX < mi.ox + mi.mw && e.offsetY > mi.oy && e.offsetY < mi.oy + mi.mh) { SG.drag = {mode: 'mini'}; miniJump(e); return; }
    if (e.button === 1 || e.button === 2 || SC.space) { const c = sgCam(); SG.drag = {mode: 'pan', sx: e.offsetX, sy: e.offsetY, cx: c.x, cy: c.y, moved: false, right: e.button === 2}; return; }
    const h = sgHit(g);
    if (SC.testing) { if (h && h.d) scTestClick(h.d); else SG.drag = {mode: 'pan', sx: e.offsetX, sy: e.offsetY, cx: sgCam().x, cy: sgCam().y}; return; }
    if (h && h.pin) { scWireStart(h, g, e); return; }
    if (h && h.add) { scAddInput(h.d); return; }
    if (h && h.resize) { scSnap(); SG.drag = {mode: 'resize', d: h.d, g0: g, w0: h.d.ref.w || 300, h0: h.d.ref.h || 160}; return; }
    if (h && h.d) { const key = 'n:' + h.d.id;
      if (e.shiftKey || e.ctrlKey) { if (SC.sel.has(key)) SC.sel.delete(key); else SC.sel.add(key); }
      else if (!SC.sel.has(key)) { SC.sel = new Set([key]); }
      const moving = [...SC.sel].filter(k => k.startsWith('n:')).map(k => SG.by[k.slice(2)] || SG.N.find(d => 'n:' + d.id === k)).filter(Boolean);
      if (h.d.kind === 'frame' || h.d.kind === 'comment') { const inside = SG.N.filter(d => d !== h.d && d.kind !== 'comment' && d.kind !== 'frame' && d.x >= h.d.x && d.y >= h.d.y && d.x + d.w <= h.d.x + h.d.w && d.y + d.h <= h.d.y + h.d.h); moving.push(...inside.filter(d => !moving.includes(d))); }
      SG.drag = {mode: 'move', g0: g, items: moving.map(d => ({d, x: d.x, y: d.y})), moved: false}; scSelChanged(); sgRender(); return; }
    if (h && h.w) { const key = wireKey(h.w); if (e.shiftKey) SC.sel.add(key); else SC.sel = new Set([key]); scSelChanged(); sgRender(); return; }
    if (!e.shiftKey) SC.sel = new Set(); SG.drag = {mode: 'box', g0: g, add: e.shiftKey}; scSelChanged(); sgRender();
  });
  cv.addEventListener('dblclick', e => { if (SC.testing) return; const h = sgHit(S2G(e.offsetX, e.offsetY)); if (!h || !h.d) { if (!h) scAddPopup(e.clientX, e.clientY, S2G(e.offsetX, e.offsetY)); return; }
    const d = h.d; if (d.kind === 'trigger') scOpen(d.id); else if (d.kind === 'group' || d.kind === 'frame') scToggleGroup(d.ref); else if (d.kind === 'comment' && h.frameHead) scRenameComment(d.ref); });
  window.addEventListener('mousemove', e => {
    if (!SC.on) return; const cv2 = sgCv(); if (!cv2) return; const r = cv2.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top; SG.mouse = [sx, sy]; SG.wmouse = S2G(sx, sy);
    const d = SG.drag;
    if (!d) { if (e.target === cv2) { const h = sgHit(SG.wmouse), hv = h && h.d ? {d: h.d} : null; if ((hv && hv.d) !== (SG.hover && SG.hover.d)) { SG.hover = hv; sgRender(); }
      const hk = sgHlKey(h); if (hk !== SG.hlKey) { SG.hlKey = hk; SG.hl = sgHlWires(h); sgRender(); }
      cv2.style.cursor = SC.space ? 'grab' : h && (h.pin || h.add) ? 'crosshair' : h && h.resize ? 'nwse-resize' : h && (h.d || h.w) ? 'pointer' : 'default'; } return; }
    if (d.mode === 'pan') { const c = sgCam(); if (Math.abs(sx - d.sx) + Math.abs(sy - d.sy) > 3) d.moved = true; c.x = d.cx - (sx - d.sx) / c.z; c.y = d.cy - (sy - d.sy) / c.z; sgRender(); }
    else if (d.mode === 'mini') miniJump(e);
    else if (d.mode === 'move') { const dx = SG.wmouse[0] - d.g0[0], dy = SG.wmouse[1] - d.g0[1]; if (!d.moved && Math.abs(dx) + Math.abs(dy) < 3 / sgCam().z) return;
      if (!d.moved) { scSnap(); d.moved = true; }
      for (const it of d.items) { it.d.x = Math.round((it.x + dx) / 4) * 4; it.d.y = Math.round((it.y + dy) / 4) * 4; scSetPos(it.d); } sgRoute(); sgRender(); }
    else if (d.mode === 'resize') { const r_ = d.d.ref; r_.w = Math.max(120, d.w0 + SG.wmouse[0] - d.g0[0]); r_.h = Math.max(60, d.h0 + SG.wmouse[1] - d.g0[1]); d.d.w = r_.w; d.d.h = r_.h; sgRender(); }
    else if (d.mode === 'wire' || d.mode === 'box') sgRender();
  });
  window.addEventListener('mouseup', e => {
    const d = SG.drag; if (!d || !SC.on) return; SG.drag = null;
    if (d.mode === 'pan' && d.right && !d.moved) { const cv2 = sgCv(), r = cv2.getBoundingClientRect(); scAddPopup(e.clientX, e.clientY, S2G(e.clientX - r.left, e.clientY - r.top)); return; }
    if (d.mode === 'move' && d.moved) { scChanged(true); }
    if (d.mode === 'resize') scChanged(true);
    if (d.mode === 'wire') scWireEnd(d, e);
    if (d.mode === 'box') { const [a, b] = [d.g0, SG.wmouse], X0 = Math.min(a[0], b[0]), X1 = Math.max(a[0], b[0]), Y0 = Math.min(a[1], b[1]), Y1 = Math.max(a[1], b[1]);
      if (X1 - X0 > 3 || Y1 - Y0 > 3) { for (const n of SG.N) if (n.kind !== 'frame' && n.x < X1 && n.x + n.w > X0 && n.y < Y1 && n.y + n.h > Y0) SC.sel.add('n:' + n.id); scSelChanged(); } }
    sgRender();
  });
}
function miniJump(e) { const mi = SG.mini, cv = sgCv(); if (!mi || !cv) return; const r = cv.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top, c = sgCam();
  c.x = mi.x0 + (sx - mi.ox) / mi.s - cv.clientWidth / 2 / c.z; c.y = mi.y0 + (sy - mi.oy) / mi.s - cv.clientHeight / 2 / c.z; sgRender(); }
