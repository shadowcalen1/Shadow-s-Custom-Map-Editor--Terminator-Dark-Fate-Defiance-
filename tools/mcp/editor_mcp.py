"""editor_mcp.py - the TDF Map Editor as an MCP server, for any AI assistant that supports MCP (user, 10 Dec 15:19-15:24:
model-agnostic; set up from File › Preferences › AI assistants, which shows the command for this copy).

Plain Python 3, no packages: JSON-RPC 2.0 over stdin/stdout, one message per line (MCP's stdio transport). Every tool goes
through the running editor's own web API (http://127.0.0.1:<port>, the port from Preferences: paths.port()), so the open page
shows an assistant's changes live and nothing is written behind its back; if the editor isn't running, it is started (its window
and page open, as from the shortcut). Long steps (exports, the unit list) run as the editor's jobs: `job` waits for them.

The development map tools (lidar, IslandGen, grading) stay in maptools_mcp.py, which is not shipped."""
import sys, os, json, time, subprocess, urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TOOLS, "editor2")); sys.dont_write_bytecode = True
import paths
PORT = paths.port(); BASE = f"http://127.0.0.1:{PORT}"
VERSION = "1.0"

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

def t_map(a):
    """a summary of the open map: size, play area, counts, and (optionally) the objects in a region"""
    ensure_editor(); L = http("GET", "/api/layout")["layout"] or {}
    out = dict(size_m=L.get("size_m"), play_area=L.get("play"), roads=len(L.get("spines", [])), buildings=len(L.get("buildings", [])), lots=len(L.get("zones", [])))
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

def t_job(a):
    ensure_editor(); end = time.time() + min(float(a.get("wait_s", 30)), 110)
    while True:
        j = http("GET", "/api/job")
        if j.get("state") != "running" or time.time() >= end:
            log = j.get("log") or ""
            return dict(state=j.get("state"), tool=j.get("tool"), code=j.get("code"), log=log[-int(a.get("tail", 3000)):])
        time.sleep(1)

R_ = {"type": "array", "items": {"type": "number"}, "description": "[x0, y0, x1, y1] in metres"}
XY = {"type": "array", "items": {"type": "number"}, "description": "[x, y] in metres (map coordinates, y north)"}
TOOLS_ = [
 ("status", t_status, "The editor's address, the open project and its status: checklist, errors and warnings, whether it's baked, the mod folder. Starts the editor if needed.", {}, []),
 ("projects", t_projects, "The map projects (Documents\\TDF Map Editor\\projects) and which one is open.", {}, []),
 ("open_project", t_open, "Open another project in the editor (the page switches too).", {"name": {"type": "string"}}, ["name"]),
 ("map", t_map, "Summary of the open map: size, play area, road and building counts; with region, the buildings and roads inside it.", {"region": R_, "limit": {"type": "integer"}}, []),
 ("game_modes", t_modes, "The game modes a configuration can be (skirmish Domination, Uprising Capture, Domination, Total elimination, Convoy) with their slots (what each needs: zone type, count or list with min/max, auto) and the zone types (shape, default size).", {"mode": {"type": "string"}}, []),
 ("gameplay", t_gameplay, "The project's gameplay data: zones (id, type, name, xy, size or r, yaw_deg) and configurations (id, mode, name, slots: slot key -> zone id or list of zone ids, opt, units).", {}, []),
 ("edit_gameplay", t_edit, "Change zones, configurations and units in one step (the open page shows it). Ops: add_zone {type, xy, size?|r?, yaw_deg?, name?, config?, slot?, index?: also fill that slot}; set_zone {id, fields}; delete_zone {id}; add_config {mode, name?}; set_config {id, fields: name, opt...}; delete_config {id}; set_slot {config, slot, value: zone id, index? for list slots}; add_unit {config, key (from units), xy, yaw_deg? (0 = facing east, counter-clockwise), team?, p?: {preset, name, group, level, behavior, ai_type, patrol_zones: [zone ids], trainings, crew, fuel, ammo, hull_down}}; set_unit {config, id, fields}; delete_unit {config, id}; copy_units {from, to, ids?}. Returns the new ids and the status (what each configuration still needs).",
  {"ops": {"type": "array", "items": {"type": "object"}}, "dry_run": {"type": "boolean"}}, ["ops"]),
 ("units", t_units, "Search the unit list (vehicles, tanks, helicopters, squads; the game's and imported mods'): keys for add_unit, their upgrade presets and trainings, the teams. build=true makes the list the first time (reads the game's files).",
  {"text": {"type": "string"}, "kind": {"type": "string", "enum": ["cars", "tanks", "helicopters", "squads"]}, "side": {"type": "string"}, "limit": {"type": "integer"}, "build": {"type": "boolean"}}, []),
 ("export", t_export, "Export the open project as a job: kind quick (into the mod, to open and bake in the official editor) or final (needs a current bake; output game = a working mod, bare = map files only into bare_dir; tdfmm = TDF Mod Manager support; configs = configuration ids, default the ready ones; title/description = the name players see). Follow it with job.",
  {"kind": {"type": "string", "enum": ["quick", "final"]}, "output": {"type": "string", "enum": ["game", "bare"]}, "bare_dir": {"type": "string"}, "tdfmm": {"type": "boolean"}, "configs": {"type": "array", "items": {"type": "string"}}, "title": {"type": "string"}, "description": {"type": "string"}, "mod_spawns": {"type": "string"}, "uprising": {"type": "object", "description": "Uprising campaign: {sector, attack: [config ids], defense: [config ids], keep_stock}"}}, []),
 ("job", t_job, "The editor's current or last job (export, unit list): waits up to wait_s (default 30, at most 110) while it runs; returns its state and the end of its log.", {"wait_s": {"type": "number"}, "tail": {"type": "integer"}}, []),
]
BY = {n: f for n, f, *_ in TOOLS_}

def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def handle(msg):
    mid, meth, prm = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if meth == "initialize":
        return {"protocolVersion": prm.get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}}, "serverInfo": {"name": "tdf-map-editor", "version": VERSION},
                "instructions": "TDF Map Editor (Terminator: Dark Fate - Defiance maps). Start with status and game_modes; edit zones, configurations and units with edit_gameplay; the user sees changes live in the editor page. Coordinates are metres, y north."}
    if meth == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}} for n, f, d, p, r in TOOLS_]}
    if meth == "tools/call":
        n = prm.get("name"); a = prm.get("arguments") or {}
        try:
            if n not in BY: raise ValueError(f"unknown tool {n}")
            res = BY[n](a)
            return {"content": [{"type": "text", "text": json.dumps(res, separators=(",", ":"), ensure_ascii=False)}], "isError": False}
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
