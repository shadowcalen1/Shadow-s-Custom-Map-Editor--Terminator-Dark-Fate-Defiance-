"""editor_mcp.py - the TDF Map Editor as an MCP server, for any AI assistant that supports MCP (user, 10 Dec 15:19-15:24:
model-agnostic; set up from File › Preferences › AI assistants, which shows the command for this copy).

Plain Python 3, no packages: JSON-RPC 2.0 over stdin/stdout, one message per line (MCP's stdio transport). Every tool goes
through the running editor's own web API (http://127.0.0.1:<port>, the port from Preferences: paths.port()), so the open page
shows an assistant's changes live and nothing is written behind its back; if the editor isn't running, it is started (its window
and page open, as from the shortcut). Long steps (exports, the unit list) run as the editor's jobs: `job` waits for them.

The development map tools (lidar, IslandGen, grading) stay in maptools_mcp.py, which is not shipped."""
import sys, os, re, json, time, subprocess, urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TOOLS, "editor2")); sys.dont_write_bytecode = True
import paths
PORT = paths.port(); BASE = f"http://127.0.0.1:{PORT}"
VERSION = "1.1"

def http(method, path, body=None, timeout=30):
    data = None if body is None else json.dumps(body).encode()
    rq = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r: t = r.read()
    except urllib.error.HTTPError as e:
        t = e.read()
        try: msg = json.loads(t).get("error") or t.decode(errors="replace")
        except Exception: msg = t.decode(errors="replace")
        raise RuntimeError(f"the editor says: {msg}")
    try: return json.loads(t)
    except Exception: return t.decode(errors="replace")

def running():
    try: http("GET", "/api/version", timeout=2); return True
    except Exception: return False

def ensure_editor():
    """start the editor (its window and page) if it isn't running, and wait until it answers"""
    if running(): return
    srv = os.path.join(TOOLS, "layout", "server.py"); kw = {}
    if sys.platform == "win32": kw["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    subprocess.Popen([sys.executable, srv, "--v2"], cwd=os.path.dirname(TOOLS), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL if sys.platform != "win32" else None, **kw)
    for _ in range(120):
        time.sleep(0.5)
        if running(): return
    raise RuntimeError(f"the editor did not start on port {PORT} (File › Preferences sets the port; is another program using it?)")

def V2(method, path, body=None, timeout=30): ensure_editor(); return http(method, "/api/v2" + path, body, timeout)

# ---------- tools ----------
def t_status(a):
    ensure_editor(); v = http("GET", "/api/version"); st = V2("GET", "/status")
    return dict(editor=BASE + "/v2/", project=v.get("project"), status=st)

def t_projects(a):
    ensure_editor(); return http("GET", "/api/projects")

def t_open(a):
    ensure_editor(); r = http("POST", "/api/project?name=" + urllib.parse.quote(a["name"])); return r

def t_new_project(a):
    """New map project, as File › New map project: from an existing (stock) map now; find lists the game's maps"""
    ensure_editor()
    if not a.get("map"):
        info = V2("GET", "/newmap"); q = (a.get("find") or "").lower()
        ms = [m for m in info.get("stock", []) if not q or q in (m.get("name", "") + " " + m.get("key", "") + " " + m.get("source", "")).lower()]
        return "\n".join("%s  %s · %s" % (m.get("key"), m.get("name"), m.get("source")) for m in ms[:int(a.get("limit", 60))]) + ("\n... %d more" % (len(ms) - 60) if len(ms) > int(a.get("limit", 60)) else "") or "no maps match (is the game folder set in Preferences? A map elsewhere: map=file:<path of its .land>)"
    if not a.get("title"): raise ValueError("title: the new project's name")
    q = urllib.parse.urlencode({"source": "existing", "title": a["title"], "map": a["map"], "biome": a.get("biome", "temperate"), "roads": a.get("roads", "convert")})
    r = V2("POST", "/newmap?" + q, None, timeout=60); folder = r.get("folder")
    end = time.time() + min(float(a.get("wait_s", 100)), 110)
    while True:
        j = http("GET", "/api/job")
        if j.get("state") != "running" or time.time() >= end: break
        time.sleep(1.5)
    if j.get("state") == "running": return dict(folder=folder, state="running", note="still importing: follow it with editor_job, then open_project")
    if j.get("state") != "done": return dict(folder=folder, state=j.get("state"), log=(j.get("log") or "")[-1500:])
    if a.get("open", True): http("POST", "/api/project?name=" + urllib.parse.quote(folder))
    G = V2("GET", "/gameplay")
    return dict(folder=folder, state="done", opened=bool(a.get("open", True)), configs=[dict(id=c["id"], mode=c.get("mode"), name=c.get("name"), plays_as=c.get("plays_as"), stem=c.get("stem"), units=len(c.get("units") or [])) for c in G.get("configs", [])], zones=len(G.get("zones", [])))

def t_map(a):
    """a summary of the open map: size, play area, counts, and (optionally) the objects in a region"""
    ensure_editor(); L = http("GET", "/api/layout")["layout"] or {}
    out = dict(size_m=L.get("size_m"), play_area=L.get("play"), roads=len(L.get("spines", [])), buildings=len(L.get("buildings", [])), lots=len(L.get("zones", [])))
    pa = L.get("play")
    if pa: out["play_area_bake_ok"] = max(pa[2] - pa[0], pa[3] - pa[1]) <= 1670   # the game's path bake is unreliable above 1,670 m a side (the developers, Dec 2026)
    rg = a.get("region")
    if rg:
        x0, y0, x1, y1 = rg; inside = lambda p: x0 <= p[0] <= x1 and y0 <= p[1] <= y1
        B = [b for b in L.get("buildings", []) if "x" in b and inside((b["x"], b["y"]))]
        out["objects_in_region"] = len(B)
        out["objects"] = [dict(id=b.get("id"), type=b.get("type"), xy=[round(b["x"], 1), round(b["y"], 1)], yaw_deg=b.get("yaw_deg", 0)) for b in B][:a.get("limit", 200)]
        out["roads_in_region"] = [dict(id=s.get("id"), kind=s.get("kind"), cls=s.get("cls"), name=s.get("name")) for s in L.get("spines", []) if any(inside(p) for p in s.get("pts", []))]
    return out

def t_modes(a):
    """the game modes, their slots (what each needs) and the zone types"""
    D = V2("GET", "/gpdefs"); modes = {}
    for k, M in D["modes"].items():
        def sl(s): return {q: s[q] for q in ("key", "label", "type", "count", "list", "auto", "pick", "does", "group") if q in s}
        modes[k] = dict(name=M.get("name"), family=M.get("family"), slots=[sl(s) for s in M.get("slots", [])],
                        optional=[dict(key=g.get("key"), name=g.get("name"), slots=[sl(s) for s in g.get("slots", [])]) for g in M.get("optional", [])])
    zt = {k: {q: z[q] for q in ("name", "group", "does", "shape", "size") if q in z} for k, z in D["zone_types"].items()}
    return dict(modes=modes if not a.get("mode") else {a["mode"]: modes.get(a["mode"])}, zone_types=zt)

def t_gameplay(a):
    return V2("GET", "/gameplay")

def _nid(p, arr):
    n = len(arr) + 1
    while any(o.get("id") == f"{p}{n}" for o in arr): n += 1
    return f"{p}{n}"

def t_edit(a):
    """ops on zones, configurations and units, applied together and saved once (the page reloads them)"""
    G = V2("GET", "/gameplay"); D = None; made = []
    Z = G.setdefault("zones", []); C = G.setdefault("configs", [])
    zid = lambda i: next((z for z in Z if z["id"] == i), None) or (_ for _ in ()).throw(ValueError(f"no zone {i}"))
    cid = lambda i: next((c for c in C if c["id"] == i or c.get("name") == i), None) or (_ for _ in ()).throw(ValueError(f"no configuration {i}"))
    for op in a["ops"]:
        k = op.get("op")
        if k == "add_zone":
            if D is None: D = V2("GET", "/gpdefs")
            t = D["zone_types"].get(op["type"]) or (_ for _ in ()).throw(ValueError(f"no zone type {op['type']} (see game_modes)"))
            z = dict(id=_nid("z", Z), type=op["type"], xy=[float(op["xy"][0]), float(op["xy"][1])], yaw_deg=float(op.get("yaw_deg", 0)))
            sz = op.get("size") or t.get("size") or [20, 20]
            if t.get("shape") == "circle": z["r"] = float(op.get("r") or sz[0])
            else: z["size"] = [float(sz[0]), float(sz[1] if len(sz) > 1 else sz[0])]
            z["name"] = op.get("name") or f"{t.get('name', op['type'])} {sum(1 for q in Z if q['type'] == op['type']) + 1}"
            Z.append(z); made.append(z["id"])
            if op.get("config") and op.get("slot"):
                c = cid(op["config"]); _set_slot(c, op["slot"], z["id"], op.get("index"))
        elif k == "set_zone": zid(op["id"]).update({q: v for q, v in op.get("fields", {}).items() if q != "id"})
        elif k == "delete_zone":
            Z[:] = [z for z in Z if z["id"] != op["id"]]
            for c in C:
                for s, v in list((c.get("slots") or {}).items()):
                    if v == op["id"]: c["slots"][s] = None
                    elif isinstance(v, list): c["slots"][s] = [None if x == op["id"] else x for x in v]
        elif k == "add_config":
            c = dict(id=_nid("c", C), mode=op["mode"], name=op.get("name") or op["mode"], slots={}, opt={}); C.append(c); made.append(c["id"])
        elif k == "set_config": cid(op["id"]).update({q: v for q, v in op.get("fields", {}).items() if q not in ("id", "stem")})
        elif k == "delete_config": C[:] = [c for c in C if c["id"] != op["id"]]
        elif k == "set_slot": _set_slot(cid(op["config"]), op["slot"], op.get("value"), op.get("index"))
        elif k == "add_unit":
            c = cid(op["config"]); U = c.setdefault("units", [])
            u = dict(id=_nid("u", U), key=op["key"], xy=[float(op["xy"][0]), float(op["xy"][1])], yaw_deg=float(op.get("yaw_deg", 0)), team=op.get("team", "player"), p=op.get("p") or {}, src=op.get("src", "game"))
            U.append(u); made.append(u["id"])
        elif k == "set_unit":
            c = cid(op["config"]); u = next((q for q in c.get("units", []) if q["id"] == op["id"]), None)
            if not u: raise ValueError(f"no unit {op['id']} in {c['id']}")
            f = dict(op.get("fields", {})); p = f.pop("p", None); u.update({q: v for q, v in f.items() if q != "id"})
            if p is not None: u.setdefault("p", {}).update(p)
        elif k == "delete_unit":
            c = cid(op["config"]); c["units"] = [q for q in c.get("units", []) if q["id"] != op["id"]]
        elif k == "copy_units":
            src, dst = cid(op["from"]), cid(op["to"]); DU = dst.setdefault("units", [])
            for u in src.get("units", []):
                if op.get("ids") and u["id"] not in op["ids"]: continue
                q = json.loads(json.dumps(u)); q["id"] = _nid("u", DU); DU.append(q); made.append(q["id"])
        else: raise ValueError(f"unknown op {k}: add_zone, set_zone, delete_zone, add_config, set_config, delete_config, set_slot, add_unit, set_unit, delete_unit, copy_units")
    if a.get("dry_run"): return dict(ok=True, dry_run=True, made=made)
    V2("PUT", "/gameplay", G)
    st = V2("GET", "/status")
    return dict(ok=True, made=made, status=st)

def _set_slot(c, key, value, index=None):
    S = c.setdefault("slots", {})
    if index is None and not isinstance(S.get(key), list): S[key] = value; return
    a = list(S.get(key) or [])
    if index is None: a.append(value)
    else:
        while len(a) <= int(index): a.append(None)
        a[int(index)] = value
    S[key] = a

def t_units(a):
    """search the unit list (the game's units and imported mods'): keys for add_unit, presets, trainings, teams"""
    C = V2("GET", "/units")
    if C.get("missing"):
        if a.get("build"):
            V2("POST", "/units/build"); return dict(started="the unit list is being read from the game (about 2 minutes): call job, then units again")
        return dict(missing=True, note="the unit list hasn't been made yet: call units with build=true (reads the game's files, about 2 minutes)")
    q = (a.get("text") or "").lower(); kind = a.get("kind"); side = (a.get("side") or "").lower()
    r = [e for e in C["units"] if (not q or q in (e["name"] + " " + e["sysname"] + " " + e["faction"]).lower()) and (not kind or e["table"] == kind) and (not side or side in e["faction"].lower())]
    out = [dict(key=e["key"], name=e["name"], side=e["faction"], kind=e["table"], size_m=e.get("size"), members=sum(m[1] for m in e.get("members", [])) or None,
                presets=[p["n"] for p in e.get("presets", [])][:20], trainings=[t["n"] for t in e.get("trainings", [])] or None, source=e.get("source")) for e in r[:a.get("limit", 40)]]
    return dict(found=len(r), units=out, teams=[t["id"] for t in C.get("teams", [])], behaviors=C.get("behaviors"), ai_types=C.get("ai_types"),
                mods=[dict(folder=m["folder"], name=m["name"], new=m["new"], imported=m["imported"]) for m in C.get("mods", [])])

def t_export(a):
    """Quick export (into the mod, for the official editor) or Final export (Game ready or Bare): started as a job"""
    kind = a.get("kind", "quick")
    if kind == "quick":
        st = V2("GET", "/status"); body = dict(kind="quick", mod_spawns=a.get("mod_spawns") or st.get("mod_spawns"))
    else:
        fd = V2("GET", "/final"); cf = {c["id"]: c for c in fd.get("configs") or []}; st = V2("GET", "/status")
        sel = a.get("configs") or [m["key"] for m in st.get("modes", []) if m.get("ready")]
        if not sel: raise ValueError("no configuration is ready to export: status lists what each still needs")
        T = a.get("title") or (cf.get(sel[0]) or {}).get("title") or fd.get("title")
        body = dict(kind="final", output=a.get("output", "game"), bare_dir=a.get("bare_dir", ""), tdfmm=bool(a.get("tdfmm")), modes=sel,
                    configs=[dict(id=k, title=(a.get("title") if len(sel) == 1 and a.get("title") else (cf.get(k) or {}).get("title")) or T,
                                  description=(a.get("description") if len(sel) == 1 and a.get("description") else (cf.get(k) or {}).get("description"))) for k in sel],
                    uprising=a.get("uprising"), mod_spawns=a.get("mod_spawns") or st.get("mod_spawns") or "", title=T, description=a.get("description") or fd.get("description") or "")
    r = V2("POST", "/export", body, timeout=60)
    return dict(started=r, note="call job to follow it")

def _proj_dir():
    v = http("GET", "/api/version"); return os.path.join(paths.WORK, v.get("project") or "")
def _files(d, pat):
    return sorted(os.path.join(d, f) for f in os.listdir(d) if re.search(pat, f)) if os.path.isdir(d) else []
def t_minimap(a):
    """Game › Minimap: draw the game's three minimaps now, read what there is, or set/clear the custom picture"""
    ensure_editor(); d = _proj_dir(); out = {}
    if "custom_picture" in a:                                   # a local PNG/JPEG path to use instead of the drawn ground, or "" to draw it again
        if a["custom_picture"]:
            data = open(a["custom_picture"], "rb").read()
            rq = urllib.request.Request(BASE + "/api/v2/minimap_custom", data=data, method="POST")
            with urllib.request.urlopen(rq, timeout=60) as r: out["custom"] = json.loads(r.read())
        else: out["custom"] = V2("DELETE", "/minimap_custom")
    if a.get("draw", True):
        q = [] if a.get("transparent_outside") is None else ["edge=" + ("1" if a["transparent_outside"] else "0")]
        if a.get("config"): q.append("config=" + urllib.parse.quote(a["config"]))
        out["drawn"] = V2("POST", "/minimap_draw" + ("?" + "&".join(q) if q else ""), {}, timeout=120)
    out["info"] = V2("GET", "/minimap")
    out["preview_files"] = _files(os.path.join(d, "minimap_preview"), r"\.png$")
    out["exported_files"] = _files(os.path.join(d, "build_export", "minimaps"), r"\.png$")
    out["note"] = "<name>.png = in the match, _b = the skirmish lobby's preview (spawns and points), _f = light (use unknown); preview_files are Draw now's, exported_files the last Final export's"
    return out
def t_workshop(a):
    """Game › Workshop picture: the map's picture for its Steam Workshop page, with the layers chosen"""
    ensure_editor()
    if a.get("make", True):
        body = {k: a[k] for k in ("tint", "grid", "cells", "poi", "cull", "name", "title") if k in a}
        r = V2("POST", "/workshop_picture" + ("?config=" + urllib.parse.quote(a["config"]) if a.get("config") else ""), body, timeout=120)
    else: r = None
    f = os.path.join(_proj_dir(), "workshop_preview.jpg")
    return dict(made=r, info=V2("GET", "/workshop_picture"), file=f if os.path.exists(f) else None,
                note="Final export copies it to the mod folder (or the bare folder) as workshop_preview.jpg; choose it under Preview image in the mod publisher")

def t_job(a):
    ensure_editor(); end = time.time() + min(float(a.get("wait_s", 30)), 110)
    while True:
        j = http("GET", "/api/job")
        if j.get("state") != "running" or time.time() >= end:
            log = j.get("log") or ""
            return dict(state=j.get("state"), tool=j.get("tool"), code=j.get("code"), log=log[-int(a.get("tail", 3000)):])
        time.sleep(1)

# ---------- scripts (Custom configurations; 📄5.2g): compact text with ids, edits as operations (script/text.py, script/edit.py) ----------
def _cfg(a):
    """the Custom configuration meant: its id or name, else the only one (or the one the page shows)"""
    G = V2("GET", "/gameplay"); cs = [c for c in G.get("configs", []) if c.get("mode") == "custom"]
    if not cs: raise ValueError("this project has no Custom configuration: make one with edit_gameplay add_config {mode: custom}, then set_config fields {plays_as: skirmish|uprising|campaign}")
    want = a.get("config")
    if want:
        c = next((c for c in cs if c["id"] == want or c.get("name") == want), None)
        if not c: raise ValueError("no Custom configuration %s; there are: %s" % (want, ", ".join("%s (%s)" % (c["id"], c.get("name")) for c in cs)))
        return c
    if len(cs) > 1: raise ValueError("several Custom configurations, say which (config): " + ", ".join("%s (%s)" % (c["id"], c.get("name")) for c in cs))
    return cs[0]
def _q(**kw): return "?" + urllib.parse.urlencode({k: v for k, v in kw.items() if v is not None and v != ""})
def t_script_list(a):
    c = _cfg(a); r = V2("GET", "/script/text" + _q(config=c["id"], q=a.get("find"), offset=a.get("offset", 0), limit=a.get("limit", 200)))
    return "config %s \"%s\" plays as %s, exports as %s\n%s" % (c["id"], c.get("name"), c.get("plays_as", "uprising"), c.get("stem"), r["text"])
def t_script_read(a):
    c = _cfg(a); return V2("GET", "/script/text" + _q(config=c["id"], trigger=",".join(a["triggers"]) if isinstance(a.get("triggers"), list) else a.get("triggers"), max_lines=a.get("max_lines", 150)))["text"]
def t_script_find(a):
    return V2("GET", "/script/find" + _q(q=a.get("text"), sort=a.get("kind"), category=a.get("category"), name=",".join(a["names"]) if isinstance(a.get("names"), list) else a.get("names"), limit=a.get("limit", 40)))["text"]
def t_script_edit(a):
    c = _cfg(a); r = V2("POST", "/script/ops?config=" + urllib.parse.quote(c["id"]), {"ops": a["ops"], "dry_run": bool(a.get("dry_run")), "show": a.get("show", True)})
    out = ["ok%s: results %s" % (" (dry run, nothing saved)" if r.get("dry_run") else "", json.dumps(r.get("results"), ensure_ascii=False))]
    if r.get("made"): out.append("refs: " + json.dumps(r["made"], ensure_ascii=False))
    if r.get("errors"): out.append("errors (export stops): " + "; ".join("%s%s" % ((x.get("trigger") or "") + ": " if x.get("trigger") else "", x["text"]) for x in r["errors"]))
    if r.get("notes"): out.append("notes: " + "; ".join(x["text"] for x in r["notes"]))
    if r.get("text"): out.append(r["text"])
    return "\n".join(out)
def t_script_check(a):
    c = _cfg(a); P = V2("GET", "/script/check?config=" + urllib.parse.quote(c["id"])).get("problems", [])
    lv = a.get("level"); F = [p for p in P if not lv or p["level"] == lv]
    lines = ["%s %s" % ("ERROR" if p["level"] == "error" else "note", p["text"]) for p in F[:int(a.get("limit", 60))]]
    return "%d errors, %d notes%s\n%s" % (sum(p["level"] == "error" for p in P), sum(p["level"] != "error" for p in P), " (showing %d)" % len(lines) if len(lines) < len(F) else "", "\n".join(lines))
def t_script_messages(a):
    """the map's own messages, objectives and dialogs (keys the script's actions name); set upserts by key, delete removes keys"""
    D = V2("GET", "/script/messages"); ch = False
    for k in ("messages", "objectives", "dialogs"):
        for m in (a.get("set") or {}).get(k, []) or []:
            L = D.setdefault(k, []); old = next((x for x in L if x["key"] == m["key"]), None)
            if k != "objectives": m = dict(m, lines=[dict(speaker=l.get("speaker", ""), portrait=l.get("portrait", ""), text=l.get("text", ""), seconds=l.get("seconds", 5), wav=l.get("wav", "")) for l in m.get("lines", [])])
            if old: old.update(m)
            else: L.append(m)
            ch = True
    for key in a.get("delete") or []:
        for k in ("messages", "objectives", "dialogs"): n0 = len(D.get(k, [])); D[k] = [x for x in D.get(k, []) if x["key"] != key]; ch = ch or len(D[k]) != n0
    if ch: D = V2("PUT", "/script/messages", D)
    out = ["prefix %s (your keys start %s_)" % (D.get("prefix"), D.get("prefix"))]
    for m in D.get("messages", []): out.append("message %s: " % m["key"] + " / ".join("%s%s%s" % (l.get("speaker") + ": " if l.get("speaker") else "", l.get("text", ""), " [wav]" if l.get("wav") else "") for l in m.get("lines", [])))
    for o in D.get("objectives", []): out.append("objective %s: %s | %s%s" % (o["key"], o.get("text", ""), o.get("description", ""), " | timer " + str(o["timer"]) if o.get("timer") else ""))
    for d in D.get("dialogs", []): out.append("dialog %s: " % d["key"] + " / ".join("%s%s" % (l.get("speaker") + ": " if l.get("speaker") else "", l.get("text", "")) for l in d.get("lines", [])))
    try:                                                              # the game's own texts the script names (read-only; a set with the same key overrides one)
        c = _cfg(a); r = V2("GET", "/script/stock_text?used=1&config=" + urllib.parse.quote(c["id"])); T = r.get("text") or {}
        if T: out.append("from the game, used by the script (read-only; set the same key to replace one in the mod):")
        for k, v in sorted(T.items()):
            first = (v["lines"][0].get("speaker", "") + ": " + v["lines"][0].get("text", "")) if v.get("lines") else (v.get("text", "") + " | " + v.get("description", ""))
            out.append("  %s %s: %s%s" % (v["table"][:-1] if v["table"] != "objectives" else "objective", k, first[:90], " (+%d lines)" % (len(v["lines"]) - 1) if v.get("lines") and len(v["lines"]) > 1 else ""))
        if r.get("missing"): out.append("  not in the game's text tables: " + ", ".join(r["missing"]))
    except Exception as e: out.append("(the game's texts: %s)" % e)
    return "\n".join(out)

SCRIPT_OPS = ("ops, applied in order, all or nothing; an op may carry ref: \"X\" and later ops name what it made as $X (also inside pins: \"$T.sig:$G\"). "
  "where: \"tg\" (the Trigger Graph) or a trigger id/name (its own graph). "
  "add_trigger {name, fires?: once|repeat|N, delay?, listen_at_start?: true}; set_trigger {id, name?, fires?, delay?, listen_at_start?, pins?: {stop, until, started, finished, listening}}; delete_trigger {id}. "
  "add_node {where, kind, ...}: on tg kind condition {cond, params} | compare {var, cmp: == != > < >= <=, value} | logic {logic_op: AND OR NOT NAND NOR XOR XNOR FIRST LATCH, inputs} | var {var} | pulse {seconds} | comment {title}; "
  "feeds: \"<trigger>.run_when\" (or .until, <logic>.in2) wires it at once. In a trigger kind action {action, params, player?: player|player2|player3|player4 (For player: written as the action's multiplayer form; a_setIcon, a_showMessage, a_setCamera and the reinforcement actions)} | set {var, mode: set|increase|decrease|random, value} or {var, expr} | wait {seconds} | branch {expr: game expression, e.g. timer>=3} or a data condition | loop {n} or {mode: while} | waituntil | signal {name} | end | victory | defeat | sidewins {side: 1|2} | objective {mode: show|hide, key (an objective from script_messages), target: zone|building|unit|group|group_member|unit_set, name, icon: attention|attack|protect|question|explode|extraction|exit|ammo or a path, priority: Priority|Additional|None, marker: true|false, player?} | random {n: outcomes 1-20; outputs c1..cN} | switch {var, cases: [values]; outputs c1..cN, next = default} | choice {dialog (the question's dialog key), answers: [dialog keys]; outputs c1..cN: the game jumps to the picked answer's output} | condition/compare/logic/var (data, wired into branch .condition); "
  "after: \"<node>\" or \"<node>.true|body|c<k>\" puts it into the chain there (s is the start). params: a list in order or {index: value}; \"?\" unsets; select values as listed by script_find. "
  "set_node {where, id, params?|value?|var?|seconds?|name?|disabled?|inputs?|logic_op?|cmp?|expr_if?|player?|n?|cases?|answers?|dialog?|mode?|key?|target?|icon?|priority?|marker?}; delete_node {where, id} (the chain closes the gap). "
  "wire / unwire {where, from, to}: tg from Start.out | <trigger>.started|finished|listening|sig:<signal node> | <node>.out | <first of>.out<k>, to <trigger>.listen|run_when|stop|until | <logic>.in<k>; "
  "in a trigger exec from \"<node>.next|true|body|c<k>\" to \"<node>\", data from \"<node>.out\" to \"<node>.condition|in<k>\". Listen and Stop take moments, Run when and Until true/false; a second wire into Run when replaces the first. "
  "add_variable {name, type: int|float|bool|string, default, scope: mission|game}; set_variable {name, type?, default?, scope?, rename?}; delete_variable {name}.")
CFG = {"type": "string", "description": "the Custom configuration's id or name (needed only when the project has several)"}

R_ = {"type": "array", "items": {"type": "number"}, "description": "[x0, y0, x1, y1] in metres"}
XY = {"type": "array", "items": {"type": "number"}, "description": "[x, y] in metres (map coordinates, y north)"}
TOOLS_ = [
 ("status", t_status, "The editor's address, the open project and its status: checklist, errors and warnings, whether it's baked, the mod folder. Starts the editor if needed.", {}, []),
 ("projects", t_projects, "The map projects (Documents\\TDF Map Editor\\projects) and which one is open.", {}, []),
 ("open_project", t_open, "Open another project in the editor (the page switches too).", {"name": {"type": "string"}}, ["name"]),
 ("new_project", t_new_project, "File › New map project from an existing map: a game map, or a map in a mod folder (made with the official editor, another mod or a Workshop item; read in place, the mod is left as it is) (its terrain, buildings, roads, zones, pre-placed units and, if no standard mode fits, its own script as a Custom configuration), then opens it. Without map: lists the game's maps (key, name, part of the game; find filters). map: a key from that list, e.g. base/skirmish_05a_1vs1, or file:<full path of a .land> for a map anywhere else (its .sws, .limits, .lighting… beside it); title: the project's name; roads: convert (editor roads, default) | keep (the original paint) | none. Waits for the import (about a minute).",
  {"map": {"type": "string"}, "title": {"type": "string"}, "roads": {"type": "string", "enum": ["convert", "keep", "none"]}, "find": {"type": "string"}, "limit": {"type": "integer"}, "open": {"type": "boolean"}, "wait_s": {"type": "number"}}, []),
 ("map", t_map, "Summary of the open map: size, play area, road and building counts; with region, the buildings and roads inside it.", {"region": R_, "limit": {"type": "integer"}}, []),
 ("game_modes", t_modes, "The game modes a configuration can be (skirmish Domination, Uprising Capture, Domination, Total elimination, Convoy) with their slots (what each needs: zone type, count or list with min/max, auto) and the zone types (shape, default size).", {"mode": {"type": "string"}}, []),
 ("gameplay", t_gameplay, "The project's gameplay data: zones (id, type, name, xy, size or r, yaw_deg) and configurations (id, mode, name, slots: slot key -> zone id or list of zone ids, opt, units).", {}, []),
 ("edit_gameplay", t_edit, "Change zones, configurations and units in one step (the open page shows it). Ops: add_zone {type, xy, size?|r?, yaw_deg?, name?, config?, slot?, index?: also fill that slot}; set_zone {id, fields}; delete_zone {id}; add_config {mode, name?}; set_config {id, fields: name, opt...}; delete_config {id}; set_slot {config, slot, value: zone id, index? for list slots}; add_unit {config, key (from units), xy, yaw_deg? (0 = facing east, counter-clockwise), team?, p?: {preset, name, group, level, behavior, ai_type, patrol_zones: [zone ids], trainings, crew, fuel, ammo, hull_down}}; set_unit {config, id, fields}; delete_unit {config, id}; copy_units {from, to, ids?}. Returns the new ids and the status (what each configuration still needs).",
  {"ops": {"type": "array", "items": {"type": "object"}}, "dry_run": {"type": "boolean"}}, ["ops"]),
 ("units", t_units, "Search the unit list (vehicles, tanks, helicopters, squads; the game's and imported mods'): keys for add_unit, their upgrade presets and trainings, the teams. build=true makes the list the first time (reads the game's files).",
  {"text": {"type": "string"}, "kind": {"type": "string", "enum": ["cars", "tanks", "helicopters", "squads"]}, "side": {"type": "string"}, "limit": {"type": "integer"}, "build": {"type": "boolean"}}, []),
 ("export", t_export, "Export the open project as a job: kind quick (into the mod, to open and bake in the official editor) or final (needs a current bake; output game = a working mod, bare = map files only into bare_dir; tdfmm = TDF Mod Manager support; configs = configuration ids, default the ready ones; title/description = the name players see). Follow it with job.",
  {"kind": {"type": "string", "enum": ["quick", "final"]}, "output": {"type": "string", "enum": ["game", "bare"]}, "bare_dir": {"type": "string"}, "tdfmm": {"type": "boolean"}, "configs": {"type": "array", "items": {"type": "string"}}, "title": {"type": "string"}, "description": {"type": "string"}, "mod_spawns": {"type": "string"}, "uprising": {"type": "object", "description": "Uprising campaign: {sector, attack: [config ids], defense: [config ids], keep_stock}"}}, []),
 ("minimap", t_minimap, "Game › Minimap. Draws the game's three minimaps now from the map as it is (draw=false: only report): in-match, the skirmish lobby's preview (with spawns and points) and light; returns the picture files. transparent_outside: the in-match and light versions cut at the play area over the dark dotted design (kept for exports; the lobby always has it). config: whose spawns and points (a Domination configuration id). custom_picture: a PNG/JPEG path to use instead of the drawn ground, \"\" to draw it again.",
  {"draw": {"type": "boolean"}, "transparent_outside": {"type": "boolean"}, "config": {"type": "string"}, "custom_picture": {"type": "string"}}, []),
 ("workshop_picture", t_workshop, "Game › Workshop picture: a 1024 px picture of the map for its Steam Workshop page (not used by the game; Final export copies it to the mod folder). Layers (true/false): tint (the in-match blue; off: the ground's own colours), grid (lines and stars), cells (grid shading: each square in 4 x 4 slightly shifted cells), poi (spawns and capture points), cull (outside the play area: the dark dotted design), name (the map name across the top; title = its text). Unset layers keep the last choice's defaults. make=false: only report.",
  {"make": {"type": "boolean"}, "tint": {"type": "boolean"}, "grid": {"type": "boolean"}, "cells": {"type": "boolean"}, "poi": {"type": "boolean"}, "cull": {"type": "boolean"}, "name": {"type": "boolean"}, "title": {"type": "string"}, "config": {"type": "string"}}, []),
 ("script_list", t_script_list, "A Custom configuration's script as text, one line per trigger: id name fires | listen <- (moments that switch it on) | run when (its condition as a formula, node ids in front: n12:c_teamInZone(...), AND(...), FIRST_OF:k(...)) | stop <-. Then the variables. Start here; find filters by name; offset/limit page long scripts. How it runs: a trigger runs its graph when it is listening and Run when holds; Start, Started, Finished and Signals switch triggers on (listen) or off (stop).",
  {"config": CFG, "find": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, []),
 ("script_read", t_script_read, "Triggers in full (ids or names, several at once): pins, what switches them, Run when, Until, outputs, and their graph in run order, one node per line: <id>: <what> -> <next> (branch -> true X, false Y; loop -> body X, done Y; data inputs as <pin> <- <node>). 'switch on X' lines are imported switch actions, drawn as Listen/Stop wires. max_lines caps a long graph.",
  {"config": CFG, "triggers": {"type": "array", "items": {"type": "string"}}, "max_lines": {"type": "integer"}}, ["triggers"]),
 ("script_find", t_script_find, "The game's actions and conditions (from the user's own game files) as signatures: name(param types; select[a|b] lists the values; # = takes #variable) title · category · untested. text searches names, titles and the game's descriptions; kind action|condition. names gives entries in full: each parameter's label, type, values and stock examples.",
  {"text": {"type": "string"}, "kind": {"type": "string", "enum": ["action", "condition"]}, "category": {"type": "string"}, "names": {"type": "array", "items": {"type": "string"}}, "limit": {"type": "integer"}}, []),
 ("script_edit", t_script_edit, "Change a script with operations in one step (the open page shows it; the result is checked; it is not saved when any op fails). Answers with what each op made, errors, notes on the triggers changed, and those triggers as script_read shows them (show=false: not). " + SCRIPT_OPS,
  {"config": CFG, "ops": {"type": "array", "items": {"type": "object"}}, "dry_run": {"type": "boolean"}, "show": {"type": "boolean"}}, ["ops"]),
 ("script_check", t_script_check, "The script check: errors stop the export (names the map lacks, undeclared variables, bad expressions...), notes do not (nothing on Listen, untested entries...). level error|note filters.",
  {"config": CFG, "level": {"type": "string", "enum": ["error", "note"]}, "limit": {"type": "integer"}}, []),
 ("script_messages", t_script_messages, "The map's own messages, objectives and dialogs (Script mode › Messages), named by key in Show message, Set icon, Show dialog. set: {messages: [{key, lines: [{speaker, portrait?, text, seconds?}]}], objectives: [{key, text, description, timer?}], dialogs: [{key, lines}]} adds or replaces by key (keys should start with the prefix shown); delete: [keys]. A .wav is added in the editor's Messages panel.",
  {"set": {"type": "object"}, "delete": {"type": "array", "items": {"type": "string"}}}, []),
 ("job", t_job, "The editor's current or last job (export, unit list): waits up to wait_s (default 30, at most 110) while it runs; returns its state and the end of its log.", {"wait_s": {"type": "number"}, "tail": {"type": "integer"}}, []),
]
BY = {n: f for n, f, *_ in TOOLS_}

def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def handle(msg):
    mid, meth, prm = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if meth == "initialize":
        return {"protocolVersion": prm.get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}}, "serverInfo": {"name": "tdf-map-editor", "version": VERSION},
                "instructions": "TDF Map Editor (Terminator: Dark Fate - Defiance maps). Start with status and game_modes; edit zones, configurations and units with edit_gameplay; the user sees changes live in the editor page. Coordinates are metres, y north. Mission scripts (Custom configurations): script_list, script_read, script_find for the game's actions and conditions, script_edit, script_check, script_messages."}
    if meth == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}} for n, f, d, p, r in TOOLS_]}
    if meth == "tools/call":
        n = prm.get("name"); a = prm.get("arguments") or {}
        try:
            if n not in BY: raise ValueError(f"unknown tool {n}")
            res = BY[n](a)
            return {"content": [{"type": "text", "text": res if isinstance(res, str) else json.dumps(res, separators=(",", ":"), ensure_ascii=False)}], "isError": False}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if meth == "ping": return {}
    if mid is None: return None
    raise KeyError(meth)

if __name__ == "__main__":
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        try:
            r = handle(msg)
            if msg.get("id") is not None: send({"jsonrpc": "2.0", "id": msg["id"], "result": r})
        except KeyError as e:
            if msg.get("id") is not None: send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"method not found: {e}"}})
        except Exception as e:
            if msg.get("id") is not None: send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": str(e)}})
