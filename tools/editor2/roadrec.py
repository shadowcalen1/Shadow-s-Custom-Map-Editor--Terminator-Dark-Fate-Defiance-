"""roadrec.py - recognise roads in a game map (📄5.2f; user, 26 Nov 21:58). Experimental.

A game map keeps its roads as ground paint (asphalt and gravel tiles in the .land TMSK) plus spline decals in the .sws
(markings, and on stock maps whole "road_N_lanes" decals). Recognition: paint mask (+ lane decals) -> drop plazas and
lots (wider than WIDE_M) -> thin to one-pixel centrelines -> trace into polylines -> width from the distance to the paint
edge -> layout road spines.

Used by:
  - Import map data, Roads: compares the map in the mod folder with the map last exported and changes only roads that are
    clearly different (CHANGE_LEN_M long and more than SIDE_M outside the old road's paint); everything else keeps the
    editor's geometry.
  - New map from an existing map: every recognised road becomes an editor road.
Coordinates: game metres, x east, y = TMSK/HGHT row (south first), the same as layout.json.
"""
import os, re, sys, struct, zlib, math, time, json
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(HERE)
for _p in (TOOLS, os.path.join(TOOLS, "layout")):
    if _p not in sys.path: sys.path.insert(0, _p)

ROAD_TILE = re.compile(r"(asphalt|road_gravel)", re.I)
NOT_ROAD = re.compile(r"(sandy|parking|side)", re.I)          # sidewalks (asphalt_sandy), parking, verges
GRAVEL = re.compile(r"gravel", re.I)
LANES = re.compile(r"road_(\d+)_lanes")
LINES = re.compile(r"road_(lines|tires)_")
LINE_W_M = 6.0         # a marking line stands for this much carriageway (stock maps paint roads raggedly)
WIDE_M = 32.0          # paint wider than this is a plaza, lot or yard, not a road
MIN_LEN_M = 12.0       # shorter recognised pieces are dropped (corners, stubs)
CHANGE_LEN_M = 15.0    # a change must run at least this far along a road
SIDE_M = 2.0           # ... and lie more than this outside the other version's paint


# ---------- reading ----------
def layers(d):
    l = d.find(b"LAYR"); n = struct.unpack_from("<I", d, l + 5)[0]; q = l + 9; out = []
    for _ in range(n):
        e = d.index(b"\0", q); out.append(d[q:e].decode("latin-1")); q = e + 1 + 13
    return out

def paint(land_path):
    """-> (size_m, road paint weight (S, S) 0..1 at 1 m, gravel share of it (S, S) 0..1)"""
    d = open(land_path, "rb").read()
    size = struct.unpack_from("<I", d, d.find(b"HEAD") + 4)[0]
    names = [n.split("/")[-1] for n in layers(d)]
    t = d.find(b"TMSK"); ms, gl = struct.unpack_from("<II", d, t + 4); ng = gl >> 8; p = t + 13
    road = {i for i, n in enumerate(names) if ROAD_TILE.search(n) and not NOT_ROAD.search(n)}
    grav = {i for i in road if GRAVEL.search(names[i])}
    R = np.zeros((ms, ms), np.float32); G = np.zeros((ms, ms), np.float32)
    for g in range(ng):
        n = struct.unpack_from("<I", d, p)[0]
        want = [j for j in range(4) if g * 4 + j in road]
        if want:
            a = np.frombuffer(zlib.decompress(d[p + 4:p + 4 + n]), np.uint8).reshape(ms, ms, 4)
            for j in want:
                R += a[:, :, j]
                if g * 4 + j in grav: G += a[:, :, j]
            del a
        p += 4 + n
    k = max(1, ms // size)
    if k > 1:
        R = R.reshape(size, k, size, k).mean((1, 3)); G = G.reshape(size, k, size, k).mean((1, 3))
    R /= 255.0
    with np.errstate(invalid="ignore", divide="ignore"):
        Gs = np.where(R > 0.01, G / 255.0 / np.maximum(R, 1e-6), 0)
    return int(size), R, np.clip(Gs, 0, 1).astype(np.float32)

def decal_roads(sws_path, with_lines=False):
    """whole-road decals ("road_N_lanes" textures), and with_lines the lane and tyre-track lines, as [{pts, lanes, width_m}]"""
    import swsio
    if not sws_path or not os.path.exists(sws_path): return []
    _, R = swsio.read(sws_path); pts = {}; dec = []
    for r in R:
        s = str(swsio.get(r, "script_id"))
        if s == "$spline_point#1":
            try: pts[int(swsio.get(r, "entity_id"))] = swsio.get(r, "position")[:2]
            except Exception: pass
        elif s == "$spline_decal#1": dec.append(r)
    out = []
    for r in dec:
        tex = str(swsio.get(r, "texture")); m = LANES.search(tex)
        if m: lanes = int(m.group(1)); w = 3.0 * lanes
        elif with_lines and LINES.search(tex): lanes = 0; w = LINE_W_M          # lane and tyre lines lie on the carriageway
        else: continue
        ids = [int(x) for x in str(swsio.get(r, "points_id")).split() if x.lstrip("-").isdigit()]
        P = [list(map(float, pts[i])) for i in ids if i in pts]
        if len(P) >= 2: out.append(dict(pts=P, lanes=lanes, width_m=w))
    return out

def raster_lines(size, lines):
    """lines: [{pts, width_m}] -> bool (S, S)"""
    from PIL import Image, ImageDraw
    im = Image.new("1", (size, size), 0); dr = ImageDraw.Draw(im)
    for l in lines:
        w = max(1, int(round(l["width_m"])))
        P = [(x, y) for x, y in l["pts"]]
        dr.line(P, fill=1, width=w)
        for x, y in P: dr.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=1)
    return np.asarray(im, bool)

def road_mask(land_path, sws_path=None, with_lines=False):
    """-> (size, mask bool (S, S), gravel share)"""
    size, R, G = paint(land_path); M = R > 0.5
    dl = decal_roads(sws_path, with_lines)
    if dl: M |= raster_lines(size, dl)
    return size, M, G


# ---------- centrelines ----------
def _clean(M):
    from scipy import ndimage
    holes = ~M; lab, n = ndimage.label(holes)
    if n:
        sz = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
        small = np.zeros(n + 1, bool); small[1:] = sz < 60; M = M | small[lab]     # specks of grass inside the paint
    D = ndimage.distance_transform_edt(M)
    wide = D > WIDE_M / 2
    if wide.any(): M = M & ~(ndimage.distance_transform_edt(~wide) <= WIDE_M / 2 + 1)   # plazas, lots, yards out
    lab, n = ndimage.label(M)
    if n:
        sz = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
        keep = np.zeros(n + 1, bool); keep[1:] = sz >= 40; M = keep[lab]
    return M, D

def thin(M):
    """Zhang-Suen thinning, on the bounding box of the mask"""
    ys, xs = np.nonzero(M)
    if not len(ys): return M.copy()
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    B = np.pad(M[y0:y1, x0:x1].astype(np.uint8), 1)
    while True:
        changed = False
        for step in (0, 1):
            P2 = B[:-2, 1:-1]; P3 = B[:-2, 2:]; P4 = B[1:-1, 2:]; P5 = B[2:, 2:]
            P6 = B[2:, 1:-1]; P7 = B[2:, :-2]; P8 = B[1:-1, :-2]; P9 = B[:-2, :-2]
            C = B[1:-1, 1:-1]
            N = P2 + P3 + P4 + P5 + P6 + P7 + P8 + P9
            seq = (P2, P3, P4, P5, P6, P7, P8, P9, P2)
            A = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.uint8) for i in range(8))
            if step == 0: c1 = P2 * P4 * P6; c2 = P4 * P6 * P8
            else: c1 = P2 * P4 * P8; c2 = P2 * P6 * P8
            m = (C == 1) & (N >= 2) & (N <= 6) & (A == 1) & (c1 == 0) & (c2 == 0)
            if m.any(): C[m] = 0; changed = True
        if not changed: break
    out = np.zeros_like(M); out[y0:y1, x0:x1] = B[1:-1, 1:-1].astype(bool)
    return out

NB8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

def trace(S):
    """skeleton -> [(node_a, node_b, [(y, x), ...])]; nodes are junction clusters (>= 3 neighbours) or end pixels"""
    from scipy import ndimage
    nb = ndimage.convolve(S.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - S
    J = S & (nb >= 3)
    jl, nj = ndimage.label(J, structure=np.ones((3, 3)))
    H, W = S.shape
    on = set(zip(*np.nonzero(S & ~J)))
    node_of = {}
    for y, x in zip(*np.nonzero(J)): node_of[(y, x)] = int(jl[y, x])
    nxt_node = nj + 1; segs = []
    def neigh(p):
        y, x = p
        for dy, dx in NB8:
            q = (y + dy, x + dx)
            if 0 <= q[0] < H and 0 <= q[1] < W and S[q]: yield q
    seen = set()
    starts = [p for p in on if sum(1 for q in neigh(p) if q in on) <= 1]
    def walk(p0):
        nonlocal nxt_node
        path = [p0]; seen.add(p0); cur = p0
        while True:
            cand = [q for q in neigh(cur) if q in on and q not in seen]
            if not cand: break
            cand.sort(key=lambda q: abs(q[0] - cur[0]) + abs(q[1] - cur[1]))   # 4-neighbours first
            cur = cand[0]; path.append(cur); seen.add(cur)
        def end_node(p, other):
            js = [node_of[q] for q in neigh(p) if q in node_of]
            if js: return js[0]
            nonlocal nxt_node
            nxt_node += 1; return nxt_node
        a = end_node(path[0], None); b = end_node(path[-1], None)
        # junction cluster centres added later; keep the pixel path
        return (a, b, path)
    for p in starts:
        if p not in seen: segs.append(walk(p))
    for p in list(on):                         # loops with no ends
        if p not in seen: segs.append(walk(p))
    centres = {}
    if nj:
        cm = ndimage.center_of_mass(J, jl, index=np.arange(1, nj + 1))
        for i, c in enumerate(cm): centres[i + 1] = (c[0], c[1])
    out = []
    for a, b, path in segs:
        P = [(float(y), float(x)) for y, x in path]
        if a in centres: P = [centres[a]] + P
        if b in centres: P = P + [centres[b]]
        out.append((a, b, P))
    # junction clusters touching each other only through a pixel step: segments of 0-1 pixels between two nodes
    return out

def _len(P): return sum(math.hypot(P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]) for i in range(len(P) - 1))

def merge(segs):
    """join segments through nodes that have exactly two segments"""
    from collections import defaultdict
    segs = [list(s) for s in segs]
    while True:
        deg = defaultdict(list)
        for i, (a, b, P) in enumerate(segs):
            if segs[i] is None: continue
            deg[a].append(i); deg[b].append(i)
        joined = False
        for n, ix in deg.items():
            if len(ix) != 2 or ix[0] == ix[1]: continue
            i, j = ix
            if segs[i] is None or segs[j] is None: continue
            a1, b1, P1 = segs[i]; a2, b2, P2 = segs[j]
            if b1 != n: a1, b1, P1 = b1, a1, P1[::-1]
            if a2 != n: a2, b2, P2 = b2, a2, P2[::-1]
            segs[i] = [a1, b2, P1 + P2[1:]]; segs[j] = None; joined = True
        segs = [s for s in segs if s is not None]
        if not joined: return segs

def _dir(P, D=10.0):
    """unit direction leaving P[0] along the path, measured about D pixels in"""
    acc = 0.0; q = P[-1]
    for i in range(len(P) - 1):
        acc += math.hypot(P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1])
        if acc >= D: q = P[i + 1]; break
    dy, dx = q[0] - P[0][0], q[1] - P[0][1]; L = math.hypot(dy, dx) or 1
    return dy / L, dx / L

def through(segs, width_of, max_deg=35.0):
    """join the two segments that carry straight on through a junction (a street across a junction stays one road)"""
    from collections import defaultdict
    segs = [list(s) for s in segs]; cmax = math.cos(math.radians(180 - max_deg))
    while True:
        at = defaultdict(list)
        for i, (a, b, P) in enumerate(segs):
            if a == b: continue
            at[a].append((i, 0)); at[b].append((i, 1))
        best = None
        for n, ends in at.items():
            if len(ends) < 3: continue
            dirs = []
            for i, e in ends:
                P = segs[i][2] if e == 0 else segs[i][2][::-1]
                dirs.append((i, e, _dir(P), width_of(P)))
            for u in range(len(dirs)):
                for v in range(u + 1, len(dirs)):
                    i, ei, di, wi = dirs[u]; j, ej, dj, wj = dirs[v]
                    if i == j: continue
                    c = di[0] * dj[0] + di[1] * dj[1]                 # -1 = straight on
                    if c <= cmax and max(wi, wj) <= 1.6 * max(1.0, min(wi, wj)) and (best is None or c < best[0]): best = (c, n, i, ei, j, ej)
        if not best: return segs
        _, n, i, ei, j, ej = best
        a1, b1, P1 = segs[i]; a2, b2, P2 = segs[j]
        if ei == 0: a1, b1, P1 = b1, a1, P1[::-1]          # P1 ends at n
        if ej == 1: a2, b2, P2 = b2, a2, P2[::-1]          # P2 starts at n
        segs[i] = [a1, b2, P1 + P2[1:]]; del segs[j]

def centrelines(M, G=None):
    """road mask -> [{pts: [[x, y], ...] game metres, width_m, gravel}]"""
    from shapely.geometry import LineString
    from collections import Counter
    Mc, D = _clean(M)
    S = thin(Mc)
    segs = merge(trace(S))
    deg = Counter([s[0] for s in segs] + [s[1] for s in segs])
    def width_at(P):
        w = [2 * D[min(int(round(y)), D.shape[0] - 1), min(int(round(x)), D.shape[1] - 1)] for y, x in P]
        return float(np.median(w)) if w else 0.0
    # spurs: a dead end shorter than the road it hangs off is a thinning artefact
    kept = []
    for a, b, P in segs:
        L = _len(P); w = width_at(P)
        if (deg[a] == 1) != (deg[b] == 1) and L < max(8.0, 1.2 * w): continue
        kept.append((a, b, P))
    segs = merge(kept)
    deg = Counter([s[0] for s in segs] + [s[1] for s in segs])      # before joining through junctions: ends there are not dead ends
    segs = through(segs, width_at)
    out = []
    for a, b, P in segs:
        w = width_at(P)
        if not (2.5 <= w <= WIDE_M): continue
        A_ = np.array([[x + 0.5, y + 0.5] for y, x in P])
        if len(A_) > 7:                              # smooth the pixel staircase (ragged paint) over about a road width
            k = int(min(max(5, w), 15)) | 1; pad = k // 2
            Ap = np.vstack([np.repeat(A_[:1], pad, 0), A_, np.repeat(A_[-1:], pad, 0)])
            Sm = np.vstack([np.convolve(Ap[:, i], np.ones(k) / k, "valid") for i in range(2)]).T
            Sm[0], Sm[-1] = A_[0], A_[-1]; A_ = Sm
        pts = A_.tolist()
        for end, nd in ((0, a), (-1, b)):           # thinning stops half a width short of a dead end
            if deg[nd] != 1 or len(pts) < 3: continue
            q, r = (pts[0], pts[min(3, len(pts) - 1)]) if end == 0 else (pts[-1], pts[max(-4, -len(pts))])
            dx, dy = q[0] - r[0], q[1] - r[1]; L = math.hypot(dx, dy) or 1
            e = [q[0] + dx / L * w / 2, q[1] + dy / L * w / 2]
            if end == 0: pts.insert(0, e)
            else: pts.append(e)
        if len(pts) < 2: continue                    # a one-pixel stub (a map made in the official editor, 14 Dec): no line
        ls = LineString(pts).simplify(max(0.75, w / 8))
        if ls.length < MIN_LEN_M: continue
        g = 0.0
        if G is not None:
            g = float(np.mean([G[min(int(y), G.shape[0] - 1), min(int(x), G.shape[1] - 1)] for y, x in P]))
        out.append(dict(pts=[[round(x, 2), round(y, 2)] for x, y in ls.coords], width_m=round(w, 1), gravel=g > 0.5))
    return out

def to_spine(c, sid, src):
    w = c["width_m"]
    if c.get("gravel"): cls = "track"
    elif w >= 13: cls = "primary"
    elif w >= 8.5: cls = "tertiary"
    elif w >= 5: cls = "residential"
    else: cls = "service"
    return dict(id=sid, kind="road", cls=cls, name="", pts=c["pts"], surface="gravel" if c.get("gravel") else "asphalt",
                width_m=max(3, int(round(w))), smooth=False, hand=True, src=src, recognised=True)

def recognise(land_path, sws_path=None, src="recognised"):
    """every road in a map -> layout road spines"""
    size, M, G = road_mask(land_path, sws_path, with_lines=True)
    t = int(time.time())
    return [to_spine(c, f"rr_{t}_{i}", src) for i, c in enumerate(centrelines(M, G))]


# ---------- Import: only roads that are clearly different ----------
def _runs(flags, step):
    """[(i0, i1)] runs of True at least CHANGE_LEN_M long"""
    out = []; i = 0; n = len(flags)
    while i < n:
        if flags[i]:
            j = i
            while j + 1 < n and flags[j + 1]: j += 1
            if (j - i) * step >= CHANGE_LEN_M: out.append((i, j))
            i = j + 1
        else: i += 1
    return out

def _dense(sp):
    import scene
    P = scene.sample(sp["pts"], sp.get("smooth", True), step=2.0, hd=sp.get("hd"))
    from shapely.geometry import LineString
    ls = LineString(P)
    n = max(2, int(ls.length) + 1)
    return [list(ls.interpolate(i / (n - 1), normalized=True).coords[0]) for i in range(n)], ls.length / (n - 1)

def _ang(P, Q):
    """turn in degrees between the end of P and the start of Q"""
    a = (P[-1][0] - P[max(0, len(P) - 3)][0], P[-1][1] - P[max(0, len(P) - 3)][1]); b = (Q[min(2, len(Q) - 1)][0] - Q[0][0], Q[min(2, len(Q) - 1)][1] - Q[0][1])
    la, lb = math.hypot(*a), math.hypot(*b)
    if not la or not lb: return 0.0
    return math.degrees(math.acos(max(-1, min(1, (a[0] * b[0] + a[1] * b[1]) / la / lb))))

def _chain(pieces, tol=10.0):
    """join added pieces that end near where another starts, heading on (recognition splits roads at junctions)"""
    pieces = [dict(p) for p in pieces]
    while True:
        best = None
        for i in range(len(pieces)):
            for j in range(len(pieces)):
                if i == j: continue
                a, b = pieces[i]["pts"], pieces[j]["pts"]
                for ra in (False, True):
                    for rb in (False, True):
                        A_ = a[::-1] if ra else a; B_ = b[::-1] if rb else b
                        d = math.dist(A_[-1], B_[0])
                        ok_ = d <= 1.0 or (d <= tol and _ang(A_, B_) < 50) or (d <= 18 and _ang(A_, B_) < 20)   # straight on across a road
                        if ok_ and (best is None or d < best[0]): best = (d, i, j, A_, B_)
        if not best: return pieces
        _, i, j, A_, B_ = best
        w = max(pieces[i]["width_m"], pieces[j]["width_m"]); g = pieces[i]["gravel"] and pieces[j]["gravel"]
        pieces[i] = dict(pts=A_ + B_[1:], width_m=w, gravel=g); del pieces[j]

def diff(old_land, new_land, new_sws, spines, old_sws=None):
    """roads that differ between the exported map (old) and the map in the mod folder (new)
    -> dict(removed=[{spine, i0, i1, pts}], added=[{pts, width_m, gravel}], moved=[...], counts)"""
    from scipy import ndimage
    size, A, _ = paint(old_land); Am = A > 0.5; del A
    _, B, G = paint(new_land); Bm = B > 0.5; del B
    new_dec = decal_roads(new_sws); old_dec = decal_roads(old_sws) if old_sws else []
    ok = {json.dumps(d["pts"]) for d in old_dec}; new_dec = [d for d in new_dec if json.dumps(d["pts"]) not in ok]
    if new_dec: Bm |= raster_lines(size, new_dec)
    nearB = ndimage.distance_transform_edt(~Bm) <= SIDE_M
    nearA = ndimage.distance_transform_edt(~Am) <= SIDE_M
    H = size
    def at(Mk, x, y):
        xi, yi = int(x), int(y)
        return 0 <= xi < H and 0 <= yi < H and bool(Mk[yi, xi])
    # removed: stretches of the editor's roads whose paint is gone (only where the export painted them)
    removed = []; dense = {}
    for sp in spines:
        if sp.get("kind") != "road" or len(sp.get("pts", [])) < 2: continue
        P, step = _dense(sp); dense[sp["id"]] = (P, step)
        gone = [at(Am, x, y) and not at(nearB, x, y) for x, y in P]
        for i0, i1 in _runs(gone, step): removed.append(dict(spine=sp["id"], i0=i0, i1=i1, pts=P[i0:i1 + 1], width_m=sp.get("width_m", 6)))
    # added: new paint more than SIDE_M outside the old paint, recognised near where it changed
    ch = Bm & ~nearA
    added = []
    if ch.sum() >= CHANGE_LEN_M * 3:
        lab, n = ndimage.label(ch); sl = ndimage.find_objects(lab)
        boxes = []
        for i, s in enumerate(sl):
            if (lab[s] == i + 1).sum() < CHANGE_LEN_M * 3: continue
            y0, y1, x0, x1 = s[0].start, s[0].stop, s[1].start, s[1].stop
            boxes.append([max(0, y0 - 60), min(H, y1 + 60), max(0, x0 - 60), min(H, x1 + 60)])
        merged = True
        while merged:                       # overlapping boxes recognised once
            merged = False
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    if a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]:
                        boxes[i] = [min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3])]; del boxes[j]; merged = True; break
                if merged: break
        for y0, y1, x0, x1 in boxes:
            sub = np.zeros_like(Bm); sub[y0:y1, x0:x1] = Bm[y0:y1, x0:x1]
            for c in centrelines(sub, G):
                from shapely.geometry import LineString
                ls = LineString(c["pts"]); n_ = max(2, int(ls.length) + 1)
                P = [list(ls.interpolate(i / (n_ - 1), normalized=True).coords[0]) for i in range(n_)]; step = ls.length / (n_ - 1)
                new = [at(ch, x, y) for x, y in P]
                gap = int((c["width_m"] + 12) / max(step, 0.1)); i = 0
                while i < len(new):                     # a new road crossing an old one stays one piece
                    if not new[i]:
                        j = i
                        while j < len(new) and not new[j]: j += 1
                        if 0 < i and j < len(new) and j - i <= gap: new[i:j] = [True] * (j - i)
                        i = j
                    else: i += 1
                for i0, i1 in _runs(new, step):
                    # carry the piece on to where it meets the old road (up to its width + 6 m) so it stays connected
                    j0, j1 = i0, i1; reach = int((c["width_m"] + 6) / max(step, 0.1))
                    while j0 > 0 and i0 - j0 < reach and not at(Am, *P[j0]): j0 -= 1
                    while j1 < len(P) - 1 and j1 - i1 < reach and not at(Am, *P[j1]): j1 += 1
                    added.append(dict(pts=[[round(x, 2), round(y, 2)] for x, y in LineString(P[j0:j1 + 1]).simplify(0.75).coords],
                                      width_m=c["width_m"], gravel=c["gravel"]))
    added = _chain(added)
    # moved: a removed stretch with an added piece starting and ending near its two ends
    moved = []; used = set()
    for r in removed:
        a, b = r["pts"][0], r["pts"][-1]; tol = r["width_m"] + 8
        for k, ad in enumerate(added):
            if k in used: continue
            p, q = ad["pts"][0], ad["pts"][-1]
            d1 = math.dist(a, p) + math.dist(b, q); d2 = math.dist(a, q) + math.dist(b, p)
            if min(d1, d2) <= 2 * tol:
                if d2 < d1: ad["pts"] = ad["pts"][::-1]
                used.add(k); moved.append(dict(spine=r["spine"], i0=r["i0"], i1=r["i1"], pts=ad["pts"], old=r["pts"], width_m=ad["width_m"])); r["moved"] = True; break
    removed_only = [r for r in removed if not r.get("moved")]; added_only = [a for k, a in enumerate(added) if k not in used]
    return dict(removed=removed_only, added=added_only, moved=moved,
                counts=dict(added=len(added_only), removed=len(removed_only), moved=len(moved)))

def apply(L, D, when=None):
    """apply a diff to a layout dict in place -> text"""
    import scene
    from shapely.geometry import LineString, Point
    t = when or int(time.time()); byid = {s["id"]: s for s in L["spines"]}
    edits = {}                                              # spine id -> [(i0, i1, replacement pts or None)]
    for r in D["removed"]: edits.setdefault(r["spine"], []).append((r["i0"], r["i1"], None))
    for m in D["moved"]: edits.setdefault(m["spine"], []).append((m["i0"], m["i1"], m["pts"]))
    new_spines = []; gone = set()
    for sid, ed in edits.items():
        sp = byid.get(sid)
        if not sp: continue
        P, step = _dense(sp); ed.sort()
        parts = [[]]; i = 0
        for i0, i1, rep in ed:
            parts[-1] += P[i:i0]
            if rep is None: parts.append([])
            else: parts[-1] += rep
            i = i1 + 1
        parts[-1] += P[i:]
        parts = [LineString(q).simplify(0.5) for q in parts if len(q) >= 2]
        parts = [q for q in parts if q.length >= 8]
        if not parts: gone.add(sid); continue
        for k, q in enumerate(parts):
            s2 = dict(sp) if k == 0 else dict(sp, id=f"{sid}_oe{k}")
            s2.pop("hd", None); s2.update(pts=[[round(x, 2), round(y, 2)] for x, y in q.coords], smooth=False, hand=True)
            if k == 0: sp.clear(); sp.update(s2)
            else: new_spines.append(s2)
    L["spines"] = [s for s in L["spines"] if s["id"] not in gone] + new_spines
    roads = [s for s in L["spines"] if s.get("kind") == "road" and len(s.get("pts", [])) >= 2]
    lines = [(s, LineString(scene.sample(s["pts"], s.get("smooth", True), hd=s.get("hd")))) for s in roads]
    for i, ad in enumerate(D["added"]):
        pts = [list(p) for p in ad["pts"]]
        for end in (0, -1):                                 # join the nearest road within its width + 6 m
            pt = Point(pts[end]); best = None
            for s, ls in lines:
                d = ls.distance(pt)
                if d <= ad["width_m"] / 2 + 6 and (best is None or d < best[0]): best = (d, ls)
            if best and best[0] > 0.3:
                q = best[1].interpolate(best[1].project(pt)); q = [round(q.x, 2), round(q.y, 2)]
                if end == 0: pts.insert(0, q)
                else: pts.append(q)
        L["spines"].append(to_spine(dict(ad, pts=pts), f"oe_road_{t}_{i}", "official editor"))
    c = D["counts"]
    return f"roads: {c['added']} added, {c['moved']} moved, {c['removed']} removed"


# ---------- New map from an existing map: keep the original road paint and decals ----------
def keep_original(land_path, sws_path, out_dir):
    """write the map's road paint (uint8 weights at its mask resolution, asphalt and gravel) and its spline decals with their
    points, for export.py's `fixed_roads` -> dict(paint=path, decals=path, n_decals)"""
    import swsio
    d = open(land_path, "rb").read()
    names = [n.split("/")[-1] for n in layers(d)]
    t = d.find(b"TMSK"); ms, gl = struct.unpack_from("<II", d, t + 4); ng = gl >> 8; p = t + 13
    road = {i for i, n in enumerate(names) if ROAD_TILE.search(n) and not NOT_ROAD.search(n)}
    A = np.zeros((ms, ms), np.uint16); G = np.zeros((ms, ms), np.uint16)
    for g in range(ng):
        n = struct.unpack_from("<I", d, p)[0]
        want = [j for j in range(4) if g * 4 + j in road]
        if want:
            a = np.frombuffer(zlib.decompress(d[p + 4:p + 4 + n]), np.uint8).reshape(ms, ms, 4)
            for j in want:
                (G if GRAVEL.search(names[g * 4 + j]) else A)[...] += a[:, :, j]
            del a
        p += 4 + n
    os.makedirs(out_dir, exist_ok=True)
    pp = os.path.join(out_dir, "original_road_paint.npz")
    arrs = {"asphalt_1_bright": np.clip(A, 0, 255).astype(np.uint8)}
    if G.any(): arrs["road_gravel_1"] = np.clip(G, 0, 255).astype(np.uint8)
    np.savez_compressed(pp, **arrs)
    out = []
    if sws_path and os.path.exists(sws_path):
        _, R = swsio.read(sws_path); pts = {}; dec = []
        for r in R:
            s = str(swsio.get(r, "script_id"))
            if s == "$spline_point#1":
                try: pts[int(swsio.get(r, "entity_id"))] = swsio.get(r, "position")[:2]
                except Exception: pass
            elif s == "$spline_decal#1": dec.append(r)
        for r in dec:
            ids = [int(x) for x in str(swsio.get(r, "points_id")).split() if x.lstrip("-").isdigit()]
            P = [[round(float(pts[i][0]), 3), round(float(pts[i][1]), 3)] for i in ids if i in pts]
            if len(P) >= 2: out.append(dict(pts=P, rec=[f for f in r if f[0] not in ("points_id", "spawnName", "entity_id")]))
    dp = os.path.join(out_dir, "original_road_decals.json"); json.dump(out, open(dp, "w"))
    return dict(paint=pp, decals=dp, n_decals=len(out))


# ---------- New map from an existing map: keep the original ground painting (user, 27 Nov 22:58) ----------
def keep_ground(land_path, out_npz, strip_roads=False):
    """write the map's whole ground painting, layer by layer as the map has them (a texture can be there twice with different
    settings): `L00`, `L01`... uint8 weights at the mask resolution (rows south first, as export.py paints), `_layers` (texture
    path and the 13 bytes of settings each layer has in LAYR, hex), `_coverage` (255 where the map has painting). strip_roads:
    the road layers are taken out (the roads become editor roads, which Export paints again) and their weight goes to the cell's
    other layers, or to the nearest cell's mix where a cell was road only. -> dict(tiles, size)"""
    from scipy import ndimage
    d = open(land_path, "rb").read()
    l = d.find(b"LAYR"); n = struct.unpack_from("<I", d, l + 5)[0]; q = l + 9; L = []
    for _ in range(n):
        e = d.index(b"\0", q); L.append((d[q:e].decode("latin-1"), d[e + 1:e + 14].hex())); q = e + 14
    t = d.find(b"TMSK"); ms, gl = struct.unpack_from("<II", d, t + 4); ng = gl >> 8; p = t + 13; W = {}
    for g in range(ng):
        k = struct.unpack_from("<I", d, p)[0]; a = np.frombuffer(zlib.decompress(d[p + 4:p + 4 + k]), np.uint8).reshape(ms, ms, 4)
        for j in range(4):
            i = g * 4 + j
            if i < len(L) and a[:, :, j].any(): W[i] = a[:, :, j].astype(np.float32)
        p += 4 + k
    if strip_roads:
        road = [i for i in W if ROAD_TILE.search(L[i][0].split("/")[-1]) and not NOT_ROAD.search(L[i][0].split("/")[-1])]
        if road and len(road) < len(W):
            for i in road: del W[i]
            tot = sum(W.values()); empty = tot < 8
            if empty.any():
                idx = ndimage.distance_transform_edt(empty, return_distances=False, return_indices=True)
                for i in W: W[i] = W[i][tuple(idx)]
                tot = sum(W.values())
            for i in W: W[i] = W[i] / np.maximum(tot, 1) * 255
    keys = sorted(W); out = {f"L{j:02d}": np.clip(np.round(W[i]), 0, 255).astype(np.uint8) for j, i in enumerate(keys)}
    out["_layers"] = np.array([[L[i][0], L[i][1]] for i in keys]); out["_coverage"] = np.full((ms, ms), 255, np.uint8)
    np.savez_compressed(out_npz, **out)
    return dict(tiles=[L[i][0] for i in keys], size=int(ms))
