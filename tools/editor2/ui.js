"use strict";
// Map editor UI: menus, mode tabs, tool row, notice chips, side panel per tool, dialogs (📄5.2f, the UI prototype).
let lastPanelKey = '';
const LATER_TEXT = {
  generate: ['Fills lots with buildings from the districts\' kits, keeping buildings placed or moved by hand. Run it after the roads are right.', 'The build pipeline does this today (place_osm_buildings).'],
  fences: ['Draw a line; fence, wall or barrier pieces follow it. Shows what each type stops (infantry, wheeled, tanks).', ''],
  foliage: ['Areas (forest, woodland, scrub, garden, meadow), lines (tree rows, hedges) and clear areas. Smaller areas win where they overlap; the whole map has a grass setting.', 'Trees and bushes placed by the pipeline show on the map and can be selected, moved and deleted.'],
  water: ['River or lake outlines with a surface height and depth; fords where units may cross.', ''],
  cliffs: ['Draw along a slope: the ground becomes a vertical step, clad with rock or wall pieces.', ''],
  spawns: ['Click the map to place spawn slots; the panel shows which modes the map can support.', 'The pipeline writes spawns on export today.'],
  points: ['Click the map to place capture points.', 'The pipeline writes capture points on export today.'],
  area: ['Drag the play area\'s edges (the dashed orange box).', ''],
  camera: ['Camera limits around the play area.', ''],
  colours: ['Colour the map by height, slope, road grade or gameplay.', 'Needs terrain heights in the editor.']};

// ---------- chrome: modes, tools row, chips, project name ----------
function chrome() {
  $('modes').innerHTML = Object.entries(MODES).map(([k, m]) => `<button role="tab" aria-selected="${S.mode === k}" data-mode="${k}">${m.name}</button>`).join('');
  $('modes').querySelectorAll('button').forEach(b => b.onclick = () => setMode(b.dataset.mode));
  $('tools').innerHTML = MODES[S.mode].groups.map((g, gi) => (gi ? '<span class="tsep"></span>' : '') + g.map(([k, n]) => `<button class="tl${S.tool === k ? ' on' : ''}${LATER.has(k) ? ' later' : ''}" data-tool="${k}" title="${LATER.has(k) ? 'Not built yet: the panel says what it will do' : ''}">${n}</button>`).join('')).join('');
  $('tools').querySelectorAll('button').forEach(b => b.onclick = () => setTool(b.dataset.tool));
  $('row2extra').innerHTML = S.mode === 'notes' ? COLORS.map(c => `<button class="dot${c === S.mkColor ? ' on' : ''}" style="background:${c}" data-c="${c}" aria-label="note colour"></button>`).join('') : '';
  $('row2extra').querySelectorAll('.dot').forEach(b => b.onclick = () => { S.mkColor = b.dataset.c; if (!['pen', 'text', 'box'].includes(S.tool)) setTool('pen'); chrome(); });
  $('row2right').innerHTML = S.mode === 'script' ? (app.scriptRow2 ? app.scriptRow2() : '') : S.mode === 'build' ? `<span class="tsep"></span><button class="tog" id="tAxes" title="Move arrows follow the world or the object (X)">Axes: ${S.axesObj ? 'object' : 'world'}<span class="k">X</span></button>
    <button class="tog${S.alignOn ? ' on' : ''}" id="tAlign" title="Quick align (Q): points snap to roads and lots, objects face the nearest road, turns snap to road directions">Quick align<span class="k">Q</span></button>
    <button class="tog${S.gridOn ? ' on' : ''}" id="tGrid" title="Snap to grid (G): positions round to the grid size, turns to the angle step">Grid<span class="k">G</span></button>
    <span class="gridset${S.gridOn ? '' : ' off'}" title="Grid size and angle step"><input id="gM" type="number" min="0.1" step="0.5" value="${S.gridM}" aria-label="grid size in metres"> m <input id="gD" type="number" min="1" max="90" step="1" value="${S.gridDeg}" aria-label="angle step in degrees"> °</span>` : '';
  if (S.mode === 'script' && app.scriptRow2Wire) app.scriptRow2Wire();
  if ($('tAxes')) { $('tAxes').onclick = () => { S.axesObj = !S.axesObj; chrome(); render(); }; $('tAlign').onclick = () => { S.alignOn = !S.alignOn; chrome(); render(); }; $('tGrid').onclick = () => { S.gridOn = !S.gridOn; chrome(); render(); };
    $('gM').onchange = e => { const v = +e.target.value; if (v > 0) { S.gridM = v; S.gridOn = true; } chrome(); render(); }; $('gD').onchange = e => { const v = +e.target.value; if (v >= 1 && v <= 90) { S.gridDeg = v; S.gridOn = true; } chrome(); render(); }; }
  const st = steps(), todo = st.list.filter(s => s.state === 'todo'), nw = st.warn.length;
  $('chips').innerHTML = S.checks ? `<button class="chip ${todo.length ? 'todo' : nw ? 'todo' : 'done'}" id="chipCheck" aria-expanded="${!$('pop').hidden}">${todo.length ? 'Next: ' + todo[0].short + ' · ' : ''}${st.done} of ${st.count}${nw ? ' · ' + nw + ' warning' + (nw > 1 ? 's' : '') : ''}</button>` : '';
  if ($('chipCheck')) $('chipCheck').onclick = e => { e.stopPropagation(); if ($('pop').hidden) openChecklist(); else closePop(); };
  const bk = S.status && S.status.bake; if (bk && bk !== 'baked' && bk !== 'carried') { $('chips').insertAdjacentHTML('beforeend', `<button class="chip bake" id="chipBake">${bk === 'stale' ? 'Bake again' : 'Not baked'}</button>`); $('chipBake').onclick = e => { e.stopPropagation(); openBakePop(); }; }
  $('projName').textContent = (S.project || D.map.name).replace(/_/g, ' ');
  document.title = (S.project || D.map.name).replace(/_/g, ' ') + ' · map editor';
  if (!$('pop').hidden) openChecklist(true);
}
// the checklist: steps that tick themselves off, then warnings; every line opens its tool
function steps() { const c = S.checks || {}, list = [
    {txt: 'Terrain and play area', state: 'done'},
    {txt: 'Roads', short: 'Roads', state: c.roads ? 'done' : 'todo', info: c.roads ? `${c.roads} roads, ${c.paths} paths, ${c.bridges} bridges` : 'draw them with Roads & paths', go: ['build', 'roads']},
    {txt: 'Lots', short: 'Lots', state: c.lots ? 'done' : 'todo', info: c.lots ? `${c.lots} lots` : 'draw or fill them with Lots & districts', go: ['build', 'lots']},
    {txt: 'Buildings', short: 'Buildings', state: c.buildings ? 'done' : 'todo', info: c.buildings ? `${c.buildings} buildings` : 'place them from the list in Select', go: ['build', 'select']},
    {txt: 'Foliage', state: c.foliage ? 'done' : 'opt', info: c.foliage ? `${c.foliage} trees and bushes` : 'optional', go: ['build', 'foliage']},
    {txt: 'Game mode configurations', short: 'Gameplay', state: (S.status && S.status.modes || []).some(m => m.ready) ? 'done' : 'todo', info: (() => { const ms = (S.status && S.status.modes) || []; return ms.length ? `${ms.filter(m => m.ready).length} of ${ms.length} configurations complete` : 'No configurations yet (Gameplay mode)'; })(), go: ['gameplay', 'configs']},
    {txt: 'Quick export into the official editor', short: 'Export', state: S.status && S.status.last_export ? 'done' : 'todo', info: S.status && S.status.last_export ? 'last ' + S.status.last_export.when : 'File › Quick export (Ctrl+E)', act: 'export'},
    {txt: 'Bake in the official editor and import the bake', short: 'Bake', state: S.status && ['baked', 'carried'].includes(S.status.bake) ? 'done' : 'todo', info: S.status && ['baked', 'carried'].includes(S.status.bake) ? 'baked' : S.status && S.status.bake === 'stale' ? 'bake again: the terrain changed' : 'see the Not baked notice', act: 'bake'},
    {txt: 'Final export, ready to play', short: 'Final', state: S.status && S.status.last_export && S.status.last_export.kind === 'final' && ['baked', 'carried'].includes(S.status.bake) ? 'done' : 'todo', info: S.status && S.status.last_export && S.status.last_export.kind === 'final' ? 'last ' + S.status.last_export.when : 'File › Final export', act: 'final'}];
  const warn = []; if (c.over && c.over.length) warn.push({txt: `${c.over.length} building${c.over.length > 1 ? 's' : ''} stand${c.over.length > 1 ? '' : 's'} on a road`, act: 'over'});
  if (playTooBig()) { const p = playRect(); warn.push({txt: `The play area (${Math.round(p[2] - p[0])} × ${Math.round(p[3] - p[1])} m) is over ${BAKE_MAX.toLocaleString()} m on a side: the path bake may fail`, act: 'play'}); }
  warn.push({txt: 'Run the full check (steep roads, uneven ground, overlaps, short road ends…)', act: 'check', soft: true});
  const cb = S.MK.notes.filter(n => isCheckNote(n) && n.sev === 'bad').length; if (cb) warn.push({txt: `The check found ${cb} problem${cb > 1 ? 's' : ''}`, act: 'notes'});
  const nn = S.MK.notes.filter(n => !isCheckNote(n)).length; if (nn) warn.push({txt: `${nn} note${nn > 1 ? 's' : ''} on the map`, act: 'notes', soft: true});
  const counted = list.filter(s => s.state === 'done' || s.state === 'todo');
  return {list, warn: warn.filter(w => !w.soft), allWarn: warn, done: counted.filter(s => s.state === 'done').length, count: counted.length}; }
function openChecklist(refresh) { const st = steps(), p = $('pop');
  const icon = {done: ['✓', 'ok'], todo: ['▢', 'warn'], opt: ['▢', 'mut'], later: ['–', 'dim']};
  p.innerHTML = `<div class="hd"><b>Getting the map playable</b><button class="x" aria-label="Close">×</button></div><div class="mut" style="margin-bottom:4px">Ticks itself off as you go. Click a step to open its tool.</div>` +
    st.list.map((s, i) => `<button class="ln ${icon[s.state][1]}" data-i="${i}" ${s.go || s.act ? '' : 'disabled'}>${icon[s.state][0]} ${s.txt} <span class="mut">· ${s.info || ''}</span>${s.go || s.act ? ' ›' : ''}</button>`).join('') +
    (st.allWarn.length ? `<div style="border-top:1px solid #3a3420;margin-top:6px;padding-top:6px;font-weight:600">Warnings</div>` + st.allWarn.map((w, i) => `<button class="ln ${w.soft ? 'mut' : 'warn'}" data-w="${i}">${w.txt} ›</button>`).join('') : '<div class="ok" style="margin-top:6px">No warnings.</div>');
  p.querySelector('.x').onclick = closePop;
  p.querySelectorAll('[data-i]').forEach(b => b.onclick = () => { const s = st.list[+b.dataset.i]; closePop(); if (s.act === 'export') quickExport(); else if (s.act === 'final') openFinal(); else if (s.act === 'bake') { if (S.status && S.status.bake === 'baked') return; if ($('chipBake')) openBakePop(); else openImport(); } else setMode(s.go[0], s.go[1]); });
  p.querySelectorAll('[data-w]').forEach(b => b.onclick = () => { const w = st.allWarn[+b.dataset.w]; closePop();
    if (w.act === 'over') { const ids = S.checks.over; setMode('build', 'select'); setSel(ids.map(id => ({k: 'b', id}))); const b0 = S.L.buildings.find(o => o.id === ids[0]); if (b0) goTo(b0.x, b0.y, 2); flash(`${ids.length} selected: each one overlaps a road. Move them (arrows or drag) or delete them.`); }
    if (w.act === 'play') setMode('gameplay', 'area');
    if (w.act === 'notes') setMode('notes', 'pen'); if (w.act === 'check') runBuildTool('check'); });
  if (!refresh) { const r = $('chipCheck').getBoundingClientRect(); p.style.top = (r.bottom + 6) + 'px'; p.style.left = Math.max(8, r.right - 390) + 'px'; p.hidden = false; $('chipCheck').setAttribute('aria-expanded', 'true'); } }
function openBakePop() { const p = $('pop'), bk = S.status.bake;
  p.innerHTML = `<div class="hd"><b>${bk === 'stale' ? 'The terrain changed since the bake' : 'Not baked'}</b><button class="x" aria-label="Close">×</button></div>
    <div>Units will not find their way until the map is baked${bk === 'none' ? ' (it has not been exported yet)' : ''}:</div><ol style="margin:4px 0 6px 18px;padding:0"><li>File › Quick export (Ctrl+E)</li><li>Open the map in the official editor, press the Update path map button, then save (Ctrl+S); saving also writes the physics</li><li>File › Import map data › Path and physics</li></ol><button class="ln" id="bkExp" style="color:#7db7ff">Quick export now ›</button>`;
  p.querySelector('.x').onclick = closePop; p.querySelector('#bkExp').onclick = () => { closePop(); quickExport(); };
  const r = $('chipBake').getBoundingClientRect(); p.style.top = (r.bottom + 6) + 'px'; p.style.left = Math.max(8, r.right - 390) + 'px'; p.hidden = false; }
function closePop() { $('pop').hidden = true; const c = $('chipCheck'); if (c) c.setAttribute('aria-expanded', 'false'); }
app.chrome = chrome;

function setMode(m, tool) { S.mode = m; setTool(tool || MODES[m].groups[0][0][0]); }
function setTool(t) { if (MODEOF[t] && MODEOF[t] !== S.mode) S.mode = MODEOF[t]; if (t !== 'sat') S.alignIdx = -1; if (LATER.has(t) || ['roads', 'bridges', 'lots', 'pen', 'text', 'box', 'sat', 'layers'].includes(t)) S.stampType = null;
  const wasScript = MODEOF[S.tool] === 'script';
  S.tool = t; S.draw = null; S.snapHint = null;
  if (S.mode === 'script') { if (!wasScript && app.scriptEnter) app.scriptEnter(); else if (app.scriptTool) app.scriptTool(t); } else if (wasScript && app.scriptLeave) app.scriptLeave(); cv.style.cursor = t === 'pen' || t === 'box' ? 'cell' : t === 'text' ? 'text' : 'crosshair'; closeMenus(); chrome(); panel(); render(); status(); }
app.setTool = setTool;

// ---------- status ----------
function status() {
  const ss = $('saveState'); ss.textContent = S.lastErr ? '· ⚠ ' + S.lastErr : S.conflict ? '· ⚠ two versions: choose one' : S.saving ? '· saving…' : S.dirty ? '· unsaved changes' : '· saved automatically';
  ss.className = S.lastErr || S.conflict ? 'warn' : 'mut';
  $('where').textContent = MODES[S.mode].name + ' · ' + (TOOLNAME[S.tool] || '') + (ctool() === 'stamp' ? ' · placing ' + S.stampType + ' ' + S.stampYaw + '°' : '') + (S.alignIdx >= 0 ? ' · aligning ' + ((S.SATS[S.alignIdx] || {}).name || '') : '') + (S.sel.length ? ' · ' + S.sel.length + ' selected' : '');
  $('coords').textContent = `x ${S.mouse.wx.toFixed(1)} · y ${S.mouse.wy.toFixed(1)} · ${S.cam.z.toFixed(2)} px/m`; }
app.status = status;
let flashT = null;
function flash(m) { const f = $('flash'); f.textContent = m; f.classList.add('show'); clearTimeout(flashT); flashT = setTimeout(() => f.classList.remove('show'), 5000); }
app.flash = flash;

// ---------- menus ----------
const later = n => ({dis: true, k: 'later (milestone ' + n + ')'});
function menuItems(m) { const has = S.sel.length > 0;
  if (m === 'file') return [
    {label: 'New map project…', act: openNewMap},
    {label: 'Open project…', act: openProjects, k: S.projects.length + ' projects'},
    {label: 'Save project as…', act: openSaveAs, k: 'for a variant'}, {label: 'Rescale map…', act: openRescale, k: 'another terrain size'}, '-',
    {label: 'Import map data…', act: openImport, k: 'from the official editor'},
    {label: 'Quick export…', act: () => quickExport(), k: 'Ctrl+E · into the official editor'},
    {label: 'Final export…', act: openFinal, k: 'ready to play'},
    {label: 'Export history…', act: openHistory, k: 'go back to an export'}, '-',
    {label: 'Export heightmap…', act: openHeightExport, k: 'to edit elsewhere'},
    {label: 'Import heightmap…', act: openHeightImport}, '-',
    {label: 'Map settings…', act: openMapSettings, k: 'terrain'},
    {label: 'Clean up old builds…', act: openCleanup, k: 'free disk space'},
    {label: 'Preferences…', act: openPrefs, k: 'game folder'},
    {note: 'The project saves by itself as you work.'}];
  if (m === 'edit') return [
    {label: 'Undo', k: 'Ctrl+Z', act: doUndo, dis: !undoS.length}, {label: 'Redo', k: 'Ctrl+Y', act: doRedo, dis: !redoS.length}, '-',
    {label: 'Duplicate', k: 'Ctrl+D', act: duplicateSel, dis: !has}, {label: 'Delete', k: 'Del', act: deleteSel, dis: !has},
    {label: 'Select all of this type', act: selectSameType, dis: !has}, '-',
    {label: 'Check the map', act: () => runBuildTool('check'), k: 'notes C1, C2…'},
    {label: 'Run a map tool…', act: openToolsDlg, k: S.toolsInfo ? S.toolsInfo.tools.length + ' tools' : ''}];
  if (m === 'game') return [
    {label: 'Name and description…', act: () => openFinal(), k: 'in Final export'}, {label: 'Minimap…', act: openMinimap}, {label: 'Workshop picture…', act: openWorkshopPic}, {label: 'Lighting…', act: openLighting}, '-',
    {note: 'Modes, name and description are set in File › Final export; play area and camera limits are in Gameplay.'}];
  if (m === 'help') return [{label: 'Shortcuts', k: '?', act: shortcuts}, Object.assign({label: 'Guide: your first map'}, later(4)), {label: 'About this editor', act: about}];
  return []; }
function openMenu(m, btn) { const el = $('menu'), items = menuItems(m);
  el.innerHTML = items.map((it, i) => it === '-' ? '<div class="hr"></div>' : it.note ? `<div class="note">${esc(it.note)}</div>` : `<button class="mi" data-i="${i}" ${it.dis ? 'disabled' : ''}><span>${esc(it.label)}</span><span class="k">${esc(it.k || '')}</span></button>`).join('');
  el.querySelectorAll('.mi').forEach(b => b.onclick = () => { const it = items[+b.dataset.i]; closeMenus(); if (it.act) it.act(); });
  const r = btn.getBoundingClientRect(); el.style.left = r.left + 'px'; el.style.top = (r.bottom + 4) + 'px'; el.hidden = false; el.dataset.m = m;
  document.querySelectorAll('.mb').forEach(b => b.classList.toggle('open', b === btn)); }
function closeMenus() { $('menu').hidden = true; $('menu').dataset.m = ''; document.querySelectorAll('.mb').forEach(b => b.classList.remove('open')); }
app.closeMenus = closeMenus;
document.querySelectorAll('.mb').forEach(b => { b.onclick = e => { e.stopPropagation(); if ($('menu').dataset.m === b.dataset.menu) closeMenus(); else openMenu(b.dataset.menu, b); };
  b.onmouseenter = () => { if (!$('menu').hidden && $('menu').dataset.m !== b.dataset.menu) openMenu(b.dataset.menu, b); }; });
document.addEventListener('click', e => { if (!$('menu').contains(e.target)) closeMenus(); if (!$('pop').hidden && !$('pop').contains(e.target) && e.target.id !== 'chipCheck') closePop(); });
function closeOverlays() { if (!$('dlgBack').hidden) { closeDlg(); return true; } if (!$('menu').hidden) { closeMenus(); return true; } if (!$('pop').hidden) { closePop(); return true; } return false; }
app.closeOverlays = closeOverlays;

// ---------- dialogs ----------
function openDlg(html, wire) { $('dlg').innerHTML = html; $('dlgBack').hidden = false; $('dlg').querySelectorAll('[data-close]').forEach(b => b.onclick = closeDlg); if (wire) wire($('dlg')); }
function closeDlg() { $('dlgBack').hidden = true; $('dlg').innerHTML = ''; dlgKind = ''; }
$('dlgBack').addEventListener('mousedown', e => { if (e.target.id === 'dlgBack') closeDlg(); });
let dlgKind = '';
function openProjects() { dlgKind = 'projects';
  openDlg(`<h2>Open project</h2><div class="list">${S.projects.map(p => `<div class="it" data-p="${esc(p.name)}"><div class="tx"><b>${esc(p.name.replace(/_/g, ' '))}</b><div class="mut">${esc(p.layout)}</div></div>${p.name === S.project ? '<span class="ok">open</span>' : '<button class="btn sm">Open</button>'}</div>`).join('') || '<div class="it mut">No projects yet: File › New map project makes one.</div>'}</div>
    <div class="mut">Projects are the map folders in your projects folder (Documents\\TDF Map Editor\\projects).</div><div class="foot"><button class="btn" data-close>Close</button></div>`,
    d => d.querySelectorAll('[data-p]').forEach(it => it.onclick = () => switchProject(it.dataset.p))); }
function openToolsDlg() { dlgKind = 'tools'; const ti = S.toolsInfo || {tools: [], missing: []}, run = S.job && S.job.state === 'running';
  openDlg(`<h2>Map tools</h2><div class="mut">Pipeline steps for this map (from its editor/tools.json). They run on this PC one at a time; a tool that rewrites the layout shows up here as an outside change.</div>
    ${ti.missing.length ? `<div class="err">This Python is missing ${esc(ti.missing.join(', '))}. In a command window: <code>py -m pip install ${esc(ti.missing.map(m => m === 'PIL' ? 'pillow' : m).join(' '))}</code>, then restart run_editor.bat.</div>` : ''}
    <div class="list">${ti.tools.map(t => `<div class="it"><div class="tx"><b>${esc(t.label || t.name)}</b><div class="mut">${esc(t.title || t.note || '')}</div></div><button class="btn sm go" data-run="${esc(t.name)}" ${run || ti.missing.length ? 'disabled' : ''}>Run</button></div>`).join('') || '<div class="it mut">This map has no tools.</div>'}</div>
    ${jobHtml()}<div class="foot"><button class="btn" data-close>Close</button></div>`,
    d => d.querySelectorAll('[data-run]').forEach(b => b.onclick = () => runTool(b.dataset.run))); scrollLog(); }
function jobHtml() { const j = S.job; if (!j || !j.tool) return ''; return `<div class="${j.state === 'failed' ? 'err' : j.state === 'done' ? 'ok' : 'mut'}">${esc(j.tool)}: ${esc(j.state)}</div><pre id="jobLog">${esc((j.log || '').slice(-8000))}</pre>`; }
function scrollLog() { const l = $('jobLog'); if (l) l.scrollTop = l.scrollHeight; }
app.jobChanged = () => { if (dlgKind === 'tools') openToolsDlg(); else panel(); };
function shortcuts() { dlgKind = 'help'; const rows = [
    ['Map', 'Wheel zooms · right or middle drag pans · WASD pan (Shift faster), and the arrow keys when nothing is selected · H or ? shows this'],
    ['Gameplay', 'Zone stamp: pick a type, click the map, R turns 15° · drag a zone to move, corners resize, the knob turns · Configurations: click a slot, then a lit-up zone, or + places a new one that fills it · Esc stops'],
    ['Select', 'Click selects · Shift-click adds · drag empty ground for a box · drag an object to move it'],
    ['Move and turn', 'Red and green arrows move along one axis · blue ring turns (15° steps, snaps to roads; Alt: free) · R turns with the mouse · arrow keys nudge 1 m (Shift 10 m) · X world/object axes · Q quick align (roads) · G grid (size and angle beside it)'],
    ['Edit', 'Ctrl+Z undo · Ctrl+Y redo · Ctrl+D duplicate · Del delete · Esc cancels, then back to Select · V Select'],
    ['Export', 'Ctrl+E quick export into the official editor · File › Final export makes it ready to play'],
    ['Roads and lots', 'Click points; Enter or double-click finishes and the tool stays on · right-click or Backspace removes the last point · points snap to other roads (Alt: no snap); a road ending on another joins it · T new roads curved or straight'],
    ['Road points', 'Select a road, click a point: drag its handles (Alt breaks the pair) · C makes it a corner · double-click a road or lot adds a point · Del removes the point · drag a junction and every road on it follows'],
    ['Objects', 'In Select, pick from the list below, click the map to place · R / Shift+R turns 90° · Esc stops placing'],
    ['Notes', 'Pen: drag draws · Text: click pins a note · Box: drag a box · Alt-click erases · N shows or hides notes'],
    ['Script', 'Wheel zooms · Space+drag or the middle mouse pans · drag from a pin to another to wire, into empty space to add a node already wired · drag a wire off an input to move or drop it · Tab or right-click adds a node · double-click a trigger opens its graph, Esc goes back · F fits · M View map · Ctrl+C / Ctrl+V copy nodes (also into another trigger) · Ctrl+D duplicates · Del deletes · Ctrl+Z / Ctrl+Y'],
    ['Satellite images', 'Align an image, then drag it to move, a corner to turn and scale (Alt: scale only), an edge to scale from the opposite edge (Shift: stretch one way) · arrows nudge · Ctrl+V pastes a screenshot as a new image']];
  openDlg(`<h2>Shortcuts</h2><table>${rows.map(r => `<tr><td><b>${r[0]}</b></td><td>${r[1]}</td></tr>`).join('')}</table><div class="foot"><button class="btn" data-close>Close</button></div>`); }
app.shortcuts = shortcuts;
// ---------- heightmaps and map settings ----------
async function loadProject() { try { S.proj = await getJ('/api/v2/project'); } catch (e) { S.proj = null; } return S.proj; }
function reloadHill() { hill.src = '/hillshade.png?t=' + Date.now(); }
async function openHeightExport() { dlgKind = 'hmx'; const P = await loadProject();
  if (!P || !P.terrain_build) { openDlg(`<h2>Export heightmap</h2><div class="err">This project has no terrain build yet.</div><div class="foot"><button class="btn" data-close>Close</button></div>`); return; }
  openDlg(`<h2>Export heightmap</h2><div class="mut">The map's terrain as an image, to edit in another program (World Machine, Gaea, Krita, GIMP, …). Bring it back with File › Import heightmap. Roads, lots and buildings are not in it: they are graded into the terrain when you export the map.</div>
    <label class="chk"><input type="radio" name="hf" value="png" checked> <span><b>16-bit PNG</b> <span class="mut">· opens almost anywhere. Black and white are the lowest and highest point; the range in metres is in the file name.</span></span></label>
    <label class="chk"><input type="radio" name="hf" value="tif"> <span><b>32-bit float TIFF</b> <span class="mut">· heights in metres, no range to remember. For terrain programs that read float TIFF.</span></span></label>
    <div class="mut">Terrain from ${esc(P.terrain_build)}${P.terrain_guessed ? ' (guessed: the newest terrain build; change it in File › Map settings)' : ''}.</div>
    <div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="hxGo">Download</button></div>`,
    d => { d.querySelector('#hxGo').onclick = () => { const f = d.querySelector('input[name=hf]:checked').value; const a = document.createElement('a'); a.href = '/api/v2/heightmap?fmt=' + f; a.click(); flash('Heightmap downloading. Keep its size and, for PNG, its range when you edit it.'); closeDlg(); }; }); }
async function openHeightImport() { dlgKind = 'hmi'; const P = await loadProject(); const ex = (P && P.heightmap_export) || {};
  openDlg(`<h2>Import heightmap</h2><div class="mut">Replaces the map's terrain with an image's heights. A new terrain build is made; the current one (${esc(P && P.terrain_build || '?')}) is kept, so you can go back in File › Map settings.</div>
    <label class="f" style="display:flex;flex-direction:column;gap:4px">Image (PNG, TIFF; square)<input type="file" id="hiFile" accept=".png,.tif,.tiff,image/png,image/tiff"></label>
    <div class="two" style="display:grid;grid-template-columns:1fr 1fr;gap:8px"><label style="display:flex;flex-direction:column;gap:4px">Black is (m)<input class="fld" id="hiLo" type="number" step="0.1" value="${ex.lo ?? ''}"></label><label style="display:flex;flex-direction:column;gap:4px">White is (m)<input class="fld" id="hiHi" type="number" step="0.1" value="${ex.hi ?? ''}"></label></div>
    <div class="mut" id="hiNote">${ex.file ? `Filled in from your last export (${esc(ex.file)}).` : 'For a 16-bit PNG exported here, the range is in its file name.'} Float TIFFs hold metres and need no range. Other sizes are resized to the map's.</div>
    <div id="hiRes"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="hiGo" disabled>Import</button></div>`,
    d => { const f = d.querySelector('#hiFile'), go = d.querySelector('#hiGo');
      f.onchange = () => { const fl = f.files[0]; go.disabled = !fl; if (!fl) return; const m = fl.name.match(/_(-?[\d.]+)-(-?[\d.]+)m\.png$/i); if (m) { d.querySelector('#hiLo').value = m[1]; d.querySelector('#hiHi').value = m[2]; d.querySelector('#hiNote').textContent = 'Range read from the file name.'; }
        if (/\.tiff?$/i.test(fl.name)) d.querySelector('#hiNote').textContent = 'A float TIFF needs no range; for a 16-bit TIFF, fill in black and white.'; };
      go.onclick = async () => { const fl = f.files[0]; if (!fl) return; go.disabled = true; go.textContent = 'Importing…';
        const q = new URLSearchParams({name: fl.name, lo: d.querySelector('#hiLo').value, hi: d.querySelector('#hiHi').value});
        const j = await req('/api/v2/heightmap?' + q, {method: 'POST', body: fl});
        if (j.error) { d.querySelector('#hiRes').innerHTML = `<div class="err">${esc(j.error)}</div>`; go.disabled = false; go.textContent = 'Import'; return; }
        d.querySelector('#hiRes').innerHTML = `<div class="ok">New terrain ${esc(j.build)}: ${j.zmin}–${j.zmax} m; ${j.moved_cells.toLocaleString()} cells moved more than 0.25 m (most ${j.max_change_m} m).${j.note ? ' ' + esc(j.note) + '.' : ''}</div><div class="mut">The map below shows it now. Export the map to grade the roads into it.</div>`;
        go.textContent = 'Done'; reloadHill(); loadProject(); }; }); }
async function openMapSettings() { dlgKind = 'settings'; const P = await loadProject(); if (!P) { flash('Could not read the project settings'); return; }
  openDlg(`<h2>Map settings</h2><label style="display:flex;flex-direction:column;gap:4px">Terrain<select class="fld" id="msT">${(P.builds || []).slice().reverse().map(b => `<option ${b === P.terrain_build ? 'selected' : ''}>${esc(b)}</option>`).join('')}</select></label>
    <div class="mut">The build whose heights are the map's terrain: the next export grades the roads into it. Imported heightmaps are build_hm1, build_hm2, …; builds ending in ig come from Ridge Lifter.${P.terrain_guessed ? ' <b>Not set yet:</b> the newest terrain build is guessed.' : ''}</div>
    <div class="mut">Game file name: ${esc(P.game_name || '?')}. Name, size, scale and lighting arrive with New map (milestone 3).</div>
    <div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="msGo">Save</button></div>`,
    d => d.querySelector('#msGo').onclick = async () => { const tb = d.querySelector('#msT').value; const j = await req('/api/v2/project', {method: 'PUT', body: JSON.stringify({terrain_build: tb})});
      if (j.error) { flash(j.error); return; } reloadHill(); loadProject(); closeDlg(); flash('Terrain: ' + tb + (j.warning ? ' (' + j.warning + ')' : '')); }); }
// any request whose answer is not usable JSON becomes {error: ...}, so a dialog never fails silently
async function req(url, opts) { let r; try { r = await fetch(url, opts); } catch (e) { return {error: 'The editor server is not answering: is run_editor2.bat still running?'}; }
  const t = await r.text(); try { const j = JSON.parse(t); if (!r.ok && !j.error) j.error = 'Error ' + r.status; return j; }
  catch (e) { return {error: r.status === 404 ? 'The editor server is older than this page: close run_editor2.bat and start it again.' : `Error ${r.status}: ${t.slice(0, 200)}`}; } }
// ---------- new map project ----------
const NM = {title: '', src: 'heightmap', info: null};
async function openNewMap() { dlgKind = 'newmap'; if (!NM.info) { try { NM.info = await getJ('/api/v2/newmap'); } catch (e) { NM.info = {biomes: {}, stock: []}; } }
  openDlg(`<h2>New map project</h2><label style="display:flex;flex-direction:column;gap:4px">Project name<input class="fld" id="nmT" placeholder="Untitled map" value="${esc(NM.title)}"></label>
    <div style="font-weight:600">Start from</div>
    <button class="opt${NM.src === 'existing' ? ' on' : ''}" data-src="existing"><b>An existing map</b><span class="mut">A game map, or one from a mod or the official editor: its terrain and buildings come across.</span></button>
    <button class="opt${NM.src === 'heightmap' ? ' on' : ''}" data-src="heightmap"><b>A heightmap</b><span class="mut">A PNG or TIFF from any terrain program. You set the size, height range and biome.</span></button>
    <button class="opt${NM.src === 'place' ? ' on' : ''}" data-src="place"><b>A real place (OpenStreetMap)</b><span class="mut">Heights, roads, buildings and aerial photos downloaded for you (needs the internet).</span></button>
    <div id="nmErr"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="nmNext">Next</button></div>`,
    d => { d.querySelectorAll('[data-src]').forEach(b => b.onclick = () => { NM.src = b.dataset.src; d.querySelectorAll('[data-src]').forEach(x => x.classList.toggle('on', x === b)); });
      d.querySelector('#nmNext').onclick = () => { NM.title = d.querySelector('#nmT').value.trim(); if (!NM.title) { d.querySelector('#nmErr').innerHTML = '<div class="err">Give the map a name.</div>'; return; } if (NM.src === 'existing') nmExisting(); else if (NM.src === 'place') nmPlace(); else nmHeight(); }; }); }
function biomeSel(id) { return `<select class="fld" id="${id}">${Object.entries(NM.info.biomes).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select>`; }
function nmExisting() { dlgKind = 'newmap';
  openDlg(`<h2>Import an existing map</h2><input class="fld" id="nmQ" placeholder="Search game and mod maps"><div class="list" id="nmL" style="max-height:300px;overflow:auto"></div>
    <div class="mut">The map keeps its own ground textures and lighting. Roads, lots and anything you draw are painted over them on export.</div>
    <label style="display:flex;flex-direction:column;gap:4px"><span>Roads <span class="xp">Experimental</span></span><select class="fld" id="nmR"><option value="convert" selected>Turn them into editor roads (rougher than drawn ones)</option><option value="keep">Keep the original road paint and markings as they are</option><option value="none">Leave them out</option></select></label>
    <div class="mut" id="nmRh">The roads are recognised from the map's road paint and markings: you can edit and regrade them, and Export paints them again. Check junctions and road ends afterwards.</div>
    <div class="mut">Maps in mod folders (made with the official editor, or from other mods and the Workshop) are listed with their mod and only read: the mod is left as it is. Not listed? Browse for its .land file, or paste its path below; its other files (.sws, .limits, .lighting…) must sit beside it.</div>
    <div style="display:flex;gap:6px"><input class="fld" id="nmPath" placeholder="Path of a .land file, e.g. C:\\…\\mods\\my_mod\\basis\\spawns\\my_map.land" style="flex:1"><button class="btn" id="nmPathGo">Use</button></div>
    <div id="nmRes"></div><div class="foot"><button class="btn" id="nmBack">‹ Back</button><button class="btn" id="nmBr">Browse for a .land file…</button><span class="grow"></span><button class="btn go" id="nmGo" disabled>Import map</button></div>`,
    d => { let pick = null; const draw = () => { const q = d.querySelector('#nmQ').value.toLowerCase();
        d.querySelector('#nmL').innerHTML = (NM.picked || []).concat(NM.info.stock).filter(m => !q || m.name.toLowerCase().includes(q) || m.source.toLowerCase().includes(q)).map(m => `<div class="it" data-m="${esc(m.key)}" style="${m.key === pick ? 'background:#2a3036' : ''}"><div class="tx">${esc(m.name)} <span class="mut">· ${m.size.toLocaleString()} m${m.source !== 'base' ? ' · ' + esc(m.source) : ''}</span></div></div>`).join('') || '<div class="it mut">No maps found.</div>';
        d.querySelectorAll('[data-m]').forEach(it => it.onclick = () => { pick = it.dataset.m; d.querySelector('#nmGo').disabled = false; draw(); }); };
      d.querySelector('#nmQ').oninput = draw; draw(); d.querySelector('#nmBack').onclick = openNewMap;
      if (!NM.info.stock.length && !(NM.picked || []).length) d.querySelector('#nmL').innerHTML = '<div class="it mut">The game was not found, so its maps cannot be listed: set the game folder in File › Preferences, or browse for a .land file.</div>';
      const usePick = r => { if (r.error) { d.querySelector('#nmRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; } if (!r.path) return;
        const key = 'file:' + r.path.replace(/\.land$/i, ''); NM.picked = (NM.picked || []).filter(m => m.key !== key); NM.picked.unshift({key, name: r.name, size: r.size, source: 'chosen file', mod: true});
        d.querySelector('#nmRes').innerHTML = r.records ? '' : '<div class="mut">No .sws beside that file: the terrain comes across without buildings.</div>';
        pick = key; d.querySelector('#nmQ').value = ''; d.querySelector('#nmGo').disabled = false; draw(); };
      d.querySelector('#nmBr').onclick = async () => { const b = d.querySelector('#nmBr'); b.disabled = true; const r = await req('/api/v2/pickmap', {method: 'POST'}); b.disabled = false; usePick(r); };
      d.querySelector('#nmPathGo').onclick = async () => { const v = d.querySelector('#nmPath').value.trim(); if (v) usePick(await req('/api/v2/pickmap?' + new URLSearchParams({path: v}), {method: 'POST'})); };
      d.querySelector('#nmPath').onkeydown = e => { if (e.key === 'Enter') d.querySelector('#nmPathGo').click(); };
      d.querySelector('#nmGo').onclick = () => nmCreate('?' + new URLSearchParams({source: 'existing', title: NM.title, map: pick, biome: 'temperate', roads: d.querySelector('#nmR').value}), null, d.querySelector('#nmRes'));
      const RH = {convert: 'The roads are recognised from the map\'s road paint and markings: you can edit and regrade them, and Export paints them again. Check junctions and road ends afterwards.', keep: 'The map\'s own road paint and markings go back on every export exactly as they were. They are not editor roads: you cannot edit them here, and buildings placed by the tools do not know about them.', none: 'No roads: draw your own.'};
      d.querySelector('#nmR').onchange = e => { d.querySelector('#nmRh').textContent = RH[e.target.value]; }; }); }
function nmHeight() { closeDlg(); const el = document.createElement('div'); el.id = 'nm'; document.body.appendChild(el); let img = null, file = null, box = [0.2, 0.2, 0.8, 0.8], drag = null;
  el.innerHTML = `<div class="hd"><h2>New map project</h2><span class="mut">${esc(NM.title)} · from a heightmap</span><span class="grow"></span><a href="#" id="nmX">Cancel</a></div>
    <div class="area"><canvas id="nmC" width="760" height="760"></canvas><div class="ovl" style="left:12px;top:12px" id="nmHint">Choose a heightmap file</div></div>
    <div class="bar"><button class="btn" id="nmBk">‹ Back</button><div class="fields"><button class="btn" id="nmF">Choose file…</button>
      <label>Terrain size<select class="fld" id="nmS"><option value="2048">2,048 m</option><option value="1024" selected>1,024 m</option><option value="512">512 m</option></select></label>
      <label>Black is (m)<input class="fld" id="nmLo" type="number" value="0" style="width:80px"></label><label>White is (m)<input class="fld" id="nmHi" type="number" value="100" style="width:80px"></label>
      <label>Biome${biomeSel('nmB')}</label><span class="mut" id="nmInfo" style="max-width:260px;font-size:12px"></span></div>
      <div id="nmRes" style="max-width:340px"></div><button class="btn go" id="nmGo" disabled>Create project</button></div>`;
  const cv2 = el.querySelector('#nmC'), g = cv2.getContext('2d');
  const draw = () => { g.fillStyle = '#3b4045'; g.fillRect(0, 0, 760, 760); if (img) { const w = img.naturalWidth, h = img.naturalHeight, n = Math.min(w, h); g.drawImage(img, Math.floor((w - n) / 2), Math.floor((h - n) / 2), n, n, 0, 0, 760, 760); }   // not square: the centred square, as the server crops it g.setLineDash([8, 5]); g.strokeStyle = '#3fae5f'; g.lineWidth = 3; g.strokeRect(box[0] * 760, box[1] * 760, (box[2] - box[0]) * 760, (box[3] - box[1]) * 760); g.setLineDash([]);
    const S_ = +el.querySelector('#nmS').value; el.querySelector('#nmHint').textContent = (file ? file.name + ' · ' : '') + `play area ${Math.round((box[2] - box[0]) * S_)} × ${Math.round((box[3] - box[1]) * S_)} m · drag on the image to draw it`; };
  const pos = e => { const r = cv2.getBoundingClientRect(); return [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))]; };
  cv2.onmousedown = e => { drag = pos(e); }; window.addEventListener('mousemove', e => { if (!drag) return; const p = pos(e); box = [Math.min(drag[0], p[0]), Math.min(drag[1], p[1]), Math.max(drag[0], p[0]), Math.max(drag[1], p[1])]; draw(); });
  window.addEventListener('mouseup', () => { drag = null; });
  el.querySelector('#nmS').onchange = draw;
  el.querySelector('#nmF').onclick = () => { const i = document.createElement('input'); i.type = 'file'; i.accept = '.png,.tif,.tiff,image/png,image/tiff'; i.onchange = () => { file = i.files[0]; if (!file) return;
      const m = file.name.match(/_(-?[\d.]+)-(-?[\d.]+)m\.png$/i); if (m) { el.querySelector('#nmLo').value = m[1]; el.querySelector('#nmHi').value = m[2]; }
      el.querySelector('#nmInfo').textContent = /\.tiff?$/i.test(file.name) ? 'A float TIFF holds metres: black and white are ignored.' : m ? 'Height range read from the file name.' : 'Say what black and white mean in metres.';
      const u = URL.createObjectURL(file); img = new Image(); img.onload = () => { const w = img.naturalWidth, h = img.naturalHeight; if (w !== h) el.querySelector('#nmInfo').textContent += ` The image is ${w} × ${h}: its centred ${Math.min(w, h)} × ${Math.min(w, h)} square is used.`; draw(); }; img.onerror = () => { img = null; draw(); el.querySelector('#nmInfo').textContent += ' (no preview for this file type)'; }; img.src = u; el.querySelector('#nmGo').disabled = false; el.querySelector('#nmF').textContent = 'Change file…'; draw(); }; i.click(); };
  const close = () => el.remove(); el.querySelector('#nmX').onclick = e => { e.preventDefault(); close(); }; el.querySelector('#nmBk').onclick = () => { close(); openNewMap(); };
  el.querySelector('#nmGo').onclick = () => nmCreate('?' + new URLSearchParams({source: 'heightmap', title: NM.title, size: el.querySelector('#nmS').value, lo: el.querySelector('#nmLo').value, hi: el.querySelector('#nmHi').value, biome: el.querySelector('#nmB').value, play: box.map(v => v.toFixed(4)).join(',')}), file, el.querySelector('#nmRes'));
  draw(); }
// ---------- New map › A real place: an OpenStreetMap web map with the map square and the play area (place.py does the downloads) ----------
function leaflet() { if (window.L && L.map) return Promise.resolve(true);
  return new Promise(res => { const c = document.createElement('link'); c.rel = 'stylesheet'; c.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'; document.head.appendChild(c);
    const s = document.createElement('script'); s.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'; s.onload = () => res(true); s.onerror = () => res(false); document.head.appendChild(s); }); }
function placeFrame(lat, lon, C, rot = 0) {  // the same frame as place.py: Web Mercator, one ground metre east-west per pixel; rot: the bearing the map's top faces
  const R = 6378137, sl = Math.sin(lat * Math.PI / 180), Nr = R / Math.sqrt(1 - 0.00669438 * sl * sl), k = R / (Nr * Math.cos(lat * Math.PI / 180));
  const mx = R * lon * Math.PI / 180, my = R * Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)), un = (x, y) => [(2 * Math.atan(Math.exp(y / R)) - Math.PI / 2) * 180 / Math.PI, x / R * 180 / Math.PI];
  const t = rot * Math.PI / 180, c = Math.cos(t), s = Math.sin(t);
  const ll = (fx, fy) => { const xm = (fx - 0.5) * C, ym = (0.5 - fy) * C; return un(mx + (c * xm + s * ym) * k, my + (-s * xm + c * ym) * k); };
  const frac = (la, lo) => { const dx = (R * lo * Math.PI / 180 - mx) / k, dy = (R * Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)) - my) / k;   // lat, lon -> map fractions
    return [(dx * c - dy * s) / C + 0.5, 0.5 - (dx * s + dy * c) / C]; };
  const bearing = (la, lo) => { const dx = R * lo * Math.PI / 180 - mx, dy = R * Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)) - my; return ((Math.atan2(dx, dy) * 180 / Math.PI) + 360) % 360; };
  return {C, k, ll, frac, bearing}; }
async function nmPlace() { closeDlg(); const el = document.createElement('div'); el.id = 'nm'; document.body.appendChild(el);
  const st = {lat: null, lon: null, play: [0.2, 0.2, 0.8, 0.8], check: null, rot: 0};
  el.innerHTML = `<div class="hd"><h2>New map project</h2><span class="mut">${esc(NM.title)} · from a real place</span><span class="grow"></span><a href="#" id="nmX">Cancel</a></div>
    <div class="area" style="position:relative"><div id="nmMap" style="width:100%;height:100%;min-height:500px;background:#2b3035"></div><div class="ovl" style="left:56px;top:12px;max-width:520px;z-index:1000" id="nmHint">Find a place: a town, an address, coordinates or a Google Maps link. The map square stays in the middle of the view: pan the map to move it. Drag the orange corners to set the play area, and the blue handle (or Rotation) to turn the square.</div></div>
    <div class="bar"><button class="btn" id="nmBk">‹ Back</button><div class="fields">
      <label>Find a place<span style="display:flex;gap:4px"><input class="fld" id="nmQ" style="width:240px" placeholder="Chattanooga, TN · 35.05, -85.31 · a maps link"><button class="btn" id="nmGoQ">Go</button></span></label>
      <label>Terrain size<select class="fld" id="nmS"><option value="2048">2,048 m</option><option value="1024" selected>1,024 m</option><option value="512">512 m</option></select></label>
      <label title="Lower fits more real ground into the map, packed tighter: buildings keep their game size, streets get closer. 0.85 = Los Alamos and Chattanooga.">Scale <span id="nmScV">0.85</span><input type="range" id="nmSc" min="0.5" max="1" step="0.05" value="0.85" style="width:110px"></label>
      <label title="The compass direction the top of the map faces: 0 = north. Drag the blue handle above the square, or type it.">Rotation<span style="display:flex;gap:4px;align-items:center"><input type="range" id="nmRot" min="-180" max="180" step="1" value="0" style="width:100px"><input class="fld" id="nmRotN" type="number" min="-180" max="180" step="1" value="0" style="width:58px">°</span></label>
      <label>Biome${biomeSel('nmB')}</label>
      <div class="nmchk"><span><input type="checkbox" id="nmR" checked> Import roads</span><span><input type="checkbox" id="nmBu" checked> Place buildings automatically</span><span><input type="checkbox" id="nmPh" checked disabled> Download aerial photos</span></div>
      <span class="mut" id="nmInfo" style="max-width:300px;font-size:12px">Heights download for any place; where the US lidar exists they are 1 m.</span></div>
      <div id="nmRes" style="max-width:320px"></div><button class="btn go" id="nmGo" disabled>Create project</button></div>`;
  const close = () => el.remove(); el.querySelector('#nmX').onclick = e => { e.preventDefault(); close(); }; el.querySelector('#nmBk').onclick = () => { close(); openNewMap(); };
  const ok = await leaflet(); const info = el.querySelector('#nmInfo'), res = el.querySelector('#nmRes'), go = el.querySelector('#nmGo');
  const size = () => +el.querySelector('#nmS').value, scale = () => +el.querySelector('#nmSc').value;
  let map = null, sq = null, pl = null, cA = null, cB = null, hR = null, hL = null;
  const setRot = v => { v = Math.round(((+v % 360) + 540) % 360 - 180); st.rot = v; el.querySelector('#nmRot').value = v; el.querySelector('#nmRotN').value = v; };
  const draw = () => { if (!map) return; const c = map.getCenter(); st.lat = c.lat; st.lon = c.lng; const f = placeFrame(c.lat, c.lng, Math.ceil(size() / scale()), st.rot);
    const ring = (a, b, c_, d) => [f.ll(a, b), f.ll(c_, b), f.ll(c_, d), f.ll(a, d)];
    if (sq) sq.remove(); if (pl) pl.remove(); sq = L.polygon(ring(0, 0, 1, 1), {color: '#4fc3f7', weight: 2, fill: false, dashArray: '6 4', interactive: false}).addTo(map);
    if (hR) hR.remove(); if (hL) hL.remove();                             // the turn handle: above the middle of the map's top edge
    hL = L.polyline([f.ll(0.5, 0), f.ll(0.5, -0.08)], {color: '#4fc3f7', weight: 2, interactive: false}).addTo(map);
    hR = L.marker(f.ll(0.5, -0.08), {draggable: true, title: 'Drag to turn the map square', icon: L.divIcon({className: 'nmrot', iconSize: [14, 14]})}).addTo(map);
    hR.on('drag', e => { const ll = e.target.getLatLng(); setRot(f.bearing(ll.lat, ll.lng)); const f2 = placeFrame(st.lat, st.lon, f.C, st.rot);
      sq.setLatLngs([f2.ll(0, 0), f2.ll(1, 0), f2.ll(1, 1), f2.ll(0, 1)]); const pp = st.play; pl.setLatLngs([f2.ll(pp[0], pp[1]), f2.ll(pp[2], pp[1]), f2.ll(pp[2], pp[3]), f2.ll(pp[0], pp[3])]); hL.setLatLngs([f2.ll(0.5, 0), ll]);
      cA.setLatLng(f2.ll(pp[0], pp[1])); cB.setLatLng(f2.ll(pp[2], pp[3])); hint(); });
    hR.on('dragend', draw);
    const p = st.play; pl = L.polygon(ring(p[0], p[1], p[2], p[3]), {color: '#e0a040', weight: 2, fillOpacity: 0.08, interactive: false}).addTo(map);
    const mk = (fx, fy, which) => { const m = L.marker(f.ll(fx, fy), {draggable: true, icon: L.divIcon({className: 'nmcorner', iconSize: [12, 12]})}).addTo(map);
      m.on('drag', e => { const ll = e.target.getLatLng(), q_ = f.frac(ll.lat, ll.lng);
        const fx_ = Math.max(0, Math.min(1, q_[0])), fy_ = Math.max(0, Math.min(1, q_[1]));
        if (which === 'a') { st.play[0] = Math.min(fx_, st.play[2] - 0.05); st.play[1] = Math.min(fy_, st.play[3] - 0.05); } else { st.play[2] = Math.max(fx_, st.play[0] + 0.05); st.play[3] = Math.max(fy_, st.play[1] + 0.05); }
        const pp = st.play; pl.setLatLngs(ring(pp[0], pp[1], pp[2], pp[3])); hint(); }); return m; };
    if (cA) cA.remove(); if (cB) cB.remove(); cA = mk(p[0], p[1], 'a'); cB = mk(p[2], p[3], 'b'); hint(); };
  const hint = () => { const S_ = size(), C = Math.ceil(S_ / scale()); el.querySelector('#nmHint').textContent = `Map square (blue): ${S_.toLocaleString()} m in the game = ${C.toLocaleString()} m of real ground. Play area (orange): ${Math.round((st.play[2] - st.play[0]) * S_)} × ${Math.round((st.play[3] - st.play[1]) * S_)} m. Rotation ${st.rot}° (the map's top faces ${st.rot === 0 ? 'north' : st.rot + '° from north'}). Pan the map to move the square; drag the orange corners, or the blue handle to turn it.`; };
  if (ok) { map = L.map(el.querySelector('#nmMap'), {zoomControl: true}).setView([35.0456, -85.3097], 15);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
    map.on('moveend', () => { draw(); st.check = null; go.disabled = true; info.textContent = 'Moved: press Go (or Check this place) to see what can be downloaded here.'; checkSoon(); }); }
  else el.querySelector('#nmMap').innerHTML = '<div class="mut" style="padding:40px">The web map could not load (no internet?). Type coordinates in Find a place and press Go.</div>';
  let ct = null; const checkSoon = () => { clearTimeout(ct); ct = setTimeout(doCheck, 900); };
  const doCheck = async () => { if (st.lat == null) return; info.textContent = 'Checking what can be downloaded here…';
    const j = await req('/api/v2/place/check?' + new URLSearchParams({lat: st.lat, lon: st.lon})); if (j.error) { info.innerHTML = `<span class="err">${esc(j.error)}</span>`; return; }
    st.check = j; const ph = el.querySelector('#nmPh'); ph.disabled = !j.photos; ph.checked = !!j.photos;
    info.innerHTML = `<b>Heights:</b> ${esc(j.heights)}<br><b>Photos:</b> ${esc(j.photos_text)}`; go.disabled = false; };
  const find = async () => { const q = el.querySelector('#nmQ').value.trim(); if (!q) return; info.textContent = 'Searching…';
    const j = await req('/api/v2/place/find?' + new URLSearchParams({q})); if (j.error || !j.results.length) { info.innerHTML = `<span class="err">${esc(j.error || 'Nothing found: try a town name or coordinates.')}</span>`; return; }
    const r = j.results[0]; if (map) { const f = placeFrame(r.lat, r.lon, Math.ceil(size() / scale()) * 1.4); map.fitBounds([f.ll(0, 0), f.ll(1, 1)]); } else { st.lat = r.lat; st.lon = r.lon; doCheck(); } info.textContent = r.name; };
  el.querySelector('#nmGoQ').onclick = find; el.querySelector('#nmQ').addEventListener('keydown', e => { if (e.key === 'Enter') find(); });
  el.querySelector('#nmRot').oninput = e => { setRot(e.target.value); draw(); }; el.querySelector('#nmRotN').onchange = e => { setRot(e.target.value); draw(); };
  el.querySelector('#nmS').onchange = draw; el.querySelector('#nmSc').oninput = e => { el.querySelector('#nmScV').textContent = (+e.target.value).toFixed(2); draw(); };
  go.onclick = () => nmCreate('?' + new URLSearchParams({source: 'place', title: NM.title, lat: st.lat.toFixed(6), lon: st.lon.toFixed(6), size: size(), scale: scale(), biome: el.querySelector('#nmB').value,
    play: st.play.map(v => v.toFixed(4)).join(','), rot: st.rot, roads: el.querySelector('#nmR').checked ? 1 : 0, buildings: el.querySelector('#nmBu').checked ? 1 : 0, photos: el.querySelector('#nmPh').checked ? 1 : 0}), null, res);
  if (map) { draw(); checkSoon(); } }
async function nmCreate(q, body, res) { res.innerHTML = '<div class="mut">Creating…</div>';
  const j = await req('/api/v2/newmap' + q, {method: 'POST', body: body || ''});
  if (j.error) { res.innerHTML = `<div class="err">${esc(j.error)}</div>`; return; }
  for (;;) { const jb = await getJ('/api/job'); if (jb.state !== 'running') { if (jb.state === 'done') { res.innerHTML = '<div class="ok">Made. Opening it…</div>'; await loadProjects(); switchProject(j.folder); } else res.innerHTML = `<div class="err">It failed: ${esc((jb.log || '').slice(-400))}</div>`; return; }
    res.innerHTML = `<div class="mut">Working… ${esc(((jb.log || '').trim().split('\n').pop() || '').slice(0, 90))}</div>`; await new Promise(r => setTimeout(r, 800)); } }
// ---------- export history and clean-up ----------
async function openHistory() { dlgKind = 'history'; const j = await req('/api/v2/history');
  openDlg(`<h2>Export history</h2><div class="mut">Each export keeps a small record of the layout, gameplay and terrain it used. Restoring one puts that layout back (the current one goes to layout_history); export again to rebuild it.</div>
    <div class="list" style="max-height:340px;overflow:auto">${(j.exports || []).map(e => `<div class="it"><div class="tx"><b>${esc(e.when || e.file)}</b> <span class="${e.kind === 'quick' ? 'dim' : 'ok'}">${e.kind === 'quick' ? 'quick' : 'final'}</span> <span class="mut">· ${e.roads} roads · ${e.buildings.toLocaleString()} objects · ${esc(e.terrain_build || '')}${e.modes.length ? ' · ' + esc(e.modes.join(', ')) : ''} · ${e.kb} KB</span></div><button class="btn sm" data-h="${esc(e.file)}">Restore</button></div>`).join('') || '<div class="it mut">No exports from this editor yet.</div>'}</div>
    <div id="hRes"></div><div class="foot"><button class="btn" data-close>Close</button></div>`,
    d => d.querySelectorAll('[data-h]').forEach(b => b.onclick = async () => { if (!b.dataset.armed) { b.dataset.armed = 1; b.textContent = 'Restore? click again'; return; }
      await saveLayout(true); const r = await req('/api/v2/history', {method: 'POST', body: JSON.stringify({file: b.dataset.h})});
      d.querySelector('#hRes').innerHTML = r.error ? `<div class="err">${esc(r.error)}</div>` : `<div class="ok">${r.done.map(esc).join('<br>')}</div>`; loadGP(); loadStatus(); reloadHill(); })); }
async function openCleanup() { dlgKind = 'cleanup'; const j = await req('/api/v2/cleanup'); if (j.error) { flash(j.error); return; }
  openDlg(`<h2>Clean up old builds</h2><div class="mut">Old builds are full copies of the map files from earlier runs. Exports keep a small record instead now (File › Export history), so these are no longer needed. Deleting cannot be undone.</div>
    <div style="font-weight:600">Kept</div><div class="list">${j.keep.map(k => `<div class="it"><div class="tx"><b>${esc(k.build)}</b> <span class="mut">· ${esc(k.why)}</span></div></div>`).join('')}</div>
    <div style="font-weight:600">To delete (${j.move.length}, ${j.total_mb.toLocaleString()} MB)</div><div class="list" style="max-height:200px;overflow:auto">${j.move.map(m => `<div class="it"><div class="tx">${esc(m.build)} <span class="mut">· ${m.mb} MB</span></div></div>`).join('') || '<div class="it mut">Nothing to move.</div>'}</div>
    <div id="cRes"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="cGo" ${j.move.length ? '' : 'disabled'}>Delete ${j.move.length} builds</button></div>`,
    d => d.querySelector('#cGo').onclick = async () => { const g = d.querySelector('#cGo'); if (!g.dataset.armed) { g.dataset.armed = 1; g.textContent = `Delete ${j.total_mb.toLocaleString()} MB for good? Click again`; return; }
      g.disabled = true; g.textContent = 'Deleting…'; const r = await req('/api/v2/cleanup', {method: 'POST', body: JSON.stringify({builds: j.move.map(m => m.build)})});
      d.querySelector('#cRes').innerHTML = r.error ? `<div class="err">${esc(r.error)}</div>` : `<div class="ok">Deleted ${r.deleted} builds (${r.mb.toLocaleString()} MB).</div>`; g.textContent = 'Done'; }); }
// ---------- export, import, save as ----------
async function loadStatus() { try { S.status = await getJ('/api/v2/status'); } catch (e) { S.status = null; } chrome();
  if (S.status && S.status.first_run && !S.firstShown) { S.firstShown = true; req('/api/v2/first_run_done', {method: 'POST'}); NM.title = ''; setTimeout(() => { openNewMap(); const h = $('dlg').querySelector('h2'); if (h) h.insertAdjacentHTML('afterend', '<div class="mut">Welcome! This is a starter map of gentle hills to try the tools on. Start your own map here: from a real place, a heightmap or one of the game\'s maps. File › New map project brings this back.</div>'); }, 400); }
  return S.status; }
app.loadStatus = loadStatus;
// ---------- export: Quick (into the official editor, no options) and Final (ready to play) (user, 26 Nov 22:22) ----------
function modField(id, val) { return `<label style="display:flex;flex-direction:column;gap:4px">Mod folder <span class="dim" style="font-weight:400">(a mod in the game's mods folder, or the mods folder itself for a new mod named after this map)</span><span style="display:flex;gap:6px"><input class="fld" id="${id}" value="${esc(val || '')}" placeholder="…\\mods\\my_maps\\basis\\spawns"><button class="btn" id="${id}B">Browse…</button></span></label><div id="${id}W" class="mut"></div>`; }
function wireModField(d, id, onOk) { const inp = d.querySelector('#' + id), w = d.querySelector('#' + id + 'W');
  d.querySelector('#' + id + 'B').onclick = async () => { const b = d.querySelector('#' + id + 'B'); b.disabled = true; b.textContent = 'Choose in the window…';
    const j = await req('/api/v2/pickfolder?' + new URLSearchParams({start: inp.value, title: 'Choose the mod folder (or its basis\\spawns)'}), {method: 'POST'});
    b.disabled = false; b.textContent = 'Browse…'; if (j.error) { flash(j.error); return; } if (j.path) { inp.value = j.path; where(); } };
  const where = async () => { const v = inp.value.trim(); if (!v) { w.innerHTML = ''; onOk(false); return; }
    const t = await req('/api/v2/modtarget?path=' + encodeURIComponent(v)); onOk(!t.error && t.parent_ok);
    w.innerHTML = t.error ? `<span class="err">${esc(t.error)}</span>` : !t.parent_ok ? '<span class="err">That folder does not exist.</span>' : `Files go to <b>${esc(t.spawns)}</b>${t.mod_json ? '' : ` <span class="warn">· a new mod "${esc(t.mod)}" is set up (mod.json and an icon)</span>`}`; };
  inp.addEventListener('change', where); where(); }
async function quickExport() {          // a folder picker and nothing else (user, 26 Nov 22:39)
  if (S.job && S.job.state === 'running') { flash('A tool is still running: wait for it to finish.'); return; }
  dlgKind = 'quick'; const st = await loadStatus() || {}, pf = st.mod_spawns ? {} : await req('/api/v2/prefs');
  openDlg(`<h2>Quick export</h2><div class="mut">Brings the map into the official editor to look at, bake or edit: no game modes. About a minute and a half; progress shows at the bottom right.</div>${modField('qxM', st.mod_spawns || pf.mods_dir)}${!st.mod_spawns && !pf.mods_dir ? '<div class="warn">The game was not found: choose its mods folder, or set the game folder in File › Preferences.</div>' : ''}
    <div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="qxGo" disabled>Quick export</button></div>`,
    d => { const go = d.querySelector('#qxGo'); wireModField(d, 'qxM', ok => { go.disabled = !ok; });
      d.querySelector('#qxM').addEventListener('keydown', e => { if (e.key === 'Enter' && !go.disabled) go.click(); });
      go.onclick = () => { const v = d.querySelector('#qxM').value.trim(); closeDlg(); runQuick(v); }; setTimeout(() => go.focus(), 50); }); }
async function runQuick(modSpawns) {
  await saveLayout(true);
  const j = await req('/api/v2/export', {method: 'POST', body: JSON.stringify({kind: 'quick', mod_spawns: modSpawns || ''})});
  if (j.error) { qxPanel('err', 'Quick export', j.error); return; }
  qxPanel('run', 'Quick export', 'Grading the terrain and writing the map… about a minute and a half.'); watchJob('qxP', (ok, log) => {
    qxPanel(ok ? 'ok' : 'err', 'Quick export', ok ? 'Done: the map is in the mod folder. Open it in the official editor to look at it or bake it (Update path map, then save), then File › Import map data.' : (/STOP:/.test(log) ? (log.match(/STOP:[^\n]*/) || [''])[0].replace('STOP: ', 'Stopped: ') : 'It failed: Show log says where.')); }); }
app.quickExport = () => quickExport();
let qxLog = '';
function qxPanel(state, title, text) { let p = $('qx'); if (!p) { p = document.createElement('div'); p.id = 'qx'; $('wrap').appendChild(p); }
  p.className = state; p.hidden = false;
  p.innerHTML = `<div class="hd"><b>${esc(title)}</b>${state === 'run' ? '<span class="spin"></span>' : ''}<span class="grow"></span><button class="ln" id="qxL">Show log</button>${state === 'run' ? '' : '<button class="x" id="qxX" aria-label="Close">×</button>'}</div><div class="${state === 'err' ? 'err' : state === 'ok' ? 'ok' : 'mut'}">${esc(text)}</div><pre id="qxP" hidden></pre>`;
  const pre = p.querySelector('#qxP'); pre.textContent = qxLog.slice(-6000);
  p.querySelector('#qxL').onclick = () => { pre.hidden = !pre.hidden; p.querySelector('#qxL').textContent = pre.hidden ? 'Show log' : 'Hide log'; pre.scrollTop = pre.scrollHeight; };
  if (p.querySelector('#qxX')) p.querySelector('#qxX').onclick = () => { p.hidden = true; };
  if (state === 'ok') { clearTimeout(qxPanel.t); qxPanel.t = setTimeout(() => { if (p.className === 'ok') p.hidden = true; }, 20000); } }
async function watchJob(preId, done) { for (;;) { let j; try { j = await getJ('/api/job'); } catch (e) { break; } S.job = j; qxLog = j.log || '';
    const pre = $(preId); if (pre) { pre.textContent = qxLog.slice(-6000); pre.scrollTop = pre.scrollHeight; }
    if (j.state !== 'running') { loadStatus(); done(j.state === 'done', qxLog); break; }
    await new Promise(r => setTimeout(r, 1000)); } }
// ---------- shortcuts (user, 10 Dec 15:40): asked once, when no other window is open; File › Preferences changes them ----------
async function askShortcuts() { let sc; try { sc = await req('/api/v2/shortcuts'); } catch (e) { return; } if (!sc || !sc.supported || sc.asked) return;
  const wait = () => { if (!$('dlgBack').hidden) { setTimeout(wait, 2000); return; } dlgKind = 'shortcuts';
    openDlg(`<h2>Add shortcuts?</h2><div class="mut">Start the map editor without finding this folder. You can change this any time in File › Preferences.</div>
      <label class="chk"><input type="checkbox" id="scS" ${sc.start ? 'checked disabled' : 'checked'}> Start menu${sc.start ? ' <span class="dim">(already there)</span>' : ''}</label>
      <label class="chk"><input type="checkbox" id="scD" ${sc.desktop ? 'checked disabled' : 'checked'}> Desktop${sc.desktop ? ' <span class="dim">(already there)</span>' : ''}</label>
      <div id="scRes"></div><div class="foot"><span class="grow"></span><button class="btn" id="scNo">Not now</button><button class="btn go" id="scGo">Add</button></div>`,
      d => { d.querySelector('#scNo').onclick = async () => { await req('/api/v2/shortcuts', {method: 'PUT', body: '{}'}); closeDlg(); flash('No shortcuts: File › Preferences adds them any time'); };
        d.querySelector('#scGo').onclick = async () => { const r = await req('/api/v2/shortcuts', {method: 'PUT', body: JSON.stringify({start: d.querySelector('#scS').checked, desktop: d.querySelector('#scD').checked})});
          if (r.error) { d.querySelector('#scRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; } closeDlg(); flash(r.done && r.done.length ? 'Shortcuts added' : 'No shortcuts added'); }; }); };
  wait(); }
const mcpBox = (title, text) => `<div style="margin:6px 0"><div style="font-size:12px;display:flex;align-items:center;gap:6px"><span class="grow">${esc(title)}</span><button class="btn sm" data-cp>Copy</button></div><pre style="margin:2px 0;padding:6px;background:#15181b;border:1px solid var(--ln2);border-radius:4px;font-size:11px;white-space:pre-wrap;word-break:break-all;user-select:all">${esc(text)}</pre></div>`;
async function openPrefs() { dlgKind = 'prefs'; const pf = await req('/api/v2/prefs'); let sc = {}; try { sc = await req('/api/v2/shortcuts'); } catch (e) {}
  openDlg(`<h2>Preferences</h2>
    <label style="display:flex;flex-direction:column;gap:4px">Game folder <span class="dim" style="font-weight:400">(Terminator: Dark Fate - Defiance, where it is installed)</span><span style="display:flex;gap:6px"><input class="fld" id="pfG" value="${esc(pf.game_dir || '')}" placeholder="…\\steamapps\\common\\Terminator Dark Fate - Defiance"><button class="btn" id="pfB">Browse…</button></span></label>
    <div class="mut" id="pfW">${pf.game_dir ? `${pf.how === 'found automatically' ? 'Found automatically in your Steam libraries.' : 'Set by you.'} Exports go to a new mod in <b>${esc(pf.mods_dir || pf.game_dir + '\\mods')}</b> unless a project has its own mod folder.` : '<span class="warn">Not found in your Steam libraries: choose the folder.</span>'}</div>
    <label style="display:flex;flex-direction:column;gap:4px">Port <span class="dim" style="font-weight:400">(the editor's address is http://localhost:<i>port</i>; change it only if another program uses ${pf.default_port})</span><input class="fld" id="pfP" type="number" min="1024" max="65535" style="width:110px" value="${pf.port}"></label>
    ${pf.port !== location.port * 1 && location.port ? `<div class="warn">The editor is running on ${esc(location.port)}: it moves to ${pf.port} the next time it starts.</div>` : ''}
    ${sc.supported ? `<div style="display:flex;gap:16px;align-items:center"><span>Shortcuts</span><label class="chk"><input type="checkbox" id="pfSS" ${sc.start ? 'checked' : ''}> Start menu</label><label class="chk"><input type="checkbox" id="pfSD" ${sc.desktop ? 'checked' : ''}> Desktop</label></div>` : ''}
    <details><summary style="cursor:pointer;font-weight:600">AI assistants (MCP)</summary>
      <div class="mut" style="font-size:12px;margin:4px 0">An AI assistant that supports MCP (Model Context Protocol) servers can work on your maps with you through TDFDMapTools: open projects, read the map and its checks, see any part of it as a picture, edit roads and buildings, set up zones, configurations and units, draw the minimaps, and export. Editor work goes through the running editor (starting it if needed), so you see its changes live. Add this server to your assistant:</div>
      ${mcpBox('Any MCP client (a local, stdio server)', `name:     ${pf.mcp.name}\ncommand:  ${pf.mcp.command}\nargs:     ${pf.mcp.args.join(' ')}`)}
      ${mcpBox('Claude Desktop (claude_desktop_config.json, under "mcpServers")', JSON.stringify({[pf.mcp.name]: {command: pf.mcp.command, args: pf.mcp.args}}, null, 2))}
      ${mcpBox('Claude Code (a terminal)', `claude mcp add --scope user ${pf.mcp.name} -- ${[pf.mcp.command].concat(pf.mcp.args).map(q => '"' + q + '"').join(' ')}`)}
      ${mcpBox('ChatGPT desktop app and Codex (Settings › MCP servers › Add, STDIO; or a terminal)', `codex mcp add ${pf.mcp.name} -- ${[pf.mcp.command].concat(pf.mcp.args).map(q => '"' + q + '"').join(' ')}`)}
      ${mcpBox('…or in ~/.codex/config.toml', `[mcp_servers.${pf.mcp.name}]\ncommand = '${pf.mcp.command}'\nargs = [${pf.mcp.args.map(q => "'" + q + "'").join(', ')}]`)}
      <div class="dim" style="font-size:11px">These paths are this copy of the editor's. If you move it (or Steam moves its library), copy them again.</div></details>
    <div id="pfRes"></div><div class="foot">${pf.saved ? '<button class="btn" id="pfA">Find it automatically</button>' : ''}<span class="grow"></span><button class="btn" data-close>Cancel</button><button class="btn go" id="pfGo">Save</button></div>`,
    d => { d.querySelector('#pfB').onclick = async () => { const b = d.querySelector('#pfB'); b.disabled = true; b.textContent = 'Choose in the window…';
        const j = await req('/api/v2/pickfolder?' + new URLSearchParams({start: d.querySelector('#pfG').value, title: 'Choose the game folder'}), {method: 'POST'}); b.disabled = false; b.textContent = 'Browse…';
        if (j.path) d.querySelector('#pfG').value = j.path; else if (j.error) flash(j.error); };
      d.querySelectorAll('[data-cp]').forEach(b => b.onclick = async () => { const t = b.parentElement.querySelector('pre').textContent; try { await navigator.clipboard.writeText(t); b.textContent = 'Copied'; } catch (e) { flash('Select the text and copy it'); } setTimeout(() => b.textContent = 'Copy', 1500); });
      const save = async g => { const port = +d.querySelector('#pfP').value || pf.default_port; const r = await req('/api/v2/prefs', {method: 'PUT', body: JSON.stringify({game_dir: g, port})});
        if (r.error) { d.querySelector('#pfRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; }
        if (sc.supported) { const want = {start: d.querySelector('#pfSS').checked, desktop: d.querySelector('#pfSD').checked};
          if (want.start !== sc.start || want.desktop !== sc.desktop) { const s2 = await req('/api/v2/shortcuts', {method: 'PUT', body: JSON.stringify(want)}); if (s2.error) { d.querySelector('#pfRes').innerHTML = `<div class="err">${esc(s2.error)}</div>`; return; } } }
        closeDlg();
        flash((r.game_dir ? 'Game folder: ' + r.game_dir : 'Game folder not found') + (port !== pf.port ? ` · the editor moves to port ${port} the next time it starts` : '')); };
      d.querySelector('#pfGo').onclick = () => save(d.querySelector('#pfG').value.trim());
      if (d.querySelector('#pfA')) d.querySelector('#pfA').onclick = () => save(''); }); }
// ---------- Game › Lighting: the look of a stock map (its .lighting, read from the user's game files on export) ----------
async function openLighting() { dlgKind = 'lighting'; openDlg(`<h2>Lighting</h2><div class="mut">Reading the stock maps' lighting from your game files…</div><div class="foot"><button class="btn" data-close>Cancel</button></div>`);
  const j = await req('/api/v2/lightings'); if (dlgKind !== 'lighting') return;
  if (j.error) { openDlg(`<h2>Lighting</h2><div class="err">${esc(j.error)}</div><div class="foot"><button class="btn" data-close>Close</button></div>`); return; }
  let pick = j.current.default ? null : j.current.choice, q = '';
  const sw = c => (c || []).map(v => `<i class="lsw" style="background:rgb(${v.map(x => Math.round(x * 255)).join(',')})"></i>`).join('');
  const cur = j.current.choice, label = o => `${esc(o.name)}${o.source && o.source !== 'base' ? ` <span class="mut">(${esc(o.source)})</span>` : ''}`;
  const rows = () => { const by = {}; j.list.filter(o => !q || (o.name + ' ' + o.env).toLowerCase().includes(q)).forEach(o => (by[o.env] = by[o.env] || []).push(o));
    return Object.keys(by).sort().map(env => `<div class="lgrp"><b>${esc(env || '(no sky)')}</b> <span class="mut">${by[env].length} map${by[env].length > 1 ? 's' : ''}</span></div>` + by[env].map(o => `<div class="lrow${pick && pick.name === o.name && pick.source === o.source ? ' on' : ''}" data-n="${esc(o.name)}" data-s="${esc(o.source)}">${sw(o.colours)} ${label(o)}</div>`).join('')).join('') || '<div class="mut">No match.</div>'; };
  openDlg(`<h2>Lighting</h2><div class="mut">A map takes the lighting of a stock map: the sky (its environment, e.g. gray_5 for overcast, golden_hour_1, sunset_cornfield), sun, ambient and fog. Now: ${j.current.default ? 'the biome\'s' : ''} <b>${label(cur)}</b> · ${esc(cur.env || '?')} ${sw(cur.colours)}. The swatches are the three colours each file sets. Weather (rain, snow) is not part of the lighting file.</div>
    <input class="fld" id="lgQ" placeholder="Search maps or skies…" style="margin:6px 0"><div class="llist" id="lgL">${rows()}</div>
    <div class="mut">Used from the next export. To see it, export and open the map in the official editor or the game.</div>
    <div class="foot"><button class="btn" id="lgDef">Use the biome's</button><button class="btn" data-close>Cancel</button><button class="btn go" id="lgGo" ${pick ? '' : 'disabled'}>Use this lighting</button></div>`,
    d => { const L = d.querySelector('#lgL'), go = d.querySelector('#lgGo');
      const wire = () => L.querySelectorAll('.lrow').forEach(r => r.onclick = () => { pick = j.list.find(o => o.name === r.dataset.n && o.source === r.dataset.s); L.querySelectorAll('.lrow').forEach(x => x.classList.toggle('on', x === r)); go.disabled = !pick; });
      wire(); d.querySelector('#lgQ').oninput = e => { q = e.target.value.toLowerCase(); L.innerHTML = rows(); wire(); };
      go.onclick = async () => { const r = await req('/api/v2/lighting', {method: 'PUT', body: JSON.stringify(pick)}); closeDlg(); flash(r.error ? r.error : `Lighting: ${pick.name} (${pick.env}) from the next export`); };
      d.querySelector('#lgDef').onclick = async () => { await req('/api/v2/lighting', {method: 'PUT', body: '{}'}); closeDlg(); flash('Lighting: the biome\'s, from the next export'); }; }); }
// ---------- Game › Minimap: the three pictures Final export draws (gameplay.py), or the user's own picture ----------
async function openMinimap() { dlgKind = 'minimap'; const j = await req('/api/v2/minimap'); if (dlgKind !== 'minimap') return; const t = Date.now();
  const img = (u, cap) => `<figure class="mmf"><img src="${u}&t=${t}" alt="" onerror="this.parentNode.style.display='none'"><figcaption>${cap}</figcaption></figure>`;
  const row = q => `<div class="mmrow">${img('/api/v2/minimap?v=m' + q, 'In the match')}${img('/api/v2/minimap?v=b' + q, 'Skirmish lobby (spawns and points)')}${img('/api/v2/minimap?v=f' + q, 'Light')}</div>`;
  const drawn = j.preview ? row('&preview=1') + `<div class="mut">Drawn ${esc(j.preview)} from the map as it is now${j.variants && j.variants.length ? ` (the Final export of ${esc(j.when || '?')} keeps its own until the next one)` : ''}.</div>`
    : j.variants && j.variants.length ? row('') + `<div class="mut">From the Final export of ${esc(j.when || '?')}.</div>` : '<div class="mut">No minimap yet. Draw now shows it; Final export draws it again (with Domination ticked).</div>';
  const doms = (S.GP && S.GP.configs || []).filter(c => /^domination_/.test(c.mode));
  const drawBar = `<div class="rowb">${doms.length > 1 ? `<select class="fld" id="mmCfg">${doms.map(c => `<option value="${c.id}">${esc(c.name || c.mode)}</option>`).join('')}</select>` : ''}<label class="chk"><input type="checkbox" id="mmEdge" ${j.edge === false ? '' : 'checked'}> Transparent outside the play area</label><button class="btn go" id="mmDraw">Draw now</button></div>
    <div class="mut" style="font-size:12px">${doms.length ? 'Spawns and points from ' + (doms.length > 1 ? 'the configuration chosen here' : esc(doms[0].name || doms[0].mode)) + '.' : 'No Domination configuration yet: drawn without spawn and point markers.'} Buildings, trees and the play area as they are now; terrain, ground paint and roads from the last export (export again to update those). The box is kept for Final export too; the thumbnail (the version with spawns and points) always shows the ground there.</div>`;
  openDlg(`<h2>Minimap</h2><div class="mut">The game shows the play area as a square picture, north up. Final export draws three versions: the one shown in the match, the skirmish lobby's preview (with the spawn slots and capture points; seen in game 13 Dec), and a light one (its use not yet known).</div>${drawn}${drawBar}
    <h3>Your own picture</h3><div class="mut">${j.custom ? 'In use from the next Final export (the spawn and point markers are still drawn on the second version):' : 'Use your own picture of the play area instead of the drawn ground: square, north up, the play area edge to edge (a non-square picture is cropped to its middle).'}</div>
    ${j.custom ? `<div class="mmrow">${img('/api/v2/minimap?custom=1', 'Your picture')}</div>` : ''}
    <div class="rowb"><label class="btn">Choose a picture…<input type="file" id="mmF" accept="image/png,image/jpeg" hidden></label>${j.custom ? '<button class="btn" id="mmDel">Use the drawn minimap again</button>' : ''}</div><div id="mmRes"></div>
    <div class="foot"><button class="btn" data-close>Close</button></div>`,
    d => { d.querySelector('#mmDraw').onclick = async e => { e.target.disabled = true; e.target.textContent = 'Drawing…'; const cs = d.querySelector('#mmCfg');
        const r = await req('/api/v2/minimap_draw?edge=' + (d.querySelector('#mmEdge').checked ? 1 : 0) + (cs ? '&config=' + encodeURIComponent(cs.value) : ''), {method: 'POST'});
        if (r.error) { e.target.disabled = false; e.target.textContent = 'Draw now'; d.querySelector('#mmRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; } flash('Minimap drawn'); openMinimap(); };
      d.querySelector('#mmF').onchange = async e => { const f = e.target.files[0]; if (!f) return; const r = await req('/api/v2/minimap_custom', {method: 'POST', body: f});
        if (r.error) { d.querySelector('#mmRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; } flash('Minimap: your picture, from the next Final export' + (r.note ? ' (' + r.note + ')' : '')); openMinimap(); };
      const del = d.querySelector('#mmDel'); if (del) del.onclick = async () => { await req('/api/v2/minimap_custom', {method: 'DELETE'}); flash('Minimap: drawn again from the next Final export'); openMinimap(); }; }); }
// ---------- Game › Workshop picture (user, 13 Dec 19:42): a picture for the map's Steam Workshop page, the layers the user ticks ----------
async function openWorkshopPic() { dlgKind = 'wspic'; const j = await req('/api/v2/workshop_picture'); if (dlgKind !== 'wspic') return; const t = Date.now(), L = j.layers || {};
  const doms = (S.GP && S.GP.configs || []).filter(c => /^domination_/.test(c.mode));
  const box = (k, lab, hint) => `<label class="chk" title="${esc(hint)}"><input type="checkbox" data-ws="${k}" ${L[k] ? 'checked' : ''}> ${lab} <span class="dim" style="font-size:11px">· ${esc(hint)}</span></label>`;
  openDlg(`<h2>Workshop picture</h2><div class="mut">A picture of the map for its Steam Workshop page, not used by the game. Final export puts it in the mod folder as workshop_preview.jpg: choose it under Preview image in the game's mod publisher.</div>
    ${j.when ? `<div class="mmrow"><figure class="mmf" style="flex:0 0 260px"><img src="/api/v2/minimap?v=w&t=${t}" alt="" style="max-width:260px"><figcaption>Made ${esc(j.when)}</figcaption></figure></div>` : '<div class="mut">Not made yet.</div>'}
    <h3>Layers</h3>${box('tint', 'Colour tint', 'the blue of the in-match minimap; off: the ground\'s own colours')}${box('grid', 'Grid lines', 'the 4 x 4 grid and its stars')}${box('cells', 'Grid shading', 'each grid square in 4 x 4 cells, slightly lighter or darker')}
    ${box('poi', 'Points of interest', doms.length ? 'spawns and capture points' : 'spawns and capture points (no Domination configuration yet)')}${box('cull', 'Cut out of bounds', 'outside the play area: the dark dotted design; off: the ground to the edges')}
    ${box('name', 'Map name', 'across the top, in spaced capitals')}<input class="fld" id="wsTitle" value="${esc(j.title || '')}" placeholder="the map's name">
    ${doms.length > 1 ? `<label class="f">Points from<select class="fld" id="wsCfg">${doms.map(c => `<option value="${c.id}">${esc(c.name || c.mode)}</option>`).join('')}</select></label>` : ''}
    <div class="mut" style="font-size:12px">Buildings, trees and the play area as they are now; terrain, ground paint and roads from the last export.</div><div id="wsRes"></div>
    <div class="foot"><button class="btn go" id="wsGo">Make the picture</button><button class="btn" data-close>Close</button></div>`,
    d => { d.querySelector('#wsGo').onclick = async e => { e.target.disabled = true; e.target.textContent = 'Drawing…'; const o = {}; d.querySelectorAll('[data-ws]').forEach(b => o[b.dataset.ws] = b.checked); o.title = d.querySelector('#wsTitle').value;
      const cs = d.querySelector('#wsCfg'); const r = await req('/api/v2/workshop_picture' + (cs ? '?config=' + encodeURIComponent(cs.value) : ''), {method: 'POST', body: JSON.stringify(o)});
      if (r.error) { e.target.disabled = false; e.target.textContent = 'Make the picture'; d.querySelector('#wsRes').innerHTML = `<div class="err">${esc(r.error)}</div>`; return; } flash('Workshop picture made'); openWorkshopPic(); }; }); }
async function openFinal() { dlgKind = 'final'; const st = await loadStatus(), P = await loadProject(); if (!st) { flash('Could not read the project'); return; }
  const fd = await req('/api/v2/final'), pf = st.mod_spawns ? {} : await req('/api/v2/prefs'); const prev = P.modes || [], baked = ['baked', 'carried'].includes(st.bake);
  const upCfgs = st.modes.filter(m => m.family === 'uprising' && m.ready), secs = upCfgs.length ? await req('/api/v2/uprising_sectors') : {}, upr = upCfgs.length ? ((S.GP && S.GP.uprising) || {}) : null;
  const bakeMsg = {stale: 'The bake is out of date: the terrain or the play area changed after it.', placeholder: 'The map is not baked yet.', none: 'The map has not been exported and baked yet.'}[st.bake || 'none'] || 'The map is not baked.';
  openDlg(`<h2>Final export</h2>
    <div class="mut">Makes the map ready to play: the game modes, and its name and description in the game. It goes into the same mod folder; the bake you imported stays. A record is kept in File › Export history.</div>
    ${baked ? `<div class="ok">Baked${st.bake === 'carried' ? ' (carried over from the project this was copied from)' : ''}.</div>` : `<div style="background:#2a2020;border:1px solid #5a3030;border-radius:4px;padding:8px;color:#f4b0a4">${bakeMsg} A final export needs a current bake: Quick export, bake it in the official editor (Update path map, then save), then File › Import map data › Path and physics. <button class="ln" id="fxQ" style="color:#7db7ff">Quick export now ›</button></div>`}
    ${fd.stock_table ? '' : '<div class="warn">The game\'s text table was not found: the names will show as [Resource not found].</div>'}
    ${(fd.mod_warnings || []).map(w => `<div class="warn">With the mod <b>${esc(w.mod)}</b> enabled, ${w.n} object${w.n === 1 ? '' : 's'} this map uses will be missing: its object table leaves out ${w.missing.map(esc).join(', ')}${w.n > w.missing.length ? '…' : ''}.</div>`).join('')}
    ${(fd.unit_mods || []).length > 1 ? `<div class="warn">Units come from ${fd.unit_mods.length} mods (${fd.unit_mods.map(esc).join(', ')}): players need all of them enabled.</div>` : (fd.unit_mods || []).length ? `<div class="mut">Units from the mod ${esc(fd.unit_mods[0])}: players need it enabled.</div>` : ''}
    <div style="font-weight:600">Configurations</div><div class="mut" style="font-size:12px">Each one ticked becomes its own map in the game, on this terrain (each a copy of the map files, mostly the .land).</div>
    ${st.modes.length ? st.modes.map(m => { const f = (fd.configs || []).find(q => q.id === m.key) || {}; return `<div style="border:1px solid var(--ln);border-radius:4px;padding:7px 9px;display:flex;flex-direction:column;gap:6px">
      <label class="chk" style="${m.ready ? '' : 'color:var(--mut)'}"><input type="checkbox" data-m="${m.key}" ${m.ready ? (prev.includes(m.key) || st.modes.filter(q => q.ready).length === 1 ? 'checked' : '') : 'disabled'}> <b>${esc(m.name)}</b> <span class="mut">· ${esc(m.mode_name || '')}${m.stem ? ' · ' + esc(m.stem) : ''}</span> ${m.ready ? '<span class="ok">ready</span>' : `<span class="${m.later ? 'dim' : 'warn'}">${esc(m.needs)}</span>`}</label>
      ${m.ready && m.family === 'skirmish' ? `<label style="display:flex;flex-direction:column;gap:3px">Name in the skirmish list<input class="fld" data-tt="${m.key}" value="${esc(f.title || '')}" maxlength="60"></label><label style="display:flex;flex-direction:column;gap:3px">Description <span class="dim" style="font-weight:400">(shown when the map is picked)</span><textarea class="fld" data-dd="${m.key}" rows="3" style="resize:vertical">${esc(f.description || '')}</textarea></label>` : ''}</div>`; }).join('') : '<div class="warn">No configurations yet: add one in Gameplay › Configurations.</div>'}
    ${upr ? `<div style="font-weight:600">Uprising campaign</div><div class="mut" style="font-size:12px">Puts the ticked Uprising configurations into a sector's battles. Each turn the game picks one attack and one defence battle from these, as for the stock sectors. Written to the mod's global_map.swt; the game's own files are not touched.</div>
      <label style="display:flex;flex-direction:column;gap:3px">Sector<select class="fld" id="fxSec"><option value="">not into the campaign</option>${Object.entries(secs).map(([n, s]) => `<option value="${n}" ${String(upr.sector) === n ? 'selected' : ''}>${n} · ${esc(s.name)}${s.rotation ? '' : ' (one fixed battle)'}</option>`).join('')}</select></label>
      <div class="two"><div><div class="mut" style="font-size:12px">Player attacks: one of</div>${upCfgs.map(m => `<label class="chk"><input type="checkbox" data-ua="${m.key}" ${(upr.attack || [m.key]).includes(m.key) ? 'checked' : ''}> ${esc(m.name)}</label>`).join('')}</div>
      <div><div class="mut" style="font-size:12px">Player defends: one of</div>${upCfgs.map(m => `<label class="chk"><input type="checkbox" data-ud="${m.key}" ${(upr.defense || [m.key]).includes(m.key) ? 'checked' : ''}> ${esc(m.name)}</label>`).join('')}</div></div>
      <label class="chk"><input type="checkbox" id="fxKeep" ${upr.keep_stock ? 'checked' : ''}> Keep the sector's stock battles in the rotation too</label>` : ''}
    <div style="font-weight:600">What to make</div>
    <label class="chk"><input type="radio" name="fxOut" value="game" ${P.final_output !== 'bare' ? 'checked' : ''}> <b>Game ready</b> <span class="mut">· a working mod: the map, its name and description in the game, its minimaps${upr ? ', the Uprising sector' : ''}</span></label>
    <label class="chk" style="margin-left:22px" id="fxMmL"><input type="checkbox" id="fxMm" ${P.tdfmm ? 'checked' : ''}> TDF Mod Manager support <span class="mut">· its text table merges, so this map's name doesn't break other maps' names (the map's scripts are not merged)</span></label>
    <label class="chk"><input type="radio" name="fxOut" value="bare" ${P.final_output === 'bare' ? 'checked' : ''}> <b>Bare</b> <span class="mut">· the map files only, for your own campaign or scripts: no mod, names or sector</span></label>
    <div id="fxBareF" style="margin-left:22px;display:flex;gap:6px"><input class="fld" id="fxBare" style="flex:1" placeholder="folder for the map files" value="${esc(P.bare_dir || '')}"><button class="btn sm" id="fxBareP">Choose…</button></div>
    <details${st.mod_spawns ? '' : ' open'}><summary class="mut" style="cursor:pointer">Mod folder <span class="dim">(also the working copy a Bare export is made from: the bake lives there)</span></summary>${modField('fxM', st.mod_spawns || pf.mods_dir)}</details>
    <div id="fxRes"></div><div class="foot"><button class="btn" data-close>Close</button><button class="btn go" id="fxGo">Final export</button></div>`,
    d => { const go = d.querySelector('#fxGo'); let modOk = !!(st.mod_spawns || pf.mods_dir);
      const ticked = () => [...d.querySelectorAll('[data-m]:checked')].map(c => c.dataset.m), ttl = k => { const i = d.querySelector(`[data-tt="${k}"]`); return i ? i.value.trim() : null; };
      const outK = () => (d.querySelector('[name="fxOut"]:checked') || {}).value || 'game', bareV = () => d.querySelector('#fxBare').value.trim();
      const upd = () => { const tk = ticked(), bare = outK() === 'bare'; d.querySelector('#fxMmL').style.opacity = bare ? 0.4 : 1; d.querySelector('#fxMm').disabled = bare; d.querySelector('#fxBareF').style.display = bare ? 'flex' : 'none';
        go.textContent = bare ? 'Export map files' : 'Final export'; go.disabled = !baked || !modOk || !tk.length || (!bare && tk.some(k => ttl(k) === '')) || (bare && !bareV()); };
      d.querySelectorAll('[name="fxOut"]').forEach(r => r.onchange = upd); d.querySelector('#fxBare').oninput = upd;
      d.querySelector('#fxBareP').onclick = async () => { const r = await req('/api/v2/pickfolder?title=' + encodeURIComponent('Folder for the map files') + '&start=' + encodeURIComponent(bareV()), {method: 'POST'}); if (r.path) { d.querySelector('#fxBare').value = r.path; upd(); } else if (r.error) flash(r.error); };
      wireModField(d, 'fxM', ok => { modOk = ok; upd(); }); d.querySelectorAll('[data-m]').forEach(c => c.onchange = upd); d.querySelectorAll('[data-tt]').forEach(i => i.oninput = upd); upd();
      if (d.querySelector('#fxQ')) d.querySelector('#fxQ').onclick = () => { closeDlg(); quickExport(); };
      go.onclick = async () => { const modes = ticked(); go.disabled = true; go.textContent = 'Exporting…'; await saveLayout(true);
        const configs = modes.map(k => { const dd = d.querySelector(`[data-dd="${k}"]`); return {id: k, title: ttl(k), description: dd ? dd.value : null}; });
        const sec = d.querySelector('#fxSec'), uprising = sec && sec.value ? {sector: +sec.value, attack: [...d.querySelectorAll('[data-ua]:checked')].map(c => c.dataset.ua), defense: [...d.querySelectorAll('[data-ud]:checked')].map(c => c.dataset.ud), keep_stock: d.querySelector('#fxKeep').checked} : null;
        const j = await req('/api/v2/export', {method: 'POST', body: JSON.stringify({kind: 'final', output: outK(), bare_dir: bareV(), tdfmm: d.querySelector('#fxMm').checked, modes, configs, uprising: outK() === 'bare' ? null : uprising, mod_spawns: d.querySelector('#fxM').value.trim(), title: (configs.find(q => q.title) || {}).title || fd.title, description: (configs[0] || {}).description || ''})});
        if (j.error) { d.querySelector('#fxRes').innerHTML = `<div class="err">${esc(j.error)}</div>`; go.disabled = false; go.textContent = 'Final export'; return; }
        d.querySelector('#fxRes').innerHTML = `<div class="mut" id="fxState">Exporting…</div><pre id="fxP"></pre>`;
        watchJob('fxP', (ok, log) => { const s_ = d.querySelector('#fxState'); if (!s_) return; go.textContent = 'Final export again'; go.disabled = false;
          if (!ok) { s_.className = 'err'; s_.textContent = /STOP:/.test(log) ? (log.match(/STOP:[^\n]*/) || [''])[0].replace('STOP: ', 'Stopped: ') : 'The export failed: the log above says where.'; return; }
          const nr = log.match(/NOT READY: ([^\n]*)/); s_.className = nr ? 'err' : 'ok';
          s_.textContent = nr ? nr[1] : outK() === 'bare' ? 'Map files written to ' + bareV() + ' (spawns and minimaps).' : 'Ready to play: enable the mod in the game\'s MODS menu and pick the map (one entry per configuration) in a skirmish.'; }); }; }); }
async function openImport() { dlgKind = 'import'; openDlg(`<h2>Import map data</h2><div class="mut">Comparing your last export with the map in the mod folder (roads take a few seconds)…</div><div class="foot"><button class="btn" data-close>Cancel</button></div>`); let pv; try { pv = await getJ('/api/v2/import'); } catch (e) { pv = {error: String(e)}; }
  if (dlgKind !== 'import') return;                  // cancelled while comparing
  if (pv.error) { openDlg(`<h2>Import map data</h2><div class="err">${esc(pv.error)}</div><div class="foot"><button class="btn" data-close>Close</button></div>`); return; }
  openDlg(`<h2>Import map data</h2><div class="mut">Brings back what you changed in the official editor, from ${esc(pv.mod_spawns)}.</div>
    <div style="font-weight:600">What to bring back</div>
    ${pv.parts.map(p => `<label class="chk" style="${p.changed ? '' : 'color:var(--mut)'}"><input type="checkbox" data-p="${p.key}" ${p.changed && p.default !== false ? 'checked' : ''} ${p.changed ? '' : 'disabled'}> ${esc(p.name)}${p.experimental ? ' <span class="xp">Experimental</span>' : ''} <span class="${p.changed ? 'warn' : 'dim'}">${esc(p.text || '')}</span>${p.preview && p.changed ? ' <button class="ln" data-show="' + p.key + '" style="color:#7db7ff">Show on map</button>' : ''}</label>`).join('')}
    ${pv.parts.some(p => p.key === 'roads' && p.changed) ? '<div class="mut">Roads: only roads clearly different from your last export are changed (a change at least 15 m long and more than 2 m outside the old road). Everything else keeps the editor\'s roads. Untick it to keep the editor\'s roads as they are; Export paints them again.</div>' : ''}
    ${(pv.later || []).map(n => `<label class="chk" style="color:var(--dim)"><input type="checkbox" disabled> ${esc(n)} <span class="dim">later (milestone 3)</span></label>`).join('')}
    <div style="background:#241f14;border:1px solid #6b5420;border-radius:4px;padding:8px;color:#f0c060">The ticked parts replace the project's versions. A copy of the layout from before is kept in layout_history.</div>
    <div id="imRes"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="imGo">Import</button></div>`,
    d => { d.querySelectorAll('[data-show]').forEach(b => b.onclick = e => { e.preventDefault(); const p = pv.parts.find(q => q.key === b.dataset.show); closeDlg(); showRoadPreview(p.preview); });
      const go = d.querySelector('#imGo'); const upd = () => { const n = d.querySelectorAll('[data-p]:checked').length; go.disabled = !n; go.textContent = n ? `Import ${n} part${n > 1 ? 's' : ''}` : 'Import'; }; d.querySelectorAll('[data-p]').forEach(c => c.onchange = upd); upd();
      go.onclick = async () => { go.disabled = true; const parts = [...d.querySelectorAll('[data-p]:checked')].map(c => c.dataset.p);
        if (parts.includes('roads') || parts.includes('buildings') || parts.includes('fences')) await saveLayout(true);
        if (parts.includes('roads')) d.querySelector('#imRes').innerHTML = '<div class="mut">Changing the roads…</div>';
        const j = await req('/api/v2/import', {method: 'POST', body: JSON.stringify({parts})});
        d.querySelector('#imRes').innerHTML = j.ok ? `<div class="ok">${j.done.map(esc).join('<br>')}</div>` : `<div class="err">${esc(j.error || 'failed')}</div>`; go.textContent = 'Done';
        if (parts.includes('heights')) reloadHill(); loadStatus(); }; }); }
function showRoadPreview(pv) {      // the roads Import would change, drawn over the map (view.js drawRoadPreview)
  S.roadPreview = pv; let b = $('rpBar');
  if (!b) { b = document.createElement('div'); b.id = 'rpBar'; $('wrap').appendChild(b); }
  b.innerHTML = `<span><b>Import preview, roads:</b> <span style="color:#6fdc8c">green</span> new or moved, <span style="color:#ff6b6b">red</span> removed or moved away</span><button class="btn" id="rpBack">Back to Import</button><button class="btn" id="rpHide">Hide</button>`;
  b.hidden = false; $('rpBack').onclick = () => { hideRoadPreview(); openImport(); }; $('rpHide').onclick = hideRoadPreview;
  const all = [...pv.added, ...pv.removed, ...pv.moved.flatMap(m => [m.old, m.new])].flat();
  if (all.length) { const xs = all.map(p => p[0]), ys = all.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), cv = $('cv') || document.querySelector('#wrap canvas');
    S.cam.x = (x0 + x1) / 2; S.cam.y = (y0 + y1) / 2; if (cv) S.cam.z = Math.min(4, Math.max(0.15, 0.8 * Math.min(cv.clientWidth / Math.max(60, x1 - x0), cv.clientHeight / Math.max(60, y1 - y0)))); }
  app.render(); }
function hideRoadPreview() { S.roadPreview = null; const b = $('rpBar'); if (b) b.hidden = true; app.render(); }
// ---------- File › Rescale map: a new map at another terrain size with this one placed in it (project_ops.rescale_project) ----------
async function openRescale() { dlgKind = 'rescale'; const I = await req('/api/v2/rescale'); if (I.error) { flash(I.error); return; }
  const S0 = I.size; let S1 = I.sizes.find(z => z > S0) || I.sizes[0], off = [0, 0], drag = null, pick = null;
  openDlg(`<h2>Rescale map</h2><div class="mut">Makes a <b>new map</b> (a new project with its own game file) at another terrain size, with this map placed in it. This project stays as it is.</div>
    <div style="display:flex;gap:12px;align-items:flex-start"><canvas id="rsC" width="360" height="360" style="width:300px;height:300px;background:#111;border:1px solid #333;cursor:move;flex:none"></canvas>
    <div style="display:flex;flex-direction:column;gap:8px;min-width:0;flex:1">
      <label class="f">New size<select class="fld" id="rsS">${I.sizes.map(z => `<option value="${z}"${z === S1 ? ' selected' : ''}>${z.toLocaleString()} m${z > S0 ? ' (bigger)' : ' (smaller)'}</option>`).join('')}</select></label>
      <div class="mut" id="rsW"></div>
      <div class="rsgrid">${['nw', 'n', 'ne', 'w', 'c', 'e', 'sw', 's', 'se'].map(a => `<button class="btn sm" data-a="${a}" title="${a === 'c' ? 'centre' : a}">${{nw: '↖', n: '↑', ne: '↗', w: '←', c: '•', e: '→', sw: '↙', s: '↓', se: '↘'}[a]}</button>`).join('')}</div>
      <label class="f" id="rsFl">New ground<select class="fld" id="rsF"><option value="extend">Continue the edges, smoothing out</option><option value="flat">Level out to the edges' typical height</option><option value="level">Level out to a height you pick on the map</option></select></label>
      <div id="rsLv" style="display:none"><label class="f">Height of the new ground (m)<input class="fld" id="rsZ" type="number" step="0.5"></label><div class="mut" id="rsZh">Click a point on the map to take its height.</div></div>
      <label class="f">Name of the new map<input class="fld" id="rsT" value="${esc(I.title + ' ' + S1)}"></label></div></div>
    <div class="mut" id="rsInfo"></div><div class="mut">Everything moves with the map: roads, buildings, fences, foliage, water, cliffs, spawn slots, capture points, play area, notes and the satellite images. What falls outside a smaller map is cut off. The new map needs its own bake in the official editor.</div>
    <div id="rsRes"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="rsGo">Make the new map</button></div>`,
    d => { const cv = d.querySelector('#rsC'), g = cv.getContext('2d'), hl = new Image(); hl.src = '/hillshade.png?t=' + Date.now(); hl.onload = () => draw();
      const lim = () => [Math.min(0, S1 - S0), Math.max(0, S1 - S0)], clamp = v => Math.max(lim()[0], Math.min(lim()[1], Math.round(v)));
      const big = () => Math.max(S0, S1), k = () => 340 / big();
      // drawing: y north up; the larger square fills the canvas
      const draw = () => { const K = k(); g.clearRect(0, 0, 360, 360);
        const nx = S1 >= S0 ? 10 : 10 + (-off[0]) * K, ny = S1 >= S0 ? 10 : 10 + (S0 - S1 + off[1]) * K;     // new square (shrink: inside the old map)
        const ox = S1 >= S0 ? 10 + off[0] * K : 10, oy = S1 >= S0 ? 10 + (S1 - S0 - off[1]) * K : 10;          // old map
        g.fillStyle = '#2b3035'; if (S1 >= S0) g.fillRect(nx, ny, S1 * K, S1 * K);
        g.globalAlpha = S1 >= S0 ? 1 : 0.45; if (hl.complete && hl.naturalWidth) g.drawImage(hl, ox, oy, S0 * K, S0 * K); else { g.fillStyle = '#556'; g.fillRect(ox, oy, S0 * K, S0 * K); } g.globalAlpha = 1;
        if (S1 < S0 && hl.naturalWidth) { g.save(); g.beginPath(); g.rect(nx, ny, S1 * K, S1 * K); g.clip(); g.drawImage(hl, ox, oy, S0 * K, S0 * K); g.restore(); }
        g.strokeStyle = '#e0a040'; g.lineWidth = 2; g.setLineDash([]); g.strokeRect(ox, oy, S0 * K, S0 * K);
        g.strokeStyle = '#4fc3f7'; g.setLineDash([6, 4]); g.strokeRect(nx, ny, S1 * K, S1 * K); g.setLineDash([]);
        if (pick && S1 > S0 && d.querySelector('#rsF').value === 'level') { const px = ox + pick[0] * K, py = oy + (S0 - pick[1]) * K; g.strokeStyle = '#fff'; g.lineWidth = 2; g.beginPath(); g.arc(px, py, 6, 0, 7); g.moveTo(px - 10, py); g.lineTo(px + 10, py); g.moveTo(px, py - 10); g.lineTo(px, py + 10); g.stroke(); }
        g.font = '11px system-ui'; g.fillStyle = '#4fc3f7'; g.fillText(`new ${S1} m`, nx + 4, ny + 13); g.fillStyle = '#e0a040'; g.fillText(`this map ${S0} m`, ox + 4, oy + S0 * K - 5);
        d.querySelector('#rsW').textContent = S1 > S0 ? (d.querySelector('#rsF').value === 'level' ? 'Drag the map (orange) inside the new square (blue); click a point on it to take its height.' : 'Drag the map (orange) inside the new square (blue), or use the arrows.') : 'Drag the new square (blue) over the part of the map to keep, or use the arrows.';
        d.querySelector('#rsFl').style.display = S1 > S0 ? '' : 'none'; d.querySelector('#rsLv').style.display = S1 > S0 && d.querySelector('#rsF').value === 'level' ? '' : 'none';
        d.querySelector('#rsInfo').textContent = S1 > S0 ? `The map's south-west corner sits ${off[0]} m east and ${off[1]} m north of the new map's.` : `Keeps ${S1} × ${S1} m starting ${-off[0]} m east and ${-off[1]} m north of the map's south-west corner.`; };
      const pos = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * 360 / r.width, (e.clientY - r.top) * 360 / r.height]; };
      cv.onmousedown = e => { drag = {p: pos(e), o: off.slice(), moved: false}; };
      const mv = e => { if (!drag) return; const p = pos(e), K = k(), sg = S1 >= S0 ? 1 : -1; if (!drag.moved && Math.hypot(p[0] - drag.p[0], p[1] - drag.p[1]) < 4) return; drag.moved = true; off = [clamp(drag.o[0] + sg * (p[0] - drag.p[0]) / K), clamp(drag.o[1] - sg * (p[1] - drag.p[1]) / K)]; draw(); };
      window.addEventListener('mousemove', mv);
      window.addEventListener('mouseup', async () => { const dr = drag; drag = null; if (!dr || dr.moved || S1 <= S0 || d.querySelector('#rsF').value !== 'level') return;
        const K = k(), ox = 10 + off[0] * K, oy = 10 + (S1 - S0 - off[1]) * K, x = (dr.p[0] - ox) / K, y = S0 - (dr.p[1] - oy) / K;
        if (x < 0 || y < 0 || x > S0 || y > S0) { d.querySelector('#rsZh').textContent = 'Click inside the map (orange) to take its height.'; return; }
        const z = await req('/api/v2/rescale?' + new URLSearchParams({x: x.toFixed(0), y: y.toFixed(0)})); if (z.error) { d.querySelector('#rsZh').textContent = z.error; return; }
        pick = [z.x, z.y]; d.querySelector('#rsZ').value = z.z; d.querySelector('#rsZh').textContent = `Picked at ${z.x}, ${z.y} m on the map (its heights run ${z.zmin}-${z.zmax} m). Click again to change it, or type a height.`; draw(); });
      d.querySelector('#rsF').onchange = draw;
      d.querySelectorAll('[data-a]').forEach(b => b.onclick = () => { const a = b.dataset.a, [l0, l1] = lim(), mid = Math.round((l0 + l1) / 2);
        off = [/w/.test(a) ? 0 : /e/.test(a) ? (S1 >= S0 ? l1 : l0) : mid, /s/.test(a) ? 0 : /n/.test(a) ? (S1 >= S0 ? l1 : l0) : mid];
        if (a === 'n' || a === 's') off[0] = mid; if (a === 'w' || a === 'e') off[1] = mid; draw(); });
      d.querySelector('#rsS').onchange = e => { const t = d.querySelector('#rsT'); if (t.value === I.title + ' ' + S1) t.value = I.title + ' ' + e.target.value; S1 = +e.target.value; const [l0, l1] = lim(); off = [Math.round((l0 + l1) / 2), Math.round((l0 + l1) / 2)]; draw(); };
      { const [l0, l1] = lim(); off = [Math.round((l0 + l1) / 2), Math.round((l0 + l1) / 2)]; } draw();
      d.querySelector('#rsGo').onclick = async () => { const go = d.querySelector('#rsGo'), res = d.querySelector('#rsRes'); go.disabled = true; await saveLayout(true);
        const j = await req('/api/v2/rescale', {method: 'POST', body: JSON.stringify({size: S1, off, fill: S1 > S0 ? d.querySelector('#rsF').value : 'extend', level: d.querySelector('#rsZ').value === '' ? null : +d.querySelector('#rsZ').value, title: d.querySelector('#rsT').value.trim()})});
        if (j.error) { res.innerHTML = `<div class="err">${esc(j.error)}</div>`; go.disabled = false; return; }
        for (;;) { const jb = await getJ('/api/job'); if (jb.state !== 'running') { if (jb.state !== 'done') { res.innerHTML = `<div class="err">It failed: ${esc((jb.log || '').slice(-400))}</div>`; go.disabled = false; return; } break; }
          res.innerHTML = `<div class="mut">Making the new map… ${esc(((jb.log || '').trim().split('\n').pop() || '').slice(0, 90))}</div>`; await new Promise(r => setTimeout(r, 800)); }
        const jb = await getJ('/api/job'); const last = (jb.log || '').trim().split('\n').pop();
        res.innerHTML = `<div class="ok">${esc(last)}. Opening it…</div>`; await loadProjects(); const r = await req('/api/project?name=' + encodeURIComponent(j.folder), {method: 'POST'});
        if (r.error) { res.innerHTML += `<div class="err">Could not open it: ${esc(r.error)}. Use File › Open project.</div>`; return; } setTimeout(() => location.reload(), 1800); }; }); }
async function openSaveAs() { dlgKind = 'saveas'; const P = await loadProject();
  openDlg(`<h2>Save project as</h2><div class="mut">A copy of this project to try a variant. It gets its own game file name, so both can sit in the mod folder.</div>
    <label style="display:flex;flex-direction:column;gap:4px">Folder name (in your projects folder)<input class="fld" id="saF" value="${esc((S.project || 'map') + '_b')}"></label>
    <label style="display:flex;flex-direction:column;gap:4px">Game file name<input class="fld" id="saN" value="${esc((P && P.game_name || 'map') + '_b')}"></label>
    <div class="mut">Everything is copied: every build, the layout and its history, gameplay, notes, satellite images, and the bake (the terrain is the same, so the copy starts baked).</div>
    <div id="saRes"></div><div class="foot"><button class="btn" data-close>Cancel</button><button class="btn go" id="saGo">Save copy and open it</button></div>`,
    d => d.querySelector('#saGo').onclick = async () => { const go = d.querySelector('#saGo'); go.disabled = true; go.textContent = 'Saving…'; d.querySelector('#saRes').innerHTML = '<div class="mut">Copying the project (the satellite images take a moment)…</div>';
      await saveLayout(true); const j = await req('/api/v2/saveas', {method: 'POST', body: JSON.stringify({folder: d.querySelector('#saF').value, game_name: d.querySelector('#saN').value})});
      if (j.error) { d.querySelector('#saRes').innerHTML = `<div class="err">${esc(j.error)}</div>`; go.disabled = false; go.textContent = 'Save copy and open it'; return; }
      for (;;) { const jb = await getJ('/api/job'); if (jb.state !== 'running') { if (jb.state !== 'done') { d.querySelector('#saRes').innerHTML = `<div class="err">The copy failed: ${esc((jb.log || '').slice(-300))}</div>`; go.textContent = 'Save copy and open it'; go.disabled = false; return; } break; }
        d.querySelector('#saRes').innerHTML = '<div class="mut">Copying every build and file… this can take a minute for a big project.</div>'; await new Promise(r => setTimeout(r, 1000)); }
      d.querySelector('#saRes').innerHTML = `<div class="ok">Saved as ${esc(j.folder)} in your projects folder (game file ${esc(j.game_name)}). Opening it…</div>`; await loadProjects(); const r = await req('/api/project?name=' + encodeURIComponent(j.folder), {method: 'POST'});
      if (r.error) { d.querySelector('#saRes').innerHTML += `<div class="err">Could not open it: ${esc(r.error)}. Use File › Open project.</div>`; return; } location.reload(); }); }
function about() { dlgKind = 'about'; openDlg(`<h2>Map editor</h2><div>Milestone 1 of the Workshop release (📄5.2f): the new layout of the editor with every tool of the old one. New map, Export and Import, gameplay, foliage, water and the other new tools arrive in later milestones.</div><div class="mut">The old editor is still at <a href="/">localhost:8780/</a>. Both edit the same files.</div><div class="foot"><button class="btn" data-close>Close</button></div>`); }

// ---------- side panel ----------
function panel(light) {
  if (light) return selProps(true);
  const el = $('side'), t = S.tool, sel1 = S.sel.length === 1 ? objOf(S.sel[0]) : null, k1 = S.sel.length === 1 ? S.sel[0].k : '';
  let h = '';
  const selBlock = (title) => S.sel.length ? `<h3>${title || 'Selected'}</h3><div id="selProps"></div>` : '';
  if (t === 'select') h = `<h2>Select</h2>` + (S.stampType ? `<div class="placing">${placingText()}</div>` : '') + (S.sel.length ? `<div id="selProps"></div>` : `<div class="hint">Click an object to select it · Shift-click adds · drag empty ground for a box. Drag to move; the red and green arrows move along one axis, the blue ring turns it (R).</div>`) + `<h3>Objects</h3><div class="hint">Pick one, then click the map to place it.</div><div id="pkSlot"></div>`;
  else if (t === 'roads') { const k = S.roadKind;
    h = `<h2>Roads and paths</h2><div class="seg"><button class="btn${k === 'road' ? ' on' : ''}" data-rk="road">Road</button><button class="btn${k === 'path' ? ' on' : ''}" data-rk="path">Path</button></div>
      <div class="hint">New ${k}: click the map to add points; Enter or double-click finishes. Ends snap to other roads and make junctions. To edit a road, select it with Select (V).</div>
      <label class="f">Class for new ${k}s<select class="fld" id="newCls">${RCD.classes.filter(c => c.kind === k).map(c => `<option value="${c.cls}" ${newCls[k] === c.cls ? 'selected' : ''}>${esc(clsText(c.cls))}</option>`).join('')}</select></label>
      <label class="chk"><input type="checkbox" id="newSmooth" ${S.drawSmooth ? 'checked' : ''}> Curved (T); untick for straight lines</label>` + toolButtons('roads') +
      `<h3>Whole map</h3><div class="rowb"><button class="btn" data-tool-run="standardize" title="Every road and path gets its class's width and surface; roads drawn here get a class from their shape">Match classes and widths</button><button class="btn" data-tool-run="streetscape" title="Sidewalks behind a verge, driveways and front walks on streets that serve houses, kerbs on those streets. Re-running replaces them.">Add sidewalks and driveways</button></div>${jobLine('standardize')}${jobLine('streetscape')}` + selBlock(); }
  else if (t === 'bridges') h = `<h2>Bridges</h2><div class="hint">New bridge: click where it starts, then where it ends; it uses ${esc((D.bridge || {}).type || 'the map\'s deck piece')}. Select a bridge to change its deck or height; drag its end points to move it.</div>` + selBlock('Selected bridge');
  else if (t === 'lots') h = `<h2>Lots and districts</h2><div class="seg"><button class="btn${S.lotMode === 'draw' ? ' on' : ''}" data-lm="draw">Draw a lot</button><button class="btn${S.lotMode === 'fill' ? ' on' : ''}" data-lm="fill">Fill between roads</button></div>
      <div class="hint">${S.lotMode === 'draw' ? 'Click the corners; Enter or double-click closes the lot. Corners snap to roads and other lots.' : 'Click inside an area closed off by roads and lots: it becomes a lot that stops 1.5 m from the road edges. Shift-click also counts walkways as edges.'}</div>
      <div class="hint">Districts arrive with Generate buildings.</div>` + selBlock('Selected lot');
  else if (t === 'pen' || t === 'text' || t === 'box') h = `<h2>${TOOLNAME[t]}</h2><div class="hint">${{pen: 'Drag to draw.', text: 'Click the map, type the note, Enter pins it.', box: 'Drag to draw a box around something.'}[t]} Pick the colour above. Alt-click erases a drawing or note. N shows or hides the notes.</div>
      <div class="list" id="notesList">${(() => { const own = S.MK.notes.map((n, i) => [n, i]).filter(([n]) => !isCheckNote(n)); return own.length ? own.map(([n, i]) => noteRow(n, i)).join('') : '<div class="it mut">No notes yet.</div>'; })()}</div>
      <button class="btn" id="bNotes">${S.showNotes ? 'Notes shown' : 'Notes hidden'} (N)</button>${checkBlock()}`;
  else if (t === 'zshow') { const MD = GMODES(), sh = S.zShow;
    h = `<h2>Show zones for</h2><div class="hint">Shows the zones of these game modes on the map while you work in Build (read only: zones are edited in Gameplay).</div>
      ${Object.entries(MD).map(([k, m]) => { const n = (S.GP ? S.GP.configs : []).filter(c => c.mode === k).length; return `<label class="chk"><input type="checkbox" data-zs="${k}" ${sh.has(k) ? 'checked' : ''}> ${esc(m.name)} <span class="dim">${n ? '· ' + n + ' configuration' + (n > 1 ? 's' : '') : '· none on this map'}</span></label>`; }).join('')}
      <label class="chk"><input type="checkbox" data-zs="_free" ${sh.has('_free') ? 'checked' : ''}> Zones no configuration uses <span class="dim">(e.g. a stock map's own script zones)</span></label>`; }
  else if (t === 'layers') { const Lb = [['hill', 'terrain shading'], ['sat', 'satellite images'], ['guide', 'real-world outlines'], ['mark', 'notes and drawings'], ['door', 'doors'], ['fol', 'trees and bushes'], ['prop', 'props (lights, benches, wrecks…)']];
    h = `<h2>Layers</h2>${Lb.map(([k, n]) => `<label class="chk"><input type="checkbox" data-ly="${k}" ${S.layers[k] ? 'checked' : ''}> ${n}</label>`).join('')}
      <h3>Key</h3><div class="key">
      <i style="background:#00000050;border:1px solid #0a0a0a"></i><span>building (orange edge: placed by hand)</span>
      <i style="background:#6e6a62;height:5px"></i><span>road (colour = surface)</span>
      <i style="background:#a39a8c;height:3px"></i><span>path</span>
      <i style="background:#c06060aa;border:1px solid #e8b0a8"></i><span>bridge</span>
      <i style="background:#9aa5b166;border:1px solid #c5ced6"></i><span>lot</span>
      <i style="background:#2f5b34;border-radius:50%;width:12px;height:12px"></i><span>tree</span>
      <i style="background:#8a8f4a;border-radius:50%;width:10px;height:10px"></i><span>bush</span>
      <i style="background:#c08a4a;width:8px;height:8px"></i><span>prop</span>
      <i style="background:#00e676;border-radius:50%;width:8px;height:8px"></i><span>door</span>
      <i style="background:#5ab0ff55;border:2px solid #5ab0ff"></i><span>spawn slot, side 1 (slots 1 and 4)</span>
      <i style="background:#ff7a5a55;border:2px solid #ff7a5a"></i><span>spawn slot, side 2 (slots 2 and 3)</span>
      <i style="border:2px dashed #fff"></i><span>capture point (letter)</span>
      <i style="border:2px dashed #e0a040"></i><span>play area</span></div>`; }
  else if (t === 'sat') h = `<h2>Satellite images</h2><div id="satList"></div><div class="hint">Align: drag to move, a corner turns and scales, an edge stretches; arrow keys nudge. Square removes stretch and skew.</div>
      <div class="rowb"><button class="btn" id="bAddSat">Add image…</button></div><div class="hint">Or Ctrl+V a screenshot.</div>`;
  else if (t === 'configs' || t === 'zones') h = gpPanel(t);
  else if (t === 'units') h = unitPanel();
  else if (t === 'area' || t === 'camera') h = rectPanel(t);
  else if (t === 'generate') h = `<h2>Generate buildings</h2><div class="hint">Fills the real building outlines (OpenStreetMap) with stock buildings from the map's kits, clear of the roads and each other. Run it after the roads are right. Buildings placed or moved by hand are kept; generated ones are replaced on every run.</div>
      <label class="f">Variation (seed)<input class="fld" id="tSeed" type="number" value="1"></label><button class="btn go" data-tool-run="buildings">Generate buildings</button>${jobLine('buildings')}
      <div class="hint">It needs the outlines a map gets from New map › A real place. Maps from a heightmap or an existing map have none: place their buildings from the object list in Select.</div>` + selBlock();
  else if (t === 'foliage') h = folPanel();
  else if (t === 'water') h = watPanel();
  else if (t === 'cliffs') h = clPanel();
  else if (t === 'fences') h = fnPanel();
  else if (LATER.has(t)) { const [what, now] = LATER_TEXT[t] || ['', ''];
    h = `<h2>${TOOLNAME[t]}</h2><div class="later"><b>Not built yet.</b> ${esc(what)}${now ? `<div style="margin-top:6px">${esc(now)}</div>` : ''}</div><div class="hint">Meanwhile the map works as Select.</div>` + selBlock(); }
  el.innerHTML = h; wirePanel(); selProps(); if (t === 'area' || t === 'camera') wireRect(); if (t === 'foliage') wireFol(); if (t === 'water') wireWat(); if (t === 'cliffs') wireCl(); if (t === 'fences') wireFn(); }
app.panel = panel;
function noteRow(n, i) { return `<div class="it" data-n="${i}"><i style="background:${n.color || '#ffeb3b'}"></i><div class="tx">${esc(n.text)}${n.detail ? `<div class="mut">${esc(n.detail)}</div>` : ''}</div><button class="btn sm" data-del="${i}" title="Remove (done)">✓</button></div>`; }
function checkBlock() { const C = S.MK.notes.map((n, i) => [n, i]).filter(([n]) => isCheckNote(n)); if (!C.length) return '<h3>Check</h3><div class="hint">Edit › Check the map lists steep roads, uneven ground, overlaps and short road ends here.</div><button class="btn" data-tool-run="check">Check the map</button>';
  const bad = C.filter(([n]) => n.sev === 'bad'), warn = C.filter(([n]) => n.sev !== 'bad');
  return `<h3>Check findings</h3><div><span class="err">${bad.length} problems</span> · <span class="warn">${warn.length} warnings</span></div>
    <div class="seg">${[['bad', 'Problems'], ['all', 'All'], ['none', 'None']].map(([v, l]) => `<button class="btn sm${S.showCheck === v ? ' on' : ''}" data-sc="${v}">${l}</button>`).join('')}</div>
    <details${bad.length < 60 ? ' open' : ''}><summary class="mut" style="cursor:pointer">List (problems first, first 200)</summary><div class="list">${bad.concat(warn).slice(0, 200).map(([n, i]) => noteRow(n, i)).join('')}</div></details>
    <div class="rowb"><button class="btn sm" data-tool-run="check">Check again</button></div>`; }
function clPanel() { const C = listOf('cl'), it = S.sel.length === 1 && S.sel[0].k === 'cl' ? S.sel[0] : null, o = it && objOf(it), md = S.clMode || 'select';
  const styles = cur => [['rock', 'Rock (cliff pieces)'], ['wall', 'Retaining wall (up to 9 m)'], ['none', 'Bare ground']].map(([v, l]) => `<option value="${v}"${cur === v ? ' selected' : ''}>${l}</option>`).join('');
  const sel = o ? `<h3>Selected cliff</h3><label class="f">Step height m<input class="fld" id="clH" type="number" min="0.5" step="0.5" value="${o.height_m}"></label>
      <label class="f">Faced with<select class="fld" id="clS">${styles(o.style || 'rock')}</select></label>
      <div class="rowb"><button class="btn sm" id="clSide">Swap the high side</button><button class="btn sm" id="clDel">Delete</button></div>
      <label class="chk"><input type="checkbox" id="clF"${o.flip ? ' checked' : ''}> Turn the pieces round (if their rock face points into the hill in the game)</label>` : '';
  return `<h2>Cliffs & walls</h2><div class="hint">Draw a line along a slope: the ground on the high side (the ticks) rises to the step height above the ground at the foot, as a vertical step faced with rock or a wall, and eases back to the natural ground behind it. No unit crosses the face. How to start: draw along the foot of a hill, then set the height.</div>
    <div class="seg">${[['select', 'Select'], ['draw', 'Draw cliff']].map(([v, l]) => `<button class="btn sm${md === v ? ' on' : ''}" data-cm="${v}">${l}</button>`).join('')}</div>
    ${md === 'draw' ? `<div class="two"><label class="f">New step m<input class="fld" id="clNH" type="number" min="0.5" step="0.5" value="${S.clH || 6}"></label><label class="f">Faced with<select class="fld" id="clNS">${styles(S.clStyle || 'rock')}</select></label></div><div class="mut">Click along the line; double-click to finish. The high side is on the left of the direction you draw (swap it after).</div>` : ''}
    ${sel}<h3>Cliffs and walls</h3><div class="list">${C.map(c => `<div class="it${isSel('cl', c.id) ? ' on' : ''}" data-csel="${c.id}"><i style="background:${c.style === 'wall' ? '#b0a090' : '#a0785a'};border-radius:0;height:4px"></i><div class="tx">${c.style === 'wall' ? 'Wall' : c.style === 'none' ? 'Step' : 'Cliff'} <span class="mut">· ${c.height_m} m</span></div></div>`).join('') || '<div class="it mut">None drawn yet.</div>'}</div>
    <div class="mut">Export shapes the ground and places the pieces. Pieces and their exact look are still to check in the game.</div>`; }
function wireCl() { const el = $('side'), it = S.sel[0], o = it && it.k === 'cl' ? objOf(it) : null, g = id => el.querySelector('#' + id), ch = f => { snap_(); f(); markDirty(); panel(); render(); };
  el.querySelectorAll('[data-cm]').forEach(b => b.onclick = () => { S.clMode = b.dataset.cm; S.draw = null; panel(); render(); });
  el.querySelectorAll('[data-csel]').forEach(d => d.onclick = () => { S.clMode = 'select'; setSel([{k: 'cl', id: d.dataset.csel}]); });
  if (g('clNH')) g('clNH').onchange = e => { S.clH = Math.max(0.5, +e.target.value || 6); };
  if (g('clNS')) g('clNS').onchange = e => { S.clStyle = e.target.value; };
  if (o) { g('clH').onchange = e => ch(() => { o.height_m = Math.max(0.5, +e.target.value || o.height_m); }); g('clS').onchange = e => ch(() => { o.style = e.target.value; });
    g('clSide').onclick = () => ch(() => { o.side = o.side === 'right' ? 'left' : 'right'; }); g('clF').onchange = e => ch(() => { o.flip = e.target.checked; }); g('clDel').onclick = () => deleteSel(); } }
// ---------- Build › Fences: lines drawn as the game's own $fence chains (📄5.2f, 📄2b) ----------
fetch('/api/v2/fence_types').then(r => r.ok ? r.json() : []).then(j => { FENCES = (j || []).filter(f => f.length_m >= 0.5); FENCE = Object.fromEntries((j || []).map(f => [f.name, f])); if (S.tool === 'fences') panel(); render(); }).catch(() => {});
const fnStops = f => !f ? '' : f.kerb ? 'kerb, stops nobody' : (f.stops || []).length ? 'stops ' + f.stops.join(', ') + (f.breakable ? '; breaks' : '') : 'stops nobody';
const fnLabel = f => `${(T[f.type] && T[f.type].name) || f.name} · ${f.length_m.toFixed(2)} m · ${fnStops(f)}`;
function fnGroup(f) { if (f.kerb) return 'Kerbs'; const c = T[f.type] && T[f.type].role; return c || 'Other'; }
function fnChooser(id, cur) { const q = (S.fnQ || '').toLowerCase(), by = {};
  for (const f of FENCES) { if (q && !(f.name + ' ' + ((T[f.type] || {}).name || '')).toLowerCase().includes(q) && f.name !== cur) continue; (by[fnGroup(f)] = by[fnGroup(f)] || []).push(f); }
  const order = g => g === 'Fences' ? -3 : g === 'Walls' ? -2 : g === 'Kerbs' ? -1 : (CAT_ORDER ? (CAT_ORDER.indexOf(g) + 1 || 98) : 50);   // fences, walls and kerbs first
  return `<select class="fld" id="${id}" size="8">${Object.keys(by).sort((a, b) => order(a) - order(b) || a.localeCompare(b)).map(g => `<optgroup label="${esc(g)}">${by[g].sort((a, b) => b.uses - a.uses).map(f => `<option value="${esc(f.name)}"${f.name === cur ? ' selected' : ''}>${esc(fnLabel(f))}</option>`).join('')}</optgroup>`).join('')}</select>`; }
const fnPic = k => { const f = FENCE[k]; return f ? `<div class="fnpic"><img src="${THUMB(f.type)}" alt=""><div><b>${esc((T[f.type] && T[f.type].name) || f.name)}</b><div class="mut">${esc(f.name)} · pieces of ${f.length_m.toFixed(2)} m · ${esc(fnStops(f))} · used ${f.uses}× in ${f.maps} stock maps</div></div></div>` : ''; };
const plen = pts => pts.reduce((a, p, i) => i ? a + Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) : 0, 0);
function fnPanel() { const F = listOf('fn'), it = S.sel.length === 1 && S.sel[0].k === 'fn' ? S.sel[0] : null, o = it && objOf(it), md = S.fnMode || 'select';
  if (!FENCES.length) return `<h2>Fences</h2><div class="hint">The fence list (tools/data/catalogue/fence_types.json) is missing: run tools/editor2/make_data.py.</div>`;
  const search = `<input class="fld" id="fnQ" placeholder="Search fences, walls, kerbs…" value="${esc(S.fnQ || '')}">`;
  let sel = '';
  if (o) { const f = FENCE[o.kind], L_ = plen(o.pts); sel = `<h3>Selected fence</h3><div class="mut">${L_.toFixed(0)} m${f ? ` · about ${Math.max(1, Math.round(L_ / f.length_m))} pieces` : ''}${o.exact ? ' · from the original map: its pieces stay where they were until you move a point' : ''}</div>
      ${search}${fnChooser('fnK', o.kind)}${fnPic(o.kind)}<div class="rowb"><button class="btn sm" id="fnSame">Select all of this kind</button><button class="btn sm" id="fnDel">Delete</button></div>`; }
  const by = {}; F.forEach(f => (by[f.kind] = by[f.kind] || []).push(f));
  const list = Object.entries(by).sort((a, b) => b[1].length - a[1].length).map(([k, a]) => { const f = FENCE[k]; return `<div class="it" data-fkind="${esc(k)}"><i style="background:${!f ? '#888' : f.kerb ? '#9e9e9e' : !(f.stops || []).length ? '#cfd8dc' : f.stops.includes('tanks') ? '#ef5350' : f.stops.includes('wheeled') ? '#ffb74d' : '#fff176'};border-radius:0;height:3px"></i><div class="tx">${esc((f && T[f.type] && T[f.type].name) || k)} <span class="mut">· ${a.length} line${a.length > 1 ? 's' : ''}, ${a.reduce((s, x) => s + plen(x.pts), 0).toFixed(0)} m</span></div></div>`; }).join('');
  return `<h2>Fences</h2><div class="hint">Draw a line: the fence's pieces follow it end to end, as the game's own fences (they are editable in the official editor too). The colour says what it stops: <span style="color:#fff176">infantry</span>, <span style="color:#ffb74d">infantry and wheeled</span>, <span style="color:#ef5350">everyone</span>, <span style="color:#cfd8dc">nobody</span>; kerbs are dotted.</div>
    <div class="seg">${[['select', 'Select'], ['draw', 'Draw fence']].map(([v, l]) => `<button class="btn sm${md === v ? ' on' : ''}" data-fm="${v}">${l}</button>`).join('')}</div>
    ${md === 'draw' ? `<h3>New fence</h3>${search}${fnChooser('fnNK', S.fnKind || 'gardian_wire_1_2')}${fnPic(S.fnKind || 'gardian_wire_1_2')}<div class="mut">Click along the line; double-click to finish. Alt places a point off the grid and off snapping.</div>` : ''}
    ${sel}<h3>Fences on the map</h3><div class="list">${list || '<div class="it mut">None drawn yet.</div>'}</div><div class="mut">Click a kind to select all its lines.</div>`; }
function wireFn() { const el = $('side'), it = S.sel[0], o = it && it.k === 'fn' ? objOf(it) : null, g = id => el.querySelector('#' + id), ch = f => { snap_(); f(); markDirty(); panel(); render(); };
  el.querySelectorAll('[data-fm]').forEach(b => b.onclick = () => { S.fnMode = b.dataset.fm; S.draw = null; panel(); render(); });
  el.querySelectorAll('[data-fkind]').forEach(d => d.onclick = () => { S.fnMode = 'select'; setSel(listOf('fn').filter(f => f.kind === d.dataset.fkind).map(f => ({k: 'fn', id: f.id}))); });
  if (g('fnQ')) { g('fnQ').oninput = e => { S.fnQ = e.target.value; const pos = e.target.selectionStart; panel(); const q = $('side').querySelector('#fnQ'); if (q) { q.focus(); q.setSelectionRange(pos, pos); } }; }
  if (g('fnNK')) g('fnNK').onchange = e => { S.fnKind = e.target.value; panel(); };
  if (o) { g('fnK').onchange = e => ch(() => { for (const s_ of S.sel) { const x = objOf(s_); if (x && s_.k === 'fn') { x.kind = e.target.value; delete x.exact; delete x.pieces; } } });
    g('fnSame').onclick = () => selectSameType(); g('fnDel').onclick = () => deleteSel(); } }
function watPanel() { const Wt = watOf(), it = S.sel.length === 1 && (S.sel[0].k === 'wr' || S.sel[0].k === 'wl') ? S.sel[0] : null, o = it && objOf(it), md = S.watMode || 'select';
  const num = (id, lab, v, ph, step) => `<label class="f">${lab}<input class="fld" id="${id}" type="number" step="${step}" value="${v ?? ''}" placeholder="${ph}"></label>`;
  let sel = '';
  if (o && it.k === 'wr') sel = `<h3>Selected river</h3><div class="two">${num('waW', 'Width m', o.width_m, 30, 1)}${num('waD', 'Depth m', o.depth_m, 2.5, 0.5)}</div>${num('waL', 'Water level m', o.level_m, 'automatic', 0.1)}
      <div class="mut">Automatic level: the lowest ground along the river, less 0.3 m. Export digs the bed across the width and eases the banks back over 8 m.</div><div class="rowb"><button class="btn sm" id="waDel">Delete river</button></div>`;
  else if (o && it.k === 'wl') sel = `<h3>Selected lake · ${(polyArea(o.pts) / 1e4).toFixed(1)} ha</h3><div class="two">${num('waL', 'Water level m', o.level_m, 'automatic', 0.1)}${num('waD', 'Depth m', o.depth_m, 3, 0.5)}</div>
      <div class="mut">Automatic level: the lowest point of the shore, less 0.3 m. Export digs the lake, deepening over 15 m from the shore. The game's water is a rectangle: ground inside the lake's box but outside its outline is raised just above the water.</div><div class="rowb"><button class="btn sm" id="waDel">Delete lake</button></div>`;
  const list = Wt.rivers.map(r => `<div class="it${isSel('wr', r.id) ? ' on' : ''}" data-wsel="wr:${r.id}"><i style="background:#2f6fb0;border-radius:0;height:4px"></i><div class="tx">River <span class="mut">· ${r.width_m || 30} m wide</span></div></div>`).join('')
    + Wt.lakes.map(k => `<div class="it${isSel('wl', k.id) ? ' on' : ''}" data-wsel="wl:${k.id}"><i style="background:#2f6fb0"></i><div class="tx">Lake <span class="mut">· ${(polyArea(k.pts) / 1e4).toFixed(1)} ha</span></div></div>`).join('');
  return `<h2>Water</h2><div class="hint">Draw rivers and lakes. Export shapes the ground for them and places the game's water: a river follows its line at one level, a lake is a flat sheet. Units cannot wade: the bake decides where they can cross.</div>
    <div class="seg">${[['select', 'Select'], ['river', 'Draw river'], ['lake', 'Draw lake']].map(([v, l]) => `<button class="btn sm${md === v ? ' on' : ''}" data-wm="${v}">${l}</button>`).join('')}</div>
    ${md === 'river' ? `${num('waNW', 'New rivers are (m wide)', S.watWidth || 30, 30, 1)}<div class="mut">Click along the river; double-click to finish. Keep its ends inside the map.</div>` : ''}
    ${md === 'lake' ? '<div class="mut">Click around the shore; double-click to finish.</div>' : ''}
    ${sel}<h3>Rivers and lakes</h3><div class="list">${list || '<div class="it mut">None drawn yet.</div>'}</div>
    <div class="mut">After changing water, export and bake again: the path map follows the new ground.</div>`; }
function wireWat() { const el = $('side'), it = S.sel[0], o = it && (it.k === 'wr' || it.k === 'wl') ? objOf(it) : null, g = id => el.querySelector('#' + id), ch = f => { snap_(); f(); markDirty(); panel(); render(); };
  el.querySelectorAll('[data-wm]').forEach(b => b.onclick = () => { S.watMode = b.dataset.wm; S.draw = null; panel(); render(); });
  el.querySelectorAll('[data-wsel]').forEach(d => d.onclick = () => { const [k, id] = d.dataset.wsel.split(':'); S.watMode = 'select'; setSel([{k, id}]); });
  if (g('waNW')) g('waNW').onchange = e => { S.watWidth = Math.max(4, +e.target.value || 30); };
  if (o) { for (const [id, key, min] of [['waW', 'width_m', 4], ['waD', 'depth_m', 0.5], ['waL', 'level_m', null]]) if (g(id)) g(id).onchange = e => ch(() => { const v = e.target.value.trim(); if (v === '') delete o[key]; else o[key] = min === null ? +v : Math.max(min, +v); });
    if (g('waDel')) g('waDel').onclick = () => deleteSel(); } }
function folPanel() { const F = folOf(), D_ = F.default || {preset: 'auto'}, it = S.sel.length === 1 && (S.sel[0].k === 'f' || S.sel[0].k === 'fl') ? S.sel[0] : null, o = it && objOf(it), md = S.folMode || 'select';
  const presetOpts = (cur, auto) => (auto ? `<option value="auto"${cur === 'auto' ? ' selected' : ''}>Automatic (satellite tree crowns and fill)</option>` : '') + Object.entries(FOL_PRESETS).filter(([k]) => !auto || k !== 'clear').map(([k, p]) => `<option value="${k}"${cur === k ? ' selected' : ''}>${p.label}</option>`).join('');
  const num = (id, lab, v, ph, step) => `<label class="f">${lab}<input class="fld" id="${id}" type="number" min="0" step="${step}" value="${v ?? ''}" placeholder="${ph}"></label>`;
  const ha = P => (polyArea(P) / 1e4).toFixed(1) + ' ha';
  let sel = '';
  if (o && it.k === 'f') { const pr = FOL_PRESETS[o.preset] || FOL_PRESETS.woodland;
    sel = `<h3>Selected area · ${ha(o.pts)}</h3><label class="f">Kind<select class="fld" id="foP">${presetOpts(o.preset)}</select></label>
      ${o.preset === 'clear' ? '<div class="mut">No trees, bushes or grass here, whatever is around it.</div>' : `<div class="two">${num('foT', 'Trees per km²', o.trees, pr.trees, 100)}${num('foB', 'Bushes per km²', o.bushes, pr.bushes, 100)}</div>${num('foG', 'Grass per m²', o.grass, pr.grass, 0.1)}
      <div class="mut">Empty fields use the kind's values.</div>`}
      <div class="rowb"><button class="btn sm" id="foDel">Delete area</button></div>`; }
  else if (o && it.k === 'fl') sel = `<h3>Selected line · ${Math.round(o.pts.reduce((s, p, i, a) => i ? s + Math.hypot(p[0] - a[i - 1][0], p[1] - a[i - 1][1]) : 0, 0))} m</h3>
      <label class="f">Kind<select class="fld" id="foS"><option value="trees"${o.style !== 'hedge' ? ' selected' : ''}>Tree row</option><option value="hedge"${o.style === 'hedge' ? ' selected' : ''}>Hedge</option></select></label>
      ${num('foSp', 'Spacing m', o.spacing_m, o.style === 'hedge' ? 2 : 8, 0.5)}<div class="rowb"><button class="btn sm" id="foDel">Delete line</button></div>`;
  const list = F.areas.map(a => `<div class="it${isSel('f', a.id) ? ' on' : ''}" data-fsel="f:${a.id}"><i style="background:${(FOL_PRESETS[a.preset] || FOL_PRESETS.woodland).col}"></i><div class="tx">${(FOL_PRESETS[a.preset] || FOL_PRESETS.woodland).label} <span class="mut">· ${ha(a.pts)}</span></div></div>`).join('')
    + F.lines.map(l => `<div class="it${isSel('fl', l.id) ? ' on' : ''}" data-fsel="fl:${l.id}"><i style="background:#7cb342;border-radius:0;height:3px"></i><div class="tx">${l.style === 'hedge' ? 'Hedge' : 'Tree row'}</div></div>`).join('');
  return `<h2>Foliage</h2><div class="hint">Draw areas of forest, woodland, scrub, garden or meadow, tree rows and hedges, and clear areas where nothing should grow. Smaller areas win where they overlap; clear areas always win. Everything else follows the whole map setting. Then Generate. Grass is made on export.</div>
    <div class="seg">${[['select', 'Select'], ['area', 'Draw area'], ['line', 'Draw line']].map(([v, l]) => `<button class="btn sm${md === v ? ' on' : ''}" data-fm="${v}">${l}</button>`).join('')}</div>
    ${md === 'area' ? `<label class="f">New areas are<select class="fld" id="foNP">${presetOpts(S.folPreset || 'woodland')}</select></label><div class="mut">Click the corners; double-click to finish.</div>` : ''}
    ${md === 'line' ? `<label class="f">New lines are<select class="fld" id="foNS"><option value="trees"${S.folStyle !== 'hedge' ? ' selected' : ''}>Tree rows</option><option value="hedge"${S.folStyle === 'hedge' ? ' selected' : ''}>Hedges</option></select></label><div class="mut">Click along the line; double-click to finish.</div>` : ''}
    ${sel}
    <h3>Areas and lines</h3><div class="list">${list || '<div class="it mut">None drawn yet.</div>'}
      <div class="it" style="border-top:1px solid #333"><i style="background:#888"></i><div class="tx"><b>Whole map</b> <span class="mut">· everything outside the areas</span></div></div></div>
    <label class="f">Whole map<select class="fld" id="foD">${presetOpts(D_.preset || 'auto', true)}</select></label>
    ${(D_.preset || 'auto') === 'auto' ? `<label class="chk"><input type="checkbox" id="foGT"${D_.grass_tiles ? ' checked' : ''}> Grass on the grass ground, as on stock maps</label>` : ''}
    <h3>Generate</h3><label class="f">Variation (seed)<input class="fld" id="tSeed" type="number" value="7"></label><button class="btn go" data-tool-run="decorate">Generate trees, bushes and props</button>${jobLine('decorate')}
    <div class="mut">Street props (lights, poles, bins, wrecks) come with it. Items you moved by hand are kept; the rest are replaced on every run.</div>`; }
function wireFol() { const el = $('side'), F = folOf(), it = S.sel[0], o = it && (it.k === 'f' || it.k === 'fl') ? objOf(it) : null, ch = f => { snap_(); f(); markDirty(); panel(); render(); };
  el.querySelectorAll('[data-fm]').forEach(b => b.onclick = () => { S.folMode = b.dataset.fm; S.draw = null; panel(); render(); });
  el.querySelectorAll('[data-fsel]').forEach(d => d.onclick = () => { const [k, id] = d.dataset.fsel.split(':'); S.folMode = 'select'; setSel([{k, id}]); });
  const g = id => el.querySelector('#' + id);
  if (g('foNP')) g('foNP').onchange = e => { S.folPreset = e.target.value; };
  if (g('foNS')) g('foNS').onchange = e => { S.folStyle = e.target.value; };
  if (g('foD')) g('foD').onchange = e => ch(() => { F.default = Object.assign({}, F.default, {preset: e.target.value}); });
  if (g('foGT')) g('foGT').onchange = e => ch(() => { F.default = Object.assign({preset: 'auto'}, F.default, {grass_tiles: e.target.checked}); });
  if (o) { if (g('foP')) g('foP').onchange = e => ch(() => { o.preset = e.target.value; });
    for (const [id, key] of [['foT', 'trees'], ['foB', 'bushes'], ['foG', 'grass'], ['foSp', 'spacing_m']]) if (g(id)) g(id).onchange = e => ch(() => { const v = e.target.value.trim(); if (v === '') delete o[key]; else o[key] = Math.max(0, +v); });
    if (g('foS')) g('foS').onchange = e => ch(() => { o.style = e.target.value; });
    if (g('foDel')) g('foDel').onclick = () => deleteSel(); } }
function rectPanel(t) { const k = t === 'camera' ? 'camera' : 'play', r = getRect(k), iss = rectIssues();
  const f = (id, lab, v) => `<label class="f">${lab}<input class="fld" data-rc="${id}" type="number" step="1" value="${Math.round(v)}"></label>`;
  return `<h2>${t === 'camera' ? 'Camera limits' : 'Play area'}</h2>
    <div class="hint">${t === 'camera' ? 'Where the camera can go: players see only inside this box (blue), and spawn slots and capture points belong inside it. Stock maps keep it about 50 m inside the play area.' : 'Where units can go (orange): ground outside it is closed to everyone, and the minimap shows this area. The camera limits (blue) sit inside it.'} Drag an edge or corner to resize, inside to move${S.gridOn ? ' (snaps to the grid; Alt: free)' : ''}.</div>
    <div class="two">${f(0, 'West edge m', r[0])}${f(2, 'East edge m', r[2])}</div><div class="two">${f(1, 'South edge m', r[1])}${f(3, 'North edge m', r[3])}</div>
    <div class="mut">${Math.round(r[2] - r[0])} × ${Math.round(r[3] - r[1])} m on a ${D.map.size} m map${k === 'play' ? '' : ` · ${Math.round(Math.min(r[0] - playRect()[0], r[1] - playRect()[1], playRect()[2] - r[2], playRect()[3] - r[3]))} m inside the play area at the narrowest`}</div>
    <div class="rowb">${k === 'camera' ? `<button class="btn" id="rcReset">50 m inside the play area</button>` : `<button class="btn" id="rcFit">${D.map.size - 128 > BAKE_MAX ? `Largest safe area (${BAKE_MAX.toLocaleString()} m, centred)` : 'Whole map, 64 m border'}</button>`}</div>
    ${iss.length ? `<h3>Check</h3>${iss.map(x => `<div class="warn">${esc(x)}</div>`).join('')}` : '<div class="ok">No problems.</div>'}
    <div class="hint">Export writes both into the map's limits file and closes the ground outside the play area. The path map depends on the play area: after changing it, bake again. The official editor bakes the play area: keep each side at 1,670 m or less (larger bakes are unreliable).</div>`; }
function wireRect() { const k = S.tool === 'camera' ? 'camera' : 'play', el = $('side');
  el.querySelectorAll('[data-rc]').forEach(i => i.onchange = () => { const r = getRect(k).slice(); r[+i.dataset.rc] = +i.value; snap_(); setRect(k, r); markDirty(); panel(); render(); });
  const rs = $('rcReset'); if (rs) rs.onclick = () => { const p = playRect(); snap_(); setRect('camera', [p[0] + CAM_INSET, p[1] + CAM_INSET, p[2] - CAM_INSET, p[3] - CAM_INSET]); markDirty(); panel(); render(); };
  const ft = $('rcFit'); if (ft) ft.onclick = () => { const N = D.map.size; snap_(); const w = Math.min(N - 128, BAKE_MAX), a = (N - w) / 2; setRect('play', [a, a, a + w, a + w]); markDirty(); panel(); render(); }; }
function gpPanel(t) { const G = S.GP; if (!G || !S.GD) return `<h2>${TOOLNAME[t]}</h2><div class="hint">Loading…</div>`;
  return t === 'configs' ? cfgPanel() : zonePanel(); }
const zName = id => { if (!id) return ''; if (String(id).startsWith('b:')) { const b = S.L && S.L.buildings.find(o => o.id === id.slice(2)); return b ? ((T[b.type] || {}).name || b.type) : 'a removed building'; } const z = zById(id); return z ? (z.name || z.id) : 'a removed zone'; };
function cfgPanel() { const G = S.GP, MD = GMODES(), c = cfgById(S.cfgSel), st = ((S.status && S.status.modes) || []);
  const fam = {skirmish: 'Skirmish', uprising: 'Uprising', custom: 'Custom'};
  let h = `<h2>Configurations</h2><div class="hint">A configuration is one game mode on this map: fill its slots with zones from the Zone stamp. Each exports as its own map in the game, on this terrain.</div>`;
  if (S.slotPick) h += `<div class="placing">Filling <b>${esc(S.slotPick.label)}</b>: click ${S.slotPick.building ? 'a building' : 'one of the lit-up zones'} on the map. Esc cancels. <a href="#" id="spCancel" style="color:inherit">Stop</a></div>`;
  for (const f of ['skirmish', 'uprising', 'custom']) { const cs = G.configs.filter(q => (MD[q.mode] || {}).family === f); if (!cs.length) continue;
    h += `<h3>${fam[f]}</h3><div class="list">${cs.map(q => { const m = st.find(x => x.key === q.id); return `<div class="it" data-cfg="${q.id}"><div class="tx"><b>${esc(q.name || MD[q.mode].name)}</b> <span class="mut">· ${esc(MD[q.mode].name)}</span><br><span class="${m && m.ready ? 'ok' : m && m.later && !m.needs.includes(':') ? 'dim' : 'warn'}" style="font-size:12px">${m ? (m.ready ? 'complete' : esc(m.needs)) : '…'}</span></div>${q.id === S.cfgSel ? '<span class="ok">open</span>' : ''}</div>`; }).join('')}</div>`; }
  h += `<div class="two"><select class="fld" id="cfNewM">${Object.entries(MD).map(([k, m]) => `<option value="${k}">${esc(m.name)}${m.export ? '' : ' (export: next step)'}</option>`).join('')}</select><button class="btn" id="cfNew">+ New configuration</button></div>`;
  if (!c) return h + (G.configs.length ? '' : '<div class="hint">No configurations yet. Pick a mode and press + New configuration.</div>');
  const M = MD[c.mode] || {};
  h += `<h3>${esc(c.name || M.name)}</h3><label class="f">Name<input class="fld" id="cfName" value="${esc(c.name || '')}"></label><div class="mut" style="font-size:12px">${esc(M.name)}${c.stem ? ' · exports as ' + esc(c.stem) : ''}</div>`;
  if (c.mode === 'custom') return h + customBlock(c);
  const row = (s, i, v) => { const lab = slotLabel(s, i), act = S.slotPick && S.slotPick.cfg === c.id && S.slotPick.key === s.key && S.slotPick.i === i;
    return `<div class="it slot${act ? ' on' : ''}" data-sk="${esc(s.key)}" data-si="${i == null ? '' : i}" style="${act ? 'background:#2a3036' : ''}"><div class="tx">${esc(lab)}${!s.list && !s.count && s.does ? `<br><span class="dim" style="font-size:11px">${esc(s.does)}</span>` : ''}</div>
      <span class="${v ? '' : 'warn'}" style="font-size:12px;text-align:right">${v ? esc(zName(v)) : 'empty'}</span>${s.pick ? '' : `<button class="btn sm" data-plus="${esc(s.key)}" data-pi="${i == null ? '' : i}" title="Place a new ${esc((ZT()[s.type] || {}).name || 'zone')} for this slot">+</button>`}${v ? `<button class="btn sm" data-clr="${esc(s.key)}" data-ci="${i == null ? '' : i}" title="Empty this slot">×</button>` : ''}</div>`; };
  const canAuto = s => !s.pick && !NOAUTO.has(s.key), autoB = s => canAuto(s) ? `<button class="btn sm" data-auto="${esc(s.key)}" title="Place zones for the empty ${esc(s.label.toLowerCase())}, worked out from your starts, points and route; move them afterwards">Auto</button>` : '';
  const block = s => { const vs = slotVals(c, s), empty = vs.filter(v => !v).length;
    if (s.auto && empty === vs.length && !(s.list && (c.slots || {})[s.key])) return `<div class="it"><div class="tx">${esc(s.label)}${s.count ? ' · ' + s.count : s.list && s.list.auto ? ' · ' + s.list.auto : ''}<br><span class="dim" style="font-size:11px">${esc(s.does || '')}</span></div><span class="dim" style="font-size:12px">the export places them</span>${autoB(s)}${s.list ? `<button class="btn sm" data-lp="${esc(s.key)}" title="Fill these yourself">Place my own</button>` : ''}</div>`;
    if (s.list || s.count) { const n = vs.filter(Boolean).length, L = s.list || {}, st = L.step || 1, few = st > 1 ? st + ' fewer' : 'One fewer', more = st > 1 ? st + ' more' : 'One more';
      const canM = s.list && vs.length - st >= (L.min || 0), canP = s.list && vs.length + st <= (L.max || 99);
      return `<div class="rowb" style="justify-content:space-between"><span><b>${esc(s.label)}</b> <span class="mut" style="font-size:12px">${n}${s.count ? ' of ' + s.count : vs.length > n ? ' of ' + vs.length : ''}${s.list && s.list.allowed ? ' · ' + s.list.allowed.join(', ') : ''}</span>${L.stock && !L.stock.includes(vs.length) ? ` <span class="warn" style="font-size:11px" title="The stock map has ${L.stock.join(' or ')}. For any other number the export rewrites the script; this has not been tested in the game yet.">experimental</span>` : ''}</span><span>${n < vs.length || (s.count && n < s.count) ? autoB(s) : ''}${s.list ? `<button class="btn sm" data-lm="${esc(s.key)}" title="${few}${L.min ? ' (at least ' + L.min + ')' : ''}" ${canM ? '' : 'disabled'}>−</button><button class="btn sm" data-lp="${esc(s.key)}" title="${more}${L.max ? ' (at most ' + L.max + ')' : ''}" ${canP ? '' : 'disabled'}>+</button>` : ''}</span></div>${s.does ? `<div class="dim" style="font-size:11px">${esc(s.does)}</div>` : ''}<div class="list">${vs.map((v, i) => row(s, i, v)).join('') || '<div class="it mut">none yet: + adds one</div>'}</div>`; }
    return `<div class="list">${row(s, null, vs[0])}</div>${!vs[0] && canAuto(s) ? `<div class="rowb">${autoB(s)}</div>` : ''}`; };
  const need = (M.slots || []); let grp = null;              // slots of one side shown together, under its name (a pair of starts and its helpers)
  h += need.map(s => { const head = s.group && s.group !== grp ? `<div class="slotgrp" style="margin:10px 0 2px;font-weight:600;border-bottom:1px solid #3a4148;padding-bottom:2px">${esc(s.group)}</div>` : !s.group && grp ? '<div style="height:8px"></div>' : ''; grp = s.group || null; return head + block(s); }).join('');
  if (M.autos) h += `<div class="hint">${esc(M.autos)}</div>`;
  if (need.concat(...(M.optional || []).filter(g => optOn(c, g)).map(g => g.slots)).some(s => s.list && s.list.stock && (c.slots || {})[s.key] && !s.list.stock.includes(slotVals(c, s).length)))
    h += `<div class="hint warn">Experimental: a count marked so differs from the stock map, and the export rewrites the game's script for it. This has not been tested in the game yet.</div>`;
  if ((M.optional || []).length) { h += `<h3>Optional</h3><div class="hint">Parts switched off are cut from the script on export.</div>`;
    for (const g of M.optional) { const on = optOn(c, g); h += `<label class="chk"><input type="checkbox" data-opt="${g.key}" ${on ? 'checked' : ''}> <b>${esc(g.label)}</b> <span class="dim">· ${esc(g.does)}</span></label>` + (on ? g.slots.map(block).join('') : ''); } }
  h += `<div class="rowb"><button class="btn" id="cfDup">Duplicate configuration</button><button class="btn" id="cfDel">Remove</button></div>`;
  if (S.zSel) { const z = zById(S.zSel); if (z) h += `<h3>Selected zone</h3><div><b>${esc(z.name)}</b> <span class="mut">· ${esc((ZT()[z.type] || {}).name || z.type)}</span></div><button class="btn sm" id="zEditGo">Edit in Zone stamp</button>`; }
  return h; }
function zonePanel() { const TT = ZT(), z = zById(S.zSel); let h = `<h2>Zone stamp</h2>`;
  if (S.zStamp) h += `<div class="placing">Placing <b>${esc((TT[S.zStamp] || {}).name)}</b>${S.zFill ? ` for <b>${esc(S.zFill.label)}</b>: it fills that slot` : ''}: click the map. R / Shift+R turns 15°, Esc stops. <a href="#" id="zsStop" style="color:inherit">Stop</a></div>`;
  if (z) { const t = TT[z.type] || {}, B = zBox(z), uses = zUses(z.id);
    h += `<div><b>${esc(t.name || z.type)}</b> <span class="mut">· ${esc(t.group || '')} · ${esc(t.kind || '')}${(t.parts || {}).spots ? ' · ' + t.parts.spots + ' spots' : ''}${(t.parts || {}).decal ? ' · with a ground decal' : ''}</span></div>
      <label class="f">Name<input class="fld" id="zN" value="${esc(z.name || '')}"></label>
      <label class="f">Type<select class="fld" id="zT">${Object.entries(TT).map(([k, v]) => `<option value="${k}" ${k === z.type ? 'selected' : ''}>${esc(v.name)} · ${esc(v.group)}</option>`).join('')}</select></label>
      <div class="three"><label class="f">x<input class="fld" id="zX" type="number" step="1" value="${z.xy[0]}"></label><label class="f">y<input class="fld" id="zY" type="number" step="1" value="${z.xy[1]}"></label><label class="f">turn °<input class="fld" id="zA" type="number" step="5" value="${Math.round(((B.yaw % 360) + 360) % 360)}"></label></div>
      ${B.circle ? `<label class="f">Radius m<input class="fld" id="zR" type="number" step="1" value="${B.r}"></label>` : `<div class="two"><label class="f">Width m<input class="fld" id="zW" type="number" step="1" value="${B.w}"></label><label class="f">Depth m<input class="fld" id="zH" type="number" step="1" value="${B.h}"></label></div>`}
      ${t.auto_yaw ? `<div class="hint">${z.yaw_deg == null ? 'Faces the play area centre (automatic).' : 'Turned by hand.'}</div>${z.yaw_deg != null ? '<button class="btn sm" id="zAuto">Face the play area centre again</button>' : ''}` : ''}
      ${(t.parts || {}).spots ? `<div class="rowb"><button class="btn sm" id="zSpread">Spread the spots again</button></div><div class="hint">The spots move with the zone; drag one to place it on its own.</div>` : ''}
      <div class="hint">Drag to move · the corners resize · the blue knob turns it (5° steps; Shift 45°, Alt free) · Del removes it.</div>
      <h3>Used in</h3>${uses.length ? `<div class="list">${uses.map(u => `<div class="it" data-open="${u.c.id}"><div class="tx">${esc(u.c.name)} › ${esc(slotLabel(u.s, u.s.list || u.s.count ? u.i : null))}</div><span class="ok">open</span></div>`).join('')}</div>` : '<div class="hint">No configuration uses it yet.</div>'}
      ${uses.length > 1 ? `<div class="hint">Changes show in every configuration that uses it.</div><div class="rowb">${[...new Set(uses.map(u => u.c.id))].map(id => `<button class="btn sm" data-copyfor="${id}">Copy for ${esc(cfgById(id).name)} only</button>`).join('')}</div>` : ''}
      <div class="rowb"><button class="btn sm" id="zDup">Duplicate</button><button class="btn sm" id="zDel">Delete</button><button class="btn sm" id="zDesel">Done</button></div>`;
    return h; }
  h += `<div class="hint">Pick one, then click the map to place it.</div><input class="fld" id="zQ" placeholder="Search name or what it does" value="${esc(S.zQ)}">
    <select class="fld" id="zG"><option value="">any group</option>${[...new Set(Object.values(TT).map(v => v.group))].map(g => `<option ${S.zGroup === g ? 'selected' : ''}>${esc(g)}</option>`).join('')}</select>`;
  const q = S.zQ.toLowerCase(), by = {};
  Object.entries(TT).filter(([k, v]) => (!q || (v.name + ' ' + v.does).toLowerCase().includes(q)) && (!S.zGroup || v.group === S.zGroup)).forEach(e => (by[e[1].group] = by[e[1].group] || []).push(e));
  for (const [g, L_] of Object.entries(by)) h += `<h3>${esc(g)}</h3><div class="list">${L_.map(([k, v]) => `<div class="it" data-zt="${k}" style="${S.zStamp === k ? 'background:#2a2416;border-color:#6b5420' : ''}"><div class="tx"><b>${esc(v.name)}</b>${v.parts ? ` <span class="mut" style="font-size:11px">${v.parts.spots ? '+ ' + v.parts.spots + ' spots' : '+ decal'}</span>` : ''}<br><span class="dim" style="font-size:11px">${esc(v.does)} · ${v.shape === 'circle' ? 'r ' + v.size[0] : v.size.join('×')} m</span></div></div>`).join('')}</div>`;
  h += `<div class="hint">${S.GP.zones.length} zones placed. Click one on the map to edit it.</div>`;
  return h; }
// ---------- Auto: zones for the empty places of one slot, worked out from what is filled (user, 28 Nov 10:25) ----------
const NOAUTO = new Set(['start', 'p1', 'p2', 'p3', 'p4', 'points', 'point', 'route', 'checkpoints', 'exit']);
function autoFill(c, s) { const vals = slotVals(c, s); if (s.list && s.list.auto && vals.every(v => !v)) while (vals.length < s.list.auto) vals.push(null);
  const P_ = playRect(), C_ = camRect(), get = k => slotVals(c, (slotsOf(c).find(q => q.key === k) || {key: k})).map(zById);
  const starts = get('start').concat(['p1', 'p2', 'p3', 'p4'].map(k => zById((c.slots || {})[k]))).filter(Boolean), pts = get('points').concat(get('point')).filter(Boolean);
  const mid = pts.length ? [pts.reduce((a, z) => a + z.xy[0], 0) / pts.length, pts.reduce((a, z) => a + z.xy[1], 0) / pts.length] : [(P_[0] + P_[2]) / 2, (P_[1] + P_[3]) / 2];
  const avgR = starts.length ? starts.reduce((a, z) => a + dist(z.xy, mid), 0) / starts.length : Math.min(P_[2] - P_[0], P_[3] - P_[1]) / 3;
  const clampC = p => [Math.round(Math.min(Math.max(p[0], C_[0] + 15), C_[2] - 15)), Math.round(Math.min(Math.max(p[1], C_[1] + 15), C_[3] - 15))];
  const rel = (z, l) => toWorld(zBox(z), l), ring = (i, n, R, c0) => { const a = 2 * Math.PI * i / n + 0.3; return [(c0 || mid)[0] + R * Math.cos(a), (c0 || mid)[1] + R * Math.sin(a)]; };
  const edge = p => { const d = [[p[0] - C_[0], [C_[0] + 15, p[1]]], [C_[2] - p[0], [C_[2] - 15, p[1]]], [p[1] - C_[1], [p[0], C_[1] + 15]], [C_[3] - p[1], [p[0], C_[3] - 15]]]; d.sort((a, b) => a[0] - b[0]); return d[0][1]; };
  const route = get('route').filter(Boolean), bld = (() => { const v = (c.slots || {}).enc_building; const b = v && S.L && S.L.buildings.find(o => 'b:' + o.id === v); return b ? [b.x, b.y] : null; })();
  const posOf = i => { const st = starts[i % Math.max(1, starts.length)], k = s.key;
    switch (k) {
      case 'start_area': return st && {xy: rel(st, [0, 70]), yaw_deg: zBox(st).yaw};
      case 'pullout': return st && {xy: rel(st, [-35, 25]), yaw_deg: zBox(st).yaw};
      case 'escape': return st && {xy: edge(st.xy)};
      case 'ally': return st && {xy: rel(st, [45, 15]), yaw_deg: zBox(st).yaw};
      case 'tech_start': return st && {xy: rel(st, [-50, 15])};
      case 'tech': { const a = starts[Math.floor(i / 3)]; return a && {xy: ring(i % 3, 3, 70, a.xy)}; }
      case 'supply': { const a = starts[Math.floor(i / 4)]; return a && {xy: ring(i % 4, 4, 35, rel(a, [0, 40]))}; }
      case 'gather': return {xy: ring(i, vals.length, avgR * 0.4)};
      case 'heli1': case 'heli2': case 'arty1': case 'arty2': {           // a side's own half: between its starts and the points (helicopters), near its starts (artillery)
        const own = (k.endsWith('1') ? ['p1', 'p4'] : ['p2', 'p3']).map(q => zById((c.slots || {})[q])).filter(Boolean); if (!own.length) return null;
        const cx = own.reduce((a, z) => a + z.xy[0], 0) / own.length, cy = own.reduce((a, z) => a + z.xy[1], 0) / own.length, f = k.startsWith('heli') ? 0.45 : 0.18;
        return {xy: ring(i, vals.length, k.startsWith('heli') ? 70 : 45, [cx + (mid[0] - cx) * f, cy + (mid[1] - cy) * f])}; }
      case 'patrol': return {xy: ring(i, vals.length, avgR * 0.3)};
      case 'civ': return {xy: ring(i, vals.length, avgR * 0.22)};
      case 'civ_entry': return {xy: edge(mid)};
      case 'civ_supply': return {xy: [mid[0] + 30, mid[1]]};
      case 'civ_fuel': return {xy: [mid[0] - 30, mid[1]]};
      case 'mar_entry': return {xy: i ? [C_[2] - 15, mid[1]] : [C_[0] + 15, mid[1]]};
      case 'mar_stop': { const e = get('mar_entry')[Math.floor(i / 4)], f = (i % 4 + 1) / 5; return e && {xy: [e.xy[0] + (mid[0] - e.xy[0]) * f, e.xy[1] + (mid[1] - e.xy[1]) * f]}; }
      case 'enc_check': return bld && {xy: bld};
      case 'ambush': { const r = route[i % Math.max(1, route.length)], nx = route[(i % Math.max(1, route.length)) + 1] || route[0]; if (!r || !nx) return null; const dx = nx.xy[0] - r.xy[0], dy = nx.xy[1] - r.xy[1], L = Math.hypot(dx, dy) || 1, sd = i % 2 ? 35 : -35; return {xy: [r.xy[0] - dy / L * sd + dx * 0.5, r.xy[1] + dx / L * sd + dy * 0.5]}; }
      case 'convoy': { const a = route[0], b = route[1]; if (!a) return null; const dx = b ? b.xy[0] - a.xy[0] : 0, dy = b ? b.xy[1] - a.xy[1] : 1, L = Math.hypot(dx, dy) || 1; return {xy: [a.xy[0] - dx / L * (12 + 10 * i), a.xy[1] - dy / L * (12 + 10 * i)]}; }
      default: return {xy: ring(i, vals.length, avgR * 0.35)}; } };
  let n = 0; const T_ = ZT()[s.type] || {}, base = S.GP.zones.filter(q => q.type === s.type).length;
  vals.forEach((v, i) => { if (v) return; const p = posOf(i); if (!p || !p.xy) return; const z = {id: newId('z', S.GP.zones), type: s.type, name: `${T_.name || 'Zone'} ${base + n + 1}`, xy: clampC(p.xy), yaw_deg: p.yaw_deg != null ? Math.round(p.yaw_deg) : (T_.auto_yaw ? null : 0)};
    S.GP.zones.push(z); setSlot(c, s, i, z.id); n++; });
  return n; }
// ---------- Custom configurations (📄5.2g §6): their own thing, with their own script (the graph editor: Script mode, next build step) ----------
async function loadSI(c) { S.SI = S.SI || {}; S.SI[c.id] = {loading: true}; await fetch('/api/v2/gameplay', {method: 'PUT', body: JSON.stringify(S.GP)}); S.SI[c.id] = await req('/api/v2/script/info?config=' + encodeURIComponent(c.id)); if (S.cfgSel === c.id) panel(); }
function customBlock(c) { S.SI = S.SI || {}; const I = S.SI[c.id];
  if (!I) loadSI(c);
  let h = `<div class="hint">A Custom configuration is its own thing: no mode slots. Every zone of the map exports under its own name, and the configuration's script decides what happens.</div>
    <label class="f">Plays as<select class="fld" id="cfPlays"><option value="uprising" ${!['skirmish', 'campaign'].includes(c.plays_as) ? 'selected' : ''}>Uprising sector battle</option><option value="skirmish" ${c.plays_as === 'skirmish' ? 'selected' : ''}>Skirmish</option>${(() => { const sn = I && I.stock && I.stock.name;
      return `<option value="campaign" ${c.plays_as === 'campaign' ? 'selected' : ''}>Campaign mission</option>`; })()}</select></label>
    <label class="f">Exports as<input class="fld" id="cfStem" value="${esc(c.stem || '')}" title="The map's file name in the game (letters, digits and _)"></label>
    ${c.plays_as === 'campaign' ? (() => { const sn = I && I.stock && I.stock.name, src = I && I.stock && I.stock.source;
      return `<div class="hint">Plays like a campaign battle (it ends with the game's End mission).${sn && c.stem === sn ? ` Under the stock name it replaces the stock mission ${esc(sn)}${src && src !== 'base' ? ', in the mod\'s ' + esc(src) + ' folders' : ''}.` : ` Putting it into a campaign is the mod's own work: a row in spawns.xml and global_map_missions.xml, and a trigger on the campaign map that starts it.`}</div>`; })() : ''}`;
  if (!I || I.loading) return h + '<div class="hint">Reading the script…</div>' + `<div class="rowb"><button class="btn" id="cfDup">Duplicate configuration</button><button class="btn" id="cfDel">Remove</button></div>`;
  if (I.error) return h + `<div class="err">${esc(I.error)}</div>`;
  h += `<h3>Script</h3><div>${I.triggers} trigger${I.triggers === 1 ? '' : 's'} · <span class="${I.errors ? 'warn' : 'ok'}">${I.errors ? I.errors + ' error' + (I.errors === 1 ? '' : 's') : 'no errors'}</span> · ${I.notes} note${I.notes === 1 ? '' : 's'}</div>`;
  if (I.first && I.first.length) h += I.first.map(x => `<div class="warn" style="font-size:12px">${esc(x)}</div>`).join('');
  h += `<button class="btn go" id="cfScript">Edit the script (Script mode)</button>`;
  if (!I.catalogue) h += `<div class="hint">The script catalogue (the game's actions and conditions) is read from your game files once.</div><button class="btn" id="cfCat">Make the script catalogue</button>${jobLine('script catalogue')}`;
  h += `<div class="two"><select class="fld" id="cfStartM"><option value="blank">a blank script</option>${I.has_stock ? '<option value="stock">this map\'s own script</option>' : ''}</select><button class="btn" id="cfStart">Start again from</button></div>`;
  h += `<h3>Zones the script can use</h3><div class="mut" style="font-size:12px">${I.zones.length ? I.zones.map(esc).join(', ') : 'none yet: place zones with the Zone stamp'}</div>`;
  return h + `<div class="rowb"><button class="btn" id="cfDup">Duplicate configuration</button><button class="btn" id="cfDel">Remove</button></div>`; }
function wireGP() { const el = $('side'), c = cfgById(S.cfgSel);
  if (el.querySelector('#cfScript')) el.querySelector('#cfScript').onclick = () => { SC.cfg = c.id; SC.M = null; setMode('script'); };
  el.querySelectorAll('[data-cfg]').forEach(d => d.onclick = () => { S.cfgSel = d.dataset.cfg; S.slotPick = null; panel(); render(); });
  if ($('cfNew')) $('cfNew').onclick = () => { const m = $('cfNewM').value, M = GMODES()[m]; const q = {id: newId('c', S.GP.configs), mode: m, name: M.name + (S.GP.configs.some(x => x.mode === m) ? ' ' + (S.GP.configs.filter(x => x.mode === m).length + 1) : ''), slots: {}, opt: {}};
    if (m === 'custom') Object.assign(q, {plays_as: 'uprising', start_from: 'blank'});
    S.GP.configs.push(q); S.cfgSel = q.id; gpChanged(); };
  if ($('cfPlays')) $('cfPlays').onchange = e => { const q = cfgById(S.cfgSel), I = (S.SI || {})[q.id], sn = I && I.stock && I.stock.name; q.plays_as = e.target.value;
    if (q.plays_as === 'campaign' && sn) { if (q.stem !== sn) q.stem_own = q.stem; q.stem = sn; } else if (q.stem_own) { q.stem = q.stem_own; delete q.stem_own; }   // a campaign mission exports under the stock name
    delete (S.SI || {})[q.id]; gpChanged(); panel(); };
  if ($('cfStem')) $('cfStem').onchange = e => { const q = cfgById(S.cfgSel), v = e.target.value.trim().toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '');
    if (!v) { panel(); return; } if (S.GP.configs.some(x => x !== q && x.stem === v)) { flash('Another configuration exports as ' + v); panel(); return; }
    q.stem = v; delete q.stem_own; gpChanged(); panel(); };
  if ($('cfCat')) $('cfCat').onclick = async () => { const j = await req('/api/v2/script/catalogue/build', {method: 'POST'}); if (j.error) app.flash(j.error); else app.flash('Reading the game\'s actions and conditions…'); };
  if ($('cfStart')) $('cfStart').onclick = async () => { const q = cfgById(S.cfgSel), v = $('cfStartM').value;
    if (!confirm(`Start this configuration's script again from ${v === 'stock' ? "this map's own script" : 'a blank script'}? The current script is kept in editor_saves.`)) return;
    await fetch('/api/v2/gameplay', {method: 'PUT', body: JSON.stringify(S.GP)}); const j = await req('/api/v2/script/reset?config=' + encodeURIComponent(q.id) + '&start_from=' + v, {method: 'POST'}); if (j.error) return app.flash(j.error);
    q.start_from = v; delete S.SI[q.id]; app.flash(`Script started again: ${j.triggers} trigger${j.triggers === 1 ? '' : 's'}`); panel(); };
  if ($('spCancel')) $('spCancel').onclick = e => { e.preventDefault(); S.slotPick = null; panel(); render(); };
  if ($('zsStop')) $('zsStop').onclick = e => { e.preventDefault(); const back = !!S.zFill; S.zStamp = null; S.zFill = null; if (back) setTool('configs'); else { panel(); render(); } };
  if ($('zEditGo')) $('zEditGo').onclick = () => setTool('zones');
  if (c) { const SL = slotsOf(c), sb = k => SL.find(s => s.key === k), ix = v => v === '' ? null : +v;
    if ($('cfName')) $('cfName').onchange = e => { c.name = e.target.value; gpChanged(); };
    el.querySelectorAll('.slot').forEach(d => d.onclick = e => { if (e.target.tagName === 'BUTTON') return; const s = sb(d.dataset.sk), i = ix(d.dataset.si), v = slotVals(c, s)[i == null ? 0 : i];
      if (v && !String(v).startsWith('b:')) { const z = zById(v); if (z) goTo(z.xy[0], z.xy[1], 0.6); }
      S.slotPick = {cfg: c.id, key: s.key, slot: s, i, type: s.type, building: s.pick === 'building', label: slotLabel(s, i)}; panel(); render(); });
    el.querySelectorAll('[data-plus]').forEach(b => b.onclick = () => { const s = sb(b.dataset.plus), i = ix(b.dataset.pi); S.zFill = {cfg: c.id, slot: s, i, label: slotLabel(s, i)}; S.zStamp = s.type; S.zSel = null; S.slotPick = null; setTool('zones'); });
    el.querySelectorAll('[data-clr]').forEach(b => b.onclick = () => { const s = sb(b.dataset.clr), i = ix(b.dataset.ci); if (s.list) { const a = slotVals(c, s); a.splice(i, 1); c.slots[s.key] = a; } else setSlot(c, s, i, null); gpChanged(); });
    el.querySelectorAll('[data-lp]').forEach(b => b.onclick = () => { const s = sb(b.dataset.lp), st = s.list.step || 1, a = slotVals(c, s); if (!(c.slots || {})[s.key] && s.auto) { c.slots = c.slots || {}; c.slots[s.key] = a; gpChanged(); return; } if (a.length + st > (s.list.max || 99)) return; c.slots[s.key] = a.concat(Array(st).fill(null)); gpChanged(); });
    el.querySelectorAll('[data-lm]').forEach(b => b.onclick = () => { const s = sb(b.dataset.lm), st = s.list.step || 1, a = slotVals(c, s); if (a.length - st < (s.list.min || 0)) return; a.splice(a.length - st, st); c.slots[s.key] = a; gpChanged(); });
    el.querySelectorAll('[data-auto]').forEach(b => b.onclick = () => { const n = autoFill(c, sb(b.dataset.auto)); app.flash(n ? `${n} zone${n > 1 ? 's' : ''} placed: move any that are not right` : 'Nothing to place: fill the starts (and points or route) first'); if (n) gpChanged(); });
    el.querySelectorAll('[data-opt]').forEach(x => x.onchange = () => { c.opt = c.opt || {}; c.opt[x.dataset.opt] = x.checked; gpChanged(); });
    if ($('cfDup')) $('cfDup').onclick = () => { const q = JSON.parse(JSON.stringify(c)); q.id = newId('c', S.GP.configs); q.name = (c.name || '') + ' copy'; delete q.stem; S.GP.configs.push(q); S.cfgSel = q.id; gpChanged(); };
    if ($('cfDel')) $('cfDel').onclick = () => { S.GP.configs = S.GP.configs.filter(q => q.id !== c.id); S.cfgSel = S.GP.configs.length ? S.GP.configs[0].id : null; gpChanged(); app.flash('Configuration removed (its zones stay; File › Export history keeps old versions)'); }; }
  el.querySelectorAll('[data-zt]').forEach(d => d.onclick = () => { S.zStamp = S.zStamp === d.dataset.zt ? null : d.dataset.zt; S.zFill = null; S.zYaw = 0; panel(); render(); });
  if ($('zQ')) $('zQ').oninput = e => { S.zQ = e.target.value; const p = e.target.selectionStart; panel(); const n = $('zQ'); n.focus(); n.setSelectionRange(p, p); };
  if ($('zG')) $('zG').onchange = e => { S.zGroup = e.target.value; panel(); };
  const z = zById(S.zSel); if (!z) return;
  const B = () => zBox(z), num = (id, f) => { if ($(id)) $(id).onchange = e => { const v = +e.target.value; if (!isNaN(v)) { f(v); gpChanged(); } }; };
  if ($('zN')) $('zN').onchange = e => { z.name = e.target.value; gpChanged(); };
  if ($('zT')) $('zT').onchange = e => { z.type = e.target.value; delete z.spots; delete z.shape; gpChanged(); };
  num('zX', v => z.xy = [v, z.xy[1]]); num('zY', v => z.xy = [z.xy[0], v]); num('zA', v => z.yaw_deg = ((v % 360) + 360) % 360); num('zR', v => z.r = Math.max(2, v));
  num('zW', v => { z.size = [Math.max(4, v), B().h]; }); num('zH', v => { z.size = [B().w, Math.max(4, v)]; });
  if ($('zAuto')) $('zAuto').onclick = () => { z.yaw_deg = null; gpChanged(); };
  if ($('zSpread')) $('zSpread').onclick = () => { delete z.spots; gpChanged(); };
  el.querySelectorAll('[data-open]').forEach(d => d.onclick = () => { S.cfgSel = d.dataset.open; setTool('configs'); });
  el.querySelectorAll('[data-copyfor]').forEach(b => b.onclick = () => { const cc = cfgById(b.dataset.copyfor), n = JSON.parse(JSON.stringify(z)); n.id = newId('z', S.GP.zones); n.name = z.name + ' (' + cc.name + ')'; n.xy = [z.xy[0] + 10, z.xy[1] - 10]; S.GP.zones.push(n);
    for (const k of Object.keys(cc.slots || {})) { const v = cc.slots[k]; if (Array.isArray(v)) cc.slots[k] = v.map(x => x === z.id ? n.id : x); else if (v === z.id) cc.slots[k] = n.id; } S.zSel = n.id; gpChanged(); app.flash('Copied: the copy is used by ' + cc.name + ' only'); });
  if ($('zDup')) $('zDup').onclick = () => { const n = JSON.parse(JSON.stringify(z)); n.id = newId('z', S.GP.zones); n.name = z.name + ' copy'; n.xy = [z.xy[0] + 15, z.xy[1] - 15]; S.GP.zones.push(n); S.zSel = n.id; gpChanged(); };
  if ($('zDel')) $('zDel').onclick = () => { delZone(z.id); gpChanged(); };
  if ($('zDesel')) $('zDesel').onclick = () => { S.zSel = null; panel(); render(); }; }
function jobLine(name) { const j = S.job; if (!j || j.tool !== name) return ''; return `<div class="${j.state === 'failed' ? 'err' : j.state === 'done' ? 'ok' : 'mut'}" style="font-size:12px">${j.state === 'running' ? 'Running…' : j.state === 'done' ? 'Done.' : 'Failed.'} <a href="#" class="jobMore">log</a></div>`; }
async function runBuildTool(tool) { await saveLayout(true); const seed = $('tSeed') ? $('tSeed').value : 1;
  const j = await req('/api/v2/tool', {method: 'POST', body: JSON.stringify({tool, seed})}); if (j.error) { flash(j.error); return; }
  flash(tool === 'check' ? 'Checking the map… the findings appear as white notes (C1, C2, …) in Notes.' : 'Running… the map updates when it is done.'); watchJob(); }
app.runBuildTool = runBuildTool;
function toolButtons(p) { const ti = S.toolsInfo; if (!ti) return ''; const ts = ti.tools.filter(t => toolPanel(t) === p); if (!ts.length) return ''; const run = S.job && S.job.state === 'running';
  return `<div class="rowb">${ts.map(t => `<button class="btn" data-run="${esc(t.name)}" title="${esc(t.title || '')}" ${run || ti.missing.length ? 'disabled' : ''}>${esc(t.label || t.name)}</button>`).join('')}</div>` +
    (S.job && S.job.tool && ts.some(t => t.name === S.job.tool) ? `<div class="${S.job.state === 'failed' ? 'err' : S.job.state === 'done' ? 'ok' : 'mut'}" style="font-size:12px">${esc(S.job.tool)}: ${esc(S.job.state)} · <a href="#" id="jobMore">log</a></div>` : ''); }
function wirePanel() { const el = $('side');
  el.querySelectorAll('[data-rk]').forEach(b => b.onclick = () => { S.roadKind = b.dataset.rk; S.draw = null; panel(); render(); });
  el.querySelectorAll('[data-lm]').forEach(b => b.onclick = () => { S.lotMode = b.dataset.lm; S.draw = null; panel(); render(); });
  if ($('newCls')) $('newCls').onchange = e => { newCls[S.roadKind] = e.target.value; };
  if ($('newSmooth')) $('newSmooth').onchange = e => { S.drawSmooth = e.target.checked; };
  el.querySelectorAll('[data-run]').forEach(b => b.onclick = () => runTool(b.dataset.run));
  el.querySelectorAll('[data-tool-run]').forEach(b => { b.disabled = !!(S.job && S.job.state === 'running'); b.onclick = () => runBuildTool(b.dataset.toolRun); });
  el.querySelectorAll('.jobMore').forEach(a => a.onclick = e => { e.preventDefault(); openToolsDlg(); });
  if ($('jobMore')) $('jobMore').onclick = e => { e.preventDefault(); openToolsDlg(); };
  el.querySelectorAll('[data-ly]').forEach(c => c.onchange = () => { S.layers[c.dataset.ly] = c.checked; S.sel = S.sel.filter(it => it.k !== 'b' || vis(objOf(it))); render(); });
  if ($('notesList')) { el.querySelectorAll('[data-n]').forEach(d => d.onclick = e => { if (e.target.dataset.del !== undefined) return; const n = S.MK.notes[+d.dataset.n]; S.layers.mark = true; S.showNotes = true; goTo(n.x, n.y); });
    el.querySelectorAll('[data-del]').forEach(b => b.onclick = () => { S.MK.notes.splice(+b.dataset.del, 1); mkChanged(); render(); });
    $('bNotes').onclick = () => { S.showNotes = !S.showNotes; panel(); render(); }; }
  el.querySelectorAll('[data-sc]').forEach(b => b.onclick = () => { S.showCheck = b.dataset.sc; panel(); render(); });
  if ($('satList')) satPanel();
  if (S.mode === 'gameplay') { wireGP(); if (S.tool === 'units') wireUnits(); }
  el.querySelectorAll('[data-zs]').forEach(c => c.onchange = () => { c.checked ? S.zShow.add(c.dataset.zs) : S.zShow.delete(c.dataset.zs); try { localStorage.setItem('zShow', JSON.stringify([...S.zShow])); } catch (e) {} render(); });
  if ($('bAddSat')) $('bAddSat').onclick = () => { const i = document.createElement('input'); i.type = 'file'; i.accept = 'image/*'; i.onchange = () => addSat(i.files[0], i.files[0].name); i.click(); };
  if ($('pkSlot')) { if (!PK) { PK = document.createElement('div'); PK.id = 'pk'; picker(PK); } $('pkSlot').appendChild(PK); if (panel.sim !== S.SIM) { panel.sim = S.SIM; pkList(); } } }
function satPanel() { const el = $('satList'); if (!el) return;
  el.innerHTML = S.SATS.length ? S.SATS.map((s, i) => `<div class="sat${i === S.alignIdx ? ' al' : ''}"><div class="r"><input type="checkbox" data-i="${i}" class="sv" ${s.visible !== false ? 'checked' : ''} aria-label="show"><span class="nm" title="${esc(s.src)}">${esc(s.name || s.src)}</span>
    <button class="btn sm sa${i === S.alignIdx ? ' on' : ''}" data-i="${i}" title="move, turn or scale this image">align</button><button class="btn sm sq" data-i="${i}" title="remove stretch and skew: keeps the centre, turn and mean scale">square</button><button class="btn sm sd" data-i="${i}" title="remove from the map (the file stays)" aria-label="Remove">×</button></div>
    <div class="r"><span class="mut" style="font-size:12px">opacity</span><input type="range" min="0" max="1" step="0.05" value="${s.opacity == null ? 0.75 : s.opacity}" data-i="${i}" class="so"></div></div>`).join('') : '<div class="hint">No images yet.</div>';
  el.querySelectorAll('.sv').forEach(c => c.onchange = () => { S.SATS[+c.dataset.i].visible = c.checked; satChanged(); render(); });
  el.querySelectorAll('.so').forEach(c => c.oninput = () => { S.SATS[+c.dataset.i].opacity = +c.value; satChanged(); render(); });
  el.querySelectorAll('.sa').forEach(c => c.onclick = () => { S.alignIdx = S.alignIdx === +c.dataset.i ? -1 : +c.dataset.i; if (S.alignIdx >= 0) { S.sel = []; } satPanel(); render(); status(); });
  el.querySelectorAll('.sq').forEach(c => c.onclick = () => { satSquare(S.SATS[+c.dataset.i]); satChanged(); render(); });
  el.querySelectorAll('.sd').forEach(c => c.onclick = () => { if (c.dataset.armed) { S.SATS.splice(+c.dataset.i, 1); S.alignIdx = -1; satChanged(); satPanel(); render(); } else { c.dataset.armed = 1; c.textContent = 'remove?'; setTimeout(() => { if (c.isConnected) { delete c.dataset.armed; c.textContent = '×'; } }, 3000); } }); }

// ---------- selection properties ----------
const ZKIND = [['lot', 'Parking lot'], ['pad', 'Pad (flat open ground)'], ['plaza', 'Plaza'], ['water', 'Water']];
const LOTMODE = [['auto', 'chosen automatically'], ['through', 'a road through the lot'], ['driveway', 'a driveway'], ['edge', 'its edge on the lot'], ['none', 'not at all']];
const BRIDGE_MODELS = {bridge_8lvl_1_3: {len: 61.74, width: 18.76, label: 'Whole overpass · bridge_8lvl_1_3 · 62 m'}};
function deckOf(o) { return o.model ? 'model:' + o.model : o.foot || o.piece === 'bridge_8lvl_detail_16' ? 'foot' : 'chain'; }
function selProps(light) { const el = $('selProps'); if (!el) return; if (!S.L || !S.sel.length) { el.innerHTML = ''; return; }
  if (S.sel.length > 1) { if (!light) multiProps(el); return; }
  const it = S.sel[0], o = objOf(it); if (!o) { el.innerHTML = ''; return; }
  if (light) { const set = (id, v) => { const i = $(id); if (i && document.activeElement !== i) i.value = v; }; if (it.k === 'b') { set('pX', o.x.toFixed(2)); set('pY', o.y.toFixed(2)); set('pYaw', o.yaw_deg.toFixed(1)); } return; }
  let h = '';
  if (it.k === 'b') { const t = T[o.type] || {}, dk = decorKind(o);
    h += `<div class="thumb">${o.type ? `<img src="${THUMB(t.thumb || o.type)}" alt="" onerror="this.replaceWith(document.createTextNode('no picture of ${esc(o.type)}'))">` : ''}</div>
      <div><b>${esc(t.name || o.type)}</b> <span class="mut">${esc([t.role, t.floors ? t.floors + ' storeys' : '', t.ent && t.ent.length ? t.ent.length + ' doors' : '', dk ? 'decor: ' + dk : ''].filter(Boolean).join(' · '))}</span></div>
      <label class="f">Type<input class="fld" id="pType" value="${esc(o.type)}" list="typeList"></label>
      <div class="three"><label class="f">x<input class="fld" id="pX" type="number" step="0.5" value="${o.x.toFixed(2)}"></label><label class="f">y<input class="fld" id="pY" type="number" step="0.5" value="${o.y.toFixed(2)}"></label><label class="f">turn °<input class="fld" id="pYaw" type="number" step="15" value="${o.yaw_deg.toFixed(1)}"></label></div>
      <label class="chk"><input type="checkbox" id="pHand" ${o.hand ? 'checked' : ''}> Placed by hand (kept when buildings are regenerated)</label>
      <button class="btn" id="pSim">Find similar</button>`; }
  else if (it.k === 's' && o.kind === 'bridge') { const Lb = dist(o.pts[0], o.pts[o.pts.length - 1]), pt = o.pitch_m || (D.bridge || {}).pitch || 24.7, dk = deckOf(o);
    h += `<label class="f">Name<input class="fld" id="pName" value="${esc(o.name)}"></label>
      <label class="f">Deck<select class="fld" id="pDeck"><option value="chain" ${dk === 'chain' ? 'selected' : ''}>Chain of deck pieces · ${esc((D.bridge || {}).type || 'map default')}</option><option value="foot" ${dk === 'foot' ? 'selected' : ''}>Footbridge chain · bridge_8lvl_detail_16</option>${Object.entries(BRIDGE_MODELS).map(([m, v]) => `<option value="model:${m}" ${dk === 'model:' + m ? 'selected' : ''}>${esc(v.label)}</option>`).join('')}</select></label>
      <div class="two"><label class="f">Deck top m<input class="fld" id="pTop" type="number" step="0.5" placeholder="auto (ground + 6)" value="${o.top_m == null ? '' : o.top_m}"></label><label class="f">Width m<input class="fld" id="pW" type="number" step="0.5" value="${o.width_m}"></label></div>
      ${o.model ? '' : `<label class="f">Piece length m <span class="dim">(chain decks)</span><input class="fld" id="pPitch" type="number" step="0.1" value="${pt}"></label>`}
      <div class="hint">${Lb.toFixed(1)} m long${o.model ? (BRIDGE_MODELS[o.model] && Math.abs(Lb - BRIDGE_MODELS[o.model].len) > 3 ? ` · the model is ${BRIDGE_MODELS[o.model].len} m: the ends will not meet it` : ' · one model') : ` · ${Math.max(1, Math.round(Lb / pt))} pieces`} · drag its two end points to move it${o.top_ends_m ? ` · ends at ${o.top_ends_m.map(v => v.toFixed(1)).join(' and ')} m` : ''}</div>`; }
  else if (it.k === 's') { const c = RCLS[o.cls] || {}, own = !!(o.lanes_set || (c.width && Math.abs(o.width_m - c.width) > 0.01));
    h += `<label class="f">Name<input class="fld" id="pName" value="${esc(o.name)}"></label>
      <div class="two"><label class="f">Kind<select class="fld" id="pKind">${['road', 'path', 'bridge'].map(v => `<option ${o.kind === v ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label class="f">Class<select class="fld" id="pCls">${RCD.classes.filter(c => c.kind === o.kind).map(c => `<option value="${c.cls}" ${o.cls === c.cls ? 'selected' : ''}>${esc(clsText(c.cls))}</option>`).join('')}${RCLS[o.cls] ? '' : `<option selected>${esc(o.cls)}</option>`}</select></label></div>
      ${own ? `<div class="two">${o.kind === 'road' ? `<label class="f">Lanes<input class="fld" id="pLanes" type="number" min="1" max="8" step="1" value="${o.lanes || c.lanes || 2}"></label>` : ''}<label class="f">Width m<input class="fld" id="pW" type="number" step="0.5" value="${o.width_m}"></label></div>`
        : `<div class="hint">${o.kind === 'road' ? (o.lanes || c.lanes || 2) + ' lanes · ' : ''}${o.width_m} m wide, from the class${o.carriageway ? ' · one side of a divided road' : ''}</div>`}
      <label class="chk"><input type="checkbox" id="pOwn" ${own ? 'checked' : ''}> Set ${o.kind === 'road' ? 'lanes and ' : ''}width for this ${o.kind}</label>
      <label class="f">Surface<select class="fld" id="pMat"><option value="" ${o.material ? '' : 'selected'}>from the class (${esc(c.material || matOf(o))})</option>${RCD.materials.map(m => `<option ${o.material === m ? 'selected' : ''}>${m}</option>`).join('')}</select></label>
      ${o.kind === 'road' ? streetBlock(o) : ''}
      ${o.kind === 'road' ? `<label class="f">Meets parking lots by<select class="fld" id="pLot">${LOTMODE.map(([v, n]) => `<option value="${v}" ${(o.lot_mode || 'auto') === v ? 'selected' : ''}>${n}</option>`).join('')}</select></label>` : ''}
      <label class="chk"><input type="checkbox" id="pSmooth" ${o.smooth !== false ? 'checked' : ''}> Curved through its points</label>
      ${S.selPt !== null && o.smooth !== false ? `<div class="rowb"><span class="mut">Point ${S.selPt + 1}:</span><button class="btn sm${!(o.hd && o.hd[S.selPt]) ? ' on' : ''}" id="pAuto">smooth</button><button class="btn sm${isCorner(o.hd && o.hd[S.selPt]) ? ' on' : ''}" id="pCorner">corner (C)</button></div>` : ''}
      ${o.hd ? '<button class="btn sm" id="pResetH">Make every point smooth again</button>' : ''}
      <div class="hint">${o.pts.length} points · click a point to drag it or its handles · double-click the ${o.kind} to add one · Del removes the clicked point</div>`; }
  else { h += `<label class="f">Use<select class="fld" id="pKind">${ZKIND.map(([v, n]) => `<option value="${v}" ${o.kind === v ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
      <label class="f">Set back from the road (m)<input class="fld" id="pIns" type="number" step="0.5" value="${(o.rules || {}).inset_from_road_m || 0}"></label>
      <label class="f">Surface<select class="fld" id="pZMat"><option value="" ${o.material ? '' : 'selected'}>${o.kind === 'lot' ? 'parking lot paint' : 'not painted'}</option>${(RCD.zone_materials || []).map(m => `<option ${o.material === m ? 'selected' : ''}>${m}</option>`).join('')}</select></label>
      <div class="hint">${o.pts.length} corners · drag a corner to move it · double-click an edge to add one · Del removes the clicked corner</div>`; }
  h += `<div class="dim" style="font-size:11px">id ${esc(o.id)} · from ${esc(o.src || '?')}</div>`; el.innerHTML = h;
  if ($('pSim')) $('pSim').onclick = () => findSimilar(o.type);
  const bind = (id, fn) => { const i = $(id); if (i) i.onchange = () => { snap_(); fn(i); render(); selProps(); }; };
  bind('pType', i => { if (T[i.value]) o.type = i.value; else flash('Unknown type ' + i.value); }); bind('pX', i => { o.x = +i.value; o.hand = true; }); bind('pY', i => { o.y = +i.value; o.hand = true; }); bind('pYaw', i => { o.yaw_deg = +i.value; o.hand = true; }); bind('pHand', i => o.hand = i.checked);
  bind('pKind', i => { o.kind = i.value; if (it.k === 's' && o.kind === 'bridge') { o.pts = [o.pts[0], o.pts[o.pts.length - 1]]; delete o.hd; o.width_m = (D.bridge || {}).width || 18; o.piece = (D.bridge || {}).type; o.pitch_m = (D.bridge || {}).pitch; o.surface = 'deck'; o.cls = 'bridge'; } else if (it.k === 's' && !RCLS[o.cls]) setCls(o, newCls[o.kind]); });
  bind('pCls', i => setCls(o, i.value)); bind('pLanes', i => setLanes(o, Math.max(1, Math.round(+i.value)))); bind('pW', i => o.width_m = +i.value);
  bind('pOwn', i => { if (i.checked) { o.lanes_set = true; o.lanes = o.lanes || (RCLS[o.cls] || {}).lanes || 2; } else { delete o.lanes_set; delete o.lanes; if (RCLS[o.cls]) o.width_m = RCLS[o.cls].width; } });
  bind('pLot', i => { if (i.value === 'auto') delete o.lot_mode; else o.lot_mode = i.value; }); bind('pMat', i => { if (i.value) o.material = i.value; else delete o.material; });
  bind('pName', i => o.name = i.value); bind('pSmooth', i => o.smooth = i.checked);
  const stv = (id, k, num) => bind(id, i => { if (i.value === 'auto') { delete o.street; return; }      // any choice gives the road its own settings (street.py); Automatic hands it back
    if (!o.street) o.street = {kerbs: !!o.kerbs, sidewalks: o.kerbs || k === 'sidewalk_material' ? 'both' : 'none', lights: 'none'};   // from automatic: keep what Streetscape gave it; a material means sidewalks
    o.street[k] = num ? Math.max(0, +i.value) : i.type === 'checkbox' ? i.checked : i.value; });
  stv('pKerb', 'kerbs'); stv('pSw', 'sidewalks'); stv('pSwM', 'sidewalk_material'); stv('pSwW', 'sidewalk_width_m', true); stv('pSwG', 'sidewalk_gap_m', true); stv('pLt', 'lights');
  bind('pDeck', i => { const v = i.value; if (v.startsWith('model:')) { const m = v.slice(6); o.model = m; delete o.piece; o.foot = false; o.width_m = BRIDGE_MODELS[m].width; } else if (v === 'foot') { delete o.model; o.piece = 'bridge_8lvl_detail_16'; o.foot = true; } else { delete o.model; delete o.piece; o.foot = false; } });
  bind('pPitch', i => o.pitch_m = +i.value); bind('pTop', i => { if (i.value === '') delete o.top_m; else o.top_m = +i.value; });
  bind('pIns', i => { o.rules = o.rules || {}; o.rules.inset_from_road_m = +i.value; }); bind('pZMat', i => { if (i.value) o.material = i.value; else delete o.material; });
  const btn = (id, fn) => { const b = $(id); if (b) b.onclick = () => { snap_(); fn(); render(); selProps(); }; };
  btn('pAuto', () => setHd(o, S.selPt, null)); btn('pCorner', () => setHd(o, S.selPt, {i: [0, 0], o: [0, 0]})); btn('pResetH', () => delete o.hd); }
// ---------- a road's street settings (user, 15 Dec 11:43): kerbs, sidewalks with their surface, lights; made at export (tools/layout/street.py) ----------
const STREET_SIDES = [['none', 'None'], ['left', 'Left side'], ['right', 'Right side'], ['both', 'Both sides']];
const LIGHT_SIDES = STREET_SIDES.concat([['staggered', 'Staggered (alternating sides)']]);
const SIDEWALK_MATS = [['asphalt_sandy_1', 'Sandy asphalt (the game\'s own)'], ['tiles_city_1', 'Concrete slabs'], ['tiles_city_2a', 'Paving tiles'], ['tiles_city_3_dirty', 'Worn paving'], ['lgnbs_concrete_1', 'Concrete'], ['asphalt_1', 'Asphalt']];
function streetBlock(o) { const st = o.street || {}, opt = (L_, v) => L_.map(([k, n]) => `<option value="${k}" ${v === k ? 'selected' : ''}>${esc(n)}</option>`).join('');
  const SIDES_A = (o.street ? [] : [['auto', 'Automatic']]).concat(STREET_SIDES), sw = o.street ? st.sidewalks || 'none' : 'auto';
  return `<div style="border-top:1px solid #3a4046;margin-top:6px;padding-top:6px"><b>Street</b></div>
    <label class="chk"><input type="checkbox" id="pKerb" ${(o.street ? st.kerbs : o.kerbs) ? 'checked' : ''}> Kerbs along both edges</label>
    <div class="two"><label class="f">Sidewalks<select class="fld" id="pSw">${opt(SIDES_A, sw)}</select></label><label class="f">Sidewalk material<select class="fld" id="pSwM">${opt(SIDEWALK_MATS, st.sidewalk_material || 'asphalt_sandy_1')}</select></label></div>
    ${sw !== 'none' && sw !== 'auto' ? `<div class="two"><label class="f">Sidewalk width m<input class="fld" id="pSwW" type="number" min="0.8" step="0.25" value="${st.sidewalk_width_m ?? 1.5}"></label><label class="f">Verge m<input class="fld" id="pSwG" type="number" min="0" step="0.25" value="${st.sidewalk_gap_m ?? 2}"></label></div>` : ''}
    <label class="f">Street lights<select class="fld" id="pLt">${opt((o.street ? [] : [['auto', 'Automatic']]).concat(LIGHT_SIDES), o.street ? st.lights || 'none' : 'auto')}</select></label>`; }
function multiProps(el) { const objs = S.sel.map(objOf).filter(Boolean), ks = new Set(S.sel.map(s => s.k));
  const n = {b: 0, s: 0, z: 0}; S.sel.forEach(s => n[s.k]++); let h = `<div><b>${S.sel.length} selected</b> <span class="mut">${[n.b ? n.b + ' objects' : '', n.s ? n.s + ' roads, paths or bridges' : '', n.z ? n.z + ' lots' : ''].filter(Boolean).join(', ')}</span></div>`;
  if (ks.size !== 1) { el.innerHTML = h + '<div class="hint">Select one kind of thing to edit them together. Moving, turning, duplicating and deleting work on everything.</div>'; return; }
  const k = [...ks][0], F = {b: [['type', 'Type', 'text'], ['yaw_deg', 'Turn °', 'number'], ['hand', 'Placed by hand', 'check']],
    s: [['kind', 'Kind', ['road', 'path']], ['cls', 'Class', RCD.classes.map(c => c.cls)], ['material', 'Surface', ['(from the class)'].concat(RCD.materials)], ['name', 'Name', 'text'], ['lanes', 'Lanes', 'number'], ['lot_mode', 'Meets parking lots by', LOTMODE.map(x => x[0])], ['width_m', 'Width m', 'number'], ['smooth', 'Curved', 'check'], ['st_kerbs', 'Kerbs (roads)', 'check'], ['st_sw', 'Sidewalks (roads)', ['auto'].concat(STREET_SIDES.map(x => x[0]))], ['st_swm', 'Sidewalk type', SIDEWALK_MATS.map(x => x[0])], ['st_lt', 'Street lights (roads)', ['auto'].concat(LIGHT_SIDES.map(x => x[0]))]],
    z: [['kind', 'Use', ZKIND.map(x => x[0])], ['inset', 'Set back from the road (m)', 'number'], ['zmat', 'Surface', ['(none)'].concat(RCD.zone_materials || [])]]}[k];
  const lbl = (f, x) => (f === 'st_sw' || f === 'st_lt') ? (x === 'auto' ? 'automatic' : (LIGHT_SIDES.find(z => z[0] === x) || [0, x])[1]) : f === 'st_swm' ? (SIDEWALK_MATS.find(z => z[0] === x) || [0, x])[1] : f === 'cls' ? clsText(x) : f === 'kind' && k === 'z' ? (ZKIND.find(z => z[0] === x) || [0, x])[1] : f === 'lot_mode' ? (LOTMODE.find(z => z[0] === x) || [0, x])[1] : x;
  const get = (o, f) => f === 'st_kerbs' ? !!(o.street ? o.street.kerbs : o.kerbs) : f === 'st_sw' ? (o.street ? o.street.sidewalks || 'none' : 'auto') : f === 'st_lt' ? (o.street ? o.street.lights || 'none' : 'auto') : f === 'st_swm' ? ((o.street || {}).sidewalk_material || 'asphalt_sandy_1') : f === 'lot_mode' ? (o.lot_mode || 'auto') : f === 'lanes' ? (o.lanes || (RCLS[o.cls] || {}).lanes || 2) : f === 'zmat' ? (o.material || '(none)') : f === 'material' ? (o.material || '(from the class)') : f === 'inset' ? ((o.rules || {}).inset_from_road_m || 0) : f === 'smooth' ? o.smooth !== false : f === 'hand' ? !!o.hand : o[f];
  const set = (o, f, v) => { if (f.startsWith('st_')) { if (o.kind !== 'road') return; const key = {st_kerbs: 'kerbs', st_sw: 'sidewalks', st_lt: 'lights', st_swm: 'sidewalk_material'}[f];
      if (v === 'auto') { delete o.street; return; } o.street = o.street || {kerbs: !!o.kerbs, sidewalks: 'none', lights: 'none'}; o.street[key] = v; return; }
    if (f === 'lot_mode') { if (v === 'auto') delete o.lot_mode; else o.lot_mode = v; return; } if (f === 'lanes') { setLanes(o, Math.max(1, Math.round(v))); return; } if (f === 'zmat') { if (v === '(none)') delete o.material; else o.material = v; return; }
    if (f === 'cls') { setCls(o, v); return; } if (f === 'material') { if (v === '(from the class)') delete o.material; else o.material = v; return; } if (f === 'inset') { o.rules = o.rules || {}; o.rules.inset_from_road_m = v; } else { o[f] = v; if (k === 'b' && f !== 'hand') o.hand = true; } };
  h += F.map(([f, lab, t]) => { const vals = objs.map(o => get(o, f)), same = vals.every(v => v === vals[0]), v = same ? vals[0] : ''; let inp;
    if (t === 'check') return `<label class="chk"><input type="checkbox" id="m_${f}" ${same && v ? 'checked' : ''}> ${lab}${same ? '' : ' <span class="mut">(mixed)</span>'}</label>`;
    if (Array.isArray(t)) inp = `<select class="fld" id="m_${f}">${same ? '' : '<option value="" selected>mixed</option>'}${t.map(x => `<option value="${x}" ${same && v === x ? 'selected' : ''}>${esc(lbl(f, x))}</option>`).join('')}</select>`;
    else inp = `<input class="fld" id="m_${f}" ${t === 'number' ? 'type="number" step="any"' : ''} ${f === 'type' ? 'list="typeList"' : ''} value="${same ? esc(t === 'number' && typeof v === 'number' ? +v.toFixed(2) : v) : ''}" placeholder="${same ? '' : 'mixed'}">`;
    return `<label class="f">${lab}${inp}</label>`; }).join('') + '<div class="hint">A change applies to every selected one.</div>';
  el.innerHTML = h;
  F.forEach(([f, lab, t]) => { const i = $('m_' + f); i.onchange = () => { let v; if (t === 'check') v = i.checked; else if (t === 'number') { if (i.value === '') return; v = +i.value; } else { if (i.value === '') return; v = i.value; if (f === 'type' && !T[v]) { flash('Unknown type ' + v); return; } }
    snap_(); objs.forEach(o => set(o, f, v)); render(); selProps(); }; }); }

// ---------- object picker ----------
const GUESS = [['vegetation', /tree|bush|klen|plant|grass|palm|flower|hedge|cactus|reed|shrub/], ['rocks & cliffs', /cliff|rock|stone(?!_fence)|boulder/],
  ['bridges', /bridge|stairs|pier/], ['walls', /wall|barrier|concrete_block|blockpost|bunker/], ['fences & kerbs', /fence|curb|kerb|rail|gate|pole_fence/],
  ['vehicles & wrecks', /car|wreck|truck|bus|tank(?!_)|vehicle|train|wagon|boat|plane|heli/], ['lights & poles', /light|lamp|pole|pylon|tower_power|sign|post/],
  ['debris & ruins', /burnt|bone|armature|cable|debris|rubble|ruin_|scrap|junk|wood_|plank|pipe/], ['street props', /basketball|pool|barricade|bench|trash|bin|barrel|box|crate|bag|tire|tyre|bottle|pallet|cone|hydrant|kiosk|tumba|table|chair|umbrella|debris|garbage|trashbox|benzin|road_/],
  ['legion', /^lgn|legion|lgnbs/], ['military', /^fnd_|artiller|armor|mil|sandbag|hesco|dragon|hedgehog|ammo|army/], ['buildings', /bld|house|building|shop|hotel|church|garage|hangar|silo|factory|nasa|ruin/]];
Object.entries(T).forEach(([t, v]) => { if (!v.role || v.role === 'other') { const lt = t.toLowerCase(), g = GUESS.find(([c, re]) => re.test(lt)); v.role = g ? g[0] : 'other'; v.guessed = true; } });
const TYPES = Object.entries(T);
// picker categories (📄5.2e; tools/data/catalogue/categories.json, sorted 27 Nov): one category per type in the user's order; variants
// (snow, burnt, damaged...) show once, under their plain version, with a choice when placing
let CAT_ORDER = null; const VARS = {};
fetch('/api/v2/categories').then(r => r.ok ? r.json() : null).then(j => { if (!j || !j.types) return; CAT_ORDER = j.categories.map(c => c[1]); const lab = Object.fromEntries(j.categories);
  for (const [t, v] of Object.entries(T)) { const c = j.types[t]; if (!c) continue; if (c.cat) { v.role = lab[c.cat] || v.role; v.guessed = false; } if (c.variant_of && T[c.variant_of]) { v.var = c.variant_of; (VARS[c.variant_of] = VARS[c.variant_of] || []).push(t); } }
  if (PK) pkList(); }).catch(() => {});
const PF = {q: '', role: '', cond: '', kit: '', sort: 'size', mn: '', mx: '', fl: '', mod: false};
{ const dl = document.createElement('datalist'); dl.id = 'typeList'; Object.keys(T).forEach(t => { const o = document.createElement('option'); o.value = t; dl.appendChild(o); }); document.body.appendChild(dl); }
const shp = v => { const a = Math.max(v.fp[2], 0.1), b = Math.max(v.fp[3], 0.1); return {A: a * b, R: Math.max(a, b) / Math.min(a, b)}; };
function simOk(v) { const q = shp(v); return q.A >= S.SIM.A * 0.6 && q.A <= S.SIM.A * 1.6 && q.R >= S.SIM.R / 1.3 && q.R <= S.SIM.R * 1.3; }
function findSimilar(t) { const v = T[t]; if (!v) return; S.SIM = Object.assign({t}, shp(v)); Object.assign(PF, {q: '', role: '', cond: '', kit: '', sort: 'size', mn: '', mx: '', fl: '', mod: false});
  if (PK) { PK.remove(); PK = null; } if (S.tool !== 'select' && !LATER.has(S.tool)) setTool('select'); else panel(); const p = $('pk'); if (p) p.scrollIntoView({behavior: 'smooth', block: 'start'}); }
let PK = null;
function picker(el) { const opts = (vals, cur, any) => `<option value="">${any}</option>` + [...new Set(vals.filter(Boolean))].sort().map(v => `<option ${cur === v ? 'selected' : ''}>${esc(v)}</option>`).join('');
  el.innerHTML = `<input class="fld" id="fQ" placeholder="Search name, type or notes (one flat list)" value="${esc(PF.q)}">
    <div class="two"><select class="fld" id="fRole">${opts(TYPES.map(([t, v]) => v.role), PF.role, 'any category')}</select><select class="fld" id="fCond">${opts(TYPES.map(([t, v]) => v.cond), PF.cond, 'any condition')}</select>
    <select class="fld" id="fKit">${opts(TYPES.map(([t, v]) => v.kit), PF.kit, 'any kit')}</select><select class="fld" id="fSort">${[['size', 'sort: size'], ['name', 'sort: name'], ['floors', 'sort: storeys'], ['h', 'sort: height']].map(([v, n]) => `<option value="${v}" ${PF.sort === v ? 'selected' : ''}>${n}</option>`).join('')}</select>
    <input class="fld" id="fMin" type="number" placeholder="long side ≥ m" value="${PF.mn}"><input class="fld" id="fMax" type="number" placeholder="long side ≤ m" value="${PF.mx}">
    <input class="fld" id="fFl" type="number" placeholder="storeys ≥" value="${PF.fl}"><label class="chk"><input type="checkbox" id="fMod" ${PF.mod ? 'checked' : ''}> modular only</label></div><div id="pkList"></div>`;
  const ids = {fQ: 'q', fRole: 'role', fCond: 'cond', fKit: 'kit', fSort: 'sort', fMin: 'mn', fMax: 'mx', fFl: 'fl', fMod: 'mod'};
  Object.entries(ids).forEach(([id, k]) => el.querySelector('#' + id).addEventListener('input', e => { PF[k] = e.target.type === 'checkbox' ? e.target.checked : e.target.value; pkList(); }));
  panel.sim = S.SIM; pkList(el.querySelector('#pkList')); }
function pkList(el0) { const el = el0 || (PK && PK.querySelector('#pkList')); if (!el) return; const q = PF.q.toLowerCase(), mn = +PF.mn || 0, mx = +PF.mx || 1e9, fl = +PF.fl || 0;
  let r = TYPES.filter(([t, v]) => { const lg = Math.max(v.fp[2], v.fp[3]); return (!q || (t + ' ' + v.name + ' ' + (v.notes || '')).toLowerCase().includes(q)) && (!PF.role || v.role === PF.role) && (!PF.cond || v.cond === PF.cond) && (!PF.kit || v.kit === PF.kit) && lg >= mn && lg <= mx && (!fl || (v.floors || 0) >= fl) && (!PF.mod || v.modular) && (!S.SIM || simOk(v)); });
  const key = {size: ([t, v]) => -v.fp[2] * v.fp[3], name: ([t, v]) => (v.name || t).toLowerCase(), floors: ([t, v]) => -(v.floors || 0), h: ([t, v]) => -(v.h || 0)}[PF.sort];
  const bk = e => { const b = e[1].var && T[e[1].var] ? [e[1].var, T[e[1].var]] : e; return [key(b), b[0], e[1].var ? 1 : 0, e[0]]; };   // variants sit right after their plain version
  r.sort((a, b) => { const x = bk(a), y = bk(b); for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1; return 0; });
  const card = ([t, v]) => `<div class="card${t === S.stampType ? ' on' : ''}" data-t="${esc(t)}" title="${esc(t)}\n${esc(v.name)} · ${esc(v.role)}${v.cond ? ' · ' + esc(v.cond) : ''}${v.kit ? ' · kit ' + esc(v.kit) : ''}${v.notes ? '\n' + esc(v.notes) : ''}"><img loading="lazy" src="${THUMB(v.thumb || t)}" alt="${esc(t)} (no picture yet)"><div class="nm">${esc(v.name || t)}</div><div class="t">${v.fp[2].toFixed(0)}×${v.fp[3].toFixed(0)} m${v.floors ? ' · ' + v.floors + ' st' : ''} · ${esc(t.replace('tm_bld_', ''))}</div></div>`;
  const hd = S.SIM ? `<div class="hint" style="margin:4px 0">${r.length} similar to <b>${esc(S.SIM.t)}</b> (area 0.6–1.6×, length/width within 30 %). <a href="#" id="simOff">Show everything</a></div>` : '';
  if (q) el.innerHTML = hd + `<div class="hint">${r.length} found</div><div class="cg">${r.map(card).join('')}</div>`;
  else { const by = {}; r.forEach(e => { const c = e[1].role || 'other'; (by[c] = by[c] || []).push(e); });
    el.innerHTML = hd + Object.keys(by).sort((x, y) => { const ix = CAT_ORDER ? CAT_ORDER.indexOf(x) : -1, iy = CAT_ORDER ? CAT_ORDER.indexOf(y) : -1; return (ix < 0) - (iy < 0) || (ix - iy) || (x === 'other') - (y === 'other') || x.localeCompare(y); }).map(c => `<details class="cat" data-c="${esc(c)}" ${S.SIM || S.OPEN.has(c) ? 'open' : ''}><summary>${esc(c)} <span class="mut">(${by[c].length})</span></summary><div class="cg">${by[c].map(card).join('')}</div></details>`).join('');
    el.querySelectorAll('details.cat').forEach(d => d.ontoggle = () => { if (S.SIM) return; d.open ? S.OPEN.add(d.dataset.c) : S.OPEN.delete(d.dataset.c); }); }
  const so = el.querySelector('#simOff'); if (so) so.onclick = e => { e.preventDefault(); S.SIM = null; panel.sim = null; pkList(); };
  el.querySelectorAll('.card').forEach(c => c.onclick = () => { S.stampType = S.stampType === c.dataset.t ? null : c.dataset.t; S.alignIdx = -1;
    el.querySelectorAll('.card').forEach(x => x.classList.toggle('on', x.dataset.t === S.stampType)); placingChanged(); }); }
function placingChanged() { const top = $('side').querySelector('.placing'); if (S.stampType) { if (top) top.innerHTML = placingText(); else { const h2 = $('side').querySelector('h2'); if (h2) h2.insertAdjacentHTML('afterend', `<div class="placing">${placingText()}</div>`); } } else if (top) top.remove();
  if (PK) PK.querySelectorAll('.card').forEach(x => x.classList.toggle('on', x.dataset.t === S.stampType)); render(); status(); }
app.placingChanged = placingChanged;
function varChips() { const cur = S.stampType, base = (T[cur] && T[cur].var) || cur, vs = VARS[base]; if (!vs || !vs.length) return '';
  return `<div class="vchips">Variant: ${[base, ...vs].map(t => `<button class="btn sm${t === cur ? ' on' : ''}" onclick="S.stampType='${esc(t)}';app.placingChanged()">${esc(t === base ? 'plain' : t.slice(base.length).replace(/^_/, '').replace(/_/g, ' '))}</button>`).join('')}</div>`; }
function placingText() { return varChips() + `Placing <b>${esc((T[S.stampType] || {}).name || S.stampType)}</b>: click the map. ${S.alignOn ? 'Near a road it faces the road. ' : ''}R / Shift+R turns 90°, Esc stops. <a href="#" onclick="S.stampType=null;app.placingChanged();return false">Stop</a>`; }

// ---------- start ----------
$('bTheirs').onclick = takeTheirs; $('bMine').onclick = keepMine;
chrome(); panel(); status(); render();
Promise.all([loadLayout(), loadSats(), loadMk()]).catch(e => { S.lastErr = String(e); status(); });
loadProjects(); loadTools(); loadStatus(); loadGP(); askShortcuts(); setInterval(poll, 1000); setInterval(() => { if (!S.drag) loadStatus(); }, 15000);

// ---------- Manage units (Unit stamp until 3 Dec; version 2 step 2, 📄5.2f 3h): units from the game's own lists, each configuration its own ----------
const UIMGSRC = f => '/api/v2/units/img?f=' + encodeURIComponent(f);
const KIND = {cars: 'vehicle', tanks: 'tank', helicopters: 'helicopter', squads: 'squad'};
function unitPanel() { let h = `<h2>Manage units</h2>`;
  if (!S.UC || S.UC.loading) { if (!S.UC) { S.UC = {loading: true}; loadUC(); } return h + '<div class="hint">Reading the unit list…</div>'; }
  if (S.UC.error) return h + `<div class="err">${esc(S.UC.error)}</div>`;
  if (S.UC.missing) return h + `<div class="hint">The unit list is read from your game's own files the first time (vehicles, tanks, helicopters and squads, their upgrade presets, icons and top-down outlines). It takes a minute or two and is kept for next time.</div>
    ${S.UC.game_dir ? '' : '<div class="warn">The game folder is not set: File › Preferences.</div>'}<button class="btn go" id="uBuild" ${S.UC.game_dir ? '' : 'disabled'}>Make the unit list</button>${jobLine('unit list')}`;
  const G = S.GP, c = cfgById(S.cfgSel);
  if (!G || !G.configs.length) return h + '<div class="hint">Units belong to a configuration: make one in Gameplay › Configurations first.</div>';
  h += `<label class="f">Configuration<select class="fld" id="uCfg">${G.configs.map(q => `<option value="${q.id}" ${q.id === S.cfgSel ? 'selected' : ''}>${esc(q.name || q.mode)} · ${unitsOf(q).length} units</option>`).join('')}</select></label>`;
  if (!c) return h;
  const u = S.uSel && uById(S.uSel);
  if (u) return h + unitEditor(c, u);
  const others = G.configs.filter(q => q.id !== c.id);
  if (S.uStamp) { const e = S.UCK[S.uStamp] || {}; h += `<div class="placing">Placing <b>${esc(e.name || S.uStamp)}</b>: click the map. R / Shift+R turns 15°, Esc stops. <a href="#" id="uStop" style="color:inherit">Stop</a></div>`; }
  h += `<label class="f">New units' team <i style="display:inline-block;width:10px;height:10px;background:${teamCol(S.uTeam || 'player')};border-radius:2px"></i><select class="fld" id="uTeam">${(S.UC.teams || []).map(t => `<option ${t.id === (S.uTeam || 'player') ? 'selected' : ''}>${esc(t.id)}</option>`).join('')}</select></label>`;
  h += `<input class="fld" id="uQ" placeholder="Search name, side or type (one flat list)" value="${esc(S.uQ)}"><div class="two"><select class="fld" id="uFac"><option value="">every side</option>${[...new Set(S.UC.units.map(e => e.faction))].sort().map(f => `<option ${S.uFac === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select>
    <select class="fld" id="uKind"><option value="">every kind</option>${Object.entries(KIND).map(([t, k]) => `<option value="${t}" ${S.uKind === t ? 'selected' : ''}>${k}s</option>`).join('')}</select></div>`;
  const q = S.uQ.toLowerCase(), by = {}, r = S.UC.units.filter(e => (!q || (e.name + ' ' + e.sysname + ' ' + e.faction + ' ' + KIND[e.table]).toLowerCase().includes(q)) && (!S.uFac || e.faction === S.uFac) && (!S.uKind || e.table === S.uKind))
    .sort((a, b) => a.table.localeCompare(b.table) || a.name.localeCompare(b.name));
  const card = e => `<div class="card${S.uStamp === e.key ? ' on' : ''}" data-uk="${esc(e.key)}" title="${esc(e.sysname)}\n${esc(e.name)} · ${esc(e.faction)} · ${KIND[e.table]}${(e.presets || []).length ? '\n' + e.presets.length + ' upgrade presets' : ''}">${e.icon ? `<img loading="lazy" src="${UIMGSRC(e.icon)}" alt="" style="object-fit:contain;padding:4px;box-sizing:border-box">` : `<img alt="${esc(e.sysname)} (no picture)">`}<div class="nm">${esc(e.name)}</div><div class="t">${KIND[e.table]}${e.size ? ' · ' + e.size[0].toFixed(0) + '×' + e.size[1].toFixed(0) + ' m' : e.members ? ' · ' + e.members.reduce((a, m) => a + m[1], 0) + ' men' : ''} · ${esc(e.sysname)}</div></div>`;
  S.uOpen = S.uOpen || new Set();
  if (q) h += `<div class="hint">${r.length} found</div><div class="cg">${r.map(card).join('')}</div>`;
  else { r.forEach(e => (by[e.faction] = by[e.faction] || []).push(e));
    h += `<div id="uPk">` + Object.entries(by).sort((a, b) => (a[1][0].source !== 'game') - (b[1][0].source !== 'game') || a[0].localeCompare(b[0])).map(([f, L_]) => `<details class="cat" data-uc="${esc(f)}" ${S.uOpen.has(f) || S.uFac ? 'open' : ''}><summary>${esc(f)} <span class="mut">(${L_.length})</span></summary><div class="cg">${L_.map(card).join('')}</div></details>`).join('') + `</div>`; }
  const n = unitsOf(c).length;
  if ((GMODES()[c.mode] || {}).family === 'uprising') h += `<div class="hint">Uprising: units the player starts with, and abandoned ones they take, stay in their army after the battle.</div>`;
  h += `<div class="hint">${n} unit${n === 1 ? '' : 's'} in this configuration. Click one on the map to set it up; drag to move, R turns it, Del removes it.</div>`;
  const srcs = [...new Set(G.configs.flatMap(q => unitsOf(q).map(x => x.src)).filter(x => x && x !== 'game'))];
  if (srcs.length > 1) h += `<div class="warn">Units from ${srcs.length} mods (${srcs.map(esc).join(', ')}): players need all of them, and mods that change the same tables may not work together.</div>`;
  const gone = [...new Set(unitsOf(c).filter(x => !S.UCK[x.key]).map(x => x.src || x.key))];
  if (gone.length) h += `<div class="warn">Some units here are not in the unit list (${gone.map(esc).join(', ')}): import their mod below, or they export as placed without their presets.</div>`;
  if ((S.UC.mods || []).length) h += `<h3>Mods with their own units</h3><div class="hint">Importing reads the mod's unit tables, icons and models into the list, as its own section.</div><div class="list">${S.UC.mods.map(m => `<div class="it"><div class="tx"><b>${esc(m.name)}</b><br><span class="dim" style="font-size:11px">${m.new} unit type${m.new === 1 ? '' : 's'} the game doesn't have · ${esc(m.folder)}</span></div><button class="btn sm" data-umod="${esc(m.folder)}">${m.imported ? 'Import again' : 'Import'}</button></div>`).join('')}</div>${jobLine('unit import')}`;
  if (n && others.length) h += `<div class="two"><select class="fld" id="uAllTo">${others.map(o => `<option value="${o.id}">${esc(o.name || o.mode)}</option>`).join('')}</select><button class="btn" id="uAllGo">Copy all ${n} there</button></div>`;
  return h; }
function unitEditor(c, u) { const e = S.UCK[u.key] || {}, p = u.p = u.p || {}, sq = e.table === 'squads', G = S.GP, sel = (id, v, opts) => `<select class="fld" id="${id}">${opts.map(o => { const [k, lab] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(k)}" ${String(k) === String(v) ? 'selected' : ''}>${esc(lab)}</option>`; }).join('')}</select>`;
  const pre = (e.presets || []).find(q => q.n === p.preset), preTr = pre && pre.trainings ? pre.trainings.split(',').filter(Boolean) : [], trs = p.trainings || preTr;
  const zn = G.zones.filter(z => cfgUsed(c).has(z.id)), crews = (S.UC.units || []).filter(q => q.table === 'squads' && (q.drives || []).includes(e.drive));
  let h = `<h3>${e.icon ? `<img src="${UIMGSRC(e.icon)}" style="height:26px;vertical-align:middle;margin-right:6px" alt="">` : ''}${esc(e.name || u.key)}</h3><div class="mut" style="font-size:12px">${esc(e.faction || '')} · ${KIND[e.table] || ''}${e.key ? '' : ' · <span class="warn">not in the unit list (a mod that is not installed?)</span>'}</div>
    <label class="chk"><input type="checkbox" id="uAb" ${u.team === 'abandoned' ? 'checked' : ''}> Abandoned <span class="dim">· anyone can take it</span></label>
    <label class="f">Team <i style="display:inline-block;width:10px;height:10px;background:${teamCol(u.team)};border-radius:2px"></i>${sel('uT', u.team, (S.UC.teams || []).map(t => t.id))}</label>
    <label class="f">Upgrade preset${sel('uP', p.preset || '', [['', '(none)']].concat((e.presets || []).map(q => q.n)))}</label>`;
  if (sq && (e.trainings || []).length) h += `<div class="f">Trainings ${p.trainings ? '<a href="#" id="uTrR" style="font-size:11px">as the preset</a>' : '<span class="dim" style="font-size:11px">· the preset\'s</span>'}<div style="columns:2;font-size:12px">${e.trainings.map(t => `<label class="chk" style="display:block"><input type="checkbox" data-tr="${esc(t.n)}" ${trs.includes(t.n) ? 'checked' : ''}> ${esc(t.name)}</label>`).join('')}</div></div>`;
  if (!sq) h += `<label class="f">Crew${sel('uCr', p.crew || '', [['', `(its own${e.crew ? ': ' + ((S.UCK['squads:' + e.crew] || {}).name || e.crew) : ''})`]].concat(crews.map(q => [q.sysname, q.name])))}</label>
    <div class="two"><label class="f">Fuel %<input class="fld" id="uFu" type="number" min="0" max="100" value="${p.fuel ?? 100}"></label><label class="f">Ammunition %<input class="fld" id="uAm" type="number" min="0" max="100" value="${p.ammo ?? 100}"></label></div>
    <label class="chk"><input type="checkbox" id="uHd" ${p.hull_down ? 'checked' : ''}> Hull down</label>`;
  h += `<div class="two"><label class="f">Name<input class="fld" id="uN" value="${esc(p.name || '')}" placeholder="for scripts"></label><label class="f">Group<input class="fld" id="uG" value="${esc(p.group || '')}"></label></div>
    <div class="two"><label class="f">Level<input class="fld" id="uL" type="number" min="0" max="10" value="${p.level || 0}"></label><label class="f">Tags<input class="fld" id="uTg" value="${esc(p.tags || '')}"></label></div>
    <div class="two"><label class="f">Behaviour${sel('uB', p.behavior || 'normal', S.UC.behaviors || ['normal'])}</label><label class="f">AI type${sel('uA', p.ai_type || 'script', S.UC.ai_types || ['script'])}</label></div>
    <div class="f">Patrol zones <span class="dim" style="font-size:11px">· in order; zones this configuration uses</span><div style="max-height:110px;overflow:auto;font-size:12px">${zn.map(z => `<label class="chk" style="display:block"><input type="checkbox" data-pz="${z.id}" ${(p.patrol_zones || []).includes(z.id) ? 'checked' : ''}> ${esc(z.name || z.id)}${(p.patrol_zones || []).includes(z.id) ? ' <span class="dim">#' + ((p.patrol_zones || []).indexOf(z.id) + 1) + '</span>' : ''}</label>`).join('') || '<span class="dim">none yet</span>'}</div></div>
    <label class="chk"><input type="checkbox" id="uPr" ${p.passive_recharge === false ? '' : 'checked'}> Recharges when idle</label>
    <label class="f">Turn °<input class="fld" id="uY" type="number" step="15" value="${Math.round(u.yaw_deg || 0)}"></label>`;
  const others = G.configs.filter(q => q.id !== c.id);
  if (others.length) h += `<div class="two"><select class="fld" id="uTo">${others.map(o => `<option value="${o.id}">${esc(o.name || o.mode)}</option>`).join('')}</select><button class="btn" id="uToGo">Copy there</button></div>`;
  h += `<div class="rowb"><button class="btn sm" id="uDup">Duplicate</button><button class="btn sm" id="uDel">Delete</button><button class="btn sm" id="uDone">Done</button></div>`;
  return h; }
function wireUnits() { const el = $('side'), g = id => $(id), c = cfgById(S.cfgSel);
  if (g('uBuild')) g('uBuild').onclick = async () => { const r = await fetch('/api/v2/units/build', {method: 'POST'}); const j = await r.json(); if (!r.ok) { app.flash(j.error || 'Could not start'); return; }
    app.flash('Reading the unit list from the game…'); for (;;) { const jb = await getJ('/api/job'); S.job = jb; panel(); if (jb.state !== 'running') break; await new Promise(r_ => setTimeout(r_, 1000)); } await loadUC(); };
  el.querySelectorAll('[data-umod]').forEach(b => b.onclick = async () => { const r = await fetch('/api/v2/units/import?mod=' + encodeURIComponent(b.dataset.umod), {method: 'POST'}); const j = await r.json(); if (!r.ok) { app.flash(j.error || 'Could not start'); return; }
    app.flash('Importing the mod\'s units…'); for (;;) { const jb = await getJ('/api/job'); S.job = jb; panel(); if (jb.state !== 'running') break; await new Promise(r_ => setTimeout(r_, 1000)); } await loadUC(); });
  if (g('uCfg')) g('uCfg').onchange = e => { S.cfgSel = e.target.value; S.uSel = null; panel(); render(); };
  if (g('uStop')) g('uStop').onclick = e => { e.preventDefault(); S.uStamp = null; panel(); render(); };
  if (g('uTeam')) g('uTeam').onchange = e => { S.uTeam = e.target.value; panel(); render(); };
  if (g('uQ')) g('uQ').oninput = e => { S.uQ = e.target.value; const pos = e.target.selectionStart; panel(); const n = g('uQ'); n.focus(); n.setSelectionRange(pos, pos); };
  if (g('uFac')) g('uFac').onchange = e => { S.uFac = e.target.value; panel(); };
  if (g('uKind')) g('uKind').onchange = e => { S.uKind = e.target.value; panel(); };
  el.querySelectorAll('details[data-uc]').forEach(d => d.ontoggle = () => { d.open ? S.uOpen.add(d.dataset.uc) : S.uOpen.delete(d.dataset.uc); });
  el.querySelectorAll('[data-uk]').forEach(d => d.onclick = () => { S.uStamp = S.uStamp === d.dataset.uk ? null : d.dataset.uk; S.uSel = null; panel(); render(); });
  if (g('uAllGo')) g('uAllGo').onclick = () => { const n = copyUnits(unitsOf(c), g('uAllTo').value); gpChanged(); app.flash(`${n} units copied`); panel(); };
  const u = S.uSel && uById(S.uSel); if (!u) return; const p = u.p = u.p || {}, ch = f => { f(); gpChanged(); panel(); render(); };
  const v = (id, f) => { if (g(id)) g(id).onchange = e => ch(() => f(e.target)); };
  v('uAb', t => { u.team = t.checked ? 'abandoned' : (S.uTeam && S.uTeam !== 'abandoned' ? S.uTeam : 'player'); });
  v('uT', t => { u.team = t.value; }); v('uP', t => { p.preset = t.value; delete p.trainings; });
  v('uCr', t => { p.crew = t.value; }); v('uFu', t => { p.fuel = Math.max(0, Math.min(100, +t.value || 0)); }); v('uAm', t => { p.ammo = Math.max(0, Math.min(100, +t.value || 0)); });
  v('uHd', t => { p.hull_down = t.checked; }); v('uN', t => { p.name = t.value.trim(); }); v('uG', t => { p.group = t.value.trim(); }); v('uTg', t => { p.tags = t.value.trim(); });
  v('uL', t => { p.level = Math.max(0, Math.min(10, Math.round(+t.value || 0))); }); v('uB', t => { p.behavior = t.value; }); v('uA', t => { p.ai_type = t.value; });
  v('uPr', t => { p.passive_recharge = t.checked; }); v('uY', t => { u.yaw_deg = ((+t.value || 0) % 360 + 360) % 360; });
  el.querySelectorAll('[data-tr]').forEach(x => x.onchange = () => ch(() => { const e_ = S.UCK[u.key] || {}, pre = (e_.presets || []).find(q => q.n === p.preset); const cur = p.trainings || (pre && pre.trainings ? pre.trainings.split(',').filter(Boolean) : []);
    p.trainings = x.checked ? cur.concat([x.dataset.tr]) : cur.filter(t => t !== x.dataset.tr); }));
  if (g('uTrR')) g('uTrR').onclick = e => { e.preventDefault(); ch(() => { delete p.trainings; }); };
  el.querySelectorAll('[data-pz]').forEach(x => x.onchange = () => ch(() => { const a = p.patrol_zones || []; p.patrol_zones = x.checked ? a.concat([x.dataset.pz]) : a.filter(z => z !== x.dataset.pz); }));
  if (g('uToGo')) g('uToGo').onclick = () => { copyUnits([u], g('uTo').value); gpChanged(); app.flash('Copied'); };
  if (g('uDup')) g('uDup').onclick = () => ch(() => { const q = JSON.parse(JSON.stringify(u)); q.id = newId('u', unitsOf(c)); q.xy = [u.xy[0] + 8, u.xy[1]]; unitsOf(c).push(q); S.uSel = q.id; });
  if (g('uDel')) g('uDel').onclick = () => ch(() => { c.units = unitsOf(c).filter(q => q.id !== u.id); S.uSel = null; });
  if (g('uDone')) g('uDone').onclick = () => { S.uSel = null; panel(); render(); }; }
