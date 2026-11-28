"""deploy.py <build_dir> <name> <mod_spawns_dir> <editor_saves_dir> - copy a generated map into the game's mod folder,
but never over unseen hand edits. The .sws written by the last deploy is fingerprinted in <editor_saves>/last_deploy.json;
if the mod's .sws differs (the user saved in the editor since), it is archived with a timestamp and the deploy STOPS,
so the edits can be merged (tools/merge_edits.py <archived save> <last deployed build .sws> <edits.json>) and rebuilt first. --force skips the check (after merging)."""
import sys, os, json, hashlib, shutil, time
b, n, m, es = sys.argv[1:5]; force = "--force" in sys.argv
# another mod in the same install with a map of the same name overrides this one (14 Nov: a copy of the standalone package hid
# v58-v67 from the editor, 📄6.2a). Stop, whatever --force says.
_mods = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(m))))
_here = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(m))))
if os.path.basename(_mods) == "mods":
    _dup = [d for d in os.listdir(_mods) if d != _here and os.path.exists(os.path.join(_mods, d, "basis", "spawns", n + ".sws"))]
    if _dup:
        print(f"STOP: mods {_dup} also contain {n}.sws and will override {_here}. Move them out of {_mods} first."); sys.exit(2)
h = lambda p: hashlib.sha1(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None
os.makedirs(es, exist_ok=True); st = os.path.join(es, "last_deploy.json")
last = json.load(open(st)) if os.path.exists(st) else {}
cur = h(os.path.join(m, n + ".sws"))
if cur and last.get(n) and cur != last[n]:
    keep = os.path.join(es, f"{n}_{time.strftime('%Y-%m-%d_%H%M', time.localtime(os.path.getmtime(os.path.join(m, n + '.sws'))))}.sws")
    shutil.copyfile(os.path.join(m, n + ".sws"), keep)
    if not force:
        print(f"STOP: {n}.sws in the mod folder was saved in the editor after the last deploy; archived as {keep}. Import it first."); sys.exit(2)
if not os.path.exists(os.path.join(b, n + ".sws")) or not os.path.exists(os.path.join(b, n + ".land")):
    print(f"STOP: no .sws/.land in {b} (export failed?)"); sys.exit(3)
for f in os.listdir(b):
    if f.startswith(n + ".") and not f.endswith((".json", ".npy", ".png")): shutil.copyfile(os.path.join(b, f), os.path.join(m, f))
last[n] = h(os.path.join(m, n + ".sws")); json.dump(last, open(st, "w"), indent=1)
print(f"deployed {b} -> {m}")
