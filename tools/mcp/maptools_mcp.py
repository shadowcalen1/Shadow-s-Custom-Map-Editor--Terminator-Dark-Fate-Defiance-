"""maptools_mcp.py - TDFDMapTools: the map editor's MCP server (stdio), for any AI assistant (user, 21 Nov; 13 Dec 21:43: one server).
Plain Python 3, no MCP library: JSON-RPC 2.0 over stdin/stdout, one message per line.

Two sets of tools in one server:
- the layout tools (render, query, profile, find_types, edit, undo, notes; the build passes align_to_lidar, standardize_roads,
  layout_to_islandgen, grade, place_osm_buildings, streetscape, decorate, export, deploy, job) work on a project's files;
  `map` is a project folder name (the `maps` tool lists them);
- the editor tools (status, projects, open_project, map, game_modes, gameplay, edit_gameplay, units, minimap, workshop_picture,
  script_*, editor_export, editor_job; editor_mcp.py, loaded here) go through the running editor (started if needed) and show
  on its page.
Projects are the editor's own: Documents\\TDF Map Editor\\projects (the release; and the development checkout too, unless
MAPTOOLS_DEV=1 keeps MapBuild\\work). maps.json beside this file, if there, only adds development extras per project
(islandgen_refs). Shown in File > Preferences > AI assistants as the command to register; in Claude the key TDFDMapTools.
Long steps (grade: about 3 minutes) run as jobs: a call waits up to `wait_s` (default 50 s) and otherwise returns a job id for `job`."""
import sys, os, json, subprocess, threading, time, uuid, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__)); MB = os.path.abspath(os.path.join(HERE, "..", ".."))
import importlib
_core = {}
def core():                                                                      # loaded on first use (numpy, shapely, Pillow) and reloaded
    import maptools_core as C                                                    # when the file changes, so core edits need no restart
    mt = os.path.getmtime(os.path.join(HERE, "maptools_core.py"))
    if _core.get("mtime") not in (None, mt): C = importlib.reload(C)
    _core["mtime"] = mt; return C
def M_of(m):
    M = dict(MAPS[m]); M["folder"] = os.path.join(MB, M["folder"]) if not os.path.isabs(M["folder"]) else M["folder"]; return M
sys.path.insert(0, os.path.join(MB, "tools", "editor2")); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import paths
if paths.DEV and not os.environ.get("MAPTOOLS_DEV") and not os.environ.get("TDF_MAPEDITOR_HOME"):   # the projects the Workshop editor uses (user, 10 Dec: moved there)
    os.environ["TDF_MAPEDITOR_HOME"] = os.path.join(paths.documents(), "TDF Map Editor"); paths = importlib.reload(paths)
import editor_mcp as ED                                                          # the editor tools (through the running editor)
EXTRA = json.load(open(os.environ.get("MAPTOOLS_MAPS") or os.path.join(HERE, "maps.json"), encoding="utf-8")) if os.path.exists(os.environ.get("MAPTOOLS_MAPS") or os.path.join(HERE, "maps.json")) else {}
MAPS = {}
def refresh_maps():
    """the editor's projects as the layout tools' maps: folder, layout, map config, game name, terrain build, OSM and kits files,
    mod folder; maps.json adds development extras (islandgen_refs) for a project of the same name"""
    import glob, project_ops as O
    out = {}
    for d in sorted(glob.glob(os.path.join(paths.WORK, "*"))):
        lay = [f for f in sorted(glob.glob(os.path.join(d, "*_layout.json"))) if os.path.basename(f).count(".") == 1]
        if not lay or not os.path.isfile(os.path.join(d, "editor", "index.html")): continue
        pj = os.path.join(d, "project.json"); P = json.load(open(pj, encoding="utf-8")) if os.path.exists(pj) else {}
        one = lambda pat: next((os.path.basename(f) for f in sorted(glob.glob(os.path.join(d, pat))) if os.path.basename(f).count(".") == 1), None)
        mc = O.map_config(d, P); e = dict(folder=d, layout=os.path.basename(lay[0]), map=os.path.basename(mc) if mc else None, game_name=P.get("game_name"),
                                          ground_build=P.get("terrain_build"), osm=one("*_osm.json"), kits=one("*_kits.json"))
        try: e["mod_spawns"] = O.mod_spawns(d, P)
        except Exception: e["mod_spawns"] = None
        x = EXTRA.get(os.path.basename(d)) or {}
        if x.get("islandgen_refs") and os.path.isdir(x["islandgen_refs"]): e["islandgen_refs"] = x["islandgen_refs"]
        out[os.path.basename(d)] = {k: v for k, v in e.items() if v}
    MAPS.clear(); MAPS.update(out); return MAPS
refresh_maps()
JOBS = {}
PKGS = ["numpy", "scipy", "shapely", "PIL"]

def mp(m, key):
    if m not in MAPS: raise ValueError(f"unknown map '{m}'; known: {', '.join(MAPS)}")
    v = MAPS[m].get(key)
    if not v: raise ValueError(f"map '{m}' has no {key}" + (" (an IslandGen references folder, development only)" if key == "islandgen_refs" else ""))
    return v if os.path.isabs(v) else os.path.join(MAPS[m]["folder"], v)
def wf(m, f):
    if not f: raise ValueError(f"map '{m}' lacks a file this tool needs (maps shows what each project has)")
    return os.path.join(mp(m, "folder"), f)

def run(argv, name, wait_s):
    jid = uuid.uuid4().hex[:8]; J = JOBS[jid] = {"id": jid, "tool": name, "state": "running", "log": "", "code": None, "started": time.time()}
    def go():
        try:
            pr = subprocess.Popen([sys.executable, "-u"] + argv, cwd=MB, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            for line in pr.stdout: J["log"] += line
            J["code"] = pr.wait(); J["state"] = "done" if J["code"] == 0 else "failed"
        except Exception as e: J["log"] += f"\n{type(e).__name__}: {e}"; J["state"] = "failed"
    t = threading.Thread(target=go, daemon=True); t.start(); t.join(timeout=max(0, wait_s))
    return job_view(J)
def job_view(J, tail=4000):
    out = {k: J[k] for k in ("id", "tool", "state", "code")}; out["seconds"] = round(time.time() - J["started"], 1); out["log"] = J["log"][-tail:]
    if J["state"] == "running": out["note"] = f"still running: call job(id='{J['id']}') to follow it"
    return out

# --- the tools -------------------------------------------------------------------------------------------------------------
def t_maps(a):
    miss = [m for m in PKGS if importlib.util.find_spec(m) is None]
    return {"maps": {k: {kk: vv for kk, vv in v.items()} for k, v in MAPS.items()}, "projects_folder": paths.WORK, "python": sys.executable,
            "missing_packages": miss, "install": (f"py -m pip install {' '.join('pillow' if m == 'PIL' else m for m in miss)}" if miss else None)}
def t_align(a):
    m = a["map"]; argv = ["tools/layout/align_osm.py", wf(m, MAPS[m]["layout"]), wf(m, MAPS[m]["map"]), "--sigma", str(a.get("sigma", 20)), "--max", str(a.get("max_m", 5))]
    if a.get("dry_run"): argv.append("--dry")
    else: core().snapshot(M_of(m), "align_to_lidar")
    return run(argv, "align_to_lidar", a.get("wait_s", 50))
def t_standardize(a):
    m = a["map"]; argv = ["tools/layout/standardize_roads.py", wf(m, MAPS[m]["layout"])] + (["--dry"] if a.get("dry_run") else [])
    if not a.get("dry_run"): core().snapshot(M_of(m), "standardize_roads")
    return run(argv, "standardize_roads", a.get("wait_s", 50))
def t_to_islandgen(a):
    m = a["map"]; out = os.path.join(mp(m, "islandgen_refs"), a.get("out", "ops_bridges.json"))
    argv = ["tools/layout/to_islandgen.py", wf(m, MAPS[m]["layout"]), wf(m, MAPS[m]["map"]), wf(m, a.get("ground_build", MAPS[m].get("ground_build", "build_v1"))), out]
    if a.get("markup_roads", True): argv.append("--markup-roads")
    if a.get("roads", True): argv += ["--roads", "--max-grade", str(a.get("max_grade", 0.25))]
    r = run(argv, "layout_to_islandgen", a.get("wait_s", 50))
    r["islandgen_ops_file"] = "references/" + os.path.basename(mp(m, "islandgen_refs")) + "/" + os.path.basename(out)
    return r
def t_grade(a):
    m = a["map"]; argv = ["tools/layout/grade.py", wf(m, MAPS[m]["layout"]), wf(m, a["base_build"]), wf(m, a["out_build"])]
    argv += (["--map", wf(m, MAPS[m]["map"]), "--islandgen"] if a.get("islandgen", True) else ["--base-dem", wf(m, MAPS[m]["map"])])
    if a.get("shapes", True): argv.append("--shapes")
    if "clear_m" in a: argv += ["--clear", str(a["clear_m"])]
    return run(argv, "grade", a.get("wait_s", 50))
def t_buildings(a):
    m = a["map"]; core().snapshot(M_of(m), "place_osm_buildings")
    return run(["tools/layout/osm_buildings.py", wf(m, MAPS[m]["map"]), wf(m, MAPS[m]["osm"]), wf(m, MAPS[m]["kits"]), wf(m, MAPS[m]["layout"]),
                "--margin", str(a.get("margin_m", 50)), "--seed", str(a.get("seed", 1))], "place_osm_buildings", a.get("wait_s", 50))
def t_streetscape(a):
    m = a["map"]; core().snapshot(M_of(m), "streetscape")
    return run(["tools/layout/streetscape.py", wf(m, MAPS[m]["layout"])], "streetscape", a.get("wait_s", 50))
def t_decorate(a):
    m = a["map"]; core().snapshot(M_of(m), "decorate")
    return run(["tools/layout/decorate.py", wf(m, MAPS[m]["layout"]), wf(m, MAPS[m]["map"]), wf(m, a["build"]), "--seed", str(a.get("seed", 7))], "decorate", a.get("wait_s", 50))
def t_export(a):
    m = a["map"]; return run(["tools/layout/export.py", wf(m, MAPS[m]["layout"]), wf(m, MAPS[m]["map"]), wf(m, a["graded_build"]), wf(m, a["out_build"])], "export", a.get("wait_s", 50))
def t_deploy(a):
    m = a["map"]; argv = ["tools/deploy.py", wf(m, a["build"]), MAPS[m]["game_name"], mp(m, "mod_spawns"), wf(m, "editor_saves")] + (["--force"] if a.get("force") else [])
    return run(argv, "deploy", a.get("wait_s", 50))
def t_job(a):
    J = JOBS.get(a.get("id", ""))
    if J is None: return {"jobs": [job_view(j, 200) for j in JOBS.values()]}
    t0 = time.time()
    while J["state"] == "running" and time.time() - t0 < a.get("wait_s", 25): time.sleep(0.5)
    return job_view(J)

M_ = {"type": "string", "description": "a project folder name, e.g. 'chattanooga' (the maps tool lists them)"}
W_ = {"type": "number", "description": "seconds to wait before returning a job id (default 50)"}
TOOLS = [
 ("maps", t_maps, "List the map projects for the layout tools (the editor's projects folder: each one's layout and map files, terrain build, mod folder) and check this Python has the packages the tools need.", {}, []),
 ("align_to_lidar", t_align, "Nudge the layout (roads, junctions, lots, decks) onto the lidar where OSM traced streets 2-5 m off: per-road offsets to the smoothest lidar line, blended into one smooth field (sigma 20 m, at most 5 m). Moved objects are marked `aligned`; a rerun only touches unmarked ones and editor-drawn objects never move, so it is safe to call again. Rewrites <layout> (backup <layout>.before_align.json the first time).",
  {"map": M_, "sigma": {"type": "number", "description": "blend distance, m (default 20)"}, "max_m": {"type": "number", "description": "largest move, m (default 5)"}, "dry_run": {"type": "boolean"}, "wait_s": W_}, ["map"]),
 ("standardize_roads", t_standardize, "Road widths, lanes and classes from road_classes.json; divided carriageways; one profile per named street (pieces under 200 m take the street's most common profile). Rewrites <layout> (keeps <layout>.bak).",
  {"map": M_, "dry_run": {"type": "boolean"}, "wait_s": W_}, ["map"]),
 ("layout_to_islandgen", t_to_islandgen, "Write the layout's bridge earthworks (pads, clearance and road-floor zones), a markup layer (decks, walls, roads) and optionally the roads as a path network, as one IslandGen batch file in the map's IslandGen references folder. Apply it with IslandGen's batch(ops_file=<islandgen_ops_file>, label='layout') after undoing the previous label.",
  {"map": M_, "ground_build": {"type": "string", "description": "build folder whose .land is the ground (default from maps.json)"}, "out": {"type": "string", "description": "file name (default ops_bridges.json)"},
   "roads": {"type": "boolean", "description": "include the roads network (default true)"}, "max_grade": {"type": "number", "description": "roads' max grade (default 0.25)"}, "markup_roads": {"type": "boolean"}, "wait_s": W_}, ["map"]),
 ("grade", t_grade, "Final height pass from the layout on a base build; writes <out_build>. islandgen=true (default): the base build's heights come from IslandGen, which already made the bridge earthworks, underpass floors and road grades; grade levels building pads, smooths roads and holds the river. islandgen=false: grade everything from the clean lidar landform. About 3 minutes: returns a job id.",
  {"map": M_, "base_build": {"type": "string", "description": "base build folder, e.g. build_v10ig (IslandGen heights) or build_v1"}, "islandgen": {"type": "boolean"}, "out_build": {"type": "string", "description": "e.g. build_v10g"}, "shapes": {"type": "boolean"}, "clear_m": {"type": "number", "description": "clearance under decks (default 5)"}, "wait_s": W_}, ["map", "base_build", "out_build"]),
 ("place_osm_buildings", t_buildings, "Stock buildings on the OSM outlines: kits from the map's kits.json (zones, kit rules from the user's catalogue labels), fitted clear of the layout's roads and each other, moved by the alignment field, written as layout buildings with src 'osm' (replacing earlier ones; hand, editor and agent buildings are kept). Saves an undo copy first.",
  {"map": M_, "margin_m": {"type": "number", "description": "keep buildings within this distance of the play area (default 50)"}, "seed": {"type": "integer"}, "wait_s": W_}, ["map"]),
 ("streetscape", t_streetscape, "Streets that serve houses get kerbs, sidewalks behind a grass verge, driveways and front walks (spines with src 'gen:*', replaced on every run); roads with their own street settings (edit set street) keep them. Saves an undo copy first.", {"map": M_, "wait_s": W_}, ["map"]),
 ("decorate", t_decorate, "Trees, bushes and props as layout decor (src 'decor:*'; species from the map config's 'decor'), clear of roads, lots, buildings and steep ground; earlier decor is replaced except items the user moved. Needs a build for the terrain. Saves an undo copy first.",
  {"map": M_, "build": {"type": "string", "description": "build whose terrain is used, e.g. build_v10ig"}, "seed": {"type": "integer"}, "wait_s": W_}, ["map", "build"]),
 ("export", t_export, "Game files from the layout on a graded build: ground paint, markings, kerbs, bridge decks, railings and abutment walls, river; writes <out_build>.",
  {"map": M_, "graded_build": {"type": "string"}, "out_build": {"type": "string"}, "wait_s": W_}, ["map", "graded_build", "out_build"]),
 ("deploy", t_deploy, "Copy a build into the dev install's test mod (never the Steam install). Stops if the editor saved the map since the last deploy (archives the save first) unless force=true.",
  {"map": M_, "build": {"type": "string"}, "force": {"type": "boolean"}, "wait_s": W_}, ["map", "build"]),
 ("job", t_job, "Follow a running job (waits up to wait_s, default 25) or, with no id, list the jobs.", {"id": {"type": "string"}, "wait_s": W_}, []),
]
BY = {n: f for n, f, *_ in TOOLS}

# --- vision and editing, in-process (maptools_core.py) --------------------------------------------------------------------
def t_render(a):
    b64, info = core().render(M_of(a["map"]), a["region"], a.get("size", 900), a.get("layers"), a.get("build"), a.get("labels"), a.get("colour_by_height", False))
    return {"__image__": b64, "info": info}
def t_query(a): return core().query(M_of(a["map"]), a.get("region"), a.get("ids"), a.get("kinds"), a.get("detail", "brief"), a.get("limit", 200))
def t_profile(a): return core().profile(M_of(a["map"]), a["p0"], a["p1"], a.get("step", 2.0), a.get("build"))
def t_types(a): return core().find_types(a.get("text"), a.get("max_w"), a.get("max_l"), a.get("min_w"), a.get("min_l"), a.get("role"), a.get("include_do_not_use", False), a.get("limit", 30))
def t_edit(a): return core().apply_ops(M_of(a["map"]), a["ops"], a.get("dry_run", False))
def t_undo(a): return core().undo(M_of(a["map"]), a.get("steps", 1)) if not a.get("list") else core().history(M_of(a["map"]))
def t_notes(a): return core().notes(M_of(a["map"]), a.get("action", "list"), a.get("x"), a.get("y"), a.get("text"), a.get("index"), a.get("region"))
R_ = {"type": "array", "items": {"type": "number"}, "description": "[x0, y0, x1, y1] game metres (x east, y north)"}
TOOLS += [
 ("render", t_render, "A picture of a region: terrain hillshade (latest build unless `build`), north up, with roads, paths, bridge decks (end heights), lots, buildings, decor, the editor's notes and a coordinate grid. Labels (ids/names) are on by default below 450 m across.",
  {"map": M_, "region": R_, "size": {"type": "integer", "description": "longest side, px (default 900)"}, "layers": {"type": "array", "items": {"type": "string"}, "description": "any of roads, paths, decks, lots, buildings, decor, notes, grid"},
   "build": {"type": "string"}, "labels": {"description": "false, true/'names' (named streets, decks; default below 450 m) or 'ids' (every object's id)"}, "colour_by_height": {"type": "boolean"}}, ["map", "region"]),
 ("query", t_query, "Compact list of layout objects in a region or by id: spines (id, kind, class, name, width, length, lanes; decks with end heights), lots/zones (area, centre), buildings and decor (type, position, yaw). detail='full' returns stored records, 'count' only counts.",
  {"map": M_, "region": R_, "ids": {"type": "array", "items": {"type": "string"}}, "kinds": {"type": "array", "items": {"type": "string"}, "description": "road, path, bridge, lot, zone, building, decor"},
   "detail": {"type": "string"}, "limit": {"type": "integer"}}, ["map"]),
 ("profile", t_profile, "Cross-section of the build's terrain from p0 to p1: ground every 10 m, min/max, steepest grade, decks over the line (top heights and the clearance under the 2.3 m slab) and roads/paths crossing it.",
  {"map": M_, "p0": {"type": "array", "items": {"type": "number"}}, "p1": {"type": "array", "items": {"type": "number"}}, "step": {"type": "number"}, "build": {"type": "string"}}, ["map", "p0", "p1"]),
 ("find_types", t_types, "Search the building/prop catalogue (types, the user's labels, model sizes): words in the type, name, role or notes; size limits in metres (footprint width/length, either way round). Sorted by how often stock maps use them; do-not-use types are left out.",
  {"text": {"type": "string"}, "max_w": {"type": "number"}, "max_l": {"type": "number"}, "min_w": {"type": "number"}, "min_l": {"type": "number"}, "role": {"type": "string"}, "include_do_not_use": {"type": "boolean"}, "limit": {"type": "integer"}}, []),
 ("edit", t_edit, "Edit the layout: a list of ops applied together as one undo step (the editor shows the change live). Ops: add_spine {kind road|path, pts, cls, name, width_m, lanes, smooth, material, snap_m=2 (ends join nearby roads, inserting a junction point)}; add_zone {kind lot|plaza|pad, pts}; place {type, x, y, yaw_deg, decor?: tree|bush|...} (checked against roads and buildings: warnings); set {id, fields}; set_pts {id, pts}; move {ids, dx, dy}; rotate {ids, deg, about?}; delete {ids}. dry_run checks without writing.",
  {"map": M_, "ops": {"type": "array", "items": {"type": "object"}}, "dry_run": {"type": "boolean"}}, ["map", "ops"]),
 ("undo", t_undo, "Restore the layout as it was before the last `steps` edits (every edit and tool run that rewrote the layout through this server is saved in <folder>/layout_history). list=true shows the saved versions.",
  {"map": M_, "steps": {"type": "integer"}, "list": {"type": "boolean"}}, ["map"]),
 ("notes", t_notes, "The editor's notes for the agent (markup.json): list (optionally in a region), add (x, y, text: shown in the editor), remove (index).",
  {"map": M_, "action": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}, "text": {"type": "string"}, "index": {"type": "integer"}, "region": R_}, ["map"]),
]
# --- the editor tools (editor_mcp.py), with the two names both sets use made distinct ---------------------------------------------
REN = {"export": "editor_export", "job": "editor_job"}
for n, f, d, p, r in ED.TOOLS_:
    TOOLS.append((REN.get(n, n), f, d.replace("Follow it with job.", "Follow it with editor_job.") if n == "export" else d, p, r))
BY = {n: f for n, f, *_ in TOOLS}
ED_NAMES = {REN.get(t[0], t[0]) for t in ED.TOOLS_}                              # editor tools check their own arguments (new_project: map is a game map key)
def listed():
    """tools whose inputs exist: layout_to_islandgen only where a project has an IslandGen references folder (development)"""
    ig = any(v.get("islandgen_refs") for v in MAPS.values())
    return [t for t in TOOLS if t[0] != "layout_to_islandgen" or ig]

def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def handle(msg):
    mid, meth, prm = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if meth == "initialize":
        return {"protocolVersion": prm.get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}}, "serverInfo": {"name": "TDFDMapTools", "version": "2.0"}}
    if meth == "tools/list":
        refresh_maps(); return {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}} for n, f, d, p, r in listed()]}
    if meth == "tools/call":
        n = prm.get("name"); a = prm.get("arguments") or {}
        try:
            if n not in BY: raise ValueError(f"unknown tool {n}")
            refresh_maps()                                                       # projects made or removed while the server runs
            if n not in ED_NAMES and "map" in a and isinstance(a["map"], str) and a["map"] not in MAPS: raise ValueError(f"unknown map '{a['map']}'; known: {', '.join(MAPS)} (the maps tool)")
            res = BY[n](a); err = isinstance(res, dict) and res.get("state") == "failed"
            if isinstance(res, dict) and "__image__" in res:
                return {"content": [{"type": "image", "data": res["__image__"], "mimeType": "image/png"}, {"type": "text", "text": json.dumps(res["info"])}], "isError": False}
            return {"content": [{"type": "text", "text": res if isinstance(res, str) else json.dumps(res, separators=(",", ":"))}], "isError": err}   # text answers (script_*) as they are
        except Exception as e:
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if meth == "ping": return {}
    if mid is None: return None                                                  # notifications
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
