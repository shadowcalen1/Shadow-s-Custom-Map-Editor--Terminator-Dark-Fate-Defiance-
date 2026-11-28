"""water.py <layout.json> <graded build dir> <name> - rivers and lakes drawn in the editor (Build › Water; layout["water"], 📄5.2f).

Water in the game is objects in the .sws, not terrain (📄2b): a river is a $river record with a chain of $river_point
(position z = water surface, width in m), a lake a flat $water plane (position = centre and level, scale_x/scale_y = its
full size in metres, axis-aligned; measured on Island 1vs1 and Austin, 27 Nov). This script shapes the ground for them in the
graded build, before export.py writes the records:
  - each river and lake gets a water level: the one set in the editor, else the lowest ground along the river's line or the
    lake's shore, less 0.3 m (so the banks stay dry);
  - under a river the ground goes down to level - depth across its width, with banks easing back to the ground over BANK_M;
  - in a lake it goes down to level - depth, deepening from the shore over SHORE_M; ground inside the lake's rectangle but
    outside its outline is lifted to level + 0.2 m, so the plane never shows outside the lake.
Writes <name>.land with the new heights (in place) and <name>.water.json (levels, for export.py). A ford is riverbed within
0.1 m of the surface (📄2b): not made here.
"""
import sys, os, json, math, struct, zlib
import numpy as np
from scipy import ndimage
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import landio, scene
BANK_M = 8.0; SHORE_M = 15.0; DRY_M = 0.3; LIFT_M = 0.2

def say(*a): print(*a, flush=True)

def main(lp, build, name):
    L = scene.load(lp); W = L.get("water") or {}
    rivers = [r for r in W.get("rivers", []) if len(r.get("pts", [])) >= 2]; lakes = [k for k in W.get("lakes", []) if len(k.get("pts", [])) >= 3]
    lp_out = os.path.join(build, name + ".water.json")
    if not rivers and not lakes:
        if os.path.exists(lp_out): os.remove(lp_out)
        say("water: none"); return
    landp = os.path.join(build, name + ".land"); d = open(landp, "rb").read()
    size, hm, H = landio.read_height(d); H = H.astype(np.float64); N = H.shape[0]; S = int(size)
    def zat(x, y): return float(ndimage.map_coordinates(H, [[y], [x]], order=1)[0])
    out = dict(rivers=[], lakes=[])
    yy, xx = np.mgrid[0:N, 0:N]
    for r in rivers:
        P = scene.sample(r["pts"], r.get("smooth", True), step=2.0, hd=r.get("hd")); w = float(r.get("width_m") or 30); dep = float(r.get("depth_m") or 2.5)
        zs = [zat(x, y) for x, y in P]
        lvl = float(r["level_m"]) if r.get("level_m") is not None else min(zs) - DRY_M
        im = Image.new("F", (N, N), 0.0); dr = ImageDraw.Draw(im)
        dr.line([tuple(p) for p in P], fill=1.0, width=max(1, int(round(w))), joint="curve")
        for x, y in P: dr.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=1.0)
        inside = np.asarray(im) > 0.5
        dist = ndimage.distance_transform_edt(~inside)                   # metres outside the river's width
        bed = lvl - dep; t = np.clip(dist / BANK_M, 0, 1); ease = t * t * (3 - 2 * t)
        target = np.where(inside, bed, bed + (H - bed) * ease)
        mask = dist < BANK_M; H[mask] = np.minimum(H[mask], target[mask])
        idx = list(range(0, len(P), 12))                                  # a river point about every 25 m, ends 2 m inside the map
        if idx[-1] != len(P) - 1: idx.append(len(P) - 1)                   # (points outside the terrain crash the editor, 20 Nov)
        out["rivers"].append(dict(id=r["id"], level_m=round(lvl, 3), width_m=w, pts=[[round(min(max(P[j][0], 2), S - 2), 2), round(min(max(P[j][1], 2), S - 2), 2)] for j in idx]))
        say(f"river {r['id']}: {len(P) * 2} m long, {w:g} m wide, water at {lvl:.2f} m ({'set' if r.get('level_m') is not None else 'auto'}), bed {bed:.2f} m")
    for k in lakes:
        pts = [tuple(p) for p in k["pts"]]; dep = float(k.get("depth_m") or 3.0)
        im = Image.new("1", (N, N), 0); ImageDraw.Draw(im).polygon(pts, fill=1); inside = np.asarray(im, bool)
        edge = inside & ~ndimage.binary_erosion(inside)
        lvl = float(k["level_m"]) if k.get("level_m") is not None else float(H[edge].min()) - DRY_M
        d_in = ndimage.distance_transform_edt(inside)                    # metres inside the shore
        t = np.clip(d_in / SHORE_M, 0, 1); ease = t * t * (3 - 2 * t); target = lvl - 0.2 - (dep - 0.2) * ease
        H[inside] = np.minimum(H[inside], target[inside])
        x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts); x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
        box = (xx >= math.floor(x0)) & (xx <= math.ceil(x1)) & (yy >= math.floor(y0)) & (yy <= math.ceil(y1))
        lift = box & ~inside & (H < lvl + LIFT_M); H[lift] = lvl + LIFT_M
        out["lakes"].append(dict(id=k["id"], level_m=round(lvl, 3), centre=[round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2)], size=[round(x1 - x0, 2), round(y1 - y0, 2)], depth_m=dep))
        say(f"lake {k['id']}: {(x1 - x0):.0f} x {(y1 - y0):.0f} m, water at {lvl:.2f} m ({'set' if k.get('level_m') is not None else 'auto'}), {int(lift.sum())} m2 of ground lifted outside the outline")
    if H.min() < 0: say(f"WARNING: the water goes below the terrain's floor ({H.min():.2f} m): clipped at 0")
    u = np.clip(np.round(np.clip(H, 0, hm) / hm * 65535), 0, 65535).astype("<u2"); z = zlib.compress(u.tobytes(), 6)
    i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]
    tmp = landp + ".tmp"; open(tmp, "wb").write(d[:i] + b"HGHT" + struct.pack("<I", len(z)) + z + d[i + 8 + n:]); os.replace(tmp, landp)
    json.dump(out, open(lp_out, "w"), indent=1); say("wrote", landp, "and", os.path.basename(lp_out))

if __name__ == "__main__":
    if len(sys.argv) < 4: sys.exit(__doc__)
    main(*sys.argv[1:4])
