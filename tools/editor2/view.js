"use strict";
// Map editor view: drawing the map, and the mouse and keyboard on it (ported from tools/layout/editor.html).
const cv = $('cv'), ctx = cv.getContext('2d');
const hill = new Image(); hill.onload = () => app.render(); hill.src = '/hillshade.png';
const imgCache = {};
const satSrc = src => /^(\/|https?:)/.test(src) ? src : '/' + src;
function satImg(src) { let i = imgCache[src]; if (!i) { i = new Image(); i.onload = () => { app.render(); app.panel(); }; i.src = satSrc(src); imgCache[src] = i; } return i; }
const COLORS = ['#ff1744', '#ffeb3b', '#00e676', '#2979ff', '#ffffff'];

// ---------- satellite images: game = t + M * pixel ----------
function satW(s, a, b) { return [s.t[0] + s.m[0] * a + s.m[1] * b, s.t[1] + s.m[2] * a + s.m[3] * b]; }
function satSize(s) { const i = satImg(s.src); return [i.naturalWidth || 1, i.naturalHeight || 1]; }
function satHandles(s) { const [w, h] = satSize(s); return [[0, 0, 'c'], [w, 0, 'c'], [w, h, 'c'], [0, h, 'c'], [w / 2, 0, 'ey'], [w, h / 2, 'ex'], [w / 2, h, 'ey'], [0, h / 2, 'ex']].map(([a, b, k]) => ({a, b, k, w: satW(s, a, b)})); }
function satHit(sx, sy) { if (S.alignIdx < 0) return null; const s = S.SATS[S.alignIdx]; if (!s) return null;
  for (const h of satHandles(s)) { const p = W2S(...h.w); if (Math.hypot(p[0] - sx, p[1] - sy) < 9) return h; }
  const w = S2W(sx, sy), c = satHandles(s).slice(0, 4).map(h => h.w); if (inPoly(w, c)) return {k: 'move'}; return null; }
function satDrag(w, e) { const d = S.drag, s = S.SATS[S.alignIdx], m0 = d.m0, t0 = d.t0, [W, H] = satSize(s);
  if (d.h.k === 'move') { s.t = [t0[0] + w[0] - d.w0[0], t0[1] + w[1] - d.w0[1]]; return; }
  if (d.h.k === 'c') { const c = [t0[0] + m0[0] * W / 2 + m0[1] * H / 2, t0[1] + m0[2] * W / 2 + m0[3] * H / 2], v0 = [d.w0[0] - c[0], d.w0[1] - c[1]], v1 = [w[0] - c[0], w[1] - c[1]];
    const n0 = v0[0] * v0[0] + v0[1] * v0[1] || 1e-9; let qr = (v1[0] * v0[0] + v1[1] * v0[1]) / n0, qi = (v1[1] * v0[0] - v1[0] * v0[1]) / n0; if (e.altKey) { qr = Math.hypot(...v1) / Math.sqrt(n0); qi = 0; }
    const mul = (x, y) => [qr * x - qi * y, qi * x + qr * y], u = mul(m0[0], m0[2]), v = mul(m0[1], m0[3]), tt = mul(t0[0] - c[0], t0[1] - c[1]); s.m = [u[0], v[0], u[1], v[1]]; s.t = [c[0] + tt[0], c[1] + tt[1]]; return; }
  const X = d.h.k === 'ex', ax = X ? [m0[0], m0[2]] : [m0[1], m0[3]], len = Math.hypot(...ax) || 1e-9, uh = [ax[0] / len, ax[1] / len], full = X ? W : H;
  const far = X ? d.h.a > 0 : d.h.b > 0, aa = X ? (far ? 0 : W) : d.h.a, bb = X ? d.h.b : (far ? 0 : H), anc = [t0[0] + m0[0] * aa + m0[1] * bb, t0[1] + m0[2] * aa + m0[3] * bb];
  let sl = ((w[0] - anc[0]) * uh[0] + (w[1] - anc[1]) * uh[1]) * (far ? 1 : -1); sl = Math.max(sl, full * len * 0.05); const nl = sl / full;
  let m; if (e.shiftKey) { m = m0.slice(); if (X) { m[0] = uh[0] * nl; m[2] = uh[1] * nl; } else { m[1] = uh[0] * nl; m[3] = uh[1] * nl; } } else { const k = nl / len; m = m0.map(v => v * k); }
  s.m = m; s.t = [anc[0] - (m[0] * aa + m[1] * bb), anc[1] - (m[2] * aa + m[3] * bb)]; }
function satSquare(s) { const [W, H] = satSize(s), m = s.m, c = satW(s, W / 2, H / 2), det = m[0] * m[3] - m[1] * m[2];
  let n; if (det < 0) { const p = (m[0] - m[3]) / 2, q = (m[2] + m[1]) / 2; n = [p, q, q, -p]; } else { const p = (m[0] + m[3]) / 2, q = (m[2] - m[1]) / 2; n = [p, -q, q, p]; }
  s.m = n; s.t = [c[0] - (n[0] * W / 2 + n[1] * H / 2), c[1] - (n[2] * W / 2 + n[3] * H / 2)]; }
async function addSat(file, name) { if (!file) return; name = (name || 'pasted.png').replace(/[^\w.\-]+/g, '_'); name = Date.now().toString(36) + '_' + name;
  let j; try { const r = await fetch('/api/upload?name=' + encodeURIComponent(name), {method: 'POST', body: file}); j = await r.json(); } catch (e) { app.flash('upload failed'); return; }
  const im = new Image(); im.onload = () => { const k = Math.max(0.05, Math.min(2, (cv.width * 0.6 / S.cam.z) / im.naturalWidth));
    S.SATS.push({src: j.src, name: name.replace(/^[a-z0-9]+_/, ''), m: [k, 0, 0, -k], t: [S.cam.x - k * im.naturalWidth / 2, S.cam.y + k * im.naturalHeight / 2], opacity: 0.6, visible: true});
    imgCache[j.src] = im; S.alignIdx = S.SATS.length - 1; app.setTool('sat'); satChanged(); app.panel(); app.render(); }; im.src = satSrc(j.src); }
window.addEventListener('paste', e => { if (e.target.tagName === 'INPUT') return; for (const it of (e.clipboardData || {}).items || []) { if (it.type.startsWith('image/')) { addSat(it.getAsFile(), 'screenshot.png'); e.preventDefault(); return; } } });

// ---------- drawing ----------
function render() { const W = cv.width = cv.clientWidth, H = cv.height = cv.clientHeight, z = S.cam.z, L = S.L, ct = ctool(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.fillStyle = '#15181b'; ctx.fillRect(0, 0, W, H);
  if (S.layers.hill && hill.complete && hill.naturalWidth) { ctx.setTransform(z, 0, 0, z, W / 2 - S.cam.x * z, (S.cam.y - D.map.size) * z + H / 2); ctx.drawImage(hill, 0, 0); }
  if (S.layers.sat) for (const s of S.SATS) { if (s.visible === false) continue; const im = satImg(s.src); if (!im.complete || !im.naturalWidth) continue; const m = s.m, t = s.t;
    ctx.globalAlpha = s.opacity == null ? 0.75 : s.opacity; ctx.setTransform(m[0] * z, -m[2] * z, m[1] * z, -m[3] * z, (t[0] - S.cam.x) * z + W / 2, (S.cam.y - t[1]) * z + H / 2); ctx.drawImage(im, 0, 0); ctx.globalAlpha = 1; }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (S.gridOn) { let g = S.gridM; while (g * z < 8) g *= 10; const x0 = S2W(0, 0), x1 = S2W(W, H); ctx.strokeStyle = 'rgba(255,255,255,0.10)'; ctx.lineWidth = 1; ctx.beginPath();
    for (let x = Math.ceil(x0[0] / g) * g; x < x1[0]; x += g) { const s = W2S(x, 0)[0]; ctx.moveTo(s, 0); ctx.lineTo(s, H); }
    for (let y = Math.ceil(x1[1] / g) * g; y < x0[1]; y += g) { const s = W2S(0, y)[1]; ctx.moveTo(0, s); ctx.lineTo(W, s); } ctx.stroke(); }
  const P = pts => { ctx.beginPath(); pts.forEach((p, i) => { const s = W2S(p[0], p[1]); i ? ctx.lineTo(s[0], s[1]) : ctx.moveTo(s[0], s[1]); }); };
  { const pl = playRect(), cr = camRect(), onR = ctool() === 'rect', rp = r => [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]], [r[0], r[1]]];
    if (onR) { const a = W2S(pl[0], pl[3]), b = W2S(pl[2], pl[1]); ctx.fillStyle = '#00000066'; ctx.beginPath(); ctx.rect(0, 0, W, H); ctx.rect(a[0], a[1], b[0] - a[0], b[1] - a[1]); ctx.fill('evenodd'); }
    ctx.strokeStyle = '#e0a040cc'; ctx.lineWidth = onR && S.tool === 'area' ? 3 : 2; ctx.setLineDash([10, 6]); P(rp(pl)); ctx.stroke();
    if (onR || S.tool === 'spawns' || S.tool === 'points') { ctx.strokeStyle = '#4fc3f7cc'; ctx.lineWidth = onR && S.tool === 'camera' ? 3 : 1.5; ctx.setLineDash([4, 5]); P(rp(cr)); ctx.stroke(); }
    ctx.setLineDash([]);
    if (onR) { const r = getRect(rectKey()); ctx.fillStyle = S.tool === 'camera' ? '#4fc3f7' : '#e0a040';
      for (const [x, y] of [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]], [(r[0] + r[2]) / 2, r[1]], [(r[0] + r[2]) / 2, r[3]], [r[0], (r[1] + r[3]) / 2], [r[2], (r[1] + r[3]) / 2]]) { const s = W2S(x, y); ctx.fillRect(s[0] - 5, s[1] - 5, 10, 10); }
      const s = W2S(r[0], r[3]); ctx.font = '12px system-ui'; ctx.fillText(`${S.tool === 'camera' ? 'Camera limits' : 'Play area'} · ${Math.round(r[2] - r[0])} × ${Math.round(r[3] - r[1])} m`, s[0] + 4, s[1] - 8); } }
  if (L) {
    for (const zn of L.zones) { if (zn.pts.length < 2) continue; P(zn.pts); ctx.closePath(); const on = isSel('z', zn.id); ctx.fillStyle = on ? '#4fc3f755' : zn.material ? (MATCOL[zn.material] || '#888888') + 'cc' : (zn.kind === 'water' ? '#2a6fdb66' : '#9aa5b166'); ctx.fill(); ctx.strokeStyle = on ? '#4fc3f7' : '#c5ced6aa'; ctx.lineWidth = 1; ctx.stroke(); }
    if (L.fences) { const onT = S.tool === 'fences', many = L.fences.length > 400;                 // fences: thin lines, dotted where they stop nobody (kerbs)
      for (const f of L.fences) { if (f.pts.length < 2) continue; const on = isSel('fn', f.id), ft = FENCE[f.kind] || {}; if (!on && many && !onT && ft.kerb) continue;
        P(f.pts); ctx.strokeStyle = on ? '#4fc3f7' : ft.kerb ? '#9e9e9eaa' : !(ft.stops || []).length ? '#cfd8dc' : ft.stops.includes('tanks') ? '#ef5350' : ft.stops.includes('wheeled') ? '#ffb74d' : '#fff176';
        ctx.lineWidth = on ? 3 : onT ? 2 : 1.2; ctx.setLineDash(ft.kerb ? [3, 3] : []); ctx.stroke(); ctx.setLineDash([]); } }
    if (L.cliffs) for (const c of L.cliffs) { if (c.pts.length < 2) continue; const on = isSel('cl', c.id), col = on ? '#4fc3f7' : c.style === 'wall' ? '#b0a090' : '#a0785a'; P(c.pts); ctx.strokeStyle = col; ctx.lineWidth = on ? 4 : 3; ctx.stroke();
      const sg = c.side === 'right' ? -1 : 1; ctx.lineWidth = 1.5; ctx.beginPath();                 // ticks towards the high side, every ~6 m
      for (let i = 0; i < c.pts.length - 1; i++) { const a = c.pts[i], b = c.pts[i + 1], L_ = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = -(b[1] - a[1]) / L_ * sg, ny = (b[0] - a[0]) / L_ * sg, n = Math.max(1, Math.floor(L_ / Math.max(6, 12 / z)));
        for (let k = 0; k <= n; k++) { const t = k / n, p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], s0 = W2S(p[0], p[1]), s1 = W2S(p[0] + nx * Math.max(3, 8 / z), p[1] + ny * Math.max(3, 8 / z)); ctx.moveTo(s0[0], s0[1]); ctx.lineTo(s1[0], s1[1]); } }
      ctx.stroke(); }
    if (L.water) { const onT = S.tool === 'water';
      for (const k of (L.water.lakes || [])) { if (k.pts.length < 3) continue; const on = isSel('wl', k.id); P(k.pts); ctx.closePath(); ctx.fillStyle = on ? '#4fc3f799' : '#2f6fb0aa'; ctx.fill(); if (onT || on) { ctx.strokeStyle = on ? '#4fc3f7' : '#7fb8ee'; ctx.lineWidth = on ? 2.5 : 1.2; ctx.stroke(); } }
      for (const r of (L.water.rivers || [])) { if (r.pts.length < 2) continue; const on = isSel('wr', r.id); P(curveOf(r).pts); ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.strokeStyle = on ? '#4fc3f7aa' : '#2f6fb0bb'; ctx.lineWidth = Math.max(3, (r.width_m || 30) * z); ctx.stroke(); } }
    if (L.foliage && (S.tool === 'foliage' || S.layers.fol)) { const onT = S.tool === 'foliage';
      for (const a of (L.foliage.areas || [])) { if (a.pts.length < 3) continue; const pr = FOL_PRESETS[a.preset] || FOL_PRESETS.woodland, on = isSel('f', a.id); P(a.pts); ctx.closePath();
        ctx.fillStyle = pr.col + (onT ? (on ? '66' : '33') : '14'); ctx.fill(); ctx.setLineDash(a.preset === 'clear' ? [6, 4] : []); ctx.strokeStyle = on ? '#4fc3f7' : pr.col + (onT ? 'dd' : '66'); ctx.lineWidth = on ? 2.5 : 1.5; ctx.stroke(); ctx.setLineDash([]);
        if (onT && z > 0.25) { const c = a.pts.reduce((s, p) => [s[0] + p[0] / a.pts.length, s[1] + p[1] / a.pts.length], [0, 0]), sc = W2S(c[0], c[1]); ctx.fillStyle = '#ffffffcc'; ctx.font = '11px system-ui'; ctx.textAlign = 'center'; ctx.fillText(pr.label, sc[0], sc[1]); ctx.textAlign = 'left'; } }
      for (const l of (L.foliage.lines || [])) { if (l.pts.length < 2) continue; const on = isSel('fl', l.id); P(l.pts); ctx.setLineDash(l.style === 'hedge' ? [3, 3] : [1, 7]); ctx.lineCap = 'round'; ctx.strokeStyle = on ? '#4fc3f7' : '#7cb342' + (onT ? 'ff' : '88'); ctx.lineWidth = l.style === 'hedge' ? Math.max(3, 2 * z) : Math.max(4, 5 * z); ctx.stroke(); ctx.setLineDash([]); } }
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const rk = s => (s.kind === 'path' ? -100 : 0) - ((RCLS[s.cls] || {rank: 50}).rank);
    for (const s of L.spines.filter(s => s.pts.length >= 2 && s.kind !== 'bridge').sort((a, b) => rk(a) - rk(b))) { P(curveOf(s).pts); ctx.lineWidth = Math.max(1, s.width_m * z);
      ctx.strokeStyle = isSel('s', s.id) ? '#4fc3f7cc' : (MATCOL[matOf(s)] || '#505459') + 'e6'; ctx.stroke(); }
    for (const s of L.spines) { if (s.kind !== 'bridge' || s.pts.length < 2) continue; drawBridge(s, P); }
    drawStreets(L, P, z);
    if (S.roadPreview) drawRoadPreview(S.roadPreview, P);
    if (S.layers.guide) { ctx.strokeStyle = '#ff4040'; ctx.lineWidth = 1; for (const g of D.guide) { P(g); ctx.closePath(); ctx.stroke(); } }
    const vb = [S.cam.x - W / 2 / z - 30, S.cam.y - H / 2 / z - 30, S.cam.x + W / 2 / z + 30, S.cam.y + H / 2 / z + 30], inView = b => b.x > vb[0] && b.x < vb[2] && b.y > vb[1] && b.y < vb[3];
    for (const b of L.buildings) { if (!inView(b) || !vis(b)) continue; const dk = decorKind(b), on = isSel('b', b.id);
      if (dk === 'tree' || dk === 'bush') { if (dk === 'bush' && z < 0.4 && !on) continue; const c = W2S(...bcentre(b)), f = fp(b.type), r = Math.max(1.5, Math.max(f[2], f[3]) * (dk === 'tree' ? 0.38 : 0.42) * z);
        ctx.beginPath(); ctx.arc(c[0], c[1], r, 0, 7); ctx.fillStyle = on ? '#4fc3f7aa' : dk === 'bush' ? '#8a8f4acc' : /^(big_tree|klen)/.test(b.type) ? '#6f7d2fcc' : '#2f5b34cc'; ctx.fill(); if (on || b.hand) { ctx.lineWidth = on ? 2 : 1; ctx.strokeStyle = on ? '#4fc3f7' : '#ff9f1c'; ctx.stroke(); } continue; }
      if (dk && z < 0.5 && !on) continue;
      if (dk) { const f = fp(b.type); if (f[2] === 10 && f[3] === 10) { const c = W2S(...bcentre(b)), r = Math.max(2, 0.7 * z); ctx.fillStyle = on ? '#4fc3f7' : '#c08a4a'; ctx.fillRect(c[0] - r, c[1] - r, 2 * r, 2 * r); continue; } }
      drawBuilding(b, on ? 'sel' : b.hand && !dk ? 'hand' : dk ? 'decor' : '', P); }
    if (S.sel.length === 1 && S.sel[0].k !== 'b') { const o = objOf(S.sel[0]); if (o) { if (S.sel[0].k === 's' && o.smooth !== false && o.pts.length > 2) { P(o.pts); ctx.strokeStyle = '#4fc3f766'; ctx.lineWidth = 1; ctx.setLineDash([3, 3]); ctx.stroke(); ctx.setLineDash([]); }
      o.pts.forEach((p, i) => { const s = W2S(p[0], p[1]), h = o.hd && o.hd[i]; ctx.fillStyle = (S.selPt === i) ? '#ffeb3b' : h ? '#ff9f1c' : '#4fc3f7'; if (isCorner(h)) { ctx.beginPath(); ctx.moveTo(s[0], s[1] - 6); ctx.lineTo(s[0] + 6, s[1]); ctx.lineTo(s[0], s[1] + 6); ctx.lineTo(s[0] - 6, s[1]); ctx.fill(); } else ctx.fillRect(s[0] - 4, s[1] - 4, 8, 8); });
      for (const hh of hdlGeom()) { ctx.beginPath(); ctx.moveTo(hh.ps[0], hh.ps[1]); ctx.lineTo(hh.s[0], hh.s[1]); ctx.strokeStyle = '#ffeb3b'; ctx.lineWidth = 1.5; ctx.stroke(); ctx.beginPath(); ctx.arc(hh.s[0], hh.s[1], 5, 0, 7); ctx.fillStyle = hh.custom ? '#ff9f1c' : '#ffeb3b'; ctx.fill(); } } }
    if (S.draw) { const dr = S.draw, pts = dr.pts.concat([S.snapHint ? S.snapHint.p : [S.mouse.wx, S.mouse.wy]]);
      if (dr.kind === 'bridge' && pts.length === 2) drawBridge({pts, width_m: (D.bridge || {}).width || 18, pitch_m: (D.bridge || {}).pitch || 24.7, ghost: true}, P);
      else { P(dr.kind === 'lot' || dr.kind === 'farea' || dr.kind === 'fline' || dr.kind === 'wlake' || dr.kind === 'cliff' || dr.kind === 'fence' || !S.drawSmooth ? pts : sampleBz({pts}, 2).pts); if (dr.kind === 'lot' || dr.kind === 'farea' || dr.kind === 'wlake') ctx.closePath(); ctx.strokeStyle = '#ffeb3b'; ctx.lineWidth = dr.kind === 'lot' ? 2 : Math.max(2, (dr.kind === 'road' ? 6 : 3) * z); ctx.globalAlpha = .6; ctx.stroke(); ctx.globalAlpha = 1; }
      dr.pts.forEach(p => { const s = W2S(p[0], p[1]); ctx.fillStyle = '#ffeb3b'; ctx.fillRect(s[0] - 3, s[1] - 3, 6, 6); }); }
    if (ct === 'stamp') drawBuilding(ghost(), 'ghost', P);
  }
  if (S.GP && (S.mode === 'gameplay' || S.mode === 'script' || S.zShow.size)) drawGP(P);     // outside Gameplay: only the modes ticked in View › Show zones for, read only
  if (S.layers.mark) drawMarkup(P);
  if (S.pulse) { const s = W2S(S.pulse.x, S.pulse.y), f = (performance.now() - S.pulse.t) / 1500; ctx.beginPath(); ctx.arc(s[0], s[1], 10 + 50 * f, 0, 7); ctx.strokeStyle = `rgba(255,235,59,${Math.max(0, 1 - f)})`; ctx.lineWidth = 3; ctx.stroke(); }
  if (S.alignIdx >= 0 && S.SATS[S.alignIdx]) { const s = S.SATS[S.alignIdx], h = satHandles(s); P(h.slice(0, 4).map(x => x.w).concat([h[0].w])); ctx.strokeStyle = '#ffeb3b'; ctx.lineWidth = 2; ctx.stroke();
    for (const x of h) { const p = W2S(...x.w); ctx.fillStyle = x.k === 'c' ? '#ffeb3b' : '#ffa000'; ctx.beginPath(); ctx.arc(p[0], p[1], 6, 0, 7); ctx.fill(); } }
  if (S.snapHint && (S.draw || (S.drag && S.drag.mode === 'pt'))) { const s = W2S(...S.snapHint.p); ctx.beginPath(); ctx.arc(s[0], s[1], 8, 0, 7); ctx.strokeStyle = S.snapHint.kind === 'pt' ? '#00e676' : '#ffeb3b'; ctx.lineWidth = 2; ctx.stroke(); }
  if (S.drag && S.drag.mode === 'box') { const a = W2S(...S.drag.w0), b = W2S(S.mouse.wx, S.mouse.wy); ctx.strokeStyle = '#4fc3f7'; ctx.setLineDash([4, 3]); ctx.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]); ctx.setLineDash([]); }
  if (L) gizmo(); }
function drawBuilding(b, mode, P) { const z = S.cam.z, t = T[b.type] || {}, X = xf(b), polys = bPolys(b);
  const fill = {sel: '#4fc3f766', hand: '#ff9f1c40', ghost: '#ffeb3b44', decor: '#c08a4acc'}[mode] || '#00000050', line = {sel: '#4fc3f7', hand: '#ff9f1c', ghost: '#ffeb3b', decor: '#5a3a1a'}[mode] || '#0a0a0a';
  ctx.beginPath(); for (const Q of polys) { Q.forEach((p, i) => { const s = W2S(p[0], p[1]); i ? ctx.lineTo(s[0], s[1]) : ctx.moveTo(s[0], s[1]); }); ctx.closePath(); }
  if (mode === 'decor') { ctx.fillStyle = fill; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = line; ctx.stroke(); return; }
  ctx.fillStyle = fill; ctx.fill('evenodd'); ctx.lineWidth = mode ? 2 : 1; ctx.strokeStyle = line; ctx.stroke();
  if (t.grd && z > 0.5) { ctx.setLineDash([4, 3]); ctx.lineWidth = 1; ctx.strokeStyle = mode === 'sel' ? '#b3e5fc' : '#ffffffaa'; for (const Q of t.grd) { P(Q.map(X)); ctx.closePath(); ctx.stroke(); } ctx.setLineDash([]); }
  if (t.ent && S.layers.door && z > 0.7) { ctx.fillStyle = '#00e676'; for (const e of t.ent) { const s = W2S(...X(e)); ctx.beginPath(); ctx.arc(s[0], s[1], Math.max(2.5, z * 0.9), 0, 7); ctx.fill(); } }
  if (z > 0.6) { const c = bcentre(b), th = rad(b.yaw_deg), f = W2S(c[0], c[1]), q = W2S(c[0] + Math.cos(th) * 5, c[1] + Math.sin(th) * 5); ctx.beginPath(); ctx.moveTo(f[0], f[1]); ctx.lineTo(q[0], q[1]); ctx.strokeStyle = '#ffffff99'; ctx.lineWidth = 1; ctx.stroke(); } }
function drawBridge(s, P) { const a = s.pts[0], b = s.pts[s.pts.length - 1], Lb = dist(a, b); if (Lb < 0.1) return; const u = [(b[0] - a[0]) / Lb, (b[1] - a[1]) / Lb], n = [-u[1], u[0]], hw = (s.width_m || 18) / 2;
  const pitch = s.pitch_m || (D.bridge || {}).pitch || 24.7, whole = !!s.model, k = whole ? 1 : Math.max(1, Math.round(Lb / pitch)), on = s.id && isSel('s', s.id);
  P([[a[0] + n[0] * hw, a[1] + n[1] * hw], [b[0] + n[0] * hw, b[1] + n[1] * hw], [b[0] - n[0] * hw, b[1] - n[1] * hw], [a[0] - n[0] * hw, a[1] - n[1] * hw]]); ctx.closePath();
  ctx.fillStyle = s.ghost ? '#ffeb3b33' : on ? '#4fc3f755' : '#c06060aa'; ctx.fill(); ctx.strokeStyle = s.ghost ? '#ffeb3b' : on ? '#4fc3f7' : '#e8b0a8'; ctx.lineWidth = 2; ctx.stroke();
  ctx.lineWidth = 1; for (let i = 1; i < k; i++) { const f = i / k, c = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]; P([[c[0] + n[0] * hw, c[1] + n[1] * hw], [c[0] - n[0] * hw, c[1] - n[1] * hw]]); ctx.stroke(); }
  if (S.cam.z > 0.3) { const m = W2S((a[0] + b[0]) / 2, (a[1] + b[1]) / 2); ctx.fillStyle = '#fff'; ctx.font = '11px system-ui'; ctx.textAlign = 'center'; ctx.fillText(whole ? `${s.model} · ${Lb.toFixed(0)} m` : `${k} pieces · ${Lb.toFixed(0)} m`, m[0], m[1] + 4); ctx.textAlign = 'left'; } }
function drawRoadPreview(pv, P) {   // Import map data › Roads › Show on map (ui.js showRoadPreview)
  const z = S.cam.z, line = (pts, col, dash) => { P(pts); ctx.setLineDash(dash || []); ctx.lineWidth = Math.max(3, 6 * z); ctx.strokeStyle = col; ctx.stroke(); ctx.setLineDash([]); };
  for (const r of pv.removed) line(r, '#ff5050d0', [8, 6]);
  for (const m of pv.moved) { line(m.old, '#ff5050d0', [8, 6]); line(m.new, '#50e080e0'); }
  for (const a of pv.added) line(a, '#50e080e0'); }
function drawGP(P) { const z = S.cam.z, TT = ZT(), cfg = cfgById(S.cfgSel), inCfg = S.tool === 'configs' && cfg, used = inCfg ? cfgUsed(cfg) : null, pick = S.slotPick;
  const pickType = pick ? pick.type : null;
  ctx.font = '12px system-ui'; ctx.textAlign = 'center';
  const handles = B => { const k = boxKnob(B), top = toWorld(B, [0, -B.h / 2]), f = W2S(top[0], top[1]), ks = W2S(k[0], k[1]);
    ctx.strokeStyle = '#4fc3f7'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(f[0], f[1]); ctx.lineTo(ks[0], ks[1]); ctx.stroke(); ctx.fillStyle = '#4fc3f7'; ctx.beginPath(); ctx.arc(ks[0], ks[1], 6, 0, 7); ctx.fill();
    if (!B.circle) for (const q of boxCorners(B)) { const s = W2S(q[0], q[1]); ctx.fillStyle = '#fff'; ctx.fillRect(s[0] - 5, s[1] - 5, 10, 10); ctx.strokeStyle = '#4fc3f7'; ctx.strokeRect(s[0] - 5, s[1] - 5, 10, 10); } };
  const ro = S.mode !== 'gameplay'; let shown = null;
  if (S.mode === 'script') shown = null;
  else if (ro) { shown = new Set(); const usedAny = new Set(); for (const c of S.GP.configs) { const u = cfgUsed(c); u.forEach(v => usedAny.add(v)); if (S.zShow.has(c.mode)) u.forEach(v => shown.add(v)); }
    if (S.zShow.has('_free')) S.GP.zones.forEach(q => { if (!usedAny.has(q.id)) shown.add(q.id); }); }
  for (const zn of S.GP.zones) { if (shown && !shown.has(zn.id)) continue; const t = TT[zn.type] || {}, B = zBox(zn), col = t.color || '#c9ced5', on = !ro && S.zSel === zn.id;
    let a = 1; if (pick) a = (!pickType || zn.type === pickType) ? 1 : 0.2; else if (inCfg) a = used.has(zn.id) ? 1 : 0.3; if (S.mode === 'script' && app.scriptZoneLit) a = app.scriptZoneLit(zn);
    ctx.globalAlpha = a;
    if (B.circle) { const c = W2S(B.c[0], B.c[1]); ctx.beginPath(); ctx.arc(c[0], c[1], B.r * z, 0, 7); } else P(boxCorners(B).concat([boxCorners(B)[0]]));
    ctx.fillStyle = col + (on ? '44' : '22'); ctx.fill(); ctx.lineWidth = on ? 3 : 2; ctx.strokeStyle = on ? '#4fc3f7' : col; if (t.kind === 'passive') ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
    if (t.kind === 'spawn' && !B.circle) { const f = toWorld(B, [0, -B.h / 2]), s0 = W2S(B.c[0], B.c[1]), s1 = W2S(f[0], f[1]); ctx.strokeStyle = '#ffffffaa'; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(s0[0], s0[1]); ctx.lineTo(s1[0], s1[1]); ctx.stroke(); }
    if ((t.parts || {}).spots) for (const q of zSpots(zn)) { const s = W2S(q[0], q[1]); ctx.fillStyle = col; ctx.beginPath(); ctx.arc(s[0], s[1], on ? 4.5 : 3, 0, 7); ctx.fill(); }
    if (z > 0.35 || on) { const s = W2S(B.c[0], B.c[1]); ctx.fillStyle = '#000b'; const tw = ctx.measureText(zn.name || '').width; ctx.fillRect(s[0] - tw / 2 - 3, s[1] + B.h * z / 2 + 4, tw + 6, 16); ctx.fillStyle = '#fff'; ctx.fillText(zn.name || '', s[0], s[1] + B.h * z / 2 + 16); }
    if (on && S.tool === 'zones') handles(B);
    ctx.globalAlpha = 1; }
  if (S.tool === 'zones' && S.zStamp && !S.drag) { const g = zGhost(); if (g) { const B = zBox(g), col = (TT[g.type] || {}).color || '#fff'; ctx.globalAlpha = 0.7; ctx.setLineDash([5, 3]); ctx.strokeStyle = col; ctx.lineWidth = 2;
    if (B.circle) { const c = W2S(B.c[0], B.c[1]); ctx.beginPath(); ctx.arc(c[0], c[1], B.r * z, 0, 7); } else P(boxCorners(B).concat([boxCorners(B)[0]])); ctx.stroke(); ctx.setLineDash([]);
    for (const q of zSpots(g)) { const s = W2S(q[0], q[1]); ctx.fillStyle = col; ctx.beginPath(); ctx.arc(s[0], s[1], 3, 0, 7); ctx.fill(); } ctx.globalAlpha = 1; } }
  if (!ro && cfg) drawUnits(cfg);
  ctx.textAlign = 'left'; }
// a unit: its top-down silhouette in its team's colour (squads: a dot per soldier), the game's icon beside it when zoomed in
function drawUnit(u, ghost) { const e = S.UCK[u.key], z = S.cam.z, col = teamCol(u.team), on = !ghost && S.uSel === u.id, s0 = W2S(u.xy[0], u.xy[1]);
  ctx.globalAlpha = ghost ? 0.6 : (S.tool === 'units' || S.tool === 'configs') ? 1 : 0.55;
  if (e && e.table === 'squads') { for (const m of uMembers(u, e)) { const s = W2S(m[0], m[1]); ctx.fillStyle = col; ctx.beginPath(); ctx.arc(s[0], s[1], Math.max(2.5, 0.7 * z), 0, 7); ctx.fill(); ctx.strokeStyle = '#000a'; ctx.lineWidth = 1; ctx.stroke(); }
    const th = rad(u.yaw_deg || 0), f = W2S(u.xy[0] + Math.cos(th) * 3, u.xy[1] + Math.sin(th) * 3); ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(s0[0], s0[1]); ctx.lineTo(f[0], f[1]); ctx.stroke(); }
  else { const im = e && e.top ? uImg(e.top, col) : null; ctx.save(); ctx.translate(s0[0], s0[1]); ctx.rotate(-rad(u.yaw_deg || 0));
    if (im) { const k = z / 12.5; ctx.drawImage(im, (e.corner[0] - 1 / 12.5) * z, -(e.corner[1] + 1 / 12.5) * z, im.width * k, im.height * k); }
    else { const sz = uSize(e); ctx.fillStyle = col; ctx.fillRect(-sz[0] / 2 * z, -sz[1] / 2 * z, sz[0] * z, sz[1] * z); }
    { const fx = (e && e.corner && e.size ? e.corner[0] + e.size[0] : uSize(e)[0] / 2) * z + 3, a = Math.max(5, Math.min(9, z * 2));   // front arrow: a small chevron just past the front
      ctx.fillStyle = col; ctx.strokeStyle = '#000b'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(fx + a, 0); ctx.lineTo(fx, -a * 0.75); ctx.lineTo(fx, a * 0.75); ctx.closePath(); ctx.fill(); ctx.stroke(); }
    ctx.restore(); }
  if (on) { const sz = uSize(e), r = Math.max(sz[0], sz[1]) / 2 * z + 5; ctx.strokeStyle = '#4fc3f7'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(s0[0], s0[1], r, 0, 7); ctx.stroke(); }
  if (!ghost && e && e.icon) { const ic = uImg(e.icon); if (ic) {          // the game's icon over the unit, no plate (user, 3 Dec 15:47)
    const h = Math.min(32, 7.6 * z);                                    // 32 px at most (reached at about 4 px/m); zoomed out further it shrinks with the map (user, 3 Dec 15:50)
    if (h >= 8) { const w = Math.min(ic.width * h / ic.height, h * 2.6); ctx.globalAlpha = 1; for (let k = 0; k < 2; k++) ctx.drawImage(ic, s0[0] - w / 2, s0[1] - h / 2, w, h); } } }   // drawn twice: the game's icons are partly see-through
  if (!ghost && (z > 0.9 || on) && u.p && u.p.name) { ctx.font = '11px system-ui'; ctx.fillStyle = '#000b'; const tw = ctx.measureText(u.p.name).width; ctx.fillRect(s0[0] - tw / 2 - 3, s0[1] + 8, tw + 6, 14); ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.fillText(u.p.name, s0[0], s0[1] + 19); }
  ctx.globalAlpha = 1; }
function drawUnits(c) { for (const u of unitsOf(c)) drawUnit(u);
  if (S.tool === 'units' && S.uStamp && !S.drag) { const g = gridP([S.mouse.wx, S.mouse.wy]); drawUnit({key: S.uStamp, xy: g, yaw_deg: S.uYaw, team: S.uTeam || 'player'}, true); } }
function zGhost() { const t = ZT()[S.zStamp]; if (!t) return null; const g = gridP([S.mouse.wx, S.mouse.wy]); return {type: S.zStamp, xy: [Math.round(g[0]), Math.round(g[1])], yaw_deg: t.auto_yaw && !S.zYaw ? null : S.zYaw}; }
function drawMarkup(P) { ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  const all = S.MK.strokes.concat(S.drag && S.drag.mode === 'mark' ? [S.drag.stroke] : []);
  for (const s of all) { if (s.pts.length < 2) continue; P(s.pts); ctx.strokeStyle = s.color || '#ff1744'; ctx.lineWidth = s.w || 3; ctx.stroke(); }
  ctx.font = 'bold 13px system-ui'; if (S.showNotes) for (const n of S.MK.notes) { if (isCheckNote(n) && (S.showCheck === 'none' || (S.showCheck === 'bad' && n.sev !== 'bad'))) continue; const s = W2S(n.x, n.y), tw = ctx.measureText(n.text).width; ctx.fillStyle = '#000c'; ctx.fillRect(s[0] + 2, s[1] - 15, tw + 8, 20); ctx.fillStyle = n.color || '#ffeb3b'; ctx.fillText(n.text, s[0] + 6, s[1]); ctx.beginPath(); ctx.arc(s[0], s[1], 4, 0, 7); ctx.fill(); } }
function hdlGeom() { if (S.sel.length !== 1 || S.sel[0].k !== 's' || S.selPt === null || ctool() !== 'select') return []; const o = objOf(S.sel[0]); if (!o || o.kind === 'bridge' || o.smooth === false || !o.pts[S.selPt]) return [];
  const p = o.pts[S.selPt], H = hOf(o, S.selPt), hd = o.hd && o.hd[S.selPt], out = []; if (isCorner(hd)) return [];
  [['i', 0], ['o', 1]].forEach(([k, j]) => { if ((k === 'i' && S.selPt === 0) || (k === 'o' && S.selPt === o.pts.length - 1)) return; const w = [p[0] + H[j][0], p[1] + H[j][1]]; out.push({k, w, s: W2S(...w), ps: W2S(...p), custom: !!(hd && hd[k])}); }); return out; }
function gizmoGeom() { const c = selCentre(); if (!c || ctool() !== 'select' || S.alignIdx >= 0) return null; const s = W2S(c[0], c[1]); let a = 0; if (S.axesObj) { const b = S.sel.find(i => i.k === 'b'); if (b) a = rad(objOf(b).yaw_deg); } return {c, s, a, len: 60, ring: 86}; }
function gizmo() { const g = gizmoGeom(); if (!g) return; const {s, a, len, ring} = g;
  const ax = (ang, col) => { const e = [s[0] + Math.cos(ang) * len, s[1] - Math.sin(ang) * len]; ctx.beginPath(); ctx.moveTo(s[0], s[1]); ctx.lineTo(e[0], e[1]); ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.stroke(); ctx.beginPath(); ctx.arc(e[0], e[1], 6, 0, 7); ctx.fillStyle = col; ctx.fill(); };
  ax(a, '#ef5350'); ax(a + Math.PI / 2, '#66bb6a'); ctx.beginPath(); ctx.arc(s[0], s[1], ring, 0, 7); ctx.strokeStyle = '#4fc3f7aa'; ctx.lineWidth = 3; ctx.stroke(); ctx.fillStyle = '#fff'; ctx.fillRect(s[0] - 4, s[1] - 4, 8, 8); }
function gizmoHit(sx, sy) { const g = gizmoGeom(); if (!g) return null; const {s, a, len, ring} = g;
  for (const ang of [a, a + Math.PI / 2]) { const e = [s[0] + Math.cos(ang) * len, s[1] - Math.sin(ang) * len]; if (segDist([sx, sy], s, e)[0] < 6) return {mode: 'axis', axis: [Math.cos(ang), Math.sin(ang)]}; }
  const r = Math.hypot(sx - s[0], sy - s[1]); if (Math.abs(r - ring) < 8) return {mode: 'rot'}; if (r < 8) return {mode: 'move'}; return null; }
app.render = render;

// ---------- picking ----------
function hit(w) { const tol = 6 / S.cam.z, L = S.L;
  if (S.tool === 'fences' && L.fences) for (const f of L.fences.slice().reverse()) if (f.pts.length > 1 && polyDist(w, f.pts)[0] < Math.max(3, tol)) return {k: 'fn', id: f.id};
  if (S.tool === 'cliffs' && L.cliffs) for (const c of L.cliffs.slice().reverse()) if (c.pts.length > 1 && polyDist(w, c.pts)[0] < Math.max(4, tol)) return {k: 'cl', id: c.id};
  if (S.tool === 'water' && L.water) { for (const r of (L.water.rivers || []).slice().reverse()) if (r.pts.length > 1 && polyDist(w, curveOf(r).pts)[0] < Math.max((r.width_m || 30) / 2, tol)) return {k: 'wr', id: r.id};
    for (const k of (L.water.lakes || []).slice().reverse()) if (k.pts.length > 2 && inPoly(w, k.pts)) return {k: 'wl', id: k.id}; }
  if (S.tool === 'foliage' && L.foliage) { for (const l of (L.foliage.lines || []).slice().reverse()) if (l.pts.length > 1 && polyDist(w, l.pts)[0] < Math.max(3, tol)) return {k: 'fl', id: l.id};
    const inA = (L.foliage.areas || []).filter(a => a.pts.length > 2 && inPoly(w, a.pts)); if (inA.length) { inA.sort((a, b) => polyArea(a.pts) - polyArea(b.pts)); return {k: 'f', id: inA[0].id}; } }
  for (const pass of [0, 1]) for (const b of L.buildings.slice().reverse()) { if (!vis(b) || (!!decorKind(b)) !== (pass === 1)) continue; const dk = decorKind(b);
    if (dk === 'tree' || dk === 'bush') { const c = bcentre(b), f = fp(b.type); if (Math.hypot(w[0] - c[0], w[1] - c[1]) < Math.max(1, Math.max(f[2], f[3]) * 0.35)) return {k: 'b', id: b.id}; continue; }
    if (bPolys(b).some(P => inPoly(w, P))) return {k: 'b', id: b.id}; }
  for (const s of L.spines.slice().reverse()) if (s.pts.length > 1 && polyDist(w, curveOf(s).pts)[0] < Math.max(s.width_m / 2, tol)) return {k: 's', id: s.id};
  for (const z of L.zones.slice().reverse()) if (z.pts.length > 2 && inPoly(w, z.pts)) return {k: 'z', id: z.id};
  return null; }
// ---------- stamp: the object follows the mouse; near a road it faces it, 4 m back from its edge ----------
function ghost() { const f = fp(S.stampType); let g;
  const put = (cx, cy, yaw) => { const th = rad(yaw); g = {type: S.stampType, yaw_deg: ((yaw % 360) + 360) % 360, x: cx - (f[0] * Math.cos(th) - f[1] * Math.sin(th)), y: cy - (f[0] * Math.sin(th) + f[1] * Math.cos(th))}; };
  const gp = gridP([S.mouse.wx, S.mouse.wy]); put(gp[0], gp[1], S.stampYaw);
  if (S.alignOn) { const r = nearestRoad([S.mouse.wx, S.mouse.wy], 30); if (r) {
    const n = [-Math.sin(r.ang), Math.cos(r.ang)], side = Math.sign((S.mouse.wx - r.foot[0]) * n[0] + (S.mouse.wy - r.foot[1]) * n[1]) || 1;
    let yaw = deg(r.ang) + (side < 0 ? 180 : 0); const rel = ((S.stampYaw % 180) + 180) % 180; if (rel > 45 && rel < 135) yaw += 90;
    const across = Math.abs(Math.sin(rad(yaw) - r.ang)) > 0.7 ? f[2] : f[3], off = r.s.width_m / 2 + 4 + across / 2;
    put(r.foot[0] + n[0] * side * off, r.foot[1] + n[1] * side * off, yaw); } }
  return g; }
// ---------- fill: flood the area around a click inside roads (widened by the 1.5 m inset) and lots, trace its outline ----------
function fillAt(w, withPaths) { const res = 0.5, half = 300, N = Math.round(2 * half / res), x0 = w[0] - half, y1 = w[1] + half, ins = 1.5;
  const oc = document.createElement('canvas'); oc.width = N; oc.height = N; const g = oc.getContext('2d'); g.setTransform(1 / res, 0, 0, -1 / res, -x0 / res, y1 / res);
  g.strokeStyle = '#000'; g.fillStyle = '#000'; g.lineCap = 'round'; g.lineJoin = 'round';
  for (const s of S.L.spines) { if (s.pts.length < 2 || (s.kind === 'path' && !withPaths)) continue; const c = curveOf(s).pts; g.beginPath(); c.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.lineWidth = (s.width_m || 6) + 2 * ins; g.stroke(); }
  for (const z of S.L.zones) { if (z.pts.length < 3) continue; g.beginPath(); z.pts.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fill(); }
  const im = g.getImageData(0, 0, N, N).data, wall = new Uint8Array(N * N); for (let i = 0; i < N * N; i++) wall[i] = im[i * 4 + 3] >= 128 ? 1 : 0;
  const sx = Math.floor((w[0] - x0) / res), sy = Math.floor((y1 - w[1]) / res); if (wall[sy * N + sx]) return 'Click inside an empty area: that spot is a road or a lot.';
  const fill = new Uint8Array(N * N), st = [sy * N + sx]; fill[sy * N + sx] = 1;
  while (st.length) { const i = st.pop(), x = i % N, y = (i - x) / N; if (x === 0 || y === 0 || x === N - 1 || y === N - 1) return 'That area is not closed off: it leaks out within 300 m. Close the gap with a road or a lot (Shift-click also counts walkways).';
    for (const j of [i - 1, i + 1, i - N, i + N]) if (!wall[j] && !fill[j]) { fill[j] = 1; st.push(j); } }
  let s0 = 0; while (!fill[s0]) s0++;
  const ring = traceRing(fill, N, s0 % N, (s0 - s0 % N) / N); let pts = ring.map(([x, y]) => [x0 + (x + 0.5) * res, y1 - (y + 0.5) * res]);
  pts = rdp(pts.concat([pts[0]]), 0.6); pts.pop(); if (pts.length < 3) return 'That area is too small.'; return pts.map(p => [+p[0].toFixed(2), +p[1].toFixed(2)]); }
function traceRing(m, N, sx, sy) { const Dd = [[-1, 0], [-1, -1], [0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1]], f = (x, y) => x >= 0 && y >= 0 && x < N && y < N && m[y * N + x];
  let p = [sx, sy], b = [sx - 1, sy]; const out = [[sx, sy]];
  for (let it = 0; it < N * N; it++) { const di = Dd.findIndex(d => p[0] + d[0] === b[0] && p[1] + d[1] === b[1]); let q = null;
    for (let k = 1; k <= 8; k++) { const j = (di + k) % 8, c = [p[0] + Dd[j][0], p[1] + Dd[j][1]]; if (f(c[0], c[1])) { const pj = (di + k - 1) % 8; b = [p[0] + Dd[pj][0], p[1] + Dd[pj][1]]; q = c; break; } }
    if (!q) break; p = q; if (p[0] === sx && p[1] === sy) break; out.push([p[0], p[1]]); }
  return out; }
function rdp(P, eps) { if (P.length < 3) return P; let dm = 0, ix = 0; for (let i = 1; i < P.length - 1; i++) { const d = segDist(P[i], P[0], P[P.length - 1])[0]; if (d > dm) { dm = d; ix = i; } }
  if (dm <= eps) return [P[0], P[P.length - 1]]; return rdp(P.slice(0, ix + 1), eps).slice(0, -1).concat(rdp(P.slice(ix), eps)); }
// ---------- markup ----------
function mkErase(w) { const tol = 10 / S.cam.z; let bi = -1, bd = tol, bn = -1; S.MK.strokes.forEach((s, i) => { const d = s.pts.length > 1 ? polyDist(w, s.pts)[0] : dist(w, s.pts[0]); if (d < bd) { bd = d; bi = i; } });
  S.MK.notes.forEach((n, i) => { const d = dist(w, [n.x, n.y]); if (d < Math.max(bd, 16 / S.cam.z)) { bd = d; bn = i; bi = -1; } });
  if (bn >= 0) S.MK.notes.splice(bn, 1); else if (bi >= 0) S.MK.strokes.splice(bi, 1); else return; mkChanged(); render(); }
let noteAt = null;
function askNote(w, sx, sy) { if ($('noteBox').classList.contains('show')) { closeNote(); return; } noteAt = w; const nb = $('noteBox'), inp = $('noteIn'); nb.style.left = Math.min(sx + 8, cv.clientWidth - 280) + 'px'; nb.style.top = Math.max(8, sy - 16) + 'px'; nb.classList.add('show'); inp.value = ''; inp.focus(); }
$('noteIn').addEventListener('keydown', e => { if (e.key === 'Enter') { const tx = e.target.value.trim(); if (tx && noteAt) { S.MK.notes.push({x: noteAt[0], y: noteAt[1], text: tx, color: S.mkColor}); mkChanged(); } closeNote(); e.preventDefault(); } else if (e.key === 'Escape') { closeNote(); e.preventDefault(); } e.stopPropagation(); });
$('noteIn').addEventListener('blur', () => setTimeout(closeNote, 100));
function closeNote() { $('noteBox').classList.remove('show'); noteAt = null; render(); }
function goTo(x, y, z) { S.cam.x = x; S.cam.y = y; S.cam.z = Math.max(S.cam.z, z || 2.5); S.pulse = {x, y, t: performance.now()}; animPulse(); }
function animPulse() { render(); if (S.pulse && performance.now() - S.pulse.t < 1500) requestAnimationFrame(animPulse); else { S.pulse = null; render(); } }

// ---------- mouse ----------
cv.addEventListener('contextmenu', e => e.preventDefault());
cv.addEventListener('wheel', e => { e.preventDefault(); const w0 = S2W(e.offsetX, e.offsetY); S.cam.z = Math.max(0.05, Math.min(40, S.cam.z * Math.exp(-e.deltaY * 0.0015))); const w1 = S2W(e.offsetX, e.offsetY); S.cam.x += w0[0] - w1[0]; S.cam.y += w0[1] - w1[1]; render(); app.status(); }, {passive: false});
function startRot(c) { const b0 = S.sel.find(i => i.k === 'b'); return {c, a0: Math.atan2(S.mouse.wy - c[1], S.mouse.wx - c[0]), applied: 0, yaw0: b0 ? rad(objOf(b0).yaw_deg) : null}; }
cv.addEventListener('mousedown', e => { app.closeMenus(); const w = S2W(e.offsetX, e.offsetY); S.mouse.wx = w[0]; S.mouse.wy = w[1]; const ct = ctool(), L = S.L;
  if (S.mode === 'script') { if (e.button === 0 && app.scriptMapClick && app.scriptMapClick(w)) return; S.drag = {mode: 'pan', sx: e.offsetX, sy: e.offsetY, cx: S.cam.x, cy: S.cam.y}; return; }   // the map below the script graph: look and pick only
  if (e.button === 2 && S.draw) { S.draw.pts.pop(); S.draw.snaps.pop(); if (!S.draw.pts.length) S.draw = null; render(); return; }
  if (e.button === 1 || e.button === 2) { S.drag = {mode: 'pan', sx: e.offsetX, sy: e.offsetY, cx: S.cam.x, cy: S.cam.y}; return; }
  if (S.alignIdx >= 0) { const h = satHit(e.offsetX, e.offsetY); if (h) { const s = S.SATS[S.alignIdx]; S.drag = {mode: 'sat', h, w0: w, m0: s.m.slice(), t0: s.t.slice()}; return; } }
  if (ct === 'pen' || ct === 'text' || ct === 'box') { if (e.altKey) { mkErase(w); return; }
    if (ct === 'text') { e.preventDefault(); askNote(w, e.offsetX, e.offsetY); return; }
    S.drag = {mode: 'mark', box: ct === 'box', w0: w, stroke: {pts: [w], color: S.mkColor, w: 3}}; return; }
  if (ct === 'rect') { const k = rectKey(), h = rectHit(k, w); if (!h) return; snap_(); S.drag = {mode: 'rect', k, h, w0: w, r0: getRect(k).slice()}; return; }
  if (ct === 'gpunit') { const c = cfgById(S.cfgSel); if (!S.GP || !c) { app.flash('Pick or make a configuration first: units belong to one'); return; }
    const hu = uHit(w);
    if (hu && !S.uStamp) { S.uSel = hu.id; S.drag = {mode: 'umove', id: hu.id, w0: w, o0: hu.xy.slice()}; app.panel(); render(); return; }
    if (S.uStamp) { const u = newUnit(S.uStamp, gridP(w), S.uYaw); if (u) { S.uSel = u.id; gpChanged(); app.panel(); render(); } return; }
    S.uSel = null; app.panel(); render(); return; }
  if (ct === 'gpzone' || ct === 'gpcfg') { if (!S.GP) return;
    if (ct === 'gpcfg' && S.slotPick) { const sp = S.slotPick, c = cfgById(sp.cfg);
      if (sp.building) { const hb = L && hit(w); if (hb && hb.k === 'b') { setSlot(c, sp.slot, sp.i, 'b:' + hb.id); S.slotPick = null; app.flash('Building picked for ' + sp.label); gpChanged(); } else app.flash('Click a building on the map'); return; }
      const h = zHit(w), zn = h && zById(h.id);
      if (zn && (!sp.type || zn.type === sp.type)) { setSlot(c, sp.slot, sp.i, zn.id); S.slotPick = null; app.flash(`${zn.name || 'Zone'} fills ${sp.label}`); gpChanged(); }
      else app.flash(zn ? `That is a ${(ZT()[zn.type] || {}).name}: this slot takes a ${(ZT()[sp.type] || {}).name}` : 'Click one of the lit-up zones, or use + in the panel to place a new one');
      return; }
    const h = zHit(w);
    if (h) { const zn = zById(h.id); S.zSel = h.id; S.drag = {mode: h.handle ? 'z' + h.handle : 'zmove', id: h.id, spot: h.spot, w0: w, o0: zn.xy.slice()}; app.panel(); render(); return; }
    if (ct === 'gpzone' && S.zStamp) { const g = zGhost(), t = ZT()[g.type]; g.id = newId('z', S.GP.zones);
      const n = S.GP.zones.filter(q => q.type === g.type).length + 1; g.name = `${t.name} ${n}`; S.GP.zones.push(g); S.zSel = g.id;
      if (S.zFill) { const f = S.zFill, c = cfgById(f.cfg); if (c) { setSlot(c, f.slot, f.i, g.id); app.flash(`${g.name} fills ${f.label}`); } S.zFill = null; S.zStamp = null; gpChanged(); app.setTool('configs'); return; }
      gpChanged(); return; }
    S.zSel = null; app.panel(); render(); return; }
  if (!L) return;
  if (S.drag && S.drag.mode === 'rkey') { S.drag = null; markDirty(); render(); return; }
  if (ct === 'stamp') { snap_(); const g = ghost(); g.id = uid('b'); g.hand = true; g.src = 'editor'; L.buildings.push(g); S.sel = [{k: 'b', id: g.id}]; app.panel(); render(); return; }
  if (ct === 'fill') { const r = fillAt(w, e.shiftKey); if (typeof r === 'string') { app.flash(r); return; } snap_(); const id = uid('lot_'); L.zones.push({id, kind: 'lot', pts: r, rules: {inset_from_road_m: 1.5}, src: 'editor-fill'}); S.sel = [{k: 'z', id}]; app.panel(); render(); app.flash('Lot filled: ' + r.length + ' corners'); return; }
  if (['road', 'path', 'lot', 'bridge', 'farea', 'fline', 'wriver', 'wlake', 'cliff', 'fence'].includes(ct)) { const sn = e.altKey ? null : snapPt(w, null, ct === 'lot' || ct === 'farea' || ct === 'wlake'); if (!S.draw) S.draw = {kind: ct, pts: [], snaps: []}; S.draw.pts.push(sn ? sn.p : e.altKey ? w : gridP(w)); S.draw.snaps.push(sn);
    if (ct === 'bridge' && S.draw.pts.length === 2) finishDraw(); else if (e.detail >= 2) finishDraw(); render(); return; }
  for (const hh of hdlGeom()) if (Math.hypot(hh.s[0] - e.offsetX, hh.s[1] - e.offsetY) < 7) { snap_(); S.drag = {mode: 'hdl', k: hh.k}; return; }
  const gh = gizmoHit(e.offsetX, e.offsetY); if (gh) { snap_(); const c = selCentre(); S.drag = Object.assign(gh, {last: w}, gh.mode === 'rot' ? startRot(c) : {}); if (gh.mode === 'move') S.drag.mode = 'move'; S.drag.moved = true; return; }
  if (S.sel.length === 1 && S.sel[0].k !== 'b') { const o = objOf(S.sel[0]); const i = o.pts.findIndex(p => Math.hypot(p[0] - w[0], p[1] - w[1]) < 7 / S.cam.z);
    if (i >= 0) { S.selPt = i; snap_(); const p0 = o.pts[i], mates = []; if (S.sel[0].k === 's') for (const s of L.spines) { if (s.id === o.id) continue; s.pts.forEach((p, j) => { if (dist(p, p0) < 0.05) mates.push([s, j]); }); }
      S.drag = {mode: 'pt', i, mates, moved: false}; app.panel(); render(); return; } }
  const h = hit(w);
  if (h) { if (e.shiftKey) { if (isSel(h.k, h.id)) S.sel = S.sel.filter(s => !(s.k === h.k && s.id === h.id)); else S.sel.push(h); } else if (!isSel(h.k, h.id)) S.sel = [h]; S.selPt = null; app.panel(); snap_(); S.drag = {mode: 'move', last: w, moved: false}; render(); return; }
  if (!e.shiftKey) { S.sel = []; if (S.SIM) S.SIM = null; } S.selPt = null; S.drag = {mode: 'box', w0: w}; app.panel(); render(); });
cv.addEventListener('dblclick', e => { if (S.mode === 'script') return; if (!S.L || ctool() !== 'select' || S.sel.length !== 1 || S.sel[0].k === 'b') return; const w = S2W(e.offsetX, e.offsetY), o = objOf(S.sel[0]); if (!o) return;
  if (S.sel[0].k === 'fl' || S.sel[0].k === 'wr' || S.sel[0].k === 'cl' || S.sel[0].k === 'fn') { const d = polyDist(w, o.pts); if (d[0] < 10 / S.cam.z) { snap_(); if (o.pieces) o.pieces.splice(d[3], 1, null, null); o.pts.splice(d[3] + 1, 0, d[2]); S.selPt = d[3] + 1; render(); } return; }
  if (S.sel[0].k === 'z' || S.sel[0].k === 'f' || S.sel[0].k === 'wl') { const d = polyDist(w, o.pts.concat([o.pts[0]])); if (d[0] < 10 / S.cam.z) { snap_(); o.pts.splice(d[3] + 1, 0, d[2]); S.selPt = d[3] + 1; render(); } return; }
  if (o.kind === 'bridge') return; const c = curveOf(o), d = polyDist(w, c.pts); if (d[0] < Math.max(10 / S.cam.z, o.width_m / 2)) { snap_(); const k = c.seg[d[3]]; spl(o, k + 1, 0, d[2]); S.selPt = k + 1; render(); } });
window.addEventListener('mousemove', e => { const r = cv.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top, w = S2W(sx, sy); S.mouse = {x: sx, y: sy, wx: w[0], wy: w[1]}; const d = S.drag;
  if (d) { if (d.mode === 'pan') { S.cam.x = d.cx - (sx - d.sx) / S.cam.z; S.cam.y = d.cy + (sy - d.sy) / S.cam.z; }
    else if (d.mode === 'sat') satDrag(w, e);
    else if (d.mode === 'rect') { const dx = w[0] - d.w0[0], dy = w[1] - d.w0[1], r = d.r0.slice(), g = v_ => S.gridOn && !e.altKey ? Math.round(v_ / S.gridM) * S.gridM : v_;
      if (d.h.move) { const tx = g(r[0] + dx) - r[0], ty = g(r[1] + dy) - r[1]; r[0] += tx; r[2] += tx; r[1] += ty; r[3] += ty; }
      else { if (d.h.l) r[0] = g(r[0] + dx); if (d.h.r) r[2] = g(r[2] + dx); if (d.h.b) r[1] = g(r[1] + dy); if (d.h.t) r[3] = g(r[3] + dy); }
      setRect(d.k, r); d.moved = true; app.panel(); }
    else if (d.mode === 'zrot') { const zn = zById(d.id), B = zBox(zn); let a = Math.atan2(w[1] - B.c[1], w[0] - B.c[0]) * 180 / Math.PI + 90; if (!e.altKey) a = Math.round(a / (e.shiftKey ? 45 : 5)) * (e.shiftKey ? 45 : 5); zn.yaw_deg = ((a % 360) + 360) % 360; d.moved = true; }
    else if (d.mode === 'zsize') { const zn = zById(d.id), B = zBox(zn); if (B.circle) zn.r = Math.max(3, Math.round(dist(w, B.c))); else { const l = boxLocal(B, w); zn.size = [Math.max(4, Math.round(2 * Math.abs(l[0]))), Math.max(4, Math.round(2 * Math.abs(l[1])))]; if (zn.yaw_deg == null) zn.yaw_deg = Math.round(B.yaw); } d.moved = true; }
    else if (d.mode === 'zspot') { const zn = zById(d.id), B = zBox(zn); if (!zn.spots) zn.spots = defSpots(zn); const l = boxLocal(B, w); zn.spots[d.spot] = [Math.round(l[0]), Math.round(l[1])]; d.moved = true; }
    else if (d.mode === 'umove') { const t = gridP([d.o0[0] + w[0] - d.w0[0], d.o0[1] + w[1] - d.w0[1]]), u = uById(d.id); if (u) { u.xy = [Math.round(t[0] * 10) / 10, Math.round(t[1] * 10) / 10]; d.moved = true; } }
    else if (d.mode === 'zmove') { const t = gridP([d.o0[0] + w[0] - d.w0[0], d.o0[1] + w[1] - d.w0[1]]), zn = zById(d.id); zn.xy = [Math.round(t[0]), Math.round(t[1])]; d.moved = true; }
    else if (d.mode === 'mark') { const st = d.stroke; if (d.box) { const a = d.w0; st.pts = [a, [w[0], a[1]], w, [a[0], w[1]], a]; } else { const l = st.pts[st.pts.length - 1]; if (dist(l, w) * S.cam.z > 2) st.pts.push(w); } }
    else if (d.mode === 'move' || d.mode === 'axis') { if (!d.w0) { d.w0 = d.last; d.a0 = selAnchor(); d.done = [0, 0]; }
      let dx = w[0] - d.w0[0], dy = w[1] - d.w0[1];
      if (d.mode === 'axis') { const t = dx * d.axis[0] + dy * d.axis[1]; let tt = t; if (S.gridOn && !e.altKey) tt = Math.round(t / S.gridM) * S.gridM; dx = tt * d.axis[0]; dy = tt * d.axis[1]; if (S.gridOn && !e.altKey && d.a0 && Math.abs(d.axis[0] * d.axis[1]) < 1e-6) { const tg = gridP([d.a0[0] + dx, d.a0[1] + dy]); dx = tg[0] - d.a0[0]; dy = tg[1] - d.a0[1]; if (Math.abs(d.axis[0]) > 0.5) dy = 0; else dx = 0; } }
      else if (S.gridOn && !e.altKey && d.a0) { const tg = gridP([d.a0[0] + dx, d.a0[1] + dy]); dx = tg[0] - d.a0[0]; dy = tg[1] - d.a0[1]; }
      moveSel(dx - d.done[0], dy - d.done[1]); d.done = [dx, dy]; d.last = w; d.moved = true; }
    else if (d.mode === 'rot' || d.mode === 'rkey') { const raw = wrapA(Math.atan2(w[1] - d.c[1], w[0] - d.c[0]) - d.a0); let want = raw;
      if (!e.altKey) want = d.yaw0 !== null ? snapAngle(d.yaw0 + raw, d.c) - d.yaw0 : S.gridOn ? Math.round(raw / rad(S.gridDeg)) * rad(S.gridDeg) : raw;
      const da = want - d.applied; if (Math.abs(da) > 1e-9) { rotSel(da, d.c); d.applied = want; } }
    else if (d.mode === 'hdl') { const o = objOf(S.sel[0]), p = o.pts[S.selPt], H = hOf(o, S.selPt), v = [w[0] - p[0], w[1] - p[1]], oth = d.k === 'i' ? 'o' : 'i', ov = H[oth === 'i' ? 0 : 1], h = {i: H[0], o: H[1]}; h[d.k] = v;
      if (!e.altKey) { const lv = Math.hypot(v[0], v[1]) || 1, lo = Math.hypot(ov[0], ov[1]); h[oth] = [-v[0] / lv * lo, -v[1] / lv * lo]; } setHd(o, S.selPt, h); }
    else if (d.mode === 'pt') { const o = objOf(S.sel[0]); S.snapHint = e.altKey ? null : snapPt(w, o.id, S.sel[0].k === 'z' || S.sel[0].k === 'f' || S.sel[0].k === 'wl'); if (S.snapHint && d.mates.some(([s]) => s.id === S.snapHint.sid)) S.snapHint = null;
      const p = S.snapHint ? S.snapHint.p : e.altKey ? w : gridP(w); o.pts[d.i] = [p[0], p[1]]; for (const [s, j] of d.mates) s.pts[j] = [p[0], p[1]]; d.moved = true; }
    if (!['pan', 'box', 'sat', 'mark', 'zmove', 'zrot', 'zsize', 'zspot', 'umove'].includes(d.mode)) app.panel(true); render(); }
  else if (S.draw) { S.snapHint = e.altKey ? null : snapPt(w, null, S.draw.kind === 'lot'); render(); }
  else if ((ctool() === 'stamp' || (ctool() === 'gpzone' && S.zStamp) || (ctool() === 'gpunit' && S.uStamp)) && e.target === cv) render();
  app.status(); });
window.addEventListener('mouseup', e => { const d = S.drag; if (!d || d.mode === 'rkey') return;
  if (d.mode === 'sat') { satChanged(); app.panel(); }
  if (['zmove', 'zrot', 'zsize', 'zspot', 'umove'].includes(d.mode)) { S.drag = null; if (d.moved) gpChanged(); else { app.panel(); render(); } return; }
  if (d.mode === 'rect') { S.drag = null; if (d.moved) markDirty(); else undoS.pop(); app.panel(); render(); return; }
  if (d.mode === 'mark') { const st = d.stroke; S.drag = null; if (st.pts.length > 1 && (!d.box || dist(st.pts[0], st.pts[2]) * S.cam.z > 4)) { if (d.box) st.box = true; S.MK.strokes.push(st); mkChanged(); } render(); return; }
  if (d.mode === 'box') { const a = d.w0, b = [S.mouse.wx, S.mouse.wy], x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
    if (x1 - x0 > 2 / S.cam.z && y1 - y0 > 2 / S.cam.z) { const inb = p => p[0] >= x0 && p[0] <= x1 && p[1] >= y0 && p[1] <= y1;
      for (const o of S.L.buildings) if (vis(o) && inb(bcentre(o)) && !isSel('b', o.id)) S.sel.push({k: 'b', id: o.id});
      for (const o of S.L.spines) if (o.pts.every(inb) && !isSel('s', o.id)) S.sel.push({k: 's', id: o.id});
      for (const o of S.L.zones) if (o.pts.every(inb) && !isSel('z', o.id)) S.sel.push({k: 'z', id: o.id}); } app.panel(); }
  if (d.mode === 'pt') { if (d.moved) { joinT(S.snapHint); markDirty(); } else undoS.pop(); app.panel(); }
  if (d.mode === 'move') { if (!d.moved) undoS.pop(); else markDirty(); }
  if (d.mode === 'axis' || d.mode === 'rot' || d.mode === 'hdl') markDirty();
  S.snapHint = null; S.drag = null; render(); app.status(); });
// ---------- drawing tools ----------
function finishDraw() { const dr = S.draw; if (!dr) return; const k = dr.kind, keep = [], sn = []; dr.pts.forEach((p, i, a) => { if (!i || dist(p, a[i - 1]) > 0.5) { keep.push(p); sn.push(dr.snaps[i]); } }); S.draw = null; S.snapHint = null;
  if (((k === 'lot' || k === 'farea' || k === 'wlake') && keep.length < 3) || keep.length < 2) { render(); return; } snap_(); const id = uid(k + '_'), L = S.L;
  if (k === 'fence') { listOf('fn').push({id, pts: keep, kind: S.fnKind || 'gardian_wire_1_2'}); S.sel = [{k: 'fn', id}]; app.panel(); render(); return; }
  if (k === 'cliff') { listOf('cl').push({id, pts: keep, height_m: S.clH || 6, side: 'left', style: S.clStyle || 'rock'}); S.sel = [{k: 'cl', id}]; app.panel(); render(); return; }
  if (k === 'wriver' || k === 'wlake') { const Wt = watOf();
    if (k === 'wriver') { Wt.rivers.push({id, pts: keep, width_m: S.watWidth || 30, smooth: true}); S.sel = [{k: 'wr', id}]; } else { Wt.lakes.push({id, pts: keep}); S.sel = [{k: 'wl', id}]; }
    app.panel(); render(); return; }
  if (k === 'farea' || k === 'fline') { const F = folOf();
    if (k === 'farea') { F.areas.push({id, pts: keep, preset: S.folPreset || 'woodland'}); S.sel = [{k: 'f', id}]; } else { F.lines.push({id, pts: keep, style: S.folStyle || 'trees'}); S.sel = [{k: 'fl', id}]; }
    app.panel(); render(); return; }
  if (k === 'lot') L.zones.push({id, kind: 'lot', pts: keep, rules: {inset_from_road_m: 1.5}, src: 'editor'});
  else if (k === 'bridge') { const B = D.bridge || {}; L.spines.push({id, kind: 'bridge', cls: 'bridge', name: '', width_m: B.width || 18, surface: 'deck', piece: B.type, pitch_m: B.pitch, pts: [keep[0], keep[keep.length - 1]], src: 'editor'}); }
  else { const nc = newCls[k], cw = RCLS[nc] ? RCLS[nc].width : (k === 'road' ? 6 : 2.5); L.spines.push({id, kind: k, cls: nc, cls_set: true, name: '', width_m: cw, smooth: S.drawSmooth, pts: keep, src: 'editor'}); sn.forEach(s => joinT(s)); }
  S.sel = [{k: k === 'lot' ? 'z' : 's', id}]; app.panel(); render(); }     // the drawing tool stays on for the next one
// ---------- keys ----------
window.addEventListener('keydown', e => { if (S.mode === 'script') return; const tg = e.target.tagName; if (tg === 'INPUT' || tg === 'SELECT' || tg === 'TEXTAREA') return; const k = e.key.toLowerCase(), L = S.L;
  if (k === 'escape' && app.closeOverlays()) return;
  if (e.ctrlKey && k === 'z') { doUndo(); e.preventDefault(); return; } if (e.ctrlKey && (k === 'y' || (e.shiftKey && k === 'z'))) { doRedo(); e.preventDefault(); return; }
  if (e.ctrlKey && k === 's') { saveLayout(true); app.flash('Saved. (The project also saves by itself as you work.)'); e.preventDefault(); return; }
  if (e.ctrlKey && k === 'd') { duplicateSel(); e.preventDefault(); return; }
  if (e.ctrlKey && k === 'e') { app.quickExport(); e.preventDefault(); return; }
  if (e.ctrlKey) return;
  if (S.alignIdx >= 0 && k.startsWith('arrow')) { const s = S.SATS[S.alignIdx], st = (e.shiftKey ? 10 : 1) / Math.max(S.cam.z, 0.1), mv = {arrowleft: [-st, 0], arrowright: [st, 0], arrowup: [0, st], arrowdown: [0, -st]}[k]; s.t = [s.t[0] + mv[0], s.t[1] + mv[1]]; satChanged(); render(); e.preventDefault(); return; }
  if (k === 'escape') { if (S.drag && S.drag.mode === 'rkey') { S.drag = null; doUndo(); return; } if (S.alignIdx >= 0) { S.alignIdx = -1; app.panel(); render(); return; } if (S.draw) { S.draw = null; S.snapHint = null; render(); return; }
    if (S.stampType) { S.stampType = null; app.panel(); render(); return; }
    if (S.slotPick) { S.slotPick = null; app.panel(); render(); return; } if (S.zStamp) { const back = !!S.zFill; S.zStamp = null; S.zFill = null; if (back) app.setTool('configs'); else { app.panel(); render(); } return; }
    if (S.zSel) { S.zSel = null; app.panel(); render(); return; }
    if (S.uStamp) { S.uStamp = null; app.panel(); render(); return; } if (S.uSel) { S.uSel = null; app.panel(); render(); return; }
    if (S.tool !== 'select') app.setTool('select'); else setSel([]); return; }
  if (k === 'enter') { finishDraw(); return; }
  if (k === 'backspace' && S.draw) { S.draw.pts.pop(); S.draw.snaps.pop(); if (!S.draw.pts.length) S.draw = null; render(); e.preventDefault(); return; }
  if (k === '?' || k === 'h') { app.shortcuts(); return; }
  if (k === 'n') { S.showNotes = !S.showNotes; app.panel(); render(); return; }
  if (k === 't') { S.drawSmooth = !S.drawSmooth; app.panel(); render(); return; }
  if (k === 'r' && ctool() === 'gpunit') { const st = e.shiftKey ? -15 : 15, u = !S.uStamp && S.uSel && uById(S.uSel);
    if (u) { u.yaw_deg = ((u.yaw_deg || 0) + st + 360) % 360; gpChanged(); app.panel(); } else S.uYaw = (S.uYaw + st + 360) % 360; render(); return; }
  if (k === 'r' && ctool() === 'gpzone' && S.zStamp) { S.zYaw = (S.zYaw + (e.shiftKey ? -15 : 15) + 360) % 360; render(); return; }
  if (k === 'r') { if (ctool() === 'stamp') { S.stampYaw = (S.stampYaw + (e.shiftKey ? -90 : 90) + 360) % 360; render(); return; }
    if (L && S.sel.length && !S.drag) { snap_(); S.drag = Object.assign({mode: 'rkey'}, startRot(selCentre())); return; } }
  if ((k === 'delete' || k === 'backspace') && S.tool === 'units' && S.uSel) { const c = cfgById(S.cfgSel); c.units = unitsOf(c).filter(u => u.id !== S.uSel); S.uSel = null; gpChanged(); app.panel(); render(); e.preventDefault(); return; }
  if (k === 'delete' || k === 'backspace') { if (!L) return; if (S.selPt !== null && S.sel.length === 1 && S.sel[0].k !== 'b') { const o = objOf(S.sel[0]); if (o.pts.length > (S.sel[0].k === 'z' || S.sel[0].k === 'f' || S.sel[0].k === 'wl' ? 3 : 2)) { snap_(); spl(o, S.selPt, 1); S.selPt = null; render(); } return; }
    if (S.zSel && (S.tool === 'zones' || S.tool === 'configs')) { delZone(S.zSel); gpChanged(); e.preventDefault(); return; }
    deleteSel(); e.preventDefault(); return; }
  if (k === 'c' && S.selPt !== null && S.sel.length === 1 && S.sel[0].k === 's') { const o = objOf(S.sel[0]); snap_(); setHd(o, S.selPt, isCorner(o.hd && o.hd[S.selPt]) ? null : {i: [0, 0], o: [0, 0]}); app.panel(); render(); return; }
  if (PANK[k]) { panKeys.add(k); if (!panRaf) { panT = performance.now(); panRaf = requestAnimationFrame(panStep); } e.preventDefault(); return; }
  if (k === 'x') { S.axesObj = !S.axesObj; app.chrome(); render(); return; } if (k === 'q') { S.alignOn = !S.alignOn; app.chrome(); render(); return; } if (k === 'g') { S.gridOn = !S.gridOn; app.chrome(); render(); return; } if (k === 'v') { app.setTool('select'); return; }
  if (k.startsWith('arrow') && !S.sel.length && !S.zSel) { panKeys.add(k); if (!panRaf) { panT = performance.now(); panRaf = requestAnimationFrame(panStep); } e.preventDefault(); return; }
  const st = (S.gridOn ? S.gridM : 1) * (e.shiftKey ? 10 : 1), mv = {arrowleft: [-st, 0], arrowright: [st, 0], arrowup: [0, st], arrowdown: [0, -st]}[k]; if (mv && S.sel.length) { snap_(); moveSel(mv[0], mv[1]); render(); app.panel(true); e.preventDefault(); } });
// WASD (and the arrow keys when nothing is selected) pan the map while held (user, 28 Nov 10:59); W's old job, world/object axes, moved to X
const PANK = {w: [0, 1], a: [-1, 0], s: [0, -1], d: [1, 0]}, ARK = {arrowup: [0, 1], arrowleft: [-1, 0], arrowdown: [0, -1], arrowright: [1, 0]}, panKeys = new Set(); let panRaf = 0, panT = 0;
function panStep(now) { const dt = Math.min(0.05, (now - panT) / 1000); panT = now; let vx = 0, vy = 0;
  for (const k of panKeys) { const v = PANK[k] || ARK[k]; if (v) { vx += v[0]; vy += v[1]; } }
  if (!panKeys.size) { panRaf = 0; return; }
  const sp = 700 * (S.shiftHeld ? 2.5 : 1) / S.cam.z; S.cam.x += vx * sp * dt; S.cam.y += vy * sp * dt; render(); app.status(); panRaf = requestAnimationFrame(panStep); }
window.addEventListener('keyup', e => { const k = e.key.toLowerCase(); panKeys.delete(k); if (k === 'shift') S.shiftHeld = false; });
window.addEventListener('keydown', e => { if (e.key === 'Shift') S.shiftHeld = true; });
window.addEventListener('blur', () => panKeys.clear());
window.addEventListener('resize', render);
window.addEventListener('beforeunload', e => { if (S.dirty) { saveLayout(true); e.preventDefault(); e.returnValue = ''; } });

// ---------- a road's street settings drawn (tools/layout/street.py makes them at export): sidewalks, kerbs, lights; the selected road's direction ----------
function drawStreets(L, P, z) { const SD = {left: [1], right: [-1], both: [1, -1]};
  for (const s of L.spines) { if (s.kind !== 'road' || s.pts.length < 2) continue; const sel = isSel('s', s.id), st = s.street; if (!st && !sel) continue;
    const c = curveOf(s).pts, hw = s.width_m / 2;
    const off = d => c.map((p, i) => { const a = c[Math.max(0, i - 1)], b = c[Math.min(c.length - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1; return [p[0] - dy / l * d, p[1] + dx / l * d]; });
    if (st) { const w = st.sidewalk_width_m ?? 1.5, g = st.sidewalk_gap_m ?? 2, sw = SD[st.sidewalks] || [];
      for (const sd of sw) { P(off(sd * (hw + g + w / 2))); ctx.lineWidth = Math.max(1, w * z); ctx.strokeStyle = '#c9c2adcc'; ctx.stroke(); }
      if (st.kerbs) for (const sd of [1, -1]) { P(off(sd * hw)); ctx.lineWidth = Math.max(1, 0.3 * z); ctx.strokeStyle = '#f0f0f0cc'; ctx.stroke(); }
      const step = Math.max(10, st.light_step_m || 35), cum = [0]; for (let i = 1; i < c.length; i++) cum.push(cum[i - 1] + Math.hypot(c[i][0] - c[i - 1][0], c[i][1] - c[i - 1][1]));
      const len = cum[cum.length - 1];
      const runs = st.lights === 'staggered' ? [[1, 0, 2 * step], [-1, step, 2 * step]] : (SD[st.lights] || []).map(sd => [sd, 0, step]);   // [side, start, every]
      for (const [sd, start, every] of runs) { const lo = sw.includes(sd) ? hw + (g >= 1.2 ? g / 2 : g + w + 0.6) : hw + 1.5;
        for (let d = Math.min(step / 2, Math.max(3, len / 2)) + start, i = 1; d < len - 2; d += every) { while (i < c.length - 1 && cum[i] < d) i++;
          const a = c[i - 1], b = c[i], t = (d - cum[i - 1]) / ((cum[i] - cum[i - 1]) || 1), dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
          const x = a[0] + dx * t - dy / l * sd * lo, y = a[1] + dy * t + dx / l * sd * lo, q = W2S(x, y);
          ctx.beginPath(); ctx.arc(q[0], q[1], Math.max(2.5, 1.2 * z), 0, 7); ctx.fillStyle = '#ffd54f'; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = '#5d4a00'; ctx.stroke(); } } }
    if (sel && c.length > 1) { const cum = [0]; for (let i = 1; i < c.length; i++) cum.push(cum[i - 1] + Math.hypot(c[i][0] - c[i - 1][0], c[i][1] - c[i - 1][1]));   // which way is left: an arrow along the road
      const half = cum[cum.length - 1] / 2; let i = 1; while (i < c.length - 1 && cum[i] < half) i++;
      const a = c[i - 1], b = c[i], t = (half - cum[i - 1]) / ((cum[i] - cum[i - 1]) || 1), m = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, u = [(b[0] - a[0]) / l, (b[1] - a[1]) / l];
      const k = Math.max(4, hw * 0.8), tip = W2S(m[0] + u[0] * k, m[1] + u[1] * k), l1 = W2S(m[0] - u[0] * k - u[1] * k * 0.7, m[1] - u[1] * k + u[0] * k * 0.7), r1 = W2S(m[0] - u[0] * k + u[1] * k * 0.7, m[1] - u[1] * k - u[0] * k * 0.7);
      ctx.beginPath(); ctx.moveTo(tip[0], tip[1]); ctx.lineTo(l1[0], l1[1]); ctx.lineTo(r1[0], r1[1]); ctx.closePath(); ctx.fillStyle = '#ffffffdd'; ctx.fill(); ctx.strokeStyle = '#0b3d5c'; ctx.lineWidth = 1.5; ctx.stroke(); } } }
