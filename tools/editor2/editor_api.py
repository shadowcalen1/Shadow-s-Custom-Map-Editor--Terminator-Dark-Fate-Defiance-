"""editor_api.py - the new editor's server side (📄5.2f), loaded by tools/layout/server.py for /api/v2/*. Reloaded when this file
changes, so edits need no server restart.

project.json in the map folder holds what the editor needs between sessions:
  terrain_build   the build whose heights are the map's terrain (the base the next Export grades roads into)
  game_name       the map's file name in the game (tdf_chattanooga)
  heightmap_export  {lo, hi, file}: the range of the last exported 16-bit heightmap, offered again on import
Missing keys are filled from what the folder holds (the newest *ig build, else the newest build without a g suffix).

  GET  /api/v2/project              project.json + the builds in the folder
  PUT  /api/v2/project              {terrain_build?, ...}: save settings
  GET  /api/v2/heightmap?fmt=png|tif   the terrain as a file to download (png: 16-bit, range in the name; tif: 32-bit float metres)
  POST /api/v2/heightmap?name=&lo=&hi=   body = image bytes: a new terrain build with these heights (lo/hi: what black and white
                                         mean in metres; ignored for float TIFFs, which hold metres)"""
import os, re, json, glob, struct, zlib, shutil, io, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__)); MB = os.path.abspath(os.path.join(HERE, "..", ".."))
import sys
sys.path.insert(0, os.path.join(MB, "tools"))

def _num(b):                                  # build_v14ig -> (14, 'ig') for sorting
    m = re.match(r"build_v(\d+)(\w*)$", b) or re.match(r"build_(\w+?)(\d+)$", b)
    if not m: return (0, b)
    return (int(m.group(1)), m.group(2)) if m.group(1).isdigit() else (int(m.group(2)), m.group(1))
def builds(root):
    out = []
    for d in glob.glob(os.path.join(root, "build_*")):
        if os.path.isdir(d) and glob.glob(os.path.join(d, "*.land")) and os.path.basename(d) != "build_export": out.append(os.path.basename(d))
    return sorted(out, key=_num)
def game_name(root, terrain):
    lands = glob.glob(os.path.join(root, terrain, "*.land")) if terrain else []
    return os.path.basename(lands[0])[:-5] if lands else None
def project(root):
    p = os.path.join(root, "project.json"); P = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    B = builds(root)
    if not P.get("terrain_build") or P["terrain_build"] not in B:
        ig = [b for b in B if b.endswith("ig")]; plain = [b for b in B if re.match(r"build_v\d+$", b)]
        P["terrain_build"] = (ig or plain or B or [None])[-1]; P["terrain_guessed"] = True
    P.setdefault("game_name", game_name(root, P["terrain_build"]))
    return P, B
def save_project(root, P):
    P = {k: v for k, v in P.items() if k not in ("terrain_guessed", "builds")}
    tmp = os.path.join(root, "project.json.tmp"); json.dump(P, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, os.path.join(root, "project.json"))

def _land(root, P):
    import landio
    f = os.path.join(root, P["terrain_build"], P["game_name"] + ".land"); d = open(f, "rb").read()
    size_m, hm, H = landio.read_height(d); return f, d, size_m, hm, H

def hillshade(H, out):                       # as make_editor.py: north up, 1 px per metre
    import numpy as np
    from PIL import Image
    S = H.shape[0] - 1; Z = H[:S, :S].astype(float)
    gy, gx = np.gradient(Z); sh = np.clip(0.6 + 1.2 * (-gx - gy) / np.sqrt(1 + gx * gx + gy * gy), 0, 1)
    Image.fromarray(np.flipud(np.stack([sh * 205, sh * 190, sh * 160], -1)).astype(np.uint8)).save(out)

def export_heightmap(root, fmt):
    import numpy as np
    from PIL import Image
    P, _ = project(root); f, d, size_m, hm, H = _land(root, P); Z = H[::-1].astype(np.float64)     # row 0 = north, as image programs expect
    buf = io.BytesIO(); N = Z.shape[0]
    if fmt == "tif":
        Image.fromarray(Z.astype(np.float32), "F").save(buf, "TIFF"); fn = f"{P['game_name']}_height_{N}px_metres.tif"; info = {}
    else:
        lo, hi = float(np.floor(Z.min())), float(np.ceil(Z.max()))
        if hi - lo < 1: hi = lo + 1
        u = np.clip(np.round((Z - lo) / (hi - lo) * 65535), 0, 65535).astype(np.uint16)
        Image.fromarray(u).save(buf, "PNG"); fn = f"{P['game_name']}_height_{N}px_{lo:g}-{hi:g}m.png"; info = {"lo": lo, "hi": hi}
        P["heightmap_export"] = dict(info, file=fn, build=P["terrain_build"], when=time.strftime("%Y-%m-%d %H:%M")); save_project(root, P)
    return buf.getvalue(), fn, info

def import_heightmap(root, ed, data, name, lo, hi):
    import numpy as np
    from PIL import Image
    import landio
    P, B = project(root); f, d, size_m, hm, H0 = _land(root, P); N = H0.shape[0]
    im = Image.open(io.BytesIO(data)); mode = im.mode
    A = np.array(im)
    if A.ndim == 3: A = A[..., :3].mean(-1)                            # colour image: use the grey level
    A = A.astype(np.float64)
    if mode == "F": Z = A                                                         # float TIFF: metres already
    else:
        top = 65535.0 if (A.max() > 255 or mode.startswith("I")) else 255.0
        if lo is None or hi is None: return {"error": "Say what black and white mean in metres (this image does not store metres)."}
        Z = lo + A / top * (hi - lo)
    note = ""
    if Z.shape[0] != Z.shape[1]:                                       # not square: its centred square (13 Dec)
        import project_ops; h0, w0 = Z.shape; Z = project_ops.square_crop(Z); A = Z; note = f"cropped from {w0} x {h0} to its centred {Z.shape[0]} x {Z.shape[0]}; "
    if Z.shape[0] != N:
        from scipy import ndimage
        Z = ndimage.zoom(Z, (N - 1) / (Z.shape[0] - 1), order=1)[:N, :N]
        if Z.shape[0] < N: Z = np.pad(Z, ((0, N - Z.shape[0]), (0, N - Z.shape[1])), mode="edge")
        note += f"resized from {A.shape[0]} to {N} samples; "
    Z = Z[::-1]                                                          # back to row 0 = south
    if Z.min() < 0: return {"error": f"The lowest point would be {Z.min():.1f} m: heights must be 0 m or more. Raise 'black is'."}
    r = import_heights_array(root, ed, Z, name); r["note"] = (note + r.get("note", "")).strip("; "); return r

def import_heights_array(root, ed, Z, label):
    """Z: heights in metres, row 0 = south, the terrain build's size. A new terrain build build_hmN with these heights."""
    import numpy as np, landio
    P, B = project(root); f, d, size_m, hm, H0 = _land(root, P); note = ""
    new_hm = hm
    if Z.max() > hm: new_hm = float(np.ceil(Z.max() / 32) * 32); note += f"height range raised from {hm:g} to {new_hm:g} m; "
    k = 1
    while os.path.exists(os.path.join(root, f"build_hm{k}")): k += 1
    out = os.path.join(root, f"build_hm{k}"); os.makedirs(out)
    src = os.path.join(root, P["terrain_build"]); g = P["game_name"]
    for fn in os.listdir(src):
        if fn.startswith(g + ".") and not fn.endswith(".land"): shutil.copyfile(os.path.join(src, fn), os.path.join(out, fn))
    u = np.clip(np.round(Z / new_hm * 65535), 0, 65535).astype("<u2"); z = zlib.compress(u.tobytes(), 6)
    i = d.find(b"HGHT"); n = struct.unpack_from("<I", d, i + 4)[0]; nd = bytearray(d[:i] + b"HGHT" + struct.pack("<I", len(z)) + z + d[i + 8 + n:])
    if new_hm != hm: h = nd.find(b"HEAD"); struct.pack_into("<f", nd, h + 8, new_hm)
    open(os.path.join(out, g + ".land"), "wb").write(bytes(nd))
    back = landio.read_height(bytes(nd))[2]; dz = back - H0
    old = P["terrain_build"]; P["terrain_build"] = os.path.basename(out); P.setdefault("terrain_history", []).append({"from": old, "to": P["terrain_build"], "file": label, "when": time.strftime("%Y-%m-%d %H:%M")})
    save_project(root, P)
    try: hillshade(back, os.path.join(ed, "hillshade.png"))
    except Exception as e: note += f"(hillshade not redrawn: {e}) "
    moved = int((abs(dz) > 0.25).sum())
    return {"ok": True, "build": P["terrain_build"], "previous": old, "zmin": round(float(back.min()), 2), "zmax": round(float(back.max()), 2),
            "moved_cells": moved, "max_change_m": round(float(abs(dz).max()), 2), "note": note.strip("; ")}

_PS_DLG = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$own = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false}
if ($env:TDF_DLG_KIND -eq 'folder') {
  $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = $env:TDF_DLG_TITLE; $d.ShowNewFolderButton = $false
  if ($env:TDF_DLG_START) { $d.SelectedPath = $env:TDF_DLG_START }
  if ($d.ShowDialog($own) -eq 'OK') { [Console]::Out.Write($d.SelectedPath) }
} else {
  $d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = $env:TDF_DLG_TITLE; $d.Filter = $env:TDF_DLG_FILTER
  if ($env:TDF_DLG_START) { $d.InitialDirectory = $env:TDF_DLG_START }
  if ($d.ShowDialog($own) -eq 'OK') { [Console]::Out.Write($d.FileName) }
}
"""
def _dialog(kind, start, title, kinds=()):
    """a Windows open-file or folder dialog, opened by this server on the user's PC (a web page cannot see full paths).
    Windows' own dialog through PowerShell first: the editor's embedded Python has no tkinter (user, 15 Dec: "This Python has
    no file dialog"); tkinter elsewhere."""
    start = start if start and os.path.isdir(start) else ""
    if os.name == "nt":
        import subprocess
        env = dict(os.environ, TDF_DLG_KIND=kind, TDF_DLG_TITLE=title, TDF_DLG_START=start,
                   TDF_DLG_FILTER="|".join(f"{n} ({p})|{p}" for n, p in kinds) or "All files (*.*)|*.*")
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass", "-Command", _PS_DLG],
                               env=env, capture_output=True, timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            p = r.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff")
            if p: return {"path": os.path.normpath(p)}
            if r.returncode == 0: return {"cancelled": True}
            err = r.stderr.decode("utf-8", "replace").strip()[:200]
        except Exception as e: err = str(e)
    else: err = "not Windows"
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception: return {"error": f"The {'folder' if kind == 'folder' else 'file'} dialog could not open ({err}): type the path instead."}
    try:
        r = tk.Tk(); r.withdraw(); r.attributes("-topmost", True); r.update()
        if kind == "folder": p = filedialog.askdirectory(parent=r, initialdir=start or None, title=title, mustexist=True)
        else: p = filedialog.askopenfilename(parent=r, initialdir=start or None, title=title, filetypes=list(kinds))
        r.destroy()
    except Exception as e: return {"error": f"The dialog could not open ({e}): type the path instead."}
    return {"path": os.path.normpath(p)} if p else {"cancelled": True}
def pick_folder(start, title): return _dialog("folder", start, title)
def pick_file(start, title, kinds): return _dialog("file", start, title, kinds)

_ops_mt = {}
def handle(h, method, u, ctx):
    """h: the request handler (send, body); ctx: dict(root, ed)."""
    p = u.path[len("/api/v2"):]; q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}; root, ed = ctx["root"], ctx["ed"]
    try:
        if p == "/modtarget" and method == "GET":
            import project_ops as O2
            try: sp, note = O2.spawns_dir(q.get("path", ""), project(root)[0].get("game_name"))
            except ValueError as e: return h.send(200, {"error": str(e)})
            mr = O2.mod_root(sp); return h.send(200, {"spawns": sp, "mod": os.path.basename(mr), "note": note, "mod_json": os.path.exists(os.path.join(mr, "mod.json")), "parent_ok": os.path.isdir(os.path.dirname(mr))})
        if p == "/pickmap" and method == "POST":                      # a .land anywhere: the map's other files must sit beside it
            import project_ops as O2; g = O2.prefs_get().get("game_dir") or ""
            if q.get("path"):                                          # typed or pasted in the dialog
                t = os.path.normpath(q["path"].strip().strip('"'))
                r = {"path": t} if os.path.isfile(t if t.lower().endswith(".land") else t + ".land") else {"error": f"No .land file at {t}"}
            else: r = pick_file(q.get("start") or (os.path.join(g, "mods") if g else ""), "Choose a map's .land file", [("Map terrain", "*.land")])
            if r.get("path"):
                b = r["path"][:-5] if r["path"].lower().endswith(".land") else r["path"]
                r.update(name=os.path.basename(b), size=O2.land_size(b + ".land") or 0, records=os.path.exists(b + ".sws"))
            return h.send(200, r)
        if p == "/pickfolder" and method == "POST":
            return h.send(200, pick_folder(q.get("start", ""), q.get("title", "Choose a folder")))
        if p == "/project" and method == "GET":
            P, B = project(root); P["builds"] = B; return h.send(200, P)
        if p == "/project" and method == "PUT":
            P, B = project(root); req = json.loads(h.body() or b"{}")
            if "terrain_build" in req and req["terrain_build"] not in B: return h.send(400, {"error": "no such build"})
            P.update({k: v for k, v in req.items() if k in ("terrain_build", "game_name", "title", "modes", "mod_folder")}); save_project(root, P)
            if "terrain_build" in req:
                try: hillshade(_land(root, P)[4], os.path.join(ed, "hillshade.png"))
                except Exception as e: return h.send(200, {"ok": True, "warning": f"hillshade not redrawn: {e}"})
            return h.send(200, {"ok": True})
        if p == "/heightmap" and method == "GET":
            data, fn, info = export_heightmap(root, q.get("fmt", "png"))
            h.send_response(200); h.send_header("Content-Type", "image/tiff" if fn.endswith(".tif") else "image/png")
            h.send_header("Content-Disposition", f'attachment; filename="{fn}"'); h.send_header("Content-Length", str(len(data)))
            h.send_header("X-Height-Range", json.dumps(info)); h.send_header("Cache-Control", "no-store"); h.end_headers(); h.wfile.write(data); return
        if p == "/heightmap" and method == "POST":
            lo = float(q["lo"]) if q.get("lo") not in (None, "") else None; hi = float(q["hi"]) if q.get("hi") not in (None, "") else None
            r = import_heightmap(root, ed, h.body(), q.get("name", "heightmap.png"), lo, hi)
            return h.send(400 if "error" in r else 200, r)
        import project_ops as O
        if os.path.getmtime(O.__file__) != _ops_mt.get("t"):
            import importlib; O = importlib.reload(O); _ops_mt["t"] = os.path.getmtime(O.__file__)
        P, B = project(root); lay = ctx["layout"]
        if p == "/status" and method == "GET":
            st = O.status(root, P); st["modes"] = O.modes(root, P); st["game_name"] = P.get("game_name"); st["terrain_build"] = P.get("terrain_build"); st["grade_mode"] = O.grade_mode(P)
            st["job"] = ctx["job"]["state"]
            st["first_run"] = os.path.exists(os.path.join(O.paths.HOME, "first_run")); return h.send(200, st)
        if p == "/shortcuts" and method == "GET": return h.send(200, O.shortcuts_get())
        if p == "/shortcuts" and method == "PUT":
            try: return h.send(200, O.shortcuts_put(json.loads(h.body() or b"{}")))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/first_run_done" and method == "POST":
            f = os.path.join(O.paths.HOME, "first_run")
            if os.path.exists(f): os.remove(f)                      # the editor's own marker
            return h.send(200, {"ok": True})
        if p == "/categories" and method == "GET":
            cp = os.path.join(O.DATA, "catalogue", "categories.json")
            return h.send(200, json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {})
        if p == "/fence_types" and method == "GET":
            fp = os.path.join(O.DATA, "catalogue", "fence_types.json")
            return h.send(200, json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else [])
        if p == "/minimap" and method == "GET":
            if "v" not in q and "custom" not in q: return h.send(200, O.minimap_info(root, P))
            try: fp = O.minimap_file(root, P, {"m": "", "b": "_b", "f": "_f", "w": "_workshop"}.get(q.get("v", "m"), "?"), bool(q.get("custom")), bool(q.get("preview")))
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not os.path.exists(fp): return h.send(404, {"error": "no minimap yet"})
            data = open(fp, "rb").read(); h.send_response(200); h.send_header("Content-Type", "image/jpeg" if fp.endswith(".jpg") else "image/png"); h.send_header("Content-Length", str(len(data)))
            h.send_header("Cache-Control", "no-store"); h.end_headers(); h.wfile.write(data); return
        if p == "/workshop_picture" and method == "GET": return h.send(200, O.workshop_info(root, P))
        if p == "/workshop_picture" and method == "POST":               # Game › Workshop picture (13 Dec)
            try: return h.send(200, O.workshop_picture(root, P, lay, json.loads(h.body() or b"{}"), q.get("config")))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/minimap_draw" and method == "POST":                   # Game › Minimap › Draw now (13 Dec)
            try: return h.send(200, O.minimap_draw(root, P, lay, q.get("config"), None if "edge" not in q else q.get("edge") == "1"))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/minimap_custom" and method in ("POST", "DELETE"):
            try: return h.send(200, O.minimap_custom_put(root, h.body() if method == "POST" else b""))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/lightings" and method == "GET":
            try: return h.send(200, dict(list=O.lighting_list(), current=O.lighting_get(root, P)))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/lighting" and method == "PUT": return h.send(200, O.lighting_put(root, P, json.loads(h.body() or b"{}")))
        if p == "/prefs" and method == "GET": return h.send(200, O.prefs_get())
        if p == "/prefs" and method == "PUT":
            try: return h.send(200, O.prefs_put(json.loads(h.body() or b"{}")))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/final" and method == "GET": return h.send(200, O.final_defaults(root, P))
        if p == "/export" and method == "POST":
            req = json.loads(h.body() or b"{}")
            try: steps, info = O.export_plan(root, lay, P, req)
            except ValueError as e: return h.send(400, {"error": str(e), "code": "no_mod" if isinstance(e, O.NoModFolder) else None})
            if not ctx["run_steps"]("export " + info["build"], steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, dict(ok=True, **info))
        if p == "/rescale" and method == "GET":
            try: return h.send(200, O.rescale_height(root, P, q["x"], q["y"]) if "x" in q else O.rescale_info(root, P))
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/rescale" and method == "POST":
            req = json.loads(h.body() or b"{}")
            try: folder, steps = O.rescale_project(root, P, int(req.get("size", 0)), req.get("off", [0, 0]), req.get("fill", "extend"), req.get("title", ""), req.get("level"))
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"]("rescale " + folder, steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True, "folder": folder})
        if p == "/saveas" and method == "POST":
            req = json.loads(h.body() or b"{}")
            try: folder, gname, steps = O.save_as(root, lay, P, req.get("folder", ""), req.get("game_name", ""))
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"]("save as " + folder, steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True, "folder": folder, "game_name": gname})
        if p == "/import" and method == "GET": return h.send(200, O.import_preview(root, lay, P))
        if p == "/tool" and method == "POST":
            req = json.loads(h.body() or b"{}")
            try: steps = O.tool_plan(root, lay, P, req.get("tool", ""), req)
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"](req.get("tool"), steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True})
        if p == "/history" and method == "GET": return h.send(200, {"exports": O.export_history(root)})
        if p == "/history" and method == "POST":
            req = json.loads(h.body() or b"{}")
            try: return h.send(200, {"ok": True, "done": O.restore_export(root, lay, P, req.get("file", ""))})
            except ValueError as e: return h.send(400, {"error": str(e)})
        if p == "/cleanup" and method == "GET": return h.send(200, O.cleanup_plan(root, P))
        if p == "/cleanup" and method == "POST":
            if ctx["job"]["state"] == "running": return h.send(409, {"error": "a tool is still running"})
            return h.send(200, O.cleanup_apply(root, P, json.loads(h.body() or b"{}").get("builds", [])))
        if p == "/place/find" and method == "GET":
            try: return h.send(200, {"results": O.place_find(q.get("q", ""))})
            except Exception as e: return h.send(400, {"error": f"The place search did not answer: {e}"})
        if p == "/place/check" and method == "GET":
            try: return h.send(200, O.place_check(q["lat"], q["lon"]))
            except Exception as e: return h.send(400, {"error": f"Could not check the place: {e}"})
        if p == "/newmap" and method == "GET": return h.send(200, {"biomes": O.biomes(), "stock": O.stock_maps()})
        if p == "/newmap" and method == "POST":
            work = os.path.dirname(root); src = q.get("source")
            try:
                if src == "heightmap":
                    folder, steps = O.new_from_heightmap(work, q.get("title", ""), q.get("game_name", ""), h.body(), float(q["lo"]) if q.get("lo") else None, float(q["hi"]) if q.get("hi") else None,
                                                         int(q.get("size", 1024)), [float(v) for v in q.get("play", "0.2,0.2,0.8,0.8").split(",")], q.get("biome", "temperate"))
                elif src == "place":
                    folder, steps = O.new_from_place(work, q.get("title", ""), q.get("game_name", ""), float(q["lat"]), float(q["lon"]), int(q.get("size", 1024)), float(q.get("scale", 0.85)),
                                                     [float(v) for v in q.get("play", "0.2,0.2,0.8,0.8").split(",")], q.get("biome", "temperate"),
                                                     roads=q.get("roads") == "1", buildings=q.get("buildings") == "1", photos=q.get("photos") == "1", rot=float(q.get("rot") or 0))
                elif src == "existing": folder, steps = O.new_from_existing(work, q.get("title", ""), q.get("game_name", ""), q.get("map", ""), q.get("biome", "temperate"), q.get("roads", "convert"))
                else: return h.send(400, {"error": "That source is not built yet."})
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"]("new map " + folder, steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True, "folder": folder})
        if p == "/units" and method == "GET": return h.send(200, O.units_catalogue())
        if p == "/units/build" and method == "POST":
            try: steps = O.units_build_steps()
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"]("unit list", steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True})
        if p == "/units/import" and method == "POST":                  # a mod's added unit types (step 4)
            try: steps = O.units_import_steps(q.get("mod", ""))
            except ValueError as e: return h.send(400, {"error": str(e)})
            if not ctx["run_steps"]("unit import", steps): return h.send(409, {"error": "another tool is still running"})
            return h.send(200, {"ok": True})
        if p == "/units/img" and method == "GET":                     # a unit's icon or silhouette (cache/units/img, made by units.py)
            f = os.path.basename(q.get("f", "")); fp = os.path.join(O.UNITS_DIR, "img", f)
            if not f.endswith(".png") or not os.path.exists(fp): return h.send(404, {"error": "no such picture"})
            data = open(fp, "rb").read(); h.send_response(200); h.send_header("Content-Type", "image/png"); h.send_header("Content-Length", str(len(data)))
            h.send_header("Cache-Control", "max-age=3600"); h.end_headers(); h.wfile.write(data); return
        if p == "/gpdefs" and method == "GET": return h.send(200, O.gpdefs())
        if p == "/uprising_sectors" and method == "GET": return h.send(200, O.uprising_sectors())
        if p == "/gameplay" and method == "GET": return h.send(200, O.gameplay_get(root, P))
        if p == "/gameplay" and method == "PUT": return h.send(200, {"ok": True, "file": O.gameplay_put(root, P, json.loads(h.body() or b"{}"))})
        if p.startswith("/script"):                                    # Custom configurations' scripts (📄5.2g §6, script_ops.py)
            import script_ops as SO
            G = O.gameplay_get(root, P); c = next((x for x in G.get("configs", []) if x["id"] == q.get("config")), None)
            if p == "/script/catalogue" and method == "GET": return h.send(200, SO.catalogue() or {"missing": True, "game_dir": O.prefs_get().get("game_dir")})
            if p == "/script/catalogue/build" and method == "POST":
                try: steps = SO.catalogue_build_steps(O.prefs_get().get("game_dir"))
                except ValueError as e: return h.send(400, {"error": str(e)})
                if not ctx["run_steps"]("script catalogue", steps): return h.send(409, {"error": "another tool is still running"})
                return h.send(200, {"ok": True})
            if p == "/script/stock_text" and method == "GET":             # the game's text for keys a script uses (Messages menu, read-only)
                cc = next((x for x in G.get("configs", []) if x["id"] == q.get("config")), None) or {}
                gd = O.prefs_get().get("game_dir")
                if not gd: return h.send(400, {"error": "the game folder is not set (File › Preferences)"})
                if q.get("used") and cc:                                      # every key the script names, less the map's own
                    U = SO.used_text_keys(SO.script_get(root, P, cc), (SO.catalogue() or {}).get("entries", {})); MS = SO.messages_get(root, P)
                    own = {m["key"] for k in ("messages", "objectives", "dialogs") for m in MS.get(k, [])}
                    keys = sorted({k for v in U.values() for k in v} - own)
                else: keys = [k for k in q.get("keys", "").split(",") if k][:400]
                T = SO.stock_text(gd, cc.get("plays_as") or "uprising", O.stock_origin(root, P)[1], keys)
                return h.send(200, {"text": T, "missing": [k for k in keys if k not in T]})
            if p == "/script/find" and method == "GET":                   # the game's actions and conditions as signatures (for AI assistants)
                from script import text as TX
                cat = SO.catalogue()
                if not cat: return h.send(400, {"error": "the script catalogue is not made yet (Gameplay › Configurations › Custom, or POST /script/catalogue/build)"})
                if q.get("name"): return h.send(200, {"text": "\n\n".join(TX.entry(cat["entries"], x.strip()) for x in q["name"].split(",") if x.strip())})
                return h.send(200, {"text": TX.find(cat["entries"], q.get("q", ""), q.get("sort"), int(q.get("limit", 40)), q.get("category"))})
            if p == "/script/messages" and method == "GET": return h.send(200, SO.messages_get(root, P))
            if p == "/script/messages" and method == "PUT": return h.send(200, SO.messages_put(root, P, json.loads(h.body() or b"{}")))
            if p == "/script/audio" and method == "POST":               # a message line's .wav, kept in the project (audio/); converted at export
                import re as _re, io, wave
                nm = _re.sub(r"[^A-Za-z0-9_$-]+", "_", q.get("name", "line"))[:80] or "line"; data = h.body() or b""
                try: wave.open(io.BytesIO(data), "rb").getnframes()
                except Exception: return h.send(400, {"error": "That is not a .wav file the editor can read (PCM .wav)"})
                d = os.path.join(root, "audio"); os.makedirs(d, exist_ok=True); open(os.path.join(d, nm + ".wav"), "wb").write(data)
                return h.send(200, {"ok": True, "path": "audio/" + nm + ".wav"})
            if not c or c.get("mode") != "custom": return h.send(400, {"error": "no Custom configuration " + str(q.get("config"))})
            if p == "/script/version" and method == "GET": return h.send(200, {"version": SO.script_version(root, P, c)})
            if p == "/script" and method == "GET": M_ = SO.script_get(root, P, c); M_["_version"] = SO.script_version(root, P, c); return h.send(200, M_)
            if p == "/script" and method == "PUT" and q.get("base") and q["base"] != SO.script_version(root, P, c):   # changed since the page read it (an assistant): not overwritten
                return h.send(409, {"error": "the script was changed elsewhere since this page read it", "version": SO.script_version(root, P, c)})
            if p == "/script/text" and method == "GET":                   # for AI assistants (MCP): compact text with ids (script/text.py)
                from script import text as TX
                M_ = SO.script_get(root, P, c)
                if q.get("trigger"):
                    ids = [x.strip() for x in q["trigger"].split(",") if x.strip()]; byname = {t["name"]: t["id"] for t in M_["triggers"]}
                    return h.send(200, {"text": "\n\n".join(TX.trigger(M_, byname.get(x, x), int(q.get("max_lines", 150))) for x in ids), "version": SO.script_version(root, P, c)})
                return h.send(200, {"text": TX.outline(M_, SO.check(root, P, c, G), q.get("q"), int(q.get("offset", 0)), int(q.get("limit", 200)), c.get("plays_as")), "version": SO.script_version(root, P, c)})
            if p == "/script/ops" and method == "POST":                   # edits as operations (script/edit.py), saved once, checked
                from script import edit as ED, text as TX
                body = json.loads(h.body() or b"{}"); M_ = SO.script_get(root, P, c); cat = SO.catalogue() or {"entries": {}}
                if body.get("base") and body["base"] != SO.script_version(root, P, c): return h.send(409, {"error": "the script changed since you read it: read it again", "version": SO.script_version(root, P, c)})
                try: r = ED.apply(M_, body.get("ops") or [], cat.get("entries"))
                except ValueError as e: return h.send(400, {"error": str(e)})
                if body.get("dry_run"): return h.send(200, dict(r, dry_run=True))
                SO.script_put(root, P, c, M_); pr = SO.check(root, P, c, G); tch = set(r["touched"])
                return h.send(200, dict(r, ok=True, version=SO.script_version(root, P, c), errors=[x for x in pr if x["level"] == "error"][:20],
                                        notes=[x for x in pr if x["level"] != "error" and x.get("trigger") in tch][:20],
                                        text="\n\n".join(TX.trigger(M_, t, 40) for t in r["shown"][:3]) if body.get("show", True) else ""))
            if p == "/script" and method == "PUT": return h.send(200, {"ok": True, "problems": SO.script_check.check(SO.script_put(root, P, c, json.loads(h.body() or b"{}")), SO.catalogue() or {"entries": {}}, SO.zone_lists(root, P, G, c)), "version": SO.script_version(root, P, c)})
            if p == "/script/check" and method == "GET": return h.send(200, {"problems": SO.check(root, P, c, G)})
            if p == "/script/info" and method == "GET":
                M = SO.script_get(root, P, c); pr = SO.check(root, P, c, G)
                return h.send(200, {"triggers": len(M["triggers"]), "errors": sum(x["level"] == "error" for x in pr), "notes": sum(x["level"] == "note" for x in pr),
                                    "first": [x["text"] for x in pr if x["level"] == "error"][:3], "has_stock": os.path.exists(SO.stock_script_path(root, P)), "stock": dict(zip(("name", "source"), O.stock_origin(root, P))),
                                    "catalogue": SO.catalogue() is not None, "zones": sorted(SO.zone_names(G).values()), "zone_map": SO.zone_names(G)})
            if p == "/script/reset" and method == "POST":           # start again: the old script is kept in editor_saves
                f = SO.script_path(root, P, c["id"])
                if os.path.exists(f):
                    bk = os.path.join(root, "editor_saves"); os.makedirs(bk, exist_ok=True); os.replace(f, os.path.join(bk, os.path.basename(f)[:-5] + "_before_" + time.strftime("%Y%m%d_%H%M%S") + ".json"))
                c["start_from"] = q.get("start_from") or c.get("start_from") or "blank"; O.gameplay_put(root, P, G)
                M = SO.script_get(root, P, c); return h.send(200, {"ok": True, "triggers": len(M["triggers"])})
            return h.send(404, {"error": f"no {method} {u.path}"})
        if p == "/import" and method == "POST":
            req = json.loads(h.body() or b"{}"); return h.send(200, O.import_apply(root, lay, ed, P, req.get("parts", [])))
        return h.send(404, {"error": f"no {method} {u.path}"})
    except Exception as e:
        import traceback; traceback.print_exc()
        return h.send(500, {"error": f"{type(e).__name__}: {e}"})
