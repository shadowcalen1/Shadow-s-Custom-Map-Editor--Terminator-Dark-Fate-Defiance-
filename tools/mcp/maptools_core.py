"""maptools_core.py - the in-process part of MapTools (maptools_mcp.py): looking at a map and editing its layout without reading or
rewriting the whole file in the conversation (user, 21 Nov: the server is there to save tokens and make the work easier).
Everything works on <map folder>/<layout> (the file the editor edits, game metres: x east, y north) and the terrain of a build
(.land). Every edit saves the previous layout in <folder>/layout_history/ first (undo), writes atomically, and marks what it
adds with src "agent" and aligned: true (align_to_lidar leaves it alone)."""
import os, sys, json, math, time, glob, shutil, io, base64
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); MB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(MB, "tools"), os.path.join(MB, "tools", "layout")]
import scene, landio
from shapely.geometry import LineString, Polygon, Point, box
from shapely.ops import unary_union
from PIL import Image, ImageDraw, ImageFont

_cache = {}

# ---------------------------------------------------------------------------------------------------------- files
def paths(M):
    f = M["folder"]; return dict(folder=f, layout=os.path.join(f, M["layout"]), map=os.path.join(f, M["map"]), markup=os.path.join(f, "markup.json"))
def load_layout(M): return scene.load(paths(M)["layout"])
def snapshot(M, why):
    p = paths(M)["layout"]; hd = os.path.join(paths(M)["folder"], "layout_history"); os.makedirs(hd, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
    shutil.copyfile(p, os.path.join(hd, f"{stamp}_{why[:40].replace(' ', '_').replace('/', '_')}.json"))
def save_layout(M, sc, why):
    p = paths(M)["layout"]; snapshot(M, why)
    # every version is kept (project rule: no deletes); move old ones to _to_delete by hand when the folder grows
    scene.save(sc, p)
def terrain(M, build=None):
    f = paths(M)["folder"]
    if build is None:
        cands = sorted([d for d in glob.glob(os.path.join(f, "build_v*")) if os.path.exists(os.path.join(d, M["game_name"] + ".land"))],
                       key=lambda d: os.path.getmtime(os.path.join(d, M["game_name"] + ".land")))
        build = os.path.basename(cands[-1]) if cands else None
    if build is None: raise ValueError("no build with a .land in " + f)
    lp = os.path.join(f, build, M["game_name"] + ".land"); key = (lp, os.path.getmtime(lp))
    if _cache.get("terrain_key") != key:
        _cache["terrain"] = landio.read_height(open(lp, "rb").read())[2].astype(np.float32); _cache["terrain_key"] = key; _cache.pop("shade", None)
    return _cache["terrain"], build
def shade(H):
    if "shade" not in _cache:
        gy, gx = np.gradient(H.astype(np.float64)); s = np.clip(0.55 + 1.1 * (-gx - gy) / np.sqrt(2 + gx * gx + gy * gy), 0, 1)
        _cache["shade"] = s.astype(np.float32)
    return _cache["shade"]

# ---------------------------------------------------------------------------------------------------------- vision
KIND_COL = {"road": (225, 225, 225), "path": (150, 215, 150), "bridge": (255, 90, 90)}
def _font(px):
    try: return ImageFont.truetype("arial.ttf", px)
    except Exception: return ImageFont.load_default()
def render(M, region, size=900, layers=None, build=None, labels=None, colour_by_height=False):
    """picture of region [x0, y0, x1, y1]: terrain hillshade (north up) with the layout on it."""
    layers = set(layers or ["roads", "paths", "decks", "lots", "buildings", "decor", "notes", "grid"])
    H, build = terrain(M, build); S = H.shape[0] - 1
    x0, y0, x1, y1 = [float(v) for v in region]; x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(S, x1), min(S, y1)
    w_m, h_m = x1 - x0, y1 - y0; sc_ = max(w_m, h_m) / size; W, Hh = max(1, int(w_m / sc_)), max(1, int(h_m / sc_))
    sub = shade(H)[int(y0):int(y1) + 1, int(x0):int(x1) + 1][::-1]
    base = (sub * 200 + 30).astype(np.uint8)
    if colour_by_height:
        z = H[int(y0):int(y1) + 1, int(x0):int(x1) + 1][::-1]; t = (z - z.min()) / max(1e-6, z.max() - z.min())
        rgb = np.dstack([base * (0.6 + 0.4 * t), base * (0.75 + 0.25 * (1 - abs(t - .5) * 2)), base * (1.0 - 0.4 * t)]).clip(0, 255).astype(np.uint8)
    else: rgb = np.dstack([base, base, base])
    img = Image.fromarray(rgb).resize((W, Hh), Image.BILINEAR).convert("RGBA"); ov = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    P = lambda x, y: ((x - x0) / sc_, (y1 - y) / sc_)
    sc = load_layout(M); vis = box(x0 - 30, y0 - 30, x1 + 30, y1 + 30)
    if labels is None: labels = "names" if w_m <= 450 else False          # names: named streets and decks; "ids": every object's id
    ids_ = labels == "ids"; fnt = _font(11); named = []
    if "lots" in layers:
        for z in sc.get("zones", []):
            if len(z["pts"]) > 2 and Polygon(z["pts"]).intersects(vis):
                d.polygon([P(*q[:2]) for q in z["pts"]], fill=(110, 110, 255, 60), outline=(120, 120, 255, 200))
                if ids_: named.append((P(*Polygon(z["pts"]).centroid.coords[0]), z["id"], (150, 150, 255)))
    for p in sc["spines"]:
        if len(p["pts"]) < 2: continue
        k = p["kind"]
        if (k == "road" and "roads" not in layers) or (k == "path" and "paths" not in layers) or (k == "bridge" and "decks" not in layers): continue
        g = LineString(p["pts"])
        if not g.intersects(vis): continue
        if k == "bridge":
            (ax, ay), (bx, by) = p["pts"][0], p["pts"][-1]; L = math.hypot(bx - ax, by - ay); ux, uy = (bx - ax) / L, (by - ay) / L
            hw = 9.95 * int(p.get("rows", 1)) if not p.get("piece") or "16" not in p.get("piece", "") else 6.9
            c = [(ax - uy * hw, ay + ux * hw), (bx - uy * hw, by + ux * hw), (bx + uy * hw, by - ux * hw), (ax + uy * hw, ay - ux * hw)]
            d.polygon([P(*q) for q in c], fill=(255, 60, 60, 70), outline=(255, 70, 70, 255))
            te = p.get("top_ends_m") or [p.get("top_m"), p.get("top_m")]
            if te[0] is not None: named.append((P(ax, ay), f"{te[0]:.1f}", (255, 120, 120))); named.append((P(bx, by), f"{te[1]:.1f}", (255, 120, 120)))
            if labels: named.append((P((ax + bx) / 2, (ay + by) / 2), p["id"], (255, 140, 140)))
            continue
        pts = scene.sample(p["pts"], p.get("smooth", True), hd=p.get("hd")) if len(p["pts"]) > 2 else p["pts"]
        wpx = max(1, int(p.get("width_m", 4) / sc_)); col = KIND_COL.get(k, (200, 200, 200))
        d.line([P(*q[:2]) for q in pts], fill=col + (210,), width=wpx, joint="curve")
        if ids_ or (labels and p.get("name") and k == "road"):
            nm_ = p["id"] if ids_ else p["name"]
            if ids_ or nm_ not in {t for _, t, _ in named}: named.append((P(*g.interpolate(0.5, normalized=True).coords[0]), nm_, (255, 255, 160)))
    if "buildings" in layers or "decor" in layers:
        for b in sc.get("buildings", []):
            if not (x0 - 40 < b["x"] < x1 + 40 and y0 - 40 < b["y"] < y1 + 40): continue
            dec = str(b.get("src", "")).startswith("decor")
            if dec and "decor" not in layers or (not dec and "buildings" not in layers): continue
            if dec:
                r = max(1.5, 1.2 / sc_); cx, cy = P(b["x"], b["y"]); kind = str(b.get("src", ""))[6:]
                col = (60, 170, 60, 220) if kind in ("tree", "bush") else (200, 160, 60, 220)
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col); continue
            try: polys = scene.building_polys(b)
            except Exception: polys = [Point(b["x"], b["y"]).buffer(4)]
            for q in polys:
                q = q if isinstance(q, Polygon) else Polygon(q)
                d.polygon([P(*c) for c in q.exterior.coords], fill=(255, 160, 40, 150), outline=(255, 190, 90, 255))
            if ids_: named.append((P(b["x"], b["y"]), b["id"], (255, 200, 120)))
    if "notes" in layers and os.path.exists(paths(M)["markup"]):
        mk = json.load(open(paths(M)["markup"], encoding="utf-8"))
        for s_ in mk.get("strokes", []):
            pts = s_.get("pts") or s_.get("points") or []
            if len(pts) > 1: d.line([P(*q[:2]) for q in pts], fill=(255, 60, 200, 230), width=2)
        for n in mk.get("notes", []):
            if x0 <= n["x"] <= x1 and y0 <= n["y"] <= y1:
                cx, cy = P(n["x"], n["y"]); d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(255, 235, 59, 255)); named.append(((cx + 7, cy - 7), n.get("text", "")[:40], (255, 235, 59)))
    if "grid" in layers:
        step = next(s for s in (10, 25, 50, 100, 200, 500) if max(w_m, h_m) / s <= 12)
        for gx in np.arange(math.ceil(x0 / step) * step, x1, step):
            X = (gx - x0) / sc_; d.line([(X, 0), (X, Hh)], fill=(255, 255, 255, 50)); d.text((X + 2, 2), f"{gx:.0f}", fill=(255, 255, 255, 200), font=fnt)
        for gy in np.arange(math.ceil(y0 / step) * step, y1, step):
            Y = (y1 - gy) / sc_; d.line([(0, Y), (W, Y)], fill=(255, 255, 255, 50)); d.text((2, Y + 2), f"{gy:.0f}", fill=(255, 255, 255, 200), font=fnt)
    for (cx, cy), t, col in named: d.text((cx + 1, cy + 1), str(t), fill=(0, 0, 0, 200), font=fnt); d.text((cx, cy), str(t), fill=col + (255,), font=fnt)
    out = Image.alpha_composite(img, ov).convert("RGB"); bio = io.BytesIO(); out.save(bio, "PNG")
    return base64.b64encode(bio.getvalue()).decode(), dict(region=[x0, y0, x1, y1], metres_per_px=round(sc_, 3), build=build, layers=sorted(layers))

def query(M, region=None, ids=None, kinds=None, detail="brief", limit=200):
    """compact list of layout objects in a region (or by id)."""
    sc = load_layout(M); out = []; vis = box(*region) if region else None; ids = set(ids or [])
    want = set(kinds or ["road", "path", "bridge", "lot", "zone", "building", "decor"])
    def hit(g): return (not ids and (vis is None or g.intersects(vis)))
    for p in sc["spines"]:
        if p["kind"] not in want or len(p["pts"]) < 2: continue
        g = LineString(p["pts"])
        if p["id"] in ids or hit(g):
            e = dict(id=p["id"], kind=p["kind"], cls=p.get("cls"), name=p.get("name") or None, width_m=p.get("width_m"), length_m=round(g.length, 1), n_pts=len(p["pts"]))
            if p.get("lanes"): e["lanes"] = p["lanes"]
            if p["kind"] == "bridge": e["top_ends_m"] = p.get("top_ends_m"); e["ends"] = [p["pts"][0], p["pts"][-1]]
            if detail == "full": e = {k: v for k, v in p.items() if k not in ("hd",)}
            out.append(e)
    for z in sc.get("zones", []):
        k = "lot" if z.get("kind") == "lot" else "zone"
        if k not in want or len(z["pts"]) < 3: continue
        g = Polygon(z["pts"]).buffer(0)
        if z["id"] in ids or hit(g):
            out.append(z if detail == "full" else dict(id=z["id"], kind=z.get("kind"), area_m2=round(g.area), centre=[round(c, 1) for c in g.centroid.coords[0]]))
    for b in sc.get("buildings", []):
        dec = str(b.get("src", "")).startswith("decor"); k = "decor" if dec else "building"
        if k not in want: continue
        if b["id"] in ids or (not ids and (vis is None or vis.contains(Point(b["x"], b["y"])))):
            out.append(b if detail == "full" else dict(id=b["id"], kind=k, type=b["type"], x=round(b["x"], 1), y=round(b["y"], 1), yaw_deg=b.get("yaw_deg"), src=b.get("src")))
    n = len(out)
    if n > limit and detail != "count":
        from collections import Counter
        return dict(count=n, by_kind=dict(Counter(e["kind"] for e in out)), first=out[:limit], note=f"{n - limit} more: narrow the region or kinds, or raise limit")
    if detail == "count":
        from collections import Counter
        return dict(count=n, by_kind=dict(Counter(e["kind"] for e in out)))
    return dict(count=n, items=out)

def profile(M, p0, p1, step=2.0, build=None):
    """ground along a line, with decks above it and roads crossing it."""
    H, build = terrain(M, build); from scipy import ndimage
    p0, p1 = np.array(p0, float), np.array(p1, float); L = float(np.linalg.norm(p1 - p0)); n = max(2, int(L / step) + 1)
    T = np.linspace(0, L, n); XY = p0[None] + (p1 - p0)[None] * (T / L)[:, None]
    z = ndimage.map_coordinates(H, [XY[:, 1], XY[:, 0]], order=1)
    sc = load_layout(M); line = LineString([tuple(p0), tuple(p1)]); decks = []; roads = []
    for p in sc["spines"]:
        if len(p["pts"]) < 2: continue
        if p["kind"] == "bridge":
            (ax, ay), (bx, by) = p["pts"][0], p["pts"][-1]; Lb = math.hypot(bx - ax, by - ay); ux, uy = (bx - ax) / Lb, (by - ay) / Lb
            te = p.get("top_ends_m") or [p.get("top_m")] * 2; hw = 9.95 * int(p.get("rows", 1))
            poly = Polygon([(ax - uy * hw, ay + ux * hw), (bx - uy * hw, by + ux * hw), (bx + uy * hw, by - ux * hw), (ax + uy * hw, ay - ux * hw)])
            inside = [i for i in range(n) if poly.contains(Point(*XY[i]))]
            if inside:
                tops = [te[0] + (te[1] - te[0]) * ((XY[i][0] - ax) * ux + (XY[i][1] - ay) * uy) / Lb for i in inside]
                clr = [(t - 2.3 - z[i], i) for t, i in zip(tops, inside) if t - z[i] > 0.6]          # cells where the deck rests on its pad don't count
                decks.append(dict(id=p["id"], from_m=round(T[inside[0]], 1), to_m=round(T[inside[-1]], 1), top_m=[round(min(tops), 2), round(max(tops), 2)],
                                  on_pad_m=round(step * (len(inside) - len(clr)), 1),
                                  min_clearance_under_slab_m=round(min(c for c, _ in clr), 2) if clr else None,
                                  _tops=dict(zip(inside, tops))))
        elif p["kind"] in ("road", "path"):
            x_ = line.intersection(LineString(p["pts"]))
            for g in getattr(x_, "geoms", [x_]):
                if not g.is_empty and g.geom_type == "Point":
                    t = line.project(g); roads.append(dict(id=p["id"], name=p.get("name") or None, kind=p["kind"], at_m=round(t, 1), ground_m=round(float(np.interp(t, T, z)), 2)))
    for r_ in roads:                                                                  # clearance over each road crossing under a deck
        i = int(round(r_["at_m"] / step))
        for dk in decks:
            if i in dk["_tops"]: r_["under"] = dk["id"]; r_["clearance_under_slab_m"] = round(dk["_tops"][i] - 2.3 - r_["ground_m"], 2)
    for dk in decks: dk.pop("_tops")
    every = max(1, int(round(10 / step)))
    return dict(build=build, length_m=round(L, 1), ground=[[round(float(t), 1), round(float(v), 2)] for t, v in list(zip(T, z))[::every]] + [[round(L, 1), round(float(z[-1]), 2)]],
                ground_min_max=[round(float(z.min()), 2), round(float(z.max()), 2)], steepest_pct=round(float(np.abs(np.diff(z) / step).max() * 100), 1),
                decks=decks, crossings=sorted(roads, key=lambda r: r["at_m"]))

# ---------------------------------------------------------------------------------------------------------- catalogue
def _thumb(c):
    p = os.path.join(MB, "catalogue", c["thumb"]) if c.get("thumb") else None
    if p and os.path.exists(p): return p
    q = os.path.join(MB, "tools", "data", "thumbs", c["type"] + ".webp"); return q if os.path.exists(q) else None
def find_types(text=None, max_w=None, max_l=None, min_w=None, min_l=None, role=None, include_do_not_use=False, limit=30):
    CD = os.path.join(MB, "catalogue")                                           # the development catalogue, else the copy the release ships (tools/data)
    if not os.path.exists(os.path.join(CD, "catalogue.json")): CD = os.path.join(MB, "tools", "data", "catalogue")
    cat = json.load(open(os.path.join(CD, "catalogue.json"), encoding="utf-8"))
    lab = {}
    for f in ("labels_auto.json", "labels.json"):
        p = os.path.join(CD, f)
        if os.path.exists(p): lab.update(json.load(open(p, encoding="utf-8")))
    bp = os.path.join(CD, "model_bounds.json"); bounds = json.load(open(bp, encoding="utf-8")) if os.path.exists(bp) else {}   # else the catalogue's own sizes
    out = []
    for c in cat:
        t = c["type"]; L_ = lab.get(t, {}); sz = bounds.get(t, {}).get("size") or c.get("bbox_m")
        if not sz: continue
        w, l = sorted(sz[:2])
        if L_.get("do_not_use") and not include_do_not_use: continue
        hay = " ".join(str(v) for v in [t, c.get("category"), L_.get("name"), L_.get("role"), L_.get("notes")]).lower()
        if text and not all(w_.lower() in hay for w_ in text.split()): continue
        if role and role.lower() not in str(L_.get("role", "")).lower(): continue
        if (max_w and w > max_w) or (max_l and l > max_l) or (min_w and w < min_w) or (min_l and l < min_l): continue
        out.append(dict(type=t, name=L_.get("name"), role=L_.get("role"), size_m=[round(sz[0], 1), round(sz[1], 1), round(sz[2], 1)] if len(sz) > 2 else sz,
                        category=c.get("category"), stock_placements=c.get("placements"), thumb=_thumb(c)))
    out.sort(key=lambda e: -(e["stock_placements"] or 0))
    return dict(count=len(out), types=out[:limit])

# ---------------------------------------------------------------------------------------------------------- editing
def _nid(sc, prefix):
    used = {o["id"] for o in sc["spines"] + sc.get("zones", []) + sc.get("buildings", [])}; i = 1
    while f"{prefix}{i}" in used: i += 1
    return f"{prefix}{i}"
def _snap(sc, pt, snap_m, skip_id=None):
    """snap a point onto an existing road/path: its points first, else its line (a new point is inserted there: a junction)."""
    best = None
    for p in sc["spines"]:
        if p["id"] == skip_id or p["kind"] not in ("road", "path") or len(p["pts"]) < 2: continue
        for i, q in enumerate(p["pts"]):
            dd = math.dist(pt, q[:2])
            if dd <= snap_m and (best is None or dd < best[0]): best = (dd, p, i, None)
    if best: return list(best[1]["pts"][best[2]][:2]), f"joined {best[1]['id']} at point {best[2]}"
    for p in sc["spines"]:
        if p["id"] == skip_id or p["kind"] not in ("road", "path") or len(p["pts"]) < 2: continue
        g = LineString(p["pts"]); dd = g.distance(Point(pt))
        if dd <= snap_m and (best is None or dd < best[0]): best = (dd, p, None, g.project(Point(pt)))
    if best:
        p, t = best[1], best[3]; g = LineString(p["pts"]); q = list(g.interpolate(t).coords[0]); acc = 0
        for i in range(len(p["pts"]) - 1):
            seg = math.dist(p["pts"][i][:2], p["pts"][i + 1][:2])
            if acc + seg >= t:
                p["pts"].insert(i + 1, [round(q[0], 2), round(q[1], 2)])
                if isinstance(p.get("hd"), list): p["hd"].insert(i + 1, None)
                break
            acc += seg
        return [round(q[0], 2), round(q[1], 2)], f"joined {p['id']} (new point on its line)"
    return pt, None

def apply_ops(M, ops, dry_run=False):
    """one or many edits, one history entry, one write. Ops (all coordinates game metres):
      add_spine {kind road|path, pts, cls?, name?, width_m?, lanes?, smooth?, surface?, material?, snap_m? (2), id?}
      add_zone  {kind lot|plaza|pad, pts, rules?, id?}
      place     {type, x, y, yaw_deg?, decor? (kind: tree, bush, ...), id?}
      set       {id, fields {...}}   (any stored field: cls, width_m, lanes, name, material, smooth, kerbs, type, yaw_deg ...; a road's street = {kerbs, sidewalks none|left|right|both, sidewalk_material, sidewalk_width_m, sidewalk_gap_m, lights none|left|right|both|staggered} makes its kerbs, sidewalks and lights at export, left/right from its first point; null = automatic)
      set_pts   {id, pts}            move  {ids, dx, dy}       rotate {ids, deg, about? [x, y]}       delete {ids}
    Placed buildings are checked against roads (their width) and other buildings; problems come back as warnings."""
    sc = load_layout(M); res = []; warn = []
    byid = lambda i: next((o for o in sc["spines"] + sc.get("zones", []) + sc.get("buildings", []) if o["id"] == i), None)
    for k, op in enumerate(ops):
        t = op.get("op")
        if t == "add_spine":
            pts = [list(map(float, q[:2])) for q in op["pts"]]
            if len(pts) < 2: raise ValueError(f"op {k}: a spine needs 2+ points")
            sid = op.get("id") or _nid(sc, "ag_" + op.get("kind", "road") + "_"); notes = []
            for e in (0, -1):
                pts[e], how = _snap(sc, pts[e], op.get("snap_m", 2.0), sid)
                if how: notes.append(how)
            kind = op.get("kind", "road"); dflt = {"road": ("residential", 6), "path": ("footway", 2.5)}.get(kind, ("residential", 6))
            sp = dict(id=sid, kind=kind, cls=op.get("cls", dflt[0]), width_m=op.get("width_m", dflt[1]), pts=pts, smooth=op.get("smooth", True), src="agent", aligned=True)
            for f in ("name", "lanes", "surface", "material"):
                if f in op: sp[f] = op[f]
            if "lanes" in op: sp["lanes_set"] = True
            sc["spines"].append(sp); res.append(dict(op=t, id=sid, length_m=round(LineString(pts).length, 1), snapped=notes))
        elif t == "add_zone":
            zid = op.get("id") or _nid(sc, "ag_" + op.get("kind", "lot") + "_")
            sc.setdefault("zones", []).append(dict(id=zid, kind=op.get("kind", "lot"), pts=[list(map(float, q[:2])) for q in op["pts"]], rules=op.get("rules", {"inset_from_road_m": 0}), src="agent", aligned=True))
            res.append(dict(op=t, id=zid, area_m2=round(Polygon(op["pts"]).area)))
        elif t == "place":
            bid = op.get("id") or _nid(sc, "ag_b")
            b = dict(id=bid, type=op["type"], x=float(op["x"]), y=float(op["y"]), yaw_deg=float(op.get("yaw_deg", 0)), hand=True, src=("decor:" + op["decor"]) if op.get("decor") else "agent", aligned=True)
            try:
                fp = unary_union([q if isinstance(q, Polygon) else Polygon(q) for q in scene.building_polys(b)])
                if not op.get("decor"):
                    near = box(b["x"] - 80, b["y"] - 80, b["x"] + 80, b["y"] + 80)
                    for p in sc["spines"]:
                        if p["kind"] in ("road", "path") and len(p["pts"]) > 1:
                            g = LineString(p["pts"])
                            if g.intersects(near) and g.buffer(p.get("width_m", 4) / 2).intersects(fp):
                                ov = g.buffer(p.get("width_m", 4) / 2).intersection(fp).area / max(fp.area, 1e-6)
                                if ov > 0.02: warn.append(f"{bid} overlaps {p['kind']} {p['id']} by {ov:.0%} of its footprint")
                    for o in sc.get("buildings", []):
                        if str(o.get("src", "")).startswith("decor") or abs(o["x"] - b["x"]) > 80 or abs(o["y"] - b["y"]) > 80: continue
                        try: og = unary_union([q if isinstance(q, Polygon) else Polygon(q) for q in scene.building_polys(o)])
                        except Exception: continue
                        a = og.intersection(fp).area
                        if a > 1: warn.append(f"{bid} overlaps building {o['id']} ({o['type']}) by {a:.0f} m2")
                res.append(dict(op=t, id=bid, footprint_m2=round(fp.area)))
            except Exception as e: res.append(dict(op=t, id=bid, note=f"no footprint ({e})"))
            sc.setdefault("buildings", []).append(b)
        elif t in ("set", "set_pts"):
            o = byid(op["id"])
            if o is None: raise ValueError(f"op {k}: no object {op['id']}")
            if t == "set": o.update(op["fields"])
            else: o["pts"] = [list(map(float, q[:2])) for q in op["pts"]]; o.pop("hd", None)
            o["aligned"] = True; res.append(dict(op=t, id=op["id"]))
        elif t in ("move", "rotate"):
            for i in op["ids"]:
                o = byid(i)
                if o is None: raise ValueError(f"op {k}: no object {i}")
                if t == "move":
                    if "pts" in o: o["pts"] = [[q[0] + op["dx"], q[1] + op["dy"]] + q[2:] for q in o["pts"]]
                    else: o["x"] += op["dx"]; o["y"] += op["dy"]
                else:
                    a = math.radians(op["deg"]); c_, s_ = math.cos(a), math.sin(a)
                    if "about" in op: cx, cy = op["about"]
                    elif "pts" in o: cx, cy = np.mean([q[0] for q in o["pts"]]), np.mean([q[1] for q in o["pts"]])
                    else: cx, cy = o["x"], o["y"]
                    rot = lambda x, y: (cx + (x - cx) * c_ - (y - cy) * s_, cy + (x - cx) * s_ + (y - cy) * c_)
                    if "pts" in o: o["pts"] = [list(rot(q[0], q[1])) + q[2:] for q in o["pts"]]
                    else: o["x"], o["y"] = rot(o["x"], o["y"]); o["yaw_deg"] = (o.get("yaw_deg", 0) + op["deg"]) % 360
            res.append(dict(op=t, ids=op["ids"]))
        elif t == "delete":
            ids = set(op["ids"]); n0 = sum(len(sc.get(k_, [])) for k_ in ("spines", "zones", "buildings"))
            for k_ in ("spines", "zones", "buildings"): sc[k_] = [o for o in sc.get(k_, []) if o["id"] not in ids]
            res.append(dict(op=t, removed=n0 - sum(len(sc.get(k_, [])) for k_ in ("spines", "zones", "buildings"))))
        else: raise ValueError(f"op {k}: unknown op '{t}'")
    if not dry_run: save_layout(M, sc, ops[0].get("op", "edit") + (f"+{len(ops) - 1}" if len(ops) > 1 else ""))
    return dict(ok=True, dry_run=bool(dry_run), results=res, warnings=warn)

def undo(M, steps=1):
    hd = os.path.join(paths(M)["folder"], "layout_history"); h = sorted(f for f in glob.glob(os.path.join(hd, "*.json")) if not os.path.basename(f).startswith("_"))
    if len(h) < steps: raise ValueError(f"only {len(h)} saved versions")
    target = h[-steps]; cur = paths(M)["layout"]
    shutil.copyfile(cur, os.path.join(hd, time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}_before_undo.json"))   # with milliseconds like snapshot(): a later edit in the same second sorted before it (13 Dec)
    shutil.copyfile(target, cur)
    for f in h[-steps:]: os.replace(f, os.path.join(hd, "_undone_" + os.path.basename(f)))
    return dict(ok=True, restored=os.path.basename(target))
def history(M, limit=15):
    hd = os.path.join(paths(M)["folder"], "layout_history"); h = sorted(f for f in glob.glob(os.path.join(hd, "*.json")) if not os.path.basename(f).startswith("_"))
    return dict(count=len(h), latest=[os.path.basename(f) for f in h[-limit:]][::-1])

# ---------------------------------------------------------------------------------------------------------- notes (the editor's markup)
def notes(M, action="list", x=None, y=None, text=None, index=None, region=None):
    p = paths(M)["markup"]; mk = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"strokes": [], "notes": []}
    if action == "list":
        N = [dict(index=i, x=round(n["x"], 1), y=round(n["y"], 1), text=n.get("text", ""), detail=n.get("detail"), color=n.get("color")) for i, n in enumerate(mk.get("notes", []))
             if not region or (region[0] <= n["x"] <= region[2] and region[1] <= n["y"] <= region[3])]
        return dict(notes=N, strokes=len(mk.get("strokes", [])))
    if action == "add": mk.setdefault("notes", []).append(dict(x=float(x), y=float(y), text=text, color="#40c4ff", author="agent"))
    elif action == "remove": mk["notes"].pop(int(index))
    else: raise ValueError("action: list, add, remove")
    tmp = p + ".tmp"; json.dump(mk, open(tmp, "w", encoding="utf-8")); os.replace(tmp, p)
    return dict(ok=True, notes=len(mk["notes"]))
