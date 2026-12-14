"""minimap.py - the three minimaps of a map (640x640 uncompressed .dds with the stock header; <name>.dds teal in-match, _b the
thumbnail with markers, _f light), drawn from the play area; or the user's own picture. Shared by gameplay.py (Domination),
uprising.py (Uprising sectors), custom.py, and Game › Minimap › Draw now (project_ops.minimap_draw).

Closer to the stock look (user, 13 Dec; compared with skirmish_10 and the in-game minimap):
- the ground is the map's own texture paint: each .land TMSK layer coloured by tools/data/tile_looks (a 16 x 16 picture of every
  game ground texture, make_tile_looks.py), tiled across the ground; natural layers blend into each other, paved layers (roads,
  sidewalks, parking, tiles) are cut hard. Mostly desaturated, as stock;
- gentle relief; each grid square in 4 x 4 cells, slightly shifted in brightness (stock);
- ground closed to infantry over 12 m wide (VIAL bit 2: water, ridges) a little darker, on its own layer;
- two layers (user, 13 Dec 18:02): the map, cut off at the play area's edge (no fade) and casting a drop shadow, over the stock
  design below it (the dark background with its dot matrix); the grid and stars run over both, stronger outside (edge=False:
  the ground continues instead; never on the thumbnail). Written as uncompressed RGBA DDS with a correct DX10 header (dds_header);
- only buildings with passblockers (no props, nothing under 45 m2): a 2 px light line just inside the edge (1.45 x the fill), the fill
  in the stock colour, a dark halo ~0.45 of the ground 1-2 px out and gone by ~5 px (profiles measured on stock 5th_mission); trees as soft dark dots;
- a light 4 x 4 grid with small stars where the lines cross (the thumbnail, _b: fainter lines, no stars);
- each version's ground matched to stock 5th_mission (Nueva Tortuga) and skirmish_11 by channel medians."""
import os, re, json, zlib, struct, numpy as np
from scipy import ndimage as ndi
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from shapely.geometry import Polygon
from shapely.ops import unary_union
import scene
import footprints as FP

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, "..", "data")
PROPS = re.compile(r"(slide|swing|carousel|fountain|klen|veg_|cliff|forklift|plank|fence|wall|gate|car_|_car|truck|bus_|van_|container|barrier|barricade|crate|box|barrel|pallet|pole|lamp|light|sign|bench|kiosk|tent|debris|trash|garbage|rock|stone|tree|bush|plant|hedge|wreck|tank_trap|hesco|sandbag|pipe|tire|tyre|concrete_block|road_|bridge)", re.I)   # not drawn: stock minimaps show only buildings
MIN_BLD_M2 = 45.0
HARD = re.compile(r"(asphalt|road|parking|side|concrete|pavement|tile|plate|brick|curb|kerb|helipad|runway|bitum|cobble|stone_floor|sett)", re.I)
REP_M = 16.0                                                                # metres per repeat of a 16 x 16 look (about 1 m per texel)
SAT = 0.35                                                                   # stock minimaps keep little of the ground's colour
_LOOKS = {}
_LAST = {}
def looks():
    if not _LOOKS:
        j = json.load(open(os.path.join(DATA, "tile_looks.json"))); A = np.asarray(Image.open(os.path.join(DATA, "tile_looks.png")).convert("RGB"), np.float32) / 255
        _LOOKS.update({n.lower(): A[16 * i:16 * i + 16] for n, i in j["rows"].items()})
    return _LOOKS

def land_paint(land, gxw, gyw):
    """-> (colour (R, R, 3) 0..1 or None, hard share (R, R) 0..1, blocked (R, R) bool) sampled at the grid points"""
    d = open(land, "rb").read(); size = struct.unpack_from("<I", d, d.find(b"HEAD") + 4)[0]; R = gxw.shape[0]
    blocked = np.zeros(gxw.shape, bool); v = d.rfind(b"VIAL")
    if v > 0 and len(d) - v - 4 >= size * size:
        V = np.frombuffer(d, np.uint8, size * size, v + 4).reshape(size, size)
        blocked = ndi.map_coordinates((V & 2).astype(np.float32), [np.clip(gyw, 0, size - 1), np.clip(gxw, 0, size - 1)], order=1) > 0.5
    l = d.find(b"LAYR"); t = d.find(b"TMSK")
    if l < 0 or t < 0: return None, None, blocked
    n = struct.unpack_from("<I", d, l + 5)[0]; q = l + 9; names = []
    for _ in range(n): e = d.index(b"\0", q); names.append(d[q:e].decode("latin-1").lower()); q = e + 1 + 13
    ms, gl = struct.unpack_from("<II", d, t + 4); ng = gl >> 8; p = t + 13; cell = size / ms
    my, mx = np.clip(gyw / cell, 0, ms - 1), np.clip(gxw / cell, 0, ms - 1)
    LK = looks(); rng = np.random.RandomState(7)
    soft = np.zeros(gxw.shape + (3,), np.float32); ws = np.zeros(gxw.shape, np.float32)
    hard = np.zeros(gxw.shape + (3,), np.float32); wh = np.zeros(gxw.shape, np.float32)
    for g in range(ng):
        cl = struct.unpack_from("<I", d, p)[0]; a = None
        for j in range(4):
            i = g * 4 + j
            if i >= len(names): continue
            if a is None: a = np.frombuffer(zlib.decompress(d[p + 4:p + 4 + cl]), np.uint8).reshape(ms, ms, 4)
            w = ndi.map_coordinates(a[:, :, j].astype(np.float32), [my, mx], order=1) / 255
            if w.max() < 0.01: continue
            lk = LK.get(names[i]); ox, oy = rng.rand(2) * 16
            if lk is None: col = np.full(gxw.shape + (3,), 0.47, np.float32)
            else:
                u = (gxw / REP_M * 16 + ox) % 16; vv = (gyw / REP_M * 16 + oy) % 16
                col = np.stack([ndi.map_coordinates(lk[..., c], [vv, u], order=1, mode="grid-wrap") for c in range(3)], -1)
            if HARD.search(names[i].split("/")[-1]): hard += w[..., None] * col; wh += w
            else: soft += w[..., None] * col; ws += w
        p += 4 + cl
    soft = soft / np.maximum(ws, 1e-4)[..., None]; hard = hard / np.maximum(wh, 1e-4)[..., None]
    soft = np.stack([ndi.gaussian_filter(soft[..., c], 0.5) for c in range(3)], -1)            # natural layers: blended by their paint weights (kept crisp: stock shows the grain)
    share = np.clip((wh - 0.42) / 0.16, 0, 1)                                                      # paved layers: a hard edge (antialiased)
    hard = np.clip(hard * 1.18, 0, 1)                                                          # paved ground reads lighter, as stock roads
    out = np.where((ws + wh)[..., None] > 0.05, soft * (1 - share[..., None]) + hard * share[..., None], 0.47)
    return out.astype(np.float32), share, blocked

_SHAPES = {}
def silhouette(b):
    """the building's outline seen from above (model_shapes.json 'profile', placement space: origin + R(yaw) (X, Y); checked 13 Dec:
    median overlap 0.90 with the footprints on 5th_mission), as game-metre polygons; [] if the type has none (user, 13 Dec 18:38)"""
    if not _SHAPES:
        f = os.path.join(DATA, "catalogue", "model_shapes.json"); _SHAPES.update(json.load(open(f)) if os.path.exists(f) else {"": {}})
    sh = _SHAPES.get(str(b.get("type", "")))
    if not sh or not sh.get("profile"): return []
    import math
    t = math.radians(b.get("yaw_deg", 0)); c, s_ = math.cos(t), math.sin(t)
    return [Polygon([(b["x"] + c * X - s_ * Y, b["y"] + s_ * X + c * Y) for X, Y in ring]) for ring in sh["profile"] if len(ring) >= 3]

SEAT = {1: (60, 190, 200, 255), 4: (70, 170, 80, 255), 2: (200, 45, 40, 255), 3: (225, 135, 40, 255)}
def spawn_colour(slot, two_v_two, side1=(1, 4)):
    """the lobby picture's spawn diamonds (stock, seen in the skirmish lobby 13 Dec): 1v1 maps one colour a side (cyan, red); 2v2
    maps one a seat: side 1 cyan and green, side 2 red and orange (Mount Taylor, Space Center 2vs2). Which seat of a side is which
    colour is a guess (slots 1/2 the first of each side)."""
    if two_v_two: return SEAT.get(int(slot), (228, 228, 228, 255))
    return SEAT[1] if int(slot) in side1 else SEAT[2]

def dds_header(w, h):
    """a DX10 DDS header for uncompressed R8G8B8A8 (DXGI 28), 148 bytes. Until 13 Dec the minimaps took the first 128 bytes of a stock
    minimap's header: that is a DX10 header whose 20-byte extension (BC7, DXGI 98) was cut off, so the reader took the first pixels
    as the extension. The stock files are BC7; this writes the format the pixels really are, with alpha (the transparent outside)."""
    pf = struct.pack("<II4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
    head = struct.pack("<4sIIIIIII", b"DDS ", 124, 0x100F, h, w, w * 4, 0, 1) + b"\0" * 44 + pf + struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    return head + struct.pack("<5I", 28, 3, 0, 1, 0)

def make(build, base, name, sc, H, lim, hdr_path, markers, custom=None, say=print, out=None, edge=True, workshop=None):
    """markers: [((x, y), (r, g, b, a))] diamonds on the _b variant; out: the folder for the pictures (default <build>/minimaps;
    Game › Minimap › Draw now writes a preview elsewhere so the export's own files stay as they are); edge: darken outside the play area"""
    N = H.shape[0]; PX0, PY0, PX1, PY1 = lim[1:5]
    W = 640; SS = 2; side = max(PX1 - PX0, PY1 - PY0); X0 = (PX0 + PX1) / 2 - side / 2; Y1 = (PY0 + PY1) / 2 + side / 2; R = W * SS
    k = side / R
    jj, ii = np.meshgrid(np.arange(R), np.arange(R)); gxw = X0 + (jj + .5) * k; gyw = Y1 - (ii + .5) * k
    def samp(A, order=1): return ndi.map_coordinates(A, [np.clip(gyw, 0, N - 1), np.clip(gxw, 0, N - 1)], order=order, mode="nearest")
    # relief: hillshade from the north-west (checked against skirmish_10: stock keeps it gentle)
    Hs = ndi.gaussian_filter(H, 1.5); dy_, dx_ = np.gradient(Hs); sh = np.clip(0.93 + 0.38 * (-dx_ - dy_) / np.sqrt(2), 0.76, 1.07)   # stock relief is gentle (user, 13 Dec 16:55: weaker)
    S_ = samp(sh)
    land = os.path.join(build, base + ".land"); col, share, blocked = land_paint(land, gxw, gyw) if os.path.exists(land) else (None, None, np.zeros((R, R), bool))
    if col is None: col = np.full((R, R, 3), 0.47, np.float32); share = np.zeros((R, R), np.float32)
    if share.max() < 0.02:                                                # one-layer ground: the export's road and lot masks, cut hard
        for f, c_ in (("roadmask", (0.45, 0.42, 0.40)), ("lotmask", (0.52, 0.50, 0.47))):
            p = os.path.join(build, f"{base}.{f}.npy")
            if os.path.exists(p):
                m = np.clip((samp(np.load(p, mmap_mode="r").astype(np.float32)) - 0.42) / 0.16, 0, 1)[..., None]; col = col * (1 - m) + np.array(c_, np.float32) * m
    COLN = col.copy()                                                     # the ground's own colours, for a Workshop picture without the tint
    g = col.mean(-1, keepdims=True); col = g + (col - g) * SAT              # mostly grey, as stock
    m_ = float(np.median(g)); col = np.clip(m_ + (col - m_) * 1.8, 0, 1)    # a little more contrast between layers: stock tracks read clearly
    col = col * S_[..., None]; COLN = COLN * S_[..., None]
    cell = 1 + np.random.RandomState(11).normal(0, 0.035, (16, 16)).astype(np.float32)   # stock: each grid square in 4 x 4 cells, slightly shifted
    CELL = np.kron(cell, np.ones((R // 16, R // 16), np.float32))[..., None]   # applied per picture (grid shading)
    blocked = blocked & (gxw >= PX0) & (gxw <= PX1) & (gyw >= PY0) & (gyw <= PY1)   # inside the play area only: outside is the edge's (VIAL 30 there)
    rr = max(1, int(round(6.0 / k)))                                     # only wide closed ground (water, ridges): walls and fences stay drawn, as stock (5th_mission)
    blocked = ndi.binary_opening(blocked, structure=np.ones((2 * rr + 1, 2 * rr + 1), bool)) if blocked.any() else blocked
    BSH = (np.clip(1 - ndi.distance_transform_edt(blocked) / (3.5 * SS), 0, 1) ** 1.5 * blocked)[..., None] if blocked.any() else np.zeros((R, R, 1), np.float32)   # the playable ground's small drop shadow on the closed ground next to it (user, 13 Dec 18:49)
    BGI = ndi.gaussian_filter(blocked.astype(np.float32), 1.0)[..., None]   # wide closed ground: its own layer, a little darker (user, 13 Dec 17:51)
    # trees: soft dark dots
    tr = Image.new("L", (R, R), 0); dt = ImageDraw.Draw(tr); P = lambda x, y: ((x - X0) / k, (Y1 - y) / k)
    for b in (sc or {}).get("buildings", []):
        if str(b.get("src", "")) == "decor:tree":
            cx, cy = P(b["x"], b["y"]); r = 2.8 / k; dt.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    tr = np.asarray(tr.filter(ImageFilter.GaussianBlur(0.8 * SS)), np.float32)[..., None] / 255; col = col * (1 - 0.28 * tr)   # softer (stock shows no trees)
    # buildings: a light outline round a paler fill
    fill = Image.new("L", (R, R), 0); line = Image.new("L", (R, R), 0); df, dl = ImageDraw.Draw(fill), ImageDraw.Draw(line)
    for b in (sc or {}).get("buildings", []):
        if str(b.get("src", "")).startswith("decor:") or PROPS.search(str(b.get("type", ""))): continue
        if str(b.get("type", "")).lower() not in FP._BOX: continue        # only types with passblockers (real buildings); others would be a 10 m stand-in square
        try:
            qs = silhouette(b) or [q if isinstance(q, Polygon) else Polygon(q) for q in scene.building_polys(b)]   # the model seen from above, else the footprint
            u = unary_union([q.buffer(0) for q in qs if q.is_valid or q.buffer(0).is_valid])   # one outline per building (user, 13 Dec 16:55)
            for q in getattr(u, "geoms", [u]):
                if q.is_empty or q.area < MIN_BLD_M2: continue      # small props and sheds: not drawn, as stock
                pts = [P(*c) for c in q.exterior.coords]; df.polygon(pts, fill=255)
                for ring in [q.exterior] + list(q.interiors): dl.line([P(*c) for c in ring.coords], fill=255, width=int(4.0 * SS), joint="curve")   # clipped to the inside below: a 2 px inner line, as measured on 5th_mission
        except Exception: pass
    BF = np.asarray(fill, np.float32)[..., None] / 255; BL = np.asarray(line, np.float32)[..., None] / 255 * BF   # the outline inside the building's edge
    _LAST.update(BF=BF, BL=BL)                                             # for calibration against stock pictures
    SH = np.asarray(fill.filter(ImageFilter.MaxFilter(2 * int(2.0 * SS) + 1)).filter(ImageFilter.GaussianBlur(0.8 * SS)), np.float32)[..., None] / 255   # a dark halo round each building, as Nueva Tortuga
    SH = np.clip(SH - BF, 0, 1)
    outside = (gxw < PX0) | (gxw > PX1) | (gyw < PY0) | (gyw > PY1)
    dist = np.maximum.reduce([PX0 - gxw, gxw - PX1, PY0 - gyw, gyw - PY1])     # metres outside the play area (< 0 inside)
    sdist = dist                                                           # the drop shadow: the same all round (user, 13 Dec 18:10)
    shadow = (np.clip(1 - np.maximum(sdist, 0) / (12 * SS * k), 0, 1) ** 2 * 0.65)   # the play area's drop shadow on the layer below
    inplay = ~outside
    # grid: 4 x 4, thin light lines; stars where they cross (in-match and light versions)
    gl_ = np.zeros((R, R), np.float32); ts = [int(t) for t in np.linspace(0, R, 5)[1:-1]]
    for t in ts: gl_[:, t - SS // 2:t + SS // 2] = 1; gl_[t - SS // 2:t + SS // 2, :] = 1
    dots = np.zeros((R, R), np.float32)                                    # stock's dot matrix (5th_mission, measured 13 Dec): crisp 2 x 2 px dots every ~10 px
    for oy in range(2 * SS):
        for ox in range(2 * SS): dots[4 * SS + oy::10 * SS, 4 * SS + ox::10 * SS] = 1
    st = np.zeros((R, R), np.float32)
    for x in ts:
        for y in ts:
            yy, xx = np.ogrid[-14 * SS:14 * SS + 1, -14 * SS:14 * SS + 1]; ax = np.abs(xx) + 1e-3; ay = np.abs(yy) + 1e-3
            s_ = np.clip(np.maximum(np.exp(-ay / (0.8 * SS)) * np.exp(-ax / (5 * SS)), np.exp(-ax / (0.8 * SS)) * np.exp(-ay / (5 * SS))) + np.exp(-(xx ** 2 + yy ** 2) / (2 * (1.6 * SS) ** 2)), 0, 1)
            st[y - 14 * SS:y + 14 * SS + 1, x - 14 * SS:x + 14 * SS + 1] = np.maximum(st[y - 14 * SS:y + 14 * SS + 1, x - 14 * SS:x + 14 * SS + 1], s_)
    def variant(target, bcol, fcol, bg, thumb=False, chroma=1.0, ed=None, tint=True, grid=True, cells=True):
        ed = (edge and not thumb) if ed is None else ed
        bg = np.array(bg, np.float32) / 255; sel = inplay & ~blocked
        g0 = col.mean(-1, keepdims=True); c0 = g0 + (col - g0) * chroma               # the in-match version is near one colour (stock: teal everywhere)
        a = c0 * np.array([target[c] / 255 / max(float(np.median(c0[..., c][sel])), 1e-6) for c in range(3)], np.float32)   # each channel to the stock ground median
        if not tint: a = COLN * (float(np.mean(target)) / 255 / max(float(np.median(COLN[sel].mean(-1))), 1e-6))   # the ground's own colours, at the same brightness
        if cells: a = a * CELL
        a = a * (1 - 0.40 * BGI) * (1 - 0.35 * BSH)                                                       # wide closed ground: a little darker
        a = a * (1 - 0.70 * SH)                                                        # the dark halo: stock 5th_mission ~0.45 of the ground 1-2 px out, back to it by ~5 px
        bc = np.array(bcol, np.float32) / 255
        fc = np.array(fcol, np.float32) / 255
        a = a * (1 - BF * 0.88) + (a * 0.15 + fc * 0.85) * BF * 0.88                   # the fill: the stock buildings' own colour (sampled 13 Dec, 5th_mission and skirmish_11)
        a = a * (1 - BL) + np.minimum(fc * 1.45, 1) * BL                              # the outline: ~1.4x the fill, as measured (stock 142 on a 102 fill)
        if ed:                                                                       # two layers (user, 13 Dec 18:02): the map, transparent outside the play area,
            back = bg * (1 + (CELL - 1) * (1.4 if cells else 0)) * (1 - 0.22 * dots[..., None]) * (1 - shadow[..., None])   # the cells show on the under layer too (stock, bottom-left of 5th_mission)        # over the stock design below it (dark, dotted), on which the map casts a drop shadow
            a = np.where(outside[..., None], back, a)
        if not grid: pass
        elif thumb: a = a * (1 - gl_[..., None] * 0.10) + gl_[..., None] * 0.10 * 0.9
        else:                                                                        # the grid and stars over both layers, stronger outside (user, 13 Dec 17:52, 17:59)
            o = (outside & ed)[..., None]; g_ = np.where(o, 0.17, 0.30); s_ = np.where(o, 0.8, 0.70)   # outside: stock's line is ~+25 on the background
            a = a * (1 - gl_[..., None] * g_) + gl_[..., None] * g_; a = a + st[..., None] * s_ * (1 - a)
        return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")
    # ground medians and backgrounds measured on stock 5th_mission (Nueva Tortuga, the user's reference, 13 Dec) and skirmish_11 (_b)
    teal = variant((69, 80, 78), (165, 196, 202), (84, 106, 108), (25, 38, 38), chroma=0.15)
    sepia = variant((142, 142, 134), (222, 228, 230), (145, 159, 160), (79, 77, 73))
    lob = (99, 95, 90), (206, 212, 214), (115, 127, 129), (38, 37, 36)                 # the lobby preview (_b): stock keeps the ground's colours
    bdark = variant(*lob, ed=True)                                                   # always on the dotted design outside the play area, as stock (user, 13 Dec 19:40)
    if custom and os.path.exists(custom):                                 # the user's picture: used as it is for all of them (north up, the play area)
        cu = Image.open(custom).convert("RGB").resize((R, R), Image.LANCZOS).convert("RGBA"); teal = cu.copy(); sepia = cu.copy(); bdark = cu.copy(); say("minimap: the user's picture")
    s = 22 * SS
    def marked(im):
        im = im.copy(); d4 = ImageDraw.Draw(im)
        for (x, y), c_ in markers:
            cx, cy = P(x, y); d4.polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], fill=c_, outline=(255, 255, 255, 255), width=2 * SS)
        return im
    if workshop is not None:                                              # Game › Workshop picture (user, 13 Dec 19:42): only that picture, with the layers chosen
        wk = dict(ed=bool(workshop.get("cull")), grid=bool(workshop.get("grid", True)), cells=bool(workshop.get("cells", True)))
        if workshop.get("tint", True): w_ = variant((69, 80, 78), (165, 196, 202), (84, 106, 108), (25, 38, 38), chroma=0.15, **wk)   # the tint: the in-match minimap's blue (user, 13 Dec 19:49)
        else: w_ = variant(*lob, tint=False, **wk)                                       # no tint: the ground's own colours, the lobby's building colours
        if workshop.get("poi", True): w_ = marked(w_)
        if workshop.get("name") and str(workshop.get("title") or "").strip():   # the map's name across the top (user, 13 Dec 19:44), spaced capitals as the lobby's
            w_ = w_.convert("RGBA"); txt = "    ".join(" ".join(w) for w in str(workshop["title"]).upper().split())
            f_ = None
            for fn in ("bahnschrift.ttf", "consola.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
                for d_ in (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu", ""):
                    try: f_ = ImageFont.truetype(os.path.join(d_, fn), 40 * SS); break
                    except Exception: pass
                if f_: break
            f_ = f_ or ImageFont.load_default(40 * SS)
            bb = ImageDraw.Draw(w_).textbbox((0, 0), txt, font=f_); tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if tw > R * 0.92: f_ = f_.font_variant(size=int(40 * SS * R * 0.92 / tw)); bb = ImageDraw.Draw(w_).textbbox((0, 0), txt, font=f_); tw, th = bb[2] - bb[0], bb[3] - bb[1]
            band = Image.new("RGBA", (R, R), (0, 0, 0, 0)); db = ImageDraw.Draw(band); hb = th + 36 * SS
            for i in range(hb): db.line([(0, i), (R, i)], fill=(12, 16, 18, int(200 * (1 - i / hb) ** 0.6)))
            w_.alpha_composite(band); dt_ = ImageDraw.Draw(w_); x_, y_ = (R - tw) // 2 - bb[0], 14 * SS - bb[1]
            dt_.text((x_ + SS, y_ + 2 * SS), txt, font=f_, fill=(0, 0, 0, 160)); dt_.text((x_, y_), txt, font=f_, fill=(214, 220, 222, 255))
        w_.convert("RGB").resize((1024, 1024), Image.LANCZOS).save(workshop["path"], quality=90); say("Workshop picture written"); return
    bmap = marked(bdark)
    hdr = dds_header(W, W)                                                 # hdr_path no longer used (see dds_header)
    out = out or os.path.join(build, "minimaps"); os.makedirs(out, exist_ok=True)
    for suf, im_ in (("", teal), ("_b", bmap), ("_f", sepia)):
        im_ = im_.resize((W, W), Image.BOX); im_.save(os.path.join(out, name + suf + ".png"))   # box: no ringing (dark rims) round thin lines
        open(os.path.join(out, name + suf + ".dds"), "wb").write(hdr + np.asarray(im_, np.uint8).tobytes())
    say("minimaps written")
