"""compile.py - the editor's model into a .swt script (📄5.2h; the model 📄5.2j §4).

  s = compile_script(model, catalogue_entries) -> swt.Script      (swt.write(s) gives the file text)

Trigger node: name, guid, ExecNumber from its firing count, active="1" when the Start node feeds its Listen (📄5.2h §3).
Run when (§4): NOT pushed down to the atoms (an invertible condition's normal|invert parameter; compares and trigger state
flip; others refused by the check), then an OR of ANDs: one term -> its conditions with any="0"; terms of one atom each ->
any="1"; anything else -> gate triggers ed_gate_<t>_<i> that switch the body on. Atoms keep their guid and their place (seq).
A trigger's graph (§5) is laid out in its stored order (imported nodes keep the file's order), labels where a jump lands
(reusing the imported label names), a_gotoLabel where the next step is not the one that follows, a_endTrigger where a path
ends early. Switch nodes write a_switchTriggerState where they sit (§6); a Listen or Stop wire with no switch node behind it
(drawn in the editor) gets one at its source: Started at the top of the graph, Finished before every end, a Signal right after
the Signal node. Signal nodes write nothing.
"""
import itertools, collections
from script import swt
from script.importer import invert_index
from script.lower import Lower

DATA_KINDS = ('condition', 'compare', 'logic', 'var')                # graph nodes that only feed a Branch, Loop or Wait until
FLIP_CMP = {'equal': [['notequal']], 'notequal': [['equal']], 'greater': [['less'], ['equal']], 'less': [['greater'], ['equal']]}

class Compiler:
    def __init__(self, M, entries=None, verbatim=True):
        self.M, self.E, self.verbatim = M, entries or {}, verbatim
        self.T = {t['id']: t for t in M['triggers']}
        self.N = {n['id']: n for n in M['tgraph']['nodes']}
        self.into = collections.defaultdict(list)                     # (node, pin) -> [wire]
        for w in M['tgraph']['wires']: self.into[tuple(w['to'])].append(w)
        g = [int(x) for x in self._all_guids() if str(x).lstrip('-').isdigit()]
        self.next_guid = max(g + [0]) + 1
        self.extra = []                                                # helper triggers (gates, until, watchers, first of, latch, continuations)
        self.notes = []; self.gated = {}; self.new_vars = []; self.done = {}; self._races = {}

    def _all_guids(self):
        for t in self.M['triggers']: yield t.get('guid')
        for n in self.M['tgraph']['nodes']: yield n.get('guid')
        for w in self.M['tgraph']['wires']: yield (w.get('cond') or {}).get('guid')
        for G in self.M['graphs'].values():
            for n in G.get('nodes', []): yield n.get('guid')
            for it in G.get('items', []): yield dict(it[1]).get('guid')
            for x in G.get('end_guids', []): yield x
    def guid(self):
        self.next_guid += 1; return str(self.next_guid - 1)

    # ---------- Run when ----------
    def expr(self, node, pin, w=None):
        """the expression feeding (node, pin): ('atom', kind, data) | ('not', e) | ('and'/'or', [e])"""
        n = self.N.get(node)
        if pin == 'listening' and node in self.T:
            return ('atom', 'listening', dict(target=node, cond=(w or {}).get('cond') or {}))
        if not n: return ('and', [])
        k = n['kind']
        if k in ('condition', 'compare'): return ('atom', 'cond', n)
        if k == 'pulse': return ('atom', 'pulse', n)
        if k == 'logic':
            ins = []
            for i in range(1, n.get('inputs', 1) + 1):
                for w2 in self.into.get((node, 'in%d' % i), []): ins.append(self.expr(w2['from'][0], w2['from'][1], w2))
            op = n['op']
            if op == 'FIRST' and self.race(node):            # a race: each output is its own input; the triggers switch each other off
                k = int(pin[3:]) if pin.startswith('out') and pin[3:].isdigit() else 1
                ws = self.into.get((node, 'in%d' % k), [])
                return self.expr(ws[0]['from'][0], ws[0]['from'][1], ws[0]) if ws else ('and', [])
            if op in ('FIRST', 'LATCH'): return self.memory(n, pin)
            if op == 'AND': return ('and', ins)
            if op == 'OR': return ('or', ins)
            if op == 'NOT': return ('not', ins[0] if ins else ('and', []))
            if op == 'NAND': return ('not', ('and', ins))
            if op == 'NOR': return ('not', ('or', ins))
            if op in ('XOR', 'XNOR') and len(ins) == 2:
                a, b = ins; x = ('or', [('and', [a, ('not', b)]), ('and', [('not', a), b])])
                return x if op == 'XOR' else ('not', x)
            raise ValueError('logic node %s (%s) is not supported in Run when yet' % (node, op))
        if k == 'start': return ('and', [])
        raise ValueError('%s cannot feed Run when' % k)

    # ---------- helpers ----------
    def declare(self, name, type_, default):
        if not any(v['name'] == name for v in self.M['variables'] + self.new_vars): self.new_vars.append(dict(name=name, type=type_, default=default))

    def helper(self, name, terms, actions, active='1', exec_='1'):
        """a helper trigger with Run when = terms (an OR of ANDs of atoms): one trigger, or one per term"""
        if len(terms) == 1 or all(len(t) == 1 for t in terms):
            atoms = terms[0] if len(terms) == 1 else [t[0] for t in terms]
            tr = swt.Trigger(name, [('any', '0' if len(terms) == 1 else '1'), ('active', active), ('cutsceneActive', '0'), ('guid', self.guid())], exec_,
                             [self.atom_item(a)[1] for a in atoms] + actions)
            self.extra.append(tr); return [tr]
        return [self.helper('%s_%d' % (name, i + 1), [t], [swt.Item('Action', a.name, a.params, guid=self.guid()) for a in actions], active, exec_)[0] for i, t in enumerate(terms)]

    def race(self, node):
        """a First of whose every output feeds exactly one trigger's Run when, and nothing else: written the stock way (📄5.2h §4, 5)"""
        if node in self._races: return self._races[node]
        n = self.N[node]; members = []
        for i in range(1, n.get('inputs', 1) + 1):
            outs = [w for w in self.M['tgraph']['wires'] if w['from'] == [node, 'out%d' % i]]
            if len(outs) != 1 or outs[0]['to'][0] not in self.T or outs[0]['to'][1] != 'run_when' or len(self.into.get(tuple(outs[0]['to']), [])) != 1:
                self._races[node] = None; return None
            members.append(outs[0]['to'][0])
        self._races[node] = members if len(set(members)) == len(members) else None
        return self._races[node]

    def race_wires(self):
        """for each race, a Stop from every member into every other one unless the model already has one (imported races keep
        theirs, with their switch nodes): the new ones go at Started"""
        out = []
        for n in self.M['tgraph']['nodes']:
            if n.get('kind') == 'logic' and n.get('op') == 'FIRST':
                mem = self.race(n['id'])
                for a in mem or []:
                    for b in mem:
                        if a != b and not any(w['from'][0] == a and w['to'] == [b, 'stop'] for w in self.M['tgraph']['wires']):
                            out.append({'from': [a, 'started'], 'to': [b, 'stop']})
        return out

    def memory(self, n, pin):
        """First of / Latch (📄5.2h §4, 5-6): helper triggers and a variable; the output is a compare on it"""
        key = n['id']; op = n['op']
        var = 'ed_%s_%s' % ('first' if op == 'FIRST' else 'latch', key)
        if key not in self.done:
            self.done[key] = True
            ins = [w for i in range(1, n.get('inputs', 1) + 1) for w in self.into.get((key, 'in%d' % i), [])]
            if op == 'FIRST':
                self.declare(var, 'int', '0')
                for i, w in enumerate(ins, 1):
                    terms = [t + [('atom', 'cond', dict(cond='c_variableOperations', params=[var, 'equal', '0'], _new=True))] for t in self.dnf(self.expr(w['from'][0], w['from'][1], w))]
                    self.helper('%s_%d' % (var, i), terms, [swt.Item('Action', 'a_setVariable', [var, 'set', str(i)], guid=self.guid())])
            else:
                self.declare(var, 'bool', 'false')
                w = ins[0] if ins else None
                terms = self.dnf(self.expr(w['from'][0], w['from'][1], w)) if w else [[]]
                self.helper(var, terms, [swt.Item('Action', 'a_setVariable', [var, 'set', 'true'], guid=self.guid())])
        if op == 'FIRST':
            k = int(pin[3:]) if pin.startswith('out') and pin[3:].isdigit() else 1
            return ('atom', 'cond', dict(cond='c_variableOperations', params=[var, 'equal', str(k)], _new=True))
        return ('atom', 'cond', dict(cond='c_variableOperations', params=[var, 'equal', 'true'], _new=True))

    def watcher(self, c):
        """a condition a Branch cannot test mid-chain: ed_watch_<id> kept true/false by two helper triggers (📄5.2h §5, 2)"""
        key = c['id']; var = 'ed_watch_%s' % key
        if key in self.done: return var
        self.done[key] = True; self.declare(var, 'bool', 'false')
        a = ('atom', 'cond', dict(c, _new=True))
        self.helper(var + '_on', [[a]], [swt.Item('Action', 'a_setVariable', [var, 'set', 'true'], guid=self.guid())], exec_='0')
        ii = invert_index(self.E, c['cond'])
        if ii is not None: self.helper(var + '_off', self.dnf(('not', a)), [swt.Item('Action', 'a_setVariable', [var, 'set', 'false'], guid=self.guid())], exec_='0')
        else: self.notes.append('%s: no inverted form, the watcher latches (◇)' % c['cond'])
        return var

    def graph_terms(self, L, src):
        """a condition wired inside a trigger's graph (Wait until) -> Run when terms"""
        conv = {'==': [['equal']], '!=': [['notequal']], '>': [['greater']], '<': [['less']], '>=': [['greater'], ['equal']], '<=': [['less'], ['equal']]}
        def tr(e):
            t = e[0]
            if t == 'cmp': return ('or', [('atom', 'cond', dict(cond='c_variableOperations', params=[e[1], o[0], swt.esc(str(e[3]))], _new=True)) for o in conv[e[2]]])
            if t == 'cond': return ('atom', 'cond', dict(e[1], _new=True))
            if t == 'not': return ('not', tr(e[1]))
            if t in ('and', 'or'): return (t, [tr(x) for x in e[1]])
            return ('and', [])
        return self.dnf(tr(L.expr(*src)))

    def neg_atom(self, a):
        """NOT of one atom -> an expression of atoms (📄5.2h §4, 2)"""
        _, kind, d = a
        if kind == 'listening': return ('atom', 'listening', dict(d, neg=not d.get('neg')))
        if kind == 'cond':
            if d.get('cond') == 'c_variableOperations' and len(d['params']) == 3:
                op = swt.value(d['params'][1])
                return ('or', [('and', [('atom', 'cond', dict(d, params=[d['params'][0], o[0], d['params'][2]], seq=d.get('seq'), _new=True))]) for o in FLIP_CMP.get(op, [[op]])]) if op in FLIP_CMP else ('atom', 'cond', dict(d, neg=True))
            return ('atom', 'cond', dict(d, neg=not d.get('neg')))
        raise ValueError('NOT on a %s cannot be written' % kind)

    def dnf(self, e):
        t = e[0]
        if t == 'atom': return [[e]]
        if t == 'and':
            out = [[]]
            for x in e[1]: out = [a + b for a in out for b in self.dnf(x)]
            return out
        if t == 'or': return [term for x in e[1] for term in self.dnf(x)]
        if t == 'not':
            x = e[1]
            if x[0] == 'atom': return self.dnf(self.neg_atom(x))
            if x[0] == 'not': return self.dnf(x[1])
            if x[0] == 'and': return self.dnf(('or', [('not', y) for y in x[1]]))
            if x[0] == 'or': return self.dnf(('and', [('not', y) for y in x[1]]))
        raise ValueError(e)

    def atom_item(self, a):
        _, kind, d = a
        if kind == 'listening':
            c = d.get('cond') or {}; T = self.T[d['target']]
            neg = d.get('neg', False)
            return c.get('seq'), swt.Item('Condition', 'c_triggerState', [T['guid'], 'deactive' if neg else 'active'], guid=c.get('guid') or self.guid())
        if kind == 'pulse':
            return d.get('seq'), swt.Item('Condition', 'c_triggerTimeOut', [d['seconds']], guid=d.get('guid') or self.guid())
        params = list(d['params'])
        if d.get('neg'):
            ii = invert_index(self.E, d['cond'])
            if ii is None or ii >= len(params): raise ValueError('NOT on %s: the condition has no invert switch' % d['cond'])
            params[ii] = 'normal' if swt.value(params[ii]) == 'invert' else 'invert'
        guid = d.get('guid') if not d.get('_new') else None
        return d.get('seq'), swt.Item('Condition', d['cond'], params, guid=guid or self.guid(), disabled='1' if d.get('disabled') else '0')

    def conditions(self, T):
        """-> (items, any) for the trigger, or raises when gates are needed (handled by run_when())"""
        ws = self.into.get((T['id'], 'run_when'), [])
        e = self.expr(ws[0]['from'][0], ws[0]['from'][1], ws[0]) if ws else ('and', [])
        terms = self.dnf(e)
        terms = [t for t in terms]
        if len(terms) == 1: items, any_ = [self.atom_item(a) for a in terms[0]], '0'
        elif all(len(t) == 1 for t in terms): items, any_ = [self.atom_item(t[0]) for t in terms], '1'
        else: return None, terms
        return (items, any_), None

    # ---------- a trigger's graph ----------
    def actions(self, T, switches_in):
        G = self.M['graphs'].get(T['id']) or dict(nodes=[dict(id='s', kind='start')], exec=[])
        if G.get('raw'): return [swt.Item(k, n, ps, attrs=[tuple(a) for a in at]) for k, at, n, ps in G['items']]
        if any(n['kind'] not in ('start', 'action', 'branch', 'switch', 'signal', 'end') or (n['kind'] == 'branch' and not n.get('test'))
               or (n['kind'] == 'action' and n.get('player')) for n in G['nodes']) \
                or (T.get('fires') or {}).get('delay'):
            L = Lower(self, T, G); G, conts = L.run()
            for c in conts:                                     # continuation triggers: Run when = the waited-for condition
                terms = self.graph_terms(L, c['cond'])
                sub = dict(T, id=c['name'], name=c['name'], fires=dict(mode='once', n=1, delay=0), attrs=None)
                self.M['graphs'][c['name']] = c['graph']; self.T[c['name']] = sub
                body = self.actions(sub, [])
                tr = self.helper(c['name'], terms, body, active='0')
                sub['guid'] = tr[0].guid; self.gated[c['name']] = [x.guid for x in tr]
        N = {n['id']: n for n in G['nodes']}
        out = collections.defaultdict(dict)
        for e in G['exec']: out[e['from'][0]][e['from'][1]] = e['to']
        through = lambda x: self._through(x, N, out)
        real = [n for n in G['nodes'] if n['kind'] not in ('start', 'signal') + DATA_KINDS and not (n['kind'] == 'end' and 'seq' not in n)]
        # editor-made switches: from Started (top), Finished (before every end), a Signal (after it)
        add_top, add_end, add_after = [], [], collections.defaultdict(list)
        for w in switches_in:
            on = w['to'][1] == 'listen'
            for g in self.switch_targets(w['to'][0], on):
                item = swt.Item('Action', 'a_switchTriggerState', ['activate' if on else 'deactivate', g], guid=self.guid())
                p = w['from'][1]
                if p == 'started': add_top.append(item)
                elif p == 'finished': add_end.append(item)
                elif p.startswith('sig:'): add_after[p[4:]].append(item)
        order = sorted(real, key=lambda n: (n.get('seq') is None, n.get('seq', 0)))
        idx = {n['id']: i for i, n in enumerate(order)}
        entry = through(out['s'].get('next'))
        labels = {}; used = set()
        def label(nid):
            if nid not in labels:
                nm = next((l for l in N[nid].get('labels', []) if l not in used), None) or 'L_%s' % nid
                while nm in used: nm += '_'
                used.add(nm); labels[nid] = nm
            return labels[nid]
        nxt = {}; jmp = {}
        for n in order:
            nxt[n['id']] = self._through(out[n['id']].get('next'), N, out, keep_missing=True)
            if n['kind'] == 'branch': jmp[n['id']] = self._through(out[n['id']].get('true'), N, out, keep_missing=True)
        targets = set()
        if order and entry != order[0]['id'] and entry is not None: targets.add(entry)
        for i, n in enumerate(order):
            x = nxt[n['id']]
            if n['kind'] == 'end': continue
            if x is not None and not isinstance(x, tuple) and (i + 1 >= len(order) or order[i + 1]['id'] != x): targets.add(x)
            j = jmp.get(n['id'])
            if j is not None and not (isinstance(j, tuple)): targets.add(j)
        items = list(add_top)
        if order:
            if entry is None: items.append(swt.Item('Action', 'a_endTrigger', [], guid=self.guid()))
            elif entry != order[0]['id']: items.append(swt.Item('Action', 'a_gotoLabel', [label(entry)], guid=self.guid()))
        need_end_label = False
        for i, n in enumerate(order):
            if n['id'] in targets: items.append(swt.Item('Action', 'a_label', [label(n['id'])], guid=self.guid()))
            k = n['kind']; dis = '1' if n.get('disabled') else '0'
            if k == 'end':
                items.append(swt.Item('Action', 'a_gotoLabel', [n.get('missing_label', '')], guid=n.get('guid') or self.guid())); continue
            if k == 'action':
                ps = n['params']
                if n['action'] == 'a_switchTriggerState' and len(ps) == 2 and str(ps[1]).startswith('@'): ps = [ps[0], self.T[ps[1][1:]]['guid']]
                items.append(swt.Item('Action', n['action'], ps, guid=n.get('guid') or self.guid(), disabled=dis))
            elif k == 'switch':
                for g in self.switch_targets(n['target'], n['on']):
                    items.append(swt.Item('Action', 'a_switchTriggerState', ['activate' if n['on'] else 'deactivate', g], guid=(n.get('guid') if g == self.switch_targets(n['target'], n['on'])[0] else None) or self.guid(), disabled=dis))
            elif k == 'branch':
                j = jmp.get(n['id'])
                if isinstance(j, tuple): lb = j[1]                      # a jump to a label that does not exist, kept
                elif j is None: lb = '__end'; need_end_label = True
                else: lb = label(j)
                items.append(swt.Item('Action', n['test'], list(n['params']) + [lb], guid=n.get('guid') or self.guid(), disabled=dis))
            else: raise ValueError('graph node kind %s is not supported yet' % k)
            for sid, sg in [(g, N[g]) for g in self._signals_after(n['id'], N, out)]: items += add_after.get(sid, [])
            x = nxt[n['id']]; follow = order[i + 1]['id'] if i + 1 < len(order) else None
            if isinstance(x, tuple): items.append(swt.Item('Action', 'a_gotoLabel', [x[1]], guid=self.guid()))
            elif x is None:
                items += [swt.Item('Action', it.name, it.params, guid=self.guid()) for it in add_end] if add_end else []
                if follow is not None: items.append(swt.Item('Action', 'a_endTrigger', [], guid=self.guid()))
            elif x != follow: items.append(swt.Item('Action', 'a_gotoLabel', [label(x)], guid=self.guid()))
        if not order: items += add_end
        if need_end_label: items.append(swt.Item('Action', 'a_label', ['__end'], guid=self.guid()))
        return items

    def switch_targets(self, tid, on):
        """the guids a Listen (on) or Stop (off) acts on: the trigger, or its gates (Listen) / gates, body and continuations (Stop)"""
        T = self.T[tid]; gates = self.gated.get(tid)
        if not gates: return [T['guid']]
        if on: return list(gates)
        conts = [g for k, v in self.gated.items() if k.startswith('ed_cont_%s_' % T['name']) for g in v]
        return list(gates) + [T['guid']] + conts

    def _through(self, x, N, out, keep_missing=False):
        """follow Signal nodes (they write nothing); an end node standing for a missing label -> ('missing', label)"""
        seen = set()
        while x is not None and x in N and N[x]['kind'] == 'signal' and x not in seen:
            seen.add(x); x = out[x].get('next')
        if x is not None and x in N and N[x]['kind'] == 'end' and 'seq' not in N[x]:
            return ('missing', N[x].get('missing_label', '')) if keep_missing else None
        return x

    def _signals_after(self, nid, N, out):
        x = out[nid].get('next'); res = []
        while x is not None and x in N and N[x]['kind'] == 'signal': res.append(x); x = out[x].get('next')
        return res

    # ---------- the script ----------
    def run(self):
        M = self.M; out = []
        wired = collections.defaultdict(list)             # source trigger -> wires into Listen/Stop with no switch node behind
        for w in M['tgraph']['wires'] + self.race_wires():
            if w['to'][1] in ('listen', 'stop') and w['from'][0] in self.T and not w.get('via'): wired[w['from'][0]].append(w)
        # pass 1: conditions; gate triggers where Run when is not one AND or one OR (their guids are needed by every switch)
        prep = []
        for T in M['triggers']:
            active = '1' if any(self.N.get(w['from'][0], {}).get('kind') == 'start' for w in self.into.get((T['id'], 'listen'), [])) else '0'
            res, terms = self.conditions(T)
            gate_items = None
            if res is None:
                ex = T.get('exec') or {'once': '1', 'repeat': '0'}.get(T['fires']['mode'], str(T['fires'].get('n', 1)))
                gs = []
                for i, term in enumerate(terms, 1):
                    g = swt.Trigger('ed_gate_%s_%d' % (T['name'], i), [('any', '0'), ('active', active), ('cutsceneActive', '0'), ('guid', self.guid())],
                                    '0' if ex != '1' else '1', [self.atom_item(a)[1] for a in term])
                    gs.append(g)
                self.gated[T['id']] = [g.guid for g in gs]
                for g in gs:
                    g.items.append(swt.Item('Action', 'a_switchTriggerState', ['activate', T['guid']], guid=self.guid()))
                    if ex == '1': g.items += [swt.Item('Action', 'a_switchTriggerState', ['deactivate', o.guid], guid=self.guid()) for o in gs if o is not g]
                self.extra += gs; res = ([], '0'); active = '0'
            prep.append((T, active, res))
        # pass 2: the triggers
        for T, active, res in prep:
            conds, any_ = res; n_atoms = len(conds)
            for n in M['tgraph']['nodes']:                 # disabled conditions stay with their trigger, switched off
                if n.get('owner') == T['id'] and n.get('disabled'):
                    conds.append((n.get('seq'), swt.Item('Condition', n['cond'], n['params'], guid=n.get('guid') or self.guid(), disabled='1')))
            conds.sort(key=lambda x: (x[0] is None, x[0] if x[0] is not None else 0))
            attrs = [tuple(a) for a in T.get('attrs') or [('any', '0'), ('active', '0'), ('cutsceneActive', '0'), ('guid', T['guid'])]]
            t = swt.Trigger(T['name'], attrs, T.get('exec') or {'once': '1', 'repeat': '0'}.get(T['fires']['mode'], str(T['fires'].get('n', 1))))
            orig_any = t.get('any')
            if not (orig_any is not None and n_atoms <= 1): t.set('any', any_)      # one condition or none: any stays as it was
            t.set('active', active); t.set('guid', T['guid'])
            t.items = [c for _, c in conds] + self.actions(T, wired.get(T['id'], []))
            G = M['graphs'].get(T['id']) or {}
            if self.verbatim and G.get('orig'):            # unchanged since import: the file's own text (same structure, checked)
                orig = [swt.Item(k, n, ps, attrs=[tuple(x) for x in at]) for k, at, n, ps in G['orig']]
                o = swt.Trigger(t.name, t.attrs, t.exec, orig)
                if swt.signature(o.acts) == swt.signature(t.acts) and swt.cond_signature(o.conds) == swt.cond_signature(t.conds): t.items = orig
            out.append(t)
            # Until (Repeat): a helper that switches the trigger off for good
            uw = self.into.get((T['id'], 'until'), [])
            if uw:
                terms = self.dnf(self.expr(uw[0]['from'][0], uw[0]['from'][1], uw[0]))
                self.helper('ed_until_%s' % T['name'], terms, [swt.Item('Action', 'a_switchTriggerState', ['deactivate', g], guid=self.guid()) for g in self.switch_targets(T['id'], False)], active=active)
        variables = [dict(name=v['name'], type=v['type'], default=v['default'], attrs=[tuple(a) for a in v['attrs']] if v.get('attrs') else None) for v in M['variables']]
        variables += [dict(name=v['name'], type=v['type'], default=v['default'], attrs=None) for v in self.new_vars]
        return swt.Script(variables, out + self.extra, M.get('head') if not self.new_vars else None, M['tail'] if M.get('tail') is not None else '</Root>\n')

def compile_script(M, entries=None, verbatim=True):
    return Compiler(M, entries, verbatim).run()
