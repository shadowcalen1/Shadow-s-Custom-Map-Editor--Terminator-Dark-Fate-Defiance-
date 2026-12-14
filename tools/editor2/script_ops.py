"""script_ops.py - Custom configurations and their scripts in a project, and their export (📄5.2g §6, phase 2; 📄5.2h §8; 📄5.2j §4).

Storage, in the map folder: <game>_script_<config id>.json (the script model, script/model.py) per Custom configuration, and
<game>_messages.json (the map's messages, objectives and dialogs) with audio/ (their .wav files), shared by its configurations.
Export of a Custom configuration (export_steps): tools/layout/custom.py writes the zones under their own names, the .set
(Skirmish), the minimaps and an empty units file; then the script is compiled into <stem>.swt; after deploy the map's text
rows go into the mod's tables (the stock table plus the map's rows, listed for the Mod Manager's merge) and each line's .wav is
converted to the stock format (48 kHz, mono, 24-bit PCM) at sounds/dialogs/<map>/<key>$<n>.wav."""
import os, re, json, time, shutil, struct, wave
HERE = os.path.dirname(os.path.abspath(__file__)); MB = os.path.abspath(os.path.join(HERE, "..", ".."))
DATA = os.path.join(MB, "tools", "data")
import sys
sys.path.insert(0, HERE)
import paths
from script import swt, model, check as script_check
from script.compile import compile_script
from script.importer import import_script

CAT_DIR = os.path.join(paths.CACHE, "script")
DEFAULT_PORTRAIT = "Portrait_Captain.dds"          # every stock message row has a portrait; one without shows nothing (test 30)

def catalogue():
    f = os.path.join(CAT_DIR, "catalogue.json")
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else None

def catalogue_build_steps(game_dir):
    if not game_dir: raise ValueError("The game folder is not set (File › Preferences): the script catalogue is read from the game's files.")
    return [["tools/editor2/script/catalogue.py", "build", game_dir, CAT_DIR]]

# ---------- zones: every zone of the map under its own name ----------
def zone_names(G):
    """zone id -> export name: the editor name made file-safe (lower case, letters, digits, _), unique (a number added)"""
    out, used = {}, set()
    for z in G.get("zones", []):                        # a stock map's zones keep their exact stock names (its script names them)
        if z.get("stock_name") and z["stock_name"] not in used: out[z["id"]] = z["stock_name"]; used.add(z["stock_name"])
    for z in G.get("zones", []):
        if z["id"] in out: continue
        nm = re.sub(r"[^a-z0-9_]+", "_", (z.get("name") or z["id"]).lower()).strip("_") or z["id"]
        b, k = nm, 2
        while nm in used: nm = f"{b}_{k}"; k += 1
        used.add(nm); out[z["id"]] = nm
    return out

def custom_cfg(G, c, P, D, root=None):
    """a Custom configuration as custom.py's input"""
    T = D["zone_types"]; N = zone_names(G); zs = []
    for z in G.get("zones", []):
        t = T.get(z.get("type"), {}); shape = z.get("shape") or t.get("shape") or "rect"
        r = dict(name=N[z["id"]], kind=z.get("stock_kind") or t.get("kind") or "passive", shape=shape, xy=z["xy"], yaw=z.get("yaw_deg") or 0)   # a stock zone keeps its game kind
        if z.get("stock_active"): r["active"] = z["stock_active"]                 # a stock zone starts on or off as it did
        if z.get("stock_record"): r["record"] = z["stock_record"]                  # and keeps its stock record (links, radii); only edits change it
        if shape == "circle": r["r"] = z.get("r") or (t.get("size") or [10])[0]
        else: r["size"] = z.get("size") or t.get("size") or [40, 40]
        zs.append(r)
    out = dict(stem=c["stem"], base=P.get("game_name"), plays_as=c.get("plays_as") or "uprising", zones=zs, set=c.get("set") or None)
    if root and c.get("start_from") == "stock" and os.path.exists(stock_set_path(root, P)): out["set_file"] = stock_set_path(root, P)   # the stock map's own .set (its game type)
    return out

# ---------- storage ----------
def script_path(root, P, cid): return os.path.join(root, f"{P.get('game_name') or 'map'}_script_{cid}.json")
def messages_path(root, P): return os.path.join(root, f"{P.get('game_name') or 'map'}_messages.json")

def stock_set_path(root, P): return os.path.join(root, f"{P.get('game_name') or 'map'}_stock.set")
def stock_script_path(root, P): return os.path.join(root, f"{P.get('game_name') or 'map'}_stock.swt")

def script_get(root, P, c):
    """the configuration's script; made on first use: Blank (one trigger, start), or the stock map's own script imported"""
    f = script_path(root, P, c["id"])
    if os.path.exists(f): return model.load(f)
    cat = catalogue(); E = (cat or {}).get("entries", {})
    if c.get("start_from") == "stock" and os.path.exists(stock_script_path(root, P)):
        M = import_script(swt.read(stock_script_path(root, P)), E, c.get("stem") or "")
    else: M = model.new(c.get("name") or "")
    M["plays_as"] = c.get("plays_as") or "uprising"
    model.save(f, M); return M

def script_version(root, P, c):
    """the script file's stamp: the page and assistants send it back so neither overwrites the other's change unseen"""
    f = script_path(root, P, c["id"]); return str(os.stat(f).st_mtime_ns) if os.path.exists(f) else "0"

def script_put(root, P, c, M):
    M = dict(M); M.pop("_version", None)
    M["plays_as"] = c.get("plays_as") or M.get("plays_as") or "uprising"
    model.save(script_path(root, P, c["id"]), M); return M

def messages_get(root, P):
    f = messages_path(root, P)
    if os.path.exists(f): return json.load(open(f, encoding="utf-8"))
    return dict(version=1, prefix=P.get("game_name") or "map", messages=[], objectives=[], dialogs=[])

def messages_put(root, P, d):
    f = messages_path(root, P); tmp = f + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, f); return d

def zone_lists(root, P, G, c=None):
    """names the script's pickers and the check offer: the map's zones under their export names, and the groups the
    configuration's units make (a stock map's pre-placed units among them)"""
    out = {"zone_name": set(zone_names(G).values())}
    if c is not None: out["group_name"] = {(u.get("p") or {}).get("group") for u in c.get("units") or [] if (u.get("p") or {}).get("group")}
    return out

def check(root, P, c, G):
    cat = catalogue() or {"entries": {}}
    return script_check.check(script_get(root, P, c), cat, zone_lists(root, P, G, c))

# ---------- export ----------
def compile_to(root, P, c, out):
    cat = catalogue(); E = (cat or {}).get("entries", {})
    M = script_get(root, P, c); M["plays_as"] = c.get("plays_as") or "uprising"
    errs = [p for p in script_check.check(M, cat or {"entries": {}}) if p["level"] == "error" and "is not on the map" not in p["text"]]
    if errs: raise ValueError(f"{c.get('name')}: the script has {len(errs)} error(s): " + "; ".join(p["text"] for p in errs[:3]))
    s = compile_script(M, E)
    swt.save(os.path.join(out, c["stem"] + ".swt"), s)
    return f"{c.get('name')}: script compiled ({len(s.triggers)} triggers) -> {c['stem']}.swt" + ("" if cat else " (no catalogue yet: built without it)")

def text_src(plays_as, src=None):
    """whose text tables and sounds: Uprising's for a sector battle, the stock mission's own folder for a campaign mission"""
    return "Resistance" if plays_as == "uprising" else (src or "base") if plays_as == "campaign" else "base"
def locale_dir(mr, plays_as, src=None):
    s = text_src(plays_as, src); return os.path.join(mr, *(["dlc", s] if s != "base" else []), "localization", "en", "basis_en", "locale")
def sounds_dir(mr, plays_as, src=None):
    s = text_src(plays_as, src); return os.path.join(mr, *(["dlc", s] if s != "base" else []), "basis", "sounds", "dialogs")

def _cells(row):
    return [(m.group(1), m.group(2)) for m in re.finditer(r'<Cell([^>]*?)(?:/>|>(.*?)</Cell>)', row, re.S)]

def upsert_rows(x, rows):
    """rows into an Excel 2003 XML table: [{column: value}] keyed by sysname; a row with that sysname is replaced, else appended
    with the styles of the table's last data row"""
    sh = re.search(r'(<Table[^>]*>)(.*?)(</Table>)', x, re.S)
    body = sh.group(2); R = list(re.finditer(r'<Row[^>]*?(?:/>|>.*?</Row>)', body, re.S))
    head = [re.sub(r'<[^>]+>', '', c[1] or '').strip().lower() for c in _cells(R[0].group(0))]
    styles = [re.search(r'ss:StyleID="([^"]*)"', c[0]).group(1) if 'StyleID' in c[0] else None for c in _cells(R[-1].group(0))]
    def cell(i, v):
        st = f' ss:StyleID="{styles[i]}"' if i < len(styles) and styles[i] else ''
        v = str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "&#10;")
        return f'<Cell{st}><Data ss:Type="String">{v}</Data></Cell>' if v != '' else f'<Cell{st}/>'
    index = {}
    for m in R[1:]:
        k = re.search(r'<Data[^>]*>(.*?)</Data>', m.group(0), re.S)
        if k: index[k.group(1).strip()] = m
    added = 0; new_body = body
    for r in rows:
        line = '   <Row ss:AutoFitHeight="0">\n    ' + '\n    '.join(cell(i, r.get(h, '')) for i, h in enumerate(head) if h) + '\n   </Row>\n'
        m = index.get(r["sysname"])
        if m: new_body = new_body.replace(m.group(0), line.strip(), 1)
        else: new_body = new_body.rstrip(' ') + line + '  '; added += 1
    x = x[:sh.start(2)] + new_body + x[sh.end(2):]
    if added: x = re.sub(r'ss:ExpandedRowCount="(\d+)"', lambda m: f'ss:ExpandedRowCount="{int(m.group(1)) + added}"', x, count=1)
    return x

def stock_table(game_dir, plays_as, table, src_=None):
    """the user's own stock table, from the game's language paks (Uprising's for a sector battle)"""
    from script import catalogue as C_
    S = C_.Src(game_dir); f = C_.locale_files(S, "en", (table,))
    src = text_src(plays_as, src_)
    return f.get((src, table))

TEXT_TYPES = {"message_name": "messages", "dialog_name": "dialogs", "tooltip_name": "objectives", "task_name": "objectives"}
def used_text_keys(M, entries):
    """the text keys the script's actions and conditions name, by kind (an objective's description key <key>_task folds into <key>)"""
    out = {"messages": set(), "dialogs": set(), "objectives": set()}
    def see(name, params):
        for i, p in enumerate((entries.get(name) or {}).get("params") or []):
            k = TEXT_TYPES.get(p.get("type"))
            if k and i < len(params or []):
                v = swt.value(params[i])
                if v and v != "prm=?" and not v.startswith("#"): out[k].add(v[:-5] if k == "objectives" and v.endswith("_task") else v)
    for G in M.get("graphs", {}).values():
        for n in G.get("nodes", []):
            if not n.get("disabled"): see(n.get("action") or n.get("cond") or n.get("test"), n.get("params"))      # switched off: the game never shows it
    for n in M.get("tgraph", {}).get("nodes", []):
        if not n.get("disabled"): see(n.get("cond"), n.get("params"))
    return out
_STOCK_TEXT = {}
def table_rows(x):
    """an Excel 2003 XML table's rows as dicts by its header (ss:Index gaps kept), keyed by sysname"""
    import html
    sh = re.search(r'<Table[^>]*>(.*?)</Table>', x, re.S); R = re.findall(r'<Row[^>]*?(?:/>|>.*?</Row>)', sh.group(1) if sh else x, re.S)
    def cells(row):
        out, i = [], 0
        for a, inner in _cells(row):
            m = re.search(r'ss:Index="(\d+)"', a)
            if m: i = int(m.group(1)) - 1
            while len(out) < i: out.append('')
            out.append(html.unescape(re.sub(r'<[^>]+>', '', inner or '')).strip()); i += 1
        return out
    if not R: return {}
    head = [h.lower() for h in cells(R[0])]; rows = {}
    for r in R[1:]:
        c = cells(r)
        if c and c[0]: rows[c[0]] = {h: (c[i] if i < len(c) else '') for i, h in enumerate(head) if h}
    return rows
def stock_text(game_dir, plays_as, src, keys):
    """the game's own messages, objectives and dialogs for these keys (read-only in the Messages menu; a copy can override one):
    {key: {table, lines: [{speaker, portrait, text, seconds, sound}]} | {table: objectives, text, description, timer}}"""
    s = text_src(plays_as, src); ck = (game_dir, s)
    if ck not in _STOCK_TEXT:
        _STOCK_TEXT[ck] = {tb: table_rows(stock_table(game_dir, plays_as, tb, src) or '') for tb in ("messages", "dialogs", "tasks")}
    T = _STOCK_TEXT[ck]; out = {}
    for k in keys:
        for tb in ("messages", "dialogs"):
            lines = []; n = 1
            while f"{k}${n}" in T[tb]:
                r = T[tb][f"{k}${n}"]; lines.append(dict(speaker=r.get("name", ""), portrait=r.get("portrait", ""), text=r.get("content", ""), seconds=r.get("time", ""), sound=r.get("sound", ""))); n += 1
            if lines: out[k] = dict(table=tb, lines=lines); break
        else:
            if k in T["tasks"]: r = T["tasks"][k]; out[k] = dict(table="objectives", text=r.get("content", ""), description=(T["tasks"].get(k + "_task") or {}).get("content", ""), timer=r.get("timer", ""))
    return out

def text_rows(MSG, audio_rel):
    """the map's messages, objectives and dialogs as table rows: messages key$n per line (sound when it has a .wav)"""
    out = dict(messages=[], tasks=[], dialogs=[])
    for m in MSG.get("messages", []):
        for n, l in enumerate(m.get("lines", []), 1):
            out["messages"].append(dict(sysname=f"{m['key']}${n}", content=l.get("text", ""), name=l.get("speaker", ""), portrait=l.get("portrait") or DEFAULT_PORTRAIT,
                                        time=str(l.get("seconds", "")), sound=audio_rel(m["key"], n) if l.get("wav") else l.get("sound_stock", "")))   # a copy of a stock line keeps its voice
    for o in MSG.get("objectives", []):
        out["tasks"].append(dict(sysname=o["key"], content=o.get("text", ""), timer=str(o.get("timer") or "")))
        out["tasks"].append(dict(sysname=o["key"] + "_task", content=o.get("description", ""), timer=""))
    for d in MSG.get("dialogs", []):
        for n, l in enumerate(d.get("lines", []), 1):
            out["dialogs"].append(dict(sysname=f"{d['key']}${n}", content=l.get("text", ""), name=l.get("speaker", ""), portrait=l.get("portrait") or DEFAULT_PORTRAIT,
                                       sound=audio_rel(d['key'], n) if l.get("wav") else l.get("sound_stock", "")))
    return out

def write_text(root, P, ms, plays_as, game_dir, mod_root, backup_dir, src=None):
    """the map's rows into the mod's messages.xml, tasks.xml and dialogs.xml (📄5.2h §8) and the .wav files; -> (log, table keys)"""
    MSG = messages_get(root, P); pre = MSG.get("prefix") or P.get("game_name") or "map"
    if not (MSG.get("messages") or MSG.get("objectives") or MSG.get("dialogs")): return "no messages, objectives or dialogs", []
    mr = mod_root; ld = locale_dir(mr, plays_as, src); os.makedirs(ld, exist_ok=True)
    rel = lambda key, n: f"dialogs\\{pre}\\{key}${n}.wav"
    rows = text_rows(MSG, rel); log = []; keys = []
    for tb, rs in (("messages", rows["messages"]), ("tasks", rows["tasks"]), ("dialogs", rows["dialogs"])):
        if not rs: continue
        dst = os.path.join(ld, tb + ".xml")
        if os.path.exists(dst):
            x = open(dst, encoding="utf-8").read(); os.makedirs(backup_dir, exist_ok=True)
            shutil.copyfile(dst, os.path.join(backup_dir, f"{tb}_before_" + time.strftime("%Y%m%d_%H%M%S") + ".xml"))
        else:
            x = stock_table(game_dir, plays_as, tb, src) if game_dir else None
            if not x: log.append(f"WARNING: {tb}: no stock table found (game folder not set): not written"); continue
        x = upsert_rows(x, rs); tmp = dst + ".tmp"; open(tmp, "w", encoding="utf-8", newline="").write(x); os.replace(tmp, dst)
        keys.append("locale/" + tb + ".xml"); log.append(f"{tb}: {len(rs)} rows ({os.path.relpath(dst, mr)})")
    sd = os.path.join(sounds_dir(mr, plays_as, src), pre); n = 0
    for m in MSG.get("messages", []) + MSG.get("dialogs", []):
        for i, l in enumerate(m.get("lines", []), 1):
            if not l.get("wav"): continue
            src = os.path.join(root, l["wav"]) if not os.path.isabs(l["wav"]) else l["wav"]
            os.makedirs(sd, exist_ok=True); wav_to_stock(src, os.path.join(sd, f"{m['key']}${i}.wav")); n += 1
    if n: log.append(f"audio: {n} .wav -> {os.path.relpath(sd, mr)} (48 kHz mono 24-bit)")
    return "\n".join(log), keys

def wav_to_stock(src, dst):
    """any PCM .wav -> 48 kHz, mono, 24-bit PCM, as the game's own dialog lines"""
    import numpy as np
    with wave.open(src, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes(); raw = w.readframes(n)
    if sw == 1: a = (np.frombuffer(raw, np.uint8).astype(np.float64) - 128) / 128
    elif sw == 2: a = np.frombuffer(raw, "<i2").astype(np.float64) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3); a = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        a = np.where(a >= 1 << 23, a - (1 << 24), a).astype(np.float64) / (1 << 23)
    elif sw == 4: a = np.frombuffer(raw, "<i4").astype(np.float64) / 2147483648
    else: raise ValueError(f"{src}: unsupported sample width")
    a = a.reshape(-1, ch).mean(axis=1)
    if sr != 48000:
        t = np.arange(int(len(a) * 48000 / sr)) * (sr / 48000); a = np.interp(t, np.arange(len(a)), a)
    q = np.clip(np.round(a * ((1 << 23) - 1)), -(1 << 23), (1 << 23) - 1).astype(np.int32)
    b = np.stack([q & 0xFF, (q >> 8) & 0xFF, (q >> 16) & 0xFF], axis=1).astype(np.uint8).tobytes()
    tmp = dst + ".tmp"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1); w.setsampwidth(3); w.setframerate(48000); w.writeframes(b)
    os.replace(tmp, dst)

def set_tdfmm_keys(mr, keys):
    """list the map's text tables for the Mod Manager's row merge (mod.json tdfmm.files, 📄5.3f), key by key"""
    f = os.path.join(mr, "mod.json")
    if not os.path.exists(f) or not keys: return ""
    d = json.load(open(f, encoding="utf-8")); t = dict(d.get("tdfmm") or {}); fl = dict(t.get("files") or {})
    for k in keys: fl[k] = "merge"
    t["files"] = fl; d["tdfmm"] = t
    tmp = f + ".tmp"; json.dump(d, open(tmp, "w", encoding="utf-8"), indent=4, ensure_ascii=False); os.replace(tmp, f)
    return "Mod Manager: " + ", ".join(keys) + " merge"
