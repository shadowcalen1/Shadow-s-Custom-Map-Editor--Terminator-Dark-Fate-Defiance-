"""place.py - New map › A real place (📄5.2f): find a place, then download its ground heights, OpenStreetMap data and aerial
photos for the map's square. Used by project_ops.new_from_place; needs only numpy and Pillow (tifffile if present).

The frame: a square of C real metres (C = terrain size / scale) centred on the place, in Web Mercator scaled so a pixel is one ground
metre east-west (conformal; north-south it is within 0.7 %, and the scale drifts under 0.1 % across 5 km). Heights, OSM and photos
all use this one frame, so they line up with each other exactly. Crop coordinates as everywhere in the
tools (📄5.2c): x = metres east of the west edge, r = metres south of the north edge.
Sources (each tried in order, the first that has data wins):
  heights  USGS 3DEP (US, 1 m lidar where flown; the service mixes in 1/3 arc-second elsewhere in the US)
           -> AWS Terrain Tiles (global, ~10-30 m, Terrarium PNG)
  OSM      Overpass API (overpass-api.de, then a mirror)
  photos   USGS NAIP (US only, 0.6-1 m)
"""
import io, json, math, re, time, urllib.request, urllib.parse
import numpy as np
from PIL import Image

UA = "TDF-Defiance-map-editor/1.0 (community map editor; https://www.openstreetmap.org/copyright)"
R_EARTH = 6378137.0
DEP = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
NAIP = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage"
TERRARIUM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]   # public Overpass servers, tried in turn
NOMINATIM = "https://nominatim.openstreetmap.org/search"

def _get(url, params=None, data=None, timeout=120, tries=2):
    if params: url += "?" + urllib.parse.urlencode(params)
    err = None
    for k in range(tries):
        try:
            rq = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(rq, timeout=timeout) as r: return r.read()
        except Exception as e:
            err = e; time.sleep(2 * (k + 1))
    raise RuntimeError(f"could not download from {urllib.parse.urlsplit(url).netloc}: {err}")

# ---------- finding the place ----------
def parse_coords(q):
    """'35.05, -85.31', '35.05 -85.31', a Google Maps link (@lat,lon or ?q=lat,lon or !3d..!4d..) -> (lat, lon) or None"""
    q = (q or "").strip()
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", q) or re.search(r"@(-?\d+\.\d+),\s*(-?\d+\.\d+)", q) or \
        re.search(r"[?&](?:q|ll|query)=(-?\d+\.\d+),\s*(-?\d+\.\d+)", q) or re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*", q)
    if not m: return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -85 < lat < 85 and -180 <= lon <= 180 else None
def find(q):
    """[{name, lat, lon}] for a town, address, coordinates or a Google Maps link"""
    c = parse_coords(q)
    if c: return [dict(name=f"{c[0]:.5f}, {c[1]:.5f}", lat=c[0], lon=c[1])]
    if not (q or "").strip(): return []
    J = json.loads(_get(NOMINATIM, dict(q=q, format="json", limit=6), timeout=30))
    return [dict(name=j.get("display_name", ""), lat=float(j["lat"]), lon=float(j["lon"])) for j in J]

# ---------- the frame ----------
def merc(lat, lon):
    return R_EARTH * math.radians(lon), R_EARTH * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
def unmerc(mx, my):
    return math.degrees(2 * math.atan(math.exp(my / R_EARTH)) - math.pi / 2), math.degrees(mx / R_EARTH)
def frame(lat, lon, C, rot=0.0):
    """C real metres square around (lat, lon). rot: the compass bearing the map's top faces, degrees clockwise (user, 15 Dec:
    turn the square on the web map). A turned frame downloads its north-up bounding square (F["box"]) and its results are
    turned into the map's frame (to_crop, turn_grid, naip)."""
    rot = float(rot or 0) % 360
    if abs(rot) > 1e-6 and abs(rot - 360) > 1e-6:
        t = math.radians(rot); Cb = int(math.ceil(C * (abs(math.cos(t)) + abs(math.sin(t))))) + 4
        Fb = frame(lat, lon, Cb); mx, my = merc(lat, lon)
        return dict(Fb, size=int(C), rot=rot, cx_m=mx, cy_m=my, box=Fb)
    sl = math.sin(math.radians(lat)); Nr = R_EARTH / math.sqrt(1 - 0.00669438 * sl * sl)          # WGS84 prime-vertical radius:
    k = R_EARTH / (Nr * math.cos(math.radians(lat))); mx, my = merc(lat, lon)                        # one ground metre east-west, exactly
    w, n = mx - C / 2 * k, my + C / 2 * k
    s_, w_ = unmerc(w, n - C * k); n_, e_ = unmerc(w + C * k, n)
    return dict(lat=lat, lon=lon, size=int(C), k=k, west_m=w, north_m=n, bbox_merc=[w, n - C * k, w + C * k, n], south=s_, west=w_, north=n_, east=e_)
def to_crop(F, lat, lon):
    mx, my = merc(lat, lon)
    if not F.get("rot"): return (mx - F["west_m"]) / F["k"], (F["north_m"] - my) / F["k"]
    t = math.radians(F["rot"]); c, s = math.cos(t), math.sin(t)
    dx, dy = (mx - F["cx_m"]) / F["k"], (my - F["cy_m"]) / F["k"]            # ground metres east and north of the centre
    return F["size"] / 2 + dx * c - dy * s, F["size"] / 2 - (dx * s + dy * c)
def turn_grid(Ab, F, order=1):
    """a grid of the north-up box (F["box"], 1 m cells) as the turned map's C x C grid (row 0 = the map's top)"""
    from scipy import ndimage
    C, Cb = F["size"], Ab.shape[0]; t = math.radians(F["rot"]); c, s = math.cos(t), math.sin(t)
    out = np.empty((C, C), np.float32); xm = np.arange(C) + 0.5 - C / 2
    for r0 in range(0, C, 256):                                              # in bands: a 5,000 m frame would need GBs at once
        ym = C / 2 - (np.arange(r0, min(C, r0 + 256)) + 0.5); X, Y = np.meshgrid(xm, ym)
        dx = c * X + s * Y; dy = -s * X + c * Y
        out[r0:r0 + len(ym)] = ndimage.map_coordinates(Ab, [Cb / 2 - dy - 0.5, Cb / 2 + dx - 0.5], order=order, mode="nearest")
    return out

# ---------- heights ----------
def _tiff(b):
    try:
        import tifffile; return tifffile.imread(io.BytesIO(b)).astype(np.float32)
    except ImportError: pass
    return np.array(Image.open(io.BytesIO(b)), np.float32)          # a copy: np.asarray of a PIL image is read-only
def _arcgis(url, F, px, x0=0, y0=0, w=None, h=None, fmt="tiff", extra=None):
    """an ArcGIS ImageServer exportImage of the frame (or a part of it, in frame metres), px x px pixels"""
    w = w or F["size"]; h = h or F["size"]; k = F["k"]; W_, N_ = F["west_m"], F["north_m"]
    bb = [W_ + x0 * k, N_ - (y0 + h) * k, W_ + (x0 + w) * k, N_ - y0 * k]
    p = dict(bbox=",".join(f"{v:.3f}" for v in bb), bboxSR=3857, imageSR=3857, size=f"{px[0]},{px[1]}", format=fmt, f="image")
    p.update(extra or {}); return _get(url, p, timeout=300)
def dep_check(lat, lon):
    """does 3DEP have heights here? (a 200 m square, 20 x 20 px)"""
    try:
        a = _tiff(_arcgis(DEP, frame(lat, lon, 200), (20, 20), extra=dict(pixelType="F32", noData=-99999, compression="None", interpolation="RSP_BilinearInterpolation")))
        return bool(np.isfinite(a).all() and (a > -1000).all() and np.ptp(a) < 5000)
    except Exception: return False
def dep_heights(F, say=print):
    """the frame at 1 m from 3DEP, in tiles of up to 2,000 px"""
    C = F["size"]; A = np.full((C, C), np.nan, np.float32); T = 2000; n = math.ceil(C / T) ** 2; i = 0
    for y0 in range(0, C, T):
        for x0 in range(0, C, T):
            w, h = min(T, C - x0), min(T, C - y0); i += 1
            say(f"heights: USGS 3DEP part {i} of {n}")
            a = _tiff(_arcgis(DEP, F, (w, h), x0, y0, w, h, extra=dict(pixelType="F32", noData=-99999, compression="None", interpolation="RSP_BilinearInterpolation")))
            a = a[:h, :w]; a[(a < -1000) | ~np.isfinite(a)] = np.nan; A[y0:y0 + h, x0:x0 + w] = a
    return A
def terrarium_heights(F, say=print, z=13):
    """the frame from AWS Terrain Tiles (Terrarium: h = R*256 + G + B/256 - 32768), sampled to 1 m"""
    C = F["size"]; n = 2 ** z; scale = 256 * n / (2 * math.pi * R_EARTH)
    px = lambda mx: (mx + math.pi * R_EARTH) * scale; py = lambda my: (math.pi * R_EARTH - my) * scale
    w, s, e, nn = F["bbox_merc"]; X0, X1, Y0, Y1 = px(w), px(e), py(nn), py(s)
    tx0, tx1, ty0, ty1 = int(X0 // 256), int(X1 // 256), int(Y0 // 256), int(Y1 // 256)
    M = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256), np.float32); tot = (tx1 - tx0 + 1) * (ty1 - ty0 + 1); i = 0
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            i += 1; say(f"heights: terrain tile {i} of {tot}")
            a = np.asarray(Image.open(io.BytesIO(_get(TERRARIUM.format(z=z, x=tx % n, y=ty)))).convert("RGB"), np.float32)
            M[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    from scipy import ndimage
    st = max(1, C // 1024); g = np.arange(0, C, st) + 0.5                 # sample a coarse grid, then zoom to 1 m (the source is ~20 m anyway)
    gx = (X0 + g / C * (X1 - X0)) - tx0 * 256; gy = (Y0 + g / C * (Y1 - Y0)) - ty0 * 256
    yy, xx = np.meshgrid(gy, gx, indexing="ij")
    a = ndimage.map_coordinates(M, [yy - 0.5, xx - 0.5], order=1, mode="nearest").astype(np.float32)
    a = ndimage.zoom(a, C / a.shape[0], order=1)[:C, :C] if st > 1 else a
    return ndimage.gaussian_filter(a, 8.0)            # the source is 10-30 m cells: smoothed so its facets do not show as steps
def heights(F, say=print):
    """(array C x C metres, source text)"""
    if F.get("rot"):
        A, src = heights(F["box"], say); say(f"heights: turned {F['rot']:g} degrees")
        return turn_grid(A, F), src
    if dep_check(F["lat"], F["lon"]):
        A = dep_heights(F, say)
        if np.isfinite(A).mean() > 0.95: return A, "USGS 3DEP (US elevation, 1 m lidar where available)"
        say("heights: 3DEP has gaps here: using the global terrain tiles")
    return terrarium_heights(F, say), "AWS Terrain Tiles (global, about 10-30 m)"

# ---------- OpenStreetMap ----------
KEEP = ("building", "highway", "amenity", "landuse", "natural", "leisure", "railway", "waterway", "barrier", "man_made", "water")
TAGS = ("name", "lanes", "width", "building:levels", "height", "layer", "bridge", "tunnel", "surface", "service")
def osm(F, margin=0.08, say=print):
    """OSM XML of the frame (and a margin), from Overpass"""
    F = F.get("box") or F
    dy, dx = (F["north"] - F["south"]) * margin, (F["east"] - F["west"]) * margin
    bb = f"{F['south'] - dy:.6f},{F['west'] - dx:.6f},{F['north'] + dy:.6f},{F['east'] + dx:.6f}"
    q = f'[out:xml][timeout:240];(way({bb});relation["type"="multipolygon"]({bb}););(._;>;);out body;'
    err = None
    for u in OVERPASS:
        try:
            say(f"OpenStreetMap: asking {urllib.parse.urlsplit(u).netloc}"); x = _get(u, data=urllib.parse.urlencode(dict(data=q)).encode(), timeout=300)
        except Exception as e: err = e; continue
        bad = None                                                           # a server in trouble answers "OK" with no data (15 Dec):
        if not re.search(rb"<osm[\s>]", x[:2000]): bad = "not OpenStreetMap data"          # an HTML error page ("OSM3S Response")
        m = re.search(rb"(?:<remark>|</strong>:)\s*(runtime error.*?)\s*(?:</remark>|</p>)", x, re.S | re.I)   # or an error remark
        if m: bad = re.sub(r"\s+", " ", m.group(1).decode("utf-8", "replace"))[:160]
        if bad: err = f"{urllib.parse.urlsplit(u).netloc}: {bad}"; say(f"OpenStreetMap: {err}; trying the next server"); continue
        return x
    raise RuntimeError(f"OpenStreetMap did not send the map data ({err}). Its servers are often busy: try again in a few minutes.")
def osm_features(xml, F, scale):
    """OSM XML -> features in the map's frame (crop metres x scale: game metres from the west and north edges), the same
    layout as tools/osm_features.py writes, so from_osm.py and osm_buildings.py read it unchanged"""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml); nodes = {}
    for n in root.iter("node"):
        x, r = to_crop(F, float(n.get("lat")), float(n.get("lon"))); nodes[n.get("id")] = (round(x * scale, 2), round(r * scale, 2))
    feats = []; ways = {}
    for w in root.iter("way"):
        ways[w.get("id")] = w; tags = {t.get("k"): t.get("v") for t in w.iter("tag")}
        if not any(k in tags for k in KEEP): continue
        pts = [nodes[nd.get("ref")] for nd in w.iter("nd") if nd.get("ref") in nodes]
        if len(pts) < 2: continue
        feats.append(dict(id=w.get("id"), tags={k: tags[k] for k in tags if k in KEEP or k in TAGS}, closed=pts[0] == pts[-1], pts=pts))
    for r in root.iter("relation"):
        tags = {t.get("k"): t.get("v") for t in r.iter("tag")}
        if tags.get("type") != "multipolygon" or not any(k in tags for k in KEEP): continue
        t = {k: tags[k] for k in tags if k in KEEP or k in ("name", "water", "layer")}
        for m in r.iter("member"):
            if m.get("type") != "way" or m.get("ref") not in ways: continue
            pts = [nodes[nd.get("ref")] for nd in ways[m.get("ref")].iter("nd") if nd.get("ref") in nodes]
            if len(pts) >= 2: feats.append(dict(id=m.get("ref"), tags=t, closed=pts[0] == pts[-1], pts=pts, role=m.get("role") or "outer", rel=r.get("id")))
    return dict(source="OpenStreetMap contributors (ODbL), Overpass API", frame=dict(lat=F["lat"], lon=F["lon"], size_real_m=F["size"], scale=scale), features=feats)

# ---------- aerial photos ----------
def naip_check(lat, lon):
    try:
        a = np.asarray(Image.open(io.BytesIO(_arcgis(NAIP, frame(lat, lon, 300), (24, 24), fmt="png"))).convert("RGB"), np.float32)
        return bool(a.std() > 4 and 10 < a.mean() < 245)
    except Exception: return False
def naip(F, say=print, max_px=4000):
    """the frame's NAIP photo (JPEG bytes, up to max_px square)"""
    B = F.get("box") or F; px = min(max_px, B["size"]); say(f"aerial photo: USGS NAIP, {px} x {px} px")
    b = _arcgis(NAIP, B, (px, px), fmt="jpg", extra=dict(compressionQuality=85))
    im = Image.open(io.BytesIO(b)).convert("RGB")
    if F.get("rot"):                                                         # turned into the map's frame: output pixel -> box pixel
        C, Cb = F["size"], B["size"]; po = min(max_px, C); sb, so = px / Cb, po / C; t = math.radians(F["rot"]); c, s = math.cos(t), math.sin(t)
        A_ = (sb * c / so, -sb * s / so, sb * (Cb / 2 - c * C / 2 + s * C / 2), sb * s / so, sb * c / so, sb * (Cb / 2 - s * C / 2 - c * C / 2))
        im = im.transform((po, po), Image.AFFINE, A_, resample=Image.BILINEAR); say(f"aerial photo: turned {F['rot']:g} degrees")
    a = np.asarray(im, np.float32)
    if a.std() < 4: raise RuntimeError("NAIP has no photo here")
    out = io.BytesIO(); im.save(out, "JPEG", quality=88); return out.getvalue(), im.size

def check(lat, lon):
    """what can be downloaded at this place"""
    d = dep_check(lat, lon); n = naip_check(lat, lon) if d else False
    return dict(lat=lat, lon=lon, heights="USGS 3DEP: US elevation, 1 m lidar where available" if d else "Global terrain tiles: about 10-30 m, so hills are smooth and small banks are missing",
                heights_us=d, photos=n, photos_text="USGS NAIP aerial photos (about 1 m)" if n else "No free aerial photos here (only the US has NAIP): the map starts without a backdrop; you can add your own images in View › Satellite images.")
