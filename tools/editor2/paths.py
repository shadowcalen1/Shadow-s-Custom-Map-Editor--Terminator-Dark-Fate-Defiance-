"""paths.py - where the map editor's program files and the user's own files live (📄5.2f packaging).

The program folder (MapBuild: tools/, tools/data/) may be a Steam Workshop download or an unpacked GitHub release: Steam can
replace it on an update, so nothing the user makes is written there. The user's files go to Documents\\TDF Map Editor:
  projects\\         one folder per map project
  cache\\            stock maps unpacked from the game's archives, the stock lighting list
  settings.json     Preferences (the game folder, the port)
  last_project.json the project opened last
The development checkout (MapBuild with catalogue\\ and work\\) keeps its old places, so nothing moves there.
TDF_MAPEDITOR_HOME overrides the user folder (tests, or a portable copy on a USB stick)."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MB = os.path.dirname(os.path.dirname(HERE))                      # the program folder: tools run from here
DATA = os.path.join(MB, "tools", "data")
DEV = os.path.isdir(os.path.join(MB, "catalogue")) and os.path.isdir(os.path.join(MB, "work")) and not os.environ.get("TDF_MAPEDITOR_HOME")

def documents():
    """the user's Documents folder (Windows: the real one, also when OneDrive or a policy moved it)"""
    if sys.platform == "win32":
        try:
            import ctypes, uuid
            from ctypes import wintypes
            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
            u = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")            # FOLDERID_Documents
            g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                out = p.value; ctypes.windll.ole32.CoTaskMemFree(p); return out
        except Exception: pass
    d = os.path.join(os.path.expanduser("~"), "Documents")
    return d if os.path.isdir(d) else os.path.expanduser("~")

if DEV:
    HOME = MB
    WORK = os.path.join(MB, "work")
    CACHE = os.path.join(WORK, "_gamecache")
    PREFS = os.path.join(MB, "editor_prefs.json")
    LAST = os.path.join(MB, "tools", "layout", "editor_last.json")
else:
    HOME = os.environ.get("TDF_MAPEDITOR_HOME") or os.path.join(documents(), "TDF Map Editor")
    WORK = os.path.join(HOME, "projects")
    CACHE = os.path.join(HOME, "cache")
    PREFS = os.path.join(HOME, "settings.json")
    LAST = os.path.join(HOME, "last_project.json")
for _d in (WORK, CACHE):
    try: os.makedirs(_d, exist_ok=True)
    except OSError: pass

DEFAULT_PORT = 8780
def port():
    """the port the editor runs on: Preferences (settings.json "port"), else 8780. The editor, the Steam launcher and the MCP
    server all read it here, so they agree (user, 10 Dec 15:19)"""
    try:
        import json
        v = int(json.load(open(PREFS, encoding="utf-8")).get("port") or DEFAULT_PORT)
        return v if 1024 <= v <= 65535 else DEFAULT_PORT
    except Exception: return DEFAULT_PORT

def rel(p):
    """a path for a map config: relative to the program folder when inside it (the tools join it to MapBuild), else absolute
    (a project in Documents; os.path.join with an absolute path keeps it, so the tools read both)"""
    p = os.path.abspath(p)
    try:
        r = os.path.relpath(p, MB)
        if not r.startswith(".."): return r.replace("\\", "/")
    except ValueError: pass                                       # another drive
    return p.replace("\\", "/")
