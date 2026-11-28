"""make_terrain.py <map.json> [out_dir] - real DEM crop -> Defiance map files (.land .limits .sws ...), 📄5.2a.
Real-world crop coords: x = column (east), r = row (south). Game coords: x east, y north, row 0 of HGHT = south (📄2b).
Everything scales by cfg.scale in plan AND height. Prints a heartbeat per stage."""
import sys, os, json, math, struct, zlib, shutil, time
import numpy as np
from scipy import ndimage
sys.path.insert(0, os.path.dirname(__file__)); import swsio, footprints as FP
OFFS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "catalogue", "footprint_offsets.json")))   # footprint centre in model space (from the logic box)
def foot_centre(t_, x_, y_, th_):
    o_ = OFFS.get(t_, [0, 0]); return x_ + o_[0] * math.cos(th_) - o_[1] * math.sin(th_), y_ + o_[0] * math.sin(th_) + o_[1] * math.cos(th_)

T0 = time.time()
def say(*a): print(f"[{time.time()-T0:5.1f}s]", *a, flush=True)

cfg = json.load(open(sys.argv[1])); root = os.path.join(os.path.dirname(__file__), "..")
for kv in sys.argv[3:]:                                   # overrides: key=json_value
    k, v = kv.split("=", 1); cfg[k] = json.loads(v)
P = lambda p: os.path.join(root, p)
out = sys.argv[2] if len(sys.argv) > 2 else P(cfg["out_dir"]); os.makedirs(out, exist_ok=True)
name, s, S = cfg["name"], cfg["scale"], cfg["terrain_m"]; N = S + 1
dem = np.load(P(cfg["dem"])).astype(np.float64)
half = S / s / 2; cx, cr = cfg["terrain_centre_crop"]
x0, rS = cx - half, cr + half                        # crop x of game x=0, crop row of game y=0 (south edge)
def g2c(gx, gy): return x0 + gx / s, rS - gy / s      # game -> crop
def c2g(x, r): return (x - x0) * s, (rS - r) * s      # crop -> game
say("smoothing"); dem = ndimage.gaussian_filter(dem, cfg["smooth_sigma_m"])

# --- bridge earthwork (in crop space, real metres) ---
def ss_(a, lo, hi): t_ = np.clip((a - lo) / (hi - lo), 0, 1); return t_ * t_ * (3 - 2 * t_)
br = cfg.get("bridge"); deck = None
if br:
    (nx, nr), (sx, sr) = br["north_end_crop"], br["south_end_crop"]
    zN = float(np.median(dem[int(nr)-2:int(nr)+3, int(nx)-2:int(nx)+3])); zS = float(np.median(dem[int(sr)-2:int(sr)+3, int(sx)-2:int(sx)+3]))
    H = (zN + zS) / 2 if br["deck_top_mode"] == "mid" else float(br["deck_top_mode"])
    if br.get("shape_json"): H = json.load(open(P(br["shape_json"])))["deck_top_real"]   # same height the roads were ramped to
    ax = np.array([sx - nx, sr - nr], float); L = np.linalg.norm(ax); ax /= L; pn = np.array([-ax[1], ax[0]])
    rr, xx = np.mgrid[0:dem.shape[0], 0:dem.shape[1]]
    u = (xx - nx) * ax[0] + (rr - nr) * ax[1]; v = (xx - nx) * pn[0] + (rr - nr) * pn[1]
    beyond = np.where(u < 0, -u, np.where(u > L, u - L, -1.0))         # distance past an abutment, -1 = over the span
    lvb = br["level_beyond_abutment_m"]; lvN, lvS = (lvb if isinstance(lvb, list) else [lvb, lvb])   # per end: [north, south]
    rp, hw, bl = (br[k] / s for k in ("ramp_beyond_m", "half_width_m", "blend_m"))
    lv = np.where(u < 0, lvN / s, lvS / s); lvN, lvS = lvN / s, lvS / s
    wa = np.clip(1 - (beyond - lv) / rp, 0, 1) * (beyond >= 0)          # 1 on the level pad, fading along the ramp
    wv = np.clip(1 - (np.abs(v) - hw) / bl, 0, 1)
    w = wa * wv; w = w * w * (3 - 2 * w)
    dem_before = dem.copy()
    dem = dem * (1 - w) + H * w
    span = ((u >= -lvN) & (u <= L + lvS)).astype(float) * wv; span = span * span * (3 - 2 * span)
    dem = np.where(dem > H, dem * (1 - span) + H * span, dem)       # cut anything above the deck under its footprint
    CLR = br.get("clearance_m", 10) / s                              # user: room under the bridge
    ci = br.get("clearance_from_abutment_m", 28) / s
    inner = ((u >= ci) & (u <= L - ci)).astype(float) * wv; inner = inner * inner * (3 - 2 * inner)
    dem = np.where(dem > H - CLR, dem * (1 - inner) + (H - CLR) * inner, dem)
    if cfg.get("road_mask"):                                         # earthwork never reshapes a graded road (roads to the deck are already ramped)
        rd_ = np.load(P(cfg["road_mask"])); rd_ = np.maximum(rd_, np.load(P(cfg["dirt_mask"]))) if cfg.get("dirt_mask") else rd_
        rw_ = np.clip(ndimage.gaussian_filter(ndimage.maximum_filter(rd_, 7), 2) * 1.5, 0, 1)
        rw_ = rw_ * ss_(H - dem_before, 1.0, 2.5)                    # only roads passing UNDER the deck; roads onto it follow the pad (user: hill in the road)
        dem = dem * (1 - rw_) + dem_before * rw_
    # relax the ground around each abutment (user: a hill in the road, a wall beside it): roads and the deck pad are
    # held, every other cell within relax_m of an end is smoothed towards its neighbours (Laplace-style), fading out
    RX = br.get("relax_m", 70) / s
    if RX > 0:
        rdh = np.load(P(cfg["road_mask"])) if cfg.get("road_mask") else np.zeros_like(dem)
        if cfg.get("dirt_mask"): rdh = np.maximum(rdh, np.load(P(cfg["dirt_mask"])))
        for ex, er in ((nx, nr), (sx, sr)):
            r0, r1, c0, c1 = int(er - RX * 1.4), int(er + RX * 1.4), int(ex - RX * 1.4), int(ex + RX * 1.4)
            sub_ = dem[r0:r1, c0:c1].copy(); yy_, xx_ = np.mgrid[r0:r1, c0:c1]
            dist_ = np.hypot(xx_ - ex, yy_ - er); fade = ss_(-dist_, -RX * 1.3, -RX)       # 1 inside RX, 0 at 1.3 RX
            hold = np.maximum(rdh[r0:r1, c0:c1] > 0.3, (w[r0:r1, c0:c1] > 0.9))
            fixed = sub_.copy()
            for _ in range(150):
                sub_ = ndimage.gaussian_filter(sub_, 2.0); sub_ = np.where(hold, fixed, sub_)
            dem[r0:r1, c0:c1] = fixed * (1 - fade) + sub_ * fade
    say(f"bridge: span {L:.0f} m real, ends {zN:.1f}/{zS:.1f}, deck top {H:.1f} real; earthwork max {np.abs(w*(H-dem)).max():.1f}")
    deck = dict(mid=((nx + sx) / 2, (nr + sr) / 2), H=H, axis=ax)

# --- building pads (crop space): each placed footprint + 1.5 m margin is levelled to the median beneath it ---
blds = json.load(open(P(cfg["buildings"])))["placements"] if cfg.get("buildings") else []
if blds:                                   # keep only buildings within cull_margin_m of the play area (user: drop the rest)
    pc_ = cfg["play_crop"]; mg = cfg.get("cull_margin_m", 50) / s; n0 = len(blds)
    blds = [b for b in blds if b.get("zone") == "locked" or (pc_[0] - mg <= b["x"] <= pc_[2] + mg and pc_[1] - mg <= b["r"] <= pc_[3] + mg)]   # hand-placed buildings are never culled
    say(f"buildings: {len(blds)} of {n0} within {cfg.get('cull_margin_m', 50)} m of the play area")
import csv as _csv
_fp = {r_["type"]: r_["footprint_xy_m"] for r_ in _csv.DictReader(open(P("tools/data/catalogue/assets_buildings.csv")))}
_fp.update({t_: f"{v_[2]}x{v_[3]}" for t_, v_ in OFFS.items() if isinstance(v_, list)})   # model bounds win (same table as the centre)
_COMP = json.load(open(P(cfg["kits"])))["composites"] if cfg.get("kits") else {}
def expand(b):
    """a placement -> [(type, origin x, origin y, theta)] in game metres (composites expanded). One place for this, so the
    records, pads and road cut-outs agree."""
    if "game" in b: return [(b["type"], b["game"]["x"], b["game"]["y"], math.radians(b["game"]["yaw_deg"]))]
    gxb, gyb = c2g(b["x"], b["r"])
    if b["type"] in _COMP:
        c_ = _COMP[b["type"]]; fx, fy = c_["size_m"]
        th = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2); ct, st_ = math.cos(th), math.sin(th)
        return [(m["type"], gxb + m["u"] * ct - m["v"] * st_, gyb + m["u"] * st_ + m["v"] * ct, th + math.radians(m["yaw_deg"])) for m in c_["members"]]
    fx, fy = [float(v) for v in _fp[b["type"]].split("x")]
    th = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2)
    o_ = OFFS.get(b["type"], [0, 0])                                   # placement x/r is the footprint-rectangle centre
    return [(b["type"], gxb - (o_[0] * math.cos(th) - o_[1] * math.sin(th)), gyb - (o_[0] * math.sin(th) + o_[1] * math.cos(th)), th)]
if blds:
    from PIL import Image, ImageDraw
    padz = np.zeros_like(dem); padw = np.zeros_like(dem, dtype=np.float32); padl = np.zeros(dem.shape, bool)
    for b in blds:
        # true footprint (union of the logic boxes, +1.5 m), in crop coordinates (user, 13 Nov: L-shaped buildings)
        im = Image.new("L", (dem.shape[1], dem.shape[0]), 0); dr_ = ImageDraw.Draw(im); allp = []
        for tp_, ox_, oy_, th_ in expand(b):
            for poly_ in FP.polys(tp_, ox_, oy_, th_, 1.5):
                pc_ = [g2c(px_, py_) for px_, py_ in poly_]; dr_.polygon(pc_, fill=1); allp += pc_
        if not allp: continue
        pts = allp
        x0_, x1_ = int(max(0, min(p_[0] for p_ in pts))), int(min(dem.shape[1], max(p_[0] for p_ in pts) + 1))
        r0_, r1_ = int(max(0, min(p_[1] for p_ in pts))), int(min(dem.shape[0], max(p_[1] for p_ in pts) + 1))
        if x1_ <= x0_ or r1_ <= r0_: continue
        m = np.asarray(im, bool)[r0_:r1_, x0_:x1_]
        if not m.any(): continue
        padz[r0_:r1_, x0_:x1_][m] = np.median(dem[r0_:r1_, x0_:x1_][m]); padw[r0_:r1_, x0_:x1_][m] = 1
        if b.get("zone") == "locked": padl[r0_:r1_, x0_:x1_] |= m
    dist_, (iy_, ix_) = ndimage.distance_transform_edt(padw == 0, return_indices=True)
    fill = ndimage.gaussian_filter(padz[iy_, ix_], 2.0)               # nearest pad height, softened between neighbouring pads
    BL = cfg.get("pad_blend_m", 12) / s                               # user: blend levelled ground in, no harsh cuts
    wsoft = np.clip(1 - dist_ / BL, 0, 1); wsoft = wsoft * wsoft * (3 - 2 * wsoft)
    if cfg.get("road_mask"):                                         # roads keep their graded profile; the blend stops at them
        rd_ = np.load(P(cfg["road_mask"])); rd_ = np.maximum(rd_, np.load(P(cfg["dirt_mask"]))) if cfg.get("dirt_mask") else rd_
        rk_ = 1 - np.clip(ndimage.maximum_filter(rd_, 3) * 1.5, 0, 1)
        # a generated building's pad never reshapes a road it touches (user, 13 Nov: steps in roads); only the user's
        # hand-placed buildings, which he put over roads on purpose, level the road under them
        wsoft = np.where(padl & cfg.get("cut_road_under_hand_buildings", False), 1.0, np.where(padw > 0, rk_, wsoft * rk_))   # roads keep their profile under every building
    dem = dem * (1 - wsoft) + fill * wsoft
    say(f"{len(blds)} building pads levelled")
# --- relax: soften sharp cut banks and pad edges (user, 13 Nov: sharp relief that need not exist). Roads, building pads
# and real landforms (canyon walls, from landform_dem's protect mask) are held; every other cell within relax_m of a
# held road or pad is smoothed towards its neighbours (harmonic fill), so banks become even slopes between them.
RL = cfg.get("relax", {})
if RL.get("on", True) and cfg.get("road_mask"):
    rdh_ = np.load(P(cfg["road_mask"])); rdh_ = np.maximum(rdh_, np.load(P(cfg["dirt_mask"]))) if cfg.get("dirt_mask") else rdh_
    if cfg.get("lot_mask"): rdh_ = np.maximum(rdh_, np.load(P(cfg["lot_mask"])))     # lots keep their plane
    built = (rdh_ > 0.3) | ((padw > 0) if blds else False)
    prot = np.load(P(cfg["landform_protect"])) > 0.5 if cfg.get("landform_protect") else np.zeros(dem.shape, bool)
    if br: prot |= (w > 0.05) if isinstance(w, np.ndarray) else prot                   # the bridge earthwork stays as built
    hold = built | prot
    near = ndimage.distance_transform_edt(~built) < RL.get("relax_m", 30) / s
    fade = ndimage.gaussian_filter(near.astype(np.float32), 4) * (~hold)
    fixed = dem.copy(); sm = dem.copy()
    for _ in range(RL.get("iters", 60)):
        sm = ndimage.gaussian_filter(sm, 2.0); sm = np.where(hold, fixed, sm)
    gy0, gx0 = np.gradient(dem); before = float((np.hypot(gx0, gy0) > math.tan(math.radians(20)))[near & ~hold].mean())
    dem = fixed * (1 - fade) + sm * fade
    gy1, gx1 = np.gradient(dem); after = float((np.hypot(gx1, gy1) > math.tan(math.radians(20)))[near & ~hold].mean())
    say(f"relaxed banks near roads/pads: cells over 20 deg {before*100:.1f} % -> {after*100:.1f} %")
    del fixed, sm, gx0, gy0, gx1, gy1, near, fade, hold, prot, built, rdh_
import gc; gc.collect()

# --- heights: sample game grid ---
gy, gx = np.mgrid[0:N, 0:N].astype(np.float64)       # row = game y (south first)
cxs, crs = g2c(gx, gy)
say("sampling", N, "x", N)
z = ndimage.map_coordinates(dem, [crs, cxs], order=1, mode="nearest")
zmin = z.min(); zg = (z - zmin) * s + cfg["base_height_m"]
roadw = dirtw = None
if cfg.get("road_mask"):
    rm = np.load(P(cfg["road_mask"])).astype(np.float64)
    roadw = ndimage.map_coordinates(rm, [crs, cxs], order=1, mode="constant", cval=0.0)[:S, :S]
if cfg.get("dirt_mask"):
    dm = np.load(P(cfg["dirt_mask"])).astype(np.float64)
    dirtw = ndimage.map_coordinates(dm, [crs, cxs], order=1, mode="constant", cval=0.0)[:S, :S]
lotw = guidew = None
if cfg.get("lot_mask"):
    lotw = ndimage.map_coordinates(np.load(P(cfg["lot_mask"])).astype(np.float64), [crs, cxs], order=1, mode="constant", cval=0.0)[:S, :S]
if cfg.get("path_mask") or lotw is not None:
    # user (13 Nov): walkways and lots must fit the game's buildings and roads, not just be placed. Game-grid masks of
    # every building footprint (union of logic boxes) and the carriageway; lots grow over gaps of up to 8 m to the road or
    # building beside them; each walkway end that stops short is carried on to the nearest road, lot or building within
    # 15 m; walkway under a building is removed.
    from PIL import Image as _I2, ImageDraw as _D2
    bim_ = _I2.new("L", (S, S), 0); bd_ = _D2.Draw(bim_)
    for b in blds:
        for tp_, ox_, oy_, th_ in expand(b):
            for poly_ in FP.polys(tp_, ox_, oy_, th_): bd_.polygon(poly_, fill=1)
    BLD = np.asarray(bim_, bool)
    CAR = (roadw > 0.5) if roadw is not None else np.zeros((S, S), bool)
    if lotw is not None:
        LOT = lotw > 0.5; G8 = int(cfg.get("lot_gap_m", 6))
        gap = ndimage.binary_closing(LOT | CAR | BLD, iterations=G8) & ~(CAR | BLD) & ndimage.binary_dilation(LOT, iterations=G8) & ~LOT
        say(f"lots: {int(gap.sum())} m2 of gap (up to {G8} m) to roads/buildings closed")
        lotw = np.maximum(lotw, gap.astype(np.float64))
        import geomreg                                                 # clean edges: square corners, road edges kept as the road runs
        lim_ = _I2.new("L", (S, S), 0); ld_ = _D2.Draw(lim_)
        for p_ in geomreg.mask_polys(lotw > 0.5, 60):
            ld_.polygon(list(geomreg.orthogonalize(p_).exterior.coords), fill=1)
        lotw = (np.asarray(lim_, bool) & ~CAR).astype(np.float64)
    if cfg.get("path_mask"):
        pim_ = _I2.new("L", (S, S), 0); pd_ = _D2.Draw(pim_)
        for ln_ in json.load(open(P(cfg["path_mask"]))):              # straight walkway centre lines (shape_terrain), 3 m wide
            pd_.line([c2g(x_, r_) for x_, r_ in ln_], fill=1, width=3)
        PW = np.asarray(pim_, bool)
        tgt = CAR | BLD | ((lotw > 0.5) if lotw is not None else False)
        dist_, (iy_, ix_) = ndimage.distance_transform_edt(~tgt, return_indices=True)
        ends = np.zeros((S, S), bool)
        for ln_ in json.load(open(P(cfg["path_mask"]))):
            for x_, r_ in (ln_[0], ln_[-1]):
                gx_, gy_ = c2g(x_, r_); ix0, iy0 = int(round(gx_)), int(round(gy_))
                if 0 <= ix0 < S and 0 <= iy0 < S and 1.5 < dist_[iy0, ix0] < 15: ends[iy0, ix0] = True
        lab_, ne = ndimage.label(ends); n_link = 0
        from PIL import Image as _I3, ImageDraw as _D3
        lim = _I3.new("L", (S, S), 0); ld = _D3.Draw(lim)
        for i in range(1, ne + 1):
            yy, xx = np.nonzero(lab_ == i); k = np.argmin(dist_[yy, xx]); y_, x_ = yy[k], xx[k]
            ld.line([(x_, y_), (ix_[y_, x_], iy_[y_, x_])], fill=1, width=3); n_link += 1
        PW = (PW | np.asarray(lim, bool)) & ~BLD
        say(f"walkways: {n_link} loose ends carried to the nearest road/lot/building; {int(PW.sum())} m2")
        roadw = np.maximum(roadw, PW.astype(np.float64)) if roadw is not None else PW.astype(np.float64)
if cfg.get("guide_outlines"):                                        # user (13 Nov): show where the real buildings stand
    from PIL import Image as _I, ImageDraw as _D
    gim = _I.new("L", (S, S), 0); gd = _D.Draw(gim)
    for fj in cfg["guide_outlines"]:
        for f_ in json.load(open(P(fj)))["features"]:
            if not f_.get("closed") or not ("building" in f_["tags"]): continue
            pts_ = [c2g(px_, pr_) for px_, pr_ in f_["pts"]]; gd.line(pts_ + [pts_[0]], fill=255, width=max(1, int(round(cfg.get("guide_width_m", 2)))))
    guidew = np.asarray(gim, np.float32) / 255
    if roadw is not None: guidew = guidew * (1 - np.clip(roadw, 0, 1))
hm = 256.0; assert zg.max() < hm - 2, f"terrain too tall: {zg.max():.1f}"
say(f"game heights {zg.min():.1f}..{zg.max():.1f} m (relief {zg.max()-zg.min():.1f})")
H16 = np.round(zg / hm * 65535).astype("<u2")

# --- slope (game metres) -> VIAL and texture weights ---
gyy, gxx = np.gradient(zg); slope = np.degrees(np.arctan(np.hypot(gxx, gyy)))[:S, :S]
pc = cfg["play_crop"]; px0, py1 = c2g(pc[0], pc[1]); px1, py0 = c2g(pc[2], pc[3])
play = [round(px0), round(py0), round(px1), round(py1)]
V = np.zeros((S, S), np.uint8)
for thr, val in cfg["vial"]["rules"]:
    V[(slope >= thr) & (V == 0)] = val
if blds and cfg.get("cut_road_under_hand_buildings", False) and (roadw is not None or dirtw is not None):    # off (user, 13 Nov: cut-outs read as broken roads)
    from PIL import Image as _I, ImageDraw as _D
    mk = _I.new("L", (S, S), 0); dm = _D.Draw(mk)
    for b in blds:
        if "game" not in b: continue
        for tp_, ox_, oy_, th_ in expand(b):
            for poly_ in FP.polys(tp_, ox_, oy_, th_, 1.5): dm.polygon(poly_, fill=1)      # true footprint, not its bounding rectangle
    hole = np.asarray(mk, bool)
    if roadw is not None: roadw = np.where(hole, 0, roadw)
    if dirtw is not None: dirtw = np.where(hole, 0, dirtw)
if lotw is not None: np.save(os.path.join(out, name + ".lotmask.npy"), lotw.astype(np.float32))
if guidew is not None: np.save(os.path.join(out, name + ".guidemask.npy"), guidew.astype(np.float32))
if roadw is not None: np.save(os.path.join(out, name + ".roadmask.npy"), (np.maximum(roadw, dirtw) if dirtw is not None else roadw).astype(np.float32))   # game grid, rows south first (checks)
for w_ in (roadw, dirtw, lotw):
    if w_ is not None: V[(w_ > 0.5) & (V != 0)] = 0                     # graded roads stay passable on steep ground
yy, xx2 = np.mgrid[0:S, 0:S]
V[(xx2 < play[0]) | (xx2 >= play[2]) | (yy < play[1]) | (yy >= play[3])] = cfg["vial"]["outside_play"]
def ss(a, lo, hi): t = np.clip((a - lo) / (hi - lo), 0, 1); return t * t * (3 - 2 * t)
rock = ss(slope, 30, 40); stony = ss(slope, 14, 24) * (1 - rock)
rel = (zg[:S, :S] - zg.min()) / max(zg.max() - zg.min(), 1e-6); low = ss(-rel, -0.25, -0.1) * (1 - rock - stony)
grass = 1 - rock - stony - low
Wl = [grass, low, stony, rock][:len(cfg["layers"])]
Wl[0] = 1 - sum(Wl[1:]) if len(Wl) > 1 else np.ones_like(grass)   # fewer layers: the first takes the rest
extra_layers = []
for w_, lay in ((lotw, cfg.get("lot_layer", "textures/tiles/parking_2")), (roadw, cfg.get("road_layer", "textures/tiles/asphalt_1")), (dirtw, cfg.get("dirt_layer", "textures/tiles/road_gravel_1")), (guidew, cfg.get("guide_layer", "textures/tiles/rubble_6_red"))):
    if w_ is not None:
        Wl = [x_ * (1 - w_) for x_ in Wl] + [w_]; extra_layers.append(lay)   # extra layers: asphalt, dirt road
Wt = np.stack([np.asarray(x_, np.float32) for x_ in Wl], -1); del Wl; gc.collect(); Wt = np.clip(Wt, 0, 1); Wt /= Wt.sum(-1, keepdims=True)
W8 = np.round(Wt * 255).astype(np.uint8); W8[..., 0] += (255 - W8.sum(-1, dtype=np.int32)).astype(np.uint8)
msize = 2 * S
say("texture mask", msize, "x", msize)
layers = cfg["layers"] + extra_layers
assert len(layers) == W8.shape[-1], (len(layers), W8.shape)
ngroups = (len(layers) + 3) // 4
# u32 after the size = groups << 8 | layer count (editor-made 1-layer maps: 257; stock: 2080 = 8 groups, 32 layers)
tm = bytearray(b"TMSK" + struct.pack("<IIB", msize, ngroups << 8 | len(layers), 0))
for gi in range(ngroups):
    g = np.zeros((S, S, 4), np.uint8); part = W8[..., gi*4:gi*4+4]; g[..., :part.shape[-1]] = part
    c0 = zlib.compress(np.repeat(np.repeat(g, 2, 0), 2, 1).tobytes(), 1); tm += struct.pack("<I", len(c0)) + c0
la = bytearray(b"LAYR\x01" + struct.pack("<I", len(layers)))
for p in layers: la += p.encode() + b"\0" + bytes(13)
hg = zlib.compress(H16.tobytes(), 6)
land = b"LAND\x07" + b"HEAD" + struct.pack("<If", S, hm) + b"HGHT" + struct.pack("<I", len(hg)) + hg + bytes(tm) + bytes(la) + b"VIAL" + V.tobytes()
open(os.path.join(out, name + ".land"), "wb").write(land); say("wrote .land", len(land))

# --- limits ---
ci = cfg["camera_inset_m"]; cam = [play[0]+ci, play[1]+ci, play[2]-ci, play[3]-ci]
open(os.path.join(out, name + ".limits"), "wb").write(struct.pack("<16f", 0, *play, 0, *cam, 100, 0, 0, 0, S, S))

# --- sws: $landscape + $bloom from the template, bridge deck ---
# the editor's own minimal spawn (Save Spawn As on a bare landscape, 12 Nov) is one record naming the landscape
recs = [[["script_id", 2, "scripts/species/landscapes.txt#" + name]]]
eid = 70000001
if deck:
    _, brecs = swsio.read(P(cfg["bridge_template_sws"]))
    tpl = next(r for r in brecs if str(swsio.get(r, "script_id")).endswith("#" + br.get("template_type", br["type"])))
    r = [list(x) for x in tpl]
    ch = br.get("chain")
if deck and ch:
    # user (13 Nov): build the whole deck from one modular kit. n identical flat slabs end to end at the stock pitch,
    # centred on the span, plate tops at deck height; n covers the span plus a bearing on ground at each end. No piers.
    mx, mr = deck["mid"]; gxm, gym = c2g(mx, mr); a = deck["axis"]; theta = math.atan2(-a[1], a[0]); yaw = -theta
    zt = (deck["H"] - zmin) * s + cfg["base_height_m"]; th_b = -yaw; ux, uy = math.cos(th_b), math.sin(th_b)
    span_g = np.linalg.norm(np.subtract(br["south_end_crop"], br["north_end_crop"])) * s
    n_ = int(math.ceil((span_g + 2 * ch.get("bearing_m", 8)) / ch["pitch_m"])); epo = ch.get("plate_offset_m", [0, 0])
    for i in range(n_):
        d = (i - (n_ - 1) / 2) * ch["pitch_m"]; px, py = gxm + d * ux, gym + d * uy
        e = [list(x) for x in r]
        swsio.set_(e, "script_id", "scripts/species/buildings.txt#" + (ch["types"][i % len(ch["types"])] if ch.get("types") else ch["type"]))
        swsio.set_(e, "position", [px - (epo[0] * ux - epo[1] * uy), py - (epo[0] * uy + epo[1] * ux), zt - ch["plate_top_m"]])
        swsio.set_(e, "orientation", [math.sin(yaw/2), 0.0, 0.0, math.cos(yaw/2)])
        for k in ("entity_id", "squad_id"): swsio.set_(e, k, eid); eid += 1
        swsio.set_(e, "trailer_link_id", 0); swsio.set_(e, "spawnName", name); recs.append(e)
    say(f"deck: {n_} x {ch['type']} ({n_ * ch['pitch_m']:.0f} m over a {span_g:.0f} m span, {(n_ * ch['pitch_m'] - span_g) / 2:.1f} m on ground each end), top {zt:.2f}, yaw {math.degrees(yaw):.1f}")
elif deck:
    mx, mr = deck["mid"]; gxm, gym = c2g(mx, mr)
    a = deck["axis"]; theta = math.atan2(-a[1], a[0])            # axis angle in game space (y north = -row)
    yaw = -theta                                                  # T = -yaw (📄 bridges study)
    zt = (deck["H"] - zmin) * s + cfg["base_height_m"]
    po = br.get("plate_offset_m", [-13.91, -0.11])                    # walkable plate centre in model space (passmaker01 of bridge_austin_02)
    th_b = -yaw; gxm -= po[0] * math.cos(th_b) - po[1] * math.sin(th_b); gym -= po[0] * math.sin(th_b) + po[1] * math.cos(th_b)
    swsio.set_(r, "position", [gxm, gym, zt - br["origin_below_deck_top_m"]])
    swsio.set_(r, "orientation", [math.sin(yaw/2), 0.0, 0.0, math.cos(yaw/2)])
    for k in ("entity_id", "squad_id"): swsio.set_(r, k, eid); eid += 1
    swsio.set_(r, "trailer_link_id", 0); swsio.set_(r, "spawnName", name)
    recs.append(r)
    say(f"deck {br['type']} at game ({gxm:.1f},{gym:.1f}), top {zt:.2f}, yaw {math.degrees(yaw):.1f}")
    # user (13 Nov): lengthen the deck with flat modular slabs, nothing underneath. Each extension piece is a flat deck
    # slab (passmaker plate, no piers) laid end to end on the deck axis past each end of the main plate, plate top flush.
    ext = br.get("extend")
    if ext:
        cx0, cy0 = gxm + po[0] * math.cos(th_b) - po[1] * math.sin(th_b), gym + po[0] * math.sin(th_b) + po[1] * math.cos(th_b)  # main plate centre
        ux, uy = math.cos(th_b), math.sin(th_b)                       # model +x in game space
        half = br["plate_len_m"] / 2; L1 = ext["plate_len_m"]; ov = ext.get("overlap_m", 0.5); epo = ext.get("plate_offset_m", [0, 0])
        pe = ext.get("per_end", 1); pe = pe if isinstance(pe, list) else [pe, pe]   # [-x end, +x end] (-x = north here)
        for sgn, cnt in ((-1, pe[0]), (1, pe[1])):
            for i in range(cnt):
                d = sgn * (half - ov + L1 / 2 + i * (L1 - ov))           # slab plate centre along the axis from the main plate centre
                px, py = cx0 + d * ux, cy0 + d * uy
                ox = px - (epo[0] * ux - epo[1] * uy); oy = py - (epo[0] * uy + epo[1] * ux)
                e = [list(x) for x in r]
                swsio.set_(e, "script_id", "scripts/species/buildings.txt#" + ext["type"])
                swsio.set_(e, "position", [ox, oy, zt - ext["plate_top_m"]])
                for k in ("entity_id", "squad_id"): swsio.set_(e, k, eid); eid += 1
                recs.append(e)
                say(f"deck extension {ext['type']} at game ({ox:.1f},{oy:.1f}) ({'-' if sgn < 0 else '+'}x end, piece {i+1})")
# --- building records ---
if blds:
    import csv
    fp = {r_["type"]: r_["footprint_xy_m"] for r_ in csv.DictReader(open(P("tools/data/catalogue/assets_buildings.csv")))}
    COMP = json.load(open(P(cfg["kits"])))["composites"] if cfg.get("kits") else {}
    def put(tp, gx_, gy_, theta_, centre=True):
        """gx_, gy_ = where the building's footprint centre should be (centre=True) or its model origin (False)."""
        global eid
        if centre:
            o_ = OFFS.get(tp, [0, 0]); gx_ -= o_[0] * math.cos(theta_) - o_[1] * math.sin(theta_); gy_ -= o_[0] * math.sin(theta_) + o_[1] * math.cos(theta_)
        if not (0 <= gx_ < S and 0 <= gy_ < S): return
        zx, zy = FP.centre(tp, gx_, gy_, theta_)
        yawb = -theta_; zb = float(ndimage.map_coordinates(zg, [[zy], [zx]], order=1)[0])   # ground at the footprint centre (the pad)
        recs.append([["script_id", 2, "scripts/species/buildings.txt#" + tp], ["position", 5, [gx_, gy_, zb]],
                     ["entity_id", 0, eid], ["orientation", 7, [math.sin(yawb/2), 0.0, 0.0, math.cos(yawb/2)]],
                     ["spawnName", 2, name], ["team", 2, "player"], ["is_static", 2, "T"], ["squad_id", 0, eid + 500000],
                     ["tractor_link_id", 0, 0], ["trailer_link_id", 0, 0]]); eid += 1
    for b in blds:
        for tp_, ox_, oy_, th_ in expand(b): put(tp_, ox_, oy_, th_, centre=False)
        continue
        gxb, gyb = c2g(b["x"], b["r"])
        if b["type"] in COMP:                       # a stock composite: expand into its pieces, keeping their layout
            c_ = COMP[b["type"]]; fx, fy = c_["size_m"]
            theta = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2)
            ct, st_ = math.cos(theta), math.sin(theta)
            for m in c_["members"]:
                put(m["type"], gxb + m["u"] * ct - m["v"] * st_, gyb + m["u"] * st_ + m["v"] * ct, theta + math.radians(m["yaw_deg"]), centre=False)   # composite offsets are origins
            continue
        fx, fy = [float(v) for v in fp[b["type"]].split("x")]
        theta = -math.radians(b["angle_deg"]) - (0 if fx >= fy else math.pi / 2)   # local long axis -> game angle
        put(b["type"], gxb, gyb, theta)
    say(f"{len(recs)} records in .sws")
if cfg.get("write_sws", True): swsio.write(os.path.join(out, name + ".sws"), recs)
if cfg.get("write_sws", True): open(os.path.join(out, name + ".units.swp"), "wb").write(struct.pack("<II", 2, 0))
if cfg.get("write_sws", True): open(os.path.join(out, name + ".zones.swp"), "wb").write(struct.pack("<II", 2, 0))
if cfg.get("write_sws", True):
    open(os.path.join(out, name + ".sounds.swp"), "wb").write(struct.pack("<II", 2, 0))
    open(os.path.join(out, name + ".swt"), "wb").write(b"<Root />\n")          # the editor's empty trigger script
EMPTY_GRASS = bytes.fromhex("4752535307484541440400000000008040" "0000a0400000803f44415441" "64656661756c74" "000000000000000000")
open(os.path.join(out, name + ".grass"), "wb").write(EMPTY_GRASS)   # = the editor's empty .grass (45 bytes)
for ext in ("lighting", "clusters", "physx"):
    src = cfg.get("sidecar_" + ext, P(cfg["stock_lighting"]) + "." + ext)
    if src and os.path.exists(src): shutil.copyfile(src, os.path.join(out, name + "." + ext))
json.dump(dict(play=play, camera=cam, zmin_real=float(zmin), deck=None if not deck else dict(top=zt)), open(os.path.join(out, name + ".build.json"), "w"), indent=1)
say("play", play, "camera", cam, "done ->", out)
