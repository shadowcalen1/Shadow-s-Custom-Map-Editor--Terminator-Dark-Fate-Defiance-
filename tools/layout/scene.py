"""scene.py - the vector layout of a map (📄5.2b). One JSON file, game metres (x east, y north), the single source of
truth for roads, paths, lots and buildings. Both front ends use it: the Python tools (build, check, export) and the
editor page.

{ "version": 1, "name": ..., "size_m": 2048, "play": [x0, y0, x1, y1],
  "spines":    [{id, kind: road|path|bridge, cls, width_m, surface: asphalt|gravel|concrete, pts: [[x, y], ...], smooth, hd, src}],
                 # hd: per point null (automatic handles) or {"i": [dx, dy], "o": [dx, dy]}; [0, 0] handles = a corner
  "zones":     [{id, kind: lot|pad|plaza|water, pts: [[x, y], ...], rules: {...}, src}],
  "buildings": [{id, type, x, y, yaw_deg, hand: bool, src}],     # x, y = model origin; yaw_deg = game angle theta (📄2b)
  "sources":   {...} }                                          # provenance only
"""
import json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
def load(p): return json.load(open(p))
def save(sc, p):
    tmp = p + ".tmp"; json.dump(sc, open(tmp, "w"), indent=0); os.replace(tmp, p)
def new(name, size_m, play): return dict(version=1, name=name, size_m=size_m, play=play, spines=[], zones=[], buildings=[], sources={})
def building_polys(b, margin=0.0):
    import footprints as FP
    return FP.polys(b["type"], b["x"], b["y"], math.radians(b["yaw_deg"]), margin)
def building_rect(b, margin=0.0):
    import footprints as FP
    return FP.rect(b["type"], b["x"], b["y"], math.radians(b["yaw_deg"]), margin)
def handles(P, hd, i):
    """in/out handle vectors of point i: hd[i] = {"i": [dx, dy], "o": [dx, dy]} where the user set them, else automatic
    (along the line from the previous to the next point, a third of each neighbouring segment long). Same as the editor."""
    n = len(P); p = P[i]; prev = P[i - 1] if i > 0 else None; nxt = P[i + 1] if i < n - 1 else None
    if prev and nxt: d = (nxt[0] - prev[0], nxt[1] - prev[1])
    elif nxt: d = (nxt[0] - p[0], nxt[1] - p[1])
    else: d = (p[0] - prev[0], p[1] - prev[1])
    L = math.hypot(*d) or 1; u = (d[0] / L, d[1] / L)
    li = math.hypot(p[0] - prev[0], p[1] - prev[1]) / 3 if prev else 0; lo = math.hypot(nxt[0] - p[0], nxt[1] - p[1]) / 3 if nxt else 0
    a = [(-u[0] * li, -u[1] * li), (u[0] * lo, u[1] * lo)]
    h = hd[i] if hd and i < len(hd) else None
    if not h: return a
    return [tuple(h.get("i") or a[0]), tuple(h.get("o") or a[1])]

def sample(pts, smooth=True, step=2.0, hd=None):
    """the curve a spine stands for: cubic Bezier segments between its points with the handles above (the editor draws the
    same curve), sampled every `step` metres; smooth=False gives the straight polyline"""
    if len(pts) < 2 or not smooth: return [list(p) for p in pts]
    H = [handles(pts, hd, i) for i in range(len(pts))]; out = [list(pts[0])]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]; c1 = (a[0] + H[i][1][0], a[1] + H[i][1][1]); c2 = (b[0] + H[i + 1][0][0], b[1] + H[i + 1][0][1])
        m = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / step))
        for k in range(1, m + 1):
            t = k / m; u = 1 - t; w0, w1, w2, w3 = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
            out.append([w0 * a[0] + w1 * c1[0] + w2 * c2[0] + w3 * b[0], w0 * a[1] + w1 * c1[1] + w2 * c2[1] + w3 * b[1]])
    return out
