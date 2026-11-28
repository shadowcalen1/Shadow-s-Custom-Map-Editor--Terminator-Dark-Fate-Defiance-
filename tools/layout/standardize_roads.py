"""standardize_roads.py <layout.json> [--classify-editor] [--dry] - apply the road standards (road_classes.json) to a layout
(📄5.2b): every road and path gets its class's width; its material follows the class unless a `material` is set on the
spine. --classify-editor first gives roads drawn in the editor with the default class a class from their shape:
mostly inside lots (>= 50 %, >= 15 m) -> parking_aisle; >= 100 m with both ends on other roads -> residential; else
service. Explicit {"id": cls} overrides in <layout>_road_classes.json win. Writes atomically; keeps a .bak."""
import sys, os, json, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import scene
from shapely.geometry import LineString, Polygon, Point
from shapely.ops import unary_union
lp = sys.argv[1]; L = scene.load(lp); RC = json.load(open(os.path.join(HERE, "road_classes.json"))); CLS = {c["cls"]: c for c in RC["classes"]}
ov_p = os.path.splitext(lp)[0] + "_road_classes.json"; OV = json.load(open(ov_p)) if os.path.exists(ov_p) else {}
cur = {s["id"]: LineString(scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd"))) for s in L["spines"] if len(s["pts"]) > 1 and s["kind"] != "bridge"}
lots = unary_union([Polygon(z["pts"]).buffer(0) for z in L["zones"] if len(z["pts"]) > 2])
changed = []
for s in L["spines"]:
    if s["kind"] == "bridge" or s["id"] not in cur: continue
    old = (s.get("cls"), s["width_m"])
    if "--classify-editor" in sys.argv and s["kind"] == "road" and s.get("src") == "editor" and s.get("cls") in (None, "", "service") and not s.get("cls_set"):
        ln = cur[s["id"]]; fl = ln.intersection(lots).length / max(ln.length, 1e-6)
        joined = [any(o["id"] != s["id"] and o["kind"] == "road" and o["id"] in cur and cur[o["id"]].distance(Point(e)) < 1.0 for o in L["spines"]) for e in (s["pts"][0], s["pts"][-1])]
        s["cls"] = "parking_aisle" if fl >= 0.5 and ln.length >= 15 else "residential" if ln.length >= 100 and all(joined) else "service"
    if s["id"] in OV: s["cls"] = OV[s["id"]]
    if s["kind"] == "path" and s.get("cls") not in CLS: s["cls"] = "footway"
    c = CLS.get(s.get("cls"))
    nl = RC.get("name_lanes", {}).get(s.get("name") or "")
    if nl and s["kind"] == "road" and not s.get("lanes_set"): s["lanes"] = nl
    if c: s["width_m"] = c["width"]
    ln_ = s.get("lanes") or (c or {}).get("lanes")
    if s["kind"] == "road" and ln_ and ln_ >= 3: s["width_m"] = ln_ * RC.get("lane_width_m", 3.0)
    elif s["kind"] == "road" and ln_ and (c or {}).get("lanes", 2) >= 3: s["width_m"] = 8.0              # a 2-lane stretch of a multi-lane class
    if (s.get("cls"), s["width_m"]) != old: changed.append((s["id"], s.get("name") or "", old, (s.get("cls"), s["width_m"])))
# divided roads: a primary/secondary/tertiary spine running 6-30 m beside another such spine for 2/3 of its length is one carriageway
CW = RC.get("carriageway", {}).get("width", 7); big = [s for s in L["spines"] if s["kind"] == "road" and s.get("cls") in ("primary", "secondary", "tertiary") and s["id"] in cur]
for s in big:
    ln = cur[s["id"]]; samp = [ln.interpolate(k / 20, normalized=True) for k in range(21)]; best = 0
    for o in big:
        if o["id"] == s["id"] or cur[o["id"]].distance(ln) > 30: continue
        best = max(best, sum(1 for p in samp if 6 < p.distance(cur[o["id"]]) < 30) / 21)
    was = (s.get("carriageway"), s["width_m"])
    if best >= 0.66 and ln.length >= 40: s["carriageway"] = True; s["width_m"] = CW if (s.get("lanes") or 4) <= 4 else (s["lanes"] // 2) * RC.get("lane_width_m", 3.0) + 1
    else: s.pop("carriageway", None)
    if (s.get("carriageway"), s["width_m"]) != was: changed.append((s["id"], s.get("name") or "", was, (s.get("carriageway"), s["width_m"])))
# one profile per street (user, 21 Nov: road types kept changing). OSM tags lanes per segment (turn lanes near junctions, untagged
# segments fall back to the class), and the carriageway test above is per segment, so short pieces by junctions flipped between a
# 7 m one-way carriageway and a 12 m two-way road. Segments of one named street that touch end to end form a chain; pieces under
# HARM_M take the chain's length-weighted most common profile (class, carriageway, lanes, width); longer ones keep their own.
HARM_M = 200.0
if "--no-harmonize" not in sys.argv:
    R_ = [s for s in L["spines"] if s["kind"] == "road" and s.get("name") and s["id"] in cur]
    par = {s["id"]: s["id"] for s in R_}
    def find(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    from collections import defaultdict
    byend = defaultdict(list)
    for s in R_:
        for e in (s["pts"][0], s["pts"][-1]): byend[(s["name"], round(e[0] / 3), round(e[1] / 3))].append(s["id"])
    for ids in byend.values():
        for i in ids[1:]: par[find(i)] = find(ids[0])
    chains = defaultdict(list)
    for s in R_: chains[find(s["id"])].append(s)
    nh = 0
    for ch in chains.values():
        if len(ch) < 2: continue
        wt = defaultdict(float)
        for s in ch: wt[(s.get("cls"), bool(s.get("carriageway")), s.get("lanes"), s["width_m"])] += cur[s["id"]].length
        cls_, cw_, ln_, w_ = max(wt, key=wt.get)
        for s in ch:
            if cur[s["id"]].length >= HARM_M or (s.get("cls"), bool(s.get("carriageway")), s.get("lanes"), s["width_m"]) == (cls_, cw_, ln_, w_): continue
            was = (s.get("cls"), s["width_m"]); s["cls"] = cls_; s["width_m"] = w_
            if ln_ is None: s.pop("lanes", None)
            else: s["lanes"] = ln_
            if cw_: s["carriageway"] = True
            else: s.pop("carriageway", None)
            changed.append((s["id"], s.get("name") or "", was, (s["cls"], s["width_m"]))); nh += 1
    print(f"harmonized {nh} short segments over {sum(1 for c in chains.values() if len(c) > 1)} street chains")
from collections import Counter
print(len(changed), "spines changed:", dict(Counter(f"{o[0]} {o[1]} -> {n[0]} {n[1]}" for _, _, o, n in changed)))
if "--dry" not in sys.argv:
    shutil.copyfile(lp, lp + ".bak"); scene.save(L, lp); print("written", lp)
