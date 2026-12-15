"""from_osm.py <map.json> <osm.json> <base_build> <out_layout.json> - seed a layout straight from OSM (Chattanooga, 19 Nov;
Los Alamos went through shape_terrain/make_terrain and from_build.py instead, 📄5.2c phase A).
  bridges  every OSM bridge way that crosses the river (map `river.water_mask`) is grouped with the pieces of the same
           bridge (crossings within 60 m); one straight deck spine per bridge, fitted through the water crossings, from
           10 m before the water to 10 m after; deck top = the higher bank's ground + 0.3 m (game metres). `foot: true` if every
           piece is a footway/path/cycleway.
  roads    OSM highways mapped to road_classes.json classes; the parts of bridge ways over the deck are cut out, so the
           approaches end at the deck. lanes from OSM where given. Everything clipped to the map square.
  paths    footway/path/pedestrian/cycleway/steps, except OSM sidewalks and crossings (streetscape.py makes its own).
  lots     amenity=parking areas.
Buildings are not seeded here (next step: stock types on the OSM outlines)."""
import sys, os, json, math, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import scene, landio
from shapely.geometry import LineString, Polygon, Point, box
from shapely.ops import unary_union
mp, oj, bd, outp = sys.argv[1:5]; R = os.path.join(os.path.dirname(HERE), "..")
cfg = json.load(open(mp)); s = cfg["scale"]; S = cfg["terrain_m"]; half = S / s / 2; cx, cr = cfg["terrain_centre_crop"]; x0, rS = cx - half, cr + half
c2g = lambda x, r: (round((x - x0) * s, 2), round((rS - r) * s, 2))
F = json.load(open(oj))["features"]; name = cfg["name"]
pc = cfg["play_crop"]; a, b_ = c2g(pc[0], pc[1]), c2g(pc[2], pc[3])
sc = scene.new(name, S, [round(min(a[0], b_[0])), round(min(a[1], b_[1])), round(max(a[0], b_[0])), round(max(a[1], b_[1]))])
d = open(os.path.join(bd, name + ".land"), "rb").read(); _, hm, Hg = landio.read_height(d); Hg = Hg.astype(float)
zat = lambda x, y: float(Hg[min(S, max(0, int(round(y)))), min(S, max(0, int(round(x))))])
_wm = (cfg.get("river") or {}).get("water_mask") or cfg.get("osm_water_mask")       # a map without a river config: the OSM water (New map › real place)
try: Wm = np.load(os.path.join(R, _wm)) if _wm else np.zeros((1, 1), bool)
except ValueError: Wm = np.zeros((1, 1), bool)                              # a mask saved as None by an older editor (a place with no OSM features): no water
if Wm.ndim != 2: Wm = np.zeros((1, 1), bool)
RAW = np.load(os.path.join(R, (cfg.get("river") or {}).get("raw_dem", cfg["dem"]))); ZMIN = json.load(open(os.path.join(bd, name + ".build.json")))["zmin_real"]; BASE = cfg["base_height_m"]
FOOT_PIECE = cfg.get("bridge", {}).get("foot_piece")
def in_water(x, r): xi, ri = int(round(x)), int(round(r)); return 0 <= ri < Wm.shape[0] and 0 <= xi < Wm.shape[1] and bool(Wm[ri, xi])
MAP = box(1, 1, S - 1, S - 1)
CLS = {"motorway": "primary", "trunk": "primary", "primary": "primary", "secondary": "secondary", "tertiary": "tertiary",
       "motorway_link": "secondary_link", "trunk_link": "secondary_link", "primary_link": "secondary_link", "secondary_link": "secondary_link",
       "tertiary_link": "secondary_link", "residential": "residential", "living_street": "residential", "unclassified": "unclassified",
       "service": "service", "track": "track"}
WALK = {"footway", "path", "pedestrian", "cycleway", "steps"}
def game_line(pts):
    g = LineString([c2g(*p) for p in pts]).intersection(MAP)
    return [g] if g.geom_type == "LineString" else [x for x in getattr(g, "geoms", []) if x.geom_type == "LineString"]
# --- bridges over the river ---
cross = []                                                               # (way, crossing points in crop coords)
for f in F:
    t = f["tags"]
    if not t.get("bridge") or not (t.get("highway") in CLS or t.get("highway") in WALK): continue
    P = np.array(f["pts"], float); seg = []
    for (x1, r1), (x2, r2) in zip(P, P[1:]):
        n = max(2, int(math.dist((x1, r1), (x2, r2)) / 2))
        for k in range(n): u = k / n; x, r = x1 + (x2 - x1) * u, r1 + (r2 - r1) * u; seg.append((x, r, in_water(x, r)))
    wet = [(x, r) for x, r, w in seg if w]
    if len(wet) > 20: cross.append((f, np.array(wet)))
groups = []
for f, wet in cross:
    c = wet.mean(0)
    for g in groups:
        if np.linalg.norm(g["c"] - c) < 60: g["ways"].append(f); g["pts"] = np.vstack([g["pts"], wet]); g["c"] = g["pts"].mean(0); break
    else: groups.append(dict(ways=[f], pts=wet, c=c))
deck_cut = []
for i, g in enumerate(groups):
    P = g["pts"]; c = P.mean(0); u = np.linalg.svd(P - c)[2][0]
    allp = np.vstack([np.array(w["pts"], float) for w in g["ways"]]); t = (allp - c) @ u
    # user, 19 Nov: real bridges run from abutment to abutment, where the ground reaches the deck (lidar has the ground, not
    # the deck); the OSM bridge ways end there. Deck ends = the extremes of all the bridge's ways along the axis.
    e1, e2 = c + u * t.min(), c + u * t.max()
    ga, gb = c2g(*e1), c2g(*e2)
    if not (MAP.contains(Point(ga)) and MAP.contains(Point(gb))): continue
    zr = lambda e: float(np.max(RAW[int(e[1]) - 2:int(e[1]) + 3, int(e[0]) - 2:int(e[0]) + 3]))
    ta, tb = (zr(e1) - ZMIN) * s + BASE + 0.2, (zr(e2) - ZMIN) * s + BASE + 0.2
    top = max(ta, tb)
    names = [w["tags"].get("name") for w in g["ways"] if w["tags"].get("name")]; nm = max(set(names), key=names.count) if names else f"bridge {i}"
    foot = all(w["tags"].get("highway") in WALK for w in g["ways"])
    sc["spines"].append(dict(id=f"bridge_{i}", kind="bridge", cls="bridge", name=nm, width_m=18 if not foot else 12, surface="deck", top_m=round(top, 2),
                             top_ends_m=[round(ta, 2), round(tb, 2)], foot=foot, **({"piece": FOOT_PIECE} if foot and FOOT_PIECE else {}),
                             pts=[list(ga), list(gb)], src="osm:" + ",".join(w["id"] for w in g["ways"])))
    deck_cut.append(LineString([ga, gb]).buffer(12, cap_style=2))
    print(f"bridge {nm}: {math.dist(ga, gb):.0f} m in game, ends {ta:.2f} / {tb:.2f}, {'foot only' if foot else 'road'}, {len(g['ways'])} OSM ways", flush=True)
DECK = unary_union(deck_cut) if deck_cut else Polygon()
# --- land bridges (user, 20 Nov: underpasses broken, approach roads at crazy angles) ---
# OSM bridge=yes highways that do not cross the river: a parallel carriageway or approach viaduct of a river bridge is part
# of that deck (dropped, it used to be graded on the ground beside the deck); one that crosses something else becomes its own
# deck (straight chords, ends at the lidar ground) when the lidar ground under it is clearly lower; otherwise a plain road.
g2c = lambda x, y: (x / s + x0, rS - y / s)                                    # game -> crop
zraw = lambda x, y: float(RAW[min(RAW.shape[0] - 1, max(0, int(round(g2c(x, y)[1])))), min(RAW.shape[1] - 1, max(0, int(round(g2c(x, y)[0]))))])
zgame = lambda zr_: (zr_ - ZMIN) * s + BASE
def zend(x, y):                                                                # max raw ground within 2 crop m of a point, game m
    cx_, cr_ = g2c(x, y); return (float(np.max(RAW[int(cr_) - 2:int(cr_) + 3, int(cx_) - 2:int(cx_) + 3])) - ZMIN) * s + BASE
RIVER_DECKS = [(sp["pts"][0], sp["pts"][1]) for sp in sc["spines"] if sp["kind"] == "bridge"]
pl = sc["play"]; NEAR = box(pl[0] - 60, pl[1] - 60, pl[2] + 60, pl[3] + 60)
def along_lat(q, a, b):
    L = math.dist(a, b); ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    return (q[0] - a[0]) * ux + (q[1] - a[1]) * uy, -(q[0] - a[0]) * uy + (q[1] - a[1]) * ux, L
def part_of_river_deck(g):
    for a, b in RIVER_DECKS:
        pts = [g.interpolate(f, normalized=True).coords[0] for f in np.linspace(0, 1, 11)]
        al = [along_lat(q, a, b) for q in pts]
        (x1, y1), (x2, y2) = g.coords[0], g.coords[-1]
        dang = (math.degrees(math.atan2(y2 - y1, x2 - x1) - math.atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90
        if abs(dang) > 25: continue                                                # crosses the deck's line: not part of it
        if np.mean([(-40 <= t <= L + 40) and abs(v) <= 30 for t, v, L in al]) >= 0.7:
            ts = [along_lat(q, a, b)[0] for q in g.coords]; EXT.setdefault((tuple(a), tuple(b)), []).extend(ts); return True
    return False
EXT = {}
grp_ids = {w["id"] for g in groups for w in g["ways"]}; ABSORBED = set(); OVER = {}; nover = 0; CAND = []
for f in F:
    t = f["tags"]
    if not t.get("bridge") or f["id"] in grp_ids or t.get("highway") not in CLS: continue
    for g in game_line(f["pts"]):
        if g.is_empty or not g.intersects(NEAR): continue
        if part_of_river_deck(g): ABSORBED.add(f["id"]); continue
        for ch in [LineString(cs) for cs in zip(list(g.simplify(3.0).coords)[:-1], list(g.simplify(3.0).coords)[1:])]:
            if ch.length < 12: continue
            (ax, ay), (bx, by) = ch.coords[0], ch.coords[-1]; ta, tb = zend(ax, ay) + 0.2, zend(bx, by) + 0.2
            clr = max((ta + (tb - ta) * k / 10) - zgame(zraw(*ch.interpolate(k / 10, normalized=True).coords[0])) for k in range(2, 9))
            if clr < 4.5: continue                                         # a culvert or the lidar kept the deck: plain road
            OVER.setdefault(f["id"], []).append(ch); CAND.append(dict(f=f, ch=ch))
# parallel carriageways of one overpass become one deck (user, 20 Nov: two overlapping decks at different heights were a mess)
groups_o = []
for cd in CAND:
    (x1, y1), (x2, y2) = cd["ch"].coords[0], cd["ch"].coords[-1]; ang = math.atan2(y2 - y1, x2 - x1)
    for go in groups_o:
        g0 = go[0]["ch"]; (a1, b1), (a2, b2) = g0.coords[0], g0.coords[-1]; ang0 = math.atan2(b2 - b1, a2 - a1)
        da = abs((math.degrees(ang - ang0) + 90) % 180 - 90)
        mx, my = cd["ch"].interpolate(0.5, normalized=True).coords[0]; lat_ = abs(along_lat((mx, my), g0.coords[0], g0.coords[-1])[1])
        if da < 20 and lat_ < 32 and cd["ch"].distance(g0) < 32: go.append(cd); break   # neighbours (user, 21 Nov: two decks with a gap and doubled railings) -> one structure
    else: groups_o.append([cd])
for go in groups_o:
    P_ = np.array([q for cd in go for q in cd["ch"].coords]); c_ = P_.mean(0); u_ = np.linalg.svd(P_ - c_)[2][0]; t_ = (P_ - c_) @ u_
    lats = [along_lat(cd["ch"].interpolate(0.5, normalized=True).coords[0], tuple(c_), tuple(c_ + u_))[1] for cd in go]
    rows = 2 if max(lats) - min(lats) >= 15 else 1                       # carriageways 10+ m apart: two decks side by side
    # user, 21 Nov: roads passing under ran right at the deck ends; extend the deck so every road under it clears the end by 8 m
    t0, t1 = t_.min(), t_.max(); nrm_ = np.array([-u_[1], u_[0]]); half_w = 9.95 * rows
    for f2 in F:
        h2 = f2["tags"].get("highway")
        if h2 not in CLS or f2["tags"].get("bridge") or any(f2["id"] == cd["f"]["id"] for cd in go): continue
        for g2 in game_line(f2["pts"]):
            if g2.is_empty: continue
            Q = np.array(g2.coords); tq = (Q - c_) @ u_; vq = (Q - c_) @ nrm_
            near = np.abs(vq) <= half_w + 2
            if not near.any() or not ((tq[near] > t0 + 2) & (tq[near] < t1 - 2)).any(): continue    # not under this deck
            if min(np.hypot(*(Q[0] - (c_ + u_ * t0))), np.hypot(*(Q[0] - (c_ + u_ * t1))), np.hypot(*(Q[-1] - (c_ + u_ * t0))), np.hypot(*(Q[-1] - (c_ + u_ * t1)))) < 15: continue   # an approach
            hw2 = 6
            t0 = min(t0, tq[near].min() - hw2 - 12); t1 = max(t1, tq[near].max() + hw2 + 12)
    t0 = max(t0, t_.min() - 25); t1 = min(t1, t_.max() + 25)
    (ax, ay), (bx, by) = c_ + u_ * t0, c_ + u_ * t1; ta, tb = zend(ax, ay) + 0.2, zend(bx, by) + 0.2
    nm = next((cd["f"]["tags"].get("name") for cd in go if cd["f"]["tags"].get("name")), "") or f"overpass {go[0]['f']['id']}"
    nover += 1; ch = LineString([(ax, ay), (bx, by)])
    sc["spines"].append(dict(id=f"over_{go[0]['f']['id']}_{nover}", kind="bridge", cls="bridge", name=nm, width_m=18 + 19.9 * (rows - 1), rows=rows, surface="deck",
                             top_m=round(max(ta, tb), 2), top_ends_m=[round(ta, 2), round(tb, 2)], foot=False, overpass=True, pts=[[ax, ay], [bx, by]],
                             src="osm:" + ",".join(cd["f"]["id"] for cd in go)))
    deck_cut.append(ch.buffer(12 + 10 * (rows - 1), cap_style=2))
    print(f"overpass {nm}: {ch.length:.0f} m from {len(go)} ways, {rows} deck row(s), ends {ta:.2f} / {tb:.2f}", flush=True)
print(f"land bridges: {len(ABSORBED)} OSM ways absorbed into river decks, {nover} overpass decks", flush=True)
# user, 21 Nov (Veterans, satellite): the approach viaducts absorbed above are part of the bridge, so the deck runs over their
# extent too (over Frazier Avenue to the Barton junction in the north, down to Georgia Avenue in the south)
for sp in [q for q in sc["spines"] if q["kind"] == "bridge" and not q.get("overpass")]:
    a, b = tuple(sp["pts"][0]), tuple(sp["pts"][1]); ts = EXT.get((a, b))
    if not ts: continue
    L = math.dist(a, b); ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L; t0, t1 = min(0.0, min(ts)), max(L, max(ts))
    if t0 > -1 and t1 < L + 1: continue
    na, nb = (a[0] + ux * t0, a[1] + uy * t0), (a[0] + ux * t1, a[1] + uy * t1)
    ta, tb = (zend(*na) + 0.2) if t0 < -1 else sp["top_ends_m"][0], (zend(*nb) + 0.2) if t1 > L + 1 else sp["top_ends_m"][1]
    print(f"deck {sp['name']}: extended {-t0:.0f} m at a and {t1 - L:.0f} m at b over its approach viaducts; ends {ta:.2f} / {tb:.2f}", flush=True)
    sp["pts"] = [list(na), list(nb)]; sp["top_ends_m"] = [round(ta, 2), round(tb, 2)]; sp["top_m"] = round(max(ta, tb), 2)
    deck_cut.append(LineString([na, nb]).buffer(12, cap_style=2))
RIVER_DECKS = [(sp["pts"][0], sp["pts"][1]) for sp in sc["spines"] if sp["kind"] == "bridge" and not sp.get("overpass")]
DECKS_ALL = unary_union(deck_cut) if deck_cut else Polygon()
# other roads are cut only where a deck is near the ground (its landings); under the span they pass underneath
land = []
for sp in [q for q in sc["spines"] if q["kind"] == "bridge"]:
    a, b = sp["pts"][0], sp["pts"][1]; L = math.dist(a, b); ta, tb = sp["top_ends_m"]; ss = np.arange(0, L + 0.01, 2.0); low = []
    for s_ in ss:
        q = (a[0] + (b[0] - a[0]) * s_ / L, a[1] + (b[1] - a[1]) * s_ / L); low.append(ta + (tb - ta) * s_ / L - zgame(zraw(*q)) < 4.5)
    k = 0
    while k < len(ss):
        if low[k]:
            j = k
            while j + 1 < len(ss) and low[j + 1]: j += 1
            s0, s1 = max(0, ss[k] - 1), min(L, ss[j] + 1)
            land.append(LineString([(a[0] + (b[0] - a[0]) * s0 / L, a[1] + (b[1] - a[1]) * s0 / L), (a[0] + (b[0] - a[0]) * s1 / L, a[1] + (b[1] - a[1]) * s1 / L)]).buffer(12, cap_style=2))
            k = j + 1
        else: k += 1
LAND = unary_union(land) if land else Polygon()
# --- roads, paths, lots ---
nr = np_ = nl = 0
for f in F:
    t = f["tags"]; hw = t.get("highway")
    if t.get("tunnel") in ("yes", "building_passage"): continue
    if hw in CLS:
        cls = CLS[hw]; svc = t.get("service")
        if hw == "service" and svc == "parking_aisle": cls = "parking_aisle"
        elif hw == "service" and svc in ("driveway", "drive-through"): cls = "driveway"
        if f["id"] in ABSORBED or f["id"] in OVER: continue
        own = f["id"] in grp_ids
        for k, g in enumerate(game_line(f["pts"])):
            cut = DECKS_ALL if own else LAND
            g2 = g.difference(cut) if not cut.is_empty else g
            for j, p in enumerate([g2] if g2.geom_type == "LineString" else list(getattr(g2, "geoms", []))):
                if p.length < 3: continue
                if own and any(abs(along_lat(q, a_, b_)[1]) <= 30 for a_, b_ in RIVER_DECKS for q in (p.coords[0], p.coords[-1])): continue   # leftover of the deck's own way
                sp = dict(id=f"road_{f['id']}" + (f"_{k}_{j}" if (k or j) else ""), kind="road", cls=cls, name=t.get("name", ""), pts=[list(c) for c in p.coords],
                          surface="gravel" if hw == "track" or t.get("surface") in ("unpaved", "dirt", "gravel", "ground") else "asphalt", src=f"osm:{f['id']}")
                if t.get("lanes", "").isdigit(): sp["lanes"] = int(t["lanes"]); sp["lanes_set"] = True
                if t.get("oneway") == "yes": sp["oneway"] = True
                sc["spines"].append(sp); nr += 1
    elif hw in WALK and t.get("footway") not in ("sidewalk", "crossing") and not (t.get("bridge") and any(f in g["ways"] for g in groups)):
        for k, g in enumerate(game_line(f["pts"])):
            g2 = g.difference(LAND) if not LAND.is_empty else g
            for j, p in enumerate([g2] if g2.geom_type == "LineString" else list(getattr(g2, "geoms", []))):
                if p.length < 4: continue
                sc["spines"].append(dict(id=f"path_{f['id']}" + (f"_{k}_{j}" if (k or j) else ""), kind="path", cls="footway", width_m=2.5, surface="concrete",
                                         name=t.get("name", ""), pts=[list(c) for c in p.coords], src=f"osm:{f['id']}")); np_ += 1
    elif t.get("amenity") == "parking" and f["closed"] and not f.get("rel"):
        q = Polygon([c2g(*p) for p in f["pts"]]).buffer(0).intersection(MAP)
        if q.geom_type == "Polygon" and q.area > 150:
            sc["zones"].append(dict(id=f"lot_{f['id']}", kind="lot", pts=[list(c) for c in list(q.exterior.coords)[:-1]], rules=dict(inset_from_road_m=0.0), src=f"osm:{f['id']}")); nl += 1
# road widths from the classes (standardize_roads.py refines them)
RC = {c["cls"]: c for c in json.load(open(os.path.join(HERE, "road_classes.json")))["classes"]}
for p in sc["spines"]:
    if p["kind"] == "road": p.setdefault("width_m", RC.get(p["cls"], {}).get("width", 6))
sc["sources"] = dict(osm=oj, built_from=bd, tool="from_osm.py")
scene.save(sc, outp); print(f"wrote {outp}: {len(groups)} bridge groups, {nr} road spines, {np_} paths, {nl} lots")
