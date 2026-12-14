"""uprising.py <config.json> <layout.json> <build dir> <data/uprising> <data/domination> - one Uprising sector configuration (📄5.2f item 3b).
Writes into <build dir>, under the configuration's own name (stem): <stem>.zones.swp (the template sector's zone records, placed
where the editor's zones are; helpers the user did not place are placed here), <stem>.swt (the template sector script with the
parts switched off cut: triggers whose conditions name a cut zone or object are deactivated, actions naming one disabled),
<stem>.sws (the map's objects + the named decals and building the script uses), an empty <stem>.units.swp and the minimaps.
config.json: {template, stem, base, zones: [{name, xy, size | r, yaw, circle}], building: {name: [x, y]}, cut: [names],
counts: {gather | patrol | civ | points | ambush: n} (slots that grow; the script is rewritten for n by counts.py), gather, patrol_n, ambush_n}"""
import sys, os, json, math, copy, re
import numpy as np
from scipy import ndimage as ndi
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import scene, landio, swsio as S, minimap
cfg_p, lay_p, build, data, dom = sys.argv[1:6]
C = json.load(open(cfg_p, encoding="utf-8")); sc = scene.load(lay_p); base = C.get("base") or sc["name"]; name = C["stem"]; T = C["template"]
say = lambda *a: print(*a, flush=True)
_, hm, H = landio.read_height(open(os.path.join(build, base + ".land"), "rb").read()); H = H.astype(np.float64); N = H.shape[0]
lim = np.frombuffer(open(os.path.join(build, base + ".limits"), "rb").read(), "<f4")
PX0, PY0, PX1, PY1 = lim[1:5]; CX0, CY0, CX1, CY1 = lim[6:10]
zat = lambda x, y: float(ndi.map_coordinates(H, [[min(max(y, 0), N - 1)], [min(max(x, 0), N - 1)]], order=1)[0])
quat = lambda deg: [math.sin(-math.radians(deg) / 2), 0.0, 0.0, math.cos(-math.radians(deg) / 2)]

def convoy_script(t, K):
    """Convoy escort with K checkpoints (zone_1..K) and K + 1 escort stops (way_1..K+1): the template (dlc2_19_elimination) has 5 and 6.
    Each checkpoint has a family of triggers (zone_n_ally / _no_ally / _enemy / _no_enemy / _switch_enemy / _switch_ally / _defend_off,
    partners switching each other by guid); the last checkpoint's switch also holds the final stop. Families 1..K-1 come from the
    template's 1..4 (the 4th repeated past 4), family K from the template's 5th; guids are new where a family is copied and every
    reference to a family's trigger is pointed at its copies. Lists of stops (way_1,...,way_6) are rewritten to way_1..way_K+1."""
    TR_ = list(re.finditer(r'<Trigger[^>]*guid="(\d+)"[^>]*><Name>([^<]*)</Name>.*?</Trigger>\n?', t, re.S))
    fam = re.compile(r'zone_(\d)_(ally|no_ally|enemy|no_enemy|switch_enemy|switch_ally|defend_off)$')
    F = {}; order = []
    for m in TR_:
        f = fam.match(m.group(2))
        if f: F.setdefault(int(f[1]), {})[f[2]] = (m.group(1), m.group(0))
    G_ = [max(int(x) for x in re.findall(r'guid="(\d+)"', t)) + 100]
    def nid(): G_[0] += 1; return str(G_[0])
    old2new = {}; new_fams = []
    for n in range(1, K + 1):
        src = 5 if n == K else min(n, 4)
        ren = {f"zone_{src}": f"zone_{n}", f"way_{src}": f"way_{n}", f"zone_{src + 1}": f"zone_{n + 1}", f"way_{src + 1}": f"way_{n + 1}"}
        gid = {suf: nid() for suf in F[src]}
        for suf, (g, body) in F[src].items(): old2new.setdefault(g, []).append(gid[suf])
        for suf, (g, body) in F[src].items():
            b = re.sub(r'(?<![A-Za-z0-9])(?:zone|way)_\d+(?!\d)', lambda m: ren.get(m.group(0), m.group(0)), body)
            b = re.sub(r'guid="' + g + '"', 'guid="' + gid[suf] + '"', b, 1)
            for s2, (g2, _) in F[src].items(): b = b.replace(f"<Param>{g2}</Param>", f"<Param>{gid[s2]}</Param>")
            b = re.sub(r'<(Action|Condition) guid="\d+"', lambda m: f'<{m.group(1)} guid="{nid()}"', b)     # a copied family: fresh guids inside too
            new_fams.append(b)
    keep = [m.group(0) for m in TR_ if not fam.match(m.group(2))]
    def fix(body):                                                    # references to family triggers -> their copies; stop lists rewritten
        def act(a):
            x = a.group(0); g = re.findall(r'<Name>a_switchTriggerState</Name>\s*<Param>\w+</Param>\s*<Param>(\d+)</Param>', x)
            if g and g[0] in {gg for d in F.values() for gg, _ in d.values()}:
                return "".join(x.replace(f"<Param>{g[0]}</Param>", f"<Param>{ng}</Param>").replace('guid="', 'guid="' + nid() + '" data-old="', 1) for ng in old2new.get(g[0], []))
            return x
        body = re.sub(r'<Action[^>]*>.*?</Action>\n?', act, body, flags=re.S)
        acts = list(re.finditer(r'<Action[^>]*>.*?</Action>\n?', body, re.S)); out_, i = [], 0; pos = 0
        norm = lambda x: re.sub(r'guid="\d+"', '', re.sub(r'(?<![A-Za-z0-9])way_\d+(?!\d)', 'way_#', x))
        while i < len(acts):                                          # a run of one action per stop (way_1 .. way_6): one per stop now
            j = i
            while j + 1 < len(acts) and norm(acts[j + 1].group(0)) == norm(acts[i].group(0)) and acts[j + 1].start() == acts[j].end(): j += 1
            ws = [re.findall(r'(?<![A-Za-z0-9])way_(\d+)(?!\d)', a.group(0)) for a in acts[i:j + 1]]
            if j > i and all(len(w) == 1 for w in ws) and [int(w[0]) for w in ws] == list(range(1, j - i + 2)):
                out_.append(body[pos:acts[i].start()]); x = acts[i].group(0)
                out_ += [re.sub(r'(?<![A-Za-z0-9])way_1(?!\d)', f"way_{n}", re.sub(r'guid="\d+"', f'guid="{nid()}"', x, 1)) for n in range(1, K + 2)]
                pos = acts[j].end()
            i = j + 1
        body = "".join(out_) + body[pos:]
        body = body.replace(' data-old="', ' data-o="')
        body = re.sub(r'guid="(\d+)" data-o="\d+"', r'guid="\1"', body)
        def plist(p):
            v = p.group(1); ws = re.findall(r'\bway_\d+\b', v)
            if len(ws) < 2: return p.group(0)
            sep = re.search(r'way_\d+([^w]*)way_', v).group(1)
            return "<Param>" + re.sub(r'way_\d+(?:' + re.escape(sep) + r'way_\d+)*', sep.join(f"way_{i}" for i in range(1, K + 2)), v, 1) + "</Param>"
        return re.sub(r'<Param>([^<]*)</Param>', plist, body)
    head = t[:TR_[0].start()]; tail = t[TR_[-1].end():]
    head = re.sub(r'<Variable name="zone_\d_(?:ally|enemy)"[^>]*/>\n?', "", head)
    head = head.replace("<Root>\n", "<Root>\n" + "".join(f'<Variable name="zone_{n}_{k}" type="string" default="" />\n' for n in range(1, K + 1) for k in ("ally", "enemy")), 1)
    head = re.sub(r'(<Variable name="all_zones" type="string" default=")[^"]*', lambda m: m.group(1) + ",".join(f"zone_{n}" for n in range(1, K + 1)), head)
    return head + "".join(fix(b) for b in keep) + "".join(new_fams) + tail

# --- zones: template records re-placed ---
_, TR = S.read(os.path.join(data, T + ".zones.swp")); proto = {str(S.get(r, "name")): r for r in TR}
def _proto(nm):
    if nm in proto: return proto[nm]
    fam = re.sub(r"\d+", "#", nm)
    for k in proto:
        if re.sub(r"\d+", "#", k) == fam: return proto[k]
    return None
recs, have, skipped = [], set(), []
def put(nm, xy, yaw=0.0, size=None, r=None):
    p = _proto(nm)
    if p is None: skipped.append(nm); return
    q = copy.deepcopy(p); S.set_(q, "name", nm, 2); S.set_(q, "spawnName", name, 2); S.set_(q, "position", [float(xy[0]), float(xy[1]), zat(*xy)], 5)
    S.set_(q, "orientation", quat(yaw or 0), 7)
    if r is not None and S.get(q, "radius") is not None: S.set_(q, "radius", float(r), 1)
    if size is not None and S.get(q, "size.x") is not None: S.set_(q, "size.x", float(size[0]), 1); S.set_(q, "size.y", float(size[1]), 1)
    recs.append(q); have.add(nm)
for z in C["zones"]: put(z["name"], z["xy"], z.get("yaw", 0), z.get("size"), z.get("r"))
for z in C["zones"]:                                                  # capture points: letter and order by number (a copied record keeps its source's), and each one's attack zone
    m = re.fullmatch(r"point(\d+)", z["name"])
    if not m: continue
    i = int(m[1]); q = next(r for r in recs if str(S.get(r, "name")) == z["name"])
    if S.get(q, "control_name") is not None: S.set_(q, "control_name", chr(64 + i)); S.set_(q, "priority", i)
    if f"point{i}a" not in have: put(f"point{i}a", z["xy"])
# helpers not placed by the user: the whole play area, a holding zone, gathering zones and patrol stops around the middle
cx, cy = (PX0 + PX1) / 2, (PY0 + PY1) / 2
pts = [z["xy"] for z in C["zones"] if re.fullmatch(r"point\d+", z["name"])]
mid = np.mean(pts, axis=0) if pts else np.array([cx, cy])
starts = [np.array(z["xy"]) for z in C["zones"] if re.fullmatch(r"spawn_\d", z["name"])]
rad_ = 0.4 * (np.mean([np.hypot(*(s - mid)) for s in starts]) if starts else min(PX1 - PX0, PY1 - PY0) / 3)
if "all" not in have: put("all", (cx, cy), 0, ((PX1 - PX0) * 1.05, (PY1 - PY0) * 1.05))
if "temp" not in have: put("temp", (CX0 + 12, CY1 - 12), 0, None, 6.7)
def ring(prefix, n, R, r):
    for i in range(n):
        nm = f"{prefix}{i + 1}"
        if nm in have or _proto(nm) is None: continue
        a = 2 * math.pi * i / n + 0.3; x = min(max(mid[0] + R * math.cos(a), CX0 + 15), CX1 - 15); y = min(max(mid[1] + R * math.sin(a), CY0 + 15), CY1 - 15); put(nm, (x, y), 0, None, r)
ring("concentrator_", int(C.get("gather", 6)), rad_, 11)
if C.get("patrols", True): ring("patrol_", int(C.get("patrol_n", 6)), rad_ * 0.7, 8)
way = sorted(((int(z["name"][4:]), z["xy"]) for z in C["zones"] if re.fullmatch(r"way_\d+", z["name"])))
if way and _proto("ambush_1") is not None and not any(n.startswith("ambush_") for n in have):     # convoy ambush spots left to the export: beside the route
    W = [np.array(xy, float) for _, xy in way]; na = int(C.get("ambush_n", 8))
    for i in range(na):
        a, b = W[i % max(1, len(W) - 1)], W[i % max(1, len(W) - 1) + 1] if len(W) > 1 else W[0] + [0, 1]
        d = b - a; L = np.hypot(*d) or 1; sd = 35 if i % 2 else -35; q = a + d * 0.5 + np.array([-d[1], d[0]]) / L * sd
        put(f"ambush_{i + 1}", (min(max(q[0], CX0 + 15), CX1 - 15), min(max(q[1], CY0 + 15), CY1 - 15)), 0, None, 20)
if "enc_building" in C.get("building", {}) and "enc_1_check" not in have:
    bx, by = C["building"]["enc_building"]; put("enc_1_check", (bx, by), 0, (40, 40))
for z in C.get("spots", []): put(z["name"], z["xy"], 0, None, z.get("r", 0.5))
areas = {}                                                            # Uprising Domination: each start's area (spawn_N_zone), drawn or made here
if _proto("spawn_1_zone") is not None:
    for z in C["zones"]:
        m = re.fullmatch(r"spawn_(\d)_zone", z["name"])
        if m: areas[int(m[1])] = (z["xy"], z.get("yaw", 0), z.get("size") or [240, 160])
    for z in C["zones"]:
        m = re.fullmatch(r"spawn_(\d)", z["name"])
        if m and int(m[1]) not in areas:
            sx, sy = z["xy"]; yaw = z.get("yaw", 0) or 0; th = math.radians(yaw); bk = (math.sin(th) * -60, -math.cos(th) * -60)   # 60 m behind the start (local +y)
            areas[int(m[1])] = ([sx - bk[0], sy - bk[1]], yaw, [240, 160])
    for n, (xy, yaw, size) in areas.items():
        if f"spawn_{n}_zone" not in have: put(f"spawn_{n}_zone", xy, yaw, size)
S.write(os.path.join(build, name + ".zones.swp"), recs)
say(f"zones: {len(recs)} written; not in the template: {skipped}" if skipped else f"zones: {len(recs)} written")

# --- objects: the map's own + the named decals and building ---
_, OB = S.read(os.path.join(build, base + ".sws"))
for r in OB:
    if S.get(r, "spawnName") is not None: S.set_(r, "spawnName", name, 2)
_, NR = S.read(os.path.join(data, T + ".named.sws")); named = {str(S.get(r, "name")): r for r in NR}
zxy = {z["name"]: z["xy"] for z in C["zones"]}; provided = set()
for i in range(1, 5):
    ev, st = zxy.get(f"evac_{i}"), zxy.get(f"spawn_{i}")
    for nm, xy in ((f"evac_decal_{i}", ev), (f"reinf_{i}", [(ev[0] + st[0]) / 2, (ev[1] + st[1]) / 2] if ev and st else ev)):
        if xy and nm in named:
            q = copy.deepcopy(named[nm]); S.set_(q, "position", [float(xy[0]), float(xy[1]), zat(*xy)], 5); S.set_(q, "spawnName", name, 2); OB.append(q); provided.add(nm)
for n, (xy, yaw, size) in areas.items():                              # the area's edge: restricted-area decals along its front and sides
    tpl = named.get(f"spawn_{n}_border_1") or next((r for k_, r in named.items() if "_border_" in k_), None)
    if tpl is None: break
    th = math.radians(yaw or 0); co, si = math.cos(th), math.sin(th); w, h = size[0] / 2, size[1] / 2
    path = [(-w, h), (-w, -h), (w, -h), (w, h)]                     # local: left side, front (-y), right side
    L_ = [math.hypot(path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1]) for i in range(3)]; tot = sum(L_)
    for j in range(16):
        d = tot * (j + 0.5) / 16; i = 0
        while d > L_[i] and i < 2: d -= L_[i]; i += 1
        a, b = path[i], path[i + 1]; f = d / L_[i]; lx, ly = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        x, y = xy[0] + lx * co - ly * si, xy[1] + lx * si + ly * co
        q = copy.deepcopy(tpl); S.set_(q, "name", f"spawn_{n}_border_{j + 1}", 2); S.set_(q, "position", [x, y, zat(x, y)], 5); S.set_(q, "spawnName", name, 2); OB.append(q); provided.add(f"spawn_{n}_border_{j + 1}")
for nm, (bx, by) in C.get("building", {}).items():
    best, bd = None, 3.0
    for r in OB:
        if "buildings.txt#" not in str(S.get(r, "script_id")): continue
        p = S.get(r, "position"); d = math.hypot(p[0] - bx, p[1] - by)
        if d < bd: best, bd = r, d
    if best is not None: S.set_(best, "name", nm, 2); provided.add(nm)
    else: say(f"WARNING: no building found at {bx:.0f}, {by:.0f} for {nm}")
S.write(os.path.join(build, name + ".sws"), OB)
open(os.path.join(build, name + ".units.swp"), "wb").write(bytes([2, 0, 0, 0, 0, 0, 0, 0]))       # sector maps place no units
say(f"objects: {len(OB)}, named: {sorted(provided)}")

# --- script: the template's, with what is not on this map cut ---
t = open(os.path.join(data, T + ".swt"), encoding="utf-8", errors="replace").read()
if C.get("checkpoints"): t = convoy_script(t, int(C["checkpoints"]))
import counts                                                         # slots that grow: the script rewritten for their count (📄5.2f 3g)
FMT = {"gather": ("concentrator_{}", {}), "patrol": ("patrol_{}", {}), "civ": ("civ_{}", {}), "points": ("point{}", {"score": True}), "ambush": ("ambush_{}", {"zone_only": True, "cycle": True})}
_tn = {str(S.get(r, "name")) for r in TR}; fams = []
for key, k in (C.get("counts") or {}).items():
    if key not in FMT: continue
    fmt, extra = FMT[key]; rx_ = re.compile(re.escape(fmt).replace(r"\{\}", r"(\d+)") + "$")
    n = max([int(m[1]) for m in map(rx_.match, _tn) if m] + [0])
    if n: fams.append(dict(fmt=fmt, n=n, k=int(k), **extra))
t, rep_ = counts.rewrite(t, fams)
for r_ in rep_: say("script:", r_)
miss = set(C.get("cut", [])) | {n for n in named if n not in provided}
toks = lambda s: set(x for x in re.split(r'[,\s"=()!<>&;+#]+', s) if x)
zone_names = {str(S.get(r, "name")) for r in TR}
miss |= {n for n in zone_names if n not in have and n not in ("None",)}
def cut_trigger(m):
    tr = m.group(0)
    conds = re.findall(r'<Condition[^>]*>.*?</Condition>', tr, re.S)
    if any(toks(" ".join(re.findall(r"<Param>([^<]*)</Param>", c))) & miss for c in conds):
        return re.sub(r'active="1"', 'active="0"', tr, 1)
    def act(a):
        x = a.group(0)
        return x.replace('disabled="0"', 'disabled="1"', 1) if toks(" ".join(re.findall(r"<Param>([^<]*)</Param>", x))) & miss else x
    return re.sub(r'<Action[^>]*>.*?</Action>', act, tr, flags=re.S)
n0 = t.count('disabled="1"') + t.count('active="0"')
t = re.sub(r'<Trigger[^>]*>.*?</Trigger>', cut_trigger, t, flags=re.S)
def var(m):
    vals = m.group(2).split(","); keep = [v for v in vals if v.strip() not in miss]
    return m.group(1) + ",".join(keep) + m.group(3)
t = re.sub(r'(<Variable name="[^"]*" type="string" default=")([^"]*)(")', var, t)
open(os.path.join(build, name + ".swt"), "w", encoding="utf-8").write(t)
n1 = t.count('disabled="1"') + t.count('active="0"')
say(f"script: {T}, {n1 - n0} triggers or actions cut for {len(miss)} names not on this map")

# --- minimaps ---
_dds = next(os.path.join(dom, f) for f in sorted(os.listdir(dom)) if f.endswith(".dds"))
marks = [(z["xy"], (228, 228, 228, 255)) for z in C["zones"] if re.fullmatch(r"point\d+", z["name"])] + [(z["xy"], (60, 190, 200, 255)) for z in C["zones"] if re.fullmatch(r"spawn_\d", z["name"])]
minimap.make(build, base, name, sc, H, lim, _dds, marks, C.get("custom_minimap"), say, edge=C.get("minimap_edge", True))
