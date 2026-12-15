"""decorate.py <layout.json> <map.json> <build_dir> [--seed N] [--dry] - the decoration pass of a layout (📄5.2b):
foliage and common props as layout buildings with src "decor:<kind>" (trees, bushes, lights, poles, wrecks, clutter).
Re-running replaces earlier decor items except those the user moved in the editor (hand=true).

Densities follow the stock-map survey (📄2b): play-area densities of 150-1800 trees/km2 (forest maps up to 7,700),
2,500-5,300 bushes/km2 and ~1,200 props/km2; trees stand in clumps (nearest tree 4-11 m).
  trees   real crowns detected in the aligned satellite screenshot (dark green local maxima, >= 5 m apart); outside
          the screenshot, Poisson-disc fill at the density found on comparable open ground, clumped by noise.
          Conifers tree1-tree8 (ponderosa look); 30 % broadleaf (big_tree_*, klen*) within 30 m of houses.
  bushes  dry scrub (bush_yellow*, bush_4/5, big_bush_*, long_bush_1): understory around trees and scattered on open ground.
  props   street lights along arterial/collector roads, power poles along local/service roads, a few car wrecks in lots
          and on roads, bins beside buildings, crates/tyres/barrels by labs and industrial buildings, benches by walkways.
Everything keeps clear of roads, paths, lots, sports zones, buildings, the bridge, cliffs and slopes over 35 degrees.
Foliage areas and lines (layout["foliage"], drawn in the editor): an area's preset (forest, woodland, scrub, garden, meadow, clear)
sets its trees and bushes instead; smaller areas win where they overlap and clear areas always win; the whole map is either
automatic (the satellite and fill above) or a preset. Lines are tree rows or hedges. Grass is grass.py's (--layout)."""
import sys, os, json, math, random, argparse
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import scene, landio
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely.geometry import LineString, Polygon, Point
ap = argparse.ArgumentParser(); ap.add_argument("layout"); ap.add_argument("map"); ap.add_argument("build"); ap.add_argument("--seed", type=int, default=7); ap.add_argument("--dry", action="store_true"); ap.add_argument("--editor", help="editor folder with sat.json (default: <layout folder>/editor)")
A = ap.parse_args(); rng = random.Random(A.seed); nrng = np.random.RandomState(A.seed)
R = os.path.join(HERE, "..", ".."); L = scene.load(A.layout); cfg = json.load(open(A.map)); name = cfg["name"]; S = L["size_m"]
SH = json.load(open(os.path.join(R, "tools/data/catalogue/model_shapes.json"))); OFFS = json.load(open(os.path.join(R, "tools/data/catalogue/footprint_offsets.json")))
RC = json.load(open(os.path.join(HERE, "road_classes.json")))
def say(*a): print(*a, flush=True)
d = open(os.path.join(A.build, name + ".land"), "rb").read(); _, hm, H = landio.read_height(d); Z = H[:S, :S].astype(np.float32)
V = np.frombuffer(d[d.find(b"VIAL") + 4:], np.uint8)[:S * S].reshape(S, S)
gy, gx = np.gradient(Z); slope = np.degrees(np.arctan(np.hypot(gx, gy)))
p0, p1, p2, p3 = L.get("play") or [0, 0, S, S]; MARGIN = 120
region = np.zeros((S, S), bool); region[max(0, int(p1 - MARGIN)):int(p3 + MARGIN), max(0, int(p0 - MARGIN)):int(p2 + MARGIN)] = True
L["buildings"] = [b for b in L["buildings"] if not str(b.get("src", "")).startswith("decor:") or b.get("hand")]
base_b = [b for b in L["buildings"] if not str(b.get("src", "")).startswith("decor:")]
# --- masks on the 1 m grid (row = y) ---
def mask(draw_fn):
    im = Image.new("L", (S, S), 0); dr = ImageDraw.Draw(im); draw_fn(dr); return np.asarray(im) > 0
def poly(dr, g):
    for p in (g.geoms if hasattr(g, "geoms") else [g]):
        if p.is_empty or p.geom_type != "Polygon": continue
        dr.polygon([(x, y) for x, y in p.exterior.coords], fill=1)
curves = {}
for s in L["spines"]:
    if len(s["pts"]) >= 2: curves[s["id"]] = s["pts"] if s["kind"] == "bridge" else scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd"))
def bpoly(b):
    th = math.radians(b["yaw_deg"]); c, s_ = math.cos(th), math.sin(th); sh = SH.get(b["type"])
    X = lambda p: (b["x"] + p[0] * c - p[1] * s_, b["y"] + p[0] * s_ + p[1] * c)
    if sh and sh.get("profile"): return [Polygon([X(p) for p in P]).buffer(0) for P in sh["profile"] if len(P) >= 3]
    o = OFFS.get(b["type"]); o = o if isinstance(o, list) else [0, 0, 8, 8]
    return [Polygon([X((o[0] + i * o[2] / 2, o[1] + j * o[3] / 2)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])]
BP = {b["id"]: bpoly(b) for b in base_b}
def blocked(road_pad, path_pad, bld_pad, zone_pad):
    def f(dr):
        for s in L["spines"]:
            if s["id"] not in curves: continue
            w = s.get("width_m", 6) if s["kind"] != "bridge" else s.get("width_m", 18)
            pad = road_pad if s["kind"] != "path" else path_pad
            poly(dr, LineString(curves[s["id"]]).buffer(w / 2 + pad + (6 if s["kind"] == "bridge" else 0)))
        for z in L["zones"]:
            if len(z["pts"]) >= 3: poly(dr, Polygon(z["pts"]).buffer(zone_pad))
        for ps in BP.values():
            for g in ps: poly(dr, g.buffer(bld_pad))
    return mask(f)
# water: texture 14 is Los Alamos' water slot only; maps with a river mask (crop frame) use it, plus a 3 m bank margin (21 Nov: trees were in the Tennessee)
WATER = (V == 14)
_rv = cfg.get("river", {}).get("water_mask")
if _rv and "terrain_centre_crop" in cfg:
    _m = np.load(os.path.join(R, _rv)); _s = cfg["scale"]; _half = cfg["terrain_m"] / _s / 2; _cx, _cr = cfg["terrain_centre_crop"]
    _gy, _gx = np.mgrid[0:S, 0:S] + 0.5
    _c = np.clip((_cx - _half + _gx / _s).astype(int), 0, _m.shape[1] - 1); _r = np.clip((_cr + _half - _gy / _s).astype(int), 0, _m.shape[0] - 1)
    WATER = WATER | ndimage.binary_dilation(_m[_r, _c], iterations=3)
    say(f"river mask: {int(WATER.sum())} m2 kept clear")
_LW = L.get("water") or {}                                                       # rivers and lakes drawn in the editor (water.py)
if _LW.get("rivers") or _LW.get("lakes"):
    def _wdraw(dr):
        for r_ in _LW.get("rivers", []):
            if len(r_.get("pts", [])) < 2: continue
            P_ = scene.sample(r_["pts"], r_.get("smooth", True), hd=r_.get("hd")); w_ = float(r_.get("width_m") or 30) + 6
            dr.line([tuple(p) for p in P_], fill=1, width=int(w_)); [dr.ellipse([x - w_ / 2, y - w_ / 2, x + w_ / 2, y + w_ / 2], fill=1) for x, y in P_]
        for k_ in _LW.get("lakes", []):
            if len(k_.get("pts", [])) >= 3: poly(dr, Polygon(k_["pts"]).buffer(3))
    WATER = WATER | mask(_wdraw); say("drawn water kept clear")
TREE_BLOCK = blocked(2.0, 1.0, 3.0, 1.0) | WATER | (slope > 35) | ~region
BUSH_BLOCK = blocked(1.0, 0.6, 1.0, 0.5) | WATER | (slope > 40) | ~region
PROP_BLOCK = blocked(0.3, 0.2, 0.4, -0.5) | WATER | ~region
say("masks ready")
# --- foliage areas and lines (editor Build › Foliage; layout["foliage"], 📄5.2f; user, 26 Nov 15:01-15:10) ---
# presets: trees and bushes per km2, grass per m2, clumping (higher = patchier), least distance between trees (m).
# Stock survey (📄2b): play areas 150-1,800 trees/km2, forest maps up to 7,700; bushes 2,500-5,300/km2. Same table in editor2/ui.js.
PRESETS = {"forest": dict(trees=6000, bushes=3000, grass=0.4, clump=0.5, gap=4.0), "woodland": dict(trees=1500, bushes=2500, grass=0.9, clump=1.5, gap=5.0),
           "scrub": dict(trees=150, bushes=4500, grass=0.7, clump=1.5, gap=6.0), "garden": dict(trees=500, bushes=1500, grass=1.2, clump=1.0, gap=6.0),
           "meadow": dict(trees=20, bushes=300, grass=1.3, clump=2.0, gap=6.0), "clear": dict(trees=0, bushes=0, grass=0.0, clump=1.0, gap=5.0)}
FOL = L.get("foliage") or {}
def params(a):
    p = dict(PRESETS.get(a.get("preset") or "woodland", PRESETS["woodland"]))
    for k in ("trees", "bushes", "grass"):
        if a.get(k) is not None: p[k] = float(a[k])
    p["preset"] = a.get("preset") or "woodland"; return p
AREAS = [a for a in FOL.get("areas", []) if len(a.get("pts", [])) >= 3]; AP = [params(a) for a in AREAS]
DEF = FOL.get("default") or {}; AUTO = (DEF.get("preset") or "auto") == "auto"; DP = None if AUTO else params(DEF)
AID = np.full((S, S), -1, np.int16)                       # -1 = the whole map; else the area that wins the cell
_ord = sorted(range(len(AREAS)), key=lambda i: -Polygon(AREAS[i]["pts"]).buffer(0).area)          # smaller areas win
_ord = [i for i in _ord if AP[i]["preset"] != "clear"] + [i for i in _ord if AP[i]["preset"] == "clear"]   # clear areas always win
for i in _ord: AID[mask(lambda dr: dr.polygon([tuple(p) for p in AREAS[i]["pts"]], fill=1))] = i
WHOLE = AID == -1
if AREAS or not AUTO: say(f"foliage: {len(AREAS)} areas ({', '.join(sorted(set(p['preset'] for p in AP))) or '-'}), whole map {'automatic' if AUTO else DP['preset']}")
def cell_p(x, y):
    i = AID[min(int(y), S - 1), min(int(x), S - 1)]
    return AP[i] if i >= 0 else DP
add = []; nid = [0]
def place(typ, cx, cy, yaw, kind):
    """put a type so that its footprint centre lands on (cx, cy)"""
    o = OFFS.get(typ); o = o if isinstance(o, list) else [0, 0, 1, 1]; th = math.radians(yaw)
    x = cx - (o[0] * math.cos(th) - o[1] * math.sin(th)); y = cy - (o[0] * math.sin(th) + o[1] * math.cos(th))
    nid[0] += 1; add.append(dict(id=f"d{nid[0]}_{A.seed}", type=typ, x=round(x, 2), y=round(y, 2), yaw_deg=round(yaw % 360, 1), hand=False, src="decor:" + kind))
def inreg(x, y):
    i, j = int(y), int(x); return 0 <= i < S and 0 <= j < S and region[i, j]
def free(m, x, y):
    i, j = int(y), int(x); return 0 <= i < S and 0 <= j < S and not m[i, j]
# --- trees: satellite crowns ---
houses = [b for b in base_b if any(k in b["type"] for k in ("suburb", "cottege", "house", "mx_new", "villa"))]
hmask = mask(lambda dr: [poly(dr, g.buffer(30)) for b in houses for g in BP[b["id"]]])
CONIFER = [("tree1", 3), ("tree3", 3), ("tree5", 3), ("tree6", 2), ("tree7", 2), ("tree8", 2), ("tree2", 1.5), ("tree4", 1.5)]
BROAD = [("big_tree_1", 1), ("big_tree_2", 1), ("big_tree_3", 1), ("big_tree_3_2", 1), ("big_tree_4", 1), ("big_tree_5", 1), ("klen3", 1), ("klen6", 1)]
DEC = cfg.get("decor", {})                                                       # per-map species (Chattanooga, 21 Nov: green broadleaf, like Austin)
CONIFER = [tuple(x) for x in DEC.get("trees_main", CONIFER)]; BROAD = [tuple(x) for x in DEC.get("trees_near_houses", BROAD)]
BROAD_SHARE = DEC.get("broad_share_near_houses", 0.3)
def pick(lst): return rng.choices([t for t, _ in lst], [w for _, w in lst])[0]
trees = []; covered = np.zeros((S, S), bool)
if True:                                       # tree crowns from the satellite backdrop (Pillow + scipy; was OpenCV, 27 Nov: one package less to ship)
    ED = A.editor or os.path.join(os.path.dirname(os.path.abspath(A.layout)), "editor")
    sats = json.load(open(os.path.join(ED, "sat.json"))) if os.path.exists(os.path.join(ED, "sat.json")) else []   # no screenshot: fill only
    for s in sats:
        if not ("wide" in s["src"] or "naip" in s["src"]): continue          # wide screenshots, and the NAIP photo New map › real place downloads
        try: img = np.asarray(Image.open(os.path.join(ED, s["src"])).convert("RGB")).astype(np.float32)
        except Exception: continue
        R_, G_, B_ = img[..., 0], img[..., 1], img[..., 2]; Vv = img.max(-1); Sv = np.where(Vv > 0, (Vv - img.min(-1)) / np.maximum(Vv, 1e-6) * 255, 0)
        dark = (Vv < 95) & (G_ >= R_ - 8) & (G_ >= B_ - 5)
        text = ndimage.maximum_filter(((Vv > 225) & (Sv < 40)).astype(np.uint8), size=7)      # map labels (white lettering) make false crowns
        score = ndimage.gaussian_filter((140 - np.clip(Vv, 0, 140)) * dark, 2.0, truncate=3.0)
        pk = (score == ndimage.maximum_filter(score, size=5)) & (score > 25) & (text == 0)
        ys, xs = np.nonzero(pk); sc_ = score[ys, xs]; m = np.array(s["m"]); t = np.array(s["t"])
        gxs = t[0] + m[0] * xs + m[1] * ys; gys = t[1] + m[2] * xs + m[3] * ys
        h_, w_ = img.shape[:2]; corners = [(t[0] + m[0] * a + m[1] * b, t[1] + m[2] * a + m[3] * b) for a, b in ((0, 0), (w_, 0), (w_, h_), (0, h_))]
        covered |= mask(lambda dr: dr.polygon(corners, fill=1))
        order = np.argsort(-sc_)
        trees += [(gxs[k], gys[k]) for k in order]
        say(f"satellite {s['src']}: {len(xs)} crown candidates")
from scipy.spatial import cKDTree
kept = []; grid = {}
def far(x, y, r):
    gx_, gy_ = int(x // r), int(y // r)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            for q in grid.get((gx_ + a, gy_ + b), ()):
                if (q[0] - x) ** 2 + (q[1] - y) ** 2 < r * r: return False
    return True
for x, y in trees:
    if not (AUTO and 0 <= int(y) < S and 0 <= int(x) < S and WHOLE[int(y), int(x)]): continue   # drawn areas set their own trees
    if free(TREE_BLOCK, x, y) and far(x, y, 5.0): kept.append((x, y)); grid.setdefault((int(x // 5), int(y // 5)), []).append((x, y))
n_sat = len(kept)
# density on open ground under the screenshot, used for the fill outside it
open_cov = covered & ~TREE_BLOCK & region & WHOLE
dens = n_sat / max(open_cov.sum(), 1)
if n_sat == 0 and DEC.get("tree_density_km2"): dens = DEC["tree_density_km2"] / 1e6; say(f"no satellite crowns: fill at {DEC['tree_density_km2']}/km2 of open ground (map config)")   # no default fill (user, 27 Nov 14:42)
noise = ndimage.gaussian_filter(nrng.rand(S // 8 + 1, S // 8 + 1), 3); noise = (noise - noise.min()) / (noise.max() - noise.min() + 1e-9)
fill_zone = region & ~covered & ~TREE_BLOCK & WHOLE & AUTO
cand = nrng.rand(int(fill_zone.sum() * dens * 3), 2)
ys0, xs0 = np.nonzero(fill_zone); idx = nrng.randint(0, len(ys0), len(cand)) if len(ys0) else []
nf = 0
for k, i in enumerate(idx):
    x = xs0[i] + cand[k, 0]; y = ys0[i] + cand[k, 1]
    if rng.random() > noise[int(y // 8), int(x // 8)] ** 1.5 * 0.9: continue
    if far(x, y, 5.0): kept.append((x, y)); grid.setdefault((int(x // 5), int(y // 5)), []).append((x, y)); nf += 1
    if nf >= fill_zone.sum() * dens: break
def area_fill(sel, p, label):
    """trees at the preset's density on the free cells of one area (or the whole map), clumped by noise"""
    global nf
    zone = sel & region & ~TREE_BLOCK; ncell = int(zone.sum()); target = int(ncell * p["trees"] / 1e6)
    if target <= 0: return 0
    ys_, xs_ = np.nonzero(zone); got = 0; tries = 0
    while got < target and tries < target * 12:
        tries += 1; j = nrng.randint(0, len(ys_)); x = xs_[j] + rng.random(); y = ys_[j] + rng.random()
        if rng.random() > noise[int(y // 8), int(x // 8)] ** p["clump"]: continue
        if far(x, y, p["gap"]): kept.append((x, y)); grid.setdefault((int(x // 5), int(y // 5)), []).append((x, y)); got += 1
    say(f"trees: {got} in {label} ({p['preset']}, {p['trees']:.0f}/km2 of {ncell / 1e6:.2f} km2 free ground)"); nf += got; return got
for i, p in enumerate(AP): area_fill(AID == i, p, f"area {AREAS[i].get('id', i)}")
if DP: area_fill(WHOLE, DP, "the whole map")
GARDEN = mask(lambda dr: [dr.polygon([tuple(q) for q in AREAS[i]["pts"]], fill=1) for i in range(len(AREAS)) if AP[i]["preset"] == "garden"]) if AREAS else np.zeros((S, S), bool)
for x, y in kept:
    typ = pick(BROAD) if (GARDEN[int(y), int(x)] or (hmask[int(y), int(x)] and rng.random() < BROAD_SHARE)) else pick(CONIFER)
    place(typ, x, y, rng.uniform(0, 360), "tree")
say(f"trees: {n_sat} from the satellite, {nf} filled (density {dens * 1e6:.0f}/km2 of open ground)")
# --- bushes ---
SCRUB = [("bush_yellow", 3), ("bush_yellow2", 3), ("bush_yellow3", 3), ("bush_yellow4", 3), ("bush_4", 1.5), ("bush_5", 1.5), ("big_bush_1", 1), ("big_bush_2", 1), ("long_bush_1", 1)]
SCRUB = [tuple(x) for x in DEC.get("bushes", SCRUB)]
bgrid = {}
def bfar(x, y, r=3.0):
    gx_, gy_ = int(x // r), int(y // r)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            for q in bgrid.get((gx_ + a, gy_ + b), ()):
                if (q[0] - x) ** 2 + (q[1] - y) ** 2 < r * r: return False
    return True
nb = 0
for x, y in kept:                                                       # understory: 0-2 bushes 3-8 m from each tree
    for _ in range(rng.choice((0, 0, 1, 1, 2))):
        a = rng.uniform(0, 2 * math.pi); r_ = rng.uniform(3, 8); bx, by = x + r_ * math.cos(a), y + r_ * math.sin(a)
        cp_ = cell_p(bx, by) if 0 <= bx < S and 0 <= by < S else None
        if cp_ is not None and cp_["bushes"] <= 0: continue
        if free(BUSH_BLOCK, bx, by) and bfar(bx, by): place(pick(SCRUB), bx, by, rng.uniform(0, 360), "bush"); bgrid.setdefault((int(bx // 3), int(by // 3)), []).append((bx, by)); nb += 1
for i, p in enumerate(AP + ([DP] if DP else [])):                     # open-ground bushes of drawn areas (and a preset whole map)
    sel = (AID == i) if i < len(AP) else WHOLE
    zone = sel & region & ~BUSH_BLOCK; ys_, xs_ = np.nonzero(zone); tgt = int(zone.sum() * p["bushes"] / 1e6); got = 0; tries = 0
    while got < tgt and tries < tgt * 10 and len(ys_):
        tries += 1; j = nrng.randint(0, len(ys_)); x, y = xs_[j] + rng.random(), ys_[j] + rng.random()
        if rng.random() > noise[int(y // 8), int(x // 8)] ** max(0.5, p["clump"] - 0.5): continue
        if bfar(x, y): place(pick(SCRUB), x, y, rng.uniform(0, 360), "bush"); bgrid.setdefault((int(x // 3), int(y // 3)), []).append((x, y)); nb += 1; got += 1
openb = region & ~BUSH_BLOCK & WHOLE & AUTO; ys0, xs0 = np.nonzero(openb); target = int(openb.sum() * 1.2e-3)   # automatic whole map: ~1,200/km2 more on open ground, clumped
for i in nrng.randint(0, len(ys0), target * 3) if len(ys0) else []:
    x, y = xs0[i] + rng.random(), ys0[i] + rng.random()
    if rng.random() > noise[int(y // 8), int(x // 8)]: continue
    if bfar(x, y): place(pick(SCRUB), x, y, rng.uniform(0, 360), "bush"); bgrid.setdefault((int(x // 3), int(y // 3)), []).append((x, y)); nb += 1
say(f"bushes: {nb}")
# --- foliage lines: tree rows and hedges ---
LINE_BLOCK = blocked(0.8, 0.3, 1.0, -0.5) | WATER | ~region
HEDGE = [t for t in SCRUB if not t[0].startswith("big_")] or SCRUB
for ln_ in FOL.get("lines", []):
    if len(ln_.get("pts", [])) < 2: continue
    hedge = ln_.get("style") == "hedge"; sp = float(ln_.get("spacing_m") or (2.0 if hedge else 8.0)); g_ = LineString(ln_["pts"]); d_ = sp / 2; n_ = 0
    while d_ <= g_.length:
        p_ = g_.interpolate(d_); x, y = p_.x + rng.uniform(-0.3, 0.3), p_.y + rng.uniform(-0.3, 0.3)
        if free(LINE_BLOCK, x, y): place(pick(HEDGE) if hedge else pick(BROAD), x, y, rng.uniform(0, 360), "bush" if hedge else "tree"); n_ += 1
        d_ += sp
    say(f"{'hedge' if hedge else 'tree row'} {ln_.get('id', '')}: {n_} plants every {sp:g} m")
# --- props ---
CLS = {c["cls"]: c for c in RC["classes"]}; npr = {}
from shapely.strtree import STRtree
_rl = [(s["id"], LineString(curves[s["id"]])) for s in L["spines"] if s["kind"] == "road" and s["id"] in curves]; _rt = STRtree([g for _, g in _rl])
def other_road_near(x, y, sid, r):
    pt = Point(x, y)
    return any(_rl[int(i)][0] != sid and _rl[int(i)][1].distance(pt) < r for i in _rt.query(pt.buffer(r)))
def cnt(k): npr[k] = npr.get(k, 0) + 1
pgrid = {}
def pfar(x, y, r=2.5):
    k = (int(x // r), int(y // r))
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            for q in pgrid.get((k[0] + a, k[1] + b), ()):
                if (q[0] - x) ** 2 + (q[1] - y) ** 2 < r * r: return False
    pgrid.setdefault(k, []).append((x, y)); return True
for s in L["spines"]:
    if s["kind"] != "road" or s["id"] not in curves: continue
    ln = LineString(curves[s["id"]]); hw = s["width_m"] / 2; cls = s.get("cls")
    if s.get("street"): step = None                                    # its own street settings place its lights at export (street.py): no poles either
    elif cls in ("primary", "secondary", "tertiary"):               # street lights: every 35 m, sides alternating, arm over the road
        step, typ, off, kind = 35.0, "street_light_7b", hw + 1.5, "light"
    elif cls in ("residential", "unclassified", "service"):        # power poles: one side, every 40 m
        step, typ, off, kind = 40.0, rng.choice(["power_pole_4", "power_pole_3"]), hw + (1.0 if s.get("kerbs") else 2.5), "pole"   # in the verge where there are sidewalks
    else: step = None
    if step:
        k = 0; d_ = rng.uniform(5, step)
        while d_ < ln.length - 3:
            p = ln.interpolate(d_); q = ln.interpolate(min(d_ + 1, ln.length)); ang = math.atan2(q.y - p.y, q.x - p.x)
            side = (1 if k % 2 == 0 else -1) if kind == "light" else 1
            if kind == "light":                                         # lights go on the outer side: never towards a parallel carriageway or a road close by
                ok = [sd for sd in ((side, -side) if not s.get("carriageway") else (1, -1)) if not other_road_near(p.x - math.sin(ang) * sd * (off + 9), p.y + math.cos(ang) * sd * (off + 9), s["id"], 8)]
                if not ok: d_ += step; k += 1; continue
                side = ok[0]
            nx_, ny_ = -math.sin(ang) * side, math.cos(ang) * side; x, y = p.x + nx_ * off, p.y + ny_ * off
            if free(PROP_BLOCK, x, y) and inreg(x, y) and pfar(x, y, 8):
                yaw = math.degrees(math.atan2(ny_, nx_)) if kind == "light" else math.degrees(ang) + 90   # light: placement +x away from the road
                place(typ, x, y, yaw, kind); cnt(kind)
            d_ += step; k += 1
    if cls in ("primary", "secondary", "tertiary", "residential", "unclassified") and ln.length > 60:   # a wreck now and then
        for _ in range(int(ln.length / 220) + (1 if rng.random() < (ln.length % 220) / 220 else 0)):
            d_ = rng.uniform(10, ln.length - 10); p = ln.interpolate(d_); q = ln.interpolate(min(d_ + 1, ln.length)); ang = math.atan2(q.y - p.y, q.x - p.x)
            o = rng.uniform(-hw * 0.6, hw * 0.6); x, y = p.x - math.sin(ang) * o, p.y + math.cos(ang) * o
            if inreg(x, y) and pfar(x, y, 6):
                place(f"car_wreck_{rng.randint(1, 6)}" if rng.random() < 0.85 else rng.choice(["car_wreck_7_a", "car_wreck_7_b"]), x, y, math.degrees(ang) + 90 + rng.uniform(-25, 25) + rng.choice((0, 180)), "wreck"); cnt("wreck")
for z in L["zones"]:                                                    # parked wrecks in lots, square to the lot
    if z["kind"] != "lot" or len(z["pts"]) < 3 or z.get("material"): continue
    g = Polygon(z["pts"]).buffer(0).buffer(-2.5)
    if g.is_empty: continue
    mr = g.minimum_rotated_rectangle; c_ = list(mr.exterior.coords); ang = math.degrees(math.atan2(c_[1][1] - c_[0][1], c_[1][0] - c_[0][0]))
    for _ in range(int(g.area / 900) + (1 if rng.random() < 0.5 else 0)):
        x0_, y0_, x1_, y1_ = g.bounds
        for _t in range(20):
            x, y = rng.uniform(x0_, x1_), rng.uniform(y0_, y1_)
            if g.contains(Point(x, y)) and inreg(x, y) and pfar(x, y, 5):
                place(f"car_wreck_{rng.randint(1, 6)}", x, y, ang + 90 + rng.choice((0, 180)) + rng.uniform(-6, 6), "wreck"); cnt("wreck"); break
CLUTTER = ["tires_1", "tires_2", "tires_3", "tm_wooden_box_1", "tm_wooden_box_2", "tm_wooden_military_box_1", "benzin_barrel_1", "pallets_2"]
BINS = ["trashbox_1a", "trashbox_1b", "trashbox_1c"]
road_lines = [LineString(curves[s["id"]]) for s in L["spines"] if s["kind"] == "road" and s["id"] in curves]
from shapely.strtree import STRtree
rtree = STRtree(road_lines)
for b in base_b:
    ps = BP[b["id"]]
    if not ps or b["type"].startswith(("bridge", "tm_bld_lvl6")): continue
    g = max(ps, key=lambda q: q.area)
    if g.geom_type == "MultiPolygon": g = max(g.geoms, key=lambda q: q.area)       # stock footprints can come apart (27 Nov, 8th_mission)
    ctr = g.centroid
    near = road_lines[int(rtree.nearest(ctr))] if road_lines else None
    work = any(k in b["type"] for k in ("nasa", "ind", "autoshop", "storage", "garage", "hangar", "factory"))
    if rng.random() < (0.5 if work else 0.3):                           # a bin on the road side of the building
        tgt = near.interpolate(near.project(ctr)) if near else ctr
        e = g.exterior.interpolate(g.exterior.project(tgt)); vx, vy = tgt.x - e.x, tgt.y - e.y; l_ = math.hypot(vx, vy) or 1
        x, y = e.x + vx / l_ * 1.5, e.y + vy / l_ * 1.5
        if free(PROP_BLOCK, x, y) and pfar(x, y, 2): place(rng.choice(BINS), x, y, math.degrees(math.atan2(vy, vx)), "bin"); cnt("bin")
    if work and rng.random() < 0.6:                                     # a small heap of crates, tyres and barrels against a wall
        e = g.exterior.interpolate(rng.uniform(0, g.exterior.length)); vx, vy = e.x - ctr.x, e.y - ctr.y; l_ = math.hypot(vx, vy) or 1
        bx, by = e.x + vx / l_ * 2.0, e.y + vy / l_ * 2.0
        for _ in range(rng.randint(3, 6)):
            x, y = bx + rng.uniform(-2.5, 2.5), by + rng.uniform(-2.5, 2.5)
            if free(PROP_BLOCK, x, y) and pfar(x, y, 1.3): place(rng.choice(CLUTTER), x, y, rng.uniform(0, 360), "clutter"); cnt("clutter")
for s in L["spines"]:                                                   # benches by walkways
    if s["kind"] != "path" or s["id"] not in curves or s.get("cls") not in (None, "footway"): continue
    ln = LineString(curves[s["id"]]); d_ = rng.uniform(15, 60)
    while d_ < ln.length - 5:
        p = ln.interpolate(d_); q = ln.interpolate(min(d_ + 1, ln.length)); ang = math.atan2(q.y - p.y, q.x - p.x); sd = rng.choice((1, -1))
        x, y = p.x - math.sin(ang) * sd * (s["width_m"] / 2 + 0.9), p.y + math.cos(ang) * sd * (s["width_m"] / 2 + 0.9)
        if free(PROP_BLOCK, x, y) and pfar(x, y, 4): place("bench_8", x, y, math.degrees(ang) + 90, "bench"); cnt("bench")
        d_ += rng.uniform(60, 110)
say("props:", npr)
from collections import Counter
inplay = [b for b in add if p0 <= b["x"] <= p2 and p1 <= b["y"] <= p3]; km2 = (p2 - p0) * (p3 - p1) / 1e6
kc = Counter(b["src"].split(":")[1] for b in inplay)
say(f"in the play area ({km2:.2f} km2): " + ", ".join(f"{k} {v} ({v / km2:.0f}/km2)" for k, v in kc.most_common()))
missing = sorted({b["type"] for b in add if b["type"] not in OFFS})
if missing: say("types without a footprint (check names):", missing)
L["buildings"] += add
if not A.dry: scene.save(L, A.layout); say(f"written {A.layout}: {len(add)} decor items")
