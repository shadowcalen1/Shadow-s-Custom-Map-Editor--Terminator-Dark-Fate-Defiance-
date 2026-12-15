"""project_ops.py - Export, Save project as, Import map data and the bake status for the new editor (📄5.2f milestone 2).
Used by editor_api.py. Paths in project.json are relative to the map folder unless absolute.

Export runs the documented pipeline (📄5.2c phase C, steps 4-8) as one job: grade -> export -> grass -> gameplay -> placeholder
.path -> deploy. Builds are numbered on from the folder's highest build_vNN. The placeholder .path (📄2b: any .path of the
same terrain size stops the detail_29 crash before the first bake) is only added when the mod folder has no .path, so a baked
one is never overwritten (deploy copies every file of the build). Never writes to a Steam install."""
import zlib, os, re, json, glob, shutil, hashlib, struct, time, math, collections
HERE = os.path.dirname(os.path.abspath(__file__)); MB = os.path.abspath(os.path.join(HERE, "..", ".."))
DATA = os.path.join(MB, "tools", "data")      # shipped data, built by make_data.py (27 Nov): the editor reads no development folders
import sys
sys.path.insert(0, os.path.join(MB, "tools")); sys.path.insert(0, os.path.join(MB, "tools", "layout")); sys.path.insert(0, HERE)
import paths                                   # the user's files (projects, cache, settings) live apart from the program (paths.py)

def sha(p, n=None):
    if not os.path.exists(p): return None
    h = hashlib.sha1()
    with open(p, "rb") as f: h.update(f.read() if n is None else f.read(n))
    return h.hexdigest()
def rel(root, p): return p if os.path.isabs(p) else os.path.join(root, p)

def map_config(root, P):
    if P.get("map"): return rel(root, P["map"])
    t = os.path.join(root, "editor", "tools.json")
    if os.path.exists(t):
        m = json.load(open(t, encoding="utf-8")).get("map")
        if m and os.path.exists(os.path.join(root, m)): return os.path.join(root, m)
    c = [f for f in glob.glob(os.path.join(root, "*_map.json")) if os.path.basename(f).count(".") == 1]
    return c[0] if c else None
def gameplay_file(root, P):
    if P.get("gameplay"): return rel(root, P["gameplay"])
    c = glob.glob(os.path.join(root, "*_gameplay.json")); return c[0] if c else None
def maps_json_entry(root):
    f = os.path.join(MB, "tools", "mcp", "maps.json")
    if not os.path.exists(f): return {}
    for k, v in json.load(open(f, encoding="utf-8")).items():
        if os.path.normpath(os.path.join(MB, v.get("folder", ""))) == os.path.normpath(root): return v
    return {}
def mod_spawns(root, P):
    m = P.get("mod_spawns") or maps_json_entry(root).get("mod_spawns")
    try: return spawns_dir(m, P.get("game_name"))[0] if m else None
    except ValueError: return m
def spawns_dir(p, game_name):
    """where a map's files go for a chosen folder (user, 26 Nov: an export into the game's mods folder itself left loose files):
    the mods folder -> a new mod named after the map; a mod folder -> its basis/spawns; basis -> spawns. Returns (spawns, note)."""
    p = os.path.normpath(p.strip().strip('"')); b = os.path.basename(p).lower(); parent = os.path.basename(os.path.dirname(p)).lower()
    if "steamapps/workshop/" in p.lower().replace("\\", "/"):          # a subscribed Workshop copy: Steam replaces it on every update (27 Nov)
        raise ValueError("That is a Steam Workshop download: Steam replaces it on every update, so anything exported there would be lost. Export into a mod in the game's mods folder instead.")
    if b == "mods": return os.path.join(p, game_name or "my_map", "basis", "spawns"), f"a new mod {game_name} in the mods folder"
    if b == "spawns" and parent == "basis": return p, ""
    if b == "basis": return os.path.join(p, "spawns"), ""
    if parent == "mods": return os.path.join(p, "basis", "spawns"), ""
    raise ValueError("Choose a mod folder inside the game's mods folder (or the mods folder itself, for a new mod named after this map).")
def mod_root(spawns): return os.path.dirname(os.path.dirname(spawns))
def dds_write(path, rgba):
    """uncompressed 32-bit DDS with a full mip chain, as the game's example mod icon (1920 x 1080, 11 levels)"""
    import numpy as np
    from PIL import Image
    h, w = rgba.shape[:2]; levels = []; im = Image.fromarray(rgba.astype(np.uint8), "RGBA")
    while True:
        levels.append(np.array(im)[..., [2, 1, 0, 3]].tobytes())
        if im.size == (1, 1): break
        im = im.resize((max(1, im.size[0] // 2), max(1, im.size[1] // 2)), Image.LANCZOS)
    hdr = struct.pack("<4s7I44x8I5I", b"DDS ", 124, 0x2100F, h, w, w * 4, 1, len(levels), 32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000, 0x401008, 0, 0, 0, 0)
    open(path, "wb").write(hdr + b"".join(levels))
def set_tdfmm(mr, on):
    """TDF Mod Manager support (📄5.3a §3, user 2 Dec 20:52): the mod's text table (a full copy of the stock one plus the map's rows)
    is merged instead of replacing every other mod's, so two map mods keep both maps' names. Only that key of mod.json's "tdfmm"
    block is set or removed; every other key is kept (Workshop rule: change mod.json key by key)."""
    f = os.path.join(mr, "mod.json")
    if not os.path.exists(f): return "no mod.json: Mod Manager support not set"
    d = json.load(open(f, encoding="utf-8")); t = d.get("tdfmm") if isinstance(d.get("tdfmm"), dict) else None; key = "locale/strres.xml"
    if on:
        t = dict(t or {}); fl = dict(t.get("files") or {}); fl[key] = "merge"; t["files"] = fl; d["tdfmm"] = t
    elif t and (t.get("files") or {}).get(key) == "merge":
        fl = dict(t["files"]); fl.pop(key); t = dict(t)
        if fl: t["files"] = fl
        else: t.pop("files", None)
        if t: d["tdfmm"] = t
        else: d.pop("tdfmm")
    else: return "Mod Manager support: off"
    tmp = f + ".tmp"; json.dump(d, open(tmp, "w", encoding="utf-8"), indent=4, ensure_ascii=False); os.replace(tmp, f)
    return "Mod Manager support: " + ("the text table merges (mod.json tdfmm.files)" if on else "removed from mod.json")
def ensure_mod(root, P, spawns):
    """a mod the game lists needs mod.json (📄2, the game's mods/README.txt); written once, with an icon, if the mod has none.
    Rules from the Workshop publisher (27 Nov): never rewrite an existing mod.json wholesale (to change it, read it, change only
    the editor's own keys and keep every other key, in any order: the publisher re-sorts them); never carry its `workshop` block
    into a new or copied mod (publishing the copy would overwrite the original item)."""
    mr = mod_root(spawns); os.makedirs(spawns, exist_ok=True); out = []
    if not os.path.exists(os.path.join(mr, "mod.json")):
        title = P.get("title") or (P.get("game_name") or "map").replace("tdf_", "").replace("_", " ").title()
        json.dump({"name": title, "description": f"{title}: a map made with the map editor.", "icon": "basis/mod_icon.dds"}, open(os.path.join(mr, "mod.json"), "w", encoding="utf-8"), indent=4)
        out.append(f"new mod {os.path.basename(mr)}: mod.json written (name '{title}')")
    ic = os.path.join(mr, "basis", "mod_icon.dds")
    if not os.path.exists(ic):
        try:
            import numpy as np
            from PIL import Image
            im = Image.open(os.path.join(root, "editor", "hillshade.png")).convert("RGB"); W_, H_ = im.size; ch = int(W_ * 9 / 16)
            im = im.crop((0, (H_ - ch) // 2, W_, (H_ - ch) // 2 + ch)).resize((1920, 1080))
            a = np.dstack([np.array(im), np.full((1080, 1920), 255, np.uint8)]); dds_write(ic, a); out.append("mod icon made from the map's terrain")
        except Exception as e: out.append(f"no mod icon ({e})")
    return "; ".join(out) or f"mod {os.path.basename(mr)} already set up"
def steam_path(p): return p and ("steamapps" in p.lower().replace("\\", "/"))
def grade_mode(P):
    tb = P.get("terrain_build") or ""
    return P.get("grade_mode") or ("islandgen" if tb.endswith("ig") or tb.startswith("build_hm") else "dem")
def next_version(root):
    n = 0
    for d in glob.glob(os.path.join(root, "build_v*")):
        m = re.match(r"build_v(\d+)", os.path.basename(d)); n = max(n, int(m.group(1))) if m else n
    return n + 1
def land_size(p):
    d = open(p, "rb").read(64); h = d.find(b"HEAD"); return struct.unpack_from("<I", d, h + 4)[0]
def play_of(p):
    """the play rectangle in a .limits file (📄2e), rounded to metres"""
    if not os.path.exists(p): return None
    return [round(v) for v in struct.unpack_from("<16f", open(p, "rb").read())[1:5]]
def hght_sha(p):
    if not os.path.exists(p): return None
    # the height values, not the compressed bytes: the official editor re-compresses HGHT when it saves (26 Nov)
    d = open(p, "rb").read(); i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]; return "v2:" + hashlib.sha1(zlib.decompress(d[i + 8:i + 8 + n])).hexdigest()
def placeholder_source(size):
    """old exports copied a stock .path; exports now generate one (pathgen.py), so nothing is looked up"""
    return None
GPDEFS_P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gpdefs.json")
def gpdefs(): return json.load(open(GPDEFS_P, encoding="utf-8"))
TEMPLATES = {1: "skirmish_05a_1vs1", 5: "skirmish_11", 9: "skirmish_10"}      # Domination template by capture-point count (tools/data/domination)
TEMPLATES_2V2 = {5: "skirmish_11_2vs2", 9: "skirmish_10_2vs2"}
def dom_template(mode, n):
    """the script a Domination configuration starts from: a stock one with this many points, else the 5-point one rewritten for n
    (gameplay.py, counts.py; 📄5.2f 3g); one point is the capture-and-hold script (1v1 only)"""
    T_ = TEMPLATES_2V2 if mode == "domination_2v2" else TEMPLATES
    return T_.get(n) or (None if n < 2 else T_[5])
SIZES = {"control_m": 100, "attack_radius_m": 60, "spawn_m": [24, 24], "concentrator_r": 10, "heli_r": 4, "arty_r": 9}
SIDES = {"1": {"slots": [1, 4]}, "2": {"slots": [2, 3]}}
def _gp_empty(P):
    return {"version": 2, "doc": "Zones and game mode configurations, made in the map editor (📄5.2f item 3b); gameplay.py writes each Domination configuration",
            "sizes": dict(SIZES), "zones": [], "configs": []}
def gp_migrate(G, P):
    """version 1 (one Domination layer: spawns player1..4_spwn and points) -> version 2 (zones + configurations, user 28 Nov 10:11-11:00)"""
    if not G: return _gp_empty(P)
    if G.get("version") == 2: return G
    N = _gp_empty(P); N["sizes"] = G.get("sizes") or dict(SIZES); sl = {}
    for k, v in sorted(G.get("spawns", {}).items()):
        n = int(k[6]); zid = f"z{len(N['zones']) + 1}"
        N["zones"].append(dict(id=zid, type="player_start", name=f"Start {n}", xy=v["xy"], size=v.get("size"), yaw_deg=v.get("yaw_deg"))); sl[f"p{n}"] = zid
    pts = []
    for i, q in enumerate(G.get("points", [])):
        zid = f"z{len(N['zones']) + 1}"; pts.append(zid)
        N["zones"].append(dict(id=zid, type="capture_point", name=q.get("label") or f"Point {chr(65 + i)}", xy=q["xy"], size=q.get("size"), yaw_deg=q.get("yaw_deg")))
    if pts: sl["points"] = pts
    if N["zones"]:
        N["configs"].append(dict(id="c1", mode="domination_1v1", name=(P.get("title") or "Domination"), stem=P.get("game_name"), slots=sl, title=P.get("title") or "", description=P.get("description") or ""))
    return N
def gameplay_get(root, P):
    gp = gameplay_file(root, P)
    G = json.load(open(gp, encoding="utf-8")) if gp and os.path.exists(gp) else None
    return gp_migrate(G, P)
def _slug(s): return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")[:24] or "cfg"
def gameplay_put(root, P, G):
    gp = gameplay_file(root, P) or os.path.join(root, (P.get("game_name") or "map") + "_gameplay.json")
    G = gp_migrate(dict(G), P); G.setdefault("sizes", dict(SIZES))
    base = P.get("game_name") or "map"; used = set()
    for c in G.get("configs", []):                  # every configuration exports as its own file set (stem): fixed once given
        st = c.get("stem")
        if not st or st in used:
            st = base if base not in used and not any(x.get("stem") == base for x in G["configs"] if x is not c) and DEF_MODES().get(c.get("mode"), {}).get("family") == "skirmish" else base + "_" + _slug(c.get("name"))
            k = 2
            while st in used: st = f"{base}_{_slug(c.get('name'))}_{k}"; k += 1
            c["stem"] = st
        used.add(st)
    if os.path.exists(gp):
        hist = os.path.join(root, "layout_history"); os.makedirs(hist, exist_ok=True); shutil.copyfile(gp, os.path.join(hist, time.strftime("%Y%m%d_%H%M%S") + "_" + os.path.basename(gp)))
    tmp = gp + ".tmp"; json.dump(G, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, gp)
    return os.path.basename(gp)
def DEF_MODES(): return gpdefs()["modes"]
def _slots_of(M, c):
    """the slots a configuration must fill: its mode's slots, plus those of optional parts switched on"""
    out = list(M.get("slots", []))
    for g in M.get("optional", []):
        if (c.get("opt") or {}).get(g["key"], g.get("on", False)): out += g["slots"]
    return out
def cfg_needs(G, c):
    D = gpdefs(); M = D["modes"].get(c.get("mode"))
    if not M: return ["an unknown game mode"]
    Z = {z["id"]: z for z in G.get("zones", [])}; S_ = c.get("slots") or {}; need = []
    ok = lambda zid, s: str(zid).startswith("b:") if s.get("pick") else (zid in Z and (s.get("type") is None or Z[zid]["type"] == s["type"]))
    for s in _slots_of(M, c):
        if s.get("auto"): continue                                           # placed by the export when left empty (or with Auto)
        v = S_.get(s["key"])
        if "list" in s:
            v = [x for x in (v or []) if x]; L_ = s["list"]
            if "allowed" in L_ and len(v) not in L_["allowed"]: need.append(f"{s['label']}: {' or '.join(map(str, L_['allowed']))} (has {len(v)})")
            elif len(v) < L_.get("min", 0): need.append(f"{s['label']}: at least {L_['min']} (has {len(v)})")
            elif len(v) > L_.get("max", 999): need.append(f"{s['label']}: at most {L_['max']} (has {len(v)})")
            bad = [x for x in v if not ok(x, s)]
            if bad: need.append(f"{s['label']}: {len(bad)} filled with a missing zone")
        elif "count" in s:
            v = list(v or []) + [None] * s["count"]; n = sum(1 for x in v[:s["count"]] if x and ok(x, s))
            if n < s["count"]: need.append(f"{s['label']}: {n} of {s['count']}")
        elif not (v and ok(v, s)): need.append(s["label"])
    if c.get("mode") == "up_convoy":
        nr, nc = len([x for x in S_.get("route") or [] if x]), len([x for x in S_.get("checkpoints") or [] if x])
        if nc and nr != nc + 1: need.append(f"Route stops: one more than the checkpoints ({nc + 1}, has {nr})")
    return need
def modes(root, P):
    G = gameplay_get(root, P); D = gpdefs(); out = []
    for c in G.get("configs", []):
        M = D["modes"].get(c.get("mode"), {}); need = cfg_needs(G, c)
        if not need and not M.get("export"): need = ["its export comes in the next step"]
        fam = M.get("family")
        if c.get("mode") == "custom": fam = c.get("plays_as") if c.get("plays_as") in ("skirmish", "campaign") else "uprising"     # plays as (📄5.2g §6)
        out.append(dict(key=c["id"], name=c.get("name") or M.get("name"), mode=c.get("mode"), mode_name=M.get("name"), family=fam, stem=c.get("stem"),
                        ready=not need, needs="; ".join(need), later=not M.get("export")))
    return out
def stock_origin(root, P):
    """(stock map name, its folder: base | Resistance | Legion | Canada) for a project made from a stock map, else (None, None)"""
    s = P.get("stock") or {}
    if s.get("name"): return s["name"], s.get("source") or "base"
    L = P.get("lighting") or {}                                       # made before 13 Dec 20:40: the import set the lighting and kept the script
    if L.get("name") and os.path.exists(os.path.join(root, (P.get("game_name") or "map") + "_stock.swt")): return L["name"], L.get("source") or "base"
    return None, None
def stock_role(name, source):
    """what a stock map is in the game: a skirmish map, an Uprising sector battle, or a campaign mission (user, 13 Dec 20:23)"""
    if name.startswith("skirmish"): return "skirmish"
    if source == "Resistance" and re.match(r"dlc2_\d+_", name): return "uprising"
    return "campaign"
def is_sector(c):
    """a configuration that plays as an Uprising sector battle: the Uprising modes, and Custom ones set to play as one"""
    return c.get("mode") in UP_TEMPLATES or (c.get("mode") == "custom" and (c.get("plays_as") or "uprising") == "uprising")
UP_TEMPLATES = {"up_capture": "dlc2_3_capture", "up_elimination": "dlc2_2_total_elimination", "up_domination": "dlc2_5_domination", "up_convoy": "dlc2_19_elimination"}
_STOCK = {"start": lambda i: f"spawn_{i + 1}", "ally": lambda i: f"spawn_{i + 1}_ally", "pullout": lambda i: f"evac_{i + 1}", "escape": lambda i: f"retreat_{i + 1}",
          "gather": lambda i: f"concentrator_{i + 1}", "point": lambda i: "point1", "points": lambda i: f"point{i + 1}", "supply": lambda i: f"supply_{i // 4 + 1}_base_{i % 4 + 1}",
          "tech_start": lambda i: f"spawn_{i + 1}_tech", "tech": lambda i: f"tech_{i // 3 + 1}_{i % 3 + 1}", "mar_entry": lambda i: f"mar_spawn_{i + 1}",
          "mar_stop": lambda i: f"mar_go_{i // 4 + 1}_{i % 4 + 1}", "patrol": lambda i: f"patrol_{i + 1}", "civ": lambda i: f"civ_{i + 1}", "civ_entry": lambda i: "civ_come",
          "civ_supply": lambda i: "civ_supply", "civ_fuel": lambda i: "civ_fuel", "enc_check": lambda i: "enc_1_check", "route": lambda i: f"way_{i + 1}",
          "checkpoints": lambda i: f"zone_{i + 1}", "ambush": lambda i: f"ambush_{i + 1}", "exit": lambda i: "exit", "convoy": lambda i: f"convoy_{i + 1}", "enc_building": lambda i: "enc_building", "start_area": lambda i: f"spawn_{i + 1}_zone"}
_COUNT_FMT = {"gather": "concentrator_{}", "patrol": "patrol_{}", "civ": "civ_{}", "points": "point{}", "ambush": "ambush_{}"}
def up_cfg(G, c, P, layout):
    """an Uprising configuration as uprising.py's input: the template sector's names for every filled slot, the unit spots,
    the picked building, and the names of switched-off parts (cut from the script)"""
    D = gpdefs(); M = D["modes"][c["mode"]]; Z = {z["id"]: z for z in G["zones"]}; S_ = c.get("slots") or {}
    out = dict(template=UP_TEMPLATES[c["mode"]], stem=c["stem"], base=P.get("game_name"), zones=[], spots=[], building={}, cut=[], gather=6)
    def zrec(nm, z):
        r = dict(name=nm, xy=z["xy"], yaw=z.get("yaw_deg") or 0)
        if (z.get("shape") or D["zone_types"].get(z["type"], {}).get("shape")) == "circle": r["r"] = z.get("r") or D["zone_types"][z["type"]]["size"][0]
        else: r["size"] = z.get("size") or D["zone_types"].get(z["type"], {}).get("size")
        return r
    L = json.load(open(layout, encoding="utf-8")); B = {b["id"]: b for b in L.get("buildings", [])}
    for s in _slots_of(M, c):
        v = S_.get(s["key"]); vals = v if isinstance(v, list) else [v]
        for i, x in enumerate(vals):
            if not x: continue
            nm = _STOCK[s["key"]](i)
            if str(x).startswith("b:"):
                b = B.get(x[2:])
                if b: out["building"][nm] = [b["x"], b["y"]]
                continue
            z = Z.get(x)
            if not z: continue
            out["zones"].append(zrec(nm, z))
            if s["key"] == "start":                                   # its unit spots: spawn_N_placement_M
                t = math.radians(z.get("yaw_deg") or 0); co, si = math.cos(t), math.sin(t)
                sp = z.get("spots")
                if sp is None:                                       # the editor's default ring (core.js defSpots)
                    sz = z.get("size") or D["zone_types"]["sector_start"]["size"]; R = max(sz) / 2 + 10
                    sp = [[round(-math.cos(math.pi * (0.1 + 0.8 * j / 7)) * R), round(math.sin(math.pi * (0.1 + 0.8 * j / 7)) * R)] for j in range(8)]
                for j, (lx, ly) in enumerate(sp):
                    out["spots"].append(dict(name=f"spawn_{i + 1}_placement_{j + 1}", xy=[z["xy"][0] + lx * co - ly * si, z["xy"][1] + lx * si + ly * co]))
    for g in M.get("optional", []):
        if optOn(c, g): continue
        for s in g["slots"]:
            n = s.get("count") or max(len(S_.get(s["key"]) or []), 12 if "list" in s else 1)     # a list: every name the template could have
            out["cut"] += [_STOCK[s["key"]](i) for i in range(n)]
        if g["key"] == "patrols": out["patrols"] = False
    if c["mode"] == "up_convoy": out["checkpoints"] = len([x for x in S_.get("checkpoints") or [] if x])
    out["counts"] = {}                                                # slots that grow: how many, for the script (uprising.py -> counts.py)
    for s in _slots_of(M, c):
        if "list" in s and s["key"] in _COUNT_FMT:
            k = len([x for x in S_.get(s["key"]) or [] if x]) or (s["list"].get("auto") if s.get("auto") else 0)
            if k: out["counts"][s["key"]] = k
    out["gather"] = out["counts"].get("gather", 6); out["patrol_n"] = out["counts"].get("patrol", 6); out["ambush_n"] = out["counts"].get("ambush", 8)
    out["cut"] += [f"abandon_{i}" for i in range(1, 10)] + [f"xpl_{i}" for i in range(1, 10)]     # abandoned vehicles: with the later units stamp
    return out
def optOn(c, g): return (c.get("opt") or {}).get(g["key"], g.get("on", False))
def dom_v1(G, c):
    """a Domination configuration as gameplay.py's version-1 file"""
    Z = {z["id"]: z for z in G["zones"]}; S_ = c["slots"]; pts = [Z[x] for x in S_.get("points", []) if x in Z]
    T_ = dom_template(c["mode"], len(pts))
    sp = {}
    for n in (1, 2, 3, 4):
        z = Z.get(S_.get(f"p{n}"))
        if z: sp[f"player{n}_spwn"] = dict(xy=z["xy"], size=z.get("size"), yaw_deg=z.get("yaw_deg"))
    return {"template": T_, "mode": c["mode"], "sizes": G.get("sizes") or dict(SIZES), "sides": SIDES, "display_name": c.get("title") or c.get("name"), "spawns": sp,
            "points": [{k: v for k, v in dict(xy=z["xy"], size=z.get("size"), yaw_deg=z.get("yaw_deg"), name=f"point_{i + 1}", letter=chr(65 + i), label=z.get("name")).items() if v is not None} for i, z in enumerate(pts)],
            "heli": {sd: [dict(xy=Z[x]["xy"], r=Z[x].get("r")) for x in S_.get(f"heli{sd}") or [] if x in Z] for sd in ("1", "2")},     # empty: the export places 5
            "arty": {sd: [dict(xy=Z[x]["xy"], r=Z[x].get("r")) for x in S_.get(f"arty{sd}") or [] if x in Z] for sd in ("1", "2")}}

# ---------- units (version 2 step 2, 📄5.2f item 3h): the catalogue (units.py) and each configuration's units in its .units.swp ----------
UNITS_DIR = os.path.join(paths.CACHE, "units")
EXTRA_TEAMS = ["player2", "player3", "player4", "player2_ally"]       # skirmish seats beyond forces.xml (stock skirmish maps use them)
def units_catalogue():
    f = os.path.join(UNITS_DIR, "catalogue.json")
    if not os.path.exists(f): return {"missing": True, "game_dir": prefs_get().get("game_dir")}
    d = json.load(open(f, encoding="utf-8")); have = {t["id"] for t in d["teams"]}
    d["teams"] += [dict(id=t, color="") for t in EXTRA_TEAMS if t not in have]
    # every team its own colour (user, 3 Dec 15:14): the game's own colour where no earlier team has it, else the next free one
    # of a set that stays apart on the map (forces.xml gives player_ally and civilian, and each faction and its ally, the same colour)
    FREE = ["#ff5252", "#448aff", "#ffd740", "#e040fb", "#18ffff", "#ff9100", "#b2ff59", "#f48fb1", "#8c9eff", "#a1887f", "#ffffff", "#00e676", "#ea80fc", "#84ffff", "#ffab40", "#cddc39", "#90a4ae", "#ff80ab", "#69f0ae", "#ffe57f"]
    used = set(); first = ["player", "abandoned", "legion", "movement"]
    for t in sorted(d["teams"], key=lambda t: first.index(t["id"]) if t["id"] in first else len(first)):
        c = (t.get("color") or "").lower()
        if not c or c in used or any(_cdist(c, u) < 60 for u in used): c = next((f for f in FREE if f not in used and all(_cdist(f, u) >= 60 for u in used)), next(f for f in FREE if f not in used))
        t["color"] = c; used.add(c)
    stock = {e["key"] for e in d["units"]}; imported = {}
    for mf in sorted(glob.glob(os.path.join(UNITS_DIR, "mods", "*.json"))):       # imported mods' unit types (units.py build-mod): their own category
        try: m = json.load(open(mf, encoding="utf-8"))
        except Exception: continue
        imported[m.get("made_from")] = len(m.get("units", []))
        d["units"] += [dict(e, faction=f"{e['source']} · {e['faction']}") for e in m.get("units", []) if e["key"] not in stock]
    try: d["mods"] = [dict(x, imported=x["folder"] in imported) for x in units_mods(stock)]
    except Exception as e: d["mods"] = []; d["mods_error"] = str(e)
    return d
_SCAN = {}
def _mods_dir(): pf = prefs_get(); return pf.get("mods_dir") or (os.path.join(pf["game_dir"], "mods") if pf.get("game_dir") else None)
def units_mods(stock_keys):
    """installed mods that add unit types (units.scan_mods), cached until a mod folder changes"""
    pf = prefs_get(); g = pf.get("game_dir"); md = _mods_dir()
    if not g or not md or not os.path.isdir(md): return []
    import units as UN
    stamp = tuple((d, os.path.getmtime(d)) for d in UN.mod_dirs(g, md))
    if _SCAN.get("stamp") != stamp: _SCAN.update(stamp=stamp, mods=UN.scan_mods(g, stock_keys, md))
    return _SCAN["mods"]
def units_import_steps(folder):
    md = _mods_dir(); d = os.path.join(md or "", os.path.basename(folder))
    if not md or not os.path.isdir(d): raise ValueError(f"No mod {folder} in the mods folder.")
    return [["tools/editor2/units.py", "build-mod", prefs_get()["game_dir"], UNITS_DIR, d]]
_OBJ = {}
def mod_object_warnings(layout):
    """installed mods whose object table (buildings.xml) leaves out objects this map uses: with the mod enabled they are missing
    from the map (user, 2 Dec 20:52: a warning). Casual Overhaul's table has 2,708 of the stock 2,802 rows."""
    md = _mods_dir(); g = prefs_get().get("game_dir")
    if not md or not g or not os.path.isdir(md): return []
    import units as UN
    used = {str(b.get("type", "")).strip() for b in json.load(open(layout, encoding="utf-8")).get("buildings", []) if not str(b.get("src", "")).startswith("decor:")}
    out = []
    for d in UN.mod_dirs(g, md):
        f = os.path.join(d, "basis", "scripts", "species", "buildings.xml")
        if not os.path.exists(f): continue
        k = (f, os.path.getmtime(f))
        if k not in _OBJ:
            try: _OBJ[k] = {x.strip() for x in UN.table(open(f, encoding="utf-8", errors="replace").read())}
            except Exception: continue
        have = _OBJ[k]
        if len(have) < 500: continue                                   # a partial table (only added or changed rows) removes nothing
        miss = sorted(t for t in used if t and t not in have)
        if miss: out.append(dict(mod=UN.mod_name(d), folder=os.path.basename(d), missing=miss[:12], n=len(miss)))
    return out
def unit_sources(G, sel=None):
    """the mods the configurations' units come from: more than one is warned about (user, 2 Dec 20:52)"""
    src = set()
    for c in G.get("configs", []):
        if sel is not None and c["id"] not in sel: continue
        src |= {u.get("src") for u in c.get("units") or [] if u.get("src") and u.get("src") != "game"}
    return sorted(src)
def _cdist(a, b):
    p = lambda h: [int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return sum((x - y) ** 2 for x, y in zip(p(a), p(b))) ** 0.5
def units_build_steps():
    g = prefs_get().get("game_dir")
    if not g: raise ValueError("The game folder is not set (File › Preferences): the unit list is read from the game's files.")
    return [["tools/editor2/units.py", "build", g, UNITS_DIR]]
def export_names(G, c):
    """zone id -> the name the zone gets in this configuration's exported map (for a unit's patrol zones)"""
    D = gpdefs(); M = D["modes"].get(c["mode"], {}); S_ = c.get("slots") or {}; out = {}
    for s in _slots_of(M, c):
        v = S_.get(s["key"]); vals = v if isinstance(v, list) else [v]
        for i, x in enumerate(vals):
            if not x or str(x).startswith("b:"): continue
            k = s["key"]
            if c["mode"].startswith("domination"):
                nm = (f"player{k[1]}_spwn" if re.fullmatch(r"p\d", k) else f"point_{i + 1}" if k == "points" else f"{k[:-1]}{k[-1]}_{i + 1}" if re.fullmatch(r"(heli|arty)[12]", k) else None)
            else: nm = _STOCK[k](i) if k in _STOCK else None
            if nm and x not in out: out[x] = nm
    return out
def units_from_stock(upath, G):
    """a stock map's pre-placed units (its .units.swp) as editor units: each keeps its stock records (a squad with its members),
    written back unchanged unless moved or edited (📄6.2a 13 Dec 20:20: without them a stock script's groups do not exist)"""
    import swsio
    _, R = swsio.read(upath); zid = {}
    for z in G.get("zones", []): zid.setdefault(z.get("stock_name") or z.get("name"), z["id"])
    tb_ = lambda r: str(swsio.get(r, "script_id") or "").split("/")[-1].split(".txt")[0]
    heads = {swsio.get(r, "squad_id") for r in R if tb_(r) == "squads"}
    mem = {}
    for i, r in enumerate(R):
        if tb_(r) == "humans" and swsio.get(r, "squad_id") in heads: mem.setdefault(swsio.get(r, "squad_id"), []).append(i)
    out = []
    for i, r in enumerate(R):
        tb = tb_(r)
        if tb == "humans" and swsio.get(r, "squad_id") in heads: continue
        sn = str(swsio.get(r, "script_id")).split("#")[-1]; x, y = swsio.get(r, "position")[:2]; q = swsio.get(r, "orientation") or [0, 0, 0, 1]
        g = lambda k, d="": swsio.get(r, k) if swsio.get(r, k) is not None else d
        p = dict(preset=g("upgrade_preset"), name=g("name"), group=g("group_name"), tags=g("tags"), level=g("level", 0), behavior=g("behavior_mode", "normal"),
                 ai_type=g("ai_type", "script"), patrol_zones=[zid[n] for n in str(g("patrol_zones")).split() if n in zid])
        if tb != "squads": p.update(crew=g("crew"), fuel=g("fuelQuantity", 100.0), ammo=g("ammoQuantity", 100.0), hull_down=g("hull_down") == "true")
        u = dict(id="s%d" % (len(out) + 1), key=f"{tb}:{sn}", xy=[round(x, 2), round(y, 2)], yaw_deg=round(math.degrees(-2 * math.atan2(q[0], q[3])) % 360, 2), team=g("team", "player"), p=p, src="stock")
        idx = [i] + mem.get(swsio.get(r, "squad_id"), [])
        u["stock"] = dict(records=[[list(f) for f in R[k]] for k in idx], order=idx, xy=list(u["xy"]), yaw_deg=u["yaw_deg"], team=u["team"], p=json.loads(json.dumps(p)), key=u["key"])
        out.append(u)
    return out
def _stock_unit_records(u, stem, zat, names, Zn):
    """a unit from the stock map: its own records, changed only where the map maker moved or edited it"""
    import copy as _c, swsio
    st = u["stock"]; R = _c.deepcopy(st["records"]); p = u.get("p") or {}
    dx, dy = u["xy"][0] - st["xy"][0], u["xy"][1] - st["xy"][1]; dyaw = math.radians((u.get("yaw_deg") or 0) - st["yaw_deg"])
    moved = abs(dx) > 0.01 or abs(dy) > 0.01 or abs(dyaw) > 1e-4
    q_ = lambda deg: [math.sin(-math.radians(deg) / 2), 0.0, 0.0, math.cos(-math.radians(deg) / 2)]
    for r in R:
        if swsio.get(r, "spawnName") is not None and swsio.get(r, "spawnName") != stem: swsio.set_(r, "spawnName", stem, 2)   # a record without one stays without
        if moved:
            x, y, z = swsio.get(r, "position"); ox, oy = x - st["xy"][0], y - st["xy"][1]; c, s = math.cos(dyaw), math.sin(dyaw)
            nx, ny = st["xy"][0] + dx + ox * c - oy * s, st["xy"][1] + dy + ox * s + oy * c
            swsio.set_(r, "position", [nx, ny, zat(nx, ny)], 5)
            q = swsio.get(r, "orientation") or [0, 0, 0, 1]; swsio.set_(r, "orientation", q_((math.degrees(-2 * math.atan2(q[0], q[3])) + math.degrees(dyaw)) % 360), 7)
        if u.get("team") != st["team"]: swsio.set_(r, "team", u.get("team") or "player", 2)
    h = R[0]; sp = st["p"]
    for k, f, t in (("name", "name", 2), ("group", "group_name", 2), ("tags", "tags", 2), ("behavior", "behavior_mode", 2), ("ai_type", "ai_type", 2)):
        if p.get(k, "") != sp.get(k, ""): swsio.set_(h, f, p.get(k) or "", t)
    if p.get("level") != sp.get("level"): swsio.set_(h, "level", int(p.get("level") or 0), 0)
    if p.get("patrol_zones") != sp.get("patrol_zones"):
        swsio.set_(h, "patrol_zones", " ".join(names.get(z) or (Zn.get(z) or {}).get("name", "") for z in p.get("patrol_zones") or [] if names.get(z) or Zn.get(z)), 2)
    return R
def _uid(*a): return int(hashlib.sha1("|".join(map(str, a)).encode()).hexdigest()[:8], 16) or 1
def write_units(G, c, build, base, stem):
    """<stem>.units.swp from the configuration's units: vehicles one record each, a squad its record plus one per member
    (standing in rows of three, 2.5 m apart, centred on its point), as the official editor writes them (units.py)"""
    import swsio, landio
    U = c.get("units") or []; cat = units_catalogue(); kept = []; CAT = {e["key"]: e for e in cat.get("units", [])}
    _, hm, H = landio.read_height(open(os.path.join(build, base + ".land"), "rb").read()); N = H.shape[0]
    zat = lambda x, y: float(H[min(max(int(round(y)), 0), N - 1), min(max(int(round(x)), 0), N - 1)])
    q_ = lambda deg: [math.sin(-math.radians(deg) / 2), 0.0, 0.0, math.cos(-math.radians(deg) / 2)]
    names = export_names(G, c); Zn = {z["id"]: z for z in G.get("zones", [])}; recs = []; miss = []
    for n, u in enumerate(U):
        if u.get("stock") and u.get("key") == u["stock"].get("key") and (u.get("p") or {}).get("preset", "") == u["stock"]["p"].get("preset", ""):
            kept.extend(zip(u["stock"].get("order") or [10 ** 6] * len(u["stock"]["records"]), _stock_unit_records(u, stem, zat, names, Zn))); continue
        e = CAT.get(u.get("key")); tb, sn = u["key"].split(":", 1)
        if not e: miss.append(sn)
        p = u.get("p") or {}; x, y = u["xy"]; yaw = float(u.get("yaw_deg") or 0); team = u.get("team") or "player"
        pre = next((q for q in (e or {}).get("presets", []) if q["n"] == p.get("preset")), None) or {}
        pz = " ".join(names.get(z) or (Zn.get(z) or {}).get("name", "") for z in p.get("patrol_zones") or [] if names.get(z) or Zn.get(z))
        sid = _uid(stem, u["id"], "squad")
        common = [["name", 2, p.get("name", "")], ["group_name", 2, p.get("group", "")], ["tags", 2, p.get("tags", "")], ["reserve", 2, "false"],
                  ["level", 0, int(p.get("level") or 0)], ["behavior_mode", 2, p.get("behavior") or "normal"], ["ai_type", 2, p.get("ai_type") or "script"],
                  ["passive_recharge", 2, "false" if p.get("passive_recharge") is False else "true"], ["patrol_zones", 2, pz], ["upgrade_preset", 2, p.get("preset") or ""]]
        tail = lambda: [["orientation", 7, q_(yaw)], ["spawnName", 2, stem], ["team", 2, team], ["tractor_link_id", 0, 0], ["squad_id", 0, sid], ["trailer_link_id", 0, _uid(stem, u["id"], "link")]]
        if tb == "squads":
            trs = p.get("trainings") if p.get("trainings") is not None else [t for t in (pre.get("trainings") or "").split(",") if t]
            up = pre.get("upgrade_id", "")
            if p.get("trainings") is not None:                                # trainings chosen by hand: the preset's own upgrades, then each training's
                own = [t for t in (pre.get("trainings") or "").split(",") if t]
                up = up.replace(_training_up(own), "", 1) if own else up
                up += _training_up(trs)
            r = common + [["character", 2, ""], ["trainings", 2, ",".join(trs)]] + ([["upgrade_items", 2, pre["upgrade_items"]]] if pre.get("upgrade_items") else []) + \
                [["script_id", 2, f"scripts/species/squads.txt#{sn}"], ["upgrade_id", 2, up], ["position", 5, [float(x), float(y), zat(x, y)]], ["base_upgrade_id", 2, up]] + tail()
            recs.append(r)
            mem = [h for h, k in ((e or {}).get("members") or [[sn, 1]]) for _ in range(k)]
            th = math.radians(yaw); co, si = math.cos(th), math.sin(th)
            rows = (len(mem) + 2) // 3
            for j, h in enumerate(mem):
                r_ = j // 3; inrow = min(3, len(mem) - r_ * 3)                 # rows of three across the facing, centred on the unit's point
                lx, ly = 2.5 * ((rows - 1) / 2 - r_), 2.5 * (j % 3 - (inrow - 1) / 2)
                mx, my = x + lx * co - ly * si, y + lx * si + ly * co
                recs.append([["script_id", 2, f"scripts/species/humans.txt#{h}"], ["upgrade_id", 2, ""], ["position", 5, [mx, my, zat(mx, my)]],
                             ["orientation", 7, q_(yaw)], ["spawnName", 2, stem], ["team", 2, team], ["squad_id", 0, sid]])
        else:
            up = pre.get("upgrade_id", "")
            r = common + [["hull_down", 2, "true" if p.get("hull_down") else "false"], ["ammoQuantity", 1, float(p.get("ammo", 100))], ["crew", 2, p.get("crew", "")],
                          ["fuelQuantity", 1, float(p.get("fuel", 100))], ["script_id", 2, f"scripts/species/{tb}.txt#{sn}"], ["upgrade_id", 2, up],
                          ["position", 5, [float(x), float(y), zat(x, y)]], ["inventory", 2, pre.get("inventory", "")], ["base_upgrade_id", 2, up],
                          ["entity_id", 0, _uid(stem, u["id"], "entity")]] + tail()
            recs.append(r)
    recs = [r for _, r in sorted(kept, key=lambda k: k[0])] + recs           # the stock map's units first, in their file's order
    swsio.write(os.path.join(build, stem + ".units.swp"), recs)
    src = sorted({(CAT.get(u["key"]) or {}).get("source", "game") for u in U})
    return f"{stem}.units.swp: {len(U)} units, {len(recs)} records" + (f"; not in the unit list (kept as placed): {', '.join(sorted(set(miss)))}" if miss else "") + (f"; from {', '.join(src)}" if len(src) > 1 else "")
def _training_up(trs):
    """the squad upgrades a list of trainings adds (infantry_training.xml, from the catalogue's game files)"""
    cat = units_catalogue(); T = cat.get("training_upgrades") or {}
    return "".join(f"@scripts/species/squad_upgrades.txt#{u}" for t in trs for u in T.get(t, []))

# ---------- status: what the chips show ----------
def status(root, P):
    name = P.get("game_name"); ms = mod_spawns(root, P); st = dict(mod_spawns=ms, last_export=P.get("last_export"), bake=None)
    if ms and name:
        mp = os.path.join(ms, name + ".path"); ml = os.path.join(ms, name + ".land")
        if not os.path.exists(mp): st["bake"] = "carried" if os.path.exists(os.path.join(root, "baked", name + ".path")) else "none"
        else:
            src = placeholder_source(land_size(ml)) if os.path.exists(ml) else None
            if (P.get("placeholder_sha") and sha(mp) == P["placeholder_sha"]) or (src and sha(mp) == sha(src)): st["bake"] = "placeholder"
            else:
                st["bake"] = "baked"; B = P.get("bake") or {}
                if B.get("path_sha") == sha(mp) and str(B.get("hght", "")).startswith("v2:") and B["hght"] != hght_sha(ml): st["bake"] = "stale"
                if B.get("path_sha") == sha(mp) and B.get("play") and B["play"] != play_of(os.path.join(ms, name + ".limits")): st["bake"] = "stale"   # the play area moved: closed ground changed
                if not B and P.get("last_export") and os.path.getmtime(mp) < P["last_export"].get("t", 0) and P["last_export"].get("heights_changed"): st["bake"] = "stale"
    return st

# ---------- export ----------
class NoModFolder(ValueError): pass
def export_plan(root, layout, P, opts):
    """opts: {kind: "quick" | "final", modes: [...], mod_spawns, title, description}. Returns (steps, info) or raises ValueError.
    Two exports (user, 26 Nov 22:22): Quick has no options and brings the map into the official editor (no game modes);
    Final makes it ready to play: game modes, the map's name and description in the game, and only on a current bake."""
    kind = opts.get("kind") or "final"
    bare = kind == "final" and opts.get("output") == "bare"          # version 2 step 3 (📄5.2f 3i): map files only, into a folder of the user's
    bare_dir = os.path.normpath((opts.get("bare_dir") or "").strip().strip('"')) if bare else None
    if bare:
        if not opts.get("bare_dir") or not os.path.isabs(bare_dir): raise ValueError("Choose the folder the map files go to.")
        if "steamapps/workshop/" in bare_dir.lower().replace("\\", "/"): raise ValueError("That is a Steam Workshop download: Steam replaces it on every update. Choose another folder.")
    name = P.get("game_name"); tb = P.get("terrain_build"); cfg = map_config(root, P); ms = opts.get("mod_spawns") or mod_spawns(root, P)
    if not (name and tb and cfg): raise ValueError("This project is missing its terrain build or map settings (File › Map settings).")
    if not ms: raise NoModFolder("Choose the mod folder to export into.")
    ms, note = spawns_dir(ms, name)
    M = {m["key"]: m for m in modes(root, P)}; sel = [] if kind == "quick" else (opts.get("modes") or [])
    bad = [M[k]["name"] + ": needs " + M[k]["needs"] for k in sel if k in M and not M[k]["ready"]]
    if bad: raise ValueError("Cannot export these modes. " + " · ".join(bad))
    if kind == "final":
        if not sel: raise ValueError("Tick at least one game mode: a final export is for playing.")
        if not (opts.get("title") or "").strip(): raise ValueError("Give the map a name: it is what players see in the game.")
        bk = status(root, dict(P, mod_spawns=ms))["bake"]
        if bk not in ("baked", "carried"):
            raise ValueError({"stale": "The bake is out of date: the terrain or the play area changed after it. Quick export, bake in the official editor, then File › Import map data › Path and physics.",
                              "placeholder": "The map is not baked yet. Quick export, bake it in the official editor (Update path map, then save), then File › Import map data › Path and physics.",
                              "none": "The map is not baked yet. Quick export it first, bake it in the official editor, then import the bake."}.get(bk or "none", "The map is not baked."))
    g = os.path.join(root, "_graded"); out = os.path.join(root, "_export_new"); final = os.path.join(root, "build_export")   # one current export (user, 26 Nov)
    C = json.load(open(cfg, encoding="utf-8")); T = os.path.join(root, tb)
    def start():                                                     # built aside; build_export (what the mod folder holds) is only replaced once deploy succeeded
        if os.path.isdir(out): shutil.rmtree(out)
        return "export started"
    steps = [start]
    gm = grade_mode(P)
    has_roads = any(s_.get("kind") == "road" for s_ in json.load(open(layout, encoding="utf-8")).get("spines", []))   # --shapes needs roads (a new map has none)
    steps.append(["tools/layout/grade.py", layout, T, g] + (["--map", cfg, "--islandgen"] if gm == "islandgen" else ["--base-dem", cfg]) + (["--shapes"] if has_roads else []))
    if json.load(open(layout, encoding="utf-8")).get("cliffs"): steps.append(["tools/layout/cliffs.py", layout, g, name])     # cliffs and walls step the graded ground
    _W = json.load(open(layout, encoding="utf-8")).get("water") or {}
    if _W.get("rivers") or _W.get("lakes"): steps.append(["tools/layout/water.py", layout, g, name])     # rivers and lakes shape the graded ground (water.py)
    steps.append(["tools/layout/export.py", layout, cfg, g, out])
    def _mark():                                                     # the editor's maker's mark in the border heights (tools/layout/mark.py)
        sys.path.insert(0, os.path.join(MB, "tools", "layout")); import mark
        return mark.embed_all(os.path.join(out, name + ".land"))
    steps.append(_mark)
    steps.append(lambda: write_lighting(_P(root), out, name))
    FOL = (json.load(open(layout, encoding="utf-8")).get("foliage") or {}); FD = FOL.get("default") or {}
    tiles = bool(C.get("ground_mix")) or bool(FD.get("grass_tiles"))          # grass on the grass ground (stock rule), else only foliage areas
    if C.get("grass") is not False and (tiles or FOL.get("areas") or (FD.get("preset") or "auto") != "auto"):     # a biome without grass (snow, chalk): none
        gt_ = os.path.join(MB, C["grass_types"]) if C.get("grass_types") else None
        steps.append(["tools/layout/grass.py", out, name, "--layout", layout] + ([] if tiles else ["--no-tiles"]) + (["--types", gt_] if gt_ and os.path.exists(gt_) else []))
    G = gameplay_get(root, P); CF = {c["id"]: c for c in G.get("configs", [])}; cust = os.path.join(root, "minimap_custom.png")
    for cid in sel:                                                  # one file set per configuration (stem), on the same terrain
        c = CF[cid]
        if c["mode"] in ("domination_1v1", "domination_2v2"):
            gpj = os.path.join(root, "_gp_" + c["stem"] + ".json"); json.dump(dom_v1(G, c), open(gpj, "w"), indent=1)
            steps.append(["tools/layout/gameplay.py", gpj, layout, out, os.path.join(DATA, "domination"), os.path.join(DATA, "domination"), "--name", c["stem"]] + (["--custom-minimap", cust] if os.path.exists(cust) else []) + ([] if P.get("minimap_edge", True) else ["--minimap-no-edge"]))
        elif c["mode"] in UP_TEMPLATES:
            ucj = os.path.join(root, "_up_" + c["stem"] + ".json"); U = up_cfg(G, c, P, layout)
            if os.path.exists(cust): U["custom_minimap"] = cust
            U["minimap_edge"] = P.get("minimap_edge", True)
            json.dump(U, open(ucj, "w"), indent=1)
            steps.append(["tools/layout/uprising.py", ucj, layout, out, os.path.join(DATA, "uprising"), os.path.join(DATA, "domination")])
        elif c["mode"] == "custom":                                    # its own thing (📄5.2g §6): zones under their own names, its own script
            import script_ops
            ccj = os.path.join(root, "_custom_" + c["stem"] + ".json"); CC = script_ops.custom_cfg(G, c, P, gpdefs(), root)
            if os.path.exists(cust): CC["custom_minimap"] = cust
            CC["minimap_edge"] = P.get("minimap_edge", True)
            json.dump(CC, open(ccj, "w"), indent=1)
            steps.append(["tools/layout/custom.py", ccj, layout, out, DATA])
            steps.append(lambda c=c: __import__("script_ops").compile_to(root, P, c, out))
        if c.get("units") or c["mode"] in UP_TEMPLATES:                 # the configuration's units (Uprising writes an empty file first)
            steps.append(lambda c=c: write_units(G, c, out, name, c["stem"]))
    def placeholder():
        if os.path.exists(os.path.join(ms, name + ".path")): return f"the mod folder already has {name}.path: kept"
        bp = os.path.join(root, "baked", name + ".path")
        if os.path.exists(bp):                                           # a bake carried over by Save project as (same terrain)
            for ext in (".path", ".physx"):
                if os.path.exists(os.path.join(root, "baked", name + ext)): shutil.copyfile(os.path.join(root, "baked", name + ext), os.path.join(out, name + ext))
            P2 = _P(root); P2["bake"] = dict(path_sha=sha(bp), hght=None, when=time.strftime("%Y-%m-%d %H:%M"), carried=True); _save(root, P2)
            return f"{name}.path and .physx: the bake carried over from the original project"
        # generated, empty (pathgen.py): no game file is copied, so the Workshop package needs none (📄5.2f)
        import landio, importlib
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import pathgen; importlib.reload(pathgen)
        size, hm, H = landio.read_height(open(os.path.join(out, name + ".land"), "rb").read())
        data = pathgen.make(int(size), float(H.min()), float(H.max())); pathgen.check(data)
        open(os.path.join(out, name + ".path"), "wb").write(data)
        P2 = _P(root); P2["placeholder_sha"] = hashlib.sha1(data).hexdigest(); _save(root, P2)
        return f"placeholder {name}.path generated ({len(data) // 1024} KB, empty: not baked yet)"
    steps.append(placeholder)
    if not os.path.isdir(os.path.dirname(mod_root(ms))): raise ValueError(f"{os.path.dirname(mod_root(ms))} does not exist.")
    steps.append(lambda: ensure_mod(root, P, ms))
    steps.append(["tools/deploy.py", out, name, ms, os.path.join(root, "editor_saves")] + (["--force"] if opts.get("force") else []))
    extra = [CF[cid]["stem"] for cid in sel if CF[cid]["stem"] != name]
    def stems():                                                     # configurations under their own names: the map's files (with the bake from the mod folder) + their own zones, script, settings
        if not extra: return "one file set"
        import swsio
        own = (".zones.swp", ".swt", ".set", ".zones.json")
        base = [f for f in os.listdir(ms) if f.startswith(name + ".") and not f.endswith(own) and not f.endswith((".json", ".npy", ".png"))]
        for st in extra:
            for f in base:
                e = f[len(name):]
                if os.path.exists(os.path.join(out, st + e)): continue           # the configuration's own (Uprising: objects with names, no units)
                if e == ".sws":                                                  # the map's objects under this configuration's name
                    v_, R_ = swsio.read(os.path.join(ms, f))
                    for r_ in R_:
                        if swsio.get(r_, "spawnName") is not None: swsio.set_(r_, "spawnName", st, 2)
                    swsio.write(os.path.join(ms, st + e), R_, v_)
                else: shutil.copyfile(os.path.join(ms, f), os.path.join(ms, st + e))
            for e in (".zones.swp", ".swt", ".set", ".sws", ".units.swp"):
                if os.path.exists(os.path.join(out, st + e)): shutil.copyfile(os.path.join(out, st + e), os.path.join(ms, st + e))
        return f"configurations {', '.join(extra)}: {len(base)} map files each, with their own zones, script and settings"
    steps.append(stems)
    UPR = opts.get("uprising") or G.get("uprising") or {}
    if kind == "final" and not bare and UPR.get("sector") and any(is_sector(CF[cid]) for cid in sel):
        UPR = dict(UPR, attack=[x for x in UPR.get("attack", []) if x in sel], defense=[x for x in UPR.get("defense", []) if x in sel])
        steps.append(lambda: write_global_map(ms, int(UPR["sector"]), [CF[x]["stem"] for x in UPR["attack"]], [CF[x]["stem"] for x in UPR["defense"]], bool(UPR.get("keep_stock"))))
    def minimaps_and_record():
        msg = []; mm = os.path.join(out, "minimaps")
        if os.path.isdir(mm):
            dst = os.path.join(os.path.dirname(ms), "textures", "minimaps"); os.makedirs(dst, exist_ok=True)      # <mod>/basis/textures/minimaps
            for f in os.listdir(mm): shutil.copyfile(os.path.join(mm, f), os.path.join(dst, f))
            wp = os.path.join(root, WS_FILE)                                # Game › Workshop picture, if made: beside the mod, not in the game's files
            if kind == "final" and os.path.exists(wp): shutil.copyfile(wp, os.path.join(mod_root(ms), WS_FILE)); msg.append("Workshop picture -> the mod folder")
            msg.append(f"minimaps -> {dst}")
        if os.path.isdir(final): shutil.rmtree(final)
        os.replace(out, final)
        P2 = _P(root); prev = (P2.get("last_export") or {}).get("hght")
        h = hght_sha(os.path.join(final, name + ".land"))
        P2["last_export"] = dict(build=os.path.basename(final), when=time.strftime("%Y-%m-%d %H:%M"), t=time.time(), modes=sel, mod_spawns=ms, hght=h, heights_changed=bool(prev and str(prev).startswith("v2:") and prev != h))
        P2["last_export"]["kind"] = kind; P2["mod_spawns"] = ms
        if kind == "final": P2["modes"] = sel; P2["title"] = opts["title"].strip(); P2["description"] = opts.get("description") or ""
        if kind == "final": P2["final_output"] = "bare" if bare else "game"; P2["tdfmm"] = bool(opts.get("tdfmm"))
        _save(root, P2); msg.append(f"exported to {ms}")
        msg.append(archive_export(root, layout, P2))
        if os.path.isdir(g): shutil.rmtree(g)                          # graded heights: remade by every export
        return "\n".join(msg)
    steps.append(minimaps_and_record)
    def campaign_dlc():                                               # a DLC's campaign mission sits in that DLC's folders of the mod
        nm, src = stock_origin(root, _P(root)); moved = []
        if not nm or src == "base": return "campaign: base game, in basis/spawns"
        for cid in sel:
            c = CF[cid]
            if c.get("mode") != "custom" or c.get("plays_as") != "campaign": continue
            for a, b in ((ms, os.path.join(mod_root(ms), "dlc", src, "basis", "spawns")), (os.path.join(os.path.dirname(ms), "textures", "minimaps"), os.path.join(mod_root(ms), "dlc", src, "basis", "textures", "minimaps"))):
                if not os.path.isdir(a): continue
                for f in os.listdir(a):
                    if f.split(".")[0] in (c["stem"], c["stem"] + "_b", c["stem"] + "_f"): os.makedirs(b, exist_ok=True); shutil.move(os.path.join(a, f), os.path.join(b, f)); moved.append(f)
        return f"campaign: {len(moved)} files into dlc/{src} ({', '.join(sorted(moved)[:6])}{'…' if len(moved) > 6 else ''})" if moved else "campaign: nothing to move"
    if not bare: steps.append(campaign_dlc)
    if kind == "final":
        TT = {d["id"]: d for d in (opts.get("configs") or [])}
        def strres_all():
            out_ = []
            for cid in sel:
                c = CF[cid]; d = TT.get(cid) or {}; ttl = (d.get("title") or c.get("title") or opts.get("title") or c.get("name") or "").strip()
                out_.append(write_strres(root, ms, c["stem"], ttl, d.get("description") if d.get("description") is not None else (c.get("description") or opts.get("description") or "")))
                c["title"] = ttl; c["description"] = d.get("description", c.get("description", ""))
            if opts.get("uprising"): G["uprising"] = opts["uprising"]
            gameplay_put(root, _P(root), G); return "\n".join(str(x) for x in out_)
        def tdfmm():
            return set_tdfmm(mod_root(ms), bool(opts.get("tdfmm")))
        def bare_copy():                                             # every ticked configuration's map files (with the bake from the mod folder) and minimaps
            sp = os.path.join(bare_dir, "spawns"); mm = os.path.join(bare_dir, "textures", "minimaps"); os.makedirs(sp, exist_ok=True); n = 0
            src_mm = os.path.join(os.path.dirname(ms), "textures", "minimaps")
            for cid in sel:
                st = CF[cid]["stem"]
                for f in os.listdir(ms):
                    if f.startswith(st + ".") and not f.endswith((".json", ".npy", ".png", ".bak")): shutil.copyfile(os.path.join(ms, f), os.path.join(sp, f)); n += 1
                for v in ("", "_b", "_f"):
                    f = os.path.join(src_mm, st + v + ".dds")
                    if os.path.exists(f): os.makedirs(mm, exist_ok=True); shutil.copyfile(f, os.path.join(mm, st + v + ".dds")); n += 1
            if os.path.exists(os.path.join(root, WS_FILE)): shutil.copyfile(os.path.join(root, WS_FILE), os.path.join(bare_dir, WS_FILE)); n += 1   # the Workshop picture, at the top
            P2 = _P(root); P2["final_output"] = "bare"; P2["bare_dir"] = bare_dir; _save(root, P2)
            return f"bare export: {n} files -> {bare_dir} (spawns, textures/minimaps)"
        if bare: steps.append(bare_copy)
        else:
            steps.append(strres_all); steps.append(tdfmm)
            for cid in sel:                                          # a Custom configuration's messages, objectives, dialogs and their audio
                if CF[cid]["mode"] != "custom": continue
                def text(c=CF[cid]):
                    import script_ops
                    log, keys = script_ops.write_text(root, _P(root), ms, c.get("plays_as") or "uprising", prefs_get().get("game_dir"), mod_root(ms), os.path.join(root, "editor_saves"), stock_origin(root, _P(root))[1])
                    if keys and opts.get("tdfmm"): log += "\n" + script_ops.set_tdfmm_keys(mod_root(ms), keys)
                    return log
                steps.append(text); break
        def ready():
            st = status(root, _P(root))["bake"]
            if st in ("baked", "carried"): return "READY: the map is baked and ready to play"
            return "NOT READY: the map no longer matches the bake (the roads, terrain or play area changed after it). Quick export, bake again and import the bake, then Final export."
        steps.append(ready)
    return steps, dict(build="build_export", grade_mode=gm, mod_spawns=ms, note=note, kind=kind)

# ---------- Uprising: a sector's battles (global_map.swt in the mod, dlc/Resistance/basis/spawns) ----------
def uprising_sectors(): return json.load(open(os.path.join(DATA, "uprising", "sectors.json"), encoding="utf-8"))
def write_global_map(ms, sector, attack, defense, keep_stock=False):
    """the sector's stock rotation trigger (sector_N_change) is switched off and two of ours take over: one that picks a battle
    pair at the start, one that changes it every 6 turns as the stock one does. Pairs: every attack x defence choice (the stock
    battles added when keep_stock). A global_map.swt already in the mod (other sectors of other maps) is edited, not replaced."""
    dst_d = os.path.join(mod_root(ms), "dlc", "Resistance", "basis", "spawns"); os.makedirs(dst_d, exist_ok=True); dst = os.path.join(dst_d, "global_map.swt")
    t = open(dst if os.path.exists(dst) else os.path.join(DATA, "uprising", "global_map.swt"), encoding="utf-8", errors="replace").read()
    t = re.sub(r'<Trigger[^>]*><Name>tdf_sector_%d_(?:start|change)</Name>.*?</Trigger>\n?' % sector, "", t, flags=re.S)       # ours from an earlier export
    sec = uprising_sectors().get(str(sector), {}); stock = sec.get("battles", [])
    A = list(attack) + (stock if keep_stock or not attack else []); Dd = list(defense) + (stock if keep_stock or not defense else [])
    pairs = [(a, d) for a in A for d in Dd]
    t = re.sub(r'(<Trigger[^>]*?)active="1"([^>]*><Name>sector_%d_change</Name>)' % sector, r'\1active="0"\2', t)
    g = [max(int(x) for x in re.findall(r'guid="(\d+)"', t)) + 1]
    def nid(): g[0] += 1; return g[0]
    def act(n, *ps): return f'<Action guid="{nid()}" disabled="0"><Name>{n}</Name>\n' + "".join(f"<Param>{p}</Param>\n" for p in ps) + "</Action>\n"
    def body(wait):
        b = act("a_waitTurnAction", 6) if wait else ""
        b += act("a_setVariable", f"sector_{sector}_rnd", "random", len(pairs) - 1)
        b += "".join(act("a_gotoIf", f"sector_{sector}_rnd=={i}", i) for i in range(len(pairs))) + act("a_endTrigger")
        for i, (a, d) in enumerate(pairs): b += act("a_label", i) + act("a_changePointSpawnsAction", sector, "attack", a) + act("a_changePointSpawnsAction", sector, "defense", d) + act("a_endTrigger")
        return b
    trs = f'<Trigger any="0" active="1" cutsceneActive="0" guid="{nid()}"><Name>tdf_sector_{sector}_start</Name>\n<ExecNumber>1</ExecNumber>\n{body(False)}</Trigger>\n'
    trs += f'<Trigger any="0" active="1" cutsceneActive="0" guid="{nid()}"><Name>tdf_sector_{sector}_change</Name>\n<ExecNumber>0</ExecNumber>\n{body(True)}</Trigger>\n'
    if f'name="sector_{sector}_rnd"' not in t: t = t.replace("<Root>\n", f'<Root>\n<Variable name="sector_{sector}_rnd" type="int" default="0" />\n', 1)
    i = t.index("<Trigger"); t = t[:i] + trs + t[i:]
    open(dst + ".tmp", "w", encoding="utf-8").write(t); os.replace(dst + ".tmp", dst)
    return f"Uprising sector {sector} ({sec.get('name', '')}): {len(pairs)} battle pairs -> {dst}"

# ---------- the map's name in the game: rows in the mod's strres.xml (📄5.2c phase E) ----------
STOCK_STRRES = os.path.join(DATA, "strres_en.xml")
def _xml(t): return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r\n", "\n").replace("\n", "&#10;")
def _unxml(t): return t.replace("&#10;", "\n").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
def strres_get(key, path=STOCK_STRRES):
    if not os.path.exists(path): return None
    x = open(path, encoding="utf-8").read(); m = re.search(r'<Data ss:Type="String">' + re.escape(key) + r'</Data></Cell>\s*<Cell[^>]*><Data ss:Type="String">(.*?)</Data>', x, re.S)
    return _unxml(m.group(1)) if m else None
def final_defaults(root, P):
    G = gameplay_get(root, P); nice = re.sub(r"^tdf_", "", P.get("game_name") or "").replace("_", " ").strip().title(); cf = []
    for c in G.get("configs", []):
        tpl = dom_v1(G, c)["template"] if c["mode"].startswith("domination") else None
        cf.append(dict(id=c["id"], title=c.get("title") or (c.get("name") if c.get("name") not in (None, "", "Domination") else None) or P.get("title") or nice,
                       description=c.get("description") or strres_get((tpl or TEMPLATES[5]) + "_description") or ""))
    try: mw = mod_object_warnings(_layout_of(root))
    except Exception: mw = []
    return dict(title=P.get("title") or nice, description=P.get("description") or strres_get(TEMPLATES[5] + "_description") or "", stock_table=os.path.exists(STOCK_STRRES), configs=cf,
                mod_warnings=mw, unit_mods=unit_sources(G))
def write_strres(root, ms, name, title, desc):
    """upsert rows <name> and <name>_description into <mod>/localization/en/basis_en/locale/strres.xml. The game replaces the whole
    table with a mod's, so a new file starts from the stock table; an existing one (other maps of the same mod) is kept and updated."""
    dst = os.path.join(mod_root(ms), "localization", "en", "basis_en", "locale", "strres.xml")
    src = dst if os.path.exists(dst) else STOCK_STRRES
    if not os.path.exists(src): return "WARNING: no stock text table found (tools/data/strres_en.xml): the map's name will show as [Resource not found]"
    x = open(src, encoding="utf-8").read()
    if os.path.exists(dst):
        bk = os.path.join(root, "editor_saves"); os.makedirs(bk, exist_ok=True); shutil.copyfile(dst, os.path.join(bk, "strres_before_" + time.strftime("%Y%m%d_%H%M%S") + ".xml"))
    added = 0
    for key, val, sty in ((name, title, "s99"), (name + "_description", desc, "s100")):
        pat = re.compile(r'(<Data ss:Type="String">' + re.escape(key) + r'</Data></Cell>\s*<Cell[^>]*><Data ss:Type="String">)(.*?)(</Data>)', re.S)
        if pat.search(x): x = pat.sub(lambda m: m.group(1) + _xml(val) + m.group(3), x, count=1)
        else:
            row = f'   <Row ss:AutoFitHeight="0">\n    <Cell ss:StyleID="s95"><Data ss:Type="String">{_xml(key)}</Data></Cell>\n    <Cell ss:StyleID="{sty}"><Data ss:Type="String">{_xml(val)}</Data></Cell>\n   </Row>\n'
            i = x.rfind("  </Table>"); x = x[:i] + row + x[i:]; added += 1
    if added: x = re.sub(r'ss:ExpandedRowCount="(\d+)"', lambda m: f'ss:ExpandedRowCount="{int(m.group(1)) + added}"', x, count=1)
    os.makedirs(os.path.dirname(dst), exist_ok=True); tmp = dst + ".tmp"; open(tmp, "w", encoding="utf-8", newline="").write(x); os.replace(tmp, dst)
    return f"name in the game: \"{title}\" ({os.path.relpath(dst, mod_root(ms))})"

def _P(root):
    from editor_api import project
    return project(root)[0]
def _save(root, P):
    from editor_api import save_project
    save_project(root, P)

# ---------- save project as ----------
def save_as(root, layout, P, folder, new_name):
    """a variant (user, 26 Nov: a copy keeps everything): the whole map folder - every build, the layout history, notes, gameplay,
    satellite images, baked files - copied next to this one, files of the game name renamed to the new one. The bake carries over
    (same terrain): the mod folder's baked .path/.physx are copied into the copy's baked/ under the new name, and Export uses them
    instead of a placeholder. Returns (folder, new_name, steps) - the copy runs as a job."""
    work = os.path.dirname(root); folder = re.sub(r"[^\w\-]+", "_", folder).strip("_"); new_name = re.sub(r"[^\w]+", "_", new_name).strip("_").lower()
    if not folder or not new_name: raise ValueError("Give the copy a folder name and a game file name.")
    dst = os.path.join(work, folder); old = P.get("game_name")
    if os.path.exists(dst): raise ValueError(f"A project folder {folder} already exists.")
    if new_name == old: raise ValueError("Give the copy its own game file name, so both can sit in the mod folder.")
    ms = mod_spawns(root, P)
    def copy():
        shutil.copytree(root, dst, ignore=shutil.ignore_patterns("_to_delete", "__pycache__", "*.tmp"))
        n = 0
        for d, _, fs in os.walk(dst):
            if os.path.basename(d) == "editor_saves": continue
            for f in fs:
                if old and (f.startswith(old + ".") or (d == dst and f.startswith(old + "_"))):
                    os.replace(os.path.join(d, f), os.path.join(d, new_name + f[len(old):])); n += 1
        return f"copied to the project folder {folder}; {n} files renamed to {new_name}"
    def names():
        lay = os.path.join(dst, os.path.basename(layout)); L = json.load(open(lay, encoding="utf-8")); L["name"] = new_name; json.dump(L, open(lay, "w"), indent=0)
        cfg = map_config(root, P)
        if cfg:
            cd = os.path.join(dst, os.path.basename(cfg)); C = json.load(open(cd, encoding="utf-8")); C["name"] = new_name; json.dump(C, open(cd, "w", encoding="utf-8"), indent=1)
        P2 = {k: v for k, v in P.items() if k not in ("terrain_guessed", "builds", "last_export", "placeholder_sha", "bake")}
        gp = gameplay_file(root, P)
        if gp and os.path.basename(gp).startswith(old + "_"): P2["gameplay"] = new_name + os.path.basename(gp)[len(old):]
        P2.update(game_name=new_name, copied_from=os.path.basename(root), copied=time.strftime("%Y-%m-%d %H:%M"))
        if ms: P2["mod_spawns"] = ms
        msg = ""
        if ms and old and os.path.exists(os.path.join(ms, old + ".path")) and status(root, P).get("bake") == "baked":
            bd = os.path.join(dst, "baked"); os.makedirs(bd, exist_ok=True)
            for ext in (".path", ".physx"):
                if os.path.exists(os.path.join(ms, old + ext)): shutil.copyfile(os.path.join(ms, old + ext), os.path.join(bd, new_name + ext))
            P2["bake_from"] = dict(source=old, when=time.strftime("%Y-%m-%d %H:%M")); msg = f"; the bake of {old} is carried over (used on the first export)"
        json.dump(P2, open(os.path.join(dst, "project.json"), "w", encoding="utf-8"), indent=1)
        return "names updated" + msg
    return folder, new_name, [copy, names]

# ---------- import map data (from the mod folder, after editing or baking in the official editor) ----------
def _recs(p):
    import swsio
    out = []
    for r in swsio.read(p)[1]:
        s = str(swsio.get(r, "script_id"))
        if "buildings.txt#" not in s: continue
        q = swsio.get(r, "orientation"); x, y, z = swsio.get(r, "position")
        out.append(dict(type=s.split("#")[-1], x=x, y=y, yaw=math.degrees(-2 * math.atan2(q[0], q[3])) % 360))
    return out
def import_preview(root, layout, P):
    name = P.get("game_name"); ms = mod_spawns(root, P); le = P.get("last_export") or {}
    if not ms: return {"error": "No mod folder yet: export the map first."}
    res = dict(mod_spawns=ms, parts=[])
    gen_p = os.path.join(root, le.get("build", ""), name + ".sws") if le.get("build") else None
    mod_s = os.path.join(ms, name + ".sws")
    if gen_p and os.path.exists(gen_p) and os.path.exists(mod_s):
        d = diff_buildings(layout, gen_p, mod_s); res["parts"].append(dict(key="buildings", name="Buildings and props", **d["summary"]))
    else: res["parts"].append(dict(key="buildings", name="Buildings and props", none=True, text="no export from this editor to compare with" if not gen_p else "no map in the mod folder"))
    if gen_p and os.path.exists(gen_p) and os.path.exists(mod_s):
        try: d = diff_fences(layout, gen_p, mod_s); res["parts"].append(dict(key="fences", name="Fences and kerbs", **d["summary"]))
        except Exception as e: res["parts"].append(dict(key="fences", name="Fences and kerbs", changed=0, text=f"could not compare the fences: {e}"))
    try: dz = diff_zones(root, P); res["parts"].append(dict(key="zones", name="Zones (Gameplay)", **dz["summary"]))
    except Exception as e: res["parts"].append(dict(key="zones", name="Zones (Gameplay)", changed=0, text=f"could not compare the zones: {e}"))
    ml = os.path.join(ms, name + ".land"); gl = os.path.join(root, le.get("build", ""), name + ".land") if le.get("build") else None
    if gl and os.path.exists(gl) and os.path.exists(ml):
        import landio, numpy as np
        A = landio.read_height(open(ml, "rb").read())[2]; B = landio.read_height(open(gl, "rb").read())[2]; n = int((abs(A - B) > 0.05).sum())
        res["parts"].append(dict(key="heights", name="Terrain heights", changed=n, text=f"{n:,} cells changed in the official editor" if n else "no changes", default=False))
    st = status(root, P); mp = os.path.join(ms, name + ".path")
    res["parts"].append(dict(key="bake", name="Path and physics", changed=1 if st["bake"] in ("baked", "stale") else 0,
                             text={"baked": "baked, matches the exported terrain", "stale": "baked before the terrain changed: bake again", "placeholder": "not baked yet (placeholder)", "none": "no path file"}[st["bake"] or "none"]))
    if gl and os.path.exists(gl) and os.path.exists(ml):
        try:
            D = road_diff(root, layout, P); c = D["counts"]; n = c["added"] + c["moved"] + c["removed"]
            res["parts"].append(dict(key="roads", name="Roads", experimental=True, default=False, changed=n,
                                     text=f"{c['added']} added, {c['moved']} moved, {c['removed']} removed" if n else "no clear changes",
                                     preview=dict(added=[a["pts"] for a in D["added"]], removed=[r["pts"] for r in D["removed"]],
                                                  moved=[dict(old=m["old"], new=m["pts"]) for m in D["moved"]])))
        except Exception as e:
            res["parts"].append(dict(key="roads", name="Roads", experimental=True, changed=0, text=f"could not compare the roads: {e}"))
    else: res["parts"].append(dict(key="roads", name="Roads", experimental=True, changed=0, text="no export from this editor to compare with"))
    res["later"] = ["Terrain textures", "Grass", "Game mode features"]
    return res
def _roadrec():
    d = os.path.dirname(os.path.abspath(__file__))
    if d not in sys.path: sys.path.insert(0, d)
    import roadrec; return roadrec
def road_diff(root, layout, P):
    """roads that are clearly different between the last export and the map in the mod folder (roadrec.py), cached"""
    import importlib; roadrec = importlib.reload(_roadrec())
    name = P.get("game_name"); ms = mod_spawns(root, P); le = P.get("last_export") or {}
    gl = os.path.join(root, le["build"], name + ".land"); gs = os.path.join(root, le["build"], name + ".sws")
    ml = os.path.join(ms, name + ".land"); msws = os.path.join(ms, name + ".sws")
    st = lambda f: [os.path.getmtime(f), os.path.getsize(f)] if os.path.exists(f) else None
    key = [st(gl), st(ml), st(msws), st(layout), 1]
    cache = os.path.join(root, "editor", "import_roads.json")
    try:
        C = json.load(open(cache))
        if C.get("key") == key: return C["diff"]
    except Exception: pass
    L = json.load(open(layout, encoding="utf-8"))
    D = roadrec.diff(gl, ml, msws, L["spines"], gs)
    os.makedirs(os.path.dirname(cache), exist_ok=True); json.dump(dict(key=key, diff=D), open(cache, "w"))
    return D
def diff_buildings(layout, gen_p, mod_s):
    gen, ed = _recs(gen_p), _recs(mod_s)
    key = lambda b: (b["type"], round(b["x"] * 2), round(b["y"] * 2), round(b["yaw"]) % 360)
    kg, ke = {}, {}
    for b in gen: kg.setdefault(key(b), []).append(b)
    for b in ed: ke.setdefault(key(b), []).append(b)
    removed = [b for k, v in kg.items() if k not in ke for b in v]; added = [b for k, v in ke.items() if k not in kg for b in v]
    moved = []; used = set()
    for r in removed:
        best = None
        for i, a in enumerate(added):
            if i in used or a["type"] != r["type"]: continue
            d = math.hypot(a["x"] - r["x"], a["y"] - r["y"])
            if d < 60 and (best is None or d < best[0]): best = (d, i)
        if best: used.add(best[1]); moved.append((r, added[best[1]]))
    mr = {id(r) for r, _ in moved}; removed = [r for r in removed if id(r) not in mr]; added = [a for i, a in enumerate(added) if i not in used]
    L = json.load(open(layout, encoding="utf-8"))
    def find(r):
        for b in L["buildings"]:
            if b["type"] == r["type"] and abs(b["x"] - r["x"]) < 0.3 and abs(b["y"] - r["y"]) < 0.3: return b
        return None
    lm = [(find(r), a) for r, a in moved]; lr = [find(r) for r in removed]
    gen_only = sum(1 for b, _ in lm if b is None) + sum(1 for b in lr if b is None)
    summary = dict(moved=sum(1 for b, _ in lm if b), added=len(added), removed=sum(1 for b in lr if b), generated_details=gen_only)
    summary["changed"] = summary["moved"] + summary["added"] + summary["removed"]
    summary["text"] = (f"{len(gen):,} in the export: {summary['moved']} moved, {summary['added']} added, {summary['removed']} removed" + (f"; {gen_only} generated details (kerbs, signs, rails) changed: the generator makes those again" if gen_only else "")) if summary["changed"] or gen_only else "no changes"
    return dict(summary=summary, moved=[(b, a) for b, a in lm if b], added=added, removed=[b for b in lr if b], L=L)
def _zone_recs(p):
    import swsio
    out = {}
    for r in swsio.read(p)[1]:
        q = swsio.get(r, "orientation") or [0, 0, 0, 1]; circ = "Circle" in str(swsio.get(r, "script_id"))
        out[str(swsio.get(r, "name"))] = dict(xy=[round(float(v), 1) for v in swsio.get(r, "position")[:2]], yaw=round(math.degrees(-2 * math.atan2(q[0], q[3])) % 360, 1), circle=circ,
                                             r=round(float(swsio.get(r, "radius") or 0), 1) if circ else None, size=None if circ else [round(float(swsio.get(r, "size.x") or 0), 1), round(float(swsio.get(r, "size.y") or 0), 1)], kind=str(swsio.get(r, "type") or "passive"))
    return out
def _slot_of_name(mode, nm):
    for rx, ty, f in _ZRULES:
        m = re.fullmatch(rx, nm)
        if m: return None if ty == "skip" or not f else f(m)
    return None
def diff_zones(root, P):
    """zones moved, resized, turned or added in the official editor, per exported configuration: the export's .zones.swp against
    the mod folder's (user, 28 Nov 11:22); each change is matched to the editor zone filling that slot, or to an imported stock zone by name"""
    le = P.get("last_export") or {}; ms = mod_spawns(root, P); G = gameplay_get(root, P); bdir = os.path.join(root, le.get("build") or "build_export")
    Z = {z["id"]: z for z in G["zones"]}; by_stock = {z.get("stock_name"): z for z in G["zones"] if z.get("stock_name")}
    todo = [(c, c.get("stem")) for c in G["configs"] if c["id"] in (le.get("modes") or [])]
    if not any(st == P.get("game_name") for c, st in todo): todo.append((None, P.get("game_name")))
    moved, added, seen = [], [], set()
    for c, st in todo:
        a, b = os.path.join(bdir, st + ".zones.swp"), os.path.join(ms, st + ".zones.swp")
        if not (os.path.exists(a) and os.path.exists(b)): continue
        A, B = _zone_recs(a), _zone_recs(b)
        for nm, rb in B.items():
            ra = A.get(nm)
            if ra and abs(ra["xy"][0] - rb["xy"][0]) < 0.5 and abs(ra["xy"][1] - rb["xy"][1]) < 0.5 and abs(((ra["yaw"] - rb["yaw"] + 180) % 360) - 180) < 1 and ra["r"] == rb["r"] and ra["size"] == rb["size"]: continue
            z = None
            if c is not None:
                sl = _slot_of_name(c["mode"], nm)
                if sl:
                    v = (c.get("slots") or {}).get(sl[0]); v = v[sl[1]] if isinstance(v, list) and sl[1] is not None and sl[1] < len(v) else (v if not isinstance(v, list) else None)
                    z = Z.get(v)
            z = z or by_stock.get(nm)
            if z and z["id"] not in seen: seen.add(z["id"]); moved.append((z, rb, st, nm))
            elif not z and not ra and nm not in A: added.append((rb, st, nm))
    n = len(moved) + len(added)
    return dict(moved=moved, added=added, G=G, summary=dict(changed=n, text=(f"{len(moved)} moved or resized, {len(added)} added" if n else "no changes")))
def import_apply(root, layout, ed_dir, P, parts):
    name = P.get("game_name"); ms = mod_spawns(root, P); le = P.get("last_export") or {}; out = []
    if "buildings" in parts:
        d = diff_buildings(layout, os.path.join(root, le["build"], name + ".sws"), os.path.join(ms, name + ".sws")); L = d["L"]
        hist = os.path.join(root, "layout_history"); os.makedirs(hist, exist_ok=True)
        shutil.copyfile(layout, os.path.join(hist, time.strftime("%Y%m%d_%H%M%S") + "_before_import.json"))
        for b, a in d["moved"]: b.update(x=a["x"], y=a["y"], yaw_deg=a["yaw"], hand=True)
        rm = {id(b) for b in d["removed"]}; L["buildings"] = [b for b in L["buildings"] if id(b) not in rm]
        for i, a in enumerate(d["added"]): L["buildings"].append(dict(id=f"oe_{int(time.time())}_{i}", type=a["type"], x=a["x"], y=a["y"], yaw_deg=a["yaw"], hand=True, src="official editor"))
        tmp = layout + ".tmp"; json.dump(L, open(tmp, "w"), indent=0); os.replace(tmp, layout)
        out.append(f"buildings: {len(d['moved'])} moved, {len(d['added'])} added, {len(d['removed'])} removed (the layout before is in layout_history)")
    if "zones" in parts:
        d = diff_zones(root, P); G = d["G"]
        for z, rb, st, nm in d["moved"]:
            z["xy"] = rb["xy"]; z["yaw_deg"] = rb["yaw"]
            if rb["circle"]: z["r"] = rb["r"]
            else: z["size"] = rb["size"]
        for rb, st, nm in d["added"]:
            z = dict(id=f"z{len(G['zones']) + 1}_oe", type="plain_circle" if rb["circle"] else "plain", name=nm, xy=rb["xy"], yaw_deg=rb["yaw"], stock_name=nm, stock_kind=rb["kind"])
            z.update(r=rb["r"]) if rb["circle"] else z.update(size=rb["size"]); G["zones"].append(z)
        if d["summary"]["changed"]: gameplay_put(root, P, G)
        out.append("zones: " + d["summary"]["text"] + (" (the gameplay file before is in layout_history)" if d["summary"]["changed"] else ""))
    if "fences" in parts:
        d = diff_fences(layout, os.path.join(root, le["build"], name + ".sws"), os.path.join(ms, name + ".sws")); L = d["L"]
        if d["summary"]["changed"]:
            snapshot(root, layout, "fence_import")
            new = _fence_lines(d["relink"], d["mP"], "official editor", f"fence_oe{int(time.time())}_")
            L["fences"] = [f for f in (L.get("fences") or []) if id(f) not in d["hit"]] + new
            tmp = layout + ".tmp"; json.dump(L, open(tmp, "w"), indent=0); os.replace(tmp, layout)
        out.append(f"fences: {d['summary']['text']} (the layout before is in layout_history)" if d["summary"]["changed"] else "fences: no changes")
    if "roads" in parts:
        roadrec = _roadrec()
        D = road_diff(root, layout, P); L = json.load(open(layout, encoding="utf-8"))
        hist = os.path.join(root, "layout_history"); os.makedirs(hist, exist_ok=True)
        shutil.copyfile(layout, os.path.join(hist, time.strftime("%Y%m%d_%H%M%S") + "_before_road_import.json"))
        txt = roadrec.apply(L, D)
        tmp = layout + ".tmp"; json.dump(L, open(tmp, "w"), indent=0); os.replace(tmp, layout)
        out.append(txt + " (experimental; the layout before is in layout_history)")
    if "heights" in parts:
        from editor_api import import_heights_array
        import landio
        A = landio.read_height(open(os.path.join(ms, name + ".land"), "rb").read())[2]
        r = import_heights_array(root, ed_dir, A, "official editor heights"); out.append(f"terrain: new terrain build {r['build']}")
    if "bake" in parts:
        P2 = _P(root); mp = os.path.join(ms, name + ".path"); P2["bake"] = dict(path_sha=sha(mp), physx_sha=sha(os.path.join(ms, name + ".physx")) if os.path.exists(os.path.join(ms, name + ".physx")) else None, hght=hght_sha(os.path.join(ms, name + ".land")), play=play_of(os.path.join(ms, name + ".limits")), when=time.strftime("%Y-%m-%d %H:%M"))
        keep = os.path.join(root, "baked"); os.makedirs(keep, exist_ok=True)
        for ext in (".path", ".physx"):
            if os.path.exists(os.path.join(ms, name + ext)): shutil.copyfile(os.path.join(ms, name + ext), os.path.join(keep, name + ext))
        _save(root, P2); out.append("path and physics: bake recorded (copies kept in the project's baked folder)")
    return {"ok": True, "done": out}

# ---------- build tools: the layout passes of 📄5.2c phase C, run from the editor ----------
def _find(root, P, key, pat):
    if P.get(key): return rel(root, P[key])
    m = maps_json_entry(root).get(key)
    if m and os.path.exists(os.path.join(root, m)): return os.path.join(root, m)
    c = [f for f in glob.glob(os.path.join(root, pat)) if ".before" not in f]; return c[0] if c else None
def work_build(root, P):
    """the build the passes read the terrain from: the last export's graded build, else the terrain build"""
    le = P.get("last_export") or {}
    b = os.path.join(root, le.get("build") or "")
    return b if le.get("build") and os.path.exists(os.path.join(b, (P.get("game_name") or "") + ".land")) else os.path.join(root, P.get("terrain_build") or "")
def snapshot(root, layout, why):
    hist = os.path.join(root, "layout_history"); os.makedirs(hist, exist_ok=True)
    shutil.copyfile(layout, os.path.join(hist, time.strftime("%Y%m%d_%H%M%S") + "_before_" + why + ".json"))
    old = sorted(glob.glob(os.path.join(hist, "*_before_*.json")))[:-50]          # the newest 50 are kept (user, 26 Nov: no endless copies)
    for f in old: os.remove(f)
def tool_plan(root, layout, P, tool, opts):
    cfg = map_config(root, P); seed = str(int(opts.get("seed") or 1))
    if not cfg: raise ValueError("This project has no map settings file.")
    if tool == "buildings":
        osm, kits = _find(root, P, "osm", "*_osm.json"), _find(root, P, "kits", "*_kits.json")
        if not (osm and kits): raise ValueError("Generate buildings fits stock buildings to the real building outlines of a place (OpenStreetMap), so it works on maps made with New map › A real place. On other maps, place buildings from the object list in Select.")
        return [lambda: snapshot(root, layout, "buildings") or "layout saved to layout_history", ["tools/layout/osm_buildings.py", cfg, osm, kits, layout, "--margin", "50", "--seed", seed]]
    if tool == "decorate":
        return [lambda: snapshot(root, layout, "decorate") or "layout saved to layout_history", ["tools/layout/decorate.py", layout, cfg, work_build(root, P), "--seed", seed]]
    if tool == "streetscape":
        return [lambda: snapshot(root, layout, "streetscape") or "layout saved to layout_history", ["tools/layout/streetscape.py", layout]]
    if tool == "standardize":
        return [lambda: snapshot(root, layout, "standardize") or "layout saved to layout_history", ["tools/layout/standardize_roads.py", layout, "--classify-editor"]]
    if tool == "check":
        return [["tools/layout/check.py", layout, cfg, work_build(root, P), "--markup", os.path.join(root, "markup.json")]]
    raise ValueError("unknown tool " + tool)

# ---------- new map from a heightmap (📄5.2f New map, milestone 3) ----------
BIOMES = {   # the stock look a new map starts from: ground tiles, lighting and the template map's records (📄2b)
    "temperate": dict(label="Temperate (from Chattanooga / skirmish_dlc_4)", layers=["textures/tiles/soil_grass_3b", "textures/tiles/soil_grass_2a", "textures/tiles/soil_city_2", "textures/tiles/rocks_6"],
                      stock_lighting="tools/data/biomes/temperate", template_sws=None),
    "desert": dict(label="Desert (from Los Alamos / 4th_mission)", layers=["textures/tiles/santa_fe_soil_grass_1", "textures/tiles/santa_fe_soil_2", "textures/tiles/santa_fe_soil_rocks_1", "textures/tiles/rocks_6"],
                   stock_lighting="tools/data/biomes/desert", template_sws=None)}
# more biomes (user, 15 Dec 11:06): from an audit of all 139 stock maps (📄6.2a 15 Dec 11:40). layers = [flat, low ground, slopes,
# cliffs] as the source map uses them; every tile, sky and plant is in the base game. road_materials swap the road and lot surfaces
# (export.py, make_terrain.py); decor = the source map's own trees and bushes (decorate.py).
_T = lambda *n: ["textures/tiles/" + x for x in n]
_WET = {"asphalt_1_bright": "asphalt_1_wet", "asphalt_1": "asphalt_1_wet_2", "road_gravel_1": "soil_gravel_1_wet", "parking_2": "parking_2_wet", "asphalt_sandy_1": "asphalt_1_dirt_wet"}
_BROADLEAF = [["big_tree_3", 2], ["big_tree_4", 2], ["big_tree_1", 2], ["big_tree_2", 2], ["big_tree_5", 1.5]]
BIOMES.update({
    "winter": dict(label="Winter snow (from the Canada missions)", layers=_T("_snw_cld_snow_01", "_snw_cld_snow_02", "_snw_cld_soil_04_snow", "_snw_hill_01_snow"),
                   stock_lighting="tools/data/biomes/winter", template_sws=None, grass=False,
                   road_materials={"asphalt_1_bright": "_snw_cld_asphalt_01", "asphalt_1": "_snw_cld_asphalt_01b", "road_gravel_1": "_snw_cld_soil_01",
                                   "parking_2": "_snw_cld_asphalt_02", "asphalt_sandy_1": "_snw_cld_asphalt_01a"},
                   decor=dict(trees_main=[["tree5_winter", 3], ["tree1_winter", 2], ["tree8v2_winter", 2], ["tree4_winter", 2], ["tree7v2_winter", 1.5], ["tree9_winter", 1], ["tree6v2_winter", 1]],
                              trees_near_houses=[["tm_lincoln_naked_tree_6", 1], ["tm_lincoln_naked_tree_8", 1], ["tm_lincoln_naked_tree_10", 1]],
                              bushes=[["tm_naked_bush_2", 2], ["tm_naked_bush_1", 1]])),
    "autumn": dict(label="Autumn, wet (from skirmish_dlc_6)", layers=_T("soil_grass_3b_fall_wet", "soil_grass_2a_fall_wet", "soil_forest_02_fall_wet", "stone_1st"),
                   stock_lighting="tools/data/biomes/autumn", template_sws=None, road_materials=_WET,
                   decor=dict(trees_main=_BROADLEAF, trees_near_houses=_BROADLEAF,
                              bushes=[["tm_bush_3_ds_sm", 2], ["tm_bush_3_ds_sm_v2", 2], ["tm_bush_4_ds_sm", 2], ["tm_bush_4_ds_sm_v2", 2], ["tm_bush_3_ds", 1.5], ["bush_4", 1], ["bush_3", 1], ["bush_5", 1]])),
    "rainy": dict(label="Rainy (from the 7th mission)", layers=_T("soil_grass_1a_wet", "soil_grass_2a_wet", "soil_gravel_1_wet", "rocks_6"),
                  stock_lighting="tools/data/biomes/rainy", template_sws=None, road_materials=_WET),
    "burnt": dict(label="Burnt forest (from the 10th mission)", layers=_T("burnt_groundforest_1", "soil_11_10th", "rocks_3_10th", "hill_soil_5_10th"),
                  stock_lighting="tools/data/biomes/burnt", template_sws=None, road_materials={"asphalt_1_bright": "asphalt_1"},
                  decor=dict(trees_main=[["burnt_pine_2", 3], ["burnt_pine_6", 2.5], ["burnt_pine_3", 1.5], ["burnt_pine_5", 1.5], ["burnt_pine_1", 1], ["burnt_pine_4", 1], ["burnt_pine_7", 0.5]],
                             trees_near_houses=[["burnt_pine_2", 1], ["burnt_pine_6", 1], ["burnt_pine_3", 1]],
                             bushes=[["burnt_bush", 2], ["burnt_bush_2", 1], ["burnt_bush_3", 1], ["bush_1", 1]])),
    "grassland": dict(label="Grassland (from sk_map01)", layers=_T("soil_grass_2", "santa_fe_soil_grass_4_dark", "santa_fe_soil_grass_6", "rocks_3"),
                      stock_lighting="tools/data/biomes/grassland", template_sws=None,
                      decor=dict(trees_main=[["tree2", 2], ["tree4", 2], ["tree1", 2], ["tree3", 1], ["tree5", 1]],
                                 bushes=[["bush_1_1", 2], ["bush_3", 2], ["bush_6", 2], ["bush_5", 2], ["bush_4", 2], ["big_bush_1", 1], ["bush_1", 1]])),
    "chalk": dict(label="Chalk hills (from the 2nd mission)", layers=_T("soil_11", "soil_1", "rocks_2", "cliff_1"),
                  stock_lighting="tools/data/biomes/chalk", template_sws=None, grass=False),
    "green_hills": dict(label="Green hills (from the 1st mission)", layers=_T("grass_1_2", "grass_soil_15", "stone_1st", "grass_rocks_4"),
                        stock_lighting="tools/data/biomes/green_hills", template_sws=None,
                        decor=dict(trees_main=[["tree2", 3], ["tree1", 3], ["tree3", 2.5], ["tree4", 2], ["tree5", 1]],
                                   bushes=[["bush_yellow2", 2], ["bush_yellow4", 2], ["bush_yellow3", 2], ["bush_yellow", 2], ["big_bush_2", 1]])),
    "scorched": dict(label="Scorched war zone (from the Legion finale)", layers=_T("gravi", "soil_scorched_3", "soil_scorched_2", "rocks_3"),
                     stock_lighting="tools/data/biomes/scorched", template_sws=None,
                     road_materials={"asphalt_1_bright": "asphalt_1_damaged", "asphalt_1": "asphalt_1_damaged", "parking_2": "asphalt_1_damaged_dark"},
                     decor=dict(trees_main=[["tm_lincoln_naked_tree_7", 3], ["tm_lincoln_naked_tree_3", 2], ["tm_lincoln_naked_tree_6", 2], ["tm_lincoln_naked_tree_8", 1.5], ["tm_lincoln_naked_tree_5", 1]],
                                trees_near_houses=[["tm_lincoln_naked_tree_7", 1], ["tm_lincoln_naked_tree_6", 1]],
                                bushes=[["burnt_bush", 3], ["burnt_bush_2", 2], ["burnt_bush_3", 2], ["burnt_bush_4", 1], ["tm_naked_bush_1", 1]]))})
def biome_cfg(B):
    """a biome's map settings beyond its ground: road and lot surfaces, plants"""
    out = {}; rm = B.get("road_materials") or {}
    if rm:
        out["road_materials"] = rm
        for k, d in (("road_layer", "asphalt_1"), ("dirt_layer", "road_gravel_1")):   # the terrain build's own road paint (export maps lots itself)
            if d in rm: out[k] = "textures/tiles/" + rm[d]
    if B.get("decor"): out["decor"] = B["decor"]
    gt = os.path.join(MB, B["stock_lighting"] + ".grass_types.json")             # the source map's own grass kinds
    if B.get("grass") is False: out["grass"] = False
    elif os.path.exists(gt): out["grass_types"] = paths.rel(gt)
    return out
def biomes(): return {k: v["label"] for k, v in BIOMES.items() if os.path.exists(os.path.join(MB, v["stock_lighting"] + ".lighting"))}
def stock_maps():
    """the game's own maps, read from the user's install (gamepak.py; Preferences finds the game)"""
    g = prefs_get().get("game_dir")
    if not g: return []
    sys.path.insert(0, HERE); import gamepak
    return [dict(m, key=m["source"] + "/" + m["name"], size=m["size_m"] or 0) for m in gamepak.maps(g)] + mod_maps(g)
def mod_roots(g):
    """where loose mod maps are: the game's mods folder, Steam's Workshop downloads for the game, the My Games mods folder"""
    R = [("mod", os.path.join(g, "mods"))]
    ws = os.path.normpath(os.path.join(g, "..", "..", "workshop", "content", "1839950"))
    if os.path.isdir(ws): R.append(("Workshop", ws))
    mg = os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Terminator Dark Fate", "mods")
    if os.path.isdir(mg): R.append(("mod", mg))
    return R
def land_size(f):
    try: h = open(f, "rb").read(64); return struct.unpack_from("<I", h, h.find(b"HEAD") + 4)[0]
    except Exception: return None
def mod_maps(g):
    """maps kept as loose files in mod folders: the official editor's own maps, other people's mods, Workshop items
    (<mod>/[dlc/<x>/]basis/spawns/<name>.land; user 14 Dec: a map made in the official editor could not be imported). Read in place."""
    out = []; seen = set()
    for kind, r in mod_roots(g):
        try: mods_ = sorted(os.listdir(r))
        except OSError: continue
        for m in mods_:
            md = os.path.join(r, m)
            if not os.path.isdir(md) or os.path.exists(os.path.join(md, "tdf_map_editor.json")): continue
            label = m
            if kind == "Workshop":                                    # Workshop folders are numbers: the mod's own name
                try: label = json.load(open(os.path.join(md, "mod.json"), encoding="utf-8-sig")).get("name") or m
                except Exception: pass
            for sp in [os.path.join(md, "basis", "spawns")] + sorted(glob.glob(os.path.join(md, "dlc", "*", "basis", "spawns"))):
                for f in sorted(glob.glob(os.path.join(sp, "*.land"))):
                    b = f[:-5]; k = os.path.normcase(os.path.realpath(b))
                    if k in seen: continue
                    seen.add(k)
                    out.append(dict(name=os.path.basename(b), source=f"{kind}: {label}", mod=True, key="file:" + b, size=land_size(f) or 0, records=os.path.exists(b + ".sws")))
    return out
def _fence_links(sws):
    """a map's $fence links (id1, id2, kind, pieces, mode) and its spline point positions"""
    import swsio
    R = swsio.read(sws)[1]; P = {}; links = []
    for r in R:
        sid = swsio.get(r, "script_id")
        if sid == "$spline_point#1": P[swsio.get(r, "entity_id")] = swsio.get(r, "position")
        elif sid == "$fence#1": links.append((swsio.get(r, "fence_link_id1"), swsio.get(r, "fence_link_id2"), swsio.get(r, "fence_name") or "", swsio.get(r, "fence_pieces") or "0", swsio.get(r, "mode") or "F"))
    return [l for l in links if l[0] in P and l[1] in P and l[2]], P
def _fence_lines(links, P, src, prefix):
    """links of one kind and mode that follow on (one link's end is the next one's start, and no other link of that kind
    starts or ends there) become one line, keeping its points and pieces ("exact")"""
    import collections
    G = collections.defaultdict(list)
    for l in links: G[(l[2], l[4])].append(l)
    out = []; n = 0
    for (kind, mode), E in G.items():
        o_ = collections.defaultdict(list); i_ = collections.defaultdict(list)
        for e in E: o_[e[0]].append(e); i_[e[1]].append(e)
        through = lambda v: len(o_[v]) == 1 and len(i_[v]) == 1
        seen = set()
        def walk(e):
            pts = [P[e[0]], P[e[1]]]; pcs = [e[3]]; seen.add(id(e)); v = e[1]
            while through(v) and id(o_[v][0]) not in seen: e = o_[v][0]; seen.add(id(e)); pts.append(P[e[1]]); pcs.append(e[3]); v = e[1]
            return pts, pcs
        for e in [e for e in E if not through(e[0])] + E:                    # chain starts first, then what is left (closed loops)
            if id(e) in seen: continue
            pts, pcs = walk(e); n += 1
            out.append(dict(id=f"{prefix}{n}", kind=kind, mode=mode, exact=True, pieces=pcs, pts=[[round(p[0], 3), round(p[1], 3)] for p in pts], src=src))
    return out
def stock_fences(sws, src):
    """a map's $fence links as editor fence lines (layout["fences"], 📄5.2f), each kept exactly as it was"""
    links, P = _fence_links(sws); return _fence_lines(links, P, src, "fence_s")
def _seg_d(p, a, b):
    ax, ay = a; bx, by = b; dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy or 1e-9
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2)); return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)
def diff_fences(layout, gen_p, mod_s):
    """fence changes made in the official editor, handled like objects (user, 27 Nov 17:51): links in the export but not in the
    mod's map were moved or removed, links only in the mod's map were added. A layout line that lost any link is replaced by
    what is left of it plus the new links, as exact lines."""
    gl, gP = _fence_links(gen_p); ml, mP = _fence_links(mod_s)
    key = lambda l, P: (l[2], l[3], l[4], round(P[l[0]][0], 1), round(P[l[0]][1], 1), round(P[l[1]][0], 1), round(P[l[1]][1], 1))
    gk = {key(l, gP) for l in gl}; mk = {key(l, mP): l for l in ml}
    removed = [l for l in gl if key(l, gP) not in mk]; added = [l for k, l in mk.items() if k not in gk]
    L = json.load(open(layout, encoding="utf-8")); F = L.get("fences") or []
    def on(line, l, P):                                                      # does an exported link belong to this layout line?
        if line.get("kind") != l[2] or len(line.get("pts", [])) < 2: return False
        tol = 1.0 if line.get("exact") else 3.0                               # a drawn line's last piece can overshoot its end
        return all(min(_seg_d(P[v], line["pts"][i], line["pts"][i + 1]) for i in range(len(line["pts"]) - 1)) <= tol for v in (l[0], l[1]))
    hit = {id(f) for f in F for l in removed if on(f, l, gP)}
    keep_mod = [l for l in ml if key(l, mP) in gk and any(id(f) in hit and on(f, l, mP) for f in F)]
    return dict(L=L, hit=hit, removed=removed, added=added, relink=keep_mod + added, mP=mP,
                summary=dict(changed=len(removed) + len(added), text=(f"{len(added)} links added or moved, {len(removed)} moved or removed; {len(hit)} fence lines redone" if removed or added else "no changes")))
# ---------- new map from a real place (📄5.2f): heights, OpenStreetMap and aerial photos downloaded (place.py) ----------
def _place():
    d = os.path.dirname(os.path.abspath(__file__))
    if d not in sys.path: sys.path.insert(0, d)
    import place, importlib; return importlib.reload(place)
def place_find(q): return _place().find(q)
def place_check(lat, lon): return _place().check(float(lat), float(lon))
def new_from_place(work, title, game_name, lat, lon, size, scale, play, biome, roads=True, buildings=True, photos=True, rot=0.0):
    """play: [x0, y0, x1, y1] fractions of the map square (y down = north at the top). Returns (folder, steps): the downloads
    run as job steps (their progress shows in the log), then the terrain build, roads, buildings and the editor."""
    import numpy as np
    if size not in (512, 1024, 2048): raise ValueError("Terrain size must be 512, 1024 or 2048 m.")
    if not (0.4 <= scale <= 1.0): raise ValueError("Scale must be between 0.4 and 1.")
    if biome not in BIOMES: raise ValueError("Unknown biome.")
    folder = re.sub(r"[^\w\-]+", "_", title).strip("_").lower()
    if not folder: raise ValueError("Give the map a name.")
    if os.path.exists(os.path.join(work, folder)): raise ValueError(f"A project folder {folder} already exists: choose another name.")
    x0, y0, x1, y1 = [float(v) for v in play]
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or (x1 - x0) * size < 200 or (y1 - y0) * size < 200: raise ValueError("Draw a play area of at least 200 m inside the map.")
    PL = _place(); C = int(math.ceil(size / scale)); F = PL.frame(float(lat), float(lon), C, float(rot or 0))
    tmp = os.path.join(work, "_downloads", folder); os.makedirs(tmp, exist_ok=True)
    short = folder[:12]; root = os.path.join(work, folder); cfgp = os.path.join(root, short + "_map.json"); lay = os.path.join(root, short + "_layout.json")
    say = lambda m: print(m, flush=True)
    def dl_heights():
        A, src = PL.heights(F, say)
        if np.isnan(A).any():                                               # fill gaps from the nearest cell
            from scipy import ndimage
            m = np.isnan(A); idx = ndimage.distance_transform_edt(m, return_distances=False, return_indices=True); A = A[tuple(idx)]
        np.save(os.path.join(tmp, "real.npy"), A.astype(np.float32)); json.dump(dict(F, heights=src), open(os.path.join(tmp, "frame.json"), "w"))
        return f"heights: {src}; {C} x {C} m, {float(A.min()):.0f}-{float(A.max()):.0f} m above sea level"
    def dl_osm():
        x = PL.osm(F, say=say); open(os.path.join(tmp, "place.osm"), "wb").write(x)
        O_ = PL.osm_features(x, F, scale); json.dump(O_, open(os.path.join(tmp, "osm.json"), "w"))
        f_ = O_["features"]; n = lambda k: sum(1 for f in f_ if k in f["tags"])
        return f"OpenStreetMap: {n('highway')} roads and paths, {n('building')} buildings, {n('water') + n('waterway')} water features"
    def dl_photos():
        try: b, wh = PL.naip(F, say)
        except Exception as e: return f"aerial photo: none ({e})"
        open(os.path.join(tmp, "photo.jpg"), "wb").write(b); json.dump(dict(size=wh), open(os.path.join(tmp, "photo.json"), "w")); return f"aerial photo: {wh[0]} x {wh[1]} px"
    def create():
        from scipy import ndimage
        A = np.load(os.path.join(tmp, "real.npy")); N = size + 1
        Z = ndimage.zoom(A, N / A.shape[0], order=1)[:N, :N] * scale            # plan and heights scaled alike (📄5.2c phase A)
        feats = json.load(open(os.path.join(tmp, "osm.json")))["features"] if os.path.exists(os.path.join(tmp, "osm.json")) else None
        water = _osm_water(feats, size) if feats else None; wm = _water_mask(feats or [], size)     # before the folder exists: a failure leaves nothing half made
        # (wm always an array: a place with no OpenStreetMap features saved None, and from_osm.py could not load it; user, 15 Dec)
        fo, _ = _new_map(work, title, game_name, Z.astype(np.float64), size, [x0, y0, x1, y1], biome, [], f"real place {float(lat):.5f}, {float(lon):.5f}")
        P2 = json.load(open(os.path.join(root, "project.json"), encoding="utf-8")); fr = json.load(open(os.path.join(tmp, "frame.json")))
        P2.update(place=dict(lat=float(lat), lon=float(lon), scale=scale, real_size_m=C, heights=fr.get("heights"), rot=float(rot or 0) % 360))
        L = json.load(open(lay, encoding="utf-8"))
        if os.path.exists(os.path.join(tmp, "osm.json")):
            shutil.copyfile(os.path.join(tmp, "osm.json"), os.path.join(root, short + "_osm.json")); P2["osm"] = short + "_osm.json"
            kd = os.path.join(DATA, "kits_default.json")
            if os.path.exists(kd):
                K = json.load(open(kd, encoding="utf-8")); K["assets_csv"] = paths.rel(os.path.join(DATA, "catalogue", "assets_buildings.csv"))
                json.dump(K, open(os.path.join(root, short + "_kits.json"), "w"), indent=1); P2["kits"] = short + "_kits.json"
            L["water"] = water
        if os.path.exists(os.path.join(tmp, "photo.jpg")):
            sd = os.path.join(root, "editor", "sat"); os.makedirs(sd, exist_ok=True); shutil.copyfile(os.path.join(tmp, "photo.jpg"), os.path.join(sd, "naip.jpg"))
            W_ = json.load(open(os.path.join(tmp, "photo.json")))["size"][0]; k = size / W_
            json.dump([dict(src="sat/naip.jpg", name="USGS NAIP aerial photo (downloaded with the map)", m=[k, 0, 0, -k], t=[0, size], opacity=1, visible=True)], open(os.path.join(root, "editor", "sat.json"), "w"), indent=1)
        json.dump(L, open(lay, "w"), indent=0); _save(root, P2)
        if os.path.exists(os.path.join(tmp, "osm.json")):                    # from_osm.py's bridges over water: a mask of the OSM water
            C_ = json.load(open(cfgp, encoding="utf-8"))
            np.save(os.path.join(root, "osm_water.npy"), wm); C_["osm_water_mask"] = paths.rel(os.path.join(root, "osm_water.npy"))
            json.dump(C_, open(cfgp, "w", encoding="utf-8"), indent=1)
        return f"project {fo} made: {size} m terrain at scale {scale:g} ({C} m of real ground)"
    def merge_roads():
        tl = os.path.join(tmp, "from_osm_layout.json")
        if not os.path.exists(tl): return "roads: none"
        T_ = json.load(open(tl)); L = json.load(open(lay, encoding="utf-8"))
        L["spines"] = T_.get("spines", []); L["zones"] = T_.get("zones", []); json.dump(L, open(lay, "w"), indent=0)
        return f"roads: {sum(1 for s_ in L['spines'] if s_.get('kind') == 'road')} roads, {sum(1 for s_ in L['spines'] if s_.get('kind') == 'path')} paths, {sum(1 for s_ in L['spines'] if s_.get('kind') == 'bridge')} bridges, {len(L['zones'])} lots"
    steps = [dl_heights]
    if roads or buildings: steps.append(dl_osm)
    if photos: steps.append(dl_photos)
    steps += [create, ["tools/make_terrain.py", cfgp, os.path.join(root, "build_v1"), "bridge=null"]]
    if roads: steps += [["tools/layout/from_osm.py", cfgp, os.path.join(root, short + "_osm.json"), os.path.join(root, "build_v1"), os.path.join(tmp, "from_osm_layout.json")], merge_roads,
                        ["tools/layout/standardize_roads.py", lay, "--classify-editor"]]
    if buildings: steps.append(["tools/layout/osm_buildings.py", cfgp, os.path.join(root, short + "_osm.json"), os.path.join(root, short + "_kits.json"), lay, "--margin", "50"])
    steps.append(["tools/layout/make_editor.py", cfgp, os.path.join(root, "build_v1"), os.path.join(root, "editor")])
    def keep_sources():                                                     # the downloads stay with the project (heights, OSM, photo)
        dst = os.path.join(root, "source")
        if os.path.isdir(tmp) and not os.path.exists(dst): shutil.move(tmp, dst)
        return "downloads kept in the project's source folder"
    steps.append(keep_sources)
    return folder, steps
def _osm_polys(feats, size, test):
    """OSM areas passing `test` as shapely polygons in game coordinates (y north): closed ways, and multipolygon relations
    whose outer and inner rings are joined from their member ways (big rivers and lakes are usually drawn that way)"""
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union, polygonize, linemerge
    import collections
    out = []; rel = collections.defaultdict(lambda: dict(outer=[], inner=[]))
    for f in feats:
        if not test(f["tags"]) or len(f["pts"]) < 2: continue
        P_ = [(x, size - r) for x, r in f["pts"]]
        if f.get("rel"): rel[f["rel"]]["inner" if f.get("role") == "inner" else "outer"].append(LineString(P_)); continue
        if f.get("closed") and len(P_) >= 4:
            g = Polygon(P_).buffer(0)
            if not g.is_empty: out.append(g)
    for r_ in rel.values():
        if not r_["outer"]: continue
        o = unary_union(list(polygonize(linemerge(r_["outer"]))))
        if r_["inner"]: o = o.difference(unary_union(list(polygonize(linemerge(r_["inner"])))))
        if not o.is_empty: out.append(o.buffer(0))
    return unary_union(out).intersection(box(0, 0, size, size)) if out else None
_is_water = lambda t: t.get("natural") == "water" or t.get("waterway") in ("riverbank", "dock") or t.get("landuse") in ("reservoir", "basin") or "water" in t and t.get("natural") != "wetland"
def _osm_water(feats, size):
    """OSM water as the editor's water (layout["water"]): areas as lakes, rivers drawn only as a line as rivers (20 m or the
    OSM width); levels automatic (water.py)"""
    from shapely.geometry import LineString, box
    W = dict(rivers=[], lakes=[]); A = _osm_polys(feats, size, _is_water)
    for i, g in enumerate(getattr(A, "geoms", [A]) if A is not None else []):
        if g.geom_type != "Polygon" or g.is_empty or g.area < 1500: continue
        g = g.simplify(2.0); W["lakes"].append(dict(id=f"wl_osm{i}", pts=[[round(x, 1), round(y, 1)] for x, y in list(g.exterior.coords)[:-1]], src="osm"))
    for f in feats:
        if f["tags"].get("waterway") not in ("river", "canal") or f.get("closed"): continue
        ln = LineString([(x, size - r) for x, r in f["pts"]]).intersection(box(0, 0, size, size))
        if ln.is_empty or ln.length < 50: continue
        if A is not None and ln.intersection(A.buffer(10)).length > 0.5 * ln.length: continue          # its area is already a lake
        ln = max(getattr(ln, "geoms", [ln]), key=lambda g: g.length)
        try: w = float(re.sub(r"[^\d.]", "", f["tags"].get("width", "")) or 20)
        except ValueError: w = 20.0
        pts = [[round(x, 1), round(y, 1)] for x, y in ln.coords if 0 <= x <= size and 0 <= y <= size]
        if len(pts) >= 2: W["rivers"].append(dict(id=f"wr_osm{f['id']}", pts=pts, width_m=max(6.0, min(80.0, w)), smooth=True, src="osm"))
    return W
def _water_mask(feats, size):
    """the OSM water as a 1 m raster in the map's crop frame (row 0 north), for from_osm.py's bridges"""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.new("1", (size + 1, size + 1)); d = ImageDraw.Draw(im); A = _osm_polys(feats, size, _is_water)
    for g in getattr(A, "geoms", [A]) if A is not None else []:
        if g.geom_type == "Polygon" and not g.is_empty and len(g.exterior.coords) >= 3: d.polygon([(x, size - y) for x, y in g.exterior.coords], fill=1)
    for f in feats:
        if f["tags"].get("waterway") in ("river", "canal") and not f.get("closed") and len(f["pts"]) >= 2: d.line([tuple(p) for p in f["pts"]], fill=1, width=20)
    return np.asarray(im, bool)
# ---------- File › Rescale map: a new project (a new map) at another terrain size, the old map placed in it (user, 27 Nov 22:37) ----------
def rescale_info(root, P):
    L = json.load(open(_layout_of(root), encoding="utf-8")); S = int(L.get("size_m") or 0)
    return dict(size=S, title=P.get("title") or (P.get("game_name") or "").replace("tdf_", "").replace("_", " ").title(), sizes=[z for z in (512, 1024, 2048) if z != S])
def _layout_of(root):
    c = [f for f in sorted(glob.glob(os.path.join(root, "*_layout.json"))) if os.path.basename(f).count(".") == 1]
    if not c: raise ValueError("This project has no layout.")
    return c[0]
def _membrane(Z, known, iters=80):
    """fill the unknown cells of Z with the smoothest surface through the known ones (Laplace's equation, multigrid)"""
    import numpy as np
    from scipy import ndimage
    if Z.shape[0] > 64:
        h = (Z.shape[0] + 1) // 2; Zc = np.where(known, Z, 0.0); Kc = known.astype(np.float64)
        Zp = np.pad(Zc, ((0, 2 * h - Z.shape[0]), (0, 2 * h - Z.shape[1]))); Kp = np.pad(Kc, ((0, 2 * h - Z.shape[0]), (0, 2 * h - Z.shape[1])))
        s_ = Zp.reshape(h, 2, h, 2).sum((1, 3)); k_ = Kp.reshape(h, 2, h, 2).sum((1, 3)); kc = k_ > 0
        coarse = _membrane(np.where(kc, s_ / np.maximum(k_, 1), 0.0), kc, iters)
        U = ndimage.zoom(coarse, Z.shape[0] / h, order=1)[:Z.shape[0], :Z.shape[1]]
    else: U = np.full(Z.shape, float(Z[known].mean()) if known.any() else 0.0)
    X = np.where(known, Z, U)
    for _ in range(iters):
        A = np.pad(X, 1, mode="edge"); X = np.where(known, X, (A[:-2, 1:-1] + A[2:, 1:-1] + A[1:-1, :-2] + A[1:-1, 2:]) / 4)
    return X
def rescale_height(root, P, x, y):
    """the old terrain's height at (x, y) game metres (the Rescale dialog's height picker)"""
    import numpy as np, landio
    tb = os.path.join(root, P.get("terrain_build") or "", (P.get("game_name") or "") + ".land")
    _, hm, H = landio.read_height(open(tb, "rb").read()); N = H.shape[0]
    c, r = min(N - 1, max(0, int(round(float(x))))), min(N - 1, max(0, int(round(float(y)))))
    return dict(x=c, y=r, z=round(float(H[r, c]), 2), zmin=round(float(H.min()), 2), zmax=round(float(H.max()), 2))
def rescale_project(root, P, size, off, fill, title, level=None):
    """the project as a new map of `size` m: the old map's south-west corner at off = (dx, dy) game metres in the new one
    (0 <= d <= size - old when it grows, size - old <= d <= 0 when it shrinks). Heights: the old terrain build exactly where
    it overlaps; new ground continues the edges and smooths out ("extend") or levels to the edge's typical height ("flat").
    Everything drawn moves by the offset and is cut to the new square; spawn slots, points, notes, the satellite backdrop, the
    kept road paint and the OSM data move too. The original project is not changed. Returns (folder, steps)."""
    import numpy as np, landio
    from scipy import ndimage
    from shapely.geometry import LineString, Polygon, box
    work = os.path.dirname(root); S0 = None
    lay0 = _layout_of(root); L = json.load(open(lay0, encoding="utf-8")); S0 = int(L["size_m"]); S1 = int(size)
    if S1 not in (512, 1024, 2048) or S1 == S0: raise ValueError("Choose another terrain size: 512, 1,024 or 2,048 m.")
    dx, dy = int(round(float(off[0]))), int(round(float(off[1]))); lo, hi = min(0, S1 - S0), max(0, S1 - S0)
    if not (lo <= dx <= hi and lo <= dy <= hi): raise ValueError("The old map must cover the new one or sit inside it.")
    if fill not in ("extend", "flat", "level"): raise ValueError("unknown fill")
    if fill == "level" and level is None: raise ValueError("Pick the height for the new ground (click the map).")
    tb = os.path.join(root, P.get("terrain_build") or "")
    if not os.path.exists(os.path.join(tb, (P.get("game_name") or "") + ".land")): raise ValueError("The project's terrain build is missing.")
    _, hm, H = landio.read_height(open(os.path.join(tb, P["game_name"] + ".land"), "rb").read()); H = H.astype(np.float64)   # rows south first
    N0, N1 = S0 + 1, S1 + 1
    Hn = np.full((N1, N1), np.nan)
    r0, c0 = max(0, dy), max(0, dx); r0o, c0o = max(0, -dy), max(0, -dx); n = min(N0 - r0o, N1 - r0); m = min(N0 - c0o, N1 - c0)
    Hn[r0:r0 + n, c0:c0 + m] = H[r0o:r0o + n, c0o:c0o + m]
    gap = np.isnan(Hn)
    if gap.any():
        dist = ndimage.distance_transform_edt(gap)
        F = _membrane(Hn, ~gap)                                          # the edges carried outwards as a smooth surface
        if fill in ("flat", "level"):                                    # level out to the edges' typical height, or to the height the user picked
            ring = Hn[(~gap) & ndimage.binary_dilation(gap, iterations=3)]
            G = float(level) if fill == "level" else (float(np.median(ring)) if ring.size else float(np.nanmedian(Hn)))
            span = 80.0 if fill == "flat" else max(80.0, 8.0 * float(np.percentile(np.abs(ring - G), 90)) if ring.size else 80.0)   # about 1 in 8 at most
            w = np.clip(dist / span, 0, 1); w = w * w * (3 - 2 * w); F = F * (1 - w) + G * w
        Hn[gap] = F[gap]
    # make_terrain puts the lowest point at base_height_m: heights drawn in the layout (bridge decks, water levels) move with it
    base = 8.0; dz = base - float(Hn.min())
    sh = lambda p: [round(p[0] + dx, 3), round(p[1] + dy, 3)]
    SQ = box(0, 0, S1, S1); dropped = collections.Counter()
    def line(pts):
        g = LineString([sh(p) for p in pts]).intersection(SQ) if len(pts) >= 2 else None
        if g is None or g.is_empty: return []
        parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "LineString" and q.length > 1]
        return [[[round(x, 3), round(y, 3)] for x, y in q.coords] for q in parts]
    def area(pts):
        if len(pts) < 3: return []
        g = Polygon([sh(p) for p in pts]).buffer(0).intersection(SQ)
        return [[[round(x, 3), round(y, 3)] for x, y in list(q.exterior.coords)[:-1]] for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 4]
    def inside(p): return 0 <= p[0] <= S1 and 0 <= p[1] <= S1
    def lines_of(items, key, whole=False):
        out = []
        for it in items or []:
            P_ = it.get("pts") or []
            if whole:                                                           # bridges, exact fences: kept only when wholly inside
                q = [sh(p) for p in P_]
                if q and all(inside(p) for p in q): out.append(dict(it, pts=q))
                else: dropped[key] += 1
                continue
            parts = line(P_)
            if not parts: dropped[key] += 1; continue
            for k, q in enumerate(parts):
                d = dict(it, pts=q)
                if len(parts) > 1: d["id"] = f"{it.get('id', key)}_{k}"
                if q != [sh(p) for p in P_]: d.pop("hd", None); d.pop("pieces", None)
                out.append(d)
        return out
    def areas_of(items, key):
        out = []
        for it in items or []:
            parts = area(it.get("pts") or [])
            if not parts: dropped[key] += 1; continue
            for k, q in enumerate(parts): out.append(dict(it, pts=q, **({"id": f"{it.get('id', key)}_{k}"} if len(parts) > 1 else {})))
        return out
    sp = []
    for s_ in L.get("spines", []):
        if s_.get("kind") == "bridge":
            b = lines_of([s_], "bridges", whole=True)
            for x in b:
                if "top_m" in x: x["top_m"] = round(x["top_m"] + dz, 3)
                if x.get("top_ends_m"): x["top_ends_m"] = [round(v + dz, 3) for v in x["top_ends_m"]]
            sp += b
        else: sp += lines_of([s_], "roads and paths")
    L["spines"] = sp; L["zones"] = areas_of(L.get("zones"), "lots and zones")
    bl = []
    for b in L.get("buildings", []):
        x, y = b["x"] + dx, b["y"] + dy
        if 0 <= x <= S1 and 0 <= y <= S1: bl.append(dict(b, x=round(x, 3), y=round(y, 3)))
        else: dropped["objects"] += 1
    L["buildings"] = bl
    L["fences"] = [f for f in lines_of([f for f in L.get("fences", []) if not f.get("exact")], "fences")] + lines_of([f for f in L.get("fences", []) if f.get("exact")], "fences (from the original map)", whole=True)
    if L.get("foliage"):
        F_ = L["foliage"]; F_["areas"] = areas_of(F_.get("areas"), "foliage areas"); F_["lines"] = lines_of(F_.get("lines"), "foliage lines")
    if L.get("water"):
        W = L["water"]; W["rivers"] = lines_of(W.get("rivers"), "rivers"); W["lakes"] = areas_of(W.get("lakes"), "lakes")
        for w in W["rivers"] + W["lakes"]:
            if w.get("level_m") is not None: w["level_m"] = round(w["level_m"] + dz, 3)
    if L.get("cliffs"): L["cliffs"] = lines_of(L["cliffs"], "cliffs")
    bj = os.path.join(tb, P["game_name"] + ".build.json")
    play0 = L.get("play") or (json.load(open(bj)).get("play") if os.path.exists(bj) else [S0 * 0.2, S0 * 0.2, S0 * 0.8, S0 * 0.8])
    def rect(r, inset):
        q = [r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy]; q = [max(inset, q[0]), max(inset, q[1]), min(S1 - inset, q[2]), min(S1 - inset, q[3])]
        if q[2] - q[0] < 200 or q[3] - q[1] < 200: q = [S1 * 0.2, S1 * 0.2, S1 * 0.8, S1 * 0.8]; dropped["play area (reset: it was outside the new map)"] += 1
        return [round(v, 1) for v in q]
    play1 = rect(play0, 16)
    cam1 = None
    if L.get("camera"):
        c_ = [L["camera"][0] + dx, L["camera"][1] + dy, L["camera"][2] + dx, L["camera"][3] + dy]
        cam1 = [max(play1[0], c_[0]), max(play1[1], c_[1]), min(play1[2], c_[2]), min(play1[3], c_[3])]
        if cam1[2] - cam1[0] < 100 or cam1[3] - cam1[1] < 100: cam1 = None
    folder = re.sub(r"[^\w\-]+", "_", title).strip("_").lower()
    if not folder: raise ValueError("Give the new map a name.")
    if os.path.exists(os.path.join(work, folder)): raise ValueError(f"A project called {folder} already exists: choose another name.")
    biome = P.get("biome") if P.get("biome") in BIOMES else "temperate"
    Z = Hn[::-1]                                                                # _new_map takes rows north first
    pf = [play1[0] / S1, 1 - play1[3] / S1, play1[2] / S1, 1 - play1[1] / S1]
    fo, steps = _new_map(work, title, "", Z, S1, pf, biome, [], f"rescale of {os.path.basename(root)} ({S0} -> {S1} m, offset {dx}, {dy})")
    nr = os.path.join(work, fo); short = fo[:12]; lay1 = os.path.join(nr, short + "_layout.json"); cfg1 = os.path.join(nr, short + "_map.json")
    L1 = json.load(open(lay1, encoding="utf-8")); keep = {k: L1[k] for k in ("version", "name", "size_m", "sources")}
    L.update(keep); L["play"] = play1
    if cam1: L["camera"] = cam1
    else: L.pop("camera", None)
    C = json.load(open(cfg1, encoding="utf-8")); C["smooth_sigma_m"] = 0.0                      # the heights are already the old map's: no second smoothing
    # the satellite backdrop, notes, spawn slots and points
    for sub in ("editor/sat",):
        if os.path.isdir(os.path.join(root, sub)): shutil.copytree(os.path.join(root, sub), os.path.join(nr, sub), dirs_exist_ok=True)
    sj = os.path.join(root, "editor", "sat.json")
    if os.path.exists(sj):
        SA = json.load(open(sj, encoding="utf-8"))
        for s_ in SA: s_["t"] = [s_["t"][0] + dx, s_["t"][1] + dy]
        json.dump(SA, open(os.path.join(nr, "editor", "sat.json"), "w"), indent=1)
    mk = os.path.join(root, "markup.json")
    if os.path.exists(mk):
        M = json.load(open(mk, encoding="utf-8"))
        M["notes"] = [dict(n_, x=n_["x"] + dx, y=n_["y"] + dy) for n_ in M.get("notes", []) if not n_.get("claude") and 0 <= n_["x"] + dx <= S1 and 0 <= n_["y"] + dy <= S1]
        M["strokes"] = [dict(st_, pts=[sh(p) for p in st_.get("pts", [])]) for st_ in M.get("strokes", []) if st_.get("pts")]
        json.dump(M, open(os.path.join(nr, "markup.json"), "w"), indent=1)
    P1 = json.load(open(os.path.join(nr, "project.json"), encoding="utf-8")); gpn = None
    gp = gameplay_file(root, P)
    if gp and os.path.exists(gp):
        G_ = gp_migrate(json.load(open(gp, encoding="utf-8")), P)
        for z in G_.get("zones", []): z["xy"] = sh(z["xy"])
        out_ = [z.get("name", "") for z in G_.get("zones", []) if not inside(z["xy"])]
        if out_: dropped["spawn slots or points now outside the map (move them in Gameplay)"] += len(out_)
        gpn = P1["game_name"] + "_gameplay.json"
        for c in G_.get("configs", []): c["stem"] = P1["game_name"] if c.get("stem") == P.get("game_name") else (c.get("stem") or "").replace(P.get("game_name") or "\0", P1["game_name"], 1); json.dump(G_, open(os.path.join(nr, gpn), "w"), indent=1); P1["gameplay"] = gpn
    # the original map's road paint and decals (New map › Existing map, keep), moved
    FR = json.load(open(map_config(root, P), encoding="utf-8")).get("fixed_roads") if map_config(root, P) else None
    if FR:
        od = os.path.join(nr, "original_roads"); os.makedirs(od, exist_ok=True)
        if FR.get("paint") and os.path.exists(os.path.join(MB, FR["paint"])):
            A_ = np.load(os.path.join(MB, FR["paint"])); out = {}
            for k_ in A_.files:
                a = A_[k_]; b = np.zeros((2 * S1, 2 * S1), a.dtype); R0, C0, R1, C1 = 2 * max(0, dy), 2 * max(0, dx), 2 * max(0, -dy), 2 * max(0, -dx)
                nn = min(a.shape[0] - R1, 2 * S1 - R0); mm = min(a.shape[1] - C1, 2 * S1 - C0)
                if nn > 0 and mm > 0: b[R0:R0 + nn, C0:C0 + mm] = a[R1:R1 + nn, C1:C1 + mm]
                out[k_] = b
            np.savez_compressed(os.path.join(od, "original_road_paint.npz"), **out)
        if FR.get("decals") and os.path.exists(os.path.join(MB, FR["decals"])):
            D_ = [dict(d_, pts=[sh(p) for p in d_["pts"]]) for d_ in json.load(open(os.path.join(MB, FR["decals"])))]
            json.dump([d_ for d_ in D_ if any(inside(p) for p in d_["pts"])], open(os.path.join(od, "original_road_decals.json"), "w"))
        C["fixed_roads"] = dict(paint=paths.rel(os.path.join(od, "original_road_paint.npz")), decals=paths.rel(os.path.join(od, "original_road_decals.json")), _why="the original map's road paint and decals, moved by the rescale")
    # the original map's ground painting (New map › Existing map), moved; the new ground has none (`_coverage` 0: export paints it)
    GO = json.load(open(map_config(root, P), encoding="utf-8")).get("ground_original") if map_config(root, P) else None
    if GO and os.path.exists(os.path.join(MB, GO)):
        A_ = np.load(os.path.join(MB, GO)); out = {}
        for k_ in A_.files:
            a = A_[k_]
            if a.ndim != 2 or a.dtype.kind == "U": out[k_] = a; continue
            f_ = a.shape[0] / S0; b = np.zeros((int(round(f_ * S1)), int(round(f_ * S1))), a.dtype)
            R0, C0, R1, C1 = int(f_ * max(0, dy)), int(f_ * max(0, dx)), int(f_ * max(0, -dy)), int(f_ * max(0, -dx))
            nn = min(a.shape[0] - R1, b.shape[0] - R0); mm = min(a.shape[1] - C1, b.shape[1] - C0)
            if nn > 0 and mm > 0: b[R0:R0 + nn, C0:C0 + mm] = a[R1:R1 + nn, C1:C1 + mm]
            out[k_] = b
        np.savez_compressed(os.path.join(nr, "original_ground.npz"), **out); C["ground_original"] = paths.rel(os.path.join(nr, "original_ground.npz"))
    # OSM data and kits (New map › A real place, Generate buildings): features moved into the new map's frame
    oj = rel(root, P["osm"]) if P.get("osm") else None
    if oj and os.path.exists(oj):
        C0_ = json.load(open(map_config(root, P), encoding="utf-8")); s0 = C0_["scale"]; half = C0_["terrain_m"] / s0 / 2; cx_, cr_ = C0_["terrain_centre_crop"]; x0_, rS_ = cx_ - half, cr_ + half
        O_ = json.load(open(oj, encoding="utf-8"))
        for f_ in O_.get("features", []):
            f_["pts"] = [(round((x - x0_) * s0 + dx, 2), round(S1 - ((rS_ - r) * s0 + dy), 2)) for x, r in f_["pts"]]
        json.dump(O_, open(os.path.join(nr, short + "_osm.json"), "w")); P1["osm"] = short + "_osm.json"
        if P.get("kits") and os.path.exists(rel(root, P["kits"])): shutil.copyfile(rel(root, P["kits"]), os.path.join(nr, short + "_kits.json")); P1["kits"] = short + "_kits.json"
        np.save(os.path.join(nr, "osm_water.npy"), _water_mask(O_["features"], S1)); C["osm_water_mask"] = paths.rel(os.path.join(nr, "osm_water.npy"))
    json.dump(C, open(cfg1, "w", encoding="utf-8"), indent=1); json.dump(L, open(lay1, "w"), indent=0)
    for k_ in ("lighting", "modes", "place"): 
        if P.get(k_): P1[k_] = P[k_]
    P1["title"] = title; P1["rescaled_from"] = dict(project=os.path.basename(root), size=S0, offset=[dx, dy], fill=fill, level=level, when=time.strftime("%Y-%m-%d %H:%M"))
    json.dump(P1, open(os.path.join(nr, "project.json"), "w", encoding="utf-8"), indent=1)
    note = "; ".join(f"{v} {k}" for k, v in dropped.items())
    steps = steps + [lambda: f"rescaled {S0} -> {S1} m (old map at {dx}, {dy}; new ground: {fill}{f' at {float(level):.1f} m' if fill == 'level' else ''})" + (f"; cut off or removed: {note}" if note else "; nothing cut off") + (f"; drawn heights moved {dz:+.2f} m" if abs(dz) > 0.005 else "")]
    return fo, steps
# ---------- first run: an empty projects folder gets a starter map, so the editor opens on something (📄5.2f packaging) ----------
def starter_project(work):
    """a 1,024 m map of gentle hills ("My first map"), made and built now; the editor then opens New map once"""
    import numpy as np, subprocess
    from scipy import ndimage
    rs = np.random.RandomState(7); Z = np.zeros((1025, 1025))
    for sig, amp in ((160, 28.0), (60, 9.0), (20, 2.0)):
        n = ndimage.gaussian_filter(rs.standard_normal((1025, 1025)), sig, mode="wrap"); Z += amp * n / (n.std() or 1)
    folder, steps = _new_map(work, "My first map", "tdf_my_first_map", Z, 1024, [0.2, 0.2, 0.8, 0.8], "temperate", [], "the starter map (first run)")
    for st in steps:
        r = subprocess.run([sys.executable, "-u"] + st, cwd=MB, capture_output=True, text=True)
        if r.returncode: raise RuntimeError(f"the starter map could not be built: {(r.stdout + r.stderr)[-600:]}")
    open(os.path.join(paths.HOME, "first_run"), "w").write("open New map once\n")
    return os.path.join(work, folder)
def new_from_existing(work, title, game_name, stock, biome, roads="convert"):
    """a stock map's terrain, building records and roads as a new project. roads: "convert" = recognised as editor roads
    (roadrec.py, experimental), "keep" = its road paint and decals kept as they are (export.py fixed_roads), "none" """
    import numpy as np, landio, swsio
    g = prefs_get().get("game_dir"); from_file = stock.startswith("file:")
    if from_file:                                       # a loose map: a mod's, the official editor's, or a .land chosen with Browse (user 14 Dec)
        base = stock[5:]
        if base.lower().endswith(".land"): base = base[:-5]
        if not os.path.exists(base + ".land"): raise ValueError(f"No map at {base}.land")
        m_ = re.search(r"[\\/]dlc[\\/]([^\\/]+)[\\/]basis[\\/]spawns$", os.path.dirname(base))
        src, nm = (m_.group(1) if m_ else ""), os.path.basename(base)     # a mod's DLC map (dlc/Canada/basis/spawns): that DLC's mission
    else:
        if not g: raise ValueError("The game was not found: set its folder in File › Preferences.")
        sys.path.insert(0, HERE); import gamepak
        src, _, nm = stock.rpartition("/")                  # "base/8th_mission" or "Legion/<map>"
        base = gamepak.extract_map(g, nm, src or "base", paths.CACHE)
    stock = nm
    size, hm, H = landio.read_height(open(base + ".land", "rb").read())
    lim = struct.unpack_from("<10f", open(base + ".limits", "rb").read(), 0) if os.path.exists(base + ".limits") else None
    play = [0.15, 0.15, 0.85, 0.85]
    for r_ in ([lim[1:5], lim[6:10]] if lim else []):                  # the play area; a map whose play area is unset (some made in the
        px0, py0, px1, py1 = r_                                        # official editor: all zero) takes the other rectangle, else a default
        if 0 <= px0 and 0 <= py0 and px1 <= size and py1 <= size and px1 - px0 >= 200 and py1 - py0 >= 200:
            play = [px0 / size, 1 - py1 / size, px1 / size, 1 - py0 / size]; break
    blds = []
    if os.path.exists(base + ".sws"):
        for i, r in enumerate(swsio.read(base + ".sws")[1]):
            sid = str(swsio.get(r, "script_id"))
            if "buildings.txt#" not in sid: continue
            q = swsio.get(r, "orientation"); x, y, z = swsio.get(r, "position")
            blds.append(dict(id=f"stock_{i}", type=sid.split("#")[-1], x=round(x, 3), y=round(y, 3), yaw_deg=round(math.degrees(-2 * math.atan2(q[0], q[3])) % 360, 2), hand=True, src="stock:" + os.path.basename(stock)))
    rr = _roadrec(); spines = []
    if roads == "convert": spines = rr.recognise(base + ".land", base + ".sws" if os.path.exists(base + ".sws") else None, src="stock:" + os.path.basename(stock))
    fences = stock_fences(base + ".sws", "stock:" + os.path.basename(stock)) if os.path.exists(base + ".sws") else []
    folder, steps = _new_map(work, title, game_name, H[::-1].astype(np.float64), size, play, biome, blds, "existing map " + os.path.basename(stock), spines=spines, fences=fences)
    root = os.path.join(work, folder)                                 # the map's own ground painting and lighting (user, 27 Nov 22:58)
    g_ = rr.keep_ground(base + ".land", os.path.join(root, "original_ground.npz"), strip_roads=(roads == "convert"))       # "keep": the road layers stay as they were (export then leaves out the kept road paint)
    cfgp_ = os.path.join(root, json.load(open(os.path.join(root, "project.json"), encoding="utf-8"))["map"])
    C_ = json.load(open(cfgp_, encoding="utf-8")); C_["ground_original"] = paths.rel(os.path.join(root, "original_ground.npz")); C_["_why_ground"] = f"the original map's ground painting ({len(g_['tiles'])} tiles), kept as it was"
    json.dump(C_, open(cfgp_, "w", encoding="utf-8"), indent=1)
    P_ = json.load(open(os.path.join(root, "project.json"), encoding="utf-8")); P_["lighting"] = dict(name=nm, source=src or "base", env=None)
    if from_file:                                                     # its own lighting file, copied into the project (not in the game's files)
        P_.pop("lighting")
        if os.path.exists(base + ".lighting"):
            lf = os.path.join(root, "original.lighting"); shutil.copyfile(base + ".lighting", lf)
            try: env = _gamepak().parse_lighting(open(lf, "rb").read()) or {}
            except Exception: env = {}
            P_["lighting"] = dict(env.items(), name=nm + " (its own)", source="file", file=paths.rel(lf))
        P_["imported_from"] = base.replace("\\", "/") + ".land"
    json.dump(P_, open(os.path.join(root, "project.json"), "w", encoding="utf-8"), indent=1)
    Gz = zones_from_stock(base + ".zones.swp", nm, P_.get("game_name"))
    if os.path.exists(base + ".swt"):                                 # the map's own script, for a Custom configuration (📄5.2g §6)
        shutil.copyfile(base + ".swt", os.path.join(root, (P_.get("game_name") or "map") + "_stock.swt"))
        if os.path.exists(base + ".set"): shutil.copyfile(base + ".set", os.path.join(root, (P_.get("game_name") or "map") + "_stock.set"))   # its skirmish settings (game type, factions)
        if Gz is not None and not Gz.get("configs"):                 # no standard mode fits: a Custom configuration that starts from it
            Gz["configs"].append(dict(id="c1", mode="custom", name="Custom (from " + nm + ")", stem=P_.get("game_name"), slots={}, opt={},
                                      plays_as=stock_role(nm, src or "base"), start_from="stock",
                                      units=units_from_stock(base + ".units.swp", Gz) if os.path.exists(base + ".units.swp") else []))   # its pre-placed units, kept as they are
    P_["stock"] = dict(name=nm, source=src or "base"); json.dump(P_, open(os.path.join(root, "project.json"), "w", encoding="utf-8"), indent=1)
    for c_ in (Gz or {}).get("configs", []):
        if c_.get("mode") == "custom" and c_.get("plays_as") == "campaign": c_["stem"] = nm        # it replaces the stock mission: its own name
    if Gz: json.dump(Gz, open(os.path.join(root, (P_.get("game_name") or "map") + "_gameplay.json"), "w", encoding="utf-8"), indent=1)
    if roads == "keep":
        k = rr.keep_original(base + ".land", base + ".sws" if os.path.exists(base + ".sws") else None, os.path.join(root, "original_roads"))
        cfgp = os.path.join(root, json.load(open(os.path.join(root, "project.json"), encoding="utf-8"))["map"])
        cfg = json.load(open(cfgp, encoding="utf-8")); R_ = paths.rel
        cfg["fixed_roads"] = dict(paint=R_(k["paint"]), decals=R_(k["decals"]), _why="the original map's road paint and decals, kept as they are (New map, 📄5.2f)")
        json.dump(cfg, open(cfgp, "w", encoding="utf-8"), indent=1)
    return folder, steps
# ---------- a stock map's zones as editor zones and configurations (New map › Existing map; user 28 Nov 11:16) ----------
# stock name -> (zone type, slot key, index in that slot); "skip" = helpers the export places itself
_ZRULES = [(r"player(\d)_spwn", "player_start", lambda m: (f"p{m[1]}", None)), (r"point_(\d+)", "capture_point", lambda m: ("points", int(m[1]) - 1)),
    (r"point_?\d+a", "skip", None), (r"heli([12])_(\d+)", "heli_point", lambda m: (f"heli{m[1]}", int(m[2]) - 1)), (r"arty([12])_(\d+)", "arty_point", lambda m: (f"arty{m[1]}", int(m[2]) - 1)),
    (r"(heli|arty)\d+_\d+|all_\d+|all|temp", "skip", None),
    (r"point(\d+)", "capture_point", lambda m: ("points", int(m[1]) - 1)),
    (r"spawn_(\d)", "sector_start", lambda m: ("start", int(m[1]) - 1)), (r"spawn_(\d)_zone", "start_area", lambda m: ("start_area", int(m[1]) - 1)), (r"spawn_(\d)_ally", "ally_start", lambda m: ("ally", int(m[1]) - 1)),
    (r"spawn_(\d)_tech", "tech_start", lambda m: ("tech_start", int(m[1]) - 1)), (r"tech_(\d)_(\d)", "tech_point", lambda m: ("tech", (int(m[1]) - 1) * 3 + int(m[2]) - 1)),
    (r"evac_(\d)", "pullout", lambda m: ("pullout", int(m[1]) - 1)), (r"retreat_(\d)", "escape", lambda m: ("escape", int(m[1]) - 1)),
    (r"supply_(\d)_base_(\d)", "supply_base", lambda m: ("supply", (int(m[1]) - 1) * 4 + int(m[2]) - 1)), (r"concentrator_?(\d+)", "gather", lambda m: ("gather", int(m[1]) - 1)),
    (r"patrol_?(\d+)", "patrol_stop", lambda m: ("patrol", int(m[1]) - 1)), (r"civ_(\d+)", "civ_stop", lambda m: ("civ", int(m[1]) - 1)),
    (r"civ_come", "civ_entry", lambda m: ("civ_entry", None)), (r"civ_supply", "civ_stop", lambda m: ("civ_supply", None)), (r"civ_fuel", "civ_stop", lambda m: ("civ_fuel", None)),
    (r"mar_spawn_(\d)", "marauder_entry", lambda m: ("mar_entry", int(m[1]) - 1)), (r"mar_go_(\d)_(\d)", "marauder_stop", lambda m: ("mar_stop", (int(m[1]) - 1) * 4 + int(m[2]) - 1)),
    (r"enc_1_check", "distress_check", lambda m: ("enc_check", None)), (r"way_(\d+)", "route_stop", lambda m: ("route", int(m[1]) - 1)),
    (r"zone_(\d+)", "checkpoint", lambda m: ("checkpoints", int(m[1]) - 1)), (r"ambush_(\d+)", "ambush", lambda m: ("ambush", int(m[1]) - 1)),
    (r"exit", "exit", lambda m: ("exit", None)), (r"convoy_(\d)", "convoy_spot", lambda m: ("convoy", int(m[1]) - 1)),
    (r"abandon_(\d)", "abandoned", lambda m: None)]
def _stock_mode(nm, names):
    n = nm.lower()
    if n.startswith("dlc2_"):
        if n.endswith("_capture"): return "up_capture"
        if "_domination" in n: return "up_domination"
        if "total_elimination" in n: return "up_elimination"
        if "convoy_1" in names and "way_1" in names: return "up_convoy"
        return None
    if all(f"player{i}_spwn" in names for i in (1, 2, 3, 4)) and any(re.fullmatch(r"point_?\d+", x) for x in names):
        return "domination_2v2" if "2vs2" in n else "domination_1v1"
    return None
def zones_from_stock(zpath, stock_name, game_name):
    """the stock .zones.swp as gameplay v2: every zone becomes an editor zone (typed by its name, the stock name and kind kept for
    export); a map of a known mode also gets a configuration with its slots filled (others keep their own script: zones only)"""
    import swsio
    if not os.path.exists(zpath): return None
    recs = swsio.read(zpath)[1]; G = _gp_empty({}); names = {str(swsio.get(r, "name")) for r in recs}
    mode = _stock_mode(stock_name, names); dom = bool(mode and mode.startswith("domination")); slots = {}; starts = {}; spots = []
    T_ = gpdefs()["zone_types"]
    for r in recs:
        nm = str(swsio.get(r, "name")); x, y = [float(v) for v in swsio.get(r, "position")[:2]]
        q = swsio.get(r, "orientation") or [0, 0, 0, 1]; yaw = round(math.degrees(-2 * math.atan2(q[0], q[3])) % 360, 1)
        circle = "Circle" in str(swsio.get(r, "script_id")); kind = str(swsio.get(r, "type") or "passive")
        m_ = re.fullmatch(r"spawn_(\d)_placement_(\d)", nm)
        if m_: spots.append((int(m_[1]), int(m_[2]), x, y)); continue
        ztype, slot = "plain_circle" if circle else "plain", None
        for rx, ty, f in _ZRULES:
            m = re.fullmatch(rx, nm)
            if not m: continue
            if ty == "skip": ztype = "skip" if mode else ztype     # helpers: only left out where the export makes them again
            else: ztype, slot = ty, (f(m) if mode and f else None)
            break
        if ztype == "gather" and dom: ztype = "skip"                # Domination's gathering zones are the export's helpers
        if ztype == "skip": continue
        zid = f"z{len(G['zones']) + 1}"
        z = dict(id=zid, type=ztype, name=nm, xy=[round(x, 1), round(y, 1)], yaw_deg=yaw, stock_name=nm, stock_kind=kind, stock_active=str(swsio.get(r, "active") or "deactive"),
                 stock_record=[list(f) for f in r])                 # the whole stock record: its links to the map's objects and its own radii stay (test 30)
        if (T_.get(ztype, {}).get("shape") == "circle") != circle: z["shape"] = "circle" if circle else "rect"     # the stock map's own shape wins
        if circle: z["r"] = round(float(swsio.get(r, "radius") or 10), 1)
        else: z["size"] = [round(float(swsio.get(r, "size.x") or 10), 1), round(float(swsio.get(r, "size.y") or 10), 1)]
        G["zones"].append(z)
        if ztype == "sector_start": starts[nm[-1]] = z
        if slot:
            k, i = slot
            if i is None: slots[k] = zid
            else: a = slots.setdefault(k, []); a += [None] * (i + 1 - len(a)); a[i] = zid
    for n_, m_, x, y in sorted(spots):                     # unit spots: local offsets of their start
        z = starts.get(str(n_))
        if not z: continue
        t = math.radians(z["yaw_deg"]); c, s = math.cos(t), math.sin(t); dx, dy = x - z["xy"][0], y - z["xy"][1]
        z.setdefault("spots", []).append([round(dx * c + dy * s, 1), round(-dx * s + dy * c, 1)])
    if mode:
        M = gpdefs()["modes"][mode]; opt = {}
        for g in M.get("optional", []): opt[g["key"]] = any(slots.get(s["key"]) for s in g["slots"])
        if "points" in slots: slots["points"] = [v for v in slots["points"] if v]
        if mode in ("up_capture", "up_convoy") and slots.get("points"): slots["point"] = slots.pop("points")[0]       # one capture point
        G["configs"].append(dict(id="c1", mode=mode, name=M["name"] + " (from " + stock_name + ")", stem=game_name, slots=slots, opt=opt))
    G["source"] = dict(stock=stock_name, mode=mode, zones=len(recs))
    return G
def square_crop(A):
    """the centred square of a heightmap that is not square (user report 13 Dec: an 893 x 891 image was refused); the New map
    preview draws the same square (Math.floor offsets), so the play area fractions match"""
    h, w = A.shape[:2]; n = min(h, w); y0, x0 = (h - n) // 2, (w - n) // 2
    return A[y0:y0 + n, x0:x0 + n]
def new_from_heightmap(work, title, game_name, data, lo, hi, size, play, biome):
    """data: image bytes; lo/hi: metres for black/white (None for float TIFF); size: 512/1024/2048 m; play: [x0, y0, x1, y1] as
    fractions of the image (0..1, image top = north); returns (folder, steps) - steps make the terrain build and the editor."""
    import numpy as np, io
    from PIL import Image
    if size not in (512, 1024, 2048): raise ValueError("Terrain size must be 512, 1024 or 2048 m.")
    if biome not in BIOMES: raise ValueError("Unknown biome.")
    folder = re.sub(r"[^\w\-]+", "_", title).strip("_").lower(); game = re.sub(r"[^\w]+", "_", game_name or ("tdf_" + folder)).strip("_").lower()
    if not folder: raise ValueError("Give the map a name.")
    root = os.path.join(work, folder)
    if os.path.exists(root): raise ValueError(f"A project folder {folder} already exists: choose another name.")
    im = Image.open(io.BytesIO(data)); A = np.array(im)
    if A.ndim == 3: A = A[..., :3].mean(-1)
    A = A.astype(np.float64)
    A = square_crop(A)                                                   # not square: the centred square (the New map preview shows the same)
    if im.mode == "F": Z = A
    else:
        if lo is None or hi is None: raise ValueError("Say what black and white mean in metres.")
        Z = lo + A / (65535.0 if (A.max() > 255 or im.mode.startswith("I")) else 255.0) * (hi - lo)
    return _new_map(work, title, game_name, Z, size, play, biome, [], "heightmap")
def _new_map(work, title, game_name, Z, size, play, biome, blds, source, spines=None, fences=None):
    """Z: heights in metres, row 0 = north, any square size (resampled to size + 1)"""
    import numpy as np
    if size not in (512, 1024, 2048): raise ValueError("Terrain size must be 512, 1024 or 2048 m.")
    if biome not in BIOMES: raise ValueError("Unknown biome.")
    folder = re.sub(r"[^\w\-]+", "_", title).strip("_").lower(); game = re.sub(r"[^\w]+", "_", game_name or ("tdf_" + folder)).strip("_").lower()
    if not folder: raise ValueError("Give the map a name.")
    root = os.path.join(work, folder)
    if os.path.exists(root): raise ValueError(f"A project folder {folder} already exists: choose another name.")
    from scipy import ndimage
    N = size + 1
    if Z.shape[0] != N: Z = ndimage.zoom(Z, (N - 1) / (Z.shape[0] - 1), order=1)[:N, :N]
    if Z.shape[0] < N: Z = np.pad(Z, ((0, N - Z.shape[0]), (0, N - Z.shape[1])), mode="edge")
    Z = Z - Z.min()                                                   # the map's lowest point at 0 (make_terrain adds base_height_m)
    x0, y0, x1, y1 = [float(v) for v in play]
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or (x1 - x0) * size < 200 or (y1 - y0) * size < 200: raise ValueError("Draw a play area of at least 200 m inside the terrain.")
    os.makedirs(root); B = BIOMES[biome]; R_ = paths.rel
    np.save(os.path.join(root, "dem.npy"), Z.astype(np.float32)); np.save(os.path.join(root, "zero.npy"), np.zeros((N, N), np.uint8))
    json.dump({"placements": []}, open(os.path.join(root, "buildings_empty.json"), "w"))
    # crop frame = image pixels at 1 m (scale 1): crop x = column, crop row = image row (north at the top); play box in crop coords
    bd = os.path.join(HERE, "bridge_default.json")
    cfg = dict(name=game, dem=R_(os.path.join(root, "dem.npy")), dem_landform=R_(os.path.join(root, "dem.npy")), scale=1.0, terrain_m=size, terrain_centre_crop=[size / 2, size / 2], base_height_m=8.0, smooth_sigma_m=1.0,
               play_crop=[round(x0 * size), round(y0 * size), round(x1 * size), round(y1 * size)], camera_inset_m=50, vial={"outside_play": 30, "rules": [[32, 14], [25, 12]]},
               layers=B["layers"], stock_lighting=B["stock_lighting"], template_sws=B["template_sws"], bridge_template_sws=B["template_sws"], out_dir=R_(os.path.join(root, "build_v1")),
               road_mask=R_(os.path.join(root, "zero.npy")), buildings=R_(os.path.join(root, "buildings_empty.json")), guide_outlines=[], paint_guide=False,
               _why="made by the map editor's New map from " + source + " (📄5.2f); biome " + biome)
    if os.path.exists(bd): cfg["bridge"] = json.load(open(bd, encoding="utf-8"))
    cfg.update(biome_cfg(B))
    short = folder[:12]; cfgp = os.path.join(root, short + "_map.json"); json.dump(cfg, open(cfgp, "w", encoding="utf-8"), indent=1)
    play_g = [round(x0 * size, 1), round((1 - y1) * size, 1), round(x1 * size, 1), round((1 - y0) * size, 1)]
    lay = os.path.join(root, short + "_layout.json")
    json.dump(dict(version=1, name=game, size_m=size, play=play_g, spines=spines or [], zones=[], buildings=blds, fences=fences or [], foliage=dict(default=dict(preset="auto", grass_tiles=True), areas=[], lines=[]), sources={"tool": "map editor New map", "from": source}), open(lay, "w"), indent=0)
    os.makedirs(os.path.join(root, "editor")); json.dump({"map": os.path.basename(cfgp), "tools": []}, open(os.path.join(root, "editor", "tools.json"), "w"), indent=1)
    json.dump([], open(os.path.join(root, "editor", "sat.json"), "w"))
    json.dump(dict(terrain_build="build_v1", game_name=game, title=title, biome=biome, map=os.path.basename(cfgp), grade_mode="dem", created=time.strftime("%Y-%m-%d %H:%M")), open(os.path.join(root, "project.json"), "w", encoding="utf-8"), indent=1)
    steps = [["tools/make_terrain.py", cfgp, os.path.join(root, "build_v1"), "bridge=null"],          # cfg "bridge" is export's deck settings, not a bridge to cut in
             ["tools/layout/make_editor.py", cfgp, os.path.join(root, "build_v1"), os.path.join(root, "editor")]]
    return folder, steps

# ---------- export history: a small record per export instead of a full build (user, 26 Nov) ----------
import gzip
def archive_export(root, layout, P):
    d = os.path.join(root, "exports"); os.makedirs(d, exist_ok=True); le = P.get("last_export") or {}
    rec = dict(when=le.get("when"), kind=le.get("kind", "final"), terrain_build=P.get("terrain_build"), modes=le.get("modes"), game_name=P.get("game_name"), layout=json.load(open(layout, encoding="utf-8")))
    gp = gameplay_file(root, P)
    if gp and os.path.exists(gp): rec["gameplay"] = json.load(open(gp, encoding="utf-8"))
    f = os.path.join(d, time.strftime("%Y%m%d_%H%M%S") + ".json.gz")
    with gzip.open(f, "wt", encoding="utf-8") as fh: json.dump(rec, fh, separators=(",", ":"))
    return f"export record kept: exports/{os.path.basename(f)} ({os.path.getsize(f) // 1024} KB)"
def export_history(root):
    out = []
    for f in sorted(glob.glob(os.path.join(root, "exports", "*.json.gz")), reverse=True):
        try:
            with gzip.open(f, "rt", encoding="utf-8") as fh: r = json.load(fh)
            L = r.get("layout", {}); out.append(dict(file=os.path.basename(f), when=r.get("when"), kind=r.get("kind") or ("final" if r.get("modes") else "quick"), terrain_build=r.get("terrain_build"), modes=r.get("modes") or [],
                roads=sum(1 for s in L.get("spines", []) if s.get("kind") == "road"), buildings=len(L.get("buildings", [])), kb=os.path.getsize(f) // 1024))
        except Exception: pass
    return out
def restore_export(root, layout, P, fname):
    f = os.path.join(root, "exports", os.path.basename(fname))
    if not os.path.exists(f): raise ValueError("No such export record.")
    with gzip.open(f, "rt", encoding="utf-8") as fh: r = json.load(fh)
    snapshot(root, layout, "restore")
    tmp = layout + ".tmp"; json.dump(r["layout"], open(tmp, "w"), indent=0); os.replace(tmp, layout)
    msg = [f"layout from the export of {r.get('when')} restored (the one before is in layout_history)"]
    if r.get("gameplay") is not None:
        gameplay_put(root, P, r["gameplay"]); msg.append("gameplay restored")
    if r.get("terrain_build") and r["terrain_build"] != P.get("terrain_build") and os.path.isdir(os.path.join(root, r["terrain_build"])):
        P2 = _P(root); P2["terrain_build"] = r["terrain_build"]; _save(root, P2); msg.append(f"terrain set back to {r['terrain_build']}")
    return msg

# ---------- clean up old builds: deleted for real (user, 26 Nov: _to_delete is a rule for Claude, not for the editor) ----------
def cleanup_plan(root, P):
    if P.get("terrain_guessed"): return dict(error="Set this map's terrain build first (File › Map settings): it is only guessed now, and the clean-up keeps the terrain.")
    keep = {}
    tb = P.get("terrain_build")
    if tb: keep[tb] = "the terrain the next export grades into"
    le = (P.get("last_export") or {}).get("build")
    if le: keep[le] = "the last export (Import compares against it)"
    for n in ("build_export",):
        if os.path.isdir(os.path.join(root, n)): keep.setdefault(n, "the current export")
    ld = os.path.join(root, "editor_saves", "last_deploy.json"); name = P.get("game_name")     # the build now in the mod folder (deploy.py's fingerprint)
    if name and os.path.exists(ld):
        want = json.load(open(ld)).get(name)
        for b in builds_all(root):
            if b not in keep and want and sha(os.path.join(root, b, name + ".sws")) == want: keep[b] = "what the mod folder holds now (Import compares against it)"
    texts = ""
    for f in glob.glob(os.path.join(root, "*.json")) + [os.path.join(MB, "tools", "mcp", "maps.json")]:
        try: texts += open(f, encoding="utf-8").read()
        except Exception: pass
    for b in re.findall(r"build_[A-Za-z0-9_]+", texts):
        if os.path.isdir(os.path.join(root, b)) and b not in keep: keep[b] = "named in the map's settings or the AI tools' map list"
    tdeps = [b for b in builds_all(root) if b.endswith("ig") or b.startswith("build_hm")]
    hist = [h.get("from") for h in P.get("terrain_history", [])] + [h.get("to") for h in P.get("terrain_history", [])]
    move = []
    for b in builds_all(root):
        if b in keep: continue
        if b in hist: keep[b] = "an earlier terrain (Map settings can switch back)"; continue
        sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(os.path.join(root, b)) for f in fs)
        move.append(dict(build=b, mb=round(sz / 1e6)))
    return dict(keep=[dict(build=k, why=v) for k, v in keep.items()], move=move, total_mb=sum(m["mb"] for m in move))
def builds_all(root):
    return sorted(os.path.basename(d) for d in glob.glob(os.path.join(root, "build_*")) if os.path.isdir(d))
def cleanup_apply(root, P, names):
    """deletes the builds the user confirmed (names), only those the plan offers"""
    plan = cleanup_plan(root, P)
    if plan.get("error"): return plan
    ok = {m["build"]: m["mb"] for m in plan["move"]}; done = [n for n in names if n in ok]
    for n in done: shutil.rmtree(os.path.join(root, n))
    return dict(ok=True, deleted=len(done), mb=sum(ok[n] for n in done))

# ---------- preferences: the game install and its mods folder, found automatically (📄5.2f milestone 3) ----------
PREFS = paths.PREFS
GAME_DIR_GLOB = "Terminator*Defiance*"
def _steam_libraries():
    roots = []
    try:
        import winreg
        for hive, key, val in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k: roots.append(os.path.normpath(winreg.QueryValueEx(k, val)[0]))
            except OSError: pass
    except ImportError: pass
    roots += [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    libs = []
    for r in roots:
        if not os.path.isdir(r): continue
        libs.append(r); vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if os.path.exists(vdf):
            for m in re.finditer(r'"path"\s+"([^"]+)"', open(vdf, encoding="utf-8", errors="replace").read()):
                libs.append(os.path.normpath(m.group(1).replace("\\\\", "\\")))
    for d in "CDEFGHIJ":                                   # common library folders on other drives
        for sub in (r"SteamLibrary", r"Steam", r"Games\Steam", r"Program Files (x86)\Steam"):
            p = f"{d}:\\{sub}"
            if os.path.isdir(p): libs.append(p)
    out = []
    for l in libs:
        if l not in out: out.append(l)
    return out
def is_game_dir(p):
    return bool(p) and os.path.isdir(p) and (os.path.isdir(os.path.join(p, "mods")) or bool(glob.glob(os.path.join(p, "*.exe"))))
def find_game():
    for lib in _steam_libraries():
        for g in sorted(glob.glob(os.path.join(lib, "steamapps", "common", GAME_DIR_GLOB))):
            if is_game_dir(g): return g
    return None
def prefs_get():
    P = {}
    try: P = json.load(open(PREFS, encoding="utf-8"))
    except Exception: pass
    g = P.get("game_dir"); how = "set in Preferences"
    if not is_game_dir(g):
        g = find_game(); how = "found automatically" if g else "not found"
    mods = os.path.join(g, "mods") if g else None
    py = sys.executable
    if os.path.basename(py).lower() == "pythonw.exe": py = os.path.join(os.path.dirname(py), "python.exe")
    return dict(game_dir=g, mods_dir=mods if mods and os.path.isdir(mods) else None, how=how, saved=P.get("game_dir"),
                port=paths.port(), default_port=paths.DEFAULT_PORT,
                mcp=dict(name="TDFDMapTools", command=py, args=[os.path.join(MB, "tools", "mcp", "maptools_mcp.py")]))   # one server, TDFDMapTools (user, 13 Dec 21:43)   # any MCP client (user, 10 Dec 15:24: not tied to one)
# ---------- Game › Lighting (📄5.2f): the look of a stock map, read from the user's own game files ----------
def _gamepak():
    d = os.path.dirname(os.path.abspath(__file__))
    if d not in sys.path: sys.path.insert(0, d)
    import gamepak, importlib; return importlib.reload(gamepak)
def lighting_list():
    g = prefs_get().get("game_dir")
    if not g: raise ValueError("The game was not found: set its folder in File › Preferences.")
    gp = _gamepak(); cache = os.path.join(paths.CACHE, "lightings.json")
    key = [["v2"]] + sorted([os.path.basename(p), os.path.getmtime(p)] for p in gp._paks(g)) + [[d] for d in gp.dlcs(g)]
    try:
        C = json.load(open(cache))
        if C.get("key") == json.loads(json.dumps(key)): return C["list"]
    except Exception: pass
    L = gp.lightings(g); os.makedirs(os.path.dirname(cache), exist_ok=True); json.dump(dict(key=key, list=L), open(cache, "w"))
    return L
def lighting_get(root, P):
    """the project's lighting: its own choice, else the biome's (the file New map started from)"""
    gp = _gamepak(); cur = P.get("lighting")
    if cur: return dict(choice=cur, default=False)
    cfg = map_config(root, P); env = None
    try:
        C = json.load(open(cfg, encoding="utf-8")); src = os.path.join(MB, C["stock_lighting"] + ".lighting") if C.get("stock_lighting") else None
        if src and os.path.exists(src): env = gp.parse_lighting(open(src, "rb").read())
    except Exception: pass
    return dict(choice=dict(name="(the biome's)", source="", **(env or {})), default=True)
def lighting_put(root, P, body):
    P2 = _P(root)
    if not body or not body.get("name"): P2.pop("lighting", None)
    else: P2["lighting"] = dict(name=body["name"], source=body.get("source") or "base", env=body.get("env"), colours=body.get("colours"))
    _save(root, P2); return lighting_get(root, P2)
def write_lighting(P, out, name):
    """export step: the chosen stock lighting into the export (else the biome's, already there)"""
    L = P.get("lighting")
    if not L: return "lighting: the biome's"
    if L.get("file"):                                                # an imported mod map's own lighting, kept in the project
        f = os.path.join(MB, L["file"])
        if not os.path.exists(f): raise RuntimeError(f"STOP: the map's own lighting file is missing ({f}): choose a lighting in Map › Lighting.")
        shutil.copyfile(f, os.path.join(out, name + ".lighting")); return f"lighting: {L['name']}"
    g = prefs_get().get("game_dir")
    if not g: raise RuntimeError("STOP: the game was not found, so the chosen lighting cannot be read: set its folder in File › Preferences.")
    b = _gamepak().read_lighting(g, L["name"], L.get("source"))
    open(os.path.join(out, name + ".lighting"), "wb").write(b); return f"lighting: {L['name']} ({L.get('env') or '?'})"
# ---------- Game › Minimap: the drawn minimap (Final export, gameplay.py) or the user's own picture ----------
MM_PREVIEW = "minimap_preview"
def minimap_info(root, P):
    name = P.get("game_name"); d = os.path.join(root, "build_export", "minimaps"); le = P.get("last_export") or {}
    have = [v for v in ("", "_b", "_f") if os.path.exists(os.path.join(d, f"{name}{v}.png"))]
    pv = os.path.join(root, MM_PREVIEW, f"{name}_b.png")
    return dict(variants=have, when=le.get("when") if have else None, custom=os.path.exists(os.path.join(root, "minimap_custom.png")),
                edge=P.get("minimap_edge", True), preview=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(pv))) if os.path.exists(pv) else None)
def minimap_draw(root, P, layout, cid=None, edge=None, workshop=None):
    """Game › Minimap › Draw now (user, 13 Dec: not only at Final export): the three pictures as minimap.py draws them at export, from the
    layout as it is now (buildings, trees, play area, the configuration's spawns and points) on the terrain, roads and lots of the
    last export (else the terrain build). Written to <project>/minimap_preview; the export's own files are not touched."""
    import numpy as np, landio, scene, importlib, minimap
    if getattr(minimap, "_mt", None) != os.path.getmtime(minimap.__file__):     # the editor keeps running across updates of minimap.py: reload it when it changed
        minimap = importlib.reload(minimap); minimap._mt = os.path.getmtime(minimap.__file__)    # (13 Dec: "make() got an unexpected keyword argument 'workshop'")
    name = P.get("game_name")
    if edge is not None and bool(edge) != P.get("minimap_edge", True):         # the "transparent outside the play area" box: kept for exports too
        P2 = json.load(open(os.path.join(root, "project.json"), encoding="utf-8")) if os.path.exists(os.path.join(root, "project.json")) else {}
        P2["minimap_edge"] = bool(edge); _save(root, P2); P["minimap_edge"] = bool(edge)
    cands = [b for b in ("build_export", P.get("terrain_build")) if b and os.path.exists(os.path.join(root, b, f"{name}.land"))]
    if not cands: raise ValueError("This map has no terrain build yet: make or export the map first.")
    B = os.path.join(root, cands[0])
    _, hm, H = landio.read_height(open(os.path.join(B, name + ".land"), "rb").read()); H = H.astype(np.float64)
    lim = np.frombuffer(open(os.path.join(B, name + ".limits"), "rb").read(), "<f4").copy()
    L = json.load(open(layout, encoding="utf-8"))
    if L.get("play"): lim[1:5] = L["play"]
    sc = scene.load(layout)
    G = gameplay_get(root, P); doms = [c for c in G.get("configs", []) if c["mode"] in ("domination_1v1", "domination_2v2")]
    c = next((q for q in doms if q["id"] == cid), doms[0] if doms else None); marks = []; hdr = None
    if c:
        V = dom_v1(G, c); hdr = os.path.join(DATA, "domination", V["template"] + ".dds")
        marks = [(p_["xy"], (228, 228, 228, 255)) for p_ in V["points"]] + [(v["xy"], minimap.spawn_colour(k[6], c["mode"] == "domination_2v2", SIDES["1"]["slots"])) for k, v in V["spawns"].items()]
    if not hdr or not os.path.exists(hdr): hdr = next(os.path.join(DATA, "domination", f) for f in sorted(os.listdir(os.path.join(DATA, "domination"))) if f.endswith(".dds"))
    cust = os.path.join(root, "minimap_custom.png"); out = os.path.join(root, MM_PREVIEW); said = []
    minimap.make(B, name, name, sc, H, lim, hdr, marks, cust if os.path.exists(cust) else None, lambda *a: said.append(" ".join(map(str, a))), out=out, edge=P.get("minimap_edge", True), workshop=workshop)
    return dict(ok=True, preview=True, config=(c or {}).get("name") or (c or {}).get("mode"), ground=cands[0], note="; ".join(said))
WS_LAYERS = ("tint", "grid", "cells", "poi", "cull", "name")
WS_FILE = "workshop_preview.jpg"
def workshop_picture(root, P, layout, opts, cid=None):
    """Game › Workshop picture (user, 13 Dec 19:42): a picture for the map's Steam Workshop page, apart from the game's minimaps, with
    the layers the user ticks: tint (the lobby's colour grading, else the ground's own colours), grid (lines and stars), cells (the
    grid shading), poi (spawns and capture points of a Domination configuration), cull (outside the play area: the dotted design).
    -> <project>/workshop_preview.jpg (1024 px); the choice is kept in project.json; Final export (Game ready) copies it to the mod folder."""
    last = P.get("workshop_layers") or {}                                # layers not given keep the last choice (the AI tools may set only some)
    o = {k: bool(opts[k]) if k in opts else bool(last.get(k, k != "cull")) for k in WS_LAYERS}
    title = str(opts["title"] if "title" in opts else (P.get("workshop_title") or P.get("title") or "")).strip()[:60]
    P2 = json.load(open(os.path.join(root, "project.json"), encoding="utf-8")) if os.path.exists(os.path.join(root, "project.json")) else {}
    P2["workshop_layers"] = o; P2["workshop_title"] = title; _save(root, P2)
    r = minimap_draw(root, P, layout, cid, None, dict(o, title=title, path=os.path.join(root, WS_FILE)))
    return dict(ok=True, layers=o, config=r.get("config"), ground=r.get("ground"))
def workshop_info(root, P):
    f = os.path.join(root, WS_FILE)
    return dict(layers=dict({k: k != "cull" for k in WS_LAYERS}, **(P.get("workshop_layers") or {})),
                title=P.get("workshop_title") or P.get("title") or (P.get("game_name") or "").replace("tdf_", "").replace("_", " ").title(),
                when=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(f))) if os.path.exists(f) else None)
def minimap_file(root, P, v, custom=False, preview=False):
    if custom: return os.path.join(root, "minimap_custom.png")
    if v == "_workshop": return os.path.join(root, WS_FILE)
    if v not in ("", "_b", "_f"): raise ValueError("no such minimap")
    return os.path.join(root, MM_PREVIEW if preview else os.path.join("build_export", "minimaps"), f"{P.get('game_name')}{v}.png")
def minimap_custom_put(root, data):
    import io
    from PIL import Image
    if not data: p = os.path.join(root, "minimap_custom.png")
    else:
        try: im = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception: raise ValueError("That file is not a picture the editor can read (PNG or JPEG).")
        note = "cropped to a square" if im.width != im.height else ""; s = min(im.size); im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2)).resize((1280, 1280), Image.LANCZOS)
        tmp = os.path.join(root, "minimap_custom.png.tmp"); im.save(tmp, "PNG"); os.replace(tmp, os.path.join(root, "minimap_custom.png"))
        return dict(ok=True, custom=True, note=note)
    if os.path.exists(p): os.replace(p, p + ".old")                     # kept aside, not deleted
    return dict(ok=True, custom=False)
# ---------- Start menu and desktop shortcuts (user, 10 Dec 15:40: nothing installs them; the editor offers them once, and
# File › Preferences adds or removes them). Windows only: made and removed with Windows' own shortcut object (PowerShell, WScript.Shell).
SC_NAME = "TDF Map Editor.lnk"
def _sc_dirs():
    if sys.platform != "win32": return {}
    import ctypes
    def known(csidl):
        buf = ctypes.create_unicode_buffer(260)
        return buf.value if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 else None
    return {k: v for k, v in (("start", known(2)), ("desktop", known(16))) if v}      # CSIDL_PROGRAMS, CSIDL_DESKTOPDIRECTORY (the real ones, also when redirected)
def _sc_target():
    """what a shortcut starts: this copy's own start file (a Workshop download keeps its folder when Steam updates it)"""
    for f in (os.path.join(MB, "Start map editor.bat"), os.path.join(MB, "tools", "layout", "run_editor2.bat")):
        if os.path.exists(f): return f
    return None
def shortcuts_get():
    D = _sc_dirs(); P = {}
    try: P = json.load(open(PREFS, encoding="utf-8"))
    except Exception: pass
    return dict(supported=bool(D) and bool(_sc_target()), target=_sc_target(), asked=bool(P.get("shortcuts_asked")),
                **{k: os.path.exists(os.path.join(d, SC_NAME)) for k, d in D.items()})
def shortcuts_put(body):
    """Arguments are cleared: CreateShortcut opens an existing .lnk of the same name and keeps its arguments (12 Dec: the old
    install.bat's powershell arguments ended up passed to Start map editor.bat). body: {start: bool, desktop: bool} (missing keys: left as they are); always remembers that the question was answered"""
    import subprocess
    D = _sc_dirs(); T = _sc_target(); done = []
    for k, d in D.items():
        if k not in body: continue
        f = os.path.join(d, SC_NAME)
        if body[k]:
            env = dict(os.environ, SC_FILE=f, SC_TARGET=T, SC_DIR=os.path.dirname(T), SC_ICON=os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "imageres.dll") + ",109")
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                "$s = New-Object -ComObject WScript.Shell; $l = $s.CreateShortcut($env:SC_FILE); $l.TargetPath = $env:SC_TARGET; $l.Arguments = ''; "
                                "$l.WorkingDirectory = $env:SC_DIR; $l.Description = 'TDF Map Editor'; $l.IconLocation = $env:SC_ICON; $l.Save()"],
                               env=env, capture_output=True, text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0 or not os.path.exists(f): raise ValueError(f"The {k} shortcut could not be made: {(r.stderr or r.stdout).strip()[:200]}")
            done.append(f"{k}: added")
        elif os.path.exists(f):
            os.remove(f); done.append(f"{k}: removed")            # our own shortcut file, removed because the user unticked it
    P = {}
    try: P = json.load(open(PREFS, encoding="utf-8"))
    except Exception: pass
    P["shortcuts_asked"] = True; json.dump(P, open(PREFS, "w", encoding="utf-8"), indent=1)
    return dict(shortcuts_get(), done=done)
def prefs_put(body):
    g = (body.get("game_dir") or "").strip()
    if g and not is_game_dir(g): raise ValueError("That folder does not look like the game's install folder (it has no mods folder and no .exe).")
    P = {}
    try: P = json.load(open(PREFS, encoding="utf-8"))
    except Exception: pass
    if "game_dir" in body:
        if g: P["game_dir"] = os.path.normpath(g)
        else: P.pop("game_dir", None)
    if "port" in body:
        try: v = int(body.get("port") or paths.DEFAULT_PORT)
        except (TypeError, ValueError): raise ValueError("The port is a number from 1024 to 65535.")
        if not 1024 <= v <= 65535: raise ValueError("The port is a number from 1024 to 65535.")
        if v == paths.DEFAULT_PORT: P.pop("port", None)
        else: P["port"] = v
    json.dump(P, open(PREFS, "w", encoding="utf-8"), indent=1)
    return prefs_get()
