"""How each road meets each parking lot (user, 14 Nov, 📄6.2a): three kinds, read from the geometry; a road's `lot_mode`
(through / driveway / edge / none) overrides the guess for every lot it touches.
  through   the road runs inside the lot for >= THROUGH_M (a main aisle)
  driveway  one end of the road is in or at the lot, and it does not run along the lot's edge
  edge      the road runs along the lot's edge for >= EDGE_M within its half width + EDGE_GAP of it;
            'alongside' if the lot is thinner than THIN_M (parking strip along the road), else 'side' (a lot off the road)
Spines must already be sampled (export.py samples curves first)."""
from shapely.geometry import LineString, Polygon, Point
THROUGH_M, EDGE_M, EDGE_GAP, END_GAP, THIN_M = 12.0, 15.0, 3.5, 2.5, 9.0

def classify(sc):
    lots = [(z, Polygon(z["pts"]).buffer(0)) for z in sc["zones"]
            if z["kind"] == "lot" and len(z["pts"]) >= 3 and not z.get("material")]
    out = {}                                          # lot id -> list of (spine index, mode, sub)
    for z, g in lots:
        mr = g.minimum_rotated_rectangle; xs, ys = mr.exterior.coords.xy
        sides = sorted(((xs[i + 1] - xs[i]) ** 2 + (ys[i + 1] - ys[i]) ** 2) ** 0.5 for i in range(2))
        thin = sides[0] < THIN_M; res = []
        for i, p in enumerate(sc["spines"]):
            if p["kind"] != "road" or len(p["pts"]) < 2: continue
            L = LineString(p["pts"]); hw = p["width_m"] / 2
            if L.distance(g) > hw + EDGE_GAP: continue
            forced = p.get("lot_mode")
            if forced == "none": continue
            inside = L.intersection(g).length
            along = L.intersection(g.buffer(hw + EDGE_GAP)).length - inside
            end_in = any(g.buffer(END_GAP).contains(Point(e)) for e in (L.coords[0], L.coords[-1]))
            if forced in ("through", "driveway", "edge"): mode = forced
            elif inside >= THROUGH_M: mode = "through"
            elif along >= EDGE_M: mode = "edge"
            elif end_in: mode = "driveway"
            else: continue
            res.append((i, mode, ("alongside" if thin else "side") if mode == "edge" else ""))
        if res: out[z["id"]] = res
    return out
