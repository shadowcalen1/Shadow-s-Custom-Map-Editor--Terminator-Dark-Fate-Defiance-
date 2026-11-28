"""minimap.py - the three minimaps of a map (640x640 uncompressed .dds with the stock header; <name>.dds teal in-match, _b with
markers, _f light), drawn from the terrain, roads, lots, trees and buildings of the play area; or the user's own picture.
Shared by gameplay.py (Domination) and uprising.py (Uprising sectors)."""
import os, numpy as np
from scipy import ndimage as ndi
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
import scene
def make(build, base, name, sc, H, lim, hdr_path, markers, custom=None, say=print):
    """markers: [((x, y), (r, g, b, a))] diamonds on the _b variant"""
    N = H.shape[0]; PX0, PY0, PX1, PY1 = lim[1:5]
    W = 640; SS = 2; side = max(PX1 - PX0, PY1 - PY0); X0 = (PX0 + PX1) / 2 - side / 2; Y1 = (PY0 + PY1) / 2 + side / 2; R = W * SS
    k = side / R
    jj, ii = np.meshgrid(np.arange(R), np.arange(R)); gxw = X0 + (jj + .5) * k; gyw = Y1 - (ii + .5) * k
    def samp(A, order=1): return ndi.map_coordinates(A, [np.clip(gyw, 0, N - 1), np.clip(gxw, 0, N - 1)], order=order, mode="nearest")
    Hs = ndi.gaussian_filter(H, 1.5); dy_, dx_ = np.gradient(Hs); sh = np.clip(0.62 + 1.4 * (-dx_ - dy_) / np.sqrt(2), 0.15, 1.0)
    L = samp(sh) * 0.55 + 0.25
    for f, v in (("roadmask", -0.16), ("lotmask", -0.10)):
        p = os.path.join(build, f"{base}.{f}.npy")
        if not os.path.exists(p): p = os.path.join(os.path.dirname(build), "build_v47", f"{base}.{f}.npy")
        if os.path.exists(p): L = L + v * samp(np.load(p, mmap_mode="r").astype(np.float32))
    img = Image.fromarray((np.clip(L, 0, 1) * 255).astype(np.uint8), "L"); d2 = ImageDraw.Draw(img)
    P = lambda x, y: ((x - X0) / k, (Y1 - y) / k)
    for b in sc["buildings"]:
        if str(b.get("src", "")) == "decor:tree":
            cx, cy = P(b["x"], b["y"]); r = 2.6 / k; d2.ellipse([cx - r, cy - r, cx + r, cy + r], fill=55)
    base = np.asarray(img, np.float32) / 255
    lay = Image.new("RGBA", (R, R), (0, 0, 0, 0)); d3 = ImageDraw.Draw(lay)
    for b in sc["buildings"]:
        if str(b.get("src", "")).startswith("decor:"): continue
        try:
            for q in scene.building_polys(b):
                q = q if isinstance(q, Polygon) else Polygon(q)
                if q.is_valid and q.area > 6: d3.polygon([P(*c) for c in q.exterior.coords], fill=(255, 255, 255, 235), outline=(255, 255, 255, 255))   # white mask; tinted per variant
        except Exception: pass
    outside = (gxw < PX0) | (gxw > PX1) | (gyw < PY0) | (gyw > PY1)
    grid = np.zeros((R, R), bool)
    for t in np.linspace(0, R, 5)[1:-1]: grid[:, int(t) - 1:int(t) + 1] = True; grid[int(t) - 1:int(t) + 1, :] = True
    # stock levels (13 Nov, 7 stock maps, centre of the play area): .dds ground median L ~57 teal, buildings ~(140,165,170);
    # _b ~94 near-neutral, buildings ~(190,198,203); _f ~120 near-neutral, buildings ~(200,205,210)
    inplay = ~outside
    def make(tint, med, bcol):
        a = base[..., None] * np.array(tint)[None, None]
        a = a * (med / 255) / max(np.median(a[inplay].mean(-1)), 1e-6)
        a = np.where(grid[..., None], a * 0.85 + 0.06, a); a = np.where(outside[..., None], a * 0.45, a)
        im_ = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")
        bl = np.asarray(lay, np.float32); col = np.zeros_like(bl); col[..., :3] = bcol; col[..., 3] = bl[..., 3]
        im_.alpha_composite(Image.fromarray(col.astype(np.uint8), "RGBA"))
        return im_
    teal = make((0.80, 1.00, 1.00), 57, (140, 166, 172)); sepia = make((1.02, 1.0, 0.95), 120, (200, 206, 211)); bdark = make((1.02, 1.0, 0.95), 94, (190, 198, 203))
    if custom and os.path.exists(custom):                                 # the user's picture: used as it is for all three (north up, the play area)
        cu = Image.open(custom).convert("RGB").resize((R, R), Image.LANCZOS).convert("RGBA"); teal = cu.copy(); sepia = cu.copy(); bdark = cu.copy(); say("minimap: the user's picture")
    bmap = bdark.copy(); d4 = ImageDraw.Draw(bmap); s = 22 * SS
    def diamond(x, y, fill):
        cx, cy = P(x, y); d4.polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], fill=fill, outline=(255, 255, 255, 255), width=2 * SS)
    for xy, col in markers: diamond(*xy, col)
    hdr = open(hdr_path, "rb").read()[:128]
    os.makedirs(os.path.join(build, "minimaps"), exist_ok=True)
    for suf, im_ in (("", teal), ("_b", bmap), ("_f", sepia)):
        im_ = im_.resize((W, W), Image.LANCZOS); im_.save(os.path.join(build, "minimaps", name + suf + ".png"))
        open(os.path.join(build, "minimaps", name + suf + ".dds"), "wb").write(hdr + np.asarray(im_, np.uint8).tobytes())
    say("minimaps written")
