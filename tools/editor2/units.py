"""units.py - the unit stamp's catalogue, read from the user's own game files (📄5.2f item 3h, version 2 step 2).

  python units.py build <game dir> <out dir>      # writes <out>/catalogue.json and <out>/img/*.png (icons and top-down silhouettes)
  python units.py build-mod <game dir> <out dir> <mod folder>   # a mod's added unit types -> <out>/mods/<mod>.json (step 4)

Nothing from the game ships with the editor: the first time the Unit stamp opens, this reads the game's archives (base game and
DLCs, later archives winning, as gamepak.py) and the English text pak:
  scripts/species/{cars,tanks,helicopters,squads}.xml   the unit types (sysname, mesh, icons, crew, members, driving classes)
  *_upgrade_presets.xml, inventory_items.xml, *_upgrades.xml, infantry_training.xml   what a preset puts in a unit (expand())
  forces.xml                                             the teams and their colours
  localization/en/basis_en.pak locale/<table>.xml        the names players see
A unit record in a map's .units.swp (📄2b) stores the preset's expansion, as the official editor writes it: upgrade_id is the
preset's own engine/armour/gun columns, then for every inventory item (inventory_items + hidden_inventory_items) the item's
upgrades that belong to this unit; squads: the preset's upgrades, each training's upgrades, each item's squad upgrades.
Checked against every stock map (2 Dec): 99.6 % of the 1,896 units with a preset match (the rest predate a table change).
Silhouettes: the unit's chassis model seen from above (model x forward, y left, z up), one pixel per 8 cm; helicopters keep their
rotors. Squads have no model of their own: their members are drawn as dots by the editor."""
import os, re, sys, io, json, glob, zipfile, html
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gamepak

TABLES = ("cars", "tanks", "helicopters", "squads")
CLS = {"cars": "car", "tanks": "tank", "helicopters": "heli"}
DRIVE = {"cars": "vehicle", "tanks": "tank", "helicopters": "heli"}         # squads.xml driving_classes that may crew each table
FACTION = [("Lgn", "Legion"), ("Fnd", "Founders"), ("Res", "Movement"), ("Int", "Integrators"), ("Cart", "Cartel"), ("Mar", "Marauders"),
           ("Civ", "Civilians"), ("civil", "Civilians"), ("Vlad", "Characters"), ("Stone", "Characters")]
PX_M = 12.5                                                                   # silhouette pixels per metre

def sheets(x):
    """Excel 2003 XML -> {sheet name: [[cell, ...], ...]}; ss:Index gaps filled with ''"""
    out = {}
    for m in re.finditer(r'<Worksheet ss:Name="([^"]*)">(.*?)</Worksheet>', x, re.S):
        rows = []
        for r in re.finditer(r'<Row[^>]*?(?:/>|>(.*?)</Row>)', m.group(2), re.S):
            row = []
            for c in re.finditer(r'<Cell([^>]*?)(?:/>|>(.*?)</Cell>)', r.group(1) or "", re.S):
                i = re.search(r'ss:Index="(\d+)"', c.group(1))
                if i:
                    while len(row) < int(i.group(1)) - 1: row.append("")
                d = re.search(r'<Data[^>]*>(.*?)</Data>', c.group(2) or "", re.S)
                row.append(html.unescape(re.sub(r"<[^>]+>", "", d.group(1))) if d else "")
            rows.append(row)
        out[html.unescape(m.group(1))] = rows
    return out

def table(raw):
    """the first sheet as {sysname: {column: value}}; '#' rows are section headings"""
    sh = next(iter(sheets(raw).values())); h = [c.strip() for c in sh[0]]
    return {r[0].strip(): dict(zip(h, [c.strip() for c in r] + [""] * (len(h) - len(r)))) for r in sh[1:] if r and r[0].strip() and not r[0].startswith("#")}

L = lambda s: [x.strip() for x in (s or "").split(",") if x.strip()]

class Game:
    """the game's files: archives (base, then each DLC's own, later winning) and loose mod folders laid over them (step 4)"""
    def __init__(self, game, mods=()):
        self.ix = gamepak._index(game)
        for d in gamepak.dlcs(game): self.ix.update(gamepak._index(game, d, own_only=True))
        self.mods = list(mods); self.game = game
    def read(self, path):
        p = path.replace("\\", "/").lower()
        for m in reversed(self.mods):                                       # a mod's loose file wins (basis/<path>)
            f = os.path.join(m, "basis", *p.split("/"))
            if os.path.exists(f): return open(f, "rb").read()
        e = self.ix.get(p)
        return gamepak._read(e) if e else None
    def table(self, name):
        b = self.read(f"scripts/species/{name}.xml")
        return table(b.decode("utf-8", "replace")) if b else {}
    def names(self):
        """English names: {table: {sysname: name}} from localization/en/*.pak (base and DLCs)"""
        out = {}
        for p in sorted(glob.glob(os.path.join(self.game, "localization", "en", "*.pak")) + glob.glob(os.path.join(self.game, "dlc", "*", "localization", "en", "*.pak"))):
            try:
                with zipfile.ZipFile(p) as z:
                    z.setpassword(gamepak.PASSWORD)
                    for i in z.infolist():
                        m = re.match(r"locale/(\w+)\.xml$", i.filename)
                        if not m or m.group(1) not in TABLES + ("infantry_training", "inventory_items"): continue
                        x = z.read(i).decode("utf-8", "replace")
                        for a, b in re.findall(r'<Data ss:Type="String">([^<]*)</Data></Cell>\s*<Cell[^>]*><Data ss:Type="String">([^<]*)</Data>', x):
                            out.setdefault(m.group(1), {})[a.strip()] = html.unescape(b).strip()
            except (zipfile.BadZipFile, OSError, KeyError): continue
        for m in self.mods:                                                 # a mod's own names (loose locale tables)
            for f in glob.glob(os.path.join(m, "localization", "en", "**", "locale", "*.xml"), recursive=True):
                t = os.path.basename(f)[:-4]
                if t not in TABLES: continue
                x = open(f, encoding="utf-8", errors="replace").read()
                for a, b in re.findall(r'<Data ss:Type="String">([^<]*)</Data></Cell>\s*<Cell[^>]*><Data ss:Type="String">([^<]*)</Data>', x):
                    out.setdefault(t, {})[a.strip()] = html.unescape(b).strip()
        return out

class Rules:
    """what the official editor writes for a preset (module docstring)"""
    def __init__(self, G):
        self.P = {t: G.table(f"{CLS.get(t, 'squad')}_upgrade_presets") for t in TABLES}
        self.UP = {f"{c}_{k}_upgrades": G.table(f"{c}_{k}_upgrades") for c in ("car", "tank", "heli") for k in ("engine", "armor", "gun")}
        self.UP["squad_upgrades"] = G.table("squad_upgrades"); self.IT = G.table("inventory_items"); self.TR = G.table("infantry_training")
    def expand(self, tb, unit, preset):
        row = self.P.get(tb, {}).get(preset) or {}; ups = []
        if tb == "squads":
            ups = [("squad_upgrades", u) for u in L(row.get("upgrades"))]
            for tr in L(row.get("trainings")): ups += [("squad_upgrades", u) for u in L(self.TR.get(tr, {}).get("upgrades"))]
            for it in L(row.get("upgrade_items")): ups += [("squad_upgrades", u) for u in L(self.IT.get(it, {}).get("squad_upgrades")) if self.UP["squad_upgrades"].get(u, {}).get("squad_sysname") == unit]
            return dict(upgrade_id="".join(f"@scripts/species/{f}.txt#{u}" for f, u in ups), trainings=row.get("trainings", ""), upgrade_items=row.get("upgrade_items", ""))
        c = CLS[tb]
        for k in ("engine", "armor", "gun"): ups += [(f"{c}_{k}_upgrades", u) for u in L(row.get(k))]
        for it in L(row.get("inventory_items")) + L(row.get("hidden_inventory_items")):
            for k in ("engine", "armor", "gun"):
                f = f"{c}_{k}_upgrades"; ups += [(f, u) for u in L(self.IT.get(it, {}).get(f)) if self.UP[f].get(u, {}).get("unit_sysname") == unit]
        return dict(upgrade_id="".join(f"@scripts/species/{f}.txt#{u}" for f, u in ups), inventory=",".join(L(row.get("inventory_items"))))
    def training_upgrades(self, trs):
        return "".join(f"@scripts/species/squad_upgrades.txt#{u}" for t in trs for u in L(self.TR.get(t, {}).get("upgrades")))

def faction(sysname, row):
    n = (row.get("nationality") or "").strip()
    if n.lower().startswith("hero"): return "Characters"
    for p, f in FACTION:
        if sysname.lower().startswith(p.lower()): return f
    return n.title() if n else "Other"

def silhouette(G, mesh):
    """the model seen from above -> (PIL RGBA image, white on clear, [length, width] m, [x0, y0] m of the image corner from the unit's origin)"""
    import numpy as np, modl
    from PIL import Image, ImageDraw
    b = G.read(mesh)
    if not b: return None
    m = modl.parse(b); W = []
    for n in m.nodes:
        M = np.array(n.matrix, float).reshape(4, 4); W.append(M @ W[n.parent] if n.parent >= 0 else M)
    skip = re.compile(r"burn|destr|damag|lod[1-9]|shadow|collis|_low", re.I); T = []
    for me in m.meshes:
        nd = m.nodes[me.node] if me.node < len(m.nodes) else None
        if nd is not None and (skip.search(nd.name) or skip.search(nd.layer or "")): continue
        if not me.indices: continue
        P = np.array(me.positions, float).reshape(-1, 3); P = np.c_[P, np.ones(len(P))] @ (W[me.node] if nd is not None else np.eye(4))
        T.append(P[np.array(me.indices).reshape(-1, 3)][:, :, :2])
    if not T: return None
    T = np.concatenate(T); lo = T.reshape(-1, 2).min(0); hi = T.reshape(-1, 2).max(0)
    w, h = [max(2, int(np.ceil(v * PX_M)) + 2) for v in (hi - lo)]
    im = Image.new("L", (w, h), 0); d = ImageDraw.Draw(im)
    for t in T: d.polygon([((x - lo[0]) * PX_M + 1, (hi[1] - y) * PX_M + 1) for x, y in t], fill=255)
    out = Image.new("RGBA", im.size, (255, 255, 255, 0)); out.putalpha(im); im = out                       # white, see-through around it: the editor tints it
    return im, [round(float(hi[0] - lo[0]), 2), round(float(hi[1] - lo[1]), 2)], [round(float(lo[0]), 2), round(float(hi[1]), 2)]

def icon(G, pic):
    from PIL import Image
    if not pic: return None
    b = G.read("textures/ui/pictures/tech_pic/" + pic.replace("\\", "/") + ".dds")
    if not b: return None
    try: return Image.open(io.BytesIO(b)).convert("RGBA")
    except Exception: return None

def build(game, out, mods=(), say=print, source="game", only_new=None, cat_path=None):
    """out: the units cache (img/ inside); only_new: keys already listed (a mod's import keeps only the unit types it adds);
    cat_path: where the catalogue goes (default out/catalogue.json; a mod's: out/mods/<mod>.json)"""
    G = Game(game, mods); R = Rules(G); names = G.names(); os.makedirs(os.path.join(out, "img"), exist_ok=True)
    pref = "" if source == "game" else re.sub(r"[^A-Za-z0-9_]", "_", source) + "__"
    forces = G.table("forces"); teams = [dict(id=k, color="#" + (r.get("color") or "888888")[-6:]) for k, r in forces.items()]
    squads = G.table("squads"); cat = []; nimg = 0
    for tb in TABLES:
        T = G.table(tb); say(f"{tb}: {len(T)}")
        for sn, r in T.items():
            if only_new is not None and f"{tb}:{sn}" in only_new: continue
            e = dict(key=f"{tb}:{sn}", table=tb, sysname=sn, name=names.get(tb, {}).get(sn) or sn.replace("_", " "), faction=faction(sn, r), source=source)
            e["presets"] = [dict(n=p, **R.expand(tb, sn, p)) for p, pr in R.P.get(tb, {}).items() if (pr.get("squad_sysname") if tb == "squads" else pr.get("unit_sysname")) == sn]
            fn = pref + re.sub(r"[^A-Za-z0-9_.-]", "_", f"{tb}_{sn}")
            if tb == "squads":
                e["members"] = [[a.split(":")[0].strip(), int(a.split(":")[1]) if ":" in a and a.split(":")[1].strip().isdigit() else 1] for a in L(r.get("members"))]
                e["drives"] = L(r.get("driving_classes"))
                e["trainings"] = [dict(n=k, name=names.get("infantry_training", {}).get(k) or k.replace("_", " ")) for k, t in R.TR.items() if sn in L(t.get("squads"))]
                pic = r.get("hover_image_player") or r.get("garrison_pic")
            else:
                e["crew"] = r.get("crew", ""); e["drive"] = DRIVE[tb]; pic = r.get("tech_pic")
                try: s = silhouette(G, r.get("mesh", ""))
                except Exception as ex: s = None; say(f"  {sn}: no silhouette ({type(ex).__name__}: {ex})")
                if s:
                    im, e["size"], e["corner"] = s; im.save(os.path.join(out, "img", fn + "_top.png")); e["top"] = fn + "_top.png"; nimg += 1
            ic = icon(G, pic)
            if ic: ic.save(os.path.join(out, "img", fn + "_icon.png")); e["icon"] = fn + "_icon.png"
            cat.append(e)
    doc = dict(version=1, made_from=source, teams=teams, units=cat, training_upgrades={k: L(t.get("upgrades")) for k, t in R.TR.items()},
               behaviors=["normal", "aggressive", "defensive"], ai_types=["script", "patrol", "mobile", "mobile-invader", "ambush", "defender", "dummy"])
    cp = cat_path or os.path.join(out, "catalogue.json"); os.makedirs(os.path.dirname(cp), exist_ok=True)
    tmp = cp + ".tmp"; json.dump(doc, open(tmp, "w", encoding="utf-8"), indent=0, ensure_ascii=False); os.replace(tmp, cp)
    say(f"catalogue: {len(cat)} unit types, {nimg} silhouettes, {sum(1 for e in cat if e.get('icon'))} icons -> {out}")
    return doc

def mod_dirs(game, mods_dir=None):
    """installed mods (folders with a mod.json or a basis folder); the Mod Manager's own folder holds its merged copies, not a mod's"""
    md = mods_dir or os.path.join(game, "mods"); out = []
    for d in sorted(glob.glob(os.path.join(md, "*"))):
        if not os.path.isdir(d) or os.path.exists(os.path.join(d, "tdfmm_manager.txt")): continue
        if os.path.exists(os.path.join(d, "mod.json")) or os.path.isdir(os.path.join(d, "basis")): out.append(d)
    return out
def mod_name(d):
    try: return json.load(open(os.path.join(d, "mod.json"), encoding="utf-8-sig")).get("name") or os.path.basename(d)
    except Exception: return os.path.basename(d)
def scan_mods(game, stock_keys, mods_dir=None):
    """mods whose unit tables add unit types: [{folder, name, new: n, tables}]"""
    out = []
    for d in mod_dirs(game, mods_dir):
        sp = os.path.join(d, "basis", "scripts", "species"); new = set(); tbs = []
        for tb in TABLES:
            f = os.path.join(sp, tb + ".xml")
            if not os.path.exists(f): continue
            tbs.append(tb)
            try: new |= {f"{tb}:{k}" for k in table(open(f, encoding="utf-8", errors="replace").read())} - set(stock_keys)
            except Exception: continue
        if new: out.append(dict(folder=os.path.basename(d), name=mod_name(d), new=len(new), tables=tbs))
    return out

if __name__ == "__main__":                 # build <game> <out> | build-mod <game> <out> <mod folder>
    if len(sys.argv) >= 4 and sys.argv[1] == "build": build(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 5 and sys.argv[1] == "build-mod":
        stock = {e["key"] for e in json.load(open(os.path.join(sys.argv[3], "catalogue.json"), encoding="utf-8"))["units"]}
        m = sys.argv[4]; src = os.path.basename(os.path.normpath(m))
        build(sys.argv[2], sys.argv[3], mods=[m], source=src, only_new=stock, cat_path=os.path.join(sys.argv[3], "mods", re.sub(r"[^A-Za-z0-9_]", "_", src) + ".json"))
    else: print(__doc__)
