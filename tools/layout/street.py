"""street.py - a road's own street settings (Select › a road › Street: kerbs, sidewalks, lights; user 15 Dec 11:43).

A road with a `street` dict is dressed at export from it, so the dressing always follows the road's current shape:
  kerbs              true/false: the kerb fences along its edges (export.py lays them, as for streetscape.py's streets)
  sidewalks          none | left | right | both (left/right as seen going from the road's first point to its last)
  sidewalk_material  the paint of the sidewalk (a tile name, default asphalt_sandy_1 as the stock sidewalks)
  sidewalk_width_m   1.5; sidewalk_gap_m: the verge between the road's edge and the sidewalk, 2.0 (Fort Worth)
  lights             none | left | right | both | staggered: street lights every light_step_m (35) on those sides (staggered: one
                     every 35 m, sides alternating), the arm over the road
A road without `street` keeps the automatic dressing (streetscape.py's sidewalks and kerbs on house streets, decorate.py's
lights and poles); with it, those tools leave the road alone. Sidewalks stop 3 m short of other roads and 0.5 m clear of
buildings and lots (the streetscape rules); lights keep 1.5 m off other roads and 1 m off buildings."""
import os, json, math
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
import scene

HERE = os.path.dirname(os.path.abspath(__file__))
SIDES = {"left": (1,), "right": (-1,), "both": (1, -1), "none": ()}
DEF = dict(kerbs=False, sidewalks="none", sidewalk_material="asphalt_sandy_1", sidewalk_width_m=1.5, sidewalk_gap_m=2.0,
           lights="none", light_type="street_light_7b", light_step_m=35.0)
SIDEWALK_MATERIALS = ["asphalt_sandy_1", "tiles_city_1", "tiles_city_2a", "tiles_city_3_dirty", "lgnbs_concrete_1", "asphalt_1"]


def settings(s):
    """the road's street settings with the defaults filled in, or None for an automatic road"""
    st = s.get("street")
    return dict(DEF, **st) if isinstance(st, dict) and s.get("kind") == "road" else None


def _lines(g):
    if g.is_empty: return []
    if g.geom_type == "LineString": return [g]
    return [x for x in getattr(g, "geoms", []) if x.geom_type == "LineString"]


def apply(sc, say=print):
    """adds the dressing of every road with street settings to the scene (in memory, for export): sidewalk paths, street
    lights as buildings, `kerbs` on the road; streetscape's own sidewalks along such a road are dropped. -> counts"""
    roads = [s for s in sc["spines"] if s.get("kind") == "road" and len(s.get("pts", [])) >= 2]
    custom = [s for s in roads if settings(s)]
    if not custom: return dict(roads=0, sidewalks=0, lights=0)
    cur = {s["id"]: LineString(scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd"))) for s in roads}
    rpoly = {s["id"]: cur[s["id"]].buffer(s["width_m"] / 2, cap_style=2) for s in roads}
    real = [b for b in sc.get("buildings", []) if not str(b.get("src", "")).startswith(("decor:", "street:"))]
    blds = unary_union([Polygon(q) for b in real for q in scene.building_polys(b, 0.0) if len(q) >= 3]) if real else Polygon()
    zones = unary_union([Polygon(z["pts"]).buffer(0) for z in sc.get("zones", []) if len(z.get("pts", [])) >= 3]) if sc.get("zones") else Polygon()
    try: OFFS = json.load(open(os.path.join(HERE, "..", "data", "catalogue", "footprint_offsets.json")))
    except Exception: OFFS = {}
    sb = sc.setdefault("buildings", []); new_sp = []; n_sw = n_l = 0; drop = set()
    for s in custom:
        st = settings(s); ln = cur[s["id"]]; hw = s["width_m"] / 2
        s["kerbs"] = bool(st["kerbs"])
        w, gap = float(st["sidewalk_width_m"]), float(st["sidewalk_gap_m"]); off = hw + gap + w / 2
        near = [o for o in roads if o["id"] != s["id"] and rpoly[o["id"]].distance(ln) < off + w + 5]
        others = unary_union([rpoly[o["id"]] for o in near]) if near else Polygon()
        band = ln.buffer(hw + gap + w + 1.5)
        for p in sc["spines"]:                                           # streetscape's sidewalks along this road: replaced
            if str(p.get("src", "")).startswith("gen:sidewalk") and len(p.get("pts", [])) >= 2:
                g = LineString(p["pts"])
                if g.length > 0 and g.intersection(band).length > 0.8 * g.length: drop.add(id(p))
        sw_sides = SIDES.get(st["sidewalks"], ())
        if sw_sides:
            block = unary_union([others.buffer(3.0), blds.buffer(0.5), zones.buffer(0.5)])
            for side in sw_sides:
                g = ln.offset_curve(side * off, join_style=1)
                for piece in _lines(g.difference(block)) if not g.is_empty else []:
                    if piece.length < 6: continue
                    n_sw += 1; piece = piece.simplify(0.3)
                    new_sp.append(dict(id=f"street_{s['id']}_sw{n_sw}", kind="path", cls="sidewalk", name="", width_m=w, smooth=False,
                                       material=st["sidewalk_material"], pts=[[round(x, 2), round(y, 2)] for x, y in piece.coords], src="street:" + s["id"]))
        lt = st["lights"]; step = max(10.0, float(st["light_step_m"]))
        runs = [(1, 0.0, 2 * step), (-1, step, 2 * step)] if lt == "staggered" else [(sd, 0.0, step) for sd in SIDES.get(lt, ())]   # (side, start, every)
        for side, start, every in runs:
            has_sw = side in sw_sides
            lo = hw + (gap / 2 if gap >= 1.2 else gap + w + 0.6) if has_sw else hw + 1.5      # in the verge, else behind the sidewalk
            d = min(step / 2, max(3.0, ln.length / 2)) + start; k = 0
            while d < ln.length - 2:
                p = ln.interpolate(d); q = ln.interpolate(min(d + 1, ln.length)); a = math.atan2(q.y - p.y, q.x - p.x)
                nx, ny = -math.sin(a) * side, math.cos(a) * side; x, y = p.x + nx * lo, p.y + ny * lo
                pt = LineString([(x, y), (x + 0.01, y)])
                if not (others.buffer(1.5).intersects(pt) or blds.buffer(1.0).intersects(pt)):
                    typ = st["light_type"]; yaw = math.degrees(math.atan2(ny, nx))           # the model's +x away from the road (decorate.py)
                    o = OFFS.get(typ); o = o if isinstance(o, list) else [0, 0, 1, 1]; th = math.radians(yaw)
                    bx = x - (o[0] * math.cos(th) - o[1] * math.sin(th)); by = y - (o[0] * math.sin(th) + o[1] * math.cos(th))
                    k += 1; n_l += 1
                    sb.append(dict(id=f"street_{s['id']}_l{side}_{k}", type=typ, x=round(bx, 2), y=round(by, 2), yaw_deg=round(yaw % 360, 1), hand=False, src="street:" + s["id"]))
                d += every
    if drop: sc["spines"] = [p for p in sc["spines"] if id(p) not in drop]
    sc["spines"] += new_sp
    say(f"street settings: {len(custom)} roads, {n_sw} sidewalk pieces, {n_l} lights" + (f", {len(drop)} automatic sidewalk pieces replaced" if drop else ""))
    return dict(roads=len(custom), sidewalks=n_sw, lights=n_l)
