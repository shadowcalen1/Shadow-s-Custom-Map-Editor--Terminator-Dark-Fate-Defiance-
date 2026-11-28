"""check.py <layout.json> <map.json> <build_dir> [--markup <markup.json>] - checks a layout (📄5.2b) for things that will look
wrong or break in game, and prints a numbered list. With --markup, also writes each finding into the editor's markup layer as a
note ("C<n>: ...", white) so it shows in the open editor; earlier "C<n>" notes are replaced, the user's own markup is kept.
Checks: buildings overlapping buildings, roads, bridges or walkways; road ends that stop just short of another road; very short
or doubled-back splines; road curves with loops or radius below the road width; lots that are invalid, overlap other lots or
are mostly road; buildings on uneven ground (terrain range under the outline); new roads on steep ground (terrain not yet
graded to the layout); things outside the playable area; types with no footprint."""
import sys, os, json, math, argparse
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import scene, landio
from shapely.geometry import Polygon, LineString, Point, MultiPolygon
from shapely.ops import unary_union
from shapely.validation import explain_validity
from scipy import ndimage
ap = argparse.ArgumentParser(); ap.add_argument("layout"); ap.add_argument("map"); ap.add_argument("build"); ap.add_argument("--markup")
a = ap.parse_args()
R = os.path.join(HERE, "..", "..")
L = scene.load(a.layout); cfg = json.load(open(a.map)); name = cfg["name"]
L["buildings"] = [b for b in L["buildings"] if not str(b.get("src", "")).startswith("decor:")]   # foliage and props (decorate.py) are not checked
SH = json.load(open(os.path.join(R, "tools/data/catalogue/model_shapes.json")))
OFFS = json.load(open(os.path.join(R, "tools/data/catalogue/footprint_offsets.json")))
_, hm, H = landio.read_height(open(os.path.join(a.build, name + ".land"), "rb").read()); zg = H.astype(np.float64)
def zat(x, y): return ndimage.map_coordinates(zg, [np.atleast_1d(y), np.atleast_1d(x)], order=1)
found = []
def add(kind, x, y, text, sev="warn"): found.append(dict(kind=kind, x=round(float(x), 1), y=round(float(y), 1), text=text, sev=sev))
def xf(b):
    th = math.radians(b["yaw_deg"]); c, s = math.cos(th), math.sin(th)
    return lambda p: (b["x"] + p[0] * c - p[1] * s, b["y"] + p[0] * s + p[1] * c)
def bpoly(b, key="profile"):
    sh = SH.get(b["type"]); X = xf(b)
    if sh and sh.get(key):
        ps = [Polygon([X(p) for p in P]).buffer(0) for P in sh[key] if len(P) >= 3]
        ps = [p for p in ps if not p.is_empty]
        if ps: return unary_union(ps)
    o = OFFS.get(b["type"]); o = o if isinstance(o, list) else [0, 0, 10, 10]
    return Polygon([X((o[0] + i * o[2] / 2, o[1] + j * o[3] / 2)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
def label(b): return f"{b['type'].replace('tm_bld_', '')} ({b['id']})"
# --- geometry ---
curves = {}
for s in L["spines"]:
    if len(s["pts"]) < 2: continue
    pts = s["pts"] if s["kind"] == "bridge" else scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd"))
    curves[s["id"]] = pts
roads = [s for s in L["spines"] if s["kind"] == "road" and s["id"] in curves]
paths = [s for s in L["spines"] if s["kind"] == "path" and s["id"] in curves]
bridges = [s for s in L["spines"] if s["kind"] == "bridge" and s["id"] in curves]
rpoly = {s["id"]: LineString(curves[s["id"]]).buffer(s["width_m"] / 2, cap_style=1) for s in roads + paths}
for s in bridges:
    A, B = s["pts"][0], s["pts"][-1]; rpoly[s["id"]] = LineString([A, B]).buffer(s.get("width_m", 18) / 2, cap_style=2)
bp = {b["id"]: bpoly(b) for b in L["buildings"]}
# buildings vs buildings
ids = list(bp); from shapely.strtree import STRtree
tree = STRtree([bp[i] for i in ids])
seen = set()
for i, bid in enumerate(ids):
    for j in tree.query(bp[bid]):
        j = int(j)
        if j <= i: continue
        o = bp[bid].intersection(bp[ids[j]]).area
        b1 = next(b for b in L["buildings"] if b["id"] == bid); b2 = next(b for b in L["buildings"] if b["id"] == ids[j])
        if math.dist((b1["x"], b1["y"]), (b2["x"], b2["y"])) < 0.5: continue          # kit pieces sharing one origin (assembled sets)
        if o > 1.0:
            c = bp[bid].intersection(bp[ids[j]]).centroid
            add("building/building", c.x, c.y, f"{label(b1)} and {label(b2)} overlap by {o:.0f} m²", "bad" if o > 15 else "warn")
# buildings vs roads, bridges, paths
for b in L["buildings"]:
    g = bp[b["id"]]
    for s in roads + bridges + paths:
        o = g.intersection(rpoly[s["id"]]).area
        lim = 3.0 if s["kind"] == "path" else 1.0
        if o > lim:
            c = g.intersection(rpoly[s["id"]]).centroid; what = {"road": "road", "bridge": "bridge", "path": "walkway"}[s["kind"]]
            add(f"building/{what}", c.x, c.y, f"{label(b)} covers {o:.0f} m² of {what} {s.get('name') or s['id']}", "bad" if (o > 10 and s["kind"] != "path") else "warn")
# road ends that stop short of another spine
allpts = [(s["id"], p) for s in roads + bridges for p in s["pts"]]
for s in roads:
    for end in (s["pts"][0], s["pts"][-1]):
        P = Point(end); best = None
        for t in roads + bridges:
            if t["id"] == s["id"]: continue
            line = LineString(curves[t["id"]]) if t["kind"] != "bridge" else LineString([t["pts"][0], t["pts"][-1]])
            d = P.distance(line)
            if best is None or d < best[0]: best = (d, t)
        if best and 1.0 < best[0] < 12:
            joined = any(math.dist(end, p) < 0.3 for tid, p in allpts if tid != s["id"])
            if not joined: add("road end", end[0], end[1], f"road {s.get('name') or s['id']} ends {best[0]:.1f} m from {best[1].get('name') or best[1]['id']} without joining it")
# short / doubled-back / loops / tight curves
for s in roads + paths:
    c = curves[s["id"]]; ln = LineString(c)
    if ln.length < 4: add("short spline", c[0][0], c[0][1], f"{s['kind']} {s['id']} is only {ln.length:.1f} m long")
    for i in range(1, len(s["pts"])):
        if math.dist(s["pts"][i], s["pts"][i - 1]) < 0.3: add("double point", *s["pts"][i], f"{s['kind']} {s['id']} has two points on top of each other (point {i})")
    if not ln.is_simple and len(c) > 3:
        x = ln.centroid; add("loop", x.x, x.y, f"{s['kind']} {s.get('name') or s['id']} crosses itself (curve handles too long?)", "bad")
    if s.get("smooth", True) and len(c) > 4:                         # radius from three samples ~6 m apart
        k = 3; worst = None
        for i in range(k, len(c) - k):
            p0, p1, p2 = np.array(c[i - k]), np.array(c[i]), np.array(c[i + k])
            a_, b_, c_ = np.linalg.norm(p1 - p0), np.linalg.norm(p2 - p1), np.linalg.norm(p2 - p0)
            ar = abs(np.cross(p1 - p0, p2 - p0)) / 2
            if ar < 1e-6 or min(a_, b_) < 1: continue
            r = a_ * b_ * c_ / (4 * ar)
            if worst is None or r < worst[0]: worst = (r, c[i])
        hd = s.get("hd") or []
        corners = [s["pts"][i] for i, h in enumerate(hd) if h and h.get("i") == [0, 0] and h.get("o") == [0, 0]]
        if worst and worst[0] < max(4.0, s["width_m"] * 0.75) and not any(math.dist(worst[1], q) < 6 for q in corners):
            add("tight curve", *worst[1], f"{s['kind']} {s.get('name') or s['id']} turns with a {worst[0]:.1f} m radius (narrower than it is wide: kinks or folds)")
# lots
zp = {}
for z in L["zones"]:
    if len(z["pts"]) < 3: add("lot", *z["pts"][0], f"zone {z['id']} has fewer than 3 corners", "bad"); continue
    g0 = Polygon(z["pts"])
    if not g0.is_valid: add("lot", g0.representative_point().x, g0.representative_point().y, f"zone {z['id']} outline crosses itself ({explain_validity(g0).split('[')[0]})", "bad")
    g = g0.buffer(0); zp[z["id"]] = g
    if g.area < 20: add("lot", g.centroid.x, g.centroid.y, f"zone {z['id']} is tiny ({g.area:.0f} m²)")
    rd = unary_union([rpoly[s["id"]] for s in roads if rpoly[s["id"]].intersects(g)]) if roads else None
    if rd is not None and not rd.is_empty and g.area > 0:
        cut = g.difference(rd.buffer(z.get("rules", {}).get("inset_from_road_m", 0)))
        if cut.area < 0.3 * g.area: add("lot", g.centroid.x, g.centroid.y, f"zone {z['id']} is {100 - 100 * cut.area / g.area:.0f} % road: after the road cut little of it is left")
        if isinstance(cut, MultiPolygon) and len([p for p in cut.geoms if p.area > 10]) > 1: add("lot", g.centroid.x, g.centroid.y, f"zone {z['id']} is split in pieces by a road")
zk = list(zp)
for i in range(len(zk)):
    for j in range(i + 1, len(zk)):
        o = zp[zk[i]].intersection(zp[zk[j]]).area
        if o > 5: c = zp[zk[i]].intersection(zp[zk[j]]).centroid; add("lot/lot", c.x, c.y, f"lots {zk[i]} and {zk[j]} overlap by {o:.0f} m² (harmless for paint, but one is redundant)")
# terrain: buildings on uneven ground, new roads on steep ground
for b in L["buildings"]:
    g = bpoly(b, "ground") if SH.get(b["type"], {}).get("ground") else bp[b["id"]]
    x0, y0, x1, y1 = g.bounds; xs, ys = np.meshgrid(np.arange(x0, x1 + 1, 2.0), np.arange(y0, y1 + 1, 2.0))
    m = np.array([g.contains(Point(x, y)) for x, y in zip(xs.ravel(), ys.ravel())])
    if m.sum() < 3: continue
    z = zat(xs.ravel()[m], ys.ravel()[m]); rg = z.max() - z.min()
    if rg > 2.5 and b.get("type", "").find("bridge") < 0:
        c = g.centroid; add("uneven ground", c.x, c.y, f"{label(b)} stands on ground that varies {rg:.1f} m under it (floating or buried edges)", "bad" if rg > 5 else "warn")
for s in roads + paths:
    if s.get("src", "").startswith("osm") or s.get("src") == "build": continue        # pipeline roads were graded into the terrain
    c = np.array(LineString(curves[s["id"]]).segmentize(2.0).coords); z = zat(c[:, 0], c[:, 1]); d = np.hypot(*np.diff(c, axis=0).T)
    gr = np.abs(np.diff(z)) / np.maximum(d, 0.1); k = int(np.argmax(gr))
    sm = np.convolve(gr, np.ones(5) / 5, "same"); k = int(np.argmax(sm))
    if sm[k] > 0.15: add("steep new road", c[k][0], c[k][1], f"{s['kind']} {s.get('name') or s['id']} (drawn in the editor) runs over {100 * sm[k]:.0f} % grade here: terrain is not graded to it yet")
# play area, unknown types
p0, p1, p2, p3 = L.get("play") or [0, 0, 2048, 2048]
play = Polygon([(p0, p1), (p2, p1), (p2, p3), (p0, p3)])
for b in L["buildings"]:
    if not play.contains(bp[b["id"]].centroid): add("outside", b["x"], b["y"], f"{label(b)} is outside the playable area (backdrop only)", "info")
    if b["type"] not in OFFS: add("type", b["x"], b["y"], f"{label(b)}: type has no footprint in the catalogue", "bad")
# --- report ---
order = {"bad": 0, "warn": 1, "info": 2}
found.sort(key=lambda f: (order[f["sev"]], f["kind"], f["y"], f["x"]))
for i, f in enumerate(found, 1): f["n"] = i
from collections import Counter
print(f"{len(L['spines'])} splines, {len(L['zones'])} zones, {len(L['buildings'])} buildings -> {len(found)} findings: {dict(Counter(f['kind'] for f in found))}")
for f in found: print(f"C{f['n']:<3} {f['sev']:4} {f['kind']:18} ({f['x']:.0f}, {f['y']:.0f})  {f['text']}")
json.dump(found, open(os.path.splitext(a.layout)[0] + "_check.json", "w"), indent=0)
if a.markup:
    mk = json.load(open(a.markup)) if os.path.exists(a.markup) else {"strokes": [], "notes": []}
    mk["notes"] = [n for n in mk.get("notes", []) if not str(n.get("text", "")).startswith("C") or not n.get("claude")]
    for f in found:
        if f["sev"] == "info": continue
        mk["notes"].append(dict(x=f["x"], y=f["y"], text=f"C{f['n']} {f['kind']}", detail=f["text"], sev=f["sev"], color="#ffffff" if f["sev"] == "warn" else "#ff5252", claude=True))
    tmp = a.markup + ".tmp"; json.dump(mk, open(tmp, "w")); os.replace(tmp, a.markup)
    print("markup notes written:", a.markup)
