"""geomreg.py - turn rough rasters into what people actually build (user, 13 Nov: lots with messy edges and wobbly
paths; humans build in straight lines and clean curves, so the hand marks are a hint, not ground truth).
  mask_polys(mask, min_area)      raster -> shapely polygons (outer contours)
  orthogonalize(poly, angle=None) snap every edge within SNAP_DEG of the polygon's main axis (or the given angle) to that
                                  axis or its perpendicular, rebuild the corners as line intersections; other edges
                                  (diagonals, curves along roads) are kept but simplified
  skeleton_lines(mask, tol)       a stroke raster -> centre polylines (thinning + graph walk), Douglas-Peucker simplified
  straighten(line, angles, tol)   simplify a polyline and turn segments within SNAP_DEG of a reference angle onto it"""
import math, numpy as np, cv2
from shapely.geometry import Polygon, LineString, MultiPolygon
from shapely import affinity
SNAP_DEG = 20
def mask_polys(mask, min_area=50, simplify=2.0):
    cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE); out = []
    for c in cs:
        if len(c) < 3: continue
        p = Polygon(c[:, 0, :].astype(float)).buffer(0)
        if p.area < min_area: continue
        if p.geom_type != "Polygon": p = max(p.geoms, key=lambda g: g.area)
        out.append(p.simplify(simplify))
    return out
def main_angle(poly):
    r = poly.minimum_rotated_rectangle; xy = list(r.exterior.coords)
    e = max(((xy[i], xy[i + 1]) for i in range(4)), key=lambda e: math.dist(*e))
    return math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0])
def _line_x(p1, p2, q1, q2):
    d = (p1[0] - p2[0]) * (q1[1] - q2[1]) - (p1[1] - p2[1]) * (q1[0] - q2[0])
    if abs(d) < 1e-9: return None
    a = p1[0] * p2[1] - p1[1] * p2[0]; b = q1[0] * q2[1] - q1[1] * q2[0]
    return ((a * (q1[0] - q2[0]) - (p1[0] - p2[0]) * b) / d, (a * (q1[1] - q2[1]) - (p1[1] - p2[1]) * b) / d)
def orthogonalize(poly, angle=None, simplify=3.0):
    if poly.is_empty or poly.area < 1: return poly
    ang = main_angle(poly) if angle is None else angle
    c = poly.centroid; q = affinity.rotate(poly, -ang, origin=c, use_radians=True).simplify(simplify)
    pts = list(q.exterior.coords)[:-1]; n = len(pts)
    if n < 3: return poly
    edges = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]; L = math.dist(a, b)
        if L < 0.5: continue
        t = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
        if min(t, 180 - t) < SNAP_DEG: y = (a[1] + b[1]) / 2; edges.append(((a[0], y), (b[0], y), "h"))
        elif abs(t - 90) < SNAP_DEG: x = (a[0] + b[0]) / 2; edges.append(((x, a[1]), (x, b[1]), "v"))
        else: edges.append((a, b, "d"))
    merged = []                                                       # consecutive edges on the same axis become one
    for e in edges:
        if merged and e[2] == merged[-1][2] != "d" and (abs(e[0][1] - merged[-1][0][1]) < 2 if e[2] == "h" else abs(e[0][0] - merged[-1][0][0]) < 2):
            m = merged[-1]; merged[-1] = (m[0], e[1], m[2])
        else: merged.append(e)
    if len(merged) < 3: return poly
    out = []
    for i in range(len(merged)):
        e1, e2 = merged[i - 1], merged[i]
        x = None if e1[2] == e2[2] != "d" else _line_x(e1[0], e1[1], e2[0], e2[1])
        out.append(x if x is not None else e2[0])
    r = Polygon(out).buffer(0)
    if r.is_empty: return poly
    if r.geom_type != "Polygon": r = max(r.geoms, key=lambda g: g.area)
    if abs(r.area - q.area) > 0.35 * q.area: r = q                   # rebuild went wrong: keep the simplified shape
    return affinity.rotate(r, ang, origin=c, use_radians=True)
def _thin(img):                                                       # Zhang-Suen
    im = img.astype(np.uint8).copy()
    while True:
        changed = False
        for step in (0, 1):
            P = np.pad(im, 1); p2, p3, p4, p5, p6, p7, p8, p9 = (P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:], P[2:, 2:], P[2:, 1:-1], P[2:, :-2], P[1:-1, :-2], P[:-2, :-2])
            B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            A = sum(((seq[k] == 0) & (seq[k + 1] == 1)).astype(np.uint8) for k in range(8))
            c1 = (p2 * p4 * p6 == 0) if step == 0 else (p2 * p4 * p8 == 0)
            c2 = (p4 * p6 * p8 == 0) if step == 0 else (p2 * p6 * p8 == 0)
            rm = (im == 1) & (B >= 2) & (B <= 6) & (A == 1) & c1 & c2
            if rm.any(): im[rm] = 0; changed = True
        if not changed: return im.astype(bool)
def skeleton_lines(mask, tol=3.0, min_len=8):
    sk = _thin(mask); ys, xs = np.nonzero(sk); S = set(zip(ys.tolist(), xs.tolist()))
    nb = lambda p: [(p[0] + dy, p[1] + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy or dx) and (p[0] + dy, p[1] + dx) in S]
    deg = {p: len(nb(p)) for p in S}; nodes = {p for p, d in deg.items() if d != 2}; seen = set(); lines = []
    for n0 in nodes:
        for nx in nb(n0):
            if (n0, nx) in seen: continue
            path = [n0, nx]; seen.add((n0, nx)); seen.add((nx, n0)); prev, cur = n0, nx
            while cur not in nodes:
                nxt = [q for q in nb(cur) if q != prev and (cur, q) not in seen]
                if not nxt: break
                seen.add((cur, nxt[0])); seen.add((nxt[0], cur)); prev, cur = cur, nxt[0]; path.append(cur)
            if len(path) >= 2:
                ln = LineString([(p[1], p[0]) for p in path]).simplify(tol)
                if ln.length >= min_len: lines.append(ln)
    return lines
def straighten(line, angles=(), tol=3.0):
    """simplify; a segment within SNAP_DEG of a reference angle (or its perpendicular) is turned about its midpoint onto it"""
    ln = line.simplify(tol); pts = list(ln.coords)
    if not angles or len(pts) < 2: return ln
    segs = []
    for a, b in zip(pts[:-1], pts[1:]):
        t = math.atan2(b[1] - a[1], b[0] - a[0]); L = math.dist(a, b); m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2); best = None
        for r in angles:
            for k in range(4):
                rr = r + k * math.pi / 2; d = (t - rr + math.pi) % (2 * math.pi) - math.pi
                if abs(math.degrees(d)) < SNAP_DEG and (best is None or abs(d) < abs(best[0])): best = (d, rr)
        if best: t = best[1]
        segs.append(((m[0] - L / 2 * math.cos(t), m[1] - L / 2 * math.sin(t)), (m[0] + L / 2 * math.cos(t), m[1] + L / 2 * math.sin(t))))
    out = [segs[0][0]]
    for s1, s2 in zip(segs[:-1], segs[1:]):
        x = _line_x(s1[0], s1[1], s2[0], s2[1]); out.append(x if x is not None and math.dist(x, s1[1]) < 15 else s1[1])
    out.append(segs[-1][1]); return LineString(out)
