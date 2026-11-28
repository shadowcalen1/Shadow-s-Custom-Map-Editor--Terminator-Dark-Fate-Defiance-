"""gameplay.py <gameplay.json> <layout.json> <build dir> <stock spawns dir> <stock minimaps dir> - Domination layer (📄5.2b).
Writes into <build dir>: <map>.zones.swp (zone records cloned from the template map's zones, re-placed), <map>.swt and <map>.set
(byte copies of the template's: zone names are kept identical, so the template script needs no edit), and minimaps/<map>.dds,
_b.dds, _f.dds (640x640 uncompressed, header from the template's; --custom-minimap <png>: the user's picture instead of the drawn ground). Placement of the helper zones (concentrators, heli, arty):
open, flat, reachable ground picked by farthest-point sampling; the heli and arty zones of side 1 (slots 1 and 4) go in its half."""
import sys, os, json, math, copy, shutil, struct
import numpy as np
from scipy import ndimage as ndi
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import scene, landio, swsio as S
from shapely.geometry import Polygon

gp_p, lay_p, build, stock, mm_stock = sys.argv[1:6]
CUSTOM = sys.argv[sys.argv.index("--custom-minimap") + 1] if "--custom-minimap" in sys.argv else None   # the user's own picture of the play area (Game › Minimap)
GP = json.load(open(gp_p)); sc = scene.load(lay_p); base = sc["name"]; T = GP["template"]; Z = GP["sizes"]
name = sys.argv[sys.argv.index("--name") + 1] if "--name" in sys.argv else base    # the configuration's own file set (📄5.2f 3b): terrain read from the map's, zones/script/minimaps written under this name
say = lambda *a: print(*a, flush=True)
_, hm, H = landio.read_height(open(os.path.join(build, base + ".land"), "rb").read()); H = H.astype(np.float64); N = H.shape[0]
lim = np.frombuffer(open(os.path.join(build, base + ".limits"), "rb").read(), "<f4")
PX0, PY0, PX1, PY1 = lim[1:5]; CX0, CY0, CX1, CY1 = lim[6:10]
zat = lambda x, y: float(ndi.map_coordinates(H, [[y], [x]], order=1)[0])
def quat(theta): return [math.sin(-theta / 2), 0.0, 0.0, math.cos(-theta / 2)]

# --- template records ---
_, TR = S.read(os.path.join(stock, T + ".zones.swp")); proto = {S.get(r, "name"): r for r in TR}
import re as _re
def _proto(src):                                    # the 2v2 templates lack some records (skirmish_10_2vs2 has no point_1a): take one of the same family
    if src in proto: return proto[src]
    fam = _re.sub(r"\d+", "#", src)
    for k in proto:
        if _re.sub(r"\d+", "#", k) == fam: return proto[k]
    raise KeyError(f"template {T} has no zone like {src}")
def clone(src, nm, x, y, **kv):
    r = copy.deepcopy(_proto(src)); S.set_(r, "name", nm); S.set_(r, "spawnName", name); S.set_(r, "position", [float(x), float(y), zat(x, y)])
    for k, v in kv.items(): S.set_(r, k.replace("__", "."), v)
    return r
recs = []

# --- obstacles and candidate ground ---
B = np.zeros((N, N), bool); im = Image.new("1", (N, N)); dr = ImageDraw.Draw(im)
for b in sc["buildings"]:
    s = str(b.get("src", ""))
    if s.startswith("decor:") and s[6:] not in ("tree", "wreck"):
        continue
    if s.startswith("decor:"):
        dr.ellipse([b["x"] - 2.5, b["y"] - 2.5, b["x"] + 2.5, b["y"] + 2.5], fill=1); continue
    try:
        for q in scene.building_polys(b, 0.5):
            q = q if isinstance(q, Polygon) else Polygon(q)
            if q.is_valid: dr.polygon(list(q.exterior.coords), fill=1)
    except Exception: pass
clear = ndi.distance_transform_edt(~np.asarray(im, bool))
relief = ndi.maximum_filter(H, 21) - ndi.minimum_filter(H, 21)
c4 = 4; Hg = H[::c4, ::c4]; gy, gx = np.gradient(Hg, c4); walk = np.hypot(gx, gy) < 0.6
lab, _ = ndi.label(walk)
sp = {k: v["xy"] for k, v in GP["spawns"].items()}
comps = {lab[int(y / c4), int(x / c4)] for x, y in sp.values()} - {0}
reach = np.isin(lab, list(comps))
yy, xx = np.mgrid[0:N:8, 0:N:8]
ok = (xx > CX0 + 20) & (xx < CX1 - 20) & (yy > CY0 + 20) & (yy < CY1 - 20) & (relief[yy, xx] < 2.5) & reach[yy // c4, xx // c4]
cand = np.c_[xx[ok], yy[ok]].astype(float); cclear = clear[yy[ok], xx[ok]]
say(f"candidates {len(cand)}; spawn reach components {sorted(comps)}")
fixed = [np.array(v, float) for v in sp.values()] + [np.array(p["xy"], float) for p in GP["points"]]
def fps(mask, n, seeds, minclear):
    C = cand[mask & (cclear >= minclear)]; out = []
    if not len(C): return out
    d = np.full(len(C), 1e9)
    for s_ in seeds: d = np.minimum(d, np.hypot(*(C - s_).T))
    for _ in range(n):
        k = int(np.argmax(d)); out.append(C[k]); d = np.minimum(d, np.hypot(*(C - C[k]).T))
    return out
if "canyon_y" in GP: cy0, cy1 = GP["canyon_y"]; s1 = cand[:, 1] < cy0; s2 = cand[:, 1] > cy1; sd = cand[:, 1] - (cy0 + cy1) / 2
else:                                            # any map (📄5.2f): split at the line halfway between the two sides' spawns, 50 m gap
    c1 = np.mean([sp[f"player{k}_spwn"] for k in GP["sides"]["1"]["slots"] if f"player{k}_spwn" in sp], axis=0)
    c2 = np.mean([sp[f"player{k}_spwn"] for k in GP["sides"]["2"]["slots"] if f"player{k}_spwn" in sp], axis=0)
    u = (c2 - c1) / (np.hypot(*(c2 - c1)) or 1); sd = (cand - (c1 + c2) / 2) @ u; s1 = sd < -25; s2 = sd > 25
far_sp = np.min([np.hypot(*(cand - np.array(v)).T) for v in sp.values()], axis=0) > 80

# --- spawns, points ---
mx, my = (PX0 + PX1) / 2, (PY0 + PY1) / 2
for nm, (x, y) in sp.items():
    o_ = GP["spawns"][nm]                                    # the editor's size and facing (user, 27 Nov 23:28: slots are not square and turn), else
    th = math.radians(o_["yaw_deg"]) if o_.get("yaw_deg") is not None else math.atan2(my - y, mx - x) + math.pi / 2   # facing the centre
    sz_ = o_.get("size") or Z["spawn_m"]
    recs.append(clone("player1_spwn", nm, x, y, size__x=float(sz_[0]), size__y=float(sz_[1]), orientation=quat(th)))
    say(f"{nm} ({x},{y}): nearest obstacle {clear[int(y), int(x)]:.0f} m, relief {relief[int(y), int(x)]:.1f} m")
for i, p in enumerate(GP["points"]):
    x, y = p["xy"]
    recs.append(clone("point_1", p["name"], x, y, size__x=float(p.get("size", [Z["control_m"]] * 2)[0]), size__y=float(p.get("size", [Z["control_m"]] * 2)[1]), control_name=p["letter"], priority=i + 1, orientation=quat(math.radians(p.get("yaw_deg") or 0))))
    recs.append(clone("point_1a", p["name"] + "a", x, y, radius=float(Z["attack_radius_m"])))
# --- helpers ---
for i, q in enumerate(fps(far_sp, 12, fixed, 8)): recs.append(clone("concentrator_1", f"concentrator_{i+1}", *q, radius=float(Z["concentrator_r"])))
for side, m in (("1", s1), ("2", s2)):
    for i, q in enumerate(fps(m & far_sp, 5, fixed, 15)): recs.append(clone("heli1_1", f"heli{side}_{i+1}", *q, radius=float(Z["heli_r"])))
    rear = m & (np.abs(sd) > 380)
    for i, q in enumerate(fps(rear, 5, fixed, 10)): recs.append(clone("arty1_1", f"arty{side}_{i+1}", *q, radius=float(Z["arty_r"])))
qx, qy = (PX0 + PX1) / 2, (PY0 + PY1) / 2; w2, h2 = (PX1 - PX0) / 2, (PY1 - PY0) / 2
for i, (x, y) in enumerate([(qx - w2 / 2, qy - h2 / 2), (qx - w2 / 2, qy + h2 / 2), (qx + w2 / 2, qy + h2 / 2), (qx + w2 / 2, qy - h2 / 2)]):
    recs.append(clone("all_1", f"all_{i+1}", x, y, size__x=float(w2), size__y=float(h2), orientation=quat(0)))
recs.append(clone("all", "all", qx, qy, size__x=float(2 * w2), size__y=float(2 * h2), orientation=quat(0)))
S.write(os.path.join(build, name + ".zones.swp"), recs)
names = [S.get(r, "name") for r in recs]; say(f"zones: {len(recs)}", names)
for ext in (".swt", ".set"): shutil.copyfile(os.path.join(stock, T + ext), os.path.join(build, name + ext))
json.dump({S.get(r, "name"): [round(v, 1) for v in S.get(r, "position")] for r in recs}, open(os.path.join(build, name + ".zones.json"), "w"), indent=0)

# --- minimaps (minimap.py) ---
import minimap
_dds = os.path.join(mm_stock, T + ".dds")
if not os.path.exists(_dds): _dds = next(os.path.join(mm_stock, f) for f in sorted(os.listdir(mm_stock)) if f.endswith(".dds"))   # same 640x640 header for all
marks = [(p["xy"], (228, 228, 228, 255)) for p in GP["points"]] + [((x, y), (60, 190, 200, 255) if int(nm[6]) in GP["sides"]["1"]["slots"] else (200, 45, 40, 255)) for nm, (x, y) in sp.items()]
minimap.make(build, base, name, sc, H, lim, _dds, marks, CUSTOM, say)
