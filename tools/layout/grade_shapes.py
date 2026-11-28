"""Shape grading (user's method, 14 Nov, 📄6.2a): the --shapes mode of grade.py.
1. Shapes: buildings (all footprint parts as one), lots and plazas. Roads and paths keep their own along-road profiles and the
   bridge-end pads keep the deck height; those are fixed.
2. Nearby shapes of the same kind whose least-dirt levels (median of the natural ground under them) are close are grouped.
   The tolerance grows with building size and with closeness (a small step in a narrow gap is the ugly case):
   tol = min(TOL_MAX, 0.02 * size + 0.6 * (1 - gap / G)); a group's member levels may span at most SPAN m.
3. Each group gets the least-dirt surface under it: level for buildings and plazas, a plane up to 3 % for lots.
4. Group offsets are then shifted together (one small least-squares solve) so neighbours, including the fixed roads, differ
   as little as possible; buildings hold their least-dirt level hardest, lots least.
5. Between shapes the natural ground keeps its shape and is only shifted: the offset (target - natural) is blended linearly
   (a Laplace fill, which is linear across a gap between two shapes) and fades to 0 a bank's width away from everything."""
import math, numpy as np
from scipy import ndimage as ndi
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
from PIL import Image, ImageDraw

G, TOL_MAX, SPAN, LOT_SLOPE, LOT_FREE = 15.0, 1.2, 1.5, 0.03, 8.0
SOFT_LOTS, FADE = True, 50.0
DIRT_W = 0.002
NODE, ROAD_HOLD, ROAD_S1, ROAD_S2, ROAD_J = 8.0, float(__import__("os").environ.get("ROAD_HOLD", 5.0)), 20.0, 200.0, 50.0   # roads give way to buildings (user, 18:05)   # user, 18:05: the level is set by the neighbours; least dirt only breaks ties

def laplace_fill(X, free):
    """solve the Laplace equation on the free cells, the other cells' values held (sparse CG)"""
    import scipy.sparse as sp, scipy.sparse.linalg as sla
    n = int(free.sum()); idx = np.full(free.shape, -1, np.int64); idx[free] = np.arange(n)
    fy, fx = np.nonzero(free); rows = [np.arange(n)]; cols = [np.arange(n)]; vals = [np.full(n, 4.0)]; b = np.zeros(n)
    Ny, Nx = free.shape
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ny, nx = np.clip(fy + dy, 0, Ny - 1), np.clip(fx + dx, 0, Nx - 1); j = idx[ny, nx]; m = j >= 0
        rows.append(np.arange(n)[m]); cols.append(j[m]); vals.append(np.full(m.sum(), -1.0))
        b[~m] += X[ny[~m], nx[~m]]
    A = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n))
    x, info = sla.cg(A, b, x0=X[free], rtol=1e-6, maxiter=4000) if 'rtol' in sla.cg.__code__.co_varnames else sla.cg(A, b, x0=X[free], tol=1e-6, maxiter=4000)
    X = X.copy(); X[free] = x; return X

PRIO = {"building": 4.0, "plaza": 4.0, "lot": 1.0}

def solve(H, Hs, c, sc, scene, RT, RW, ABUTPAD, keep, say, lam=10.0):
    N = H.shape[0]
    # 1. shapes
    shp = []
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try: ps = [q if isinstance(q, Polygon) else Polygon(q) for q in scene.building_polys(b, 0.5)]
        except Exception: continue
        ps = [q.buffer(0) for q in ps if q.area > 4]
        if not ps: continue
        if sum(q.area for q in ps) < 40: continue                     # small props (gates, towers, tanks) follow the ground
        u = unary_union(ps)
        for q in (u.geoms if u.geom_type == "MultiPolygon" else [u]): shp.append(("building", Polygon(q.exterior)))
    LOTS = Image.new("1", (N, N), 0); dl_ = ImageDraw.Draw(LOTS)
    for z in sc["zones"]:
        if z["kind"] in ("lot", "plaza") and len(z["pts"]) >= 3:
            q = Polygon(z["pts"]).buffer(0)
            if q.area <= 20: continue
            if z["kind"] == "lot" and SOFT_LOTS:      # user, 18:05: lots are blend space only, not neighbours in the fit
                if q.geom_type == "Polygon": dl_.polygon([(x / c, y / c) for x, y in q.exterior.coords], fill=1)
                continue
            shp.append((z["kind"], q))
    LOTS = np.asarray(LOTS, bool)
    lab_im = Image.new("I", (N, N), 0); dr = ImageDraw.Draw(lab_im)
    order = sorted(range(len(shp)), key=lambda k: shp[k][0] == "building")      # buildings drawn last, so they win over lots
    for k in order:
        q = shp[k][1]
        if q.geom_type != "Polygon" or q.is_empty: continue
        dr.polygon([(x / c, y / c) for x, y in q.exterior.coords], fill=k + 1)
    lab = np.asarray(lab_im, np.int32).copy()
    road = RW > 0; lab[road | keep] = 0
    sl = ndi.find_objects(lab)
    info = []
    for k, (kind, q) in enumerate(shp):
        s = sl[k] if k < len(sl) else None
        if s is None: info.append(None); continue
        m = lab[s] == k + 1
        if m.sum() < 4: info.append(None); continue
        r = q.minimum_rotated_rectangle; xs, ys = r.exterior.coords.xy
        size = max(math.hypot(xs[1] - xs[0], ys[1] - ys[0]), math.hypot(xs[2] - xs[1], ys[2] - ys[1]))
        zz_ = Hs[s][m]; info.append(dict(kind=kind, poly=q, s=s, m=m, med=float(np.median(zz_)), lo=float(np.percentile(zz_, 5)), hi=float(np.percentile(zz_, 95)), size=size, area=int(m.sum())))
    ids = [k for k in range(len(shp)) if info[k]]
    # 2. grouping (union-find), per kind family
    fam = lambda k: "lot" if info[k]["kind"] == "lot" else "bld"
    tree = STRtree([info[k]["poly"] for k in ids]); pairs = []
    for a_i, a in enumerate(ids):
        for b_i in tree.query(info[a]["poly"].buffer(G)):
            b = ids[int(b_i)]
            if b <= a or fam(a) != fam(b): continue
            gap = info[a]["poly"].distance(info[b]["poly"])
            if gap > G: continue
            d = abs(info[a]["med"] - info[b]["med"])
            tol = min(TOL_MAX, 0.02 * (info[a]["size"] + info[b]["size"]) / 2 + 0.6 * (1 - gap / G))
            if gap < 2.0 and fam(a) == "bld": tol = SPAN                # touching models: always one level
            if d <= tol: pairs.append((d, a, b))
    par = {k: k for k in ids}; lo = {k: info[k]["lo"] for k in ids}; hi = {k: info[k]["hi"] for k in ids}
    own = {k: hi[k] - lo[k] for k in ids}         # user, 18:21: the span limit is on the real ground under the group, not member medians
    def f(k):
        while par[k] != k: par[k] = par[par[k]]; k = par[k]
        return k
    for d, a, b in sorted(pairs):
        ra, rb = f(a), f(b)
        if ra == rb: continue
        if max(hi[ra], hi[rb]) - min(lo[ra], lo[rb]) > max(SPAN, own[ra], own[rb]): continue
        par[rb] = ra; lo[ra] = min(lo[ra], lo[rb]); hi[ra] = max(hi[ra], hi[rb]); own[ra] = max(own[ra], own[rb])
    groups = {}
    for k in ids: groups.setdefault(f(k), []).append(k)
    G_ = list(groups.values())
    say(f"shapes: {len(ids)} ({sum(info[k]['kind'] == 'building' for k in ids)} buildings), {len(G_)} groups, "
        f"largest {max((len(g) for g in G_), default=0)} shapes; candidate pairs {len(pairs)}")
    # 3. least-dirt surface per group
    gid = np.full(lab.shape, -1, np.int32)
    for gi, g in enumerate(G_):
        for k in g: s = info[k]["s"]; gid[s][info[k]["m"]] = gi
    T = np.full(lab.shape, np.nan); e = np.zeros(len(G_)); A = np.zeros(len(G_)); P = np.zeros(len(G_)); bbox = []
    gsl = ndi.find_objects(gid + 1)
    for gi, g in enumerate(G_):
        s = gsl[gi]; m = gid[s] == gi; Z = Hs[s]
        yy, xx = np.mgrid[s[0], s[1]] * c
        if info[g[0]]["kind"] == "lot":
            M = np.c_[xx[m], yy[m], np.ones(m.sum())]; k_ = np.linalg.lstsq(M, Z[m], rcond=None)[0]; sl_ = math.hypot(k_[0], k_[1])
            if sl_ > LOT_SLOPE: k_[0] *= LOT_SLOPE / sl_; k_[1] *= LOT_SLOPE / sl_
            k_[2] = np.median(Z[m] - k_[0] * xx[m] - k_[1] * yy[m]); t = k_[0] * xx + k_[1] * yy + k_[2]
        else:
            t = np.full(Z.shape, np.median(Z[m]))
        T[s] = np.where(m, t, T[s])
        edge = m & ~ndi.binary_erosion(m)
        e[gi] = np.mean((t - H[s])[edge]); A[gi] = m.sum(); P[gi] = PRIO[info[g[0]]["kind"]]; bbox.append(s)
    # 4. shift group offsets together: min sum P*A*a*d^2 + lam*sum K_ij (e_i+d_i - e_j-d_j)^2 + lam*sum K_ir (e_i+d_i - e_r)^2
    rw_ = road.astype(float); RT = ndi.gaussian_filter(RT * rw_, 3.0) / np.maximum(ndi.gaussian_filter(rw_, 3.0), 1e-6)   # iron out steps where
    Dr = np.where(road, RT - H, np.nan)                                                     # separate road spines meet
    # Joint fit (user, 18:05: priority buildings, then roads, then lots). Unknowns: one offset shift per building group, and a
    # height offset every NODE m along every road (linear between nodes). Terms, all w * (c.x - t)^2:
    #  - group least dirt (tie-break, DIRT_W); road nodes held lightly to their own profile (ROAD_HOLD)
    #  - every road edge / other group edge cell within G of a group, against the group's nearest cell, lam / max(dist, 3)
    #    (facing edges, user 17:55)
    #  - roads stay smooth along their length (ROAD_S1 on the offset step between nodes, ROAD_S2 on its change)
    #  - where two roads meet, and where a road touches a bridge-end pad, the heights must agree (ROAD_J)
    import scipy.sparse as sp, scipy.sparse.linalg as sla
    O0 = np.where(gid >= 0, T - H, np.nan)
    gedge = ((gid >= 0) & ~ndi.binary_erosion(gid >= 0)) | ((gid >= 0) & (ndi.grey_dilation(gid, size=3) != ndi.grey_erosion(gid, size=3)))
    # road nodes: which road and how far along it each road cell lies (nearest road wins)
    RID = np.full(H.shape, -1, np.int32); RS = np.zeros(H.shape); RB = np.full(H.shape, 1e9); roads = []
    for p in sc["spines"]:
        if p["kind"] != "road" or len(p["pts"]) < 2: continue
        Pp = np.array(scene.sample(p["pts"], p.get("smooth", True), hd=p.get("hd")), float)
        Pp = Pp[np.r_[True, np.hypot(*np.diff(Pp, axis=0).T) > 1e-6]]
        if len(Pp) < 2: continue
        sP = np.r_[0, np.cumsum(np.hypot(*np.diff(Pp, axis=0).T))]; hw = p["width_m"] / 2 + 0.5
        j0 = max(0, int((Pp[:, 0].min() - hw) / c)); j1 = min(N, int((Pp[:, 0].max() + hw) / c) + 2)
        i0_ = max(0, int((Pp[:, 1].min() - hw) / c)); i1_ = min(N, int((Pp[:, 1].max() + hw) / c) + 2)
        if i1_ <= i0_ or j1 <= j0: continue
        yy, xx = np.mgrid[i0_:i1_, j0:j1] * c; best = np.full(xx.shape, 1e9); ss = np.zeros(xx.shape)
        for k in range(len(Pp) - 1):
            ax, ay = Pp[k]; bx, by = Pp[k + 1]; dx, dy = bx - ax, by - ay; l2 = dx * dx + dy * dy
            t_ = np.clip(((xx - ax) * dx + (yy - ay) * dy) / l2, 0, 1); dd = np.hypot(xx - ax - t_ * dx, yy - ay - t_ * dy)
            m = dd < best; best[m] = dd[m]; ss[m] = (sP[k] + t_ * (sP[k + 1] - sP[k]))[m]
        sub = (slice(i0_, i1_), slice(j0, j1)); m = (best <= hw) & road[sub] & (best < RB[sub])
        RID[sub][m] = len(roads); RS[sub][m] = ss[m]; RB[sub][m] = best[m]
        roads.append(dict(L=sP[-1], n=int(math.ceil(sP[-1] / NODE)) + 1))
    nG = len(G_); base_ = [nG]
    for r_ in roads: base_.append(base_[-1] + r_["n"])
    nX = base_[-1]; RB0 = np.array(base_[:-1], np.int64)
    def rnode(cells_y, cells_x):                          # (k, k+1, frac) global node indices for road cells
        rid = RID[cells_y, cells_x]; u = RS[cells_y, cells_x] / NODE; k = np.floor(u).astype(np.int64)
        nn = np.array([r_["n"] for r_ in roads])[rid]; k = np.clip(k, 0, nn - 2); f = np.clip(u - k, 0, 1)
        return RB0[rid] + k, RB0[rid] + k + 1, f
    TI, TC, TT, TW = [], [], [], []                        # term variable indices (K x 4, -1 unused), coefs, targets, weights
    def add(idx, cf, t, w):
        idx = np.atleast_2d(idx); cf = np.atleast_2d(cf); K = idx.shape[0]
        I = np.full((K, 4), -1, np.int64); C = np.zeros((K, 4)); I[:, :idx.shape[1]] = idx; C[:, :cf.shape[1]] = cf
        TI.append(I); TC.append(C); TT.append(np.broadcast_to(np.asarray(t, float), (K,)).copy()); TW.append(np.broadcast_to(np.asarray(w, float), (K,)).copy())
    add(np.arange(nG)[:, None], np.ones((nG, 1)), 0.0, P * A * DIRT_W)
    nodes = np.arange(nG, nX); add(nodes[:, None], np.ones((len(nodes), 1)), 0.0, ROAD_HOLD)
    for ri, r_ in enumerate(roads):
        b0 = base_[ri]; n = r_["n"]
        if n >= 2: k = np.arange(n - 1); add(np.c_[b0 + k, b0 + k + 1], np.tile([-1.0, 1.0], (n - 1, 1)), 0.0, ROAD_S1)
        if n >= 3: k = np.arange(n - 2); add(np.c_[b0 + k, b0 + k + 1, b0 + k + 2], np.tile([1.0, -2.0, 1.0], (n - 2, 1)), 0.0, ROAD_S2)
    redge = road & (RID >= 0) & ~ndi.binary_erosion(road)
    for gi in range(nG):
        s = bbox[gi]; s2 = (slice(max(0, s[0].start - int(G)), min(N, s[0].stop + int(G))), slice(max(0, s[1].start - int(G)), min(N, s[1].stop + int(G))))
        dist, (ny, nx) = ndi.distance_transform_edt(gid[s2] != gi, return_indices=True); dist = dist * c
        near = (dist > 0) & (dist <= G); oi = O0[s2][ny, nx]; w = lam / np.maximum(dist, 3.0)
        rm = near & redge[s2]
        if rm.any():
            cy, cx = np.nonzero(rm); cy = cy + s2[0].start; cx = cx + s2[1].start; ka, kb, f = rnode(cy, cx)
            add(np.c_[np.full(len(ka), gi), ka, kb], np.c_[np.ones(len(ka)), -(1 - f), -f], Dr[cy, cx] - oi[rm], w[rm])
        gm = near & gedge[s2] & (gid[s2] >= 0) & (gid[s2] != gi)
        if gm.any():
            js = gid[s2][gm]; add(np.c_[np.full(len(js), gi), js], np.tile([1.0, -1.0], (len(js), 1)), O0[s2][gm] - oi[gm], w[gm])
    # junctions: neighbouring road cells of different roads agree; road cells next to a bridge-end pad keep the pad's height
    for dy_, dx_ in ((0, 1), (1, 0)):
        a_ = RID[:N - dy_, :N - dx_]; b_ = RID[dy_:, dx_:]; m = (a_ >= 0) & (b_ >= 0) & (a_ != b_)
        if m.any():
            ay, ax = np.nonzero(m); by, bx = ay + dy_, ax + dx_
            k1, k2, f1 = rnode(ay, ax); k3, k4, f2 = rnode(by, bx)
            add(np.c_[k1, k2, k3, k4], np.c_[1 - f1, f1, -(1 - f2), -f2], (Dr[by, bx] - Dr[ay, ax]), ROAD_J)
    abut = np.zeros(H.shape, bool)
    for area, zd in ABUTPAD: abut |= area
    near_ab = ndi.binary_dilation(abut, iterations=2) & (RID >= 0) & ~abut
    if near_ab.any():
        cy, cx = np.nonzero(near_ab); ka, kb, f = rnode(cy, cx); add(np.c_[ka, kb], np.c_[1 - f, f], 0.0, ROAD_J * 10)
    I = np.concatenate(TI); C = np.concatenate(TC); Tt = np.concatenate(TT); Wt = np.concatenate(TW)
    rows, cols, vals = [], [], []; rhs = np.zeros(nX)
    for a in range(4):
        ma = I[:, a] >= 0
        np.add.at(rhs, I[ma, a], (Wt * Tt * C[:, a])[ma])
        for b in range(4):
            mb = ma & (I[:, b] >= 0); rows.append(I[mb, a]); cols.append(I[mb, b]); vals.append((Wt * C[:, a] * C[:, b])[mb])
    Mx = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(nX, nX))
    X_ = sla.spsolve(Mx.tocsc(), rhs); dl = X_[:nG]; uR = X_[nG:]
    say(f"road give-way: {len(roads)} roads, {nX - nG} nodes, offset |u| p90/max {np.percentile(np.abs(uR), 90):.2f}/{np.abs(uR).max():.2f} m" if len(uR) else "road give-way: no roads yet")   # a new map has none (📄5.2f)
    Mx = np.zeros((nG, nG)); rhs = rhs[:nG]                    # (for the debug dump)
    import json as _j, os as _o
    if _o.environ.get("GRADE_DEBUG"):
        dbg = []
        for gi, g in enumerate(G_):
            s_ = bbox[gi]; m_ = gid[s_] == gi; yy_, xx_ = np.nonzero(m_)
            dbg.append(dict(g=gi, x=float((xx_.mean() + s_[1].start) * c), y=float((yy_.mean() + s_[0].start) * c), n=len(g),
                            types=[info[k]["kind"] for k in g], level=float(np.nanmedian(T[s_][m_])), shift=float(dl[gi]),
                            area_w=float(P[gi] * A[gi] * DIRT_W), diag=float(Mx[gi, gi]), rhs=float(rhs[gi]),
                            links={int(j): round(float(-Mx[gi, j]), 1) for j in np.nonzero(Mx[gi])[0] if j != gi}))
        _j.dump(dbg, open(_o.environ["GRADE_DEBUG"], "w"))
    if len(dl): say(f"group shifts: |d| p50/p90/max {np.percentile(np.abs(dl), 50):.2f}/{np.percentile(np.abs(dl), 90):.2f}/{np.abs(dl).max():.2f} m")
    # 5. offset field
    D = np.full(H.shape, np.nan)
    for gi in range(len(G_)):
        s = bbox[gi]; m = gid[s] == gi; D[s][m] = (T[s] + dl[gi] - H[s])[m]
    D[road] = Dr[road]
    ry, rx = np.nonzero(RID >= 0); ka, kb, f = rnode(ry, rx); D[ry, rx] += (1 - f) * X_[ka] + f * X_[kb]
    for area, zd in ABUTPAD: D[area] = zd - H[area]
    D[keep] = 0.0
    # lots give way: an 8 m band next to buildings, roads and the bridge ends is left free so the offset can blend there
    lotc = np.zeros(H.shape, bool)
    for gi, g in enumerate(G_):
        if info[g[0]]["kind"] == "lot": s = bbox[gi]; lotc[s] |= gid[s] == gi
    lotc |= LOTS & np.isnan(D)
    if SOFT_LOTS: D[lotc] = np.nan                    # user, 17:41: lots are the space the buildings' offsets blend across
    else:
        hard = (~np.isnan(D)) & ~lotc
        D[lotc & (ndi.distance_transform_edt(~hard) * c < LOT_FREE)] = np.nan
    fixed = ~np.isnan(D)
    dist, (iy, ix) = ndi.distance_transform_edt(~fixed, return_indices=True); dist = dist * c
    # user, 17:48: shapes within 2 x FADE of each other blend straight into each other (the Laplace fill is linear across a gap);
    # edges with nothing that near fade to natural ground over FADE m. So only ground farther than FADE from every shape is pinned.
    r = FADE
    zero = (~fixed) & (dist >= r) & ~(lotc if SOFT_LOTS else False)   # inside lots nothing is pinned to natural ground
    X = np.where(fixed, D, 0.0); X[zero] = 0.0; free = (~fixed) & (~zero)
    X = laplace_fill(X, free)                         # linear across a gap between two shapes, using all the room there is
    say(f"offset field: fixed {int(fixed.sum())} m2, blended {int(free.sum())} m2, |offset| p99 {np.percentile(np.abs(X[fixed | free]), 99):.2f} m")
    Hn = H + X
    edge = ndi.binary_dilation(fixed, iterations=2) & ndi.binary_dilation(~fixed, iterations=2) & ~keep   # soften the seams, 1 m
    return np.where(edge, ndi.gaussian_filter(Hn, 1.0), Hn)
