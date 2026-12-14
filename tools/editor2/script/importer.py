"""importer.py - a .swt script into the editor's model (📄5.2i; the model 📄5.2j §4; the Listen model 📄5.2g §2).

  imp = import_script(swt.Script, catalogue_entries) -> model dict (JSON-able)

Triggers become trigger nodes on the Trigger Graph: active="1" -> the Start node wired into Listen; conditions -> condition
nodes into Run when (AND for any="0", OR for any="1", NOT in front of an inverted one); c_triggerState -> the named trigger's
Listening output (NOT for deactive); c_triggerTimeOut -> a Pulse node. Each trigger's actions become its graph: jumps and labels
resolve into exec wires (swt.flow), a_gotoIf* become Branch nodes keeping their test, and every a_switchTriggerState stays in the
graph as a hidden switch node that the Trigger Graph draws as a wire from the trigger's Started, Finished or a Signal node into
the target's Listen or Stop (📄5.2i §3). So nothing is moved and the export writes every switch where it was.
A trigger the importer cannot model exactly (a cycle of plain jumps) keeps its actions verbatim and is reported.
"""
import re, collections
from script import swt

def _cat(entries, name): return (entries or {}).get(name) or {}

def invert_index(entries, name):
    """the parameter index of a condition's [select:normal,invert], or None"""
    for i, p in enumerate(_cat(entries, name).get('params', [])):
        if p.get('type') == 'select' and p.get('choices') == ['normal', 'invert']: return i
    return None

def import_script(s, entries=None, name=''):
    E = entries or {}
    latent = {k for k, e in E.items() if e.get('latent')}
    title = lambda a: _cat(E, a).get('title') or a
    M = dict(version=1, name=name, variables=[], triggers=[], tgraph=dict(nodes=[], wires=[], comments=[], groups=[]), graphs={},
             head=s.head, tail=s.tail if s.tail != '</Root>\n' else None, report=dict(notes=[], raw_triggers=[], signals=0, left_out=[]))
    R = M['report']
    for v in s.variables:
        M['variables'].append(dict(name=v['name'], type=v['type'], default=v['default'], scope='mission', attrs=v['attrs']))
    # trigger ids: t<guid>, unique even when a file repeats a guid
    ids = {}; by_guid = {}
    for k, t in enumerate(s.triggers):
        tid = 't%s' % (t.guid if t.guid not in (None, '') else 'x%d' % k)
        while tid in ids.values(): tid += '_'
        ids[k] = tid
        if t.guid not in by_guid: by_guid[t.guid] = tid
    TG = M['tgraph']; nid = [0]
    def tnode(**kw):
        nid[0] += 1; kw['id'] = 'n%d' % nid[0]; TG['nodes'].append(kw); return kw['id']
    def wire(a, ap, b, bp, **kw): TG['wires'].append(dict({'from': [a, ap], 'to': [b, bp]}, **kw))
    start = tnode(kind='start')
    switches = []                                  # (source tid, graph node, target tid, on)
    for k, t in enumerate(s.triggers):
        tid = ids[k]
        fires = dict(mode='repeat' if t.exec == '0' else 'once' if t.exec == '1' else 'times', n=int(t.exec) if (t.exec or '').isdigit() else 1, delay=0)
        T = dict(id=tid, guid=t.guid, name=t.name, fires=fires, exec=t.exec, attrs=[list(a) for a in t.attrs],
                 pins=dict(stop=False, until=False, started=False, finished=False, listening=False))
        M['triggers'].append(T)
        if t.get('active') == '1': wire(start, 'out', tid, 'listen')
        # ---- conditions -> Run when ----
        atoms = []
        for seq, c in enumerate(t.conds):
            vals = c.values()
            if c.disabled:
                tnode(kind='condition', owner=tid, cond=c.name, params=list(c.params), guid=c.guid, seq=seq, disabled=True); continue
            if c.name == 'c_triggerState' and len(vals) == 2 and vals[0] in by_guid and vals[1] in ('active', 'deactive'):
                atoms.append(('listening', by_guid[vals[0]], vals[1] == 'deactive', dict(guid=c.guid, seq=seq, raw=list(c.params)))); continue
            if c.name == 'c_triggerTimeOut' and len(c.params) == 1:
                atoms.append(('node', tnode(kind='pulse', owner=tid, seconds=c.params[0], guid=c.guid, seq=seq), False, None)); continue
            ii = invert_index(E, c.name); params = list(c.params); neg = False
            if ii is not None and ii < len(params) and vals[ii] == 'invert': params[ii] = 'normal'; neg = True
            atoms.append(('node', tnode(kind='condition', owner=tid, cond=c.name, params=params, guid=c.guid, seq=seq), neg, None))
        def src(a):
            """an atom -> (node, pin) that carries it, adding a NOT node where needed"""
            kind, x, neg, extra = a
            n, p = (x, 'listening') if kind == 'listening' else (x, 'out')
            if neg:
                g = tnode(kind='logic', op='NOT', inputs=1, owner=tid)
                wire(n, p, g, 'in1', **({'cond': extra} if extra else {})); return g, 'out', None
            return n, p, extra
        if len(atoms) == 1:
            n, p, ex = src(atoms[0]); wire(n, p, tid, 'run_when', **({'cond': ex} if ex else {}))
        elif atoms:
            g = tnode(kind='logic', op='OR' if t.get('any') == '1' else 'AND', inputs=len(atoms), owner=tid)
            for i, a in enumerate(atoms):
                n, p, ex = src(a); wire(n, p, g, 'in%d' % (i + 1), **({'cond': ex} if ex else {}))
            wire(g, 'out', tid, 'run_when')
        # ---- actions -> its graph ----
        G = import_graph(t, by_guid, R)
        G['orig'] = [[i.kind, [list(x) for x in i.attrs], i.name, list(i.params)] for i in t.items]   # the file's own text, reused when unchanged
        M['graphs'][tid] = G
        if G.get('raw'): R['raw_triggers'].append(t.name); continue
        for n in G['nodes']:
            if n['kind'] == 'switch': switches.append((tid, n, G))
    # ---- switches -> Listen / Stop wires from Started, Finished or a Signal ----
    for tid, n, G in switches:
        pin = classify(G, n['id'], latent, set(E) if E else None)
        if pin == 'signal': pin = 'sig:' + signal_before(G, n['id'], title, R)
        T = next(t for t in M['triggers'] if t['id'] == tid)
        if pin in ('started', 'finished'): T['pins'][pin] = True
        wire(tid, pin, n['target'], 'listen' if n['on'] else 'stop', via=n['id'])
        tgt = next(t for t in M['triggers'] if t['id'] == n['target'])
        if not n['on']: tgt['pins']['stop'] = True
    for w in TG['wires']:
        if w['from'][1] == 'listening': next(t for t in M['triggers'] if t['id'] == w['from'][0])['pins']['listening'] = True
    races(M)
    families(M, s)
    for G in M['graphs'].values():                    # recognised endings, for the UI (the node still writes its action)
        for n in G.get('nodes', []):
            if n.get('action') == 'a_endMission' and n.get('params'):
                n['as'] = {'victory': 'victory', 'failed': 'defeat'}.get(swt.value(n['params'][0]))
    R['undeclared'] = sorted(undeclared(s, E))
    R['dup_names'] = sorted(k for k, v in collections.Counter(t.name for t in s.triggers).items() if v > 1)
    layout(M)
    return M

def undeclared(s, E):
    """variables a script uses in expressions, compares, Set variable and #slots without declaring them (g_* excluded)"""
    have = {v['name'] for v in s.variables}; out = set()
    for t in s.triggers:
        for it in t.items:
            vals = it.values(); ps = (E.get(it.name) or {}).get('params') or []
            for i, v in enumerate(vals):
                ty = ps[i].get('type') if i < len(ps) else None
                cands = []
                if v.startswith('#'): cands = [v[1:]]
                elif ty == 'variable_name': cands = [v]
                elif ty == 'text' and ps[i].get('subtype') == 'expression' or it.name in ('a_gotoIf', 'a_calculate') and i == 0:
                    cands = [w for w in re.findall(r'"[^"]*"|[A-Za-z_]\w*', v) if w[0] != '"']
                out |= {c for c in cands if c not in have and not c.startswith('g_') and c not in ('true', 'false') and not c.startswith('ed_')}
    return out

def import_graph(t, by_guid, R):
    """a trigger's actions -> {nodes, exec}; nodes keep guid, params (raw) and seq (place in the file); labels are kept by name
    on the node they lead to (the export reuses them)"""
    acts = t.acts
    nodes, edges, labels, issues = swt.flow(acts)
    for kind, lb in issues: R['notes'].append('%s: %s %s' % (t.name, kind.replace('_', ' '), lb))
    ce = swt.collapse(nodes, edges)
    if any('LOOP' in e for e in ce):
        R['notes'].append('%s: a cycle of plain jumps: kept as written' % t.name)
        return dict(raw=True, items=[[i.kind, [list(a) for a in i.attrs], i.name, list(i.params)] for i in acts])
    lab_of = collections.defaultdict(list)
    for lb, j in labels.items():
        if j is not None: lab_of[j].append(lb)
    G = dict(nodes=[dict(id='s', kind='start')], exec=[])
    gid = {}
    def nid(i): return gid[i]
    for i, a in enumerate(nodes):
        if swt.is_wire(a): continue
        n = dict(id='a%d' % i, seq=i, guid=a.guid)
        if a.disabled: n['disabled'] = True
        if a.name in swt.BRANCH and not a.disabled:
            n.update(kind='branch', test=a.name, params=list(a.params[:-1]))
        elif a.name == 'a_switchTriggerState' and not a.disabled and len(a.params) == 2 and swt.value(a.params[1]) in by_guid \
                and swt.value(a.params[0]) in ('activate', 'deactivate'):
            n.update(kind='switch', on=swt.value(a.params[0]) == 'activate', target=by_guid[swt.value(a.params[1])], raw=list(a.params))
        else:
            n.update(kind='action', action=a.name, params=list(a.params))
            if a.name == 'a_switchTriggerState': R['left_out'].append('%s: switch to %s (no such trigger)' % (t.name, a.params[-1] if a.params else '?'))
        if lab_of.get(i): n['labels'] = lab_of[i]
        gid[i] = n['id']; G['nodes'].append(n)
    def miss_name(j, own):
        """the missing label a path ends at: 'MISSING' directly -> own label; else follow plain jumps to the one that misses"""
        seen = set()
        while j not in (None, 'MISSING') and j not in seen and swt.is_wire(nodes[j]):
            seen.add(j)
            if nodes[j].name == 'a_gotoLabel' and edges[j][0] == 'MISSING': return swt.value(nodes[j].params[0]) if nodes[j].params else ''
            j = edges[j][0]
        return own
    kinds = {n['id']: n['kind'] for n in G['nodes']}
    for i, a in enumerate(nodes):
        if i not in gid or kinds[gid[i]] == 'end': continue
        n_, j_ = ce[i]
        for pin, j in (('next', n_), ('true', j_)):
            if j is None: continue
            if j == 'MISSING':                   # a jump to a label that does not exist: the run ends there; kept with its label
                raw = edges[i][0] if pin == 'next' else edges[i][1]
                lb = miss_name(raw, swt.value(a.params[-1]) if a.params else '')
                eid = 'm%d_%s' % (i, pin); G['nodes'].append(dict(id=eid, kind='end', missing_label=lb)); G['exec'].append(dict({'from': [gid[i], pin], 'to': eid})); continue
            if j in gid: G['exec'].append(dict({'from': [gid[i], pin], 'to': gid[j]}))
    e = swt.entry(nodes, edges)
    if e not in (None, 'MISSING', 'LOOP') and e in gid: G['exec'].append(dict({'from': ['s', 'next'], 'to': gid[e]}))
    # an explicit end the file wrote (enabled a_endTrigger with a successor in file order) is remembered for byte-exact export
    ends = [a.guid for a in acts if a.name == 'a_endTrigger' and not a.disabled]
    if ends: G['end_guids'] = ends
    G['order_guids'] = [a.guid for a in acts]
    return G

def succ(G):
    out = collections.defaultdict(list)
    for e in G['exec']: out[e['from'][0]].append(e['to'])
    return out

def classify(G, sid, latent, known):
    """where a switch is drawn from (📄5.2i §3): 'started' if only instantaneous actions can come before it on every path,
    'finished' if only instantaneous actions can follow it, else 'signal'. When both hold (nothing latent around it), the
    nearer end wins. An action the catalogue does not know counts as latent."""
    S = succ(G); N = {n['id']: n for n in G['nodes']}
    def is_lat(n):
        if n.get('kind') != 'action' or n.get('disabled'): return False
        a = n.get('action'); return a in latent or (known is not None and a not in known)
    after_lat = set(); seen = set(); stack = [('s', False)]
    while stack:
        x, lat = stack.pop()
        if (x, lat) in seen or x not in N: continue
        seen.add((x, lat))
        if lat: after_lat.add(x)
        nl = lat or is_lat(N[x])
        stack += [(y, nl) for y in S.get(x, [])]
    reach = {x for x, _ in seen}
    before_ok = sid in reach and sid not in after_lat
    lat_after = False; st = list(S.get(sid, [])); vis = set()
    while st and not lat_after:
        x = st.pop()
        if x in vis or x not in N: continue
        vis.add(x); lat_after = is_lat(N[x]); st += S.get(x, [])
    if before_ok and lat_after: return 'started'
    if not lat_after and not before_ok: return 'finished'
    if before_ok and not lat_after:
        me = N[sid].get('seq', 0); real = [n for n in G['nodes'] if n.get('kind') in ('action', 'branch')]
        nb = sum(1 for n in real if n.get('seq', 0) < me); na = len(real) - nb
        return 'started' if nb <= na else 'finished'
    return 'signal'

def signal_before(G, sid, title, R):
    """put a Signal node right before the switch (consecutive switches share one): the exec wires into the switch now enter the
    signal. Named after the closest earlier real action ('after message')."""
    N = {n['id']: n for n in G['nodes']}
    preds = [e for e in G['exec'] if e['to'] == sid]
    if len(preds) == 1:
        p = N.get(preds[0]['from'][0])
        if p and p['kind'] == 'switch' and p.get('signal'): N[sid]['signal'] = p['signal']; return p['signal']
        if p and p['kind'] == 'signal' : return p['id']
    # name: the nearest earlier real action by file order
    me = N[sid].get('seq', 0)
    prev = max((n for n in G['nodes'] if n.get('kind') in ('action', 'branch') and n.get('seq', -1) < me), key=lambda n: n['seq'], default=None)
    nm = 'after ' + (title(prev.get('action') or prev.get('test')).lower() if prev else 'start')
    k = sum(1 for n in G['nodes'] if n['kind'] == 'signal') + 1
    sg = dict(id='g%d' % k, kind='signal', name=nm, seq=me - 0.5)
    G['nodes'].append(sg)
    for e in preds: e['to'] = sg['id']
    G['exec'].append({'from': [sg['id'], 'next'], 'to': sid})
    N[sid]['signal'] = sg['id']; R['signals'] += 1
    return sg['id']

def layout(M):
    """Trigger Graph positions: triggers in columns by switching depth (Start = column 0), conditions to their left"""
    TG = M['tgraph']; depth = {}
    feeds = collections.defaultdict(set)
    for w in TG['wires']:
        if w['to'][1] in ('listen', 'stop') and w['from'][0] != w['to'][0]: feeds[w['to'][0]].add(w['from'][0])
    start = next(n['id'] for n in TG['nodes'] if n['kind'] == 'start')
    def d(t, seen=()):
        if t in depth: return depth[t]
        if t == start: return 0
        if t in seen: return 1
        ps = feeds.get(t) or {start}
        depth[t] = 1 + max(d(p, seen + (t,)) for p in ps); return depth[t]
    col = collections.defaultdict(int)
    for T in M['triggers']:
        c = d(T['id']); T['x'] = 400 + 420 * (c - 1); T['y'] = 20 + 130 * col[c]; col[c] += 1
    pos = {T['id']: (T['x'], T['y']) for T in M['triggers']}
    k = collections.defaultdict(int)
    for n in TG['nodes']:
        if n['kind'] == 'start': n['x'], n['y'] = 0, 20; continue
        x, y = pos.get(n.get('owner'), (0, 0))
        n['x'] = x - 220 - (60 if n['kind'] == 'logic' else 0); n['y'] = y + 44 * k[n.get('owner')]; k[n.get('owner')] += 1

def families(M, s):
    """triggers that are the same after replacing the numbers in their names and parameters fold into a group
    (hostage_check_1..10 -> hostage_check_N x10, 📄5.2i §5); members stay ordinary triggers"""
    def shape(t):
        num = lambda x: re.sub(r'\d+', 'N', x)
        return (num(t.name), t.exec, tuple(t.attrs[:3]), tuple((i.kind, i.name, tuple(num(p) for p in i.params)) for i in t.items))
    by = collections.defaultdict(list); ids = {t['name']: t['id'] for t in M['triggers']}
    for k, t in enumerate(s.triggers):
        if re.search(r'\d', t.name): by[shape(t)].append(M['triggers'][k]['id'])
    for (nm, *_), members in by.items():
        if len(members) >= 3: M['tgraph']['groups'].append(dict(id='g%d' % (len(M['tgraph']['groups']) + 1), name=nm, members=members, collapsed=True))

def races(M):
    """triggers that each switch every other one off are a race: drawn as one First of node in front of their Run whens, the
    crossing Stop wires hidden behind it (marked race) and kept, with their switch nodes, so the export is unchanged
    (user, 12 Dec 20:47: First of reads better than crossed Stop wires)"""
    TG = M['tgraph']; stops = collections.defaultdict(set)
    for w in TG['wires']:
        if w.get('via') and w['to'][1] == 'stop' and w['from'][0] != w['to'][0]: stops[w['from'][0]].add(w['to'][0])
    rw = collections.defaultdict(list)
    for w in TG['wires']:
        if w['to'][1] == 'run_when': rw[w['to'][0]].append(w)
    groups = []; used = set()
    for a in sorted(stops):
        if a in used or len(rw[a]) != 1: continue
        g = [a]
        for b in sorted(stops[a]):
            if b not in used and len(rw[b]) == 1 and all(b in stops[x] and x in stops[b] for x in g): g.append(b)
        if len(g) >= 2: groups.append(g); used.update(g)
    for g in groups:
        nid = 'n%d' % (len(TG['nodes']) + 1)
        while any(n['id'] == nid for n in TG['nodes']): nid += 'r'
        TG['nodes'].append(dict(id=nid, kind='logic', op='FIRST', inputs=len(g), race=True, owner=g[0]))
        for i, m in enumerate(g, 1):
            w = rw[m][0]; w['to'] = [nid, 'in%d' % i]
            TG['wires'].append({'from': [nid, 'out%d' % i], 'to': [m, 'run_when']})
        members = set(g)
        for w in TG['wires']:
            if w.get('via') and w['to'][1] == 'stop' and w['from'][0] in members and w['to'][0] in members: w['race'] = nid
