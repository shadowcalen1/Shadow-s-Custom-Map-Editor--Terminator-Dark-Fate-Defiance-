"use strict";
// Map editor core (📄5.2f, milestone 1): state, geometry, curves, snapping, undo, and the live link to server.py.
// Layout coordinates are game metres, x east, y north. A building's table point p (placement space) sits at origin + R(yaw) p.
const D = window.DATA, T = D.types;
const $ = id => document.getElementById(id);
const esc = v => String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const RCD = D.roadClasses || {classes: [], materials: []}, RCLS = {};
RCD.classes.forEach((c, i) => { c.rank = i; RCLS[c.cls] = c; });
const MATCOL = {asphalt_1:'#4a4b47',asphalt_1_bright:'#6e6a62',asphalt_sandy_1:'#857760',asphalt_1_damaged_bright:'#6a6870',asphalt_alt_1:'#76695a',asphalt_4_bright:'#7a7872',parking_2:'#5a5855',road_gravel_1:'#8a7454',tiles_city_3_dirty:'#a39a8c',tiles_city_2a:'#9b958b',tiles_city_1:'#a09b92',lgnbs_concrete_1:'#3c3a37',purple_surface_1:'#8e5c6c',grass_4:'#8c8f45',santa_fe_soil_grass_1:'#8a7f5a',soil_grass_3b:'#76786a'};
const matOf = s => s.material || (RCLS[s.cls] && RCLS[s.cls].material) || (s.kind === 'path' ? 'tiles_city_3_dirty' : s.surface === 'gravel' ? 'road_gravel_1' : 'asphalt_1_bright');
const clsText = k => { const c = RCLS[k]; if (!c) return k; return `${c.label} · ${c.kind === 'road' ? `${c.lanes || 2} lane${(c.lanes || 2) > 1 ? 's' : ''} · ` : ''}${c.width} m`; };
const THUMB = t => '/thumbs/' + encodeURIComponent(t) + '.png';

// ---------- modes and tools (the UI prototype's layout) ----------
const MODES = {
  build: {name: 'Build', groups: [[['select', 'Select'], ['roads', 'Roads & paths'], ['bridges', 'Bridges'], ['lots', 'Lots & districts'], ['generate', 'Generate buildings'], ['fences', 'Fences']],
                                  [['foliage', 'Foliage'], ['water', 'Water'], ['cliffs', 'Cliffs & walls']]]},
  gameplay: {name: 'Gameplay', groups: [[['configs', 'Configurations'], ['zones', 'Zone stamp'], ['units', 'Manage units']], [['area', 'Play area'], ['camera', 'Camera limits']]]},
  script: {name: 'Script', groups: [[['triggers', 'Triggers'], ['messages', 'Messages']]]},
  notes: {name: 'Notes', groups: [[['pen', 'Pen'], ['text', 'Text'], ['box', 'Box']]]},
  view: {name: 'View', groups: [[['layers', 'Layers'], ['colours', 'Colour by'], ['sat', 'Satellite images'], ['zshow', 'Show zones for']]]}};
const LATER = new Set(['colours']);   // panels that say what is coming, map acts as Select
const TOOLNAME = {}; Object.values(MODES).forEach(m => m.groups.forEach(g => g.forEach(([k, n]) => TOOLNAME[k] = n)));
const MODEOF = {}; Object.entries(MODES).forEach(([mk, m]) => m.groups.forEach(g => g.forEach(([k]) => MODEOF[k] = mk)));

const S = {
  L: null, ver: null, dirty: false, saving: false, saveTimer: null, conflict: null, saveSeq: 0, lastErr: '',
  SATS: [], satVer: null, satDirty: false, satTimer: null,
  MK: {strokes: [], notes: []}, mkVer: null, mkTimer: null, mkColor: '#ff1744', showNotes: true,
  cam: {x: (D.map.play[0] + D.map.play[2]) / 2, y: (D.map.play[1] + D.map.play[3]) / 2, z: 0.6},
  mode: 'build', tool: 'select', roadKind: 'road', lotMode: 'draw', drawSmooth: true, axesObj: false, alignOn: true, gridOn: false, gridM: 1, gridDeg: 15,
  sel: [], selPt: null, stampType: null, stampYaw: 0, draw: null, drag: null, mouse: {x: 0, y: 0, wx: 0, wy: 0}, snapHint: null, alignIdx: -1,
  layers: {hill: true, sat: true, guide: false, mark: true, door: true, fol: true, prop: true, gp: true},
  SIM: null, OPEN: new Set(), pulse: null, project: '', projects: [], toolsInfo: null, job: null,
  checks: null, GP: null, GD: null, zShow: new Set((() => { try { return JSON.parse(localStorage.getItem('zShow') || '[]'); } catch (e) { return []; } })()), zSel: null, cfgSel: null, slotPick: null, zStamp: null, zFill: null, zYaw: 0, zQ: '', zGroup: '', showCheck: 'bad',
  UC: null, UCK: {}, uStamp: null, uYaw: 0, uSel: null, uQ: '', uFac: '', uCopyTo: ''};
const isCheckNote = n => n.claude && /^C\d+/.test(String(n.text));
const newCls = {road: 'residential', path: 'footway'};
const undoS = [], redoS = [];
const app = {};                       // functions the three scripts call on each other: render, panel, chrome, status, flash

// what a click on the map does in the current tool
function ctool() {
  const t = S.tool;
  if (t === 'roads') return S.roadKind;
  if (t === 'bridges') return 'bridge';
  if (t === 'lots') return S.lotMode === 'fill' ? 'fill' : 'lot';
  if (t === 'pen' || t === 'text' || t === 'box') return t;
  if (t === 'configs') return 'gpcfg'; if (t === 'zones') return 'gpzone'; if (t === 'units') return 'gpunit';
  if (t === 'area' || t === 'camera') return 'rect';
  if (t === 'foliage' && (S.folMode === 'area' || S.folMode === 'line')) return S.folMode === 'area' ? 'farea' : 'fline';
  if (t === 'water' && (S.watMode === 'river' || S.watMode === 'lake')) return S.watMode === 'river' ? 'wriver' : 'wlake';
  if (t === 'cliffs' && S.clMode === 'draw') return 'cliff';
  if (t === 'fences' && S.fnMode === 'draw') return 'fence';
  return S.stampType ? 'stamp' : 'select';                 // Select and the object picker are one tool (user, 26 Nov): a picked object is placed in any Select-like tool
}

// ---------- geometry ----------
const rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI, wrapA = a => Math.atan2(Math.sin(a), Math.cos(a)), dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
function fp(t) { return (T[t] && T[t].fp) || [0, 0, 10, 10]; }
function xf(b) { const th = rad(b.yaw_deg), c = Math.cos(th), s = Math.sin(th); return p => [b.x + p[0] * c - p[1] * s, b.y + p[0] * s + p[1] * c]; }
function corners(b, m = 0) { const f = fp(b.type), X = xf(b); return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, e]) => X([f[0] + a * (f[2] / 2 + m), f[1] + e * (f[3] / 2 + m)])); }
function bcentre(b) { const f = fp(b.type); return xf(b)([f[0], f[1]]); }
function bPolys(b) { const t = T[b.type]; if (t && t.prof && t.prof.length) { const X = xf(b); return t.prof.map(P => P.map(X)); } return [corners(b)]; }
function inPoly(p, P) { let r = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) { const a = P[i], b = P[j]; if (((a[1] > p[1]) != (b[1] > p[1])) && (p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0])) r = !r; } return r; }
function segDist(p, a, b) { const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1e-9; let t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2; t = Math.max(0, Math.min(1, t)); const x = a[0] + t * dx, y = a[1] + t * dy; return [Math.hypot(p[0] - x, p[1] - y), t, [x, y]]; }
function polyDist(p, P) { let best = [1e9, 0, null, 0]; for (let i = 0; i < P.length - 1; i++) { const d = segDist(p, P[i], P[i + 1]); if (d[0] < best[0]) best = [d[0], d[1], d[2], i]; } return best; }
const W2S = (x, y) => { const cv = $('cv'); return [(x - S.cam.x) * S.cam.z + cv.width / 2, (S.cam.y - y) * S.cam.z + cv.height / 2]; };
const S2W = (x, y) => { const cv = $('cv'); return [(x - cv.width / 2) / S.cam.z + S.cam.x, S.cam.y - (y - cv.height / 2) / S.cam.z]; };
const decorKind = b => { const s = String(b.src || ''); return s.startsWith('decor:') ? s.slice(6) : null; };
function vis(b) { if (!b) return false; const k = decorKind(b); if (!k) return true; return (k === 'tree' || k === 'bush') ? S.layers.fol : S.layers.prop; }

// ---------- curves: cubic Bezier through the points; per-point handles hd[i]={i:[dx,dy],o:[dx,dy]} or automatic (as tools/layout/scene.py sample()) ----------
function autoH(P, i) { const n = P.length, p = P[i], prev = i > 0 ? P[i - 1] : null, next = i < n - 1 ? P[i + 1] : null; let d;
  if (prev && next) d = [next[0] - prev[0], next[1] - prev[1]]; else if (next) d = [next[0] - p[0], next[1] - p[1]]; else d = [p[0] - prev[0], p[1] - prev[1]];
  const Ln = Math.hypot(d[0], d[1]) || 1, u = [d[0] / Ln, d[1] / Ln], li = prev ? dist(p, prev) / 3 : 0, lo = next ? dist(p, next) / 3 : 0; return [[-u[0] * li, -u[1] * li], [u[0] * lo, u[1] * lo]]; }
function hOf(s, i) { const a = autoH(s.pts, i), h = s.hd && s.hd[i]; if (!h) return a; return [h.i || a[0], h.o || a[1]]; }
function sampleBz(s, step) { const P = s.pts, out = [[P[0][0], P[0][1]]], seg = [0]; if (P.length < 2) return {pts: out, seg}; const H = P.map((p, i) => hOf(s, i));
  for (let i = 0; i < P.length - 1; i++) { const a = P[i], b = P[i + 1], c1 = [a[0] + H[i][1][0], a[1] + H[i][1][1]], c2 = [b[0] + H[i + 1][0][0], b[1] + H[i + 1][0][1]], m = Math.max(2, Math.floor(dist(a, b) / step));
    for (let k = 1; k <= m; k++) { const t = k / m, u = 1 - t, w0 = u * u * u, w1 = 3 * u * u * t, w2 = 3 * u * t * t, w3 = t * t * t; out.push([w0 * a[0] + w1 * c1[0] + w2 * c2[0] + w3 * b[0], w0 * a[1] + w1 * c1[1] + w2 * c2[1] + w3 * b[1]]); seg.push(i); } }
  return {pts: out, seg}; }
const cCache = new Map();
function curveOf(s) { if (s.kind === 'bridge' || s.smooth === false || s.pts.length < 2) return {pts: s.pts, seg: s.pts.map((p, i) => Math.max(0, Math.min(i, s.pts.length - 2)))};
  const key = s.pts.map(p => p[0].toFixed(2) + ',' + p[1].toFixed(2)).join(';') + JSON.stringify(s.hd || 0); let c = cCache.get(s.id); if (c && c.key === key) return c; c = sampleBz(s, 2); c.key = key; cCache.set(s.id, c); return c; }
function spl(o, i, del, ...add) { o.pts.splice(i, del, ...add); if (o.hd) { o.hd.splice(i, del, ...add.map(() => null)); if (o.hd.every(h => !h)) delete o.hd; } }
function setHd(o, i, h) { if (!o.hd) o.hd = o.pts.map(() => null); o.hd[i] = h; if (o.hd.every(x => !x)) delete o.hd; }
const isCorner = h => h && h.i && h.o && !h.i[0] && !h.i[1] && !h.o[0] && !h.o[1];
function nearestRoad(p, maxd) { let best = null; if (!S.L) return null; for (const s of S.L.spines) { if (s.kind !== 'road' || s.pts.length < 2) continue; const c = curveOf(s).pts, d = polyDist(p, c); if (d[0] < maxd && (!best || d[0] < best.d)) { const a = c[d[3]], b = c[d[3] + 1]; best = {d: d[0], s, ang: Math.atan2(b[1] - a[1], b[0] - a[0]), foot: d[2]}; } } return best; }
// point snapping: other splines' points first, then their curves (and lot corners for lots)
// quick align (Q) snaps to roads and lots; the grid (G) rounds positions to gridM metres and turns to gridDeg degrees
const gridP = p => S.gridOn ? [Math.round(p[0] / S.gridM) * S.gridM, Math.round(p[1] / S.gridM) * S.gridM] : p;
function snapPt(w, exclId, zones) { if (!S.alignOn || !S.L) return null; const tol = 12 / S.cam.z; let best = null;
  const tryP = (p, o) => { const d = dist(w, p); if (d < tol && (!best || d < best.d)) best = Object.assign({d, p: [p[0], p[1]], kind: 'pt'}, o); };
  for (const s of S.L.spines) { if (s.id === exclId) continue; s.pts.forEach((p, i) => tryP(p, {sid: s.id, i})); }
  if (zones) for (const z of S.L.zones) { if (z.id === exclId) continue; z.pts.forEach(p => tryP(p, {})); }
  if (best) return best;
  for (const s of S.L.spines) { if (s.id === exclId || s.kind === 'bridge' || s.pts.length < 2) continue; const c = curveOf(s), d = polyDist(w, c.pts); if (d[0] < tol && (!best || d[0] < best.d)) best = {d: d[0], p: d[2], kind: 'line', sid: s.id, seg: c.seg[d[3]]}; }
  return best; }
function joinT(sn) {                  // a point that landed on another road's curve becomes a point of that road too (a junction)
  if (!sn || sn.kind !== 'line') return; const s = S.L.spines.find(o => o.id === sn.sid); if (!s || s.kind === 'bridge') return;
  const k = sn.seg; if (s.pts.some(p => dist(p, sn.p) < 0.05)) return; spl(s, k + 1, 0, [sn.p[0], sn.p[1]]); }
function setLanes(o, n) { o.lanes = n; o.lanes_set = true; const c = RCLS[o.cls] || {}; if (o.carriageway) return; o.width_m = n >= 3 ? n * (RCD.lane_width_m || 3) : ((c.lanes || 2) >= 3 ? 8 : (c.width || o.width_m)); }
function setCls(o, c) { o.cls = c; o.cls_set = true; if (RCLS[c]) o.width_m = RCLS[c].width; newCls[o.kind] = c; }
const uid = p => p + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);

// ---------- selection ----------
// foliage areas (k 'f') and lines (k 'fl') live in layout.foliage, apart from lots: the build scripts never see them as zones
function folOf() { const L = S.L; if (!L.foliage) L.foliage = {default: {preset: 'auto'}, areas: [], lines: []}; L.foliage.areas = L.foliage.areas || []; L.foliage.lines = L.foliage.lines || []; return L.foliage; }
function watOf() { const L = S.L; if (!L.water) L.water = {rivers: [], lakes: []}; L.water.rivers = L.water.rivers || []; L.water.lakes = L.water.lakes || []; return L.water; }
function listOf(k) { const L = S.L; return k === 'b' ? L.buildings : k === 's' ? L.spines : k === 'f' ? folOf().areas : k === 'fl' ? folOf().lines : k === 'wr' ? watOf().rivers : k === 'wl' ? watOf().lakes : k === 'cl' ? (L.cliffs = L.cliffs || []) : k === 'fn' ? (L.fences = L.fences || []) : L.zones; }
const objOf = it => !S.L ? null : listOf(it.k).find(o => o.id === it.id);
// presets: trees and bushes per km2, grass per m2 (same table as tools/layout/decorate.py PRESETS)
const FOL_PRESETS = {forest: {label: 'Forest', trees: 6000, bushes: 3000, grass: 0.4, col: '#2e7d32'}, woodland: {label: 'Woodland', trees: 1500, bushes: 2500, grass: 0.9, col: '#66bb6a'},
  scrub: {label: 'Scrub', trees: 150, bushes: 4500, grass: 0.7, col: '#c0ca33'}, garden: {label: 'Garden', trees: 500, bushes: 1500, grass: 1.2, col: '#26c6da'},
  meadow: {label: 'Meadow', trees: 20, bushes: 300, grass: 1.3, col: '#d4e157'}, clear: {label: 'Clear', trees: 0, bushes: 0, grass: 0, col: '#ef5350'}};
const isSel = (k, id) => S.sel.some(s => s.k === k && s.id === id);
function selCentre() { let n = 0, x = 0, y = 0; for (const it of S.sel) { const o = objOf(it); if (!o) continue; if (it.k === 'b') { const c = bcentre(o); x += c[0]; y += c[1]; n++; } else for (const p of o.pts) { x += p[0]; y += p[1]; n++; } } return n ? [x / n, y / n] : null; }
function setSel(list) { S.sel = list; S.selPt = null; if (!list.length && S.SIM) { S.SIM = null; } app.panel(); app.render(); }
function keepSel() { S.sel = S.sel.filter(it => objOf(it)); if (S.selPt !== null && !(S.sel.length === 1 && S.sel[0].k !== 'b' && objOf(S.sel[0]).pts[S.selPt])) S.selPt = null; }
function moveSel(dx, dy) { for (const it of S.sel) { const o = objOf(it); if (!o) continue; if (it.k === 'b') { o.x += dx; o.y += dy; o.hand = true; } else o.pts.forEach(p => { p[0] += dx; p[1] += dy; }); } }
function rotSel(da, c) { if (!c) return; const cs = Math.cos(da), sn = Math.sin(da), R = p => [c[0] + (p[0] - c[0]) * cs - (p[1] - c[1]) * sn, c[1] + (p[0] - c[0]) * sn + (p[1] - c[1]) * cs];
  for (const it of S.sel) { const o = objOf(it); if (!o) continue; if (it.k === 'b') { const q = R([o.x, o.y]); o.x = q[0]; o.y = q[1]; o.yaw_deg = ((o.yaw_deg + deg(da)) % 360 + 360) % 360; o.hand = true; }
    else { o.pts = o.pts.map(R); if (o.hd) o.hd = o.hd.map(h => h && {i: h.i && [h.i[0] * cs - h.i[1] * sn, h.i[0] * sn + h.i[1] * cs], o: h.o && [h.o[0] * cs - h.o[1] * sn, h.o[0] * sn + h.o[1] * cs]}); } } }
function snapAngle(a, c) { const r = S.alignOn && c && nearestRoad(c, 60); if (r) { for (let k = 0; k < 4; k++) { const ra = r.ang + k * Math.PI / 2; if (Math.abs(wrapA(a - ra)) < rad(8)) return ra; } }
  return S.gridOn ? Math.round(a / rad(S.gridDeg)) * rad(S.gridDeg) : a; }
function selAnchor() { const it = S.sel[0], o = it && objOf(it); if (!o) return null; return it.k === 'b' ? [o.x, o.y] : o.pts[0].slice(); }
function deleteSel() { if (!S.sel.length) return; snap_(); for (const it of S.sel) { const a = listOf(it.k), i = a.findIndex(o => o.id === it.id); if (i >= 0) a.splice(i, 1); } setSel([]); }
function duplicateSel() { if (!S.L || !S.sel.length) return; snap_(); const add = [];
  for (const it of S.sel) { const o = JSON.parse(JSON.stringify(objOf(it))); o.id = uid(it.k); if (it.k === 'b') { o.x += 8; o.y -= 8; o.hand = true; S.L.buildings.push(o); } else { o.pts = o.pts.map(p => [p[0] + 8, p[1] - 8]); listOf(it.k).push(o); } add.push({k: it.k, id: o.id}); }
  setSel(add); }
function selectSameType() { if (!S.sel.length) return; const o = objOf(S.sel[0]); if (!o) return; const k = S.sel[0].k; let out;
  if (k === 'b') out = S.L.buildings.filter(b => b.type === o.type && vis(b)).map(b => ({k: 'b', id: b.id}));
  else if (k === 's') out = S.L.spines.filter(s => s.kind === o.kind && (s.kind === 'bridge' || s.cls === o.cls)).map(s => ({k: 's', id: s.id}));
  else if (k === 'f') out = folOf().areas.filter(a => a.preset === o.preset).map(a => ({k, id: a.id}));
  else if (k === 'fl') out = folOf().lines.filter(a => a.style === o.style).map(a => ({k, id: a.id}));
  else if (k === 'wr' || k === 'wl' || k === 'cl') out = listOf(k).map(a => ({k, id: a.id}));
  else if (k === 'fn') out = listOf(k).filter(a => a.kind === o.kind).map(a => ({k, id: a.id}));
  else out = S.L.zones.filter(z => z.kind === o.kind).map(z => ({k: 'z', id: z.id}));
  setSel(out); app.flash(`${out.length} selected`); }

// ---------- undo ----------
function snap_() { undoS.push(JSON.stringify(S.L)); if (undoS.length > 200) undoS.shift(); redoS.length = 0; markDirty(); }
function doUndo() { if (S.mode === 'script' && window.scUndo) { scUndo(false); return; } if (!undoS.length) return; redoS.push(JSON.stringify(S.L)); S.L = JSON.parse(undoS.pop()); S.sel = []; S.selPt = null; markDirty(); app.panel(); app.render(); }
function doRedo() { if (S.mode === 'script' && window.scUndo) { scUndo(true); return; } if (!redoS.length) return; undoS.push(JSON.stringify(S.L)); S.L = JSON.parse(redoS.pop()); S.sel = []; S.selPt = null; markDirty(); app.panel(); app.render(); }

// ---------- server link: load, autosave, live reload, conflicts ----------
async function getJ(u) { const r = await fetch(u, {cache: 'no-store'}); if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); }
function markDirty() { S.dirty = true; clearTimeout(S.saveTimer); S.saveTimer = setTimeout(saveLayout, 700); app.status(); scheduleChecks(); }
async function loadLayout() { const j = await getJ('/api/layout'); S.L = j.layout; S.ver = j.version; S.dirty = false; undoS.length = 0; redoS.length = 0; keepSel(); app.panel(); app.render(); app.status(); scheduleChecks(0); }
async function loadSats() { const j = await getJ('/api/sat'); S.SATS = j.sat || (D.sat ? [D.sat] : []); S.satVer = j.version; S.satDirty = false; if (S.alignIdx >= S.SATS.length) S.alignIdx = -1; app.panel(); app.render(); }
async function loadMk() { const j = await getJ('/api/markup'); S.MK = j.markup || {strokes: [], notes: []}; S.MK.strokes = S.MK.strokes || []; S.MK.notes = S.MK.notes || []; S.mkVer = j.version; app.panel(); app.render(); app.chrome(); }
async function saveLayout(force) { clearTimeout(S.saveTimer); if (!S.L || !S.dirty || S.conflict) return; if (S.saving || (S.drag && !force)) { S.saveTimer = setTimeout(saveLayout, 400); return; }
  S.saving = true; const seq = ++S.saveSeq; app.status();
  try { const r = await fetch('/api/layout', {method: 'PUT', body: JSON.stringify({base: S.ver, layout: S.L})}); const j = await r.json();
    if (r.status === 409) { S.conflict = j; $('bannerTxt').textContent = 'The layout was changed outside the editor (a tool or Claude) while you were editing.'; $('banner').classList.add('show'); }
    else if (r.ok) { S.ver = j.version; if (seq === S.saveSeq) S.dirty = false; S.lastErr = ''; }
    else S.lastErr = 'save failed (' + r.status + ')'; }
  catch (e) { S.lastErr = 'server not reachable: is run_editor.bat still running?'; }
  S.saving = false; app.status(); if (S.dirty && !S.conflict) S.saveTimer = setTimeout(saveLayout, 700); }
function takeTheirs() { const c = S.conflict; if (!c) return; S.L = c.layout; S.ver = c.version; S.conflict = null; S.dirty = false; undoS.length = 0; redoS.length = 0; keepSel(); $('banner').classList.remove('show'); app.panel(); app.render(); app.status(); scheduleChecks(0); }
function keepMine() { const c = S.conflict; if (!c) return; S.ver = c.version; S.conflict = null; $('banner').classList.remove('show'); saveLayout(true); }
function satChanged() { S.satDirty = true; clearTimeout(S.satTimer); S.satTimer = setTimeout(saveSats, 600); }
async function saveSats() { try { const r = await fetch('/api/sat', {method: 'PUT', body: JSON.stringify({sat: S.SATS})}); S.satVer = (await r.json()).version; S.satDirty = false; } catch (e) { S.lastErr = 'satellite save failed'; } app.status(); }
function mkChanged() { app.panel(); app.chrome(); clearTimeout(S.mkTimer); S.mkTimer = setTimeout(saveMk, 500); }
async function saveMk() { try { const r = await fetch('/api/markup', {method: 'PUT', body: JSON.stringify({markup: S.MK})}); S.mkVer = (await r.json()).version; } catch (e) { S.lastErr = 'markup save failed'; } app.status(); }
let polling = false;
let FENCE = {}, FENCES = [];          // fence kinds (tools/data/catalogue/fence_types.json): name -> {length_m, stops, breakable, kerb, type}
async function poll() { if (polling) return; polling = true; const seq = S.saveSeq;
  try { const v = await getJ('/api/version');
    if (v.layout !== S.ver && !S.dirty && !S.saving && !S.drag && !S.draw && !S.conflict && seq === S.saveSeq) await loadLayout();
    if (v.sat !== S.satVer && !S.satDirty && !(S.drag && S.drag.mode === 'sat')) await loadSats();
    if (v.markup !== S.mkVer && !(S.drag && S.drag.mode === 'mark')) await loadMk();
    if (v.gameplay !== undefined) { if (S.gpVer === undefined) S.gpVer = v.gameplay;                  // zones, configurations, units changed by an assistant (MCP): reload them
      else if (v.gameplay !== S.gpVer && !gpTimer && !S.gpSaving && !S.drag) { S.gpVer = v.gameplay; await loadGP(); } }
    if (S.lastErr.startsWith('server')) S.lastErr = ''; }
  catch (e) { S.lastErr = 'server not reachable: is run_editor.bat still running?'; }
  polling = false; app.status(); }
async function loadProjects() { try { const P = await getJ('/api/projects'); S.projects = P.projects; S.project = P.current; app.chrome(); } catch (e) {} }
async function switchProject(n) { if (n === S.project) return; const r = await fetch('/api/project?name=' + encodeURIComponent(n), {method: 'POST'});
  if (!r.ok) { S.lastErr = (await r.json()).error; app.status(); return; } location.reload(); }
async function loadTools() { try { S.toolsInfo = await getJ('/api/tools'); S.job = await getJ('/api/job'); app.panel(); } catch (e) {} }
async function runTool(name) { const r = await fetch('/api/run?tool=' + encodeURIComponent(name), {method: 'POST'}); if (!r.ok) { app.flash((await r.json()).error); return; } watchJob(); }
async function watchJob() { for (;;) { S.job = await getJ('/api/job'); app.jobChanged(); if (S.job.state !== 'running') break; await new Promise(r => setTimeout(r, 700)); } }
const toolPanel = t => t.panel || (t.name === 'align' ? 'roads' : null);

// ---------- gameplay: zones and configurations (<game name>_gameplay.json v2, 📄5.2f item 3b version B) ----------
// zones are plain map things from the Zone stamp; a configuration is a game mode whose slots are filled with zones (or a building);
// each configuration exports as its own file set on the same terrain (project_ops.py, gameplay.py)
let gpTimer = null;
async function loadGP() { try { if (!S.GD) S.GD = await getJ('/api/v2/gpdefs'); S.GP = await getJ('/api/v2/gameplay'); if (!S.cfgSel && S.GP.configs.length) S.cfgSel = S.GP.configs[0].id;
    if (!S.UC && S.GP.configs.some(c => (c.units || []).length)) { S.UC = {loading: true}; loadUC(); } } catch (e) { S.GP = null; } app.render(); app.panel(); }
function gpChanged() { clearTimeout(gpTimer); gpTimer = setTimeout(async () => { gpTimer = null; S.gpSaving = true; try { const r = await fetch('/api/v2/gameplay', {method: 'PUT', body: JSON.stringify(S.GP)}); if (!r.ok) throw 0;
    try { S.gpVer = (await getJ('/api/version')).gameplay; } catch (e) {}
    const G = await getJ('/api/v2/gameplay'); G.configs.forEach(c => { const o = S.GP.configs.find(q => q.id === c.id); if (o) o.stem = c.stem; }); app.loadStatus && app.loadStatus(); } catch (e) { S.lastErr = 'gameplay save failed'; app.status(); } S.gpSaving = false; }, 500); app.panel(); app.render(); }
const ZT = () => (S.GD && S.GD.zone_types) || {};
const GMODES = () => (S.GD && S.GD.modes) || {};
const zById = id => S.GP && S.GP.zones.find(z => z.id === id);
const cfgById = id => S.GP && S.GP.configs.find(c => c.id === id);
function newId(p, arr) { let n = arr.length + 1; while (arr.some(o => o.id === p + n)) n++; return p + n; }
function spawnAutoYaw(xy) { const p = playRect(), mx = (p[0] + p[2]) / 2, my = (p[1] + p[3]) / 2; return Math.atan2(my - xy[1], mx - xy[0]) * 180 / Math.PI + 90; }
function zBox(z) { const t = ZT()[z.type] || {};
  if ((z.shape || t.shape) === 'circle') { const r = z.r || (t.size || [20])[0]; return {c: z.xy, w: 2 * r, h: 2 * r, yaw: z.yaw_deg || 0, circle: true, r}; }
  const sz = z.size || t.size || [40, 40]; return {c: z.xy, w: sz[0], h: sz[1], yaw: z.yaw_deg != null ? z.yaw_deg : (t.auto_yaw ? spawnAutoYaw(z.xy) : 0)}; }
function boxCorners(B) { const t = rad(B.yaw), c = Math.cos(t), s = Math.sin(t); return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, e]) => [B.c[0] + a * B.w / 2 * c - e * B.h / 2 * s, B.c[1] + a * B.w / 2 * s + e * B.h / 2 * c]); }
function boxLocal(B, w) { const t = rad(B.yaw), c = Math.cos(t), s = Math.sin(t), dx = w[0] - B.c[0], dy = w[1] - B.c[1]; return [dx * c + dy * s, -dx * s + dy * c]; }
function boxKnob(B) { const t = rad(B.yaw), off = B.h / 2 + 22 / S.cam.z; return [B.c[0] + off * Math.sin(t), B.c[1] - off * Math.cos(t)]; }   // the forward side (local -y)
function toWorld(B, l) { const t = rad(B.yaw), c = Math.cos(t), s = Math.sin(t); return [B.c[0] + l[0] * c - l[1] * s, B.c[1] + l[0] * s + l[1] * c]; }
// parts that come with a stamp: unit spots (local offsets, behind the zone: local +y), kept in z.spots once moved
function defSpots(z) { const t = ZT()[z.type] || {}, n = (t.parts || {}).spots || 0, B = zBox(z); if (!n) return [];
  if (z.type === 'convoy_start') return Array.from({length: n}, (_, i) => [(i - (n - 1) / 2) * 7, B.h / 2 + 8]);
  const R = Math.max(B.w, B.h) / 2 + 10; return Array.from({length: n}, (_, i) => { const a = Math.PI * (0.1 + 0.8 * i / (n - 1)); return [Math.round(-Math.cos(a) * R), Math.round(Math.sin(a) * R)]; }); }
function zSpots(z) { const B = zBox(z), L_ = z.spots || defSpots(z); return L_.map(l => toWorld(B, l)); }
function zHit(w) { if (!S.GP) return null; const tol = 10 / S.cam.z, sel = zById(S.zSel);
  if (sel) { const B = zBox(sel); if (dist(w, boxKnob(B)) < tol) return {id: sel.id, handle: 'rot'};
    if (B.circle ? Math.abs(dist(w, B.c) - B.r) < tol * 0.8 : boxCorners(B).some(q => dist(w, q) < tol)) return {id: sel.id, handle: 'size'};
    const sp = zSpots(sel).findIndex(q => dist(w, q) < Math.max(3, tol * 0.7)); if (sp >= 0) return {id: sel.id, handle: 'spot', spot: sp}; }
  for (const z of S.GP.zones.slice().reverse()) { const B = zBox(z); if (B.circle ? dist(w, B.c) < B.r + tol * 0.3 : (l => Math.abs(l[0]) < B.w / 2 + tol * 0.3 && Math.abs(l[1]) < B.h / 2 + tol * 0.3)(boxLocal(B, w))) return {id: z.id}; }
  return null; }
// slots of a configuration: its mode's, then those of optional parts switched on (each with .group)
function slotsOf(c) { const M = GMODES()[c.mode] || {}; let out = (M.slots || []).map(s => Object.assign({}, s));
  for (const g of M.optional || []) if (optOn(c, g)) out = out.concat(g.slots.map(s => Object.assign({group: g.label}, s)));
  return out; }
const optOn = (c, g) => (c.opt && c.opt[g.key] != null) ? c.opt[g.key] : !!g.on;
function slotVals(c, s) { const v = (c.slots || {})[s.key]; if (s.list) { const a = (v || []).slice(), m = s.list.min || 0; while (a.length < m) a.push(null); return a; } if (s.count) { const a = (v || []).slice(0, s.count); while (a.length < s.count) a.push(null); return a; } return [v || null]; }
function setSlot(c, s, i, val) { c.slots = c.slots || {}; if (s.list || s.count) { const a = slotVals(c, s); if (i == null || i >= a.length) a.push(val); else a[i] = val; c.slots[s.key] = a; } else c.slots[s.key] = val; }
function zUses(id) { const out = []; for (const c of (S.GP ? S.GP.configs : [])) for (const s of slotsOf(c)) slotVals(c, s).forEach((v, i) => { if (v === id) out.push({c, s, i}); }); return out; }
function slotLabel(s, i) { return s.list || s.count ? `${s.label} ${i + 1}` : s.label; }
function cfgUsed(c) { const u = new Set(); for (const s of slotsOf(c)) slotVals(c, s).forEach(v => v && u.add(v)); return u; }
function delZone(id) { S.GP.zones = S.GP.zones.filter(z => z.id !== id); for (const c of S.GP.configs) for (const k of Object.keys(c.slots || {})) { const v = c.slots[k]; if (Array.isArray(v)) c.slots[k] = v.map(x => x === id ? null : x); else if (v === id) c.slots[k] = null; }
  if (S.zSel === id) S.zSel = null; }
// ---------- checks for the checklist chip (worked out in the page, from the layout) ----------
let checkTimer = null;
function scheduleChecks(ms = 1500) { clearTimeout(checkTimer); checkTimer = setTimeout(runChecks, ms); }
const REACH = new Set(['driveway', 'service', 'parking_aisle']);    // roads that are meant to reach buildings: not counted as overlaps
function runChecks() { const L = S.L; if (!L) return; const roads = L.spines.filter(s => s.kind === 'road' && s.pts.length > 1), through = roads.filter(s => !REACH.has(s.cls));
  // buildings standing on a road: road centre lines sampled every 2 m into a 20 m grid, then each building's outline tested against the road half width
  const G = new Map(), C = 20, key = (x, y) => Math.floor(x / C) + ',' + Math.floor(y / C);
  for (const s of through) { const P = curveOf(s).pts, hw = (s.width_m || 6) / 2 - 0.5; for (let i = 0; i < P.length - 1; i++) { const a = P[i], b = P[i + 1], n = Math.max(1, Math.ceil(dist(a, b) / 2));
    for (let k = 0; k <= n; k++) { const p = [a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n], kk = key(p[0], p[1]); let c = G.get(kk); if (!c) G.set(kk, c = []); c.push([p[0], p[1], hw]); } } }
  const over = [];
  for (const b of L.buildings) { if (decorKind(b)) continue; const t = T[b.type] || {}; if (/bridge/.test(t.role || '') || /bridge/.test(b.type)) continue;
    const polys = bPolys(b); let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; polys.forEach(P => P.forEach(p => { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]); }));
    let hitR = false;
    for (let gx = Math.floor((x0 - 8) / C); gx <= Math.floor((x1 + 8) / C) && !hitR; gx++) for (let gy = Math.floor((y0 - 8) / C); gy <= Math.floor((y1 + 8) / C) && !hitR; gy++) {
      const c = G.get(gx + ',' + gy); if (!c) continue;
      for (const q of c) { if (q[0] < x0 - q[2] || q[0] > x1 + q[2] || q[1] < y0 - q[2] || q[1] > y1 + q[2]) continue;
        for (const P of polys) { if (inPoly(q, P) || polyDist(q, P.concat([P[0]]))[0] < q[2]) { hitR = true; break; } } if (hitR) break; } }
    if (hitR) over.push(b.id); }
  const nb = L.buildings.filter(b => !decorKind(b)).length, nf = L.buildings.filter(b => { const k = decorKind(b); return k === 'tree' || k === 'bush'; }).length;
  S.checks = {roads: roads.length, paths: L.spines.filter(s => s.kind === 'path').length, bridges: L.spines.filter(s => s.kind === 'bridge').length, lots: L.zones.length, buildings: nb, foliage: nf, over};
  app.chrome(); }

// ---------- play area and camera limits (Gameplay mode; written to .limits by export.py, 📄2e) ----------
const CAM_INSET = 50;                                       // the camera rectangle starts 50 m inside the play area (make_terrain, stock maps)
function playRect() { const L = S.L; return (L && L.play) ? L.play : D.map.play; }
function camRect() { const L = S.L, p = playRect(); return (L && L.camera) ? L.camera : [p[0] + CAM_INSET, p[1] + CAM_INSET, p[2] - CAM_INSET, p[3] - CAM_INSET]; }
function rectKey() { return S.tool === 'camera' ? 'camera' : 'play'; }
function getRect(k) { return k === 'camera' ? camRect() : playRect(); }
function setRect(k, r) { const N = D.map.size, q = r.map(v => Math.round(v));
  q[0] = Math.max(0, Math.min(q[0], N - 32)); q[1] = Math.max(0, Math.min(q[1], N - 32)); q[2] = Math.min(N, Math.max(q[2], q[0] + 32)); q[3] = Math.min(N, Math.max(q[3], q[1] + 32));
  if (k === 'play' && !S.L.camera) S.L.camera = camRect();          // the camera stays where it is when the play area moves
  S.L[k] = q; }
// the official editor bakes the path map over the play area; the game's bake is unstable above 1,670 m (developers via the user, 11 Dec; 📄2b)
const BAKE_MAX = 1670;
function playTooBig() { const p = playRect(); return p[2] - p[0] > BAKE_MAX || p[3] - p[1] > BAKE_MAX; }
function rectIssues() { const p = playRect(), c = camRect(), N = D.map.size, out = [];
  if (p[2] - p[0] > BAKE_MAX || p[3] - p[1] > BAKE_MAX) out.push(`The play area is ${Math.round(p[2] - p[0])} × ${Math.round(p[3] - p[1])} m: the game's path bake is unreliable above ${BAKE_MAX.toLocaleString()} m on a side (the developers, Dec 2026). Keep each side at ${BAKE_MAX.toLocaleString()} m or less.`);
  if (c[0] < p[0] || c[1] < p[1] || c[2] > p[2] || c[3] > p[3]) out.push('The camera limits reach outside the play area: units outside the play area cannot be reached.');
  if (Math.min(p[0], p[1], N - p[2], N - p[3]) < 16) out.push('The play area is within 16 m of the map edge: stock maps keep a wide border outside it.');
  if (S.GP) { const inC = xy => xy[0] >= c[0] && xy[0] <= c[2] && xy[1] >= c[1] && xy[1] <= c[3];
    const bad = S.GP.zones.filter(z => !inC(z.xy)).map(z => z.name || z.id);
    if (bad.length) out.push('Outside the camera limits: ' + bad.join(', ') + '. Players could not see them.'); }
  return out; }
function rectHit(k, w) { const r = getRect(k), tol = 9 / S.cam.z, nx = Math.abs(w[0] - r[0]) < tol, ex = Math.abs(w[0] - r[2]) < tol, sy = Math.abs(w[1] - r[1]) < tol, ny = Math.abs(w[1] - r[3]) < tol;
  const inX = w[0] > r[0] - tol && w[0] < r[2] + tol, inY = w[1] > r[1] - tol && w[1] < r[3] + tol;
  const part = {l: nx && inY, r: ex && inY, b: sy && inX, t: ny && inX};
  if (part.l || part.r || part.b || part.t) return part;
  if (w[0] > r[0] && w[0] < r[2] && w[1] > r[1] && w[1] < r[3]) return {move: true};
  return null; }
function polyArea(P) { let a = 0; for (let i = 0; i < P.length; i++) { const p = P[i], q = P[(i + 1) % P.length]; a += p[0] * q[1] - q[0] * p[1]; } return Math.abs(a) / 2; }

// ---------- units (version 2 step 2, 📄5.2f 3h): the catalogue read from the game (units.py) and each configuration's units ----------
// A unit: {id, key: 'tanks:Fnd_abrams', xy, yaw_deg, team, p: {preset, name, group, tags, level, behavior, ai_type, patrol_zones, trainings,
//          crew, fuel, ammo, hull_down, passive_recharge}}; it belongs to one configuration (c.units). Facing: the model's front along yaw_deg.
async function loadUC() { try { const d = await getJ('/api/v2/units'); S.UC = d; S.UCK = {}; (d.units || []).forEach(e => S.UCK[e.key] = e); } catch (e) { S.UC = {error: String(e)}; } app.panel(); app.render(); }
const unitsOf = c => (c ? (c.units = c.units || []) : []);
const uById = id => unitsOf(cfgById(S.cfgSel)).find(u => u.id === id);
const teamCol = t => { const T_ = (S.UC && S.UC.teams || []).find(q => q.id === t); return T_ ? T_.color : '#cccccc'; };
const uSize = e => e && e.size ? e.size : e && e.table === 'squads' ? [5, 7.5] : [5, 3];
function uMembers(u, e) { const n = e && e.members ? e.members.reduce((a, m) => a + m[1], 0) : 1, th = rad(u.yaw_deg || 0), c = Math.cos(th), s = Math.sin(th), out = [];   // as write_units: rows of three behind the point
  const rows = Math.ceil(n / 3);                                    // rows of three across the facing, centred on the unit's point (as write_units)
  for (let j = 0; j < n; j++) { const r = Math.floor(j / 3), inRow = Math.min(3, n - r * 3), lx = 2.5 * ((rows - 1) / 2 - r), ly = 2.5 * (j % 3 - (inRow - 1) / 2); out.push([u.xy[0] + lx * c - ly * s, u.xy[1] + lx * s + ly * c]); } return out; }
function uHit(w) { let best = null, bd = 1e9; for (const u of unitsOf(cfgById(S.cfgSel))) { const e = S.UCK[u.key], sz = uSize(e), r = Math.max(Math.max(sz[0], sz[1]) / 2, 8 / S.cam.z), d = dist(w, u.xy); if (d < r && d < bd) { bd = d; best = u; } } return best; }
const UIMG = {};
function uImg(file, col) { if (!file) return null; const k = file + '|' + (col || ''); if (UIMG[k]) return UIMG[k].ok ? UIMG[k].c : null;
  const im = new Image(), rec = UIMG[k] = {ok: false}; im.onload = () => { const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const x = c.getContext('2d'); x.drawImage(im, 0, 0);
    if (col) { x.globalCompositeOperation = 'source-in'; x.fillStyle = col; x.fillRect(0, 0, c.width, c.height); } rec.c = c; rec.ok = true; app.render(); };
  im.src = '/api/v2/units/img?f=' + encodeURIComponent(file); return null; }
function newUnit(key, xy, yaw) { const c = cfgById(S.cfgSel); if (!c) return null; const e = S.UCK[key] || {}, team = S.uTeam || 'player';
  const u = {id: newId('u', unitsOf(c)), key, xy: [Math.round(xy[0] * 10) / 10, Math.round(xy[1] * 10) / 10], yaw_deg: yaw || 0, team, p: {preset: (e.presets && e.presets[0] || {}).n || ''}, src: e.source || 'game'};
  unitsOf(c).push(u); return u; }
function copyUnits(us, toId) { const c = cfgById(toId); if (!c) return 0; for (const u of us) { const q = JSON.parse(JSON.stringify(u)); q.id = newId('u', unitsOf(c)); unitsOf(c).push(q); } return us.length; }
