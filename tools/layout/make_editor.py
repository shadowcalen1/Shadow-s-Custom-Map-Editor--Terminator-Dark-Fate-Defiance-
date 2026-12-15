"""make_editor.py <map.json> <build_dir> <out_dir> - write the layout editor for a map (📄5.2b): <out>/index.html (from
tools/layout/editor.html), <out>/data.js (catalogue, footprints, map frame, guide outlines) and the background images
(hillshade of the build's terrain, the user's satellite screenshot with its placement in game metres). Open index.html in
Chrome; it opens and saves the layout file (la_layout.json) in place."""
import sys, os, json, math, shutil, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import landio
from PIL import Image
mp, bd, out = sys.argv[1:4]; R = os.path.join(os.path.dirname(HERE), ".."); os.makedirs(out, exist_ok=True)
cfg = json.load(open(mp)); name = cfg["name"]; s = cfg["scale"]; S = cfg["terrain_m"]; half = S / s / 2
x0, rS = cfg["terrain_centre_crop"][0] - half, cfg["terrain_centre_crop"][1] + half
# hillshade, north up, 1 px per metre
_, hm, H = landio.read_height(open(os.path.join(bd, name + ".land"), "rb").read()); Z = H[:S, :S].astype(float)
gy, gx = np.gradient(Z); sh = np.clip(0.6 + 1.2 * (-gx - gy) / np.sqrt(1 + gx * gx + gy * gy), 0, 1)
def _ground():
    """the ground's own colours (the build's paint through the tile looks, as the minimap; user 15 Dec: the background showed
    every biome brown), (S, S, 3) 0..1, rows = game y; None if it cannot be read"""
    try:
        import minimap
        st = 2 if S > 1024 else 1; g = np.arange(0, S, st) + st / 2; gyw, gxw = np.meshgrid(g, g, indexing="ij")
        col, _, _ = minimap.land_paint(os.path.join(bd, name + ".land"), gxw, gyw)
        if col is None: return None
        if st > 1: col = np.repeat(np.repeat(col, st, 0), st, 1)[:S, :S]
        lum = col.mean(-1, keepdims=True); col = np.clip(lum + (col - lum) * 1.4, 0, 1)   # the looks are duller than the lit, graded game ground
        gw = _grass_share() if cfg.get("grass") is not False else None                  # in game the 3D grass makes grass ground read green
        if gw is not None: gw, gc = gw; col = col * (1 - 0.6 * gw[..., None]) + gc * 0.6 * gw[..., None]
        return col
    except Exception as e: print("ground colours: none (" + str(e)[:120] + "), plain hillshade", flush=True); return None
def _grass_share():
    """(share of grass ground per metre (the tiles grass.py plants on), its grass colour), rows = game y: autumn grass russet,
    the desert's (santa_fe) dry green-gold, the rest green"""
    import struct, zlib
    d = open(os.path.join(bd, name + ".land"), "rb").read(); l = d.find(b"LAYR"); t = d.find(b"TMSK")
    if l < 0 or t < 0: return None
    n = struct.unpack_from("<I", d, l + 5)[0]; q = l + 9; names = []
    for _ in range(n): e = d.index(b"\0", q); names.append(d[q:e].decode("latin-1").split("/")[-1].lower()); q = e + 1 + 13
    gi = {i for i, nm in enumerate(names) if nm.startswith(("santa_fe_soil_grass", "soil_grass", "grass_1_", "grass_soil_"))}
    if not gi: return None
    tint = lambda nm: (0.52, 0.38, 0.18) if "fall" in nm else (0.47, 0.47, 0.25) if nm.startswith("santa_fe") else (0.34, 0.44, 0.2)
    ms, gl = struct.unpack_from("<II", d, t + 4); p = t + 13; W = np.zeros((ms, ms), np.float32); WC = np.zeros((ms, ms, 3), np.float32)
    for g in range(gl >> 8):
        cl = struct.unpack_from("<I", d, p)[0]
        if any(g * 4 + j in gi for j in range(4)):
            a = np.frombuffer(zlib.decompress(d[p + 4:p + 4 + cl]), np.uint8).reshape(ms, ms, 4)
            for j in range(4):
                if g * 4 + j in gi: w_ = a[:, :, j] / 255.0; W += w_; WC += w_[..., None] * np.array(tint(names[g * 4 + j]), np.float32)
        p += 4 + cl
    k = ms // S; dn = lambda A: A[:S * k, :S * k].reshape(S, k, S, k, *A.shape[2:]).mean((1, 3))
    Wd = dn(W); return np.clip(Wd, 0, 1), dn(WC) / np.maximum(Wd, 1e-4)[..., None]
G_ = _ground()
if G_ is None: rgb = np.stack([sh * 205, sh * 190, sh * 160], -1)
else: rgb = np.clip(G_ * 255 * (0.45 + 0.9 * sh)[..., None], 0, 255)     # flat ground (sh ~0.6) keeps its colour; slopes lit and shaded
Image.fromarray(np.flipud(rgb).astype(np.uint8)).save(os.path.join(out, "hillshade.png"))
# satellite: pixel -> crop (affine) -> game
sat = None
if name == "tdf_losalamos" and os.path.exists(os.path.join(R, "work/los_alamos/lab_floors_user.png")):   # Los Alamos only (21 Nov: it was copied into Chattanooga)
    A = np.array(json.load(open(os.path.join(R, "work/los_alamos/lab_floors_affine.json"))))
    shutil.copyfile(os.path.join(R, "work/los_alamos/lab_floors_user.png"), os.path.join(out, "satellite.png"))
    # game x = s*(a00 px + a10 py + a20 - x0); game y = s*(rS - (a01 px + a11 py + a21))
    sat = dict(src="sat/lab_floors_user.png", name="lab area (user screenshot)", m=[s * A[0][0], s * A[1][0], -s * A[0][1], -s * A[1][1]], t=[s * (A[2][0] - x0), s * (rS - A[2][1])], opacity=0.75, visible=True)
    os.makedirs(os.path.join(out, "sat"), exist_ok=True); shutil.copyfile(os.path.join(out, "satellite.png"), os.path.join(out, "sat", "lab_floors_user.png"))
    if not os.path.exists(os.path.join(out, "sat.json")): json.dump([sat], open(os.path.join(out, "sat.json"), "w"), indent=1)   # the user's alignments are kept
# catalogue: every type with a thumbnail or a size, its labels and its footprint (model bounds, placement space)
OFFS = json.load(open(os.path.join(R, "tools/data/catalogue/footprint_offsets.json")))
lab = json.load(open(os.path.join(R, "tools/data/catalogue/labels_auto.json"))); lab.update(json.load(open(os.path.join(R, "tools/data/catalogue/labels.json"))))
att = json.load(open(os.path.join(R, "tools/data/catalogue/attributes.json")))
excl = set(json.load(open(os.path.join(R, "tools/data/catalogue/excluded_legion_only.json"))))
for f in ("excluded_dlc.json",):
    try: excl |= set(json.load(open(os.path.join(R, "tools", "data", "catalogue", f))))
    except Exception: pass
cat = json.load(open(os.path.join(R, "tools/data/catalogue/catalogue.json")))
types = {}
for c in cat:
    t = c["type"]; o = OFFS.get(t); l = lab.get(t, {})
    if not isinstance(o, list) or t in excl or l.get("do_not_use"): continue
    a = att.get(t, {})
    types[t] = dict(fp=[round(v, 2) for v in o], name=l.get("name", ""), role=l.get("role", c.get("category", "")), cond=l.get("condition", ""),
                    kit=l.get("kit", ""), modular=bool(l.get("modular")), notes=l.get("notes", ""), floors=a.get("floors"),
                    h=(c.get("bbox_m") or [0, 0, a.get("height_m") or 0])[2], thumb=t if c.get("thumb") else "")
for t, o in OFFS.items():                                             # anything else placed in the layout still needs a footprint
    if isinstance(o, list) and t not in types and t not in excl: types[t] = dict(fp=[round(v, 2) for v in o], name="", role="other", thumb="")   # every type: decor and props too
SH = json.load(open(os.path.join(R, "tools/data/catalogue/model_shapes.json"))) if os.path.exists(os.path.join(R, "tools/data/catalogue/model_shapes.json")) else {}
for t_, v_ in types.items():                                          # outlines: whole profile, ground contact, doors (placement space)
    sh_ = SH.get(t_)
    if sh_: v_.update(prof=sh_["profile"], grd=sh_["ground"] if sh_["ground"] != sh_["profile"] else None, ent=sh_["entries"])
g2 = lambda x, r: [round((x - x0) * s, 1), round((rS - r) * s, 1)]
guide = []
for fj in cfg.get("guide_outlines", []):
    for f in json.load(open(os.path.join(R, fj)))["features"]:
        if f.get("closed") and "building" in f["tags"] and len(f["pts"]) >= 3: guide.append([g2(*p) for p in f["pts"]])
pc = cfg["play_crop"]; a_, b_ = g2(pc[0], pc[1]), g2(pc[2], pc[3])
data = dict(roadClasses=json.load(open(os.path.join(HERE, "road_classes.json"))), bridge=dict(type=cfg["bridge"]["chain"]["type"], pitch=cfg["bridge"]["chain"]["pitch_m"], width=18.0) if cfg.get("bridge", {}).get("chain") else None, map=dict(name=name, size=S, play=[min(a_[0], b_[0]), min(a_[1], b_[1]), max(a_[0], b_[0]), max(a_[1], b_[1])]), sat=sat, types=types, guide=guide)
open(os.path.join(out, "data.js"), "w").write("window.DATA=" + json.dumps(data, separators=(",", ":")) + ";\n")
shutil.copyfile(os.path.join(HERE, "editor.html"), os.path.join(out, "index.html"))
print(f"editor -> {out}: {len(types)} types, {len(guide)} guide outlines, satellite {'yes' if sat else 'no'}")
