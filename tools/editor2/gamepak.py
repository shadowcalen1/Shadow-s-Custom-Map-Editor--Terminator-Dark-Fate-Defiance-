"""gamepak.py - read stock maps straight from the user's own game install (user, 27 Nov 08:01: New map from an existing map
pulls the map from the game files themselves; nothing from the game ships with the editor).

The game's .pak files are password zips (📄3, Tools/gamedata/pakx.py); later paks override earlier ones. Base content:
basis.pak, then the other paks in the game folder in name order. A DLC's maps: the base paks, then dlc/<name>/basis.pak and
its patches. Listing the 37 paks takes about a second; a map is extracted on demand into work/_gamecache/<source>/.
"""
import os, re, glob, struct, zipfile, shutil

PASSWORD = b"oKoo$]bnGTKJLMNBA9A"
MAP_EXT = (".land", ".sws", ".limits", ".zones.swp", ".swt", ".set", ".units.swp")   # zones, script and settings: imported as zones and configurations (📄5.2f 3b)

def _paks(game, dlc=None):
    root = sorted(f for f in os.listdir(game) if f.lower().endswith(".pak") and f.lower() != "basis.pak")
    out = [os.path.join(game, "basis.pak")] + [os.path.join(game, f) for f in root]
    if dlc:
        d = os.path.join(game, "dlc", dlc)
        out += [os.path.join(d, "basis.pak")] + [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".pak") and f.lower() != "basis.pak"]
    return [p for p in out if os.path.exists(p)]

def dlcs(game):
    return sorted(os.path.basename(d) for d in glob.glob(os.path.join(game, "dlc", "*")) if os.path.exists(os.path.join(d, "basis.pak")))

def _index(game, dlc=None, own_only=False):
    """{lower path: (pak, entry name, size)}, later paks winning; own_only: only entries from the DLC's own paks"""
    out = {}; own = set(_paks(game, dlc)) - set(_paks(game)) if dlc else None
    for p in _paks(game, dlc):
        if own_only and own is not None and p not in own: continue
        try:
            with zipfile.ZipFile(p) as z:
                for i in z.infolist():
                    if not i.is_dir(): out[i.filename.lower()] = (p, i.filename, i.file_size)
        except (zipfile.BadZipFile, OSError): continue
    return out

def _read(entry, n=None):
    p, name, _ = entry
    with zipfile.ZipFile(p) as z:
        z.setpassword(PASSWORD)
        with z.open(name) as f: return f.read(n) if n else f.read()

def maps(game):
    """every stock map: [{name, source ("base" or a DLC), size_m, records}]"""
    out = []
    for src in [None] + dlcs(game):
        ix = _index(game, src, own_only=bool(src))
        for k, e in sorted(ix.items()):
            m = re.match(r"spawns/([^/]+)\.land$", k)
            if not m: continue
            try: h = _read(e, 64); size = struct.unpack_from("<I", h, h.find(b"HEAD") + 4)[0]
            except Exception: size = None
            out.append(dict(name=os.path.basename(e[1])[:-5], source=src or "base", size_m=size, records=("spawns/" + m.group(1) + ".sws") in ix))
    return out

def extract_map(game, name, source, dest_root):
    """the map's .land, .sws and .limits into dest_root/<source>/ -> base path (without extension)"""
    dlc = None if source in (None, "", "base") else source
    ix = _index(game, dlc); d = os.path.join(dest_root, source or "base"); os.makedirs(d, exist_ok=True)
    base = os.path.join(d, name); got = 0
    for ext in MAP_EXT:
        e = ix.get(("spawns/" + name + ext).lower())
        if not e: continue
        tmp = base + ext + ".tmp"; open(tmp, "wb").write(_read(e)); os.replace(tmp, base + ext); got += 1
    if not os.path.exists(base + ".land"): raise ValueError(f"The map {name} is not in the game files ({source or 'base'}).")
    return base

def parse_lighting(b):
    """a .lighting file (📄2b): u8 15, 13 floats, the sky environment's name (null-terminated, at 0x35), then 27 floats. Three
    of those are RGB colours (at +4, +28 and +92 after the name; which is sun, ambient and fog is not pinned down: shown as
    the look's colours)."""
    if len(b) < 0x36 + 108: return None
    e = b.index(b"\0", 0x35); env = b[0x35:e].decode("latin1", "replace"); p = e + 1
    if len(b) < p + 108: return None
    col = lambda o: [round(max(0.0, min(1.0, v)), 3) for v in struct.unpack_from("<3f", b, p + o)]
    return dict(env=env, colours=[col(4), col(28), col(92)])

def lightings(game):
    """every stock map's lighting: [{name, source, env, colours}] (cached per install in work/_gamecache/lightings.json)"""
    key = [[p, os.path.getmtime(p)] for p in _paks(game)] + [[d] for d in dlcs(game)]
    out = []
    for src in [None] + dlcs(game):
        ix = _index(game, src, own_only=bool(src))
        for k, e in sorted(ix.items()):
            m = re.match(r"spawns/([^/]+)\.lighting$", k)
            if not m: continue
            try: L = parse_lighting(_read(e))
            except Exception: L = None
            if L: out.append(dict(name=os.path.basename(e[1])[:-9], source=src or "base", **L))
    return out

def read_lighting(game, name, source):
    """the stock map's .lighting bytes"""
    dlc = None if source in (None, "", "base") else source
    e = _index(game, dlc).get(("spawns/" + name + ".lighting").lower())
    if not e: raise ValueError(f"The lighting of {name} is not in the game files ({source or 'base'}).")
    return _read(e)
