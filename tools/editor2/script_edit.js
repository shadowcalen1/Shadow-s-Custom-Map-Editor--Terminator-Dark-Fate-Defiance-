"use strict";
// Script editor (📄5.2g §4-5, phase 3): editing. Wires, adding and deleting nodes, copy and paste, the properties panel with
// the parameter pickers (📄5.2j §3), Test logic, the Messages menu, and View map with picking on the map.

// ---------- ids ----------
function scNewId(prefix, taken) { let k = 1; while (taken.has(prefix + k)) k++; return prefix + k; }
function tgIds() { return new Set([...SC.M.tgraph.nodes.map(n => n.id), ...SC.M.triggers.map(t => t.id), ...(SC.M.tgraph.comments || []).map(c => c.id)]); }
function scNextGuid() {
  let mx = 0; const see = v => { const n = parseInt(v, 10); if (!isNaN(n) && n > mx) mx = n; };
  for (const t of SC.M.triggers) see(t.guid); for (const n of SC.M.tgraph.nodes) see(n.guid); for (const w of SC.M.tgraph.wires) see((w.cond || {}).guid);
  for (const G of Object.values(SC.M.graphs)) { for (const n of G.nodes || []) see(n.guid); for (const g of G.end_guids || []) see(g); for (const g of G.order_guids || []) see(g); }
  return String(mx + 1);
}
function scUniqueName(base) { const used = new Set(SC.M.triggers.map(t => t.name)); let n = base, k = 2; while (used.has(n)) n = base + '_' + k++; return n; }

// ---------- new things ----------
function scNewTrigger(at, noSel) {
  if (S.tool === 'messages') app.setTool('triggers');
  scSnap(); const M = SC.M, id = scNewId('t', tgIds()), g = at || (() => { if (SC.view !== 'tg') return [40, 40]; const cv = sgCv(); return S2G(cv.clientWidth / 2 - 90, cv.clientHeight / 2 - 30); })();
  let gx = Math.round(g[0]), gy = Math.round(g[1]);                // a free place near there
  const busy = (x, y) => SC.M.triggers.some(q => Math.abs((q.x || 0) - x) < 200 && Math.abs((q.y || 0) - y) < 70) || SC.M.tgraph.nodes.some(q => Math.abs((q.x || 0) - x) < 200 && Math.abs((q.y || 0) - y) < 50);
  if (busy(gx, gy)) { const cv = sgCv(), c = sgCam(), x0 = c.x + 20, y0 = c.y + 60, x1 = c.x + cv.clientWidth / c.z - 220, y1 = c.y + cv.clientHeight / c.z - 80, cand = [];
    for (let y = y0; y < y1; y += 40) for (let x = x0; x < x1; x += 60) cand.push([x, y]); cand.sort((p, q) => Math.hypot(p[0] - gx, p[1] - gy) - Math.hypot(q[0] - gx, q[1] - gy));
    const f = cand.find(([x, y]) => !busy(x, y)); if (f) { gx = Math.round(f[0]); gy = Math.round(f[1]); } }
  const t = {id, guid: scNextGuid(), name: scUniqueName('trigger'), fires: {mode: 'once', n: 1, delay: 0}, pins: {stop: false, until: false, started: false, finished: false, listening: false}, x: gx, y: gy};
  M.triggers.push(t); M.graphs[id] = {nodes: [{id: 's', kind: 'start'}], exec: [], data: []};
  if (SC.view !== 'tg') SC.view = 'tg';
  if (!noSel) SC.sel = new Set(['n:' + id]); scChanged(); scCrumb(); scBar();
  setTimeout(() => { const f = scEl('pName'); if (f && !noSel) { f.focus(); f.select(); } }, 30); return t;
}
function scNewVariable() {
  scSnap(); const used = new Set(SC.M.variables.map(v => v.name)); let n = 'var_1', k = 1; while (used.has(n)) n = 'var_' + ++k;
  SC.M.variables.push({name: n, type: 'int', default: '0', scope: 'mission'}); SC.sel = new Set(['v:' + n]); scChanged(false); scLeft(); scSide();
  setTimeout(() => { const f = scEl('pVName'); if (f) { f.focus(); f.select(); } }, 30);
}
function scDefaults(e) { return (e && e.params || []).map(p => p.type === 'select' && p.choices && p.choices.length ? p.choices[0] : 'prm=?'); }
// add a node of a kind ('action:a_x', 'condition:c_y', 'logic:AND', 'branch', ...) at a graph point; link = {from: [id, pin], kind} to wire it up
function scAddKind(kind, g, link) {
  if (!SC.M) return; scSnap();
  const [k, arg] = kind.split(':'), x = Math.round(g[0]), y = Math.round(g[1]);
  if (SC.view === 'tg') {
    const M = SC.M, id = scNewId('n', tgIds()); let n = null;
    if (k === 'condition') { const e = SC.E[arg]; n = {id, kind: 'condition', cond: arg, params: scDefaults(e)}; }
    else if (k === 'logic') n = {id, kind: 'logic', op: arg, inputs: arg === 'NOT' || arg === 'LATCH' ? 1 : 2};
    else if (k === 'compare') n = {id, kind: 'compare', var: (M.variables[0] || {}).name || '', op: '==', value: '1'};
    else if (k === 'var') n = {id, kind: 'var', var: ((M.variables.find(v => v.type === 'bool') || M.variables[0]) || {}).name || ''};
    else if (k === 'pulse') n = {id, kind: 'pulse', seconds: '30'};
    else if (k === 'start') n = {id, kind: 'start'};
    else if (k === 'trigger') { SC.undo.pop(); const t = scNewTrigger([x, y], true); if (link) scLink(link, t.id, link.kind === 'moment' ? 'listen' : 'run_when'); SC.sel = new Set(['n:' + t.id]); scChanged(); return t; }
    else if (k === 'comment') { const c = {id: scNewId('c', tgIds()), x, y, w: 320, h: 180, title: 'Comment'}; (M.tgraph.comments = M.tgraph.comments || []).push(c); SC.sel = new Set(['n:C:' + c.id]); scChanged(); return c; }
    if (!n) return; n.x = x; n.y = y; M.tgraph.nodes.push(n);
    if (link) { const ins = k === 'logic' ? 'in1' : null; if (ins && link.out) scLink(link, id, ins); else if (!link.out && link.to) scLinkFrom(id, 'out', link.to); }
    SC.sel = new Set(['n:' + id]); scChanged(); return n;
  }
  const G = graphOf(SC.view), id = scNewId(k === 'action' ? 'a' : k === 'condition' || k === 'compare' || k === 'logic' || k === 'var' ? 'd' : {cases: 'sw', choice: 'ch', random: 'rn', objective: 'ob'}[k] || k[0], new Set(G.nodes.map(n => n.id).concat((G.comments || []).map(c => c.id))));
  let n = null;
  if (k === 'action') n = {id, kind: 'action', action: arg, params: scDefaults(SC.E[arg])};
  else if (k === 'condition') n = {id, kind: 'condition', cond: arg, params: scDefaults(SC.E[arg])};
  else if (k === 'logic') n = {id, kind: 'logic', op: arg, inputs: arg === 'NOT' ? 1 : 2};
  else if (k === 'compare') n = {id, kind: 'compare', var: (SC.M.variables[0] || {}).name || '', op: '==', value: '1'};
  else if (k === 'var') n = {id, kind: 'var', var: (SC.M.variables[0] || {}).name || ''};
  else if (k === 'set') n = {id, kind: 'set', var: (SC.M.variables[0] || {}).name || '', mode: 'set', value: '1'};
  else if (k === 'wait') n = {id, kind: 'wait', seconds: '5'};
  else if (k === 'waituntil') n = {id, kind: 'waituntil'};
  else if (k === 'branch') n = {id, kind: 'branch'};
  else if (k === 'loop') n = {id, kind: 'loop', mode: 'times', n: 3};
  else if (k === 'loopw') n = {id, kind: 'loop', mode: 'while'};
  else if (k === 'signal') n = {id, kind: 'signal', name: 'signal ' + (G.nodes.filter(q => q.kind === 'signal').length + 1)};
  else if (k === 'end') n = {id, kind: 'end'};
  else if (k === 'victory' || k === 'defeat') n = {id, kind: k};
  else if (k === 'sidewins') n = {id, kind: 'sidewins', side: 1};
  else if (k === 'objective') n = {id, kind: 'objective', mode: 'show', key: ((SC.MSG || {}).objectives || [{}])[0] && ((SC.MSG || {}).objectives || [{}])[0].key || '', icon: 'ui/pictures/trigger_pic/objective_primary_attention', target: 'zone', name: '', priority: 'Priority', marker: true};
  else if (k === 'random') n = {id, kind: 'random', n: 2};
  else if (k === 'cases') { const v = SC.M.variables[0] || {}; n = {id, kind: 'cases', var: v.name || '', cases: v.type === 'string' ? ['a', 'b'] : ['1', '2']}; }
  else if (k === 'choice') n = {id, kind: 'choice', dialog: '', answers: ['', '']};
  else if (k === 'comment') { const c = {id: scNewId('c', new Set((G.comments || []).map(c_ => c_.id))), x, y, w: 320, h: 180, title: 'Comment'}; (G.comments = G.comments || []).push(c); SC.sel = new Set(['n:C:' + c.id]); scChanged(); return c; }
  if (!n) return; n.x = x; n.y = y; if (VERT()) { n.vx = x; n.vy = y; } G.nodes.push(n);
  if (link) {
    const isData = ['condition', 'compare', 'logic', 'var'].includes(n.kind);
    if (link.out && link.kind === 'exec' && !isData) scLink(link, id, 'in');
    else if (link.out && link.kind === 'data' && n.kind === 'logic') scLink(link, id, 'in1');
    else if (!link.out && link.to && link.kind === 'data' && isData) scLinkFrom(id, 'out', link.to);
    else if (!link.out && link.to && link.kind === 'exec' && !isData) scLinkFrom(id, ['random', 'choice', 'cases'].includes(n.kind) ? 'c1' : 'next', link.to);
  }
  SC.sel = new Set(['n:' + id]); scChanged(); return n;
}

// ---------- wires ----------
function scInKind(d, pin) { const p = d.ins.find(q => q.pin === pin); return p && p.kind; }
function scWireStart(h, g, e) {
  const d = h.d;
  if (d.kind === 'group') { flash('Unfold the family (double-click it) to wire its triggers one by one'); return; }
  if (!h.out) {                                     // from an input: pick up the wire that ends here, or start a wire backwards
    const ws = SG.W.filter(w => w.b === d && w.ip.pin === h.pin.pin);
    if (ws.length && !e.altKey) { const w = ws[ws.length - 1]; scSnap(); scRemoveWire(w); sgBuild();
      const a = SG.by[w.a.id] || w.a; SG.drag = {mode: 'wire', out: true, from: [w.from[0], w.from[1]], kind: w.op.kind === 'moment' ? 'moment' : w.op.kind, p0: pinXY(a, a.outs.find(o => o.pin === w.op.pin) || w.op, true), picked: true}; sgRender(); return; }
    SG.drag = {mode: 'wire', out: false, to: [d.id, h.pin.pin], kind: h.pin.kind, p0: pinXY(d, h.pin, false)}; return;
  }
  SG.drag = {mode: 'wire', out: true, from: [d.id, h.pin.pin], kind: h.pin.kind, p0: pinXY(d, h.pin, true)};
}
function scCompatible(outKind, inKind, inPin) {
  if (SC.view === 'tg') { if (outKind === 'moment') return inKind === 'moment'; if (outKind === 'bool') return inKind === 'bool'; return false; }
  return outKind === inKind;
}
function scWireEnd(dr, e) {
  let h = sgHit(SG.wmouse);
  if (h && h.d && !h.pin && h.d.kind !== 'comment' && h.d.kind !== 'frame') {        // dropped on a node: its first pin that fits
    const ps = dr.out ? h.d.ins : h.d.outs, src = dr.kind, p = ps.find(q => dr.out ? scCompatible(src, q.kind, q.pin) : scCompatible(q.kind, src, ''));
    if (p) h = {d: h.d, pin: p, out: !dr.out}; }
  if (h && h.pin && h.out !== dr.out) {
    const a = dr.out ? dr.from : [h.d.id, h.pin.pin], b = dr.out ? [h.d.id, h.pin.pin] : dr.to;
    const ad = SG.by[a[0]], bd = SG.by[b[0]]; if (!ad || !bd || ad === bd) { if (dr.picked) scChanged(); return; }
    const ok = ad.outs.find(o => o.pin === a[1]), ik = bd.ins.find(o => o.pin === b[1]);
    if (bd.kind === 'group' || ad.kind === 'group') { flash('Unfold the family to wire its triggers'); if (dr.picked) scChanged(); return; }
    if (!ok || !ik || !scCompatible(ok.kind, ik.kind, ik.pin)) { flash(SC.view === 'tg' ? 'Listen and Stop take moments (Start, Started, Finished, a Signal: white); Run when, Until and logic inputs take true/false (blue)' : 'Exec wires (white) join actions; data wires (green) carry a condition into Branch, Loop, Wait until or logic'); if (dr.picked) scChanged(); return; }
    if (SC.view === 'tg' && ad.kind === 'start' && b[1] === 'stop') { flash('Start can only switch triggers on (into Listen)'); if (dr.picked) scChanged(); return; }
    if (!dr.picked) scSnap(); scLink({from: a, kind: ok.kind, out: true}, b[0], b[1]); scChanged(); return;
  }
  if (dr.picked) { scChanged(); return; }                  // a wire picked up and dropped on nothing is deleted
  const cv = sgCv(), r = cv.getBoundingClientRect();
  if (h && h.d && !h.pin) { flash('Nothing on that node fits this pin'); return; }
  if (!h || !h.d) scAddPopup(e.clientX, e.clientY, SG.wmouse.slice(), dr.out ? {from: dr.from, kind: dr.kind, out: true} : {to: dr.to, kind: dr.kind, out: false});
}
function scLink(link, toId, toPin) {                       // a wire from link.from into (toId, toPin); single-wire inputs lose their old wire
  const M = SC.M, from = link.from;
  if (SC.view === 'tg') {
    const multi = toPin === 'listen' || toPin === 'stop';
    if (!multi) M.tgraph.wires = M.tgraph.wires.filter(w => !(w.to[0] === toId && w.to[1] === toPin) || w.race);
    if (M.tgraph.wires.some(w => w.from[0] === from[0] && w.from[1] === from[1] && w.to[0] === toId && w.to[1] === toPin)) return;
    M.tgraph.wires.push({from: [from[0], from[1]], to: [toId, toPin]}); return;
  }
  const G = graphOf(SC.view);
  if (toPin === 'in') { G.exec = G.exec.filter(x => !(x.from[0] === from[0] && x.from[1] === from[1])); G.exec.push({from: [from[0], from[1]], to: toId}); return; }
  G.data = (G.data || []).filter(x => !(x.to[0] === toId && x.to[1] === toPin)); G.data.push({from: [from[0], from[1]], to: [toId, toPin]});
}
function scLinkFrom(fromId, fromPin, to) { scLink({from: [fromId, fromPin]}, to[0], to[1]); }
function scRemoveWire(w) {
  const M = SC.M;
  if (w.ex) { const G = graphOf(SC.view); G.exec.splice(G.exec.indexOf(G.exec.find(x => x.from[0] === w.from[0] && x.from[1] === w.from[1] && x.to === w.to[0])), 1); return; }
  if (w.dt) { const G = graphOf(SC.view); G.data = G.data.filter(x => !(x.from[0] === w.from[0] && x.from[1] === w.from[1] && x.to[0] === w.to[0] && x.to[1] === w.to[1])); return; }
  const mw = M.tgraph.wires[w.i]; if (!mw) return;
  if (mw.via) scRemoveSwitchNode(mw.from[0], mw.via);         // the switch action this wire stands for goes too
  M.tgraph.wires.splice(w.i, 1);
}
function scRemoveSwitchNode(tid, nid) { const G = SC.M.graphs[tid]; if (!G) return; scSpliceOut(G, nid); }
function scSpliceOut(G, nid) {                              // a node out of a chain: what led into it now leads to what followed it
  const nx = G.exec.find(e => e.from[0] === nid && e.from[1] === 'next');
  for (const e of G.exec) if (e.to === nid) e.to = nx ? nx.to : null;
  G.exec = G.exec.filter(e => e.to && e.from[0] !== nid);
  G.data = (G.data || []).filter(e => e.from[0] !== nid && e.to[0] !== nid);
  G.nodes = G.nodes.filter(n => n.id !== nid);
}
function scAddInput(d) { if (d.ref.op === 'NOT') return; scSnap(); d.ref.inputs = (d.ref.inputs || 2) + 1; scChanged(); }

// ---------- delete ----------
function scDelete() {
  if (!SC.M || !SC.sel.size) return; scSnap(); const M = SC.M; let n = 0;
  for (const key of [...SC.sel]) {
    if (key.startsWith('v:')) { const nm = key.slice(2); M.variables = M.variables.filter(v => v.name !== nm); n++; continue; }
    if (key.startsWith('w:')) { const w = SG.W.find(q => wireKey(q) === key); if (w) { scRemoveWire(w); n++; } sgBuild(); continue; }
    const id = key.slice(2);
    if (id.startsWith('C:')) { const c = id.slice(2); if (SC.view === 'tg') M.tgraph.comments = (M.tgraph.comments || []).filter(x => x.id !== c); else { const G = graphOf(SC.view); G.comments = (G.comments || []).filter(x => x.id !== c); } n++; continue; }
    if (id.startsWith('F:') || id.startsWith('G:')) continue;
    if (SC.view === 'tg') {
      const t = trigById(id);
      if (t) { M.triggers = M.triggers.filter(x => x.id !== id); delete M.graphs[id];
        for (const w of M.tgraph.wires.filter(w => w.to[0] === id && w.via)) scRemoveSwitchNode(w.from[0], w.via);
        M.tgraph.wires = M.tgraph.wires.filter(w => w.from[0] !== id && w.to[0] !== id);
        for (const G of Object.values(M.graphs)) for (const nd of G.nodes.filter(q => q.kind === 'switch' && q.target === id)) scSpliceOut(G, nd.id);
        const owned = M.tgraph.nodes.filter(q => q.owner === id && !M.tgraph.wires.some(w => w.from[0] === q.id && w.to[0] !== id));
        for (const o of owned) { M.tgraph.nodes = M.tgraph.nodes.filter(q => q !== o); M.tgraph.wires = M.tgraph.wires.filter(w => w.from[0] !== o.id && w.to[0] !== o.id); }
        for (const G of M.tgraph.groups || []) G.members = G.members.filter(m => m !== id); M.tgraph.groups = (M.tgraph.groups || []).filter(G => G.members.length);
        n++; continue; }
      M.tgraph.nodes = M.tgraph.nodes.filter(q => q.id !== id); M.tgraph.wires = M.tgraph.wires.filter(w => w.from[0] !== id && w.to[0] !== id); n++;
    } else {
      if (id === 's') { flash('The start of a trigger\'s graph stays'); continue; }
      const G = graphOf(SC.view), nd = G.nodes.find(q => q.id === id); if (!nd) continue;
      if (nd.kind === 'switch') M.tgraph.wires = M.tgraph.wires.filter(w => !(w.from[0] === SC.view && w.via === id));
      if (nd.kind === 'signal') M.tgraph.wires = M.tgraph.wires.filter(w => !(w.from[0] === SC.view && w.from[1] === 'sig:' + id));
      scSpliceOut(G, id); n++;
    }
  }
  SC.sel = new Set(); if (n) scChanged(); else SC.undo.pop();
}

// ---------- copy and paste (nodes; within a trigger's graph and across triggers; on the Trigger Graph conditions, logic and triggers) ----------
function scCopy() {
  if (!SC.M) return; const ids = new Set(scSelNodes().map(d => d.id).filter(i => !/^[CFG]:/.test(i) && i !== 's')); if (!ids.size) return;
  if (SC.view === 'tg') { const M = SC.M;
    SC.clip = {kind: 'tg', nodes: M.tgraph.nodes.filter(n => ids.has(n.id)).map(n => JSON.parse(JSON.stringify(n))), triggers: M.triggers.filter(t => ids.has(t.id)).map(t => JSON.parse(JSON.stringify(t))),
      graphs: Object.fromEntries(M.triggers.filter(t => ids.has(t.id)).map(t => [t.id, JSON.parse(JSON.stringify(M.graphs[t.id] || {}))])),
      wires: M.tgraph.wires.filter(w => ids.has(w.from[0]) && ids.has(w.to[0]) && !w.via && !w.race).map(w => JSON.parse(JSON.stringify(w)))}; }
  else { const G = graphOf(SC.view); SC.clip = {kind: 'tr', nodes: G.nodes.filter(n => ids.has(n.id) && n.kind !== 'switch').map(n => JSON.parse(JSON.stringify(n))),
      exec: G.exec.filter(e => ids.has(e.from[0]) && ids.has(e.to)).map(e => JSON.parse(JSON.stringify(e))), data: (G.data || []).filter(e => ids.has(e.from[0]) && ids.has(e.to[0])).map(e => JSON.parse(JSON.stringify(e)))}; }
  flash(`${ids.size} node${ids.size > 1 ? 's' : ''} copied`);
}
function scPaste(off) {
  const C = SC.clip; if (!C || !SC.M) return; if ((C.kind === 'tg') !== (SC.view === 'tg')) { flash(C.kind === 'tg' ? 'Those came from the Trigger Graph: paste them there' : 'Actions paste into a trigger\'s graph'); return; }
  scSnap(); const map = {}, sel = new Set(); const all = C.nodes.concat(C.triggers || []); if (!all.length) return;
  const PXc = n => (VERT() && n.vx != null ? n.vx : n.x) || 0, PYc = n => (VERT() && n.vy != null ? n.vy : n.y) || 0;
  const x0 = Math.min(...all.map(PXc)), y0 = Math.min(...all.map(PYc)), g = off ? [x0 + off, y0 + off] : SG.wmouse;
  const at = n => [Math.round(g[0] + PXc(n) - x0), Math.round(g[1] + PYc(n) - y0)];
  if (C.kind === 'tg') { const M = SC.M, taken = tgIds();
    for (const n of C.nodes) { const q = JSON.parse(JSON.stringify(n)); q.id = scNewId('n', taken); taken.add(q.id); map[n.id] = q.id; [q.x, q.y] = at(n); delete q.guid; delete q.owner; delete q.race; M.tgraph.nodes.push(q); sel.add('n:' + q.id); }
    for (const t of C.triggers) { const q = JSON.parse(JSON.stringify(t)); q.id = scNewId('t', taken); taken.add(q.id); map[t.id] = q.id; [q.x, q.y] = at(t); q.guid = scNextGuid(); q.name = scUniqueName(t.name); delete q.attrs;
      M.triggers.push(q); const G = JSON.parse(JSON.stringify(C.graphs[t.id] || {nodes: [{id: 's', kind: 'start'}], exec: []}));
      for (const sw of G.nodes.filter(n => n.kind === 'switch')) scSpliceOut(G, sw.id);
      for (const n of G.nodes) { delete n.guid; } delete G.orig; delete G.end_guids; delete G.order_guids; M.graphs[q.id] = G; sel.add('n:' + q.id); }
    for (const w of C.wires) M.tgraph.wires.push({from: [map[w.from[0]], w.from[1]], to: [map[w.to[0]], w.to[1]]});
  } else { const G = graphOf(SC.view), taken = new Set(G.nodes.map(n => n.id));
    for (const n of C.nodes) { const q = JSON.parse(JSON.stringify(n)); q.id = scNewId(n.kind === 'action' ? 'a' : 'p', taken); taken.add(q.id); map[n.id] = q.id; [q.x, q.y] = at(VERT() && n.vx != null ? {x: n.vx, y: n.vy} : n); if (VERT()) { q.vx = q.x; q.vy = q.y; } delete q.guid; delete q.seq; G.nodes.push(q); sel.add('n:' + q.id); }
    for (const e of C.exec) G.exec.push({from: [map[e.from[0]], e.from[1]], to: map[e.to]});
    for (const e of C.data) (G.data = G.data || []).push({from: [map[e.from[0]], e.from[1]], to: [map[e.to[0]], e.to[1]]});
  }
  SC.sel = sel; scChanged();
}

// ---------- families and comments ----------
function scToggleGroup(G) { scSnap(); G.collapsed = !G.collapsed; scChanged(); }
function scRenameComment(c) { SC.sel = new Set(['n:C:' + c.id]); scSide(); sgRender(); setTimeout(() => { const f = scEl('pCT'); if (f) { f.focus(); f.select(); } }, 20); }

// ---------- the Add node list ----------
function scAddPopup(cx, cy, g, link, only) {
  if (!SC.M || SC.testing) return; const p = scEl('scPop'), m = scEl('scGraphWrap').getBoundingClientRect(); SC.addAt = g; SC.addLink = link || null;
  p.hidden = false; p.style.left = Math.max(4, Math.min(cx - m.left, m.width - 380)) + 'px'; p.style.top = Math.max(4, Math.min(cy - m.top, m.height - 420)) + 'px';
  p.innerHTML = `<div class="addBox"><input class="fld" id="scAddQ" placeholder="${only === 'condition' ? 'Find a condition' : only === 'action' ? 'Find an action' : 'Find a node: the game\'s actions and conditions, logic, flow'}" autocomplete="off"><div class="addList" id="scAddL"></div>
    <div class="dim" style="font-size:11px;padding:4px 2px">Enter adds the first; the text is the game's own description. ${link ? 'The new node is wired to the pin you dragged from.' : ''}</div></div>`;
  const q = scEl('scAddQ'); SC.addOnly = only || null; q.oninput = () => scAddList(q.value); q.onkeydown = e => { if (e.key === 'Enter') { const f = scEl('scAddL').querySelector('[data-k]'); if (f) f.click(); } if (e.key === 'Escape') scClosePop(); e.stopPropagation(); };
  scAddList(''); setTimeout(() => q.focus(), 10);
}
function scAddItems() {
  const tg = SC.view === 'tg', out = [], L = SC.addLink, only = SC.addOnly, plays = (cfgById(SC.cfg) || {}).plays_as || 'uprising';
  const fits = k => { if (!L) return true; if (L.kind === 'moment') return k === 'trigger'; if (L.kind === 'bool') return L.out ? ['logic', 'trigger'].includes(k) : ['condition', 'compare', 'var', 'pulse', 'logic'].includes(k);
    if (L.kind === 'exec') return !['condition', 'compare', 'var', 'logic'].includes(k); if (L.kind === 'data') return L.out ? k === 'logic' : ['condition', 'compare', 'var', 'logic'].includes(k); return true; };
  const ent = (sort) => Object.entries(SC.E).filter(([n, e]) => e.sort === sort && !e.hidden && e.category !== 'Hidden' && n !== 'c_triggerState' && n !== 'c_triggerTimeOut')
    .map(([n, e]) => ({k: (sort === 'action' ? 'action:' : 'condition:') + n, t: e.title || n, d: e.text, cat: e.category, untested: e.untested, gm: (e.modes || []).every(x => x === 'global_map'), camp: e.campaign_only, kind: sort === 'action' ? 'action' : 'condition'}));
  if (tg) { if (!only || only === 'condition') out.push(...ent('condition'));
    if (!only) out.push({k: 'trigger', t: 'Trigger', d: 'A new event: when listening and its Run when holds, its graph runs', cat: 'Triggers', kind: 'trigger'},
      ...['AND', 'OR', 'NOT', 'NAND', 'NOR', 'XOR', 'XNOR'].map(o => ({k: 'logic:' + o, t: o, d: 'logic', cat: 'Logic', kind: 'logic'})),
      {k: 'logic:FIRST', t: 'First of', d: 'whichever input turns true first wins, and stays', cat: 'Logic', kind: 'logic'}, {k: 'logic:LATCH', t: 'Latch', d: 'once true, stays true', cat: 'Logic', kind: 'logic'},
      {k: 'compare', t: 'Compare a variable', d: 'variable against a value', cat: 'Variables', kind: 'compare'}, {k: 'var', t: 'Variable is true', d: 'a true/false variable', cat: 'Variables', kind: 'var'},
      {k: 'pulse', t: 'Pulse', d: 'true N seconds after the trigger is switched on, then after each run ends (one trigger only)', cat: 'Flow and timing', kind: 'pulse'},
      {k: 'start', t: 'Start', d: 'a moment at the start of the battle', cat: 'Flow and timing', kind: 'start'}, {k: 'comment', t: 'Comment', d: 'a box with a title', cat: 'Notes', kind: 'comment'}); }
  else { if (!only || only === 'action') out.push(...ent('action'));
    if (!only) out.push(...[['branch', 'Branch', 'True or False by a condition'], ['wait', 'Wait', 'pause N seconds'], ['waituntil', 'Wait until', 'pause until a condition holds'], ['loop', 'Loop N times', ''], ['loopw', 'Loop while', 'while a condition holds'],
      ['random', 'Random', 'one of N outputs at random'], ['cases', 'Switch', 'one output per value of a variable, and Default'], ['choice', 'Choice', 'a dialog with answers: one output per answer'],
      ['objective', 'Objective', 'show or hide an objective with its marker'],
      ['signal', 'Signal', 'a named point: an output on the trigger node'], ['end', 'End', 'stop this run'], ['set', 'Set variable', 'set, add, subtract, random or an expression'], ['victory', 'Victory', 'the battle is won'], ['defeat', 'Defeat', 'the battle is lost'],
      ...(plays === 'skirmish' ? [['sidewins', 'Side wins', 'Skirmish: side 1 or 2 wins (the seat check)']] : []), ['comment', 'Comment', 'a box with a title']].map(([k, t, d]) => ({k, t, d, cat: 'Flow', kind: k})),
      ...ent('condition').map(o => Object.assign(o, {cat: 'Conditions (for Branch, Loop, Wait until)'})), {k: 'compare', t: 'Compare a variable', d: 'for Branch, Loop, Wait until', cat: 'Conditions (for Branch, Loop, Wait until)', kind: 'compare'},
      ...['AND', 'OR', 'NOT'].map(o => ({k: 'logic:' + o, t: o, d: 'logic', cat: 'Conditions (for Branch, Loop, Wait until)', kind: 'logic'}))); }
  return out.filter(o => fits(o.kind));
}
function scAddList(q) {
  const el = scEl('scAddL'); if (!el) return; q = q.toLowerCase().trim(); const plays = (cfgById(SC.cfg) || {}).plays_as || 'uprising';
  let items = scAddItems(); if (q) items = items.filter(o => (o.t + ' ' + (o.d || '') + ' ' + o.k).toLowerCase().includes(q));
  items = items.filter(o => !(o.gm && plays === 'skirmish' && !q));
  const by = {}; for (const o of items) (by[o.cat || 'Other'] = by[o.cat || 'Other'] || []).push(o);
  el.innerHTML = Object.entries(by).map(([c, os]) => `<div class="cat">${esc(c)}</div>` + os.slice(0, q ? 60 : 40).map(o => `<button data-k="${esc(o.k)}"><b>${esc(o.t)}</b>${o.untested ? ' <span class="warn" title="No stock script uses it in this kind of map, so how the game takes it is not known">untested</span>' : ''}${o.gm ? ' <span class="dim">global map</span>' : ''}<span class="d">${esc(o.d || '')}</span></button>`).join('')).join('') || '<div class="dim" style="padding:6px">Nothing matches.</div>';
  el.querySelectorAll('[data-k]').forEach(b => b.onclick = () => { scClosePop(); scAddKind(b.dataset.k, SC.addAt, SC.addLink); });
}
