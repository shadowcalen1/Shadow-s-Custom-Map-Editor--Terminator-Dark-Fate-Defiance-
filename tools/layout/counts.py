"""counts.py - rewrite a stock map script (.swt) for a different number of zones in a family (📄5.2f item 3g, version 2 step 1).

A family is a set of zones named by one number, e.g. point1..point6, retreat_1..retreat_4, arty1_1..arty1_5. A script names a family
in four ways, and each is rewritten for the new count K (the template has N):
  (a) a string variable listing the family            -> listed again for 1..K
  (b) one parameter naming several of the family      -> a full list 1..N becomes 1..K (a there-and-back loop stays a loop);
                                                          any other list keeps its order, numbers above K become K
  (c) a run of otherwise identical actions or conditions, one per member (any order, covering 1..N) -> one per member 1..K
  (c') with cycle=True, a run of same-named actions one per member in order 1..N, each different (the convoy's ambush squads):
      cycled to 1..K
  (d) triggers named by a member's number (point3_off, counterattack_3_on, force_drain_3) -> for K > N the last one is copied for
      N+1..K with new guids; references to it from other triggers (a_switchTriggerState) get a copy each. For K < N they are left
      for the caller's cut (their conditions name zones that are not on the map).
Single references outside (d) to a member above K are folded back into 1..K only for families marked zone_only (names that are
never also group names: patrol_1 and heli1_1 are group names too, so those families are only touched in lists and runs).
A family can also carry the script's count of it: score=True rewrites `g_teamN_score equal N` (win by holding every point).

fams: [{"fmt": "point{}", "n": 6, "k": 8, "zone_only": True, "score": True}]  ("fmt" has one {} for the number)"""
import re

def _rx(fmt):
    a, b = fmt.split("{}")
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(a) + r"(\d+)" + re.escape(b) + r"(?![A-Za-z0-9_])")

class _G:
    def __init__(self, t): self.v = max([int(x) for x in re.findall(r'guid="(\d+)"', t)] + [0]) + 1000
    def __call__(self): self.v += 1; return str(self.v)

def _fold(i, k): return (i - 1) % k + 1

def _list(names, F, rx, n, k):
    """a list of names (some of the family): rewritten, or None when it is not one of ours"""
    idx = [int(m[1]) if m else None for m in (rx.fullmatch(x) for x in names)]
    fam = [i for i in idx if i is not None]
    if len(fam) < 2: return None
    if idx == list(range(1, n + 1)): return [F.format(i) for i in range(1, k + 1)]
    if n > 2 and idx == list(range(1, n + 1)) + list(range(n - 1, 1, -1)):             # a there-and-back loop: 1..N..2
        return [F.format(i) for i in list(range(1, k + 1)) + list(range(k - 1, 1, -1))]
    if all(i is None or i <= k for i in idx): return None
    out = []
    for x, i in zip(names, idx):
        y = x if i is None else F.format(min(i, k))             # a loop keeps its far end far
        if not out or out[-1] != y: out.append(y)
    return out

def rewrite(t, fams):
    rep = []
    G = _G(t)
    for f in fams:
        F, n, k = f["fmt"], int(f["n"]), int(f["k"])
        if k == n or k < 1: continue
        rx = _rx(F); c0 = dict(var=0, par=0, run=0, fam=0, one=0, score=0)
        # (a) variables
        def var(m):
            vals = m.group(2).split(","); new = _list([v.strip() for v in vals], F, rx, n, k)
            if new is None: return m.group(0)
            c0["var"] += 1; return m.group(1) + ",".join(new) + m.group(3)
        t = re.sub(r'(<Variable name="[^"]*" type="string" default=")([^"]*)(")', var, t)
        # (d) index-named trigger families, for K > N: copy member N
        if k > n:
            TR = list(re.finditer(r'<Trigger[^>]*guid="(\d+)"[^>]*><Name>([^<]*)</Name>(.*?)</Trigger>\n?', t, re.S))
            mem = {}
            for m in TR:
                refs = {int(x[1]) for x in rx.finditer(m.group(3))}
                nums = [int(x) for x in re.findall(r"\d+", m.group(2))]
                if len(refs) == 1 and next(iter(refs)) in nums: mem.setdefault(next(iter(refs)), []).append(m)
            src = mem.get(n, [])
            if src:
                sg = {m.group(1) for m in src}; copies = {g: [] for g in sg}; new_tr = []
                for i in range(n + 1, k + 1):
                    gid = {m.group(1): G() for m in src}
                    for m in src:
                        b = m.group(0)
                        b = re.sub(r"(<Name>[^<]*?)(?<!\d)" + str(n) + r"(?!\d)([^<]*</Name>)", lambda q: q.group(1) + str(i) + q.group(2), b, 1)
                        b = rx.sub(lambda q: F.format(i) if int(q[1]) == n else q.group(0), b)
                        b = b.replace(f'guid="{m.group(1)}"', f'guid="{gid[m.group(1)]}"', 1)
                        for g2 in sg: b = b.replace(f"<Param>{g2}</Param>", f"<Param>{gid[g2]}</Param>")
                        b = re.sub(r'<(Action|Condition) guid="\d+"', lambda q: f'<{q.group(1)} guid="{G()}"', b)
                        new_tr.append(b)
                    for g in sg: copies[g].append(gid[g])
                def outside(m):
                    if m.group(1) in sg: return m.group(0)
                    def act(a):
                        x = a.group(0); g = re.findall(r"<Name>a_switchTriggerState</Name>\s*<Param>\w+</Param>\s*<Param>(\d+)</Param>", x)
                        if not g or g[0] not in sg: return x
                        return x + "".join(re.sub(r'guid="\d+"', f'guid="{G()}"', x.replace(f"<Param>{g[0]}</Param>", f"<Param>{c}</Param>"), 1) for c in copies[g[0]])
                    return re.sub(r"<Action[^>]*>.*?</Action>\n?", act, m.group(0), flags=re.S)
                head, tail = t[:TR[0].start()], t[TR[-1].end():]
                t = head + "".join(outside(m) for m in TR) + "".join(new_tr) + tail
                c0["fam"] = len(new_tr)
        # (c) runs, and (b) lists inside parameters, and single references
        def trig(m):
            body = m.group(0)
            items = list(re.finditer(r"<(Action|Condition)[^>]*>.*?</\1>\n?", body, re.S))
            norm = lambda x: re.sub(r'guid="\d+"', "", rx.sub("#F#", x))
            out_, pos, i = [], 0, 0
            while i < len(items):
                j = i
                while j + 1 < len(items) and items[j + 1].start() == items[j].end() and norm(items[j + 1].group(0)) == norm(items[i].group(0)): j += 1
                ids = [[int(q[1]) for q in rx.finditer(a.group(0))] for a in items[i:j + 1]]
                if j > i and all(len(x) == 1 for x in ids) and sorted(x[0] for x in ids) == list(range(1, n + 1)):
                    x0 = items[i].group(0)
                    out_ += [body[pos:items[i].start()]] + [re.sub(r'guid="\d+"', f'guid="{G()}"', rx.sub(F.format(q), x0), 1) for q in range(1, k + 1)]
                    pos = items[j].end(); c0["run"] += 1
                i = j + 1
            body = "".join(out_) + body[pos:]
            if f.get("cycle"):                                   # (c') a run of same-named actions, one per member in order but each its own (ambush squads): cycled
                items = list(re.finditer(r"<(Action|Condition)[^>]*>.*?</\1>\n?", body, re.S)); out_, pos, i = [], 0, 0
                nm_ = lambda x: re.search(r"<Name>(\w+)</Name>", x).group(1)
                while i < len(items):
                    j = i
                    while j + 1 < len(items) and items[j + 1].start() == items[j].end() and nm_(items[j + 1].group(0)) == nm_(items[i].group(0)): j += 1
                    run = items[i:j + 1]; ids = [[int(q[1]) for q in rx.finditer(a.group(0))] for a in run]
                    if len(run) == n and all(len(x) == 1 for x in ids) and [x[0] for x in ids] == list(range(1, n + 1)):
                        out_ += [body[pos:run[0].start()]] + [re.sub(r'guid="\d+"', f'guid="{G()}"', rx.sub(F.format(q), run[(q - 1) % n].group(0)), 1) for q in range(1, k + 1)]
                        pos = run[-1].end(); c0["run"] += 1
                    i = j + 1
                body = "".join(out_) + body[pos:]
            def par(p):
                v = p.group(1); sep = " " if " " in v else ","
                if len(rx.findall(v)) < 2: return p.group(0)
                new = _list(v.split(sep), F, rx, n, k)
                if new is None: return p.group(0)
                c0["par"] += 1; return "<Param>" + sep.join(new) + "</Param>"
            body = re.sub(r"<Param>([^<]*)</Param>", par, body)
            if f.get("zone_only") and k < n:
                nm = re.search(r"<Name>([^<]*)</Name>", body).group(1); nums = [int(x) for x in re.findall(r"\d+", nm)]
                refs_ = {int(q[1]) for q in rx.finditer(body)}
                if not (len(refs_) == 1 and next(iter(refs_)) in nums):           # not a (d) member (one member, named by its number): fold the reference back
                    def one(p):
                        v = p.group(1); ms = rx.findall(v)
                        if len(ms) != 1 or int(ms[0]) <= k: return p.group(0)
                        c0["one"] += 1; return "<Param>" + rx.sub(lambda q: F.format(_fold(int(q[1]), k)), v) + "</Param>"
                    body = re.sub(r"<Param>([^<]*)</Param>", one, body)
            if f.get("score"):
                def sc(p):
                    c0["score"] += 1; return p.group(1) + str(k) + p.group(2)
                body = re.sub(r"(<Name>c_variableOperations</Name>\s*<Param>g_team\d_score</Param>\s*<Param>equal</Param>\s*<Param>)" + str(n) + r"(</Param>)", sc, body)
            return body
        t = re.sub(r"<Trigger[^>]*>.*?</Trigger>", trig, t, flags=re.S)
        rep.append(f"{F.format('N')}: {n} -> {k} (" + ", ".join(f"{v} {kk}" for kk, v in c0.items() if v) + ")")
    return t, rep

if __name__ == "__main__":                                  # counts.py <in.swt> <out.swt> fmt:n:k[:zone][:score] ...
    import sys
    t = open(sys.argv[1], encoding="utf-8", errors="replace").read(); fams = []
    for a in sys.argv[3:]:
        p = a.split(":"); fams.append(dict(fmt=p[0], n=int(p[1]), k=int(p[2]), zone_only="zone" in p[3:], score="score" in p[3:]))
    t, rep = rewrite(t, fams); open(sys.argv[2], "w", encoding="utf-8").write(t); print("\n".join(rep))
