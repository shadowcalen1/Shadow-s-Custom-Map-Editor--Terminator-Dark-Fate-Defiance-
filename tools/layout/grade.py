"""grade.py <layout> <base build dir> <out build dir> [--preview png] - height pass for a layout (📄5.2b).
Roads get a level cross-section on a smoothed along-road profile, building pads go flat, lots get a gentle plane,
plazas (stadium) go dead flat; everything blends into the land over a bank. Lidar spikes on gentle ground are
median-filtered first. The bridge and its canyon are left alone. Writes a copy of the base build with a new HGHT."""
import sys, os, json, math, struct, zlib, shutil
import numpy as np
from scipy import ndimage as ndi
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import scene, landio
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from PIL import Image, ImageDraw

a = [x for x in sys.argv[1:] if not x.startswith("--")]
scp, base, out = a[:3]
prev = sys.argv[sys.argv.index("--preview") + 1] if "--preview" in sys.argv else None
sc = scene.load(scp); name = sc["name"]; S = sc["size_m"]
d = open(os.path.join(base, name + ".land"), "rb").read()
_, hm, H0 = landio.read_height(d); N = H0.shape[0]; c = S / (N - 1)          # 1 m cells, row 0 = south = y 0
H0 = H0.astype(np.float64)
say = lambda *x: print(*x, flush=True)
IG = "--islandgen" in sys.argv                   # 21 Nov: the base build's heights come from IslandGen (bridge earthworks, underpass floors and
if "--map" in sys.argv: mp = json.load(open(sys.argv[sys.argv.index("--map") + 1]))   # road grading done there); grade is the final pass
if "--base-dem" in sys.argv:                      # grade from the clean landform DEM instead of the base build's heights (which still carry
    mp = json.load(open(sys.argv[sys.argv.index("--base-dem") + 1]))   # the old pipeline's road cuts, pads and lot terraces: user's "divots", 14 Nov)
    root_ = os.path.dirname(os.path.dirname(HERE)); dem = np.load(os.path.join(root_, mp["dem_landform"])).astype(np.float64)
    dem = ndi.gaussian_filter(dem, mp["smooth_sigma_m"]); s_ = mp["scale"]; half = mp["terrain_m"] / s_ / 2; cx_, cr_ = mp["terrain_centre_crop"]
    gyy, gxx = np.mgrid[0:N, 0:N].astype(np.float64) * c
    zz = ndi.map_coordinates(dem, [cr_ + half - gyy / s_, cx_ - half + gxx / s_], order=1, mode="nearest"); del gyy, gxx, dem
    Hl = (zz - zz.min()) * s_ + mp["base_height_m"]; Hl += np.median(H0 - Hl)      # same datum as the old base (the deck height is absolute)
    say(f"clean base from {mp['dem_landform']}: differs from the old base by p1/p99 {np.percentile(Hl - H0, 1):.2f}/{np.percentile(Hl - H0, 99):.2f} m")
    eb = np.zeros_like(H0, bool)                  # keep the old base's bridge earthwork (approach ramps) near the bridge ends: 60 m, blended over 30 m
    for p_ in sc["spines"]:
        if p_["kind"] == "bridge" and len(p_["pts"]) >= 2:
            for q_ in (p_["pts"][0], p_["pts"][-1]): eb[int(round(q_[1] / c)), int(round(q_[0] / c))] = True
    de = ndi.distance_transform_edt(~eb) * c; we = np.clip((90 - de) / 30, 0, 1); we = we * we * (3 - 2 * we)
    H0 = Hl * (1 - we) + H0 * we; del de, we, eb, Hl

def smoothstep_(t): t = np.clip(t, 0, 1); return t * t * (3 - 2 * t)
BRIDGE_ENDS = []
for p_ in sc["spines"]:                                   # 1 = free, 0 = within 60 m of a bridge end (blended to 90 m)
    if p_["kind"] == "bridge" and len(p_["pts"]) >= 2:
        e_ = np.zeros_like(H0, bool)
        for q_ in (p_["pts"][0], p_["pts"][-1]): e_[int(round(q_[1] / c)), int(round(q_[0] / c))] = True
        BRIDGE_ENDS.append(smoothstep_((ndi.distance_transform_edt(~e_) * c - 60) / 30)); del e_
# 1. lidar spikes on gentle ground
med = ndi.median_filter(H0, 7)
gy, gx = np.gradient(med, c); slope = np.hypot(gx, gy)
spike = (np.abs(H0 - med) > 1.5) & (slope < 0.35)
spike = ndi.binary_dilation(spike, iterations=2)
H = np.where(spike, med, H0); say(f"spikes fixed: {int(spike.sum())} cells")
# 1a. neighbourhood grading (user, 14 Nov: every building and road still showed as its own little terrace). Like a real
# subdivision, the built-up area is first smoothed as a whole (Gaussian TOWN_SIGMA m), so pads and roads then need only small
# cuts. Canyon walls and other large-scale steep ground are held; the built-up mask fades out 30-60 m from what was built.
TOWN_SIGMA = float(sys.argv[sys.argv.index("--town-smooth") + 1]) if "--town-smooth" in sys.argv else 0.0
if TOWN_SIGMA > 0:
    imb = Image.new("1", (N, N)); drb = ImageDraw.Draw(imb)
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try:
            for q in scene.building_polys(b): drb.polygon([(x / c, y / c) for x, y in (q.exterior.coords if hasattr(q, "exterior") else q)], fill=1)
        except Exception: pass
    for z in sc["zones"]:
        if len(z["pts"]) >= 3: drb.polygon([(x / c, y / c) for x, y in z["pts"]], fill=1)
    for p_ in sc["spines"]:
        if p_["kind"] == "road" and len(p_["pts"]) >= 2: drb.line([(x / c, y / c) for x, y in p_["pts"]], fill=1, width=max(1, int(p_["width_m"] / c)))
    dbu = ndi.distance_transform_edt(~np.asarray(imb, bool)) * c; del imb
    wt = 1 - smoothstep_((dbu - 30) / 30); del dbu
    gyL, gxL = np.gradient(ndi.gaussian_filter(H, 15.0), c); wt *= 1 - smoothstep_((np.hypot(gxL, gyL) - 0.12) / 0.10); del gyL, gxL
    for b_ in BRIDGE_ENDS: wt *= b_                                          # leave the bridge approaches alone
    Ht = ndi.gaussian_filter(H, TOWN_SIGMA); H = H * (1 - wt) + Ht * wt
    say(f"neighbourhood grading: sigma {TOWN_SIGMA:.0f} m over {int((wt > 0.5).sum())} m2, change p99 {np.percentile(np.abs(Ht - H)[wt > 0.5], 99) if (wt > 0.5).any() else 0:.2f} m"); del Ht, wt
Hs = ndi.gaussian_filter(H, 2.0)

NUM = np.zeros_like(H); DEN = np.zeros_like(H); WMX = np.zeros_like(H); RCORE = np.zeros_like(H, bool)
RTN = np.zeros_like(H); RTW = np.zeros_like(H)                     # road and path cores alone (for --shapes)
def smoothstep(t): t = np.clip(t, 0, 1); return t * t * (3 - 2 * t)
def bilin(Z, x, y):
    return ndi.map_coordinates(Z, [np.asarray(y) / c, np.asarray(x) / c], order=1, mode="nearest")
def box(x0, y0, x1, y1):
    i0 = max(0, int(y0 / c)); i1 = min(N, int(math.ceil(y1 / c)) + 1)
    j0 = max(0, int(x0 / c)); j1 = min(N, int(math.ceil(x1 / c)) + 1)
    return i0, i1, j0, j1
def put(i0, i1, j0, j1, target, w, pr):
    s = (slice(i0, i1), slice(j0, j1)); m = w > 0
    NUM[s][m] += (w * pr * target)[m]; DEN[s][m] += (w * pr)[m]; WMX[s] = np.maximum(WMX[s], w)

# bridge corridor stays untouched; roads ramp to its abutment height over PIN_M (no step where the corridor ends)
import bridge_ends as _be
_be.SC = sc
approach_ = _be.approach_; under_roads_ = _be.under_roads_
keep = np.zeros_like(H, bool); BRIDGES = []; ABUTPAD = []; PIN_M = 40.0; EMB = []; ABUT_END = []; DECKS = []; CLEAR_M = float(sys.argv[sys.argv.index('--clear') + 1]) if '--clear' in sys.argv else 5.0; WATERM = np.zeros_like(H, bool)
import bridge_ends
BANK_RATIO = float(sys.argv[sys.argv.index("--bank-ratio") + 1]) if "--bank-ratio" in sys.argv else 3.0; BANK_MAX = float(sys.argv[sys.argv.index("--bank-max") + 1]) if "--bank-max" in sys.argv else 20.0                   # user, 14 Nov: no steep cuts where there is room for a gentle grade
for p in sc["spines"]:
    if p["kind"] == "bridge" and len(p["pts"]) >= 2:
        g = LineString(p["pts"]).buffer(p.get("width_m", 12) / 2 + 4)
        zd = (p["top_m"] - 0.2) if p.get("top_m") else float(np.mean([H0[int(round(q[1] / c)), int(round(q[0] / c))] for q in (p["pts"][0], p["pts"][-1])]))
        BRIDGES.append((g, zd, [p["pts"][0], p["pts"][-1]]))
        im = Image.new("L", (N, N)); ImageDraw.Draw(im).polygon([(x / c, y / c) for x, y in g.exterior.coords], fill=1)
        cor = np.asarray(im, bool); BRMASK = (BRMASK | cor) if 'BRMASK' in globals() else cor.copy()
        (ax_, ay_), (bx_, by_) = p["pts"][0], p["pts"][-1]; Lb_ = math.hypot(bx_ - ax_, by_ - ay_); ux_, uy_ = (bx_ - ax_) / Lb_, (by_ - ay_) / Lb_
        yy_, xx_ = np.mgrid[0:N, 0:N] * c; tt_ = (xx_ - ax_) * ux_ + (yy_ - ay_) * uy_; del yy_, xx_
        te_ = p.get("top_ends_m"); za_, zb_ = ((te_[0] - 0.2, te_[1] - 0.2) if te_ else (zd, zd))   # sloped decks (Chattanooga, 19 Nov)
        zdt = za_ + (zb_ - za_) * np.clip(tt_ / Lb_, 0, 1)                      # deck height along the axis
        def padlen_(e):                                                          # pad runs to where the ground falls 3 m below the deck (at most 14 m)
            for t_ in np.arange(3.0, bridge_ends.PAD_MAX + 0.1, 1.0):
                tq = t_ if e == 0 else Lb_ - t_; zq = za_ + (zb_ - za_) * tq / Lb_
                if zq - float(H0[min(N - 1, int(round((ay_ + uy_ * tq) / c))), min(N - 1, int(round((ax_ + ux_ * tq) / c)))]) > 3: return t_
            return bridge_ends.PAD_MAX
        pA_, pB_ = padlen_(0), padlen_(1)
        yy2_, xx2_ = np.mgrid[0:N, 0:N] * c; vv_ = np.abs(-(xx2_ - ax_) * uy_ + (yy2_ - ay_) * ux_); del yy2_, xx2_
        inw_ = vv_ <= p.get("width_m", 12) / 2 + 1.0; del vv_                    # user, 21 Nov: a pad wider than the deck stood out as a lump
        UNDER_ = under_roads_(p, ax_, ay_, ux_, uy_, Lb_)                         # roads passing under: the pads stop 6 m short of them
        if UNDER_:
            pA_ = max(3.0, min(pA_, min(t0 for t0, t1, z in UNDER_) - 6)); pB_ = max(3.0, min(pB_, Lb_ - max(t1 for t0, t1, z in UNDER_) - 6))
        endA, endB = cor & inw_ & (tt_ < pA_), cor & inw_ & (tt_ > Lb_ - pB_)    # deck ends: bearing on ground (user, 20 Nov: overpasses need short pads)
        EMB.append(dict(id=p["id"], a=(ax_, ay_), u=(ux_, uy_), L=Lb_, z=(za_, zb_), pad=(pA_, pB_), hw=p.get("width_m", 12) / 2 + 4, under=UNDER_))
        keep |= cor & ~(endA | endB) & (H0 < zdt - 3)                            # under the span: natural ground stays
        hi_ = cor & (H0 >= zdt - 3) & ~(endA | endB); half_ = tt_ < Lb_ / 2; del zdt
        hi_ &= inw_
        if UNDER_:                                                               # no pad cells over an underpass band
            for t0u, t1u, zu in UNDER_: hi_ &= ~((tt_ > t0u - 6) & (tt_ < t1u + 6))
        ABUTPAD.append((endA | (hi_ & half_), za_)); ABUTPAD.append((endB | (hi_ & ~half_), zb_))   # a pad at each end's deck height
        del tt_
        ABUT_END.append((ax_, ay_)); ABUT_END.append((bx_, by_)); DECKS.append(dict(a=(ax_, ay_), u=(ux_, uy_), L=Lb_, z=(za_ + 0.2, zb_ + 0.2), ends=((ax_, ay_), (bx_, by_))))

# the river keeps the base build's bed (Chattanooga, 19 Nov: blended offsets lifted 28 % of the walkable shelf above the water)
if ("--base-dem" in sys.argv or "--map" in sys.argv) and mp.get("river"):
    root_ = os.path.dirname(os.path.dirname(HERE)); wm_ = np.load(os.path.join(root_, mp["river"]["water_mask"])).astype(np.float32)
    s_ = mp["scale"]; half_ = mp["terrain_m"] / s_ / 2; cx_, cr_ = mp["terrain_centre_crop"]
    gyy, gxx = np.mgrid[0:N, 0:N].astype(np.float64) * c
    WATERM = ndi.map_coordinates(wm_, [cr_ + half_ - gyy / s_, cx_ - half_ + gxx / s_], order=0, mode="constant", cval=0) > 0.5; keep |= WATERM; del gyy, gxx, wm_
    say(f"river held: {int(keep.sum())} cells kept")
# 1b. fill narrow dips (old ditches, swales, cut edges left in the lidar) on gentle ground, before anything is graded.
# A dip narrower than ~2 x FILL_R and shallower than FILL_MAX is raised to the closing of the ground (fill only, never cut);
# the canyon (far wider), steep ground and the bridge corridor are left alone. User, 14 Nov: divots where a gentle grade fits.
FILL_R = int(float(sys.argv[sys.argv.index("--fill-r") + 1]) if "--fill-r" in sys.argv else 10); FILL_MAX = 3.0
if "--fill" in sys.argv:   # off by default: the clean base (--base-dem) removes the old terraces; this pass hardly helped (📄6.2a)
    Hc = ndi.grey_closing(H, size=(2 * FILL_R + 1, 2 * FILL_R + 1))
    Hc = np.minimum(Hc, ndi.grey_closing(H, footprint=np.add.outer(np.arange(-FILL_R, FILL_R + 1) ** 2, np.arange(-FILL_R, FILL_R + 1) ** 2) <= FILL_R ** 2)) if FILL_R <= 12 else Hc
    gy_, gx_ = np.gradient(ndi.gaussian_filter(Hc, 3.0), c); gy2, gx2 = np.gradient(ndi.gaussian_filter(H, 15.0), c)
    gentle = (np.hypot(gx_, gy_) < 0.45) & (np.hypot(gx2, gy2) < 0.35)          # local surface not too steep, and not on a canyon wall
    fill = Hc - H; ok = gentle & (fill > 0.05) & (fill < FILL_MAX) & ~keep
    # (no opening: the trenches to fill are often only 1-3 m wide)
    Hf = np.where(ok, Hc, H); band_ = ndi.binary_dilation(ok, iterations=3) & ~ok
    H = np.where(band_ | ok, ndi.gaussian_filter(Hf, 1.5), H); Hs = ndi.gaussian_filter(H, 2.0)
    say(f"dips filled: {int(ok.sum())} cells, mean {fill[ok].mean() if ok.any() else 0:.2f} m, max {fill[ok].max() if ok.any() else 0:.2f} m")
# 1b. campus platforms (user, 14 Nov: in the lab every big building showed as its own cut-and-fill block; a 80-100 m building on
# 4-6 % ground needs +/-1.5 m at its edges). Big buildings (longest side >= PLAT_MIN m) are grouped with their neighbours and the lots
# that touch them (buffer PLAT_BUF m) into platforms; each platform is graded to one plane with at most PLAT_SLOPE, banks 1:3 up
# to 25 m outside. Roads and pads are then graded on top, so they follow the platforms instead of cutting their own steps.
if "--platforms" in sys.argv:
    from shapely.ops import unary_union as _uu
    PLAT_MIN, PLAT_BUF, PLAT_SLOPE = 30.0, 12.0, 0.01
    big = []
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try: ps = [q if isinstance(q, Polygon) else Polygon(q) for q in scene.building_polys(b)]
        except Exception: continue
        ps = [q for q in ps if q.is_valid]
        if not ps: continue
        u = _uu(ps); x0_, y0_, x1_, y1_ = u.bounds
        if max(x1_ - x0_, y1_ - y0_) >= PLAT_MIN: big.append(u.buffer(PLAT_BUF))
    lots_ = [Polygon(z["pts"]).buffer(0) for z in sc["zones"] if z["kind"] == "lot" and len(z["pts"]) >= 3]
    cl = _uu(big) if big else Polygon()
    cl = _uu([cl] + [l_ for l_ in lots_ if l_.intersects(cl)])
    cl = list(cl.geoms) if cl.geom_type == "MultiPolygon" else [cl]
    Hp = H.copy(); WP = np.zeros_like(H)
    for poly in cl:
        if poly.area < 200: continue
        x0_, y0_, x1_, y1_ = poly.bounds; i0, i1, j0, j1 = box(x0_ - 25, y0_ - 25, x1_ + 25, y1_ + 25)
        if i1 <= i0 or j1 <= j0: continue
        im_ = Image.new("L", (j1 - j0, i1 - i0)); dr_ = ImageDraw.Draw(im_)
        for g_ in [poly]:
            dr_.polygon([((x / c) - j0, (y / c) - i0) for x, y in g_.exterior.coords], fill=1)
            for h_ in g_.interiors: dr_.polygon([((x / c) - j0, (y / c) - i0) for x, y in h_.coords], fill=0)
        ins = np.asarray(im_, bool)
        if not ins.any(): continue
        Z = H[i0:i1, j0:j1]; yy_, xx_ = np.mgrid[i0:i1, j0:j1] * c
        A_ = np.c_[xx_[ins], yy_[ins], np.ones(ins.sum())]; k_ = np.linalg.lstsq(A_, Z[ins], rcond=None)[0]
        sl_ = math.hypot(k_[0], k_[1])
        if sl_ > PLAT_SLOPE: k_[0] *= PLAT_SLOPE / sl_; k_[1] *= PLAT_SLOPE / sl_
        k_[2] = np.mean(Z[ins] - k_[0] * xx_[ins] - k_[1] * yy_[ins]); T_ = k_[0] * xx_ + k_[1] * yy_ + k_[2]
        dist_ = ndi.distance_transform_edt(~ins) * c; bk_ = np.clip(3.0 * np.abs(T_ - Z), 4.0, 25.0)
        w_ = 1 - smoothstep_(dist_ / bk_); w_[dist_ > bk_] = 0; w_ *= ~keep[i0:i1, j0:j1]
        sub = (slice(i0, i1), slice(j0, j1)); upd = w_ > WP[sub]
        Hp[sub] = np.where(upd, H[sub] * (1 - w_) + T_ * w_, Hp[sub]); WP[sub] = np.maximum(WP[sub], w_)
    say(f"platforms: {len(cl)} from {len(big)} big buildings; cut/fill p99 {np.percentile(np.abs(Hp - H)[WP > 0.5], 99) if (WP > 0.5).any() else 0:.2f} m")
    H = Hp; del Hp, WP
Hs = ndi.gaussian_filter(H, 2.0)
ABUT = []                                         # distance field (m) to each bridge's abutment area: corridor cells near deck height
for area, zd in ABUTPAD:
    da = ndi.distance_transform_edt(~area) * c; ABUT.append((da, zd))
    w_ = np.clip(1 - (da - 0.0) / 10.0, 0, 1); w_ = w_ * w_ * (3 - 2 * w_); w_[area] = 1.0     # deck-height pad, 10 m bank
    if IG: continue                               # 22 Nov: IslandGen already made the pads; this 10 m bank raised ridges beside decks (user's circles)
    NUM += w_ * 6.0 * zd; DEN += w_ * 6.0; WMX = np.maximum(WMX, w_)
# 2. roads and paths
report = []; DIPS = []; RIVER_FLOOR = (mp['river'].get('surface_game_m', 13.95) + 0.5) if ('--base-dem' in sys.argv and mp.get('river')) else -1e9
for p in sc["spines"]:
    if p["kind"] not in ("road", "path") or len(p["pts"]) < 2: continue
    P = np.array(scene.sample(p["pts"], p.get("smooth", True), hd=p.get("hd")), float)
    seg = np.hypot(*np.diff(P, axis=0).T); keepi = np.r_[True, seg > 1e-6]; P = P[keepi]
    if len(P) < 2: continue
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; L = s[-1]
    hw = p["width_m"] / 2; road = p["kind"] == "road"
    z = bilin(Hs, P[:, 0], P[:, 1])
    sig = (max(10.0, 3 * p["width_m"]) if road else 4.0) / max(1e-6, np.mean(np.diff(s)))
    zp = ndi.gaussian_filter1d(z, sig, mode="nearest") if len(z) > 3 else z
    if IG and 'BRMASK' in globals():                  # 22 Nov: near decks IslandGen's road heights stand (its floors and 1:12 ramps); grade's smoothing
        if 'BRD' not in globals(): BRD = ndi.distance_transform_edt(~BRMASK) * c   # filled the dips and left steps at the deck's edge
        wI = 1 - np.clip((BRD[np.clip((P[:, 1] / c).astype(int), 0, N - 1), np.clip((P[:, 0] / c).astype(int), 0, N - 1)] - 30) / 30, 0, 1)
        zp = wI * bilin(H0, P[:, 0], P[:, 1]) + (1 - wI) * zp
    if road and BRIDGES:                              # roads at a bridge abutment ramp to the deck height (Euclidean, so junctions agree)
        z0 = bilin(H0, P[:, 0], P[:, 1])
        for (ab, zd), ep_ in zip(ABUT, ABUT_END):
            if not any(approach_(P, ep_, D_["u"]) for D_ in DECKS if ep_ in D_["ends"]): continue     # user, 20 Nov: only roads that end at the deck ramp to it; roads passing under stay down
            dA = ab[np.clip((P[:, 1] / c).astype(int), 0, N - 1), np.clip((P[:, 0] / c).astype(int), 0, N - 1)]
            if dA.min() > 3: continue
            w_ = np.clip(1 - dA / PIN_M, 0, 1); w_ = w_ * w_ * (3 - 2 * w_) * (np.abs(z0 - zd) < 6); zp = w_ * zd + (1 - w_) * zp
    for D_ in (DECKS if road and not IG else []):     # user, 20 Nov: clearance under decks (tank navmesh agent 3.0 m + 2 m): the road dips
        if any(approach_(P, e_, D_["u"]) for e_ in D_["ends"]): continue   # approach roads
        t_ = (P[:, 0] - D_["a"][0]) * D_["u"][0] + (P[:, 1] - D_["a"][1]) * D_["u"][1]; v_ = -(P[:, 0] - D_["a"][0]) * D_["u"][1] + (P[:, 1] - D_["a"][1]) * D_["u"][0]
        ins = (t_ >= 6) & (t_ <= D_["L"] - 6) & (np.abs(v_) <= 12)
        if not ins.any(): continue
        cap_ = np.maximum(D_["z"][0] + (D_["z"][1] - D_["z"][0]) * t_ / D_["L"] - 2.3 - CLEAR_M, RIVER_FLOOR)
        env = np.full(len(P), 1e9)
        for i_ in np.where(ins)[0]: env = np.minimum(env, cap_[i_] + 0.08 * np.abs(s - s[i_]))   # 8 % ramps down and back up
        if (zp > env).any(): DIPS.append((p.get("name") or p["id"], round(float((zp - env).max()), 1)))
        zp = np.minimum(zp, env)
    bank = 6.0 if road else 2.0; R = hw + BANK_MAX          # banks widen with the height difference (slope <= 1:BANK_RATIO), up to BANK_MAX
    i0, i1, j0, j1 = box(P[:, 0].min() - R, P[:, 1].min() - R, P[:, 0].max() + R, P[:, 1].max() + R)
    if i1 <= i0 or j1 <= j0: continue
    yy, xx = np.mgrid[i0:i1, j0:j1] * c
    best = np.full(xx.shape, 1e9); tz = np.zeros(xx.shape)
    for k in range(len(P) - 1):
        ax, ay = P[k]; bx, by = P[k + 1]; dx, dy = bx - ax, by - ay; l2 = dx * dx + dy * dy
        t = np.clip(((xx - ax) * dx + (yy - ay) * dy) / l2, 0, 1)
        dd = np.hypot(xx - ax - t * dx, yy - ay - t * dy)
        tr = ((xx - ax) * dx + (yy - ay) * dy) / l2                                # 22 Nov: flat road ends: no bank wrapping round a dead end
        if k == 0: dd = np.where(tr < -0.5 / np.sqrt(l2), 1e9, dd)                # (Riverside's carriageways end at a stock overpass: their round
        if k == len(P) - 2: dd = np.where(tr > 1 + 0.5 / np.sqrt(l2), 1e9, dd)    # banks raised ridges along its sides, user's circles)
        m = dd < best
        best[m] = dd[m]; tz[m] = (zp[k] + t * (zp[k + 1] - zp[k]))[m]
    bk = np.clip(BANK_RATIO * np.abs(tz - Hs[i0:i1, j0:j1]), bank, BANK_MAX)
    w = 1 - smoothstep((best - hw - 0.5) / bk)
    w[best > hw + 0.5 + bk] = 0
    put(i0, i1, j0, j1, tz, w, np.where(best <= hw + 0.5, 5.0, 1.0) if road else 0.3)
    if road: RCORE[i0:i1, j0:j1] |= best <= hw + 1.0   # the carriageway itself outranks pads and lots
    core_ = (best <= hw + 0.5) & road; pr_ = 5.0   # paths are not fixed in --shapes: they blend like open ground
    RTN[i0:i1, j0:j1] += np.where(core_, tz * pr_, 0); RTW[i0:i1, j0:j1] += np.where(core_, pr_, 0)
    if road and L > 20:
        g = np.abs(np.diff(zp)) / np.maximum(np.diff(s), 1e-6)
        report.append((float(np.percentile(g, 95)), p.get("name") or p["id"], round(L)))

if DIPS: say(f"roads dipped under decks for {CLEAR_M} m clearance: {DIPS}")
keep &= ~(ndi.binary_dilation(RCORE, iterations=3) & ~WATERM)        # road cells under a span are graded (the dip), not held
SHAPES = "--shapes" in sys.argv
if SHAPES:
    import grade_shapes
    RT = np.where(RTW > 0, RTN / np.maximum(RTW, 1e-9), 0)
    Hn = grade_shapes.solve(H, Hs, c, sc, scene, RT, RTW, ABUTPAD, keep, say, float(sys.argv[sys.argv.index('--lam') + 1]) if '--lam' in sys.argv else 10.0)
else:
    # 3. pads, lots, plazas
    def poly_mask(poly, R):
        x0, y0, x1, y1 = poly.bounds; i0, i1, j0, j1 = box(x0 - R, y0 - R, x1 + R, y1 + R)
        if i1 <= i0 or j1 <= j0: return 0, 0, 0, 0, np.zeros((0, 0), bool), None
        im = Image.new("L", (j1 - j0, i1 - i0)); dr = ImageDraw.Draw(im)
        dr.polygon([((x / c) - j0, (y / c) - i0) for x, y in poly.exterior.coords], fill=1)
        inside = np.asarray(im, bool)
        dist = ndi.distance_transform_edt(~inside) * c
        return i0, i1, j0, j1, inside, dist
    def flat_area(poly, bank, pr, plane=False, maxslope=0.05):
        if poly.is_empty or poly.area < 1: return
        i0, i1, j0, j1, inside, dist = poly_mask(poly, BANK_MAX)
        if not inside.any(): return
        Z = Hs[i0:i1, j0:j1]; yy, xx = np.mgrid[i0:i1, j0:j1] * c
        if plane:
            A = np.c_[xx[inside], yy[inside], np.ones(inside.sum())]; k = np.linalg.lstsq(A, Z[inside], rcond=None)[0]
            sl = math.hypot(k[0], k[1])
            if sl > maxslope: k[0] *= maxslope / sl; k[1] *= maxslope / sl
            k[2] = np.mean(Z[inside] - k[0] * xx[inside] - k[1] * yy[inside])
            T = k[0] * xx + k[1] * yy + k[2]
        else:
            T = np.full(Z.shape, np.median(Z[inside]))
        bk = np.clip(BANK_RATIO * np.abs(T - Z), bank, BANK_MAX)
        w = 1 - smoothstep(dist / bk); w[dist > bk] = 0
        put(i0, i1, j0, j1, T, w, pr)
    nb = 0
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try: ps = scene.building_polys(b, 1.0)
        except Exception: continue
        # one level per building (user, 14 Nov, lab relief): the big nasa/ind models are made of up to 13 footprint parts and each
        # part used to get its own median, up to 2.4 m apart under one model; the model stands at one z, so the pad is the union
        ps = [q if isinstance(q, Polygon) else Polygon(q) for q in ps]; ps = [q.buffer(0) for q in ps if q.area > 4]
        if not ps: continue
        u = unary_union(ps)
        for q in (u.geoms if u.geom_type == "MultiPolygon" else [u]): flat_area(Polygon(q.exterior), 4.0, 2.0)
        nb += 1
    for zn in sc["zones"]:
        q = Polygon(zn["pts"]).buffer(0)
        if zn["kind"] == "lot": flat_area(q, 4.0, 1.5, plane=True)
        elif zn["kind"] == "plaza": flat_area(q, 6.0, 4.0)
    say(f"pads {nb}, zones {len(sc['zones'])}")

    # 4. blend
    T = np.where(DEN > 0, NUM / np.maximum(DEN, 1e-9), H)
    Hn = H * (1 - WMX) + T * WMX
    band = (WMX > 0.01) & (WMX < 0.99)
    Hn = np.where(band, ndi.gaussian_filter(Hn, 1.0), Hn)
    rc = ndi.gaussian_filter(RCORE.astype(float), 2.0)              # iron out steps where roads, junctions and pads meet
    Hn = Hn * (1 - rc) + ndi.gaussian_filter(Hn, 3.0) * rc
Hn = np.where(keep, H0, Hn)
dz = Hn - H0; big = np.abs(dz) > 6
Hn = H0 + np.clip(dz, -6, 6)
if IG:                                            # 21 Nov: IslandGen set the floors under decks (5 m clearance); grading roads that end on
    nhold = 0                                     # a deck (Georgia Avenue) lifted the road under the Riverside overpass to 3.55 m, so
    for e_ in EMB:                                # under every deck the ground may only go down from IslandGen's heights
        (ax_, ay_), (ux_, uy_), Lb_ = e_["a"], e_["u"], e_["L"]
        xs_ = [ax_, ax_ + ux_ * Lb_]; ys_ = [ay_, ay_ + uy_ * Lb_]; r_ = e_["hw"] + 2
        i0_, i1_ = max(0, int((min(ys_) - r_) / c)), min(N, int((max(ys_) + r_) / c) + 1); j0_, j1_ = max(0, int((min(xs_) - r_) / c)), min(N, int((max(xs_) + r_) / c) + 1)
        yy_, xx_ = np.mgrid[i0_:i1_, j0_:j1_] * c; t_ = (xx_ - ax_) * ux_ + (yy_ - ay_) * uy_; v_ = np.abs(-(xx_ - ax_) * uy_ + (yy_ - ay_) * ux_)
        m_ = (t_ >= 0) & (t_ <= Lb_) & (v_ <= r_); sub = Hn[i0_:i1_, j0_:j1_]; h0_ = H0[i0_:i1_, j0_:j1_]
        up_ = m_ & (np.abs(sub - h0_) > 1e-3); nhold += int(up_.sum()); sub[up_] = h0_[up_]   # 22 Nov: both ways (lowering broke a model's abutments)
    say(f"under decks: {nhold} cells held at IslandGen's height")
# underpass floors (user, 21 Nov: make the underpass wider): under a deck, from 6 m before to 6 m past each road band, the ground
# goes down to the road's graded level, so the walls stand clear of the carriageway
nfl = 0
for e_ in ([] if IG else EMB):
    for t0u, t1u, _ in e_["under"]:
        (ax_, ay_), (ux_, uy_) = e_["a"], e_["u"]; tm_ = (t0u + t1u) / 2; R_ = (t1u - t0u) / 2 + 40
        cx_, cy_ = ax_ + ux_ * tm_, ay_ + uy_ * tm_
        i0_, i1_ = max(0, int((cy_ - R_) / c)), min(N, int((cy_ + R_) / c) + 1); j0_, j1_ = max(0, int((cx_ - R_) / c)), min(N, int((cx_ + R_) / c) + 1)
        yy_, xx_ = np.mgrid[i0_:i1_, j0_:j1_] * c; t_ = (xx_ - ax_) * ux_ + (yy_ - ay_) * uy_; v_ = np.abs(-(xx_ - ax_) * uy_ + (yy_ - ay_) * ux_)
        band_ = (t_ > t0u - 6) & (t_ < t1u + 6) & (v_ <= e_["hw"])
        road_ = band_ & ndi.binary_dilation(RCORE, iterations=1)[i0_:i1_, j0_:j1_]
        if not road_.any(): continue
        sub = Hn[i0_:i1_, j0_:j1_]; zr_ = float(np.percentile(sub[road_], 90)); m_ = band_ & (sub > zr_) & ~road_
        sub[m_] = zr_; nfl += int(m_.sum())
say(f"underpass floors: {nfl} cells lowered")
# embankments under the deck ends (user, 20 Nov), except where a road runs underneath (export puts an abutment wall there)
WALLS = bridge_ends.wall_ends(sc); nemb = 0
for e_ in ([] if IG else EMB):
    for k_ in (0, 1):
        if WALLS.get(e_["id"], [True, True])[k_]: continue
        (ax_, ay_), (ux_, uy_), Lb_ = e_["a"], e_["u"], e_["L"]; zp_ = e_["z"][k_]; t0_ = e_["pad"][k_]
        R_ = bridge_ends.RAMP_TO + 30; ex_, ey_ = (ax_, ay_) if k_ == 0 else (ax_ + ux_ * Lb_, ay_ + uy_ * Lb_); sg_ = 1 if k_ == 0 else -1
        i0_, i1_ = max(0, int((ey_ - R_ - 30) / c)), min(N, int((ey_ + R_ + 30) / c) + 1); j0_, j1_ = max(0, int((ex_ - R_ - 30) / c)), min(N, int((ex_ + R_ + 30) / c) + 1)
        yy_, xx_ = np.mgrid[i0_:i1_, j0_:j1_] * c; t_ = sg_ * ((xx_ - ex_) * ux_ + (yy_ - ey_) * uy_); v_ = np.abs(-(xx_ - ex_) * uy_ + (yy_ - ey_) * ux_)
        dt_ = np.maximum(t_ - t0_, 0); dv_ = np.maximum(v_ - e_["hw"], 0)
        emb_ = zp_ - 0.5 * dt_ - 0.5 * dv_                                    # 1:2 down the axis from the pad edge, 1:2 side slopes
        emb_[(t_ < t0_ - 2) | (t_ > bridge_ends.RAMP_TO + 20)] = -1e9
        sub = Hn[i0_:i1_, j0_:j1_]; m_ = (emb_ > sub) & ~WATERM[i0_:i1_, j0_:j1_]
        sub[m_] = emb_[m_]; nemb += int(m_.sum())
say(f"embankments: {nemb} cells raised; abutment walls at " + ", ".join(f"{k} {'ab'[i]}" for k, w in WALLS.items() for i in (0, 1) if w[i]))
say(f"changed >0.25 m: {int((np.abs(dz) > .25).sum())} cells, |dz| p99 {(np.percentile(np.abs(dz[WMX > 0]), 99) if (WMX > 0).any() else 0.0):.2f} m, capped at 6 m: {int(big.sum())}")
report.sort(reverse=True); say("steepest roads (p95 grade, name, m):", [(round(g, 3), n, l) for g, n, l in report[:8]])

# 5. write
os.makedirs(out, exist_ok=True)
for f in os.listdir(base):
    if f.startswith(name + ".") and not f.endswith(".land"): shutil.copyfile(os.path.join(base, f), os.path.join(out, f))
u = np.clip(np.round(Hn / hm * 65535), 0, 65535).astype("<u2")
z = zlib.compress(u.tobytes(), 6)
i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]
open(os.path.join(out, name + ".land"), "wb").write(d[:i] + b"HGHT" + struct.pack("<I", len(z)) + z + d[i + 8 + n:])
say("wrote", os.path.join(out, name + ".land"))
if prev:
    gy, gx = np.gradient(Hn, c); sh = np.clip(0.5 + 0.5 * ((-gx - gy) / np.sqrt(2 + gx * gx + gy * gy) * 1.2), 0, 1)
    rgb = np.dstack([sh] * 3); dd = np.clip(dz / 3, -1, 1)
    rgb[..., 0] = np.clip(rgb[..., 0] + np.maximum(dd, 0) * .6, 0, 1); rgb[..., 2] = np.clip(rgb[..., 2] + np.maximum(-dd, 0) * .6, 0, 1)
    Image.fromarray((rgb[::-1] * 255).astype(np.uint8)).resize((1024, 1024)).save(prev); say("preview", prev)
