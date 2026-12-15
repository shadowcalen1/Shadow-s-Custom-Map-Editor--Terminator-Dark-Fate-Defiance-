"""streetscape.py <layout.json> [--dry] - house streets dressed like Fort Worth (📄5.2b, user 13 Nov 19:19): on every street
that serves houses (the nearest road of a house within 40 m), sidewalks on both sides behind a grass verge, a driveway and a
front walk for each house, and `kerbs: true` on the street (export.py lays the kerb fences, with gaps where driveways
and side streets meet it). Writes spines with src "gen:sidewalk" / "gen:driveway" / "gen:walk"; a re-run replaces them all.
Rules: sidewalk 1.5 m wide, its centre at half road width + 2.0 m verge + 0.75 m; cut 3 m short of crossing streets and
0.5 m clear of buildings, lots and sports zones; pieces under 6 m dropped. Driveway 3.5 m from the road edge to the house,
beside the front door (the side away from it), skipped if it would cross another building. Front walk 1.2 m from the door
nearest the street (only a door on the street side, walk under 20 m) straight to the sidewalk (or the road edge)."""
import sys, os, json, math, argparse
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import scene
from shapely.geometry import LineString, Polygon, Point, MultiLineString
from shapely.ops import unary_union, nearest_points
from shapely.strtree import STRtree
ap = argparse.ArgumentParser(); ap.add_argument("layout"); ap.add_argument("--dry", action="store_true"); A = ap.parse_args()
R = os.path.join(HERE, "..", ".."); L = scene.load(A.layout)
SH = json.load(open(os.path.join(R, "tools/data/catalogue/model_shapes.json"))); OFFS = json.load(open(os.path.join(R, "tools/data/catalogue/footprint_offsets.json")))
lab = json.load(open(os.path.join(R, "tools/data/catalogue/labels_auto.json"))); lab.update(json.load(open(os.path.join(R, "tools/data/catalogue/labels.json"))))
def say(*a): print(*a, flush=True)
L["spines"] = [s for s in L["spines"] if not str(s.get("src", "")).startswith("gen:")]
for s in L["spines"]: s.pop("kerbs", None)
VERGE, SW, DW, FW = 2.0, 1.5, 3.5, 1.2
STREET = ("residential", "unclassified", "service", "tertiary", "living_street")
def X(b):
    th = math.radians(b["yaw_deg"]); c, s_ = math.cos(th), math.sin(th); return lambda p: (b["x"] + p[0] * c - p[1] * s_, b["y"] + p[0] * s_ + p[1] * c)
def bpoly(b):
    sh = SH.get(b["type"]); f = X(b)
    if sh and sh.get("profile"):
        g = unary_union([Polygon([f(p) for p in P]).buffer(0) for P in sh["profile"] if len(P) >= 3])
        if not g.is_empty: return g
    o = OFFS.get(b["type"]); o = o if isinstance(o, list) else [0, 0, 8, 8]
    return Polygon([f((o[0] + i * o[2] / 2, o[1] + j * o[3] / 2)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
real = [b for b in L["buildings"] if not str(b.get("src", "")).startswith("decor:")]
BP = {b["id"]: bpoly(b) for b in real}
houses = [b for b in real if lab.get(b["type"], {}).get("role") == "house"]
roads = [s for s in L["spines"] if s["kind"] == "road" and len(s["pts"]) >= 2]
cur = {s["id"]: LineString(scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd"))) for s in roads}
street_ids = [s["id"] for s in roads if s.get("cls") in STREET]; st_tree = STRtree([cur[i] for i in street_ids])
serves = {}
for h in houses:
    g = BP[h["id"]]; j = st_tree.nearest(g.centroid)
    if j is None: continue
    sid = street_ids[int(j)]
    if cur[sid].distance(g) < 40: serves.setdefault(sid, []).append(h)
for s in roads:
    if s["id"] in serves and s.get("street"): serves.pop(s["id"])        # a road with its own street settings (street.py) is left alone
for s in roads:
    if s["id"] in serves: s["kerbs"] = True
say(f"{len(houses)} houses on {len(serves)} streets")
blds = unary_union(list(BP.values())); zones = unary_union([Polygon(z["pts"]).buffer(0) for z in L["zones"] if len(z["pts"]) >= 3]) if L["zones"] else Polygon()
road_polys = {s["id"]: cur[s["id"]].buffer(s["width_m"] / 2, cap_style=2) for s in roads}
def lines(g):
    if g.is_empty: return []
    if g.geom_type == "LineString": return [g]
    return [x for x in getattr(g, "geoms", []) if x.geom_type == "LineString"]
new = []; n = [0]
def spine(kind, cls, pts, w, src):
    n[0] += 1; new.append(dict(id=f"{src.split(':')[1]}_{n[0]}", kind=kind, cls=cls, name="", width_m=w, smooth=False, pts=[[round(x, 2), round(y, 2)] for x, y in pts], src=src))
# --- sidewalks ---
sidewalks = {}
for sid in serves:
    s = next(r for r in roads if r["id"] == sid); ln = cur[sid]; hw = s["width_m"] / 2; off = hw + VERGE + SW / 2
    others = unary_union([road_polys[o["id"]].buffer(3.0) for o in roads if o["id"] != sid and road_polys[o["id"]].distance(ln) < off + 5])
    block = unary_union([others, blds.buffer(0.5), zones.buffer(0.5)])
    for side in (1, -1):
        g = ln.offset_curve(side * off, join_style=1)
        if g.is_empty: continue
        g = g.difference(block)
        for piece in lines(g):
            if piece.length < 6: continue
            piece = piece.simplify(0.3); spine("path", "sidewalk", list(piece.coords), SW, "gen:sidewalk"); sidewalks.setdefault(sid, []).append(piece)
say(f"sidewalks: {sum(len(v) for v in sidewalks.values())} pieces, {sum(p.length for v in sidewalks.values() for p in v) / 1000:.1f} km")
# --- driveways and front walks ---
nd = nw = 0
for sid, hs in serves.items():
    s = next(r for r in roads if r["id"] == sid); ln = cur[sid]; hw = s["width_m"] / 2
    sw = unary_union(sidewalks.get(sid, [])) if sidewalks.get(sid) else None
    for h in hs:
        g = BP[h["id"]]; c = g.centroid; t = ln.project(c); foot = ln.interpolate(t); q = ln.interpolate(min(t + 1, ln.length)); p0 = ln.interpolate(max(t - 1, 0))
        ux, uy = q.x - p0.x, q.y - p0.y; l_ = math.hypot(ux, uy) or 1; ux, uy = ux / l_, uy / l_
        side = 1 if (-uy * (c.x - foot.x) + ux * (c.y - foot.y)) > 0 else -1; nx, ny = -uy * side, ux * side      # normal from the road towards the house
        f = X(h); ents = [f(e) for e in (SH.get(h["type"], {}).get("entries") or [])]
        door = min(ents, key=lambda e: ln.distance(Point(e))) if ents else None
        # driveway: on the side of the house away from the door, from the road edge to the house
        lat = ((door[0] - c.x) * ux + (door[1] - c.y) * uy) if door else 0.0
        half = max(abs((x - c.x) * ux + (y - c.y) * uy) for x, y in g.exterior.coords) if g.geom_type == "Polygon" else 6
        for k in ([-1, 1] if lat >= 0 else [1, -1]):
            o = k * max(half - DW / 2 - 0.5, 0); bx, by = c.x + ux * o, c.y + uy * o
            start = ln.interpolate(ln.project(Point(bx, by))); sx, sy = start.x + nx * (hw - 0.3), start.y + ny * (hw - 0.3)
            ray = LineString([(sx, sy), (sx + nx * 60, sy + ny * 60)]); hit = ray.intersection(g.buffer(0.3))
            if hit.is_empty: continue
            ex = min([Point(cc) for cc in (hit.coords if hit.geom_type == "LineString" else [pt for gg in getattr(hit, "geoms", []) for pt in gg.coords])], key=lambda p_: p_.distance(Point(sx, sy)), default=None)
            if ex is None: continue
            dl = LineString([(sx, sy), (ex.x, ex.y)])
            if dl.length < 2 or dl.length > 40 or dl.buffer(DW / 2).intersects(blds.difference(g.buffer(0.5))): continue
            spine("road", "driveway", list(dl.coords), DW, "gen:driveway"); nd += 1; break
        if door:                                                             # front walk: door straight to the sidewalk (or the road edge)
            dp = Point(door); tgt = nearest_points(dp, sw)[1] if sw is not None and sw.distance(dp) < 30 else None
            if tgt is None: e2 = ln.interpolate(ln.project(dp)); tgt = Point(e2.x + nx * (hw + 0.2), e2.y + ny * (hw + 0.2))
            wl = LineString([door, (tgt.x, tgt.y)])
            if ln.distance(dp) < ln.distance(c) and 1.5 < wl.length < 20 and not wl.buffer(FW / 2).intersects(blds.difference(g.buffer(0.8))): spine("path", "walk", list(wl.coords), FW, "gen:walk"); nw += 1
say(f"driveways {nd}, front walks {nw}")
L["spines"] += new
if not A.dry: scene.save(L, A.layout); say("written", A.layout)
