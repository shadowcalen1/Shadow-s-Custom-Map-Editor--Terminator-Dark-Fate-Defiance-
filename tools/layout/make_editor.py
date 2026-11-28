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
Image.fromarray(np.flipud(np.stack([sh * 205, sh * 190, sh * 160], -1)).astype(np.uint8)).save(os.path.join(out, "hillshade.png"))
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
