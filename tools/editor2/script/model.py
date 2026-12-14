"""model.py - the script editor's model: the project file <game>_script_<config>.json, load, save and validation (📄5.2j §4-5).

A model is plain JSON (dicts and lists) so the UI and the API share it:
  {version, name, variables: [{name, type, default, scope, attrs?}], triggers: [{id, guid, name, fires: {mode, n, delay}, exec?, attrs?,
   pins: {stop, until, started, finished, listening}, x, y}], tgraph: {nodes, wires, comments, groups}, graphs: {trigger id: {nodes,
   exec, data?, orig?}}, head?, tail?, report}
Trigger Graph nodes: start | condition (cond, params, guid, seq, owner, disabled?) | compare | logic (op, inputs) | pulse (seconds) | var.
Wires: {from: [node, pin], to: [node, pin], via?: switch node in the source's graph, cond?: {guid, seq} for a read trigger state}.
Pins: trigger nodes listen, run_when, stop, until (in) and started, finished, listening, sig:<signal node> (out); logic in1..inN,
out; condition, pulse and start out. Graph nodes: start | action | branch | switch | signal | end | set | wait | waituntil | loop |
victory | defeat | sidewins | objective | random | cases (the Switch node) | choice | var | condition | compare | logic; exec wires
{from: [node, next|true|body|exit|c1..cN], to: node} (c1..cN: the outputs of random, cases and choice; 📄5.2g §12). An action may
carry player (For player: written as its multiplayer twin, lower.PLAYER).
"""
import json, os, re

MOMENTS = ('started', 'finished')                 # trigger outputs that are moments (and sig:*), plus the Start node's out
OPS = ('AND', 'OR', 'NOT', 'NAND', 'NOR', 'XOR', 'XNOR', 'FIRST', 'LATCH')

def new(name=''):
    """an empty script with one trigger, start, listening from the battle's start (📄5.2g §6 Blank)"""
    return dict(version=1, name=name, variables=[], head=None, tail=None, report={},
                triggers=[dict(id='t1', guid='1', name='start', fires=dict(mode='once', n=1, delay=0),
                               pins=dict(stop=False, until=False, started=False, finished=False, listening=False), x=400, y=20)],
                tgraph=dict(nodes=[dict(id='n1', kind='start', x=0, y=20)], wires=[{'from': ['n1', 'out'], 'to': ['t1', 'listen']}], comments=[], groups=[]),
                graphs={'t1': dict(nodes=[dict(id='s', kind='start')], exec=[])})

def load(path):
    with open(path, encoding='utf-8') as f: return json.load(f)

def save(path, M):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(M, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)

def pin_kind(M, node, pin, T, N):
    """'moment', 'bool' or None for an output pin"""
    if node in T:
        if pin in MOMENTS or pin.startswith('sig:'): return 'moment'
        if pin == 'listening': return 'bool'
        return None
    n = N.get(node)
    if not n: return None
    if n['kind'] == 'start': return 'moment'
    if n['kind'] in ('condition', 'compare', 'logic', 'pulse', 'var'): return 'bool'
    return None

def validate(M, entries=None):
    """-> list of problems (strings). An empty list: the file can be opened and exported."""
    P = []
    T = {t['id']: t for t in M.get('triggers', [])}; N = {n['id']: n for n in M.get('tgraph', {}).get('nodes', [])}
    if len(T) != len(M.get('triggers', [])): P.append('two triggers share an id')
    if len(N) != len(M.get('tgraph', {}).get('nodes', [])): P.append('two Trigger Graph nodes share an id')
    if set(T) & set(N): P.append('a trigger and a node share an id')
    guids = [t.get('guid') for t in T.values()]
    if len(set(guids)) != len(guids): P.append('two triggers share a guid')
    for t in T.values():
        if t['name'].startswith('ed_'): P.append('%s: names starting ed_ are kept for the editor\'s helpers (📄5.2h §2)' % t['name'])
    for v in M.get('variables', []):
        if v['name'].startswith('ed_'): P.append('variable %s: names starting ed_ are kept for the editor' % v['name'])
        if v.get('type') not in ('int', 'string', 'bool', 'float'): P.append('variable %s: unknown type %s' % (v['name'], v.get('type')))
    pulse_use = {}
    for w in M.get('tgraph', {}).get('wires', []):
        (a, ap), (b, bp) = w['from'], w['to']
        if a not in T and a not in N: P.append('a wire from a missing node %s' % a); continue
        if b not in T and b not in N: P.append('a wire to a missing node %s' % b); continue
        k = pin_kind(M, a, ap, T, N)
        if b in T:
            if bp in ('listen', 'stop'):
                if k != 'moment': P.append('%s.%s: Listen and Stop take moments (Start, Started, Finished, a Signal), not true/false' % (T[b]['name'], bp))
                if bp == 'stop' and N.get(a, {}).get('kind') == 'start': P.append('%s: Start cannot feed Stop' % T[b]['name'])
            elif bp in ('run_when', 'until'):
                if k != 'bool': P.append('%s.%s: takes true/false (conditions and logic), not a moment' % (T[b]['name'], bp))
            else: P.append('%s: no input pin %s' % (T[b]['name'], bp))
        else:
            if k != 'bool': P.append('node %s: its inputs take true/false' % b)
        if N.get(a, {}).get('kind') == 'pulse':
            tgt = b if b in T else N.get(b, {}).get('owner')
            if pulse_use.setdefault(a, tgt) != tgt: P.append('a Pulse feeds one trigger only (its clock is that trigger\'s, 📄5.2g §12.2)')
        if w.get('via'):
            G = M.get('graphs', {}).get(a, {})
            if not any(n['id'] == w['via'] and n['kind'] == 'switch' for n in G.get('nodes', [])): P.append('%s: the wire\'s switch node %s is missing' % (T.get(a, {}).get('name', a), w['via']))
    for tid, G in M.get('graphs', {}).items():
        if tid not in T: P.append('a graph for a missing trigger %s' % tid); continue
        if G.get('raw'): continue
        ids = [n['id'] for n in G.get('nodes', [])]
        if len(set(ids)) != len(ids): P.append('%s: two graph nodes share an id' % T[tid]['name'])
        if ids.count('s') != 1: P.append('%s: the graph needs one start node' % T[tid]['name'])
        for e in G.get('exec', []):
            if e['from'][0] not in ids or e['to'] not in ids: P.append('%s: an exec wire to a missing node' % T[tid]['name'])
        if entries:
            for n in G.get('nodes', []):
                if n['kind'] == 'action':
                    e = entries.get(n['action'])
                    if e and e.get('params') is not None and len(e['params']) and len(n['params']) != len(e['params']):
                        P.append('%s: %s has %d parameters, the game expects %d' % (T[tid]['name'], n['action'], len(n['params']), len(e['params'])))
    return P
