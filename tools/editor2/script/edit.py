"""edit.py - changes to a script model as a list of operations, for AI assistants (MCP) and anything else that edits without
the page (📄5.2g phase 4). The same rules as the editor's UI (script_edit.js): new ids and guids, Listen and Stop take moments,
single-wire inputs replace their wire, a deleted trigger takes its switch actions elsewhere, a deleted switch wire takes its
switch node, nodes taken out of a chain close the gap.

  apply(M, ops, entries) -> {made: {ref: id}, touched: [trigger ids]}   (raises ValueError; M is changed in place)

`where` is "tg" (the Trigger Graph) or a trigger id (its own graph). An op may carry "ref": later ops can name what it made as
"$ref". Pins are written "node.pin": Trigger Graph: <trigger>.listen|run_when|stop|until (in), <trigger>.started|finished|
listening|sig:<signal node> (out), <node>.out, <logic>.in1..inN, <first of>.out1..outN, Start.out; a trigger's graph: exec
"<node>.next|true|body" -> "<node>", data "<node>.out" -> "<node>.condition|in1..". Unwired pins are fine."""
import copy, re, json
from script import model

TG_KINDS = ('condition', 'compare', 'logic', 'var', 'pulse', 'start', 'comment')
TR_KINDS = ('action', 'set', 'wait', 'waituntil', 'branch', 'loop', 'signal', 'end', 'victory', 'defeat', 'sidewins', 'objective', 'random', 'cases', 'choice',
            'condition', 'compare', 'logic', 'var', 'comment')
ICONS = ('attention', 'attack', 'protect', 'question', 'explode', 'extraction', 'exit', 'ammo')
def n_outs(n):
    """how many numbered outputs (c1..cN) a Random, Switch or Choice node has"""
    return {'random': int(n.get('n', 2) or 0), 'cases': len(n.get('cases') or []), 'choice': len(n.get('answers') or [])}.get(n['kind'], 0)
OPS = ('add_trigger', 'set_trigger', 'delete_trigger', 'add_node', 'set_node', 'delete_node', 'wire', 'unwire', 'add_variable', 'set_variable', 'delete_variable')
enc = lambda v: str(v).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')

def _new_id(prefix, taken):
    k = 1
    while prefix + str(k) in taken: k += 1
    return prefix + str(k)
def _tg_ids(M): return {n['id'] for n in M['tgraph']['nodes']} | {t['id'] for t in M['triggers']} | {c['id'] for c in M['tgraph'].get('comments', [])}
def _guid(M):
    mx = 0
    def see(v):
        nonlocal mx
        try: mx = max(mx, int(v))
        except (TypeError, ValueError): pass
    for t in M['triggers']: see(t.get('guid'))
    for n in M['tgraph']['nodes']: see(n.get('guid'))
    for w in M['tgraph']['wires']: see((w.get('cond') or {}).get('guid'))
    for G in M['graphs'].values():
        for n in G.get('nodes', []): see(n.get('guid'))
        for g in G.get('end_guids', []) + G.get('order_guids', []): see(g)
    return str(mx + 1)
def _defaults(e): return [p['choices'][0] if p.get('type') == 'select' and p.get('choices') else 'prm=?' for p in (e or {}).get('params') or []]
def _fires(v):
    if v in (None, 'once', 1, '1'): return dict(mode='once', n=1, delay=0)
    if v == 'repeat': return dict(mode='repeat', n=0, delay=0)
    n = int(v); return dict(mode='times', n=n, delay=0) if n > 1 else dict(mode='once', n=1, delay=0)

class Ed:
    def __init__(self, M, entries):
        self.M, self.E, self.made, self.touched, self.shown = M, entries or {}, {}, set(), []
    def r(self, v):                                                    # "$ref" -> id, also inside "node.pin"
        if isinstance(v, str) and '$' in v:
            def sub(m):
                if m.group(1) not in self.made: raise ValueError('unknown reference $%s (refs so far: %s)' % (m.group(1), ', '.join(self.made) or 'none'))
                return str(self.made[m.group(1)])
            return re.sub(r'\$(\w+)', sub, v)
        return v
    def trig(self, tid):
        tid = self.r(tid); t = next((t for t in self.M['triggers'] if t['id'] == tid or t['name'] == tid), None)
        if not t: raise ValueError('no trigger %s' % tid)
        return t
    def graph(self, where):
        t = self.trig(where); self.touched.add(t['id'])
        return t['id'], self.M['graphs'].setdefault(t['id'], dict(nodes=[dict(id='s', kind='start')], exec=[], data=[]))
    def pin(self, s):
        s = self.r(s); a, _, p = s.partition('.')
        if a.lower() == 'start':
            st = next((n for n in self.M['tgraph']['nodes'] if n['kind'] == 'start'), None)
            if not st: st = dict(id=_new_id('n', _tg_ids(self.M)), kind='start', x=40, y=60); self.M['tgraph']['nodes'].append(st)
            return st['id'], p or 'out'
        t = next((t for t in self.M['triggers'] if t['name'] == a and t['id'] != a), None)
        return (t['id'] if t else a), p

    # ---------- triggers ----------
    def add_trigger(self, o):
        M = self.M; tid = _new_id('t', _tg_ids(M)); name = o.get('name') or 'trigger'
        if name.startswith('ed_'): raise ValueError('names starting ed_ are kept for the editor')
        base, k = name, 2
        while any(t['name'] == name for t in M['triggers']): name = '%s_%d' % (base, k); k += 1
        t = dict(id=tid, guid=_guid(M), name=name, fires=_fires(o.get('fires')), pins=dict(stop=False, until=False, started=False, finished=False, listening=False))
        if o.get('delay'): t['fires']['delay'] = float(o['delay'])
        if o.get('x') is not None: t['x'], t['y'] = o['x'], o.get('y', 0)
        M['triggers'].append(t); M['graphs'][tid] = dict(nodes=[dict(id='s', kind='start')], exec=[], data=[])
        if o.get('listen_at_start'): self.wire(dict(where='tg', **{'from': 'Start.out', 'to': tid + '.listen'}))
        self.touched.add(tid); return tid
    def set_trigger(self, o):
        t = self.trig(o['id']); self.touched.add(t['id'])
        if 'name' in o:
            if o['name'].startswith('ed_'): raise ValueError('names starting ed_ are kept for the editor')
            t['name'] = o['name']
        if 'fires' in o: d = t.get('fires', {}).get('delay', 0); t['fires'] = _fires(o['fires']); t['fires']['delay'] = d
        if 'delay' in o: t['fires']['delay'] = float(o['delay'])
        if 'pins' in o: t['pins'] = dict(t.get('pins') or {}, **{k: bool(v) for k, v in o['pins'].items() if k in ('stop', 'until', 'started', 'finished', 'listening')})
        if 'listen_at_start' in o:
            starts = {n['id'] for n in self.M['tgraph']['nodes'] if n['kind'] == 'start'}
            self.M['tgraph']['wires'] = [w for w in self.M['tgraph']['wires'] if not (w['to'] == [t['id'], 'listen'] and w['from'][0] in starts)]
            if o['listen_at_start']: self.wire(dict(where='tg', **{'from': 'Start.out', 'to': t['id'] + '.listen'}))
        return t['id']
    def delete_trigger(self, o):
        M = self.M; t = self.trig(o['id']); tid = t['id']
        for w in [w for w in M['tgraph']['wires'] if w['to'][0] == tid and w.get('via')]: self._splice(M['graphs'].get(w['from'][0]), w['via'])
        M['tgraph']['wires'] = [w for w in M['tgraph']['wires'] if w['from'][0] != tid and w['to'][0] != tid]
        for G in M['graphs'].values():
            for n in [n for n in G.get('nodes', []) if n['kind'] == 'switch' and n.get('target') == tid]: self._splice(G, n['id'])
        owned = [n for n in M['tgraph']['nodes'] if n.get('owner') == tid and not any(w['from'][0] == n['id'] for w in M['tgraph']['wires'])]
        for n in owned:
            M['tgraph']['nodes'].remove(n); M['tgraph']['wires'] = [w for w in M['tgraph']['wires'] if n['id'] not in (w['from'][0], w['to'][0])]
        for g in M['tgraph'].get('groups', []): g['members'] = [m for m in g['members'] if m != tid]
        M['tgraph']['groups'] = [g for g in M['tgraph'].get('groups', []) if g['members']]
        M['triggers'].remove(t); M['graphs'].pop(tid, None); self.touched.discard(tid); return tid

    # ---------- nodes ----------
    def add_node(self, o):
        where, k = self.r(o.get('where', 'tg')), {'switch': 'cases'}.get(o['kind'], o['kind']); f = {q: v for q, v in o.items() if q not in ('op', 'where', 'kind', 'ref', 'after', 'feeds')}
        if where == 'tg':
            if k not in TG_KINDS: raise ValueError('on the Trigger Graph a node is one of %s (triggers: add_trigger)' % ', '.join(TG_KINDS))
            nid = _new_id('c' if k == 'comment' else 'n', _tg_ids(self.M))
            if k == 'comment': self.M['tgraph'].setdefault('comments', []).append(dict(id=nid, title=f.get('title', 'Comment'), x=f.get('x', 0), y=f.get('y', 0), w=f.get('w', 320), h=f.get('h', 180))); return nid
            n = self._node(nid, k, f); self.M['tgraph']['nodes'].append(n)
            if o.get('feeds'): self.wire(dict(where='tg', **{'from': nid + '.out', 'to': self.r(o['feeds'])}))
            return nid
        tid, G = self.graph(where)
        if k not in TR_KINDS: raise ValueError("in a trigger's graph a node is one of %s" % ', '.join(TR_KINDS))
        nid = _new_id({'action': 'a', 'condition': 'd', 'compare': 'd', 'logic': 'd', 'var': 'd', 'comment': 'c', 'cases': 'sw', 'choice': 'ch', 'random': 'rn', 'objective': 'ob'}.get(k, k[0]), {n['id'] for n in G['nodes']} | {c['id'] for c in G.get('comments', [])})
        if k == 'comment': G.setdefault('comments', []).append(dict(id=nid, title=f.get('title', 'Comment'), x=f.get('x', 0), y=f.get('y', 0), w=320, h=180)); return nid
        n = self._node(nid, k, f); G['nodes'].append(n)
        if o.get('after'):                                             # into the chain: after that node's next (or the pin named)
            a, _, p = self.r(o['after']).partition('.'); p = p or 'next'
            if not any(x['id'] == a for x in G['nodes']): raise ValueError('no node %s in %s' % (a, tid))
            an = next(x for x in G['nodes'] if x['id'] == a)
            if p == 'next' and an['kind'] in ('random', 'choice'): raise ValueError('%s: put a node after one of its outputs, %s.c1..c%d' % (a, a, n_outs(an)))
            if p[0] == 'c' and not (p[1:].isdigit() and 1 <= int(p[1:]) <= n_outs(an)): raise ValueError('%s has no output %s' % (a, p))
            old = next((e for e in G['exec'] if e['from'] == [a, p]), None)
            if old: G['exec'].remove(old)
            G['exec'].append({'from': [a, p], 'to': nid})
            if old and k not in ('end', 'victory', 'defeat', 'sidewins'): G['exec'].append({'from': [nid, 'c1' if k in ('random', 'choice') else 'next'], 'to': old['to']})
        if o.get('feeds'): self.wire(dict(where=tid, **{'from': nid + '.out', 'to': self.r(o['feeds'])}))
        return nid
    def _node(self, nid, k, f):
        n = dict(id=nid, kind=k)
        if k == 'action':
            nm = f.get('action') or ''; e = self.E.get(nm)
            if not e or e.get('sort') != 'action': raise ValueError('no action %s in the catalogue (find with script_find)' % nm)
            n['action'] = nm; n['params'] = self._params(e, f.get('params'))
            if f.get('player'): n['player'] = self._player(nm, f['player'])
        elif k == 'condition':
            nm = f.get('cond') or ''; e = self.E.get(nm)
            if not e or e.get('sort') != 'condition': raise ValueError('no condition %s in the catalogue' % nm)
            n['cond'] = nm; n['params'] = self._params(e, f.get('params'))
        elif k == 'compare':                                           # 'op' names the operation itself: the comparison is cmp
            c = str(f.get('cmp', '=='))
            if c not in ('==', '!=', '>', '<', '>=', '<='): raise ValueError('cmp is one of == != > < >= <=')
            n.update(var=f.get('var', ''), op=c, value=enc(f.get('value', '1')))
        elif k == 'logic':                                             # likewise: the gate is logic_op
            op = str(f.get('logic_op', 'AND')).upper().replace('FIRST_OF', 'FIRST')
            if op not in model.OPS: raise ValueError('logic op is one of %s' % ', '.join(model.OPS))
            n.update(op=op, inputs=1 if op in ('NOT', 'LATCH') else int(f.get('inputs', 2)))
        elif k == 'var': n['var'] = f.get('var', '')
        elif k == 'pulse': n['seconds'] = str(f.get('seconds', 30))
        elif k == 'set':
            n['var'] = f.get('var', '')
            if f.get('expr') is not None: n['expr'] = enc(f['expr'])
            else: n.update(mode=f.get('mode', 'set'), value=enc(f.get('value', '1')))
        elif k == 'wait': n['seconds'] = enc(f.get('seconds', 5))
        elif k == 'branch':
            if f.get('expr'): n.update(test='a_gotoIf', params=[enc(f['expr'])])
        elif k == 'loop': n.update(mode='while', ) if f.get('mode') == 'while' else n.update(mode='times', n=int(f.get('n', 3)))
        elif k == 'signal': n['name'] = f.get('name', 'signal')
        elif k == 'sidewins': n['side'] = int(f.get('side', 1))
        elif k == 'objective': n.update(self._objective(f, dict(mode='show', key='', icon='attention', target='zone', name='', priority='Priority', marker=True)))
        elif k == 'random': n.update(n=self._count(f.get('n', 2), 'Random: n is 1 to 20'))
        elif k == 'cases': n.update(var=f.get('var', ''), cases=[enc(c) for c in f.get('cases') or []])
        elif k == 'choice': n.update(dialog=f.get('dialog', ''), answers=[str(a) for a in f.get('answers') or []])
        elif k in ('victory', 'defeat'):
            if 'final' in f: n['final'] = bool(f['final'])
            if 'stats' in f: n['stats'] = bool(f['stats'])
        if f.get('x') is not None: n['x'], n['y'] = f['x'], f.get('y', 0)
        return n
    @staticmethod
    def _count(v, msg):
        v = int(v)
        if not 1 <= v <= 20: raise ValueError(msg)
        return v
    @staticmethod
    def _icon(kind, rank='secondary'):
        return 'ui/pictures/trigger_pic/objective_%s_%s' % (rank, kind)
    def _player(self, action, pl):
        from script.lower import PLAYER
        if action not in PLAYER: raise ValueError('%s has no multiplayer form; For player is for %s' % (action, ', '.join(PLAYER)))
        pl = str(pl)
        if pl not in ('player', 'player2', 'player3', 'player4'): raise ValueError('player is player, player2, player3 or player4 (the seat\'s team)')
        return pl
    def _objective(self, f, n):
        for q in ('mode', 'key', 'target', 'name', 'priority', 'marker', 'icon', 'player'):
            if q in f: n[q] = f[q]
        if n.get('mode') not in ('show', 'hide'): raise ValueError('Objective mode is show or hide')
        if n.get('priority') not in ('Priority', 'Additional', 'None'): raise ValueError('Objective priority is Priority, Additional or None')
        if n.get('target') not in ('zone', 'building', 'unit', 'group', 'group_member', 'unit_set'): raise ValueError('Objective target is zone, building, unit, group, group_member or unit_set')
        ic = str(n.get('icon') or '')
        if ic in ICONS: n['icon'] = self._icon(ic, 'primary' if n['priority'] == 'Priority' else 'secondary')
        if n.get('player'): n['player'] = self._player('a_setIcon', n['player'])
        else: n.pop('player', None)
        n['marker'] = n.get('marker') not in (False, 'false', 0)
        return n
    def _params(self, e, given):
        ps = _defaults(e)
        if isinstance(given, dict): given = {int(i): v for i, v in given.items()}
        elif isinstance(given, list): given = dict(enumerate(given))
        else: given = {}
        for i, v in given.items():
            if i >= len(ps): raise ValueError('%s takes %d parameters' % (e.get('title'), len(ps)))
            ps[i] = 'prm=?' if v in (None, '', '?') else enc(v)
        return ps
    def find_node(self, where, nid):
        nid = self.r(nid)
        if where == 'tg':
            n = next((n for n in self.M['tgraph']['nodes'] if n['id'] == nid), None) or next((c for c in self.M['tgraph'].get('comments', []) if c['id'] == nid), None)
            if not n: raise ValueError('no node %s on the Trigger Graph' % nid)
            return None, n
        tid, G = self.graph(where); n = next((n for n in G['nodes'] if n['id'] == nid), None) or next((c for c in G.get('comments', []) if c['id'] == nid), None)
        if not n: raise ValueError('no node %s in %s' % (nid, tid))
        return G, n
    def set_node(self, o):
        where = o.get('where', 'tg'); G, n = self.find_node(where, o['id'])
        if where == 'tg' and n.get('owner'): self.touched.add(n['owner'])
        for q, v in o.items():
            if q in ('op', 'where', 'id', 'kind', 'ref'): continue
            if q == 'params':
                e = self.E.get(n.get('action') or n.get('cond') or n.get('test'))
                if isinstance(v, dict):
                    for i, x in v.items():
                        i = int(i)
                        if i >= len(n.get('params', [])): raise ValueError('parameter %d does not exist (%d)' % (i, len(n.get('params', []))))
                        n['params'][i] = 'prm=?' if x in (None, '', '?') else enc(x)
                else: n['params'] = self._params(e, v) if e else ['prm=?' if x in (None, '', '?') else enc(x) for x in v]
            elif q in ('value', 'expr', 'seconds'): n[q] = enc(v)
            elif q == 'expr_if' and n['kind'] == 'branch': n.update(test='a_gotoIf', params=[enc(v)])
            elif q == 'disabled': n['disabled'] = bool(v) or n.pop('disabled', None) and None
            elif q == 'inputs' and n.get('kind') == 'logic': n['inputs'] = int(v)
            elif q == 'op' : pass
            elif q == 'logic_op':
                v = str(v).upper().replace('FIRST_OF', 'FIRST')
                if n.get('kind') != 'logic' or v not in model.OPS: raise ValueError('logic_op is for a logic node: one of %s' % ', '.join(model.OPS))
                n['op'] = v
                if v in ('NOT', 'LATCH'): n['inputs'] = 1
            elif q == 'player':
                if n.get('kind') == 'action': n.pop('player', None) if not v else n.update(player=self._player(n['action'], v))
                elif n.get('kind') == 'objective': n.pop('player', None) if not v else n.update(player=self._player('a_setIcon', v))
                else: raise ValueError('player is for an action with a multiplayer form or an Objective')
            elif n.get('kind') == 'objective' and q in ('mode', 'key', 'target', 'name', 'priority', 'marker', 'icon'):
                n.update(self._objective({q: v}, dict(n)))
            elif n.get('kind') == 'random' and q == 'n': n['n'] = self._count(v, 'Random: n is 1 to 20')
            elif n.get('kind') == 'cases' and q == 'cases': n['cases'] = [enc(c) for c in v or []]
            elif n.get('kind') == 'choice' and q == 'answers': n['answers'] = [str(a) for a in v or []]
            elif q == 'cmp':
                if n.get('kind') != 'compare' or str(v) not in ('==', '!=', '>', '<', '>=', '<='): raise ValueError('cmp is for a compare node: one of == != > < >= <=')
                n['op'] = str(v)
            else: n[q] = v
        if n.get('disabled') is None: n.pop('disabled', None)
        return n['id']
    def delete_node(self, o):
        where = o.get('where', 'tg'); G, n = self.find_node(where, o['id'])
        if where == 'tg':
            TG = self.M['tgraph']
            if n in TG.get('comments', []): TG['comments'].remove(n); return n['id']
            TG['nodes'].remove(n); TG['wires'] = [w for w in TG['wires'] if n['id'] not in (w['from'][0], w['to'][0])]; return n['id']
        tid = self.trig(where)['id']
        if n in G.get('comments', []): G['comments'].remove(n); return n['id']
        if n['id'] == 's': raise ValueError("the start of a trigger's graph stays")
        if n['kind'] == 'switch': self.M['tgraph']['wires'] = [w for w in self.M['tgraph']['wires'] if not (w['from'][0] == tid and w.get('via') == n['id'])]
        if n['kind'] == 'signal': self.M['tgraph']['wires'] = [w for w in self.M['tgraph']['wires'] if not (w['from'][0] == tid and w['from'][1] == 'sig:' + n['id'])]
        self._splice(G, n['id']); return n['id']
    def _splice(self, G, nid):
        if not G: return
        nx = next((e for e in G['exec'] if e['from'] == [nid, 'next']), None)
        for e in G['exec']:
            if e['to'] == nid: e['to'] = nx['to'] if nx else None
        G['exec'] = [e for e in G['exec'] if e['to'] and e['from'][0] != nid]
        G['data'] = [e for e in G.get('data', []) if e['from'][0] != nid and e['to'][0] != nid]
        G['nodes'] = [n for n in G['nodes'] if n['id'] != nid]

    # ---------- wires ----------
    def wire(self, o):
        where = o.get('where', 'tg')
        if where == 'tg':
            M = self.M; T = {t['id']: t for t in M['triggers']}; N = {n['id']: n for n in M['tgraph']['nodes']}
            a, ap = self.pin(o['from']); b, bp = self.pin(o['to'])
            if a not in T and a not in N: raise ValueError('no node %s' % a)
            if b not in T and b not in N: raise ValueError('no node %s' % b)
            kind = model.pin_kind(M, a, ap, T, N)
            if kind is None: raise ValueError('%s.%s is not an output' % (a, ap))
            if b in T:
                if bp in ('listen', 'stop') and kind != 'moment': raise ValueError('Listen and Stop take moments (Start.out, <trigger>.started|finished|sig:<id>), not true/false')
                if bp in ('run_when', 'until') and kind != 'bool': raise ValueError('Run when and Until take true/false (conditions, logic, <trigger>.listening)')
                if bp not in ('listen', 'stop', 'run_when', 'until'): raise ValueError('a trigger takes listen, run_when, stop, until')
                if bp == 'stop' and N.get(a, {}).get('kind') == 'start': raise ValueError('Start can only switch triggers on')
                if bp in ('stop', 'until'): T[b].setdefault('pins', {})[bp] = True
                self.touched.add(b)
            else:
                if kind != 'bool' or not re.fullmatch(r'in\d+', bp): raise ValueError('logic inputs (in1..inN) take true/false')
            if a in T:
                if ap in ('started', 'finished', 'listening'): T[a].setdefault('pins', {})[ap] = True
                if ap.startswith('sig:') and not any(n['id'] == ap[4:] and n['kind'] == 'signal' for n in M['graphs'].get(a, {}).get('nodes', [])): raise ValueError('%s has no signal node %s' % (a, ap[4:]))
                self.touched.add(a)
            if bp not in ('listen', 'stop'): M['tgraph']['wires'] = [w for w in M['tgraph']['wires'] if not (w['to'] == [b, bp]) or w.get('race')]
            if not any(w['from'] == [a, ap] and w['to'] == [b, bp] for w in M['tgraph']['wires']): M['tgraph']['wires'].append({'from': [a, ap], 'to': [b, bp]})
            return '%s.%s>%s.%s' % (a, ap, b, bp)
        tid, G = self.graph(where); ids = {n['id']: n for n in G['nodes']}
        a, _, ap = self.r(o['from']).partition('.'); to = self.r(o['to']); b, _, bp = to.partition('.')
        if a not in ids or b not in ids: raise ValueError('no node %s in %s' % (a if a not in ids else b, tid))
        if (ap in ('next', 'true', 'body', '') or re.fullmatch(r'c\d+', ap)) and bp in ('', 'in'):
            ap = ap or 'next'
            if ids[a]['kind'] in ('end', 'victory', 'defeat', 'sidewins'): raise ValueError('%s ends the run: nothing follows it' % a)
            if ap == 'true' and ids[a]['kind'] != 'branch' or ap == 'body' and ids[a]['kind'] != 'loop': raise ValueError('%s has no %s output' % (a, ap))
            if ap[0] == 'c' and not 1 <= int(ap[1:]) <= n_outs(ids[a]): raise ValueError('%s has no output %s (it has c1..c%d)' % (a, ap, n_outs(ids[a])))
            if ap == 'next' and ids[a]['kind'] in ('random', 'choice'): raise ValueError('%s: its outputs are c1..c%d' % (a, n_outs(ids[a])))
            G['exec'] = [e for e in G['exec'] if e['from'] != [a, ap]]; G['exec'].append({'from': [a, ap], 'to': b}); return '%s.%s>%s' % (a, ap, b)
        if ap in ('out', '') and (bp == 'condition' or re.fullmatch(r'in\d+', bp)):
            if ids[a]['kind'] not in ('condition', 'compare', 'logic', 'var'): raise ValueError('%s is not a condition' % a)
            G['data'] = [e for e in G.get('data', []) if e['to'] != [b, bp]]; G.setdefault('data', []).append({'from': [a, 'out'], 'to': [b, bp]}); return '%s.out>%s.%s' % (a, b, bp)
        raise ValueError('a wire in a trigger\'s graph is exec "<node>.next|true|body" -> "<node>", or data "<node>.out" -> "<node>.condition|in<k>"')
    def unwire(self, o):
        where = o.get('where', 'tg')
        if where == 'tg':
            a, ap = self.pin(o['from']); b, bp = self.pin(o['to']); TG = self.M['tgraph']
            ws = [w for w in TG['wires'] if w['from'] == [a, ap] and w['to'] == [b, bp]]
            if not ws: raise ValueError('no wire %s.%s -> %s.%s' % (a, ap, b, bp))
            for w in ws:
                if w.get('via'): self._splice(self.M['graphs'].get(a), w['via'])
                TG['wires'].remove(w)
            self.touched.update(x for x in (a, b) if any(t['id'] == x for t in self.M['triggers'])); return len(ws)
        tid, G = self.graph(where); a, _, ap = self.r(o['from']).partition('.'); b = self.r(o['to']).partition('.')
        n0 = len(G['exec']) + len(G.get('data', []))
        G['exec'] = [e for e in G['exec'] if not (e['from'] == [a, ap or 'next'] and e['to'] == b[0])]
        G['data'] = [e for e in G.get('data', []) if not (e['from'][0] == a and e['to'] == [b[0], b[2]])]
        if len(G['exec']) + len(G['data']) == n0: raise ValueError('no such wire in %s' % tid)
        return tid

    # ---------- variables ----------
    def add_variable(self, o):
        V = self.M.setdefault('variables', []); nm = o['name']
        if any(v['name'] == nm for v in V): raise ValueError('variable %s exists' % nm)
        if nm.startswith('ed_'): raise ValueError('names starting ed_ are kept for the editor')
        ty = o.get('type', 'int')
        if ty not in ('int', 'float', 'bool', 'string'): raise ValueError('type is int, float, bool or string')
        V.append(dict(name=nm, type=ty, default=enc(o.get('default', '0' if ty in ('int', 'float') else 'false' if ty == 'bool' else '')), scope=o.get('scope', 'mission'))); return nm
    def set_variable(self, o):
        v = next((v for v in self.M.get('variables', []) if v['name'] == o['name']), None)
        if not v: raise ValueError('no variable %s' % o['name'])
        for q in ('type', 'scope'):
            if q in o: v[q] = o[q]
        if 'default' in o: v['default'] = enc(o['default'])
        if 'rename' in o: v['name'] = o['rename']
        return v['name']
    def delete_variable(self, o):
        n0 = len(self.M.get('variables', [])); self.M['variables'] = [v for v in self.M.get('variables', []) if v['name'] != o['name']]
        if len(self.M['variables']) == n0: raise ValueError('no variable %s' % o['name'])
        return o['name']

def place(M, touched):
    """positions for new Trigger Graph items: a trigger below the others, a condition or logic to the left of what it feeds"""
    T = {t['id']: t for t in M['triggers']}; N = {n['id']: n for n in M['tgraph']['nodes']}
    ys = [t.get('y', 0) for t in M['triggers'] if t.get('x') is not None]; xs = [t['x'] for t in M['triggers'] if t.get('x') is not None]
    y = (max(ys) + 120) if ys else 60
    for t in M['triggers']:
        if t.get('x') is None: t['x'] = min(xs) if xs else 400; t['y'] = y; y += 110
    feeds = {w['from'][0]: w['to'][0] for w in M['tgraph']['wires']}
    for _ in range(6):
        for n in M['tgraph']['nodes']:
            if n.get('x') is not None: continue
            tgt = feeds.get(n['id']); d = T.get(tgt) or N.get(tgt)
            if d is not None and d.get('x') is not None:
                k = sum(1 for q in M['tgraph']['nodes'] if feeds.get(q['id']) == tgt and q.get('x') is not None)
                n['x'] = d['x'] - 270; n['y'] = d.get('y', 0) + 70 * k
    for n in M['tgraph']['nodes']:
        if n.get('x') is None: n['x'], n['y'] = 40, y; y += 60

def apply(M, ops, entries=None):
    E = Ed(M, entries); results = []
    for i, o in enumerate(ops):
        k = o.get('op')
        if k not in OPS: raise ValueError('op %d: unknown op %r; ops are %s' % (i, k, ', '.join(OPS)))
        try: got = getattr(E, k)(o)
        except (KeyError, TypeError) as e: raise ValueError('op %d (%s): missing or wrong field %s' % (i, k, e))
        except ValueError as e: raise ValueError('op %d (%s): %s' % (i, k, e))
        if o.get('ref'): E.made[o['ref']] = got
        results.append(got)
        t_ = got if k == 'add_trigger' else E.r(o.get('where')) if k in ('add_node', 'set_node', 'delete_node') and o.get('where') not in (None, 'tg') else got if k == 'set_trigger' else None
        if t_ and t_ not in E.shown and any(t['id'] == t_ for t in M['triggers']): E.shown.append(t_)
    place(M, E.touched)
    P = model.validate(M, entries)
    if P: raise ValueError('the result is not a valid script: ' + '; '.join(P[:5]))
    return dict(results=results, made=E.made, touched=sorted(E.touched), shown=E.shown)
