"""osm_buildings.py <map.json> <osm.json> <kits.json> <layout.json> [--margin 50] [--seed 1] - stock buildings on the OSM outlines,
straight into the layout (Chattanooga, 21 Nov; Los Alamos went through make_terrain + from_build instead, 📄5.2c phase A step 5).
  1. the layout's roads (already aligned to the lidar) are drawn into the DEM-crop frame as place_buildings' road mask;
  2. place_buildings.py fits the kit types (kits.json zones and kit rules) to the outlines, avoiding roads and each other;
  3. each placement becomes model origins and a yaw (composites expanded) the same way make_terrain.expand() does;
  4. they move by the layout's alignment field (<layout>_align.npz, align_osm.py), so they stay put relative to the streets;
  5. layout buildings with src "osm" are replaced (rerunnable); hand-placed, editor and agent buildings are kept.
Only buildings within --margin m of the play area are kept."""
import sys, os, json, math, subprocess, csv
import numpy as np
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(HERE); R = os.path.dirname(TOOLS)
sys.path[:0] = [HERE, TOOLS]
import scene
from scipy import ndimage

mp, oj, kp, lp = sys.argv[1:5]
arg = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
MARGIN, SEED = arg("--margin", 50.0), int(arg("--seed", 1))
cfg = json.load(open(mp)); s = cfg["scale"]; S = cfg["terrain_m"]; half = S / s / 2; cx, cr = cfg["terrain_centre_crop"]; x0, rS = cx - half, cr + half
c2g = lambda x, r: ((x - x0) * s, (rS - r) * s)
g2c = lambda gx, gy: (gx / s + x0, rS - gy / s)
crop = np.load(os.path.join(R, cfg.get("dem_landform") or cfg["dem"]), mmap_mode="r"); Hc, Wc = crop.shape
sc = scene.load(lp)

# 1. road mask in the crop frame (1 px per real metre)
im = Image.new("L", (Wc, Hc), 0); dr = ImageDraw.Draw(im)
for p in sc["spines"]:
    if p["kind"] != "road" or len(p["pts"]) < 2: continue
    P = scene.sample(p["pts"], p.get("smooth", True), hd=p.get("hd"))
    dr.line([g2c(q[0], q[1]) for q in P], fill=255, width=max(1, int(round(p.get("width_m", 6) / s))))
work = os.path.join(os.path.dirname(lp), "buildings"); os.makedirs(work, exist_ok=True)
mask_p = os.path.join(work, "osm_road.npy"); np.save(mask_p, (np.asarray(im) > 0).astype(np.float32))
print(f"road mask: {int((np.asarray(im) > 0).sum())} m2 of road in the crop frame", flush=True)

# 2. place
out_p = os.path.join(work, "placements.json")
r_ = subprocess.run([sys.executable, os.path.join(TOOLS, "place_buildings.py"), oj, mask_p, kp, out_p, str(s), str(SEED)], cwd=R, capture_output=True, text=True)
print(r_.stdout[-2500:], r_.stderr[-2500:], flush=True)
if r_.returncode: sys.exit(r_.returncode)
PL = json.load(open(out_p)); blds = PL["placements"]

# 3. origins and yaw (as make_terrain.expand)
OFFS = json.load(open(os.path.join(R, "tools", "data", "catalogue", "footprint_offsets.json")))
FPS = {r__["type"]: r__["footprint_xy_m"] for r__ in csv.DictReader(open(os.path.join(R, "tools", "data", "catalogue", "assets_buildings.csv")))}
FPS.update({t_: f"{v_[2]}x{v_[3]}" for t_, v_ in OFFS.items() if isinstance(v_, list)})
COMP = json.load(open(kp)).get("composites", {})
def expand(b):
    gxb, gyb = c2g(b["x"], b["r"])
    if b["type"] in COMP:
        c_ = COMP[b["type"]]; fx, fy = c_["size_m"]
        th = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2); ct, st_ = math.cos(th), math.sin(th)
        return [(m["type"], gxb + m["u"] * ct - m["v"] * st_, gyb + m["u"] * st_ + m["v"] * ct, th + math.radians(m["yaw_deg"])) for m in c_["members"]]
    fx, fy = [float(v) for v in FPS[b["type"]].split("x")]
    th = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2)
    o_ = OFFS.get(b["type"], [0, 0]); o_ = o_[:2] if isinstance(o_, list) else [0, 0]
    return [(b["type"], gxb - (o_[0] * math.cos(th) - o_[1] * math.sin(th)), gyb - (o_[0] * math.sin(th) + o_[1] * math.cos(th)), th)]

# 4. alignment field
ap = os.path.splitext(lp)[0] + "_align.npz"
if os.path.exists(ap):
    A = np.load(ap); FX, FY, cell = A["fx"], A["fy"], float(A["cell"])
    shift = lambda x, y: (float(ndimage.map_coordinates(FX, [[y / cell], [x / cell]], order=1)[0]), float(ndimage.map_coordinates(FY, [[y / cell], [x / cell]], order=1)[0]))
else: shift = lambda x, y: (0.0, 0.0); print("no alignment field: buildings not shifted")

# 5. into the layout
pl = sc["play"]; keep = lambda x, y: pl[0] - MARGIN <= x <= pl[2] + MARGIN and pl[1] - MARGIN <= y <= pl[3] + MARGIN
old = [b for b in sc.get("buildings", []) if b.get("src") == "osm"]
sc["buildings"] = [b for b in sc.get("buildings", []) if b.get("src") != "osm"]
n = 0; moved = []
for b in blds:
    for t, gx, gy, th in expand(b):
        if not keep(gx, gy): continue
        dx, dy = shift(gx, gy); moved.append(math.hypot(dx, dy)); n += 1
        sc["buildings"].append(dict(id=f"osm_b{n}", type=t, x=round(gx + dx, 3), y=round(gy + dy, 3), yaw_deg=round(math.degrees(th), 3), hand=False,
                                    src="osm", osm=str(b.get("osm", "")), zone=b.get("zone"), aligned=True))
scene.save(sc, lp)
from collections import Counter
print(f"{len(blds)} placements -> {n} buildings within {MARGIN:.0f} m of the play area (replaced {len(old)} earlier osm buildings); "
      f"alignment shift mean {np.mean(moved) if moved else 0:.2f} m; zones {dict(Counter(b.get('zone') for b in blds))}; skipped {len(PL.get('skipped', []))}")
