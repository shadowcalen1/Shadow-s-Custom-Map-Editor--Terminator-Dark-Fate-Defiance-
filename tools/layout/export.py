"""export.py <scene.json> <map.json> <base_build_dir> <out_dir> - write the map's spawn files from the vector layout
(📄5.2b). Heights, VIAL and the bridge come from <base_build_dir> (later: from the IslandGen pass); the texture mask is
painted from the vectors at the mask's own resolution (2 cells per metre) with anti-aliased edges, rendered at
4 px/m and box-filtered; the building records come from the layout.
  roads, paths   spines, buffered to width_m, one texture layer per material (spine `material`, else its class's in
                 road_classes.json); major classes win where roads overlap, roads win over paths
  lots    zones kind=lot, minus the roads (an inset_from_road_m rule widens that cut)
Base ground layers are the slope rules of make_terrain."""
import sys, os, json, math, struct, zlib, shutil, gc, numpy as np
from scipy import ndimage
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
ROOT_MB = os.path.dirname(os.path.dirname(HERE))           # MapBuild: map config paths are relative to it
import scene, swsio, landio, footprints as FP
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
scp, mp, base, out = sys.argv[1:5]; os.makedirs(out, exist_ok=True)
sc = scene.load(scp); cfg = json.load(open(mp)); name = cfg["name"]; S = sc["size_m"]; SS = 4   # supersampling px per metre
def say(*a): print(*a, flush=True)
d = open(os.path.join(base, name + ".land"), "rb").read()
_, hm, H = landio.read_height(d); zg = H.astype(np.float64)
V = np.frombuffer(d[d.find(b"VIAL") + 4:], np.uint8)[:S * S].reshape(S, S).copy()
# --- play area and camera limits from the layout (editor Gameplay › Play area / Camera limits, 📄5.2f; .limits format 📄2e) ---
_limp = os.path.join(base, name + ".limits")
LIM0 = list(struct.unpack("<16f", open(_limp, "rb").read())) if os.path.exists(_limp) else None
PLAY = [float(v) for v in (sc.get("play") or (LIM0[1:5] if LIM0 else [0, 0, S, S]))]
_ci = float(cfg.get("camera_inset_m", 50))
CAMR = [float(v) for v in (sc.get("camera") or [PLAY[0] + _ci, PLAY[1] + _ci, PLAY[2] - _ci, PLAY[3] - _ci])]
OUT_V = int(cfg.get("vial", {}).get("outside_play", 30))
_yy, _xx = np.ogrid[0:S, 0:S]
def _outside(r): return (_xx < r[0]) | (_xx >= r[2]) | (_yy < r[1]) | (_yy >= r[3])
_on = _outside(PLAY)
if LIM0: V[(V == OUT_V) & _outside(LIM0[1:5]) & ~_on] = 0      # ground the old play area closed but the new one opens
V[_on] = OUT_V; del _on
say(f"play area {[round(v) for v in PLAY]}, camera {[round(v) for v in CAMR]}")
# --- vector layers, supersampled ---
def raster(geoms):
    im = Image.new("L", (S * SS, S * SS), 0); dr = ImageDraw.Draw(im)
    def _polys(g):                                                     # any geometry -> its polygons (a clip can leave a collection)
        if g.geom_type == "Polygon": return [g]
        return [q for x in getattr(g, "geoms", []) for q in _polys(x)]
    for g in geoms:
        for p in _polys(g):
            if p.is_empty: continue
            dr.polygon([(x * SS, y * SS) for x, y in p.exterior.coords], fill=255)
            for h in p.interiors: dr.polygon([(x * SS, y * SS) for x, y in h.coords], fill=0)
    a = np.asarray(im, np.float32) / 255; del im
    return a.reshape(S * 2, SS // 2, S * 2, SS // 2).mean((1, 3))   # -> 2 cells per metre, rows = game y (south first)
import street; street.apply(sc, say)                                  # roads with their own street settings: sidewalks, lights, kerbs (street.py)
for p in sc["spines"]:                                                 # curves: the same Catmull-Rom the editor draws
    if p["kind"] in ("road", "path") and len(p["pts"]) >= 2: p["pts"] = scene.sample(p["pts"], p.get("smooth", True), hd=p.get("hd"))
road_g = [LineString(p["pts"]).buffer(p["width_m"] / 2, cap_style=1, join_style=1) for p in sc["spines"] if p["kind"] == "road" and len(p["pts"]) >= 2]
roads = unary_union(road_g) if road_g else Polygon()
RC = json.load(open(os.path.join(HERE, "road_classes.json"))); RANK = {c["cls"]: i for i, c in enumerate(RC["classes"])}; CLS = {c["cls"]: c for c in RC["classes"]}
# how each road meets each lot (user, 14 Nov: through / driveway / edge; lotroads.py, road `lot_mode` overrides). Open edges only
# on roads of <= 2 lanes: lots along arterials keep their verge and are reached by driveways.
import lotroads
LR = {}
for lid_, lst_ in lotroads.classify(sc).items():
    keep_ = [(i, m, sb) for i, m, sb in lst_ if not (m == "edge" and not sc["spines"][i].get("lot_mode")
             and (sc["spines"][i].get("lanes") or CLS.get(sc["spines"][i].get("cls"), {}).get("lanes") or 2) > 2)]
    if keep_: LR[lid_] = keep_
LOTPOLY = {z["id"]: Polygon(z["pts"]).buffer(0) for z in sc["zones"] if z["kind"] == "lot" and len(z["pts"]) >= 3}
NOMARK = {}                                       # road id -> lots its markings stop at (through roads and driveways)
for lid_, lst_ in LR.items():
    for i, m, sb in lst_:
        if m in ("through", "driveway"): NOMARK.setdefault(sc["spines"][i]["id"], []).append(LOTPOLY[lid_])
from collections import Counter as _C
say("lots and roads:", dict(_C(m + ("/" + sb if sb else "") for v in LR.values() for _, m, sb in v)), f"over {len(LR)} lots")
RMAT = cfg.get("road_materials") or {}                                     # the biome's surfaces (snow, wet, damaged asphalt; 15 Dec)
def material(p): return RMAT.get(_material(p), _material(p))
def _material(p):
    if p.get("material"): return p["material"]
    c = CLS.get(p.get("cls"))
    if c: return c["material"]
    if p["kind"] == "path": return CLS["footway"]["material"]
    return "road_gravel_1" if p.get("surface") == "gravel" else "asphalt_1_bright"
groups = {}                                                             # (kind, material) -> [geoms], with the best class rank
for p in sc["spines"]:
    if p["kind"] not in ("road", "path") or len(p["pts"]) < 2: continue
    k = (p["kind"], material(p)); g = groups.setdefault(k, [999, []])
    g[0] = min(g[0], RANK.get(p.get("cls"), 50)); g[1].append(LineString(p["pts"]).buffer(p["width_m"] / 2, cap_style=1, join_style=1 if p["kind"] == "road" else 2))
order = sorted(groups, key=lambda k: (k[0] != "road", groups[k][0]))       # roads before paths, major classes first
vecs = [(k, raster(groups[k][1])) for k in order]; say("roads and paths painted:", ", ".join(f"{k[1]} ({len(groups[k][1])})" for k in order))
# a stock map's own road paint kept as it was (map config `fixed_roads`, New map from an existing map, 📄5.2f): below the
# editor's roads and paths, above lots and ground. Stored at 2 cells per metre as uint8 weights per material.
FR = cfg.get("fixed_roads") or {}
if FR.get("paint") and os.path.exists(os.path.join(ROOT_MB, FR["paint"])) and not cfg.get("ground_original"):   # with the original ground kept, its road layers are in it
    _fr = np.load(os.path.join(ROOT_MB, FR["paint"]))
    for _m in _fr.files:
        _a = _fr[_m].astype(np.float32) / 255
        if _a.shape[0] != 2 * S: _a = ndimage.zoom(_a, 2 * S / _a.shape[0], order=1)[:2 * S, :2 * S]
        order.append(("road", _m)); vecs.append((("road", _m), _a))
    say("kept road paint from the original map:", ", ".join(_fr.files))
lot_g = []; LOT_FILL_M = 3.0                     # a lot fills gaps under 2 x 3 m to the roads it belongs to (user, 14 Nov)
for z in sc["zones"]:
    if z["kind"] != "lot" or len(z["pts"]) < 3 or z.get("material"): continue
    g = Polygon(z["pts"]).buffer(0); ins = z.get("rules", {}).get("inset_from_road_m", 0.0)
    own = {i for i, _, _ in LR.get(z["id"], [])}
    if own:                                   # the inset only applies against roads the lot does not belong to
        rel = unary_union([LineString(sc["spines"][i]["pts"]).buffer(sc["spines"][i]["width_m"] / 2, cap_style=1, join_style=1) for i in own])
        oth = [LineString(p_["pts"]).buffer(p_["width_m"] / 2, cap_style=1, join_style=1) for j_, p_ in enumerate(sc["spines"])
               if p_["kind"] == "road" and len(p_["pts"]) >= 2 and j_ not in own and LineString(p_["pts"]).distance(g) < p_["width_m"] / 2 + ins + 1]
        gf = g.union(rel).buffer(LOT_FILL_M, join_style=2).buffer(-LOT_FILL_M, join_style=2).intersection(g.buffer(LOT_FILL_M + 0.5)).union(g)   # close gaps up to
        lot_g.append(gf.difference(rel).difference(unary_union(oth).buffer(ins) if oth else Polygon()))                                         # 2 x LOT_FILL_M to its own roads
    else:
        lot_g.append(g.difference(roads.buffer(ins) if ins else roads))
lots = raster(lot_g); say("lots painted")
mz = {}                                                                 # zones with their own material (sports field, track, plaza): smaller ones win
for z in sc["zones"]:
    if not z.get("material") or len(z["pts"]) < 3: continue
    g = Polygon(z["pts"]).buffer(0); e = mz.setdefault(z["material"], [1e18, []]); e[0] = min(e[0], g.area); e[1].append(g)
zorder = sorted(mz, key=lambda m: mz[m][0]); zvecs = [(m, raster(mz[m][1])) for m in zorder]
if zvecs: say("material zones painted:", ", ".join(f"{m} ({len(mz[m][1])})" for m in zorder))
guide = None
if cfg.get("guide_outlines") and cfg.get("paint_guide", True):                                       # the real buildings' outlines, 2 m strokes, while the layout is worked on
    s_ = cfg["scale"]; h_ = S / s_ / 2; x0_, rS_ = cfg["terrain_centre_crop"][0] - h_, cfg["terrain_centre_crop"][1] + h_; R_ = os.path.join(os.path.dirname(HERE), "..")
    gl = []
    for fj in cfg["guide_outlines"]:
        for f in json.load(open(os.path.join(R_, fj)))["features"]:
            if f.get("closed") and "building" in f["tags"] and len(f["pts"]) >= 3:
                ring = [((x - x0_) * s_, (rS_ - r) * s_) for x, r in f["pts"]]; gl.append(LineString(ring + [ring[0]]).buffer(1.0))
    guide = raster(gl); say("guide outlines painted")
# --- base ground from slope (as make_terrain), upsampled to the mask grid ---
def ss_(a, lo, hi): t = np.clip((a - lo) / (hi - lo), 0, 1); return t * t * (3 - 2 * t)
gy, gx = np.gradient(zg); slope = np.degrees(np.arctan(np.hypot(gx, gy)))[:S, :S]
rock = ss_(slope, 30, 40); stony = ss_(slope, 14, 24) * (1 - rock)
rel = (zg[:S, :S] - zg.min()) / max(zg.max() - zg.min(), 1e-6); low = ss_(-rel, -0.25, -0.1) * (1 - rock - stony)
grass = 1 - rock - stony - low
up = lambda a: ndimage.zoom(a.astype(np.float32), 2, order=1)
Wl = [up(grass), up(low), up(stony), up(rock)]
GM = cfg.get("ground_mix")                                             # Nueva Tortuga style (📄2b): outside the built-up area the flat ground is a
if GM:                                                                 # noise mix of grass tiles with bare patches; .grass instances follow the grass tiles
    im_ = Image.new("1", (S, S)); dr_ = ImageDraw.Draw(im_)
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try:
            for q in scene.building_polys(b):
                q = q if isinstance(q, Polygon) else Polygon(q)
                if q.is_valid: dr_.polygon(list(q.exterior.coords), fill=1)
        except Exception: pass
    for z in sc["zones"]:
        if len(z["pts"]) >= 3: dr_.polygon([tuple(v) for v in z["pts"]], fill=1)
    dcity = ndimage.distance_transform_edt(~np.asarray(im_, bool)); del im_
    c0, c1 = GM.get("city_m", [25, 50]); out_ = ss_(dcity, c0, c1).astype(np.float32); del dcity
    np.save(os.path.join(out, name + ".outside.npy"), out_)
    rs_ = np.random.default_rng(GM.get("seed", 11)); sig = GM.get("noise_m", 40) / 2
    def field(): f_ = ndimage.gaussian_filter(rs_.standard_normal((S, S)).astype(np.float32), sig); return (f_ - f_.mean()) / f_.std()
    n1, n2 = field(), field(); mix = GM["outside"]                      # {tile: share}; first = base, the others are patches by noise
    tiles = list(mix); extra = []; rest = np.ones((S, S), np.float32)
    if GM.get("mode") == "blend":                                       # Tortuga measured: soft, brush-like blends, density varying at ~10 m
        wg = ss_(n1, -GM.get("spread", 1.6) + GM.get("bias", 0.0), GM.get("spread", 1.6) + GM.get("bias", 0.0))   # grass share 0..1, near uniform
        g1 = wg * ss_(n2, 0.4, 1.8)                                      # lusher grass_1 where the second field is high
        rest = wg - g1; extra = [g1, 1 - wg]                             # tiles: [grass base, lush grass, bare soil]
    else:
        from scipy.stats import norm as _n
        for k_, (t_, sh) in enumerate(list(mix.items())[1:]):
            thr = float(_n.ppf(1 - sh)); f_ = n1 if k_ == 0 else n2
            w_ = ss_(f_, thr - 0.25, thr + 0.25) * rest; rest = rest - w_; extra.append(w_)
    gin = grass * (1 - out_); gout = grass * out_
    TW = GM.get("town")                                                 # Chihuahua south (📄2b): yards are soft blends of grass tiles and bare gravel/soil
    if TW:
        sig = TW.get("noise_m", 10) / 2; n3, n4 = field(), field()
        tg = ss_(n3, -TW.get("spread", 1.6) + TW.get("bias", 0.0), TW.get("spread", 1.6) + TW.get("bias", 0.0))
        gsh = TW["grass"]; bsh = TW["bare"]; parts = []                 # {tile: share} within grass / within bare, split by the 2nd field
        def split(w_, shares, f_):                                       # soft bands of the noise field, one per tile, by share
            from scipy.stats import norm as _n2
            ks = list(shares); cum = np.cumsum([shares[k] for k in ks]) / sum(shares.values()); below_prev = np.zeros_like(w_); out_l = []
            for i_, k in enumerate(ks):
                if i_ == len(ks) - 1: below = np.ones_like(w_)
                else: t_ = float(_n2.ppf(cum[i_])); below = 1 - ss_(f_, t_ - 0.3, t_ + 0.3)
                out_l.append(w_ * np.clip(below - below_prev, 0, 1)); below_prev = np.maximum(below_prev, below)
            return ks, out_l
        k1, w1 = split(gin * tg, gsh, n4); k2, w2 = split(gin * (1 - tg), bsh, -n4)
        town_tiles = k1 + k2; town_w = w1 + w2; del n3, n4, tg
    Wl = [up(gin) if not TW else up(np.zeros_like(gin)), up(low), up(stony), up(rock), up(gout * rest)] + [up(gout * e_) for e_ in extra]
    cfg["layers"] = cfg["layers"] + ["textures/tiles/" + t_ for t_ in tiles]
    if TW:
        Wl += [up(w_) for w_ in town_w]; cfg["layers"] = cfg["layers"] + ["textures/tiles/" + t_ for t_ in town_tiles]; del town_w
    del n1, n2, extra, gin, gout, rest, out_; gc.collect(); say("ground mix outside the built-up area:", ", ".join(tiles))
# the original map's own ground painting (map config `ground_original`, New map from an existing map; user, 27 Nov 22:58): it
# replaces the biome's ground. Where it has none (land a rescale added), each of its tiles gets its share of the original's flat,
# sloping and steep ground within 60 m of its edge. Roads, paths, lots and zones are painted over it as usual. The game takes 32 tiles at most: the
# original's least used tiles give way first.
GO = cfg.get("ground_original"); GPAR = []
if GO and os.path.exists(os.path.join(ROOT_MB, GO)):
    _g = np.load(os.path.join(ROOT_MB, GO)); _keys = sorted(k for k in _g.files if k.startswith("L")); _lay = [tuple(x) for x in _g["_layers"]]
    def _fit(a):
        a = a.astype(np.float32) / 255
        return a if a.shape[0] == 2 * S else ndimage.zoom(a, 2 * S / a.shape[0], order=1)[:2 * S, :2 * S]
    _room = 32 - (len(order) + len(zorder) + 1 + (1 if guide is not None else 0))
    _idx = list(range(len(_keys)))
    if len(_idx) > _room:
        _use = sorted(_idx, key=lambda i: -float(_g[_keys[i]].mean()))
        say(f"ground: {len(_idx)} original layers + {32 - _room} for roads and lots is over the game's 32: left out", ", ".join(_lay[i][0].split("/")[-1] for i in _use[_room:]))
        _idx = sorted(_use[:max(1, _room)])
    cov = _fit(_g["_coverage"]) if "_coverage" in _g.files else np.ones((2 * S, 2 * S), np.float32)
    _new = cov < 0.99
    if _new.any():
        _st, _rk = up(stony), up(rock); _fl = np.clip(1 - _st - _rk, 0, 1)
        _bare = _g[_keys[0]] >= 250 if _keys else np.zeros(cov.shape, bool)       # cells left at the first layer: unpainted in the original (stock maps' margins)
        if _bare.shape[0] != 2 * S: _bare = ndimage.zoom(_bare.astype(np.uint8), 2 * S / _bare.shape[0], order=0)[:2 * S, :2 * S] > 0
        _dn = ndimage.distance_transform_edt(~(_new | _bare))
        _have = (~_new) & (~_bare) & (_dn < 240) if ((~_new) & (~_bare) & (_dn < 240)).sum() > 5000 else (~_new) & (~_bare)   # painted ground near the edge (120 m)
        if _have.sum() < 1000: _have = ~_new
        _new = _new | _bare; cov = np.where(_bare, 0.0, cov).astype(np.float32)   # the original's unpainted margin is painted like the new ground
        _cls = [(_fl, {}), (_st, {}), (_rk, {})]
        for i in _idx:
            a = _fit(_g[_keys[i]])
            for c_, m_ in _cls: den = float((c_ * _have).sum()); m_[i] = float((a * c_ * _have).sum()) / den if den > 1 else float(a[_have].mean())
            del a
    if _new.any():                                                     # new ground: each class's 4 main tiles in soft noise patches by their
        from scipy.stats import norm as _nm                             # share (a uniform blend of many tiles looks muddy in the game)
        _f = ndimage.gaussian_filter(np.random.default_rng(5).standard_normal((S, S)).astype(np.float32), 8.0); _f = up((_f - _f.mean()) / _f.std())
        _pw = {i: np.zeros((2 * S, 2 * S), np.float32) for i in _idx}
        for c_, m_ in _cls:
            top = sorted(_idx, key=lambda i: -m_[i])[:4]; tot_ = sum(m_[i] for i in top) or 1.0; cum = 0.0; prev = np.zeros_like(_f)
            for n_, i in enumerate(top):
                cum += m_[i] / tot_
                below = np.ones_like(_f) if n_ == len(top) - 1 else 1 - np.clip((_f - (float(_nm.ppf(min(cum, 0.999))) - 0.3)) / 0.6, 0, 1)
                _pw[i] += c_ * np.clip(below - prev, 0, 1); prev = np.maximum(prev, below)
        del _f
    Wl = []
    for i in _idx:
        a = _fit(_g[_keys[i]])
        if _new.any(): a = a * cov + (1 - cov) * _pw.pop(i)
        Wl.append(a.astype(np.float16)); del a                   # half precision: a 2,048 m map's 30 layers would not fit in memory as floats
    cfg["layers"] = [_lay[i][0] for i in _idx]; GPAR = [bytes.fromhex(_lay[i][1]) for i in _idx]; gc.collect()
    say(f"ground: the original map's painting, {len(_idx)} layers" + (f"; {float(_new.mean()) * 100:.0f} % new ground painted from its mix by slope" if _new.any() else ""))
# priority: road > path > lot > ground (each covers what is under it, soft edges kept)
cover = np.zeros_like(Wl[0]); vec = []
PAV = (np.maximum.reduce([v for _, v in vecs] + [v for _, v in zvecs] + [lots]).reshape(S, 2, S, 2).max((1, 3)) > 0.5)
_rv = [v for k, v in vecs if k[0] == "road"]
RMASK = (np.maximum.reduce(_rv).reshape(S, 2, S, 2).mean((1, 3)).astype(np.float32) if _rv else np.zeros((S, S), np.float32))   # a new map may have no roads yet (📄5.2f)
src = [v for _, v in vecs] + [v for _, v in zvecs] + [lots] + ([guide] if guide is not None else []); HAS_GUIDE = guide is not None; LMASK = lots.reshape(S, 2, S, 2).mean((1, 3)).astype(np.float32); vecs = zvecs = None; lots = guide = None; gc.collect()
for j in range(len(src)):
    a = src[j]; src[j] = None
    w = np.clip(a, 0, 1) * (1 - cover); vec.append(w); cover = cover + w
_inv = 1 - cover                                                      # in place, one layer at a time (memory)
for i_ in range(len(Wl)): Wl[i_] = (Wl[i_] * _inv).astype(np.float16)
Wl = Wl + vec; del _inv
layers = cfg["layers"] + ["textures/tiles/" + k[1] for k in order] + ["textures/tiles/" + m for m in zorder] + [cfg.get("lot_layer", "textures/tiles/" + RMAT.get(RC.get("parking", {}).get("lot_material", "parking_2"), RC.get("parking", {}).get("lot_material", "parking_2")))] + ([cfg.get("guide_layer", "textures/tiles/rubble_6_red")] if HAS_GUIDE else [])
del vec, src, a; gc.collect()                                     # normalise layer by layer (a float stack of 15 layers ran out of memory)
tot = np.zeros(Wl[0].shape, np.float32)
for w in Wl: tot += w
np.maximum(tot, 1e-6, out=tot); U = []
for i in range(len(Wl)):
    w = Wl[i].astype(np.float32); Wl[i] = None; w /= tot; w *= 255; U.append(np.round(w).astype(np.uint8)); del w
del tot, Wl; gc.collect()
W8 = np.stack(U, -1); del U; gc.collect(); W8[..., 0] += (255 - W8.sum(-1, dtype=np.int32)).astype(np.uint8)
ng = (len(layers) + 3) // 4
tm = bytearray(b"TMSK" + struct.pack("<IIB", 2 * S, ng << 8 | len(layers), 0))
for gi in range(ng):
    g = np.zeros((2 * S, 2 * S, 4), np.uint8); part = W8[..., gi * 4:gi * 4 + 4]; g[..., :part.shape[-1]] = part
    c0 = zlib.compress(g.tobytes(), 1); tm += struct.pack("<I", len(c0)) + c0
la = bytearray(b"LAYR\x01" + struct.pack("<I", len(layers)))
for i_, p in enumerate(layers): la += p.encode() + b"\0" + (GPAR[i_] if i_ < len(GPAR) and len(GPAR[i_]) == 13 else bytes(13))   # the original map's layer settings where kept
# VIAL: paved ground is passable
pav = PAV
V[pav & (V != 30)] = 0
for p in [q for q in sc["spines"] if q["kind"] == "bridge" and len(q["pts"]) >= 2 and q.get("top_m")]:   # ground just under the deck: closed to
    g = LineString(p["pts"]).buffer(p.get("width_m", 18) / 2 + 1.0, cap_style=2)                       # everyone (stock maps mark the trench under
    im_ = Image.new("1", (S, S)); ImageDraw.Draw(im_).polygon(list(g.exterior.coords), fill=1)           # bridges with 30, 📄2b), so infantry stop
    under = np.asarray(im_, bool)                                                                         # pathing over the slope below the deck
    (ax_, ay_), (bx_, by_) = p["pts"][0], p["pts"][-1]; L_ = math.hypot(bx_ - ax_, by_ - ay_); ta_, tb_ = p.get("top_ends_m", [p["top_m"], p["top_m"]])
    yy_, xx_ = np.mgrid[0:S, 0:S]; t_ = np.clip(((xx_ - ax_) * (bx_ - ax_) + (yy_ - ay_) * (by_ - ay_)) / L_ ** 2, 0, 1); clr = ta_ + (tb_ - ta_) * t_ - zg[:S, :S]; del yy_, xx_, t_
    blk = under & (clr > 1.0) & (clr < 6.0) & ~pav; V[blk] = 30; say(f"VIAL: {int(blk.sum())} m2 under {p['id']} closed (1-6 m below the deck)")
i_h = d.find(b"HGHT"); n_h = struct.unpack_from("<I", d, i_h + 4)[0]
land = d[:i_h + 8 + n_h] + bytes(tm) + bytes(la) + b"VIAL" + V.tobytes()
open(os.path.join(out, name + ".land"), "wb").write(land); say(f"wrote .land ({len(layers)} layers, mask {2*S} px, anti-aliased)")
# --- building records from the layout; landscape and bridge records from the base build ---
_, brecs = swsio.read(os.path.join(base, name + ".sws"))
bspines = [p for p in sc["spines"] if p["kind"] == "bridge" and len(p["pts"]) >= 2]
brecs = [r for r in brecs if swsio.get(r, "script_id") not in ("$spline_point#1", "$spline_decal#1", "$fence#1")]   # markings are regenerated below
keep = [r for r in brecs if "buildings.txt#" not in str(swsio.get(r, "script_id")) or (str(swsio.get(r, "script_id")).split("#")[-1].startswith("bridge") and not bspines)]
eid = 80000001; recs = list(keep)
def rec_quat(th, a):
    """record orientation for yaw th (radians, along +x of the placement frame) and a rise of `a` radians towards +x.
    Standard quaternion of Rz(th)Ry(-a), mapped to the record by the map's `tilt_quat` convention (📄2b: yaw alone is
    [sin(-th/2), 0, 0, cos(-th/2)]; which record slots hold the two tilt axes is inferred from stock maps, to confirm in game)."""
    cz, sz, cy, sy = math.cos(th / 2), math.sin(th / 2), math.cos(-a / 2), math.sin(-a / 2)
    w, x, y, z = cz * cy, -sz * sy, cz * sy, sz * cy
    conv = cfg.get("bridge", {}).get("tilt_quat", "z,y,x,w;-1,1,-1"); order, sg = conv.split(";"); sg = [float(v) for v in sg.split(",")]
    std = dict(w=w, x=x * sg[0], y=y * sg[1], z=z * sg[2])                     # record slot k holds std[order[k]] (the signs undo the test's flips)
    return [std[k] for k in order.split(",")]
import bridge_ends; WALLS_ = bridge_ends.wall_ends(sc)
for p in bspines:                                                        # deck pieces at their exact length, centred on the spine; sloped between its two end heights
    if p.get("model"):                                                   # 21 Nov: a whole stock overpass (Oklahoma's bridge_8lvl_1_3): one record, base = deck top - model top
        md_ = cfg["bridge"]["models"][p["model"]]; (ax, ay), (bx, by) = p["pts"][0], p["pts"][-1]; th = math.atan2(by - ay, bx - ax)
        tz_ = p.get("top_m") or p.get("top_ends_m", [0])[0]
        recs.append([["script_id", 2, "scripts/species/buildings.txt#" + p["model"]], ["position", 5, [(ax + bx) / 2, (ay + by) / 2, tz_ - md_["top_m"]]], ["entity_id", 0, eid],
                     ["orientation", 7, rec_quat(th, 0.0)], ["spawnName", 2, name], ["team", 2, "player"], ["squad_id", 0, eid + 500000],
                     ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
        say(f"bridge {p['id']} ({p.get('name', '')}): model {p['model']}, deck {tz_:.2f}, base {tz_ - md_['top_m']:.2f}"); continue
    ch = cfg.get("bridge", {}).get("chain", {}); typ = p.get("piece", ch.get("type"))
    pp = cfg.get("bridge", {}).get("pieces", {}).get(typ, {})
    pitch = pp.get("pitch_m", p.get("pitch_m", ch.get("pitch_m", 24.7))); ptop = pp.get("plate_top_m", ch.get("plate_top_m", 2.2))
    cxo, cyo = pp.get("centre_x_m", ch.get("centre_x_m", 0)), pp.get("centre_y_m", 0.0); rails_on = pp.get("rails", ch.get("rails", True))
    (ax, ay), (bx, by) = p["pts"][0], p["pts"][-1]; Lb = math.hypot(bx - ax, by - ay); th = math.atan2(by - ay, bx - ax)
    top = p.get("top_m") or float(ndimage.map_coordinates(zg, [[(ay + by) / 2], [(ax + bx) / 2]], order=1)[0]) + 6
    ta, tb = p.get("top_ends_m", [top, top])
    if not cfg.get("bridge", {}).get("allow_tilt"):                        # 📄2b: a record tilted off the vertical crashes the editor (12 Nov, again 20 Nov)
        if abs(tb - ta) > 0.05: say(f"bridge {p['id']}: ends {ta:.2f}/{tb:.2f} differ but tilting is off; laid level at {max(ta, tb):.2f}")
        ta = tb = max(ta, tb)
    alpha = math.atan2(tb - ta, Lb)
    n = max(1, int(math.ceil(Lb / pitch - 0.15))); span = n * pitch; s0 = (Lb - span) / 2     # whole pieces; any overshoot is buried in the abutments
    q = rec_quat(th, alpha)
    nrows = int(p.get("rows", 1)); mw_ = pp.get("mesh_width_m", 19.9)
    for i, r_ in [(i, r_) for r_ in range(nrows) for i in range(n)]:        # rows: decks side by side (twin overpasses, user 21 Nov)
        lr_ = (r_ - (nrows - 1) / 2) * mw_
        sc_ = s0 + (i + 0.5) * pitch; f = sc_ / Lb; cx_, cy_ = ax + (bx - ax) * f - lr_ * math.sin(th), ay + (by - ay) * f + lr_ * math.cos(th)
        zt = ta + (tb - ta) * f
        ox, oy = cxo * math.cos(th) - cyo * math.sin(th), cxo * math.sin(th) + cyo * math.cos(th)   # mesh centre offset (📄2b: origin = centre + R(th)(off))
        recs.append([["script_id", 2, "scripts/species/buildings.txt#" + typ], ["position", 5, [cx_ + ox, cy_ + oy, zt - ptop * math.cos(alpha)]], ["entity_id", 0, eid],
                     ["orientation", 7, q], ["spawnName", 2, name], ["team", 2, "player"], ["squad_id", 0, eid + 500000],
                     ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
        for side, rail in ((1, ch.get("rail_types", ["bridge_fence_8lvl_1", "bridge_fence_8lvl_2"])[i % 2]), (-1, ch.get("rail_types", ["bridge_fence_8lvl_1", "bridge_fence_8lvl_2"])[(i + 1) % 2])):
            if not rails_on: break                                             # railings on both deck edges, as on the stock Bridges map (5a)
            if (side > 0 and r_ != nrows - 1) or (side < 0 and r_ != 0): continue   # outer edges only
            off = pp.get("rail_offset_m", ch.get("rail_offset_m", 9.85)); nx_, ny_ = -math.sin(th), math.cos(th); rx, ry = cx_ + side * nx_ * off, cy_ + side * ny_ * off
            qr = q if side > 0 else rec_quat(th + math.pi, -alpha)              # the far side is turned 180 deg so its face looks outwards
            recs.append([["script_id", 2, "scripts/species/buildings.txt#" + rail], ["position", 5, [rx, ry, zt]], ["entity_id", 0, eid],
                         ["orientation", 7, qr], ["spawnName", 2, name], ["team", 2, "player"], ["squad_id", 0, eid + 500000],
                         ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
    AB = cfg.get("bridge", {}).get("abutment")                                # abutment walls where a road runs under the deck end (bridge_ends.py)
    nw_ = 0
    if AB:
        for k_, wall_ in enumerate(WALLS_.get(p["id"], [False, False])):
            if not wall_: continue
            sg_ = 1 if k_ == 0 else -1; t_edge = None
            for t_ in np.arange(2.0, 40.0, 0.5):                               # the pad edge: where the graded ground falls 3 m below the deck
                tq = t_ if k_ == 0 else Lb - t_; zq = ta + (tb - ta) * tq / Lb
                if zq - float(ndimage.map_coordinates(zg, [[ay + (by - ay) * tq / Lb], [ax + (bx - ax) * tq / Lb]], order=1)[0]) > 3: t_edge = t_; break
            if t_edge is None: continue
            tc = t_edge - AB["thick_m"] / 2; tq = tc if k_ == 0 else Lb - tc; zq = ta + (tb - ta) * tq / Lb
            low = min(float(ndimage.map_coordinates(zg, [[ay + (by - ay) * (tq + sg_ * d_) / Lb], [ax + (bx - ax) * (tq + sg_ * d_) / Lb]], order=1)[0]) for d_ in (3, 5, 8))
            wm_ = pp.get("mesh_width_m", 19.9) * int(p.get("rows", 1)); nacross = max(1, int(math.ceil(wm_ / AB["width_m"] - 0.05)))
            lats = [0.0] if nacross == 1 else list(np.linspace(-(wm_ - AB["width_m"]) / 2, (wm_ - AB["width_m"]) / 2, nacross))
            ztop = zq - 2.3; rows = max(1, int(math.ceil((ztop - low + 0.5) / AB["height_m"])))
            qa = rec_quat(th, 0.0)
            for r_ in range(rows):
                for lat in lats:
                    wx, wy = ax + (bx - ax) * tq / Lb - lat * math.sin(th), ay + (by - ay) * tq / Lb + lat * math.cos(th)
                    ox, oy = AB["centre"][0] * math.cos(th) - AB["centre"][1] * math.sin(th), AB["centre"][0] * math.sin(th) + AB["centre"][1] * math.cos(th)
                    recs.append([["script_id", 2, "scripts/species/buildings.txt#" + AB["type"]], ["position", 5, [wx + ox, wy + oy, ztop - AB["height_m"] * (r_ + 1)]], ["entity_id", 0, eid],
                                 ["orientation", 7, qa], ["spawnName", 2, name], ["team", 2, "player"], ["squad_id", 0, eid + 500000],
                                 ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1; nw_ += 1
    say(f"bridge {p['id']} ({p.get('name', '')}): {nw_} abutment blocks")
    say(f"bridge {p['id']} ({p.get('name', '')}): {n} x {typ} ({span:.0f} m) over {Lb:.0f} m, ends {ta:.2f} -> {tb:.2f} (slope {math.degrees(alpha):.2f} deg)" + (", railings" if rails_on else ""))
# --- river: a $river spline down the centre of the map's river (map config `river`; Chattanooga, 19 Nov; 📄2b water) ---
RV = cfg.get("river")
if RV:
    R_ = os.path.join(os.path.dirname(os.path.dirname(HERE)))
    PJ = lambda q: q if os.path.isabs(q) else os.path.join(R_, q)
    Wc = np.load(PJ(RV["water_mask"])); info = json.load(open(PJ(RV["info"]))); bj = json.load(open(os.path.join(base, name + ".build.json")))
    s_ = cfg["scale"]; half_ = cfg["terrain_m"] / s_ / 2; ccx, ccr = cfg["terrain_centre_crop"]; gx_ = np.arange(S + 1)
    GY, GX = np.meshgrid(gx_, gx_, indexing="ij")
    Wg = ndimage.map_coordinates(Wc.astype(np.float32), [ccr + half_ - GY / s_, ccx - half_ + GX / s_], order=0, mode="constant", cval=0) > 0.5; del GY, GX
    np.save(os.path.join(out, name + ".water.npy"), Wg)
    zsurf = (info["surface_z"] - bj["zmin_real"]) * s_ + cfg["base_height_m"]
    STEP = RV.get("point_step_m", 50); MARGIN = RV.get("width_margin_m", 30); cen = []
    for x in range(0, S + 1, STEP):
        col = Wg[:, x]; ys = np.nonzero(col)[0]
        if len(ys) < 20: continue
        runs = np.split(ys, np.nonzero(np.diff(ys) > 1)[0] + 1); runs = [r_ for r_ in runs if len(r_) >= 30]
        if not runs: continue
        lo_, hi_ = runs[0][0], runs[-1][-1]; cen.append([float(x), (lo_ + hi_) / 2, hi_ - lo_ + MARGIN])
    cen = np.array(cen); cen[1:-1, 1:] = (cen[:-2, 1:] + 2 * cen[1:-1, 1:] + cen[2:, 1:]) / 4
    # 20 Nov: points outside the terrain crashed the editor (access violation, nothing logged); Austin's river starts 15 m inside
    # its map edge. The ends are moved to 2 m inside the map, along the river's direction.
    if len(cen) >= 2 and cen[-1][0] < S - 2:                                   # one more point 2 m inside the east edge, on the river's line
        k_ = (S - 2 - cen[-1][0]) / (cen[-1][0] - cen[-2][0]); cen = np.vstack([cen, [S - 2, cen[-1][1] + (cen[-1][1] - cen[-2][1]) * k_, cen[-1][2]]])
    cen[:, 0] = np.clip(cen[:, 0], 2, S - 2); cen[:, 1] = np.clip(cen[:, 1], 2, S - 2)
    tsw = swsio.read(PJ(RV["template_sws"]))[1]
    rtpl = [r_ for r_ in tsw if str(swsio.get(r_, "script_id")) == "$river#1" and swsio.get(r_, "entity_id") == RV["template_river_id"]][0]
    rid = 70000001; rrec = [list(f_) for f_ in rtpl]
    for f_ in rrec:
        if f_[0] == "entity_id": f_[2] = rid
        if f_[0] == "spawnName": f_[2] = name
    recs.append(rrec); pid0 = 70000100; NONE = 4294967295
    for i, (x, y, w) in enumerate(cen):
        nx_ = cen[min(i + 1, len(cen) - 1)]; pv = cen[max(i - 1, 0)]; th = math.atan2(nx_[1] - pv[1], nx_[0] - pv[0]); yq = -th
        recs.append([["script_id", 2, "$river_point#1"], ["position", 5, [x, y, zsurf]], ["entity_id", 0, pid0 + i],
                     ["orientation", 7, [math.sin(yq / 2), 0.0, 0.0, math.cos(yq / 2)]], ["spawnName", 2, name], ["width", 1, float(w)], ["riverId", 0, rid],
                     ["parentPointId", 0, pid0 + i - 1 if i else NONE], ["childPointId", 0, pid0 + i + 1 if i < len(cen) - 1 else NONE], ["align", 2, ""]])
    say(f"river: {len(cen)} points every {STEP} m, surface {zsurf:.2f} m, width {cen[:, 2].min():.0f}-{cen[:, 2].max():.0f} m")
for b in sc["buildings"]:
    th = math.radians(b["yaw_deg"]); cxz, cyz = FP.centre(b["type"], b["x"], b["y"], th)
    z = float(ndimage.map_coordinates(zg, [[cyz], [cxz]], order=1)[0]); yq = -th
    recs.append([["script_id", 2, "scripts/species/buildings.txt#" + b["type"]], ["position", 5, [b["x"], b["y"], z]], ["entity_id", 0, eid],
                 ["orientation", 7, [math.sin(yq / 2), 0.0, 0.0, math.cos(yq / 2)]], ["spawnName", 2, name], ["team", 2, "player"], ["is_static", 2, "T"],
                 ["squad_id", 0, eid + 500000], ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
# --- road markings: stock spline decals along the roads (road_classes.json "markings"), cut at junctions ---
from shapely.strtree import STRtree
from shapely.geometry import MultiLineString, Point
MK = RC.get("markings", {}); rpoly = []; rsp = []
for p in sc["spines"]:
    if p["kind"] == "road" and len(p["pts"]) >= 2: rpoly.append(LineString(p["pts"]).buffer(p["width_m"] / 2, cap_style=2)); rsp.append(p)
tree_ = STRtree(rpoly) if rpoly else None; pid = 90000001; ndec = 0
from shapely.geometry import box as _box
MAPBOX = _box(2, 2, S - 2, S - 2)
def lines_of(g):
    if g.is_empty: return []
    if g.geom_type == "LineString": return [g]
    return [x for x in getattr(g, "geoms", []) if x.geom_type == "LineString"]
for i, p in enumerate(rsp):
    spec = MK.get("carriageway") if p.get("carriageway") else MK.get(p.get("cls"))
    if not spec or p.get("markings") is False: continue
    ln = LineString(p["pts"]); hw = p["width_m"] / 2
    others = [rpoly[j] for j in tree_.query(ln.buffer(hw + 2)) if int(j) != i]
    cut = unary_union(others).buffer(0.8) if others else None
    for m in spec:
        if p.get("kerbs") and ("/sides/" in m["texture"] or "tires" in m["texture"]): continue   # kerbed streets: the kerb is the edge (Fort Worth: no edge strips or tyre tracks along kerbs)
        if m.get("at") == "lanes":                                       # dividers between lanes of one direction
            nl_ = 2 if p.get("carriageway") else (p.get("lanes") or CLS.get(p.get("cls"), {}).get("lanes") or 2)
            offs = [-hw + k * 2 * hw / nl_ for k in range(1, nl_) if p.get("carriageway") or abs(-hw + k * 2 * hw / nl_) > 0.01]
            if not offs: continue
        else: offs = [0.0] if m.get("at") == "centre" else [hw - m.get("inset", 0.0), -(hw - m.get("inset", 0.0))]
        for o in offs:
            g = ln if o == 0 else ln.offset_curve(o, join_style=1)
            if cut is not None: g = g.difference(cut)
            if p.get("id") in NOMARK: g = g.difference(unary_union(NOMARK[p["id"]]).buffer(0.5))   # aisles and driveways: unmarked in the lot
            g = g.intersection(MAPBOX)                                  # roads running off the map get no markings there
            for piece in lines_of(g):
                if piece.length < 4: continue
                piece = piece.simplify(0.2).segmentize(20.0); pts = [Point(c) for c in piece.coords]   # bends kept, straights every <= 20 m
                ids = []
                for q in pts:
                    z = float(ndimage.map_coordinates(zg, [[q.y], [q.x]], order=1)[0])
                    recs.append([["script_id", 2, "$spline_point#1"], ["position", 5, [q.x, q.y, z]], ["is_obstacle", 2, "F"], ["entity_id", 0, pid], ["spawnName", 2, name]]); ids.append(pid); pid += 1
                recs.append([["script_id", 2, "$spline_decal#1"], ["is_obstacle", 2, "F"], ["road_type", 2, "road"], ["spawnName", 2, name], ["z_point", 1, 0.03],
                             ["texture", 2, m["texture"]], ["road_end_type", 2, "fade"], ["road_fade_distance", 1, 2.0], ["points_id", 2, " ".join(map(str, ids))],
                             ["transparency", 1, float(m.get("transparency", 1.0))], ["newRoad", 2, "T"]]); ndec += 1
say(f"road markings: {ndec} spline decals, {pid - 90000001} spline points")
# --- kerbs: $fence chains along the edge of the paved street network next to streets marked kerbs (streetscape.py).
# A fence model has a fixed length: a link must be a whole number of pieces long (fence_pieces "0,0,.." = n pieces), or the
# model overshoots (📄2b). curbs_2_b is 1.093 m; straight runs are merged into links of up to max_pieces. The edge is
# the outline of all non-driveway roads with filleted corners, so kerbs wrap round street corners and stop at crossings;
# driveways leave gaps. Ring orientation puts the road on the left of each chain.
KB = RC.get("kerbs"); nk = 0
if KB:
    from shapely.geometry.polygon import orient
    from shapely.ops import linemerge
    L1 = KB.get("piece_m", 1.093); MAXN = KB.get("max_pieces", 6); RAD = KB.get("corner_radius_m", 4.0)
    isdw = [p.get("cls") == "driveway" for p in rsp]
    main = unary_union([rpoly[i] for i in range(len(rsp)) if not isdw[i]]).buffer(RAD, join_style=1).buffer(-RAD, join_style=1)
    near = unary_union([rpoly[i] for i, p in enumerate(rsp) if p.get("kerbs")]).buffer(RAD + 0.5)
    dws = [rpoly[i] for i in range(len(rsp)) if isdw[i]]
    for i, p in enumerate(rsp):                       # no kerb across a road's end (dead ends, roads stopping short of a junction)
        if isdw[i]: continue
        P_ = p["pts"]
        for e0, e1 in ((P_[0], P_[1]), (P_[-1], P_[-2])):
            dx, dy = e0[0] - e1[0], e0[1] - e1[1]; l = math.hypot(dx, dy) or 1; nx, ny = -dy / l, dx / l; h = p["width_m"] / 2 + 0.5
            dws.append(LineString([(e0[0] + nx * h, e0[1] + ny * h), (e0[0] - nx * h, e0[1] - ny * h)]).buffer(0.4, cap_style=2))
    gaps = unary_union(dws).buffer(0.3) if dws else None
    rings = []
    for poly in (main.geoms if main.geom_type == "MultiPolygon" else [main]):
        poly = orient(poly, 1.0); rings += [LineString(poly.exterior.coords)] + [LineString(r.coords) for r in poly.interiors]
    def chords(ln):
        n = max(2, int(ln.length / 0.1)); A = np.array([ln.interpolate(t).coords[0] for t in np.linspace(0, ln.length, n)])
        out = [A[0]]; j = 1
        while j < len(A):
            if np.hypot(*(A[j] - out[-1])) >= L1:
                p0, p1 = A[j - 1], A[j]; d0 = np.hypot(*(p0 - out[-1])); d1 = np.hypot(*(p1 - out[-1]))
                t = (L1 - d0) / max(d1 - d0, 1e-9); q = p0 + (p1 - p0) * t
                v = q - out[-1]; out.append(out[-1] + v / np.hypot(*v) * L1); A[j - 1] = out[-1]; j -= 1
            j += 1
        return np.array(out)
    def straight(Q, k, m):
        a, b = Q[k], Q[k + m]; d = b - a; l = np.hypot(*d)
        return all(abs((Q[k + i][0] - a[0]) * d[1] - (Q[k + i][1] - a[1]) * d[0]) / l < 0.05 for i in range(1, m))
    for ring in rings:
        g = ring.intersection(near)
        if gaps is not None: g = g.difference(gaps)
        g = g.intersection(MAPBOX)
        if g.is_empty: continue
        if g.geom_type == "MultiLineString": g = linemerge(g)
        for piece in lines_of(g):
            if piece.length < 2 * L1: continue
            Q = chords(piece); k = 0; links = []
            while k < len(Q) - 1:
                m = 1
                while m < MAXN and k + m + 1 < len(Q) and straight(Q, k, m + 1): m += 1
                links.append((k, m)); k += m
            ids = {}
            for k_, m_ in links:
                for kk in (k_, k_ + m_):
                    if kk not in ids:
                        cc = Q[kk]; zz = float(ndimage.map_coordinates(zg, [[cc[1]], [cc[0]]], order=1)[0])
                        recs.append([["script_id", 2, "$spline_point#1"], ["position", 5, [float(cc[0]), float(cc[1]), zz]], ["is_obstacle", 2, "F"], ["entity_id", 0, pid], ["spawnName", 2, name]]); ids[kk] = pid; pid += 1
                recs.append([["script_id", 2, "$fence#1"], ["spawnName", 2, name], ["team", 2, "player"], ["fence_pieces", 2, ",".join(["0"] * m_)], ["fence_name", 2, KB["fence"]],
                             ["fence_link_id1", 0, ids[k_]], ["fence_link_id2", 0, ids[k_ + m_]], ["mode", 2, "F"]]); nk += 1
    say(f"kerbs: {nk} fence pieces")
# --- fences drawn in the editor (Build › Fences, layout["fences"]; 📄5.2f): each line becomes a $fence chain of whole pieces.
# A model has a fixed length (📄2b), so a drawn line is cut into chords of exactly that length, grouped into links of up to 8
# pieces on straight runs; a corner or the line's end ends a link. A line imported from a stock map ("exact") keeps its own
# points: one link per segment with its original pieces (counted again from the length once points are added or removed).
_FT = os.path.join(ROOT_MB, "tools", "data", "catalogue", "fence_types.json")
FTY = {f["name"].lower(): f for f in json.load(open(_FT))} if os.path.exists(_FT) else {}
_nf = 0; _nl = 0
for fe in (sc.get("fences") or []):
    P_ = [tuple(map(float, q[:2])) for q in fe.get("pts", [])]; kind = fe.get("kind") or ""
    if len(P_) < 2 or not kind: continue
    ft = FTY.get(kind.split(";")[0].lower())
    if not ft and not fe.get("exact"): say(f"fence {fe.get('id')}: unknown kind {kind}, skipped"); continue
    L1f = float(ft["length_m"]) if ft else None; mode_ = fe.get("mode", "F")       # an original map's line of a rare kind keeps its pieces as they were
    def _pt(c):
        global pid
        zz = float(ndimage.map_coordinates(zg, [[c[1]], [c[0]]], order=1, mode="nearest")[0])
        recs.append([["script_id", 2, "$spline_point#1"], ["position", 5, [float(c[0]), float(c[1]), zz]], ["is_obstacle", 2, "F"], ["entity_id", 0, pid], ["spawnName", 2, name]]); pid += 1; return pid - 1
    def _link(a, b, pieces):
        global _nf
        recs.append([["script_id", 2, "$fence#1"], ["spawnName", 2, name], ["team", 2, "player"], ["fence_pieces", 2, pieces], ["fence_name", 2, kind],
                     ["fence_link_id1", 0, a], ["fence_link_id2", 0, b], ["mode", 2, mode_]]); _nf += 1
    if fe.get("exact"):
        pcs = fe.get("pieces") or []; ids_ = [_pt(c) for c in P_]
        for i in range(len(P_) - 1):
            d_ = math.dist(P_[i], P_[i + 1]); old = (pcs[i] or None) if len(pcs) == len(P_) - 1 else None
            if L1f is None: _link(ids_[i], ids_[i + 1], old or "0"); continue
            n_ = max(1, round(d_ / L1f))
            _link(ids_[i], ids_[i + 1], old if old is not None else ",".join(["0"] * n_))   # the original's pieces, even where it overshoots on purpose
    else:
        ln_ = LineString(P_)
        if ln_.length < L1f * 0.5: continue
        n = max(2, int(ln_.length / 0.1)); A = np.array([ln_.interpolate(t).coords[0] for t in np.linspace(0, ln_.length, n)])
        out_ = [A[0]]; j = 1
        while j < len(A):                                             # chords of exactly one piece along the drawn line
            if np.hypot(*(A[j] - out_[-1])) >= L1f:
                p0, p1 = A[j - 1], A[j]; d0 = np.hypot(*(p0 - out_[-1])); d1 = np.hypot(*(p1 - out_[-1]))
                t = (L1f - d0) / max(d1 - d0, 1e-9); q = p0 + (p1 - p0) * t
                v = q - out_[-1]; out_.append(out_[-1] + v / np.hypot(*v) * L1f); A[j - 1] = out_[-1]; j -= 1
            j += 1
        Q = np.array(out_)
        if np.hypot(*(A[-1] - Q[-1])) > L1f * 0.5: Q = np.vstack([Q, Q[-1] + (A[-1] - Q[-1]) / np.hypot(*(A[-1] - Q[-1])) * L1f])   # the last piece reaches the end (overshoots by under half a piece)
        if len(Q) < 2: continue
        def _str(k, m):
            a, b = Q[k], Q[k + m]; dd = b - a; l = np.hypot(*dd)
            return all(abs((Q[k + i][0] - a[0]) * dd[1] - (Q[k + i][1] - a[1]) * dd[0]) / l < 0.05 for i in range(1, m))
        ids_ = {}; k = 0
        while k < len(Q) - 1:
            m = 1
            while m < 8 and k + m + 1 < len(Q) and _str(k, m + 1): m += 1
            for kk in (k, k + m):
                if kk not in ids_: ids_[kk] = _pt(Q[kk])
            _link(ids_[k], ids_[k + m], ",".join(["0"] * m)); k += m
    _nl += 1
if _nl: say(f"fences: {_nl} lines, {_nf} links")
# --- parking stall rows: double-row stall decals along each lot's long axis (Fort Worth: parking_sign2 rows 16-17 m apart, faint) ---
PK = RC.get("parking")
if PK:
    blds = unary_union([g for b in sc["buildings"] if not str(b.get("src", "")).startswith("decor:") for g in (Polygon(q) for q in scene.building_polys(b, 2.0))])
    roads_cl = roads.buffer(1.0); nrow = 0
    for z in sc["zones"]:
        if z["kind"] != "lot" or len(z["pts"]) < 3 or z.get("material") or z.get("markings") is False: continue
        g = Polygon(z["pts"]).buffer(0); inner = g.buffer(-PK["margin_m"]).difference(blds).difference(roads_cl)
        if inner.is_empty: continue
        mr = list(g.minimum_rotated_rectangle.exterior.coords)
        e1 = (mr[1][0] - mr[0][0], mr[1][1] - mr[0][1]); e2 = (mr[2][0] - mr[1][0], mr[2][1] - mr[1][1])
        ax = e1 if math.hypot(*e1) >= math.hypot(*e2) else e2; la = math.hypot(*ax); ux, uy = ax[0] / la, ax[1] / la; nx, ny = -uy, ux
        c = g.centroid; span = max(math.hypot(*e1), math.hypot(*e2)) + 20; across = min(math.hypot(*e1), math.hypot(*e2))
        k_max = int(across / 2 / PK["row_spacing_m"]) + 1
        offs_ = [k * PK["row_spacing_m"] + (PK["row_spacing_m"] / 2 if int(across // PK["row_spacing_m"]) % 2 == 0 else 0) for k in range(-k_max, k_max + 1)]
        # rows along the lot's main aisle (through), else along the road it hangs off (edge/side): head-to-head stall rows,
        # the first row line a stall depth beyond the road edge, then every row_spacing_m (user, 14 Nov)
        lst_ = LR.get(z["id"], []); ctl = [x for x in lst_ if x[1] == "through"] or [x for x in lst_ if x[1] == "edge" and x[2] == "side"]
        if ctl:
            def _piece(i_, m_):
                L_ = LineString(sc["spines"][i_]["pts"]); hw_ = sc["spines"][i_]["width_m"] / 2
                q_ = L_.intersection(g) if m_ == "through" else L_.intersection(g.buffer(hw_ + 3.5))
                return max(lines_of(q_), key=lambda t: t.length, default=None), hw_
            best_ = max(((_piece(i_, m_), i_) for i_, m_, _ in ctl), key=lambda t: t[0][0].length if t[0][0] is not None else 0)
            pc_, hw_ = best_[0]
            if pc_ is not None and pc_.length > 4:
                (x0_, y0_), (x1_, y1_) = pc_.coords[0], pc_.coords[-1]; la_ = math.hypot(x1_ - x0_, y1_ - y0_) or 1
                ux, uy = (x1_ - x0_) / la_, (y1_ - y0_) / la_; nx, ny = -uy, ux; c = pc_.interpolate(0.5, normalized=True)
                k_max = int(span / PK["row_spacing_m"]) + 2
                offs_ = [sg * (hw_ + PK.get("stall_depth_m", 5.0) + k * PK["row_spacing_m"]) for k in range(k_max) for sg in (1, -1)]
        for o in offs_:
            row = LineString([(c.x + nx * o - ux * span / 2, c.y + ny * o - uy * span / 2), (c.x + nx * o + ux * span / 2, c.y + ny * o + uy * span / 2)]).intersection(inner)
            for piece in lines_of(row):
                if piece.length < PK["min_len_m"]: continue
                ids = []
                for q in [Point(cc) for cc in piece.coords]:
                    zz = float(ndimage.map_coordinates(zg, [[q.y], [q.x]], order=1)[0])
                    recs.append([["script_id", 2, "$spline_point#1"], ["position", 5, [q.x, q.y, zz]], ["is_obstacle", 2, "F"], ["entity_id", 0, pid], ["spawnName", 2, name]]); ids.append(pid); pid += 1
                recs.append([["script_id", 2, "$spline_decal#1"], ["is_obstacle", 2, "F"], ["road_type", 2, "road"], ["spawnName", 2, name], ["z_point", 1, 0.03],
                             ["texture", 2, PK["texture"]], ["road_end_type", 2, "no_fade"], ["road_fade_distance", 1, 0.0], ["points_id", 2, " ".join(map(str, ids))],
                             ["transparency", 1, float(PK["transparency"])], ["newRoad", 2, "T"]]); nrow += 1
    say(f"parking rows: {nrow} stall decals")
# --- rivers and lakes drawn in the editor (layout["water"]; levels and ground from water.py, which ran on the graded build) ---
_wj = os.path.join(base, name + ".water.json")
if os.path.exists(_wj):
    WJ = json.load(open(_wj)); WT = json.load(open(os.path.join(ROOT_MB, "tools", "data", "water_templates.json"))); _eid = 71000001; NONE_ = 4294967295
    for rv in WJ.get("rivers", []):
        rid = _eid; _eid += 1; rr = [list(f_) for f_ in WT["river"]]
        for f_ in rr:
            if f_[0] == "entity_id": f_[2] = rid
            if f_[0] == "spawnName": f_[2] = name
        recs.append(rr); P_ = rv["pts"]; ids = list(range(_eid, _eid + len(P_))); _eid += len(P_)
        for i_, (x_, y_) in enumerate(P_):
            a_ = P_[max(i_ - 1, 0)]; b_ = P_[min(i_ + 1, len(P_) - 1)]; th = math.atan2(b_[1] - a_[1], b_[0] - a_[0]); yq = -th
            recs.append([["script_id", 2, "$river_point#1"], ["position", 5, [float(x_), float(y_), float(rv["level_m"])]], ["entity_id", 0, ids[i_]],
                         ["orientation", 7, [math.sin(yq / 2), 0.0, 0.0, math.cos(yq / 2)]], ["spawnName", 2, name], ["width", 1, float(rv["width_m"])], ["riverId", 0, rid],
                         ["parentPointId", 0, ids[i_ - 1] if i_ else NONE_], ["childPointId", 0, ids[i_ + 1] if i_ < len(P_) - 1 else NONE_], ["align", 2, ""]])
    for lk in WJ.get("lakes", []):
        wr = [list(f_) for f_ in WT["water"]]
        for f_ in wr:
            if f_[0] == "entity_id": f_[2] = _eid
            if f_[0] == "spawnName": f_[2] = name
            if f_[0] == "position": f_[2] = [float(lk["centre"][0]), float(lk["centre"][1]), float(lk["level_m"])]
            if f_[0] == "scale_x": f_[2] = float(lk["size"][0])
            if f_[0] == "scale_y": f_[2] = float(lk["size"][1])
            if f_[0] == "water_depth": f_[2] = float(lk.get("depth_m", 3.0))
        recs.append(wr); _eid += 1
    say(f"water: {len(WJ.get('rivers', []))} rivers, {len(WJ.get('lakes', []))} lakes")
# --- cladding of cliffs and retaining walls (layout["cliffs"]; cliffs.py placed them with absolute heights on the graded build) ---
_cj = os.path.join(base, name + ".cliffs.json")
if os.path.exists(_cj):
    _cp = json.load(open(_cj)).get("pieces", [])
    for b in _cp:
        yq = -math.radians(b["yaw_deg"])
        recs.append([["script_id", 2, "scripts/species/buildings.txt#" + b["type"]], ["position", 5, [b["x"], b["y"], b["z"]]], ["entity_id", 0, eid],
                     ["orientation", 7, [math.sin(yq / 2), 0.0, 0.0, math.cos(yq / 2)]], ["spawnName", 2, name], ["team", 2, "player"], ["is_static", 2, "T"],
                     ["squad_id", 0, eid + 500000], ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
    say(f"cliffs and walls: {len(_cp)} pieces")
if FR.get("decals") and os.path.exists(os.path.join(ROOT_MB, FR["decals"])):    # the original map's road decals, on the new ground
    _fd = json.load(open(os.path.join(ROOT_MB, FR["decals"]))); _nd_ = 0
    for _dec in _fd:
        ids = []
        for x_, y_ in _dec["pts"]:
            zz = float(ndimage.map_coordinates(zg, [[y_], [x_]], order=1)[0])
            recs.append([["script_id", 2, "$spline_point#1"], ["position", 5, [x_, y_, zz]], ["is_obstacle", 2, "F"], ["entity_id", 0, pid], ["spawnName", 2, name]]); ids.append(pid); pid += 1
        r_ = [f for f in _dec["rec"] if f[0] not in ("points_id", "spawnName")] + [["spawnName", 2, name], ["points_id", 2, " ".join(map(str, ids))]]
        recs.append(r_); _nd_ += 1
    say(f"kept {_nd_} road decals from the original map")
swsio.write(os.path.join(out, name + ".sws"), recs); say(f"wrote .sws ({len(sc['buildings'])} layout buildings + {len(keep)} kept records)")
for f in os.listdir(base):                                            # sidecars unchanged
    if f.startswith(name + ".") and not f.endswith((".land", ".sws")): shutil.copyfile(os.path.join(base, f), os.path.join(out, f))
_lim = LIM0[:] if LIM0 else [0.0, 0, 0, 0, 0, 0.0, 0, 0, 0, 0, 100.0, 0.0, 0.0, 0.0, float(S), float(S)]
_lim[1:5] = PLAY; _lim[6:10] = CAMR
open(os.path.join(out, name + ".limits"), "wb").write(struct.pack("<16f", *_lim))       # after the sidecar copy above
np.save(os.path.join(out, name + ".roadmask.npy"), RMASK)
np.save(os.path.join(out, name + ".lotmask.npy"), LMASK)
