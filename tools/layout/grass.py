"""grass.py <build dir> <name> [--seed 5] [--margin 50] [--ref <stock .grass>] [--layout <layout.json>] - write <name>.grass (instanced 3D grass, 📄2b) the way Nueva
Tortuga (5th_mission) does it: grass blades stand where the ground texture is a grass tile, about 1.15 per m² on full
grass tile (measured: density ~ 1.3 x grass-tile weight - 0.15), none on paving. Town yards too (Chihuahua south); --outside-only restricts
it to outside the built-up area (<name>.outside.npy from export.py). Thinner within 9 m of paving. Types, mix and size ranges come from
the reference map (default inventory/extracted/grass/spawns/5th_mission.grass); normals as stock: (-dz/dx, -dz/dy, 1)."""
import sys, os, struct, zlib, collections, json
import numpy as np
from scipy import ndimage as ndi
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import landio, grassio

a = [x for x in sys.argv[1:] if not x.startswith("--")]; build, name = a[:2]
seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 5
ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else None
types_json = sys.argv[sys.argv.index("--types") + 1] if "--types" in sys.argv else None   # a biome's grass kinds (tools/data/biomes/<biome>.grass_types.json)   # default: tools/data/grass_types.json (from 5th_mission.grass, make_data.py)
d = open(os.path.join(build, name + ".land"), "rb").read()
size, hm, H = landio.read_height(d); H = H.astype(np.float64); N = H.shape[0]; c = size / (N - 1); S = int(size)
t = d.find(b"TMSK"); ms, gl = struct.unpack_from("<II", d, t + 4); ng, nl = gl >> 8, gl & 255; p = t + 13; G = []
for _ in range(ng):
    n = struct.unpack_from("<I", d, p)[0]; G.append(np.frombuffer(zlib.decompress(d[p + 4:p + 4 + n]), np.uint8).reshape(ms, ms, 4)); p += 4 + n
l = d.find(b"LAYR"); cnt = struct.unpack_from("<I", d, l + 5)[0]; q = l + 9; names = []
for _ in range(cnt): e = d.index(b"\0", q); names.append(d[q:e].decode()); q = e + 1 + 13
gi = [i for i, nm in enumerate(names) if nm.split("/")[-1].startswith(("santa_fe_soil_grass", "soil_grass", "grass_1_", "grass_soil_"))]   # ground grass tiles only (not a pitch zone); soil_grass: the temperate biome
pv = [i for i, nm in enumerate(names) if any(w in nm.split("/")[-1] for w in ("asphalt", "parking", "road", "concrete", "purple_surface", "tiles_")) and "sandy" not in nm]
W = np.zeros((ms, ms), np.float32); PV = np.zeros((ms, ms), np.float32)
for i in gi: W += G[i // 4][:, :, i % 4]
for i in pv: PV += G[i // 4][:, :, i % 4]
del G
k = ms // S; W = W.reshape(S, k, S, k).mean((1, 3)) / 255                        # per metre
PV = PV.reshape(S, k, S, k).mean((1, 3)) / 255
op = os.path.join(build, name + ".outside.npy")
if "--outside-only" in sys.argv and os.path.exists(op): W *= np.load(op)
dP = ndi.distance_transform_edt(PV < 0.5)                                        # thinner along paving (Chihuahua: 0.16/m2 within 3 m of a road, 0.6 beyond 10 m)
ow = np.load(op) if os.path.exists(op) else np.ones_like(W)                 # 1 = open country (Tortuga rule), 0 = town (Chihuahua south rule)
THIN = np.clip(0.2 + dP / 12, 0, 1)
if "--no-tiles" in sys.argv: W = W * 0                                         # the whole map has no grass of its own (only foliage areas)
dens = (np.clip(1.3 * W - 0.15, 0, 1.2) * ow + np.clip(1.55 * W - 0.15, 0, 1.45) * (1 - ow)) * THIN; del dP
# foliage areas (--layout <layout.json>; editor Build › Foliage, 📄5.2f): a drawn area, or a whole map set to a preset, has its own
# grass per m2 instead of following the grass tiles; never on paving or under buildings; smaller areas win, clear areas always win
if "--layout" in sys.argv:
    from PIL import Image, ImageDraw
    LY = json.load(open(sys.argv[sys.argv.index("--layout") + 1])); FOL = LY.get("foliage") or {}
    PRE = {"forest": 0.4, "woodland": 0.9, "scrub": 0.7, "garden": 1.2, "meadow": 1.3, "clear": 0.0}     # as decorate.py PRESETS
    gval = lambda a: float(a["grass"]) if a.get("grass") is not None else PRE.get(a.get("preset") or "woodland", 0.9)
    AR = [a for a in FOL.get("areas", []) if len(a.get("pts", [])) >= 3]; DEF = FOL.get("default") or {}
    def rast(pts):
        im = Image.new("1", (S, S), 0); ImageDraw.Draw(im).polygon([tuple(p) for p in pts], fill=1); return np.asarray(im, bool)
    def area(pts):
        return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2
    G_ = np.full((S, S), np.nan, np.float32)
    if (DEF.get("preset") or "auto") != "auto": G_[:] = gval(DEF)
    order = sorted(AR, key=lambda a: -area(a["pts"])); order = [a for a in order if a.get("preset") != "clear"] + [a for a in order if a.get("preset") == "clear"]
    for a in order: G_[rast(a["pts"])] = gval(a)
    if not np.isnan(G_).all():
        import footprints as FP
        bim = Image.new("1", (S, S), 0); bd = ImageDraw.Draw(bim)
        for b in LY.get("buildings", []):
            if str(b.get("src", "")).startswith("decor:"): continue
            for P_ in FP.polys(b["type"], b["x"], b["y"], np.radians(b.get("yaw_deg", 0)), 0.5): bd.polygon([tuple(q) for q in P_], fill=1)
        own = ~np.isnan(G_); dens[own] = (np.nan_to_num(G_) * THIN * (PV < 0.5) * ~np.asarray(bim, bool))[own]
        print(f"foliage areas: {len(AR)}, own grass on {int(own.sum()) / 1e6:.2f} km2")
del PV, THIN
lim = np.frombuffer(open(os.path.join(build, name + ".limits"), "rb").read(), "<f4"); x0, y0, x1, y1 = [int(v) for v in lim[1:5]]
MARGIN = float(sys.argv[sys.argv.index("--margin") + 1]) if "--margin" in sys.argv else 50.0
yy_, xx_ = np.mgrid[0:S, 0:S] + 0.5                                        # true distance to the play rectangle (corners included)
dpl = np.hypot(np.maximum(np.maximum(x0 - xx_, xx_ - x1), 0), np.maximum(np.maximum(y0 - yy_, yy_ - y1), 0)); del yy_, xx_
dens *= dpl <= MARGIN - 1.0                                                # a blade lands anywhere in its 1 m cell: keep 1 m clear of the limit
if ref:
    _, RL = grassio.read(ref); inst = RL[0][1]; T = np.array([i[0] for i in inst], dtype=np.uint64); A = np.array([i[1:] for i in inst])
    types = collections.Counter(T.tolist()); tl = list(types); pr = np.array([types[t_] for t_ in tl], float); pr /= pr.sum()
    st = {t_: (A[T == t_, 6].mean(), A[T == t_, 6].std(), A[T == t_, 7].mean(), A[T == t_, 7].std()) for t_ in tl}
else:
    GT = json.load(open(types_json or os.path.join(os.path.dirname(HERE), "data", "grass_types.json")))["types"]
    tl = [g_["type"] for g_ in GT]; pr = np.array([g_["share"] for g_ in GT], float); pr /= pr.sum()
    st = {g_["type"]: (g_["m1"], g_["s1"], g_["m2"], g_["s2"]) for g_ in GT}
rng = np.random.default_rng(seed)
n = rng.poisson(dens); ys, xs = np.nonzero(n); reps = n[ys, xs]
Y = np.repeat(ys, reps) + rng.random(reps.sum()); X = np.repeat(xs, reps) + rng.random(reps.sum())
Z = ndi.map_coordinates(H, [Y / c, X / c], order=1)
gy, gx = np.gradient(H, c); NX = -ndi.map_coordinates(gx, [Y / c, X / c], order=1); NY = -ndi.map_coordinates(gy, [Y / c, X / c], order=1)
TI = rng.choice(len(tl), size=len(X), p=pr)
out = []
for j in range(len(X)):
    t_ = tl[TI[j]]; m1, s1, m2, s2 = st[t_]
    out.append((t_, float(X[j]), float(Y[j]), float(Z[j]), float(NX[j]), float(NY[j]), 1.0, float(max(0.2, rng.normal(m1, s1))), float(max(0.2, rng.normal(m2, s2)))))
grassio.write(os.path.join(build, name + ".grass"), dict(version=7, hn=4, head=(10.0, 1.0, 1.0)), [("default", out)])
print(f"grass: {len(out)} blades on {int((dens > 0).sum())} m2 (grass layers: {[names[i].split('/')[-1] for i in gi]}), "
      f"{os.path.getsize(os.path.join(build, name + '.grass')) / 1e6:.1f} MB")
