"""custom.py <config.json> <layout.json> <build dir> <tools/data> - one Custom configuration's map files (📄5.2g §6, user 12 Dec 21:23).

A Custom configuration is its own thing: no mode slots, no template script. Writes into <build dir>, under the configuration's own
name (stem): <stem>.zones.swp (every zone of the map under its own name: a stock zone record of the same kind and shape, placed,
sized and turned as the editor's zone), <stem>.set (Skirmish only: the Domination .set with the configuration's own settings
merged in), an empty <stem>.units.swp when it has no units, the minimaps and <stem>.zones.json. The script (<stem>.swt) is
compiled by the export from the configuration's script file (project_ops, script/compile.py).
config.json: {stem, base, plays_as: uprising | skirmish, zones: [{name, kind, shape, xy, yaw, size | r, letter?}], set: {...}?,
custom_minimap?}"""
import sys, os, json, math, copy, re
import numpy as np
from scipy import ndimage as ndi
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path += [HERE, os.path.dirname(HERE)]
import scene, landio, swsio as S, minimap
cfg_p, lay_p, build, data = sys.argv[1:5]
C = json.load(open(cfg_p, encoding="utf-8")); base = C["base"]; name = C["stem"]
say = lambda *a: print(*a, flush=True)
_, hm, H = landio.read_height(open(os.path.join(build, base + ".land"), "rb").read()); H = H.astype(np.float64); N = H.shape[0]
lim = np.frombuffer(open(os.path.join(build, base + ".limits"), "rb").read(), "<f4")
zat = lambda x, y: float(ndi.map_coordinates(H, [[min(max(y, 0), N - 1)], [min(max(x, 0), N - 1)]], order=1)[0])
quat = lambda deg: [math.sin(-math.radians(deg) / 2), 0.0, 0.0, math.cos(-math.radians(deg) / 2)]

# one stock record per shape (rectangle, circle) and kind: a skirmish takes the base game's Domination records first, a sector
# battle Uprising's; the shape decides the record, the kind and the on/off state are then set on it
proto = {}
order = ["domination", "uprising"] if C.get("plays_as") == "skirmish" else ["uprising", "domination"]
for d in order:
    for f in sorted(os.listdir(os.path.join(data, d))):
        if not f.endswith(".zones.swp"): continue
        _, R = S.read(os.path.join(data, d, f))
        for r in R:
            k = (str(S.get(r, "type")), "circle" if S.get(r, "radius") is not None else "rect")
            proto.setdefault(k, r); proto.setdefault(("*", k[1]), r)
def pick(kind, shape):
    p = proto.get((kind, shape)) or proto.get(("passive", shape)) or proto.get(("*", shape))
    if p is None: raise SystemExit("no stock zone record to copy for a " + shape)
    return p
recs, used = [], {}
letters = 0
import random
rng = random.Random(name)                                            # new zones' own ids (squad_id, trailer_link_id), the same on every export
taken = {S.get(z_, k) for z_ in [z.get("record") for z in C["zones"] if z.get("record")] for k in ("squad_id", "trailer_link_id")}
def new_id():
    while True:
        v = rng.randrange(1 << 24, 1 << 31)
        if v not in taken: taken.add(v); return v
def near(a, b, t): return a is not None and b is not None and all(abs(x - y) <= t for x, y in zip(a if isinstance(a, list) else [a], b if isinstance(b, list) else [b]))
for z in C["zones"]:
    nm = z["name"]
    if z.get("record"):                                              # a stock zone: its own record, changed only where the map maker edited it
        q = copy.deepcopy(z["record"]); S.set_(q, "spawnName", name, 2)
        pos = S.get(q, "position")
        if not near(pos[:2], z["xy"], 0.05): S.set_(q, "position", [float(z["xy"][0]), float(z["xy"][1]), zat(*z["xy"])], 5)
        o = S.get(q, "orientation") or [0, 0, 0, 1]; yaw = math.degrees(-2 * math.atan2(o[0], o[3])) % 360
        if abs(((yaw - (z.get("yaw") or 0)) + 180) % 360 - 180) > 0.06: S.set_(q, "orientation", quat(z.get("yaw") or 0), 7)
        if z.get("r") is not None and S.get(q, "radius") is not None and not near(S.get(q, "radius"), z["r"], 0.06): S.set_(q, "radius", float(z["r"]), 1)
        if z.get("size") and S.get(q, "size.x") is not None and not near([S.get(q, "size.x"), S.get(q, "size.y")], z["size"], 0.06):
            S.set_(q, "size.x", float(z["size"][0]), 1); S.set_(q, "size.y", float(z["size"][1]), 1)
        if z.get("kind") and S.get(q, "type") != z["kind"]: S.set_(q, "type", z["kind"], 2)
        if z.get("active") and S.get(q, "active") != z["active"]: S.set_(q, "active", z["active"], 2)
        if S.get(q, "name") != nm: S.set_(q, "name", nm, 2)
        recs.append(q); continue
    p = pick(z.get("kind") or "passive", z.get("shape") or "rect")
    q = copy.deepcopy(p); S.set_(q, "name", nm, 2); S.set_(q, "spawnName", name, 2)
    S.set_(q, "squad_id", new_id()); S.set_(q, "trailer_link_id", new_id())
    if S.get(q, "tractor_link_id") is not None: S.set_(q, "tractor_link_id", 0)
    S.set_(q, "position", [float(z["xy"][0]), float(z["xy"][1]), zat(*z["xy"])], 5); S.set_(q, "orientation", quat(z.get("yaw") or 0), 7)
    S.set_(q, "type", z.get("kind") or "passive", 2)
    S.set_(q, "active", z.get("active") or ("active" if z.get("kind") in ("control", "attack") else "deactive"), 2)
    if z.get("kind") != "control": q[:] = [f for f in q if f[0] not in ("control_name", "priority")]
    if S.get(q, "radius") is not None: S.set_(q, "radius", float(z.get("r") or ((z.get("size") or [20])[0] / 2)), 1)
    if S.get(q, "size.x") is not None:
        sz = z.get("size") or [2 * (z.get("r") or 10)] * 2; S.set_(q, "size.x", float(sz[0]), 1); S.set_(q, "size.y", float(sz[1]), 1)
    if S.get(q, "control_name") is not None and (z.get("kind") == "control"):
        letters += 1; S.set_(q, "control_name", z.get("letter") or chr(64 + letters)); S.set_(q, "priority", letters)
    recs.append(q)
S.write(os.path.join(build, name + ".zones.swp"), recs)
json.dump({S.get(r, "name"): [round(v, 1) for v in S.get(r, "position")] for r in recs}, open(os.path.join(build, name + ".zones.json"), "w"), indent=0)
say(f"zones: {len(recs)} under their own names")

if C.get("plays_as") == "skirmish" and C.get("set_file") and not C.get("set"):     # a stock map's own .set, as it was (its game type, e.g. Assault)
    import shutil; shutil.copyfile(C["set_file"], os.path.join(build, name + ".set")); say("settings: the stock map's own .set")
elif C.get("plays_as") == "skirmish":                                # the skirmish menu lists .set files (📄5.2f 3b)
    raw = open(C.get("set_file") or os.path.join(data, "domination", "skirmish_11.set"), encoding="utf-8").read()
    st = json.loads(raw)
    def merge(a, b):
        for k, v in b.items(): a[k] = merge(a.get(k, {}), v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
        return a
    if C.get("set"): st = merge(st, C["set"])
    open(os.path.join(build, name + ".set"), "w", encoding="utf-8", newline="\r\n").write(json.dumps(st, indent="\t", ensure_ascii=False) + "\n")
    say("settings: " + name + ".set")
if not os.path.exists(os.path.join(build, name + ".units.swp")):
    S.write(os.path.join(build, name + ".units.swp"), [])

# minimaps: drawn ground (or the user's picture), the zones as marks
mm = os.path.join(data, "domination"); _dds = next(os.path.join(mm, f) for f in sorted(os.listdir(mm)) if f.endswith(".dds"))
COL = {"spawn": (60, 190, 200, 255), "control": (228, 228, 228, 255), "escort": (255, 209, 102, 255)}
marks = [(z["xy"], COL[z["kind"]]) for z in C["zones"] if z.get("kind") in COL]
if C.get("minimap", True): minimap.make(build, base, name, scene.load(lay_p), H, lim, _dds, marks, C.get("custom_minimap"), say, edge=C.get("minimap_edge", True))
else: say("minimaps: not drawn (the stock ones stay)")
