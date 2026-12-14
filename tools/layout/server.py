"""server.py [--map <folder>] [--port 8780] - the layout editor as a small local web server (user, 13 Nov: see Claude's
changes live, like IslandGen). Runs on the user's PC (Windows, plain Python 3, no packages); open http://localhost:8780.
<folder> holds la_layout.json and editor/ (made by make_editor.py). Files it serves and writes:
  /                     editor/index.html (+ data.js, hillshade.png, sat/ images)
  /v2/                  the new editor (tools/editor2: index.html, editor.css, core.js, view.js, ui.js), same API and map files
  /thumbs/<type>.png    MapBuild/tools/data/thumbs (<type>.webp there)
  GET  /api/version     {layout, sat, markup}: change stamps (the page polls this once a second)
  GET  /api/layout      {version, layout}         PUT /api/layout {base, layout}: 409 + current if base is stale
  GET/PUT /api/sat      editor/sat.json   (satellite images: src, m, t, opacity, visible)
  GET/PUT /api/markup   markup.json       (the user's drawings and notes for Claude)
  POST /api/upload?name=<file>   raw bytes -> editor/sat/<file>
  GET  /api/projects    the map folders with an editor (<projects>/*/editor/index.html + *_layout.json; paths.WORK); POST /api/project?name= switches to one
  GET  /api/tools       the map's tool buttons (<folder>/editor/tools.json) and whether this Python has the packages they need
  POST /api/run?tool=<name>   runs that tool (one at a time) in MapBuild; GET /api/job -> {state, tool, log, code}
The layout file is <folder>/*_layout.json (la_layout.json for Los Alamos, ch_layout.json for Chattanooga).
Writes are atomic (temp file + replace), so Claude can edit the same files from the other side."""
import http.server, socketserver, json, os, sys, argparse, threading, urllib.parse, mimetypes, webbrowser
mimetypes.add_type("image/webp", ".webp")
ap = argparse.ArgumentParser(); here = os.path.dirname(os.path.abspath(__file__))
ap.add_argument("--map", default=None); ap.add_argument("--port", type=int, default=None)   # --port: default Preferences' port (paths.port(), 8780)   # --map: a map folder; default: the last project loaded (editor_last.json), else the first found
ap.add_argument("--no-browser", action="store_true"); ap.add_argument("--v2", action="store_true"); a, _extra = ap.parse_known_args()   # --v2: open the new editor. Unknown arguments are ignored (12 Dec: a stale shortcut passed powershell's), so the editor still starts
if _extra: print("Ignored unknown arguments:", " ".join(_extra), flush=True)
ED2 = os.path.abspath(os.path.join(here, "..", "editor2")); sys.path.insert(0, ED2); sys.dont_write_bytecode = True; import paths; sys.dont_write_bytecode = False
if a.port is None: a.port = paths.port()
import socket as _sk                                                   # already running (a second start, the launcher): open the page and stop
try:
    with _sk.create_connection(("127.0.0.1", a.port), timeout=0.5): pass
    print(f"The editor is already running on port {a.port}: opening it.", flush=True)
    if not a.no_browser: webbrowser.open(f"http://localhost:{a.port}" + ("/v2/" if a.v2 else ""))
    sys.exit(0)
except OSError: pass
THUMBS = os.path.abspath(os.path.join(here, "..", "data", "thumbs"))                 # shipped (make_data.py; user, 27 Nov: keep the thumbnails)
if not os.path.isdir(THUMBS): THUMBS = os.path.abspath(os.path.join(here, "..", "..", "catalogue", "thumbs"))
ED2 = os.path.abspath(os.path.join(here, "..", "editor2"))                # the new editor's own files
import glob, subprocess
sys.path.insert(0, ED2); sys.dont_write_bytecode = True; import paths; sys.dont_write_bytecode = False                                    # projects, cache and settings: the user's folder (paths.py)
WORK = paths.WORK; LAST = paths.LAST
if not paths.DEV:                                 # the program folder stays untouched (a Workshop folder): compiled Python files go to the cache
    sys.pycache_prefix = os.path.join(paths.CACHE, "pyc"); os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix
def projects():                                   # user, 21 Nov: switch between current projects from the page
    out = []
    for d in sorted(glob.glob(os.path.join(WORK, "*"))):
        lay = [f for f in sorted(glob.glob(os.path.join(d, "*_layout.json"))) if os.path.basename(f).count(".") == 1]
        if lay and os.path.isfile(os.path.join(d, "editor", "index.html")): out.append(dict(name=os.path.basename(d), layout=os.path.basename(lay[0])))
    return out
def set_project(folder):
    global ROOT, ED, LAYOUT, FILES
    ROOT = os.path.abspath(folder); ED = os.path.join(ROOT, "editor")
    LAYOUT = ([f for f in sorted(glob.glob(os.path.join(ROOT, "*_layout.json"))) if os.path.basename(f).count(".") == 1] or [os.path.join(ROOT, "la_layout.json")])[0]
    FILES = dict(layout=LAYOUT, sat=os.path.join(ED, "sat.json"), markup=os.path.join(ROOT, "markup.json"))
    gp = glob.glob(os.path.join(ROOT, "*_gameplay.json")); FILES["gameplay"] = gp[0] if gp else os.path.join(ROOT, "_none_gameplay.json")   # stamped only: the page reloads it when an agent changed it (MCP)
    try: json.dump({"project": os.path.basename(ROOT)}, open(LAST, "w"))
    except Exception: pass
_start = a.map
if not _start:
    last = json.load(open(LAST)).get("project") if os.path.exists(LAST) else None
    names = [p_["name"] for p_ in projects()]
    if not names:                                 # first run: a starter map, so the editor opens on something (project_ops.starter_project)
        print("First run: making a starter map in", WORK, flush=True)
        import project_ops; _start = project_ops.starter_project(WORK)
    else: _start = os.path.join(WORK, last if last in names else names[0])
set_project(_start)
MB = os.path.abspath(os.path.join(here, "..", ".."))                   # MapBuild: tools run from here
import importlib
_api = {}
def API():                                        # the new editor's endpoints (/api/v2/*, tools/editor2/editor_api.py), reloaded when the file changes
    f = os.path.join(ED2, "editor_api.py")
    if not os.path.exists(f): return None
    mt = os.path.getmtime(f)
    if _api.get("mt") != mt:
        if ED2 not in sys.path: sys.path.insert(0, ED2)
        import editor_api; _api["m"] = importlib.reload(editor_api) if "m" in _api else editor_api; _api["mt"] = mt
    return _api["m"]
def v2(h, method):
    u = urllib.parse.urlparse(h.path)
    if not u.path.startswith("/api/v2/"): return False
    m = API()
    if m is None: h.send(404, {"error": "tools/editor2/editor_api.py is missing"}); return True
    with LOCK: ctx = dict(root=ROOT, ed=ED, layout=LAYOUT, job=JOB, run_steps=run_steps)
    m.handle(h, method, u, ctx); return True
JOB = {"state": "idle", "tool": None, "log": "", "code": None}
def tools():
    f = os.path.join(ED, "tools.json")
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {"tools": []}
def missing_packages(mods):
    r = subprocess.run([sys.executable, "-c", "import importlib.util,sys; print(' '.join(m for m in sys.argv[1:] if importlib.util.find_spec(m) is None))", *mods], capture_output=True, text=True)
    return r.stdout.split()
def run_tool(t):
    sub = {"{layout}": LAYOUT, "{folder}": ROOT, "{map}": os.path.join(ROOT, tools().get("map", "")), "{mapbuild}": MB}
    argv = [sys.executable, "-u"] + [sub.get(x, x) for x in t["argv"]]
    JOB.update(state="running", tool=t["name"], log="$ " + " ".join(os.path.relpath(x, MB) if os.path.isabs(x) and x.startswith(MB) else x for x in argv[2:]) + "\n", code=None)
    try:
        pr = subprocess.Popen(argv, cwd=MB, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for line in pr.stdout: JOB["log"] += line
        JOB["code"] = pr.wait(); JOB["state"] = "done" if JOB["code"] == 0 else "failed"
    except Exception as e: JOB["log"] += f"\n{e}"; JOB["state"] = "failed"
def run_steps(name, steps, cwd=None):            # a job of several steps (argv lists without the python executable); stops at the first failure
    def go():
        JOB.update(state="running", tool=name, log="", code=None)
        for st in steps:
            if callable(st):
                try: JOB["log"] += (st() or "") + "\n"; continue
                except Exception as e: JOB["log"] += f"\n{type(e).__name__}: {e}\n"; JOB.update(state="failed", code=1); return
            argv = [sys.executable, "-u"] + st; JOB["log"] += "$ " + " ".join(os.path.relpath(x, MB) if os.path.isabs(x) and x.startswith(MB) else x for x in st) + "\n"
            try:
                pr = subprocess.Popen(argv, cwd=cwd or MB, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
                for line in pr.stdout: JOB["log"] += line
                JOB["code"] = pr.wait()
            except Exception as e: JOB["log"] += f"\n{e}"; JOB["code"] = 1
            if JOB["code"] != 0: JOB["state"] = "failed"; return
        JOB["state"] = "done"; JOB["code"] = 0
    if JOB["state"] == "running": return False
    JOB["state"] = "running"; threading.Thread(target=go, daemon=True).start(); return True
LOCK = threading.Lock()
def stamp(p): return str(os.stat(p).st_mtime_ns) if os.path.exists(p) else "0"
def write_atomic(p, data):
    tmp = p + ".tmp"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, p)
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
    def body(self): n = int(self.headers.get("Content-Length", 0)); return self.rfile.read(n)
    def do_GET(self):
        if v2(self, "GET"): return
        u = urllib.parse.urlparse(self.path); p = u.path
        if p == "/api/version":
            gp = glob.glob(os.path.join(ROOT, "*_gameplay.json"))
            if gp: FILES["gameplay"] = gp[0]
            return self.send(200, dict({k: stamp(v) for k, v in FILES.items()}, port=a.port, project=os.path.basename(ROOT)))
        if p == "/api/tools":
            T = tools(); need = sorted({m for t in T.get("tools", []) for m in t.get("needs", [])})
            return self.send(200, {"tools": T.get("tools", []), "missing": missing_packages(need) if need else [], "layout": os.path.basename(LAYOUT)})
        if p == "/api/job": return self.send(200, JOB)
        if p == "/api/projects": return self.send(200, {"current": os.path.basename(ROOT), "projects": projects()})
        if p in ("/api/layout", "/api/sat", "/api/markup"):
            k = p.split("/")[-1]; f = FILES[k]
            with LOCK:
                v = stamp(f); d = json.load(open(f, encoding="utf-8")) if os.path.exists(f) else None
            return self.send(200, {"version": v, k: d})
        if p in ("/v2", "/v2/"): p = "/v2/index.html"                     # the new editor (📄5.2f milestone 1): tools/editor2, same API and files
        if p.startswith("/v2/"):
            fp = os.path.normpath(os.path.join(ED2, os.path.basename(urllib.parse.unquote(p))))
            if not fp.startswith(ED2) or not os.path.isfile(fp): return self.send(404, b"not found", "text/plain")
            return self.send(200, open(fp, "rb").read(), (mimetypes.guess_type(fp)[0] or "application/octet-stream") + ("; charset=utf-8" if fp.endswith((".js", ".css", ".html")) else ""))
        if p.startswith("/thumbs/"):
            fp = os.path.join(THUMBS, os.path.basename(p))
            if not os.path.isfile(fp) and fp.endswith(".png"): fp = fp[:-4] + ".webp"          # tools/data ships WebP (make_data.py)
        else: fp = os.path.normpath(os.path.join(ED, urllib.parse.unquote(p.lstrip("/")) or "index.html"))
        if p == "/": fp = os.path.join(ED, "index.html")
        if not (fp.startswith(ED) or fp.startswith(THUMBS)) or not os.path.isfile(fp): return self.send(404, b"not found", "text/plain")
        self.send(200, open(fp, "rb").read(), mimetypes.guess_type(fp)[0] or "application/octet-stream")
    def do_PUT(self):
        if v2(self, "PUT"): return
        p = urllib.parse.urlparse(self.path).path
        if p not in ("/api/layout", "/api/sat", "/api/markup"): return self.send(404, b"", "text/plain")
        k = p.split("/")[-1]; f = FILES[k]; req = json.loads(self.body() or b"{}")
        with LOCK:
            cur = stamp(f)
            if req.get("base") not in (None, cur) and k == "layout":
                return self.send(409, {"version": cur, k: json.load(open(f, encoding="utf-8"))})
            write_atomic(f, json.dumps(req[k], separators=(",", ":")).encode("utf-8"))
            return self.send(200, {"version": stamp(f)})
    def do_POST(self):
        if v2(self, "POST"): return
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/project":
            name = os.path.basename(urllib.parse.parse_qs(u.query).get("name", [""])[0])
            if name not in [p_["name"] for p_ in projects()]: return self.send(404, {"error": f"no project {name}"})
            if JOB["state"] == "running": return self.send(409, {"error": f"{JOB['tool']} is still running"})
            with LOCK: set_project(os.path.join(WORK, name))
            print(f"project: {name} ({os.path.basename(LAYOUT)})", flush=True); return self.send(200, {"ok": True, "current": name})
        if u.path == "/api/run":
            name = urllib.parse.parse_qs(u.query).get("tool", [""])[0]; t = next((t for t in tools().get("tools", []) if t["name"] == name), None)
            if t is None: return self.send(404, {"error": f"no tool {name}"})
            if JOB["state"] == "running": return self.send(409, {"error": f"{JOB['tool']} is still running"})
            JOB["state"] = "running"; threading.Thread(target=run_tool, args=(t,), daemon=True).start(); return self.send(200, {"ok": True})
        if u.path != "/api/upload": return self.send(404, b"", "text/plain")
        name = os.path.basename(urllib.parse.parse_qs(u.query).get("name", ["image.png"])[0]); os.makedirs(os.path.join(ED, "sat"), exist_ok=True)
        write_atomic(os.path.join(ED, "sat", name), self.body()); return self.send(200, {"src": "sat/" + name})
class S(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True; allow_reuse_address = os.name != "nt"   # on Windows it would let a second server share the port
srv = S(("127.0.0.1", a.port), H)
print(f"layout editor: http://localhost:{a.port}   (map folder {ROOT}, layout {os.path.basename(LAYOUT)}; Ctrl+C stops)", flush=True)
if not a.no_browser: threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{a.port}" + ("/v2/" if a.v2 else ""))).start()
try: srv.serve_forever()
except KeyboardInterrupt: pass
