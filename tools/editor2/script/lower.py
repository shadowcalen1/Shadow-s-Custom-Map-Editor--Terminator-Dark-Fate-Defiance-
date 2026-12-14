"""lower.py - the editor's own graph nodes turned into the game's plain steps before a trigger is written (📄5.2h §5).

lower(compiler, T, G) -> (G', continuations): G' holds only action, branch, switch, signal and end nodes, so the emitter in
compile.py can lay it out. Each editor node becomes:
  wait n           a_waitTime(n)
  set              a_setVariable(var, set|increase|decrease|random, value), or a_calculate("var=<expr>")
  victory/defeat   Plays as Uprising sector battle (and campaign): a_endMission(victory|failed, <final>, <statistics>);
                   Skirmish: the stock seat check (side 1 = seats 1 and 4, side 2 = seats 2 and 3; skirmish_11 end_match_1)
  sidewins (1|2)   the seat check
  branch + wired condition   short-circuit jumps (§5, 2): compares-only logic as one a_gotoIf with && and ||; alive and
                   object-in conditions as a_gotoIfObjectAlive / a_gotoIfObjectIn; any other condition through a watcher
  loop             times: a counter ed_loop_<id>; while: a test at the head
  waituntil        the rest of the chain moves into a continuation trigger ed_cont_<t>_<k> (switched on, Run when = the
                   condition, once); the chain ends by switching it on
  delay (Repeat / N times)   a_waitTime(delay) before every end of the chain
  objective        a_setIcon(icon, show|hide, target, name, key, priority, key_task, marker) (📄5.2g §12.14)
  random (k)       a_setVariable(v, random, k-1), then a_gotoIf v==0 .. v==k-2 to outputs 1..k-1, the last falls to output k (§12.6)
  cases (Switch)   a_gotoIf var==case per case (text quoted), no case: the Default output (next) (§12.6)
  choice           the answers' keys in a text variable, a_showAnswers(dialog, variable), end; each answer an a_label named by
                   its key, which the game jumps to when that answer is picked (stock dlc2_22 integrators_ally_help_check; §12.5)
  For player       an action with a multiplayer twin and a player set is written as the twin (§12.7, PLAYER)
"""
import itertools, re
from script import swt

# §12.7: the single-player action, its multiplayer twin, and how the twin's parameters come from it and the player's team name
PLAYER = {
    'a_setIcon': ('a_setNetworkIcon', lambda p, pl: list(p) + [pl]),
    'a_showMessage': ('a_showNetworkMessage', lambda p, pl: [p[0], pl, 'prm=?']),            # the display-text switch is not sent
    'a_setCamera': ('a_setNetworkCamera', lambda p, pl: list(p[:5]) + [pl]),                # the move time and easing are not sent
    'a_callReinforcement': ('a_networkCallReinforcement', lambda p, pl: [pl] + list(p)),
    'a_addDelayedReinforcement': ('a_networkAddDelayedReinforcement', lambda p, pl: [pl] + list(p)),
    'a_clearReinforcement': ('a_networkClearReinforcement', lambda p, pl: [pl] + list(p)),
    'a_clearDelayedReinforcement': ('a_networkClearDelayedReinforcement', lambda p, pl: [pl] + list(p)),
}
OUTS = re.compile(r'c(\d+)$')                          # the outputs of Random, Switch (cases) and Choice: c1, c2, ...

CMP = {'equal': '==', 'notequal': '!=', 'greater': '>', 'less': '<', '==': '==', '!=': '!=', '>': '>', '<': '<', '>=': '>=', '<=': '<='}
NEG = {'==': '!=', '!=': '==', '>': '<=', '<': '>=', '>=': '<', '<=': '>'}

class Lower:
    def __init__(self, C, T, G):
        self.C, self.T = C, T
        self.N = {n['id']: dict(n) for n in G['nodes']}
        self.out = {}
        for e in G['exec']: self.out.setdefault(e['from'][0], {})[e['from'][1]] = e['to']
        self.data = {}                                   # (node, pin) -> (src node, src pin)
        for d in G.get('data', []): self.data[tuple(d['to'])] = tuple(d['from'])
        self.k = itertools.count(1); self.conts = []
        self.base_seq = max([n.get('seq', 0) or 0 for n in G['nodes']] + [0])

    def nid(self, p='x'): return '%s%d' % (p, next(self.k))
    def add(self, kind, seq, **kw):
        i = self.nid('l'); self.N[i] = dict(id=i, kind=kind, seq=seq, **kw); return i
    def link(self, a, pin, b):
        if b is None: self.out.setdefault(a, {}).pop(pin, None)
        else: self.out.setdefault(a, {})[pin] = b

    def run(self):
        C = self.C
        for n in self.N.values():                          # places for nodes made in the editor, in the order they were made
            if n.get('seq') is None and n['kind'] not in ('start', 'condition', 'compare', 'logic', 'var') and not (n['kind'] == 'end' and 'seq' not in n):
                n['seq'] = self.base_seq + next(self.k)
        for nid in list(self.N):
            n = self.N.get(nid)
            if not n: continue
            k = n['kind']; seq = n.get('seq')
            if k in ('start', 'condition', 'compare', 'logic', 'var') or (k == 'end' and 'seq' not in n): continue
            if seq is None: seq = n['seq'] = self.base_seq + next(self.k)
            if k == 'wait': n.update(kind='action', action='a_waitTime', params=[swt.esc(str(n.get('seconds', 1)))])
            elif k == 'set':
                if n.get('expr'): n.update(kind='action', action='a_calculate', params=[swt.esc('%s=%s' % (n['var'], n['expr']))])
                else: n.update(kind='action', action='a_setVariable', params=[n['var'], n.get('mode', 'set'), swt.esc(str(n.get('value', '')))])
            elif k in ('victory', 'defeat', 'sidewins'): self.ending(nid, n)
            elif k == 'branch' and not n.get('test'): self.branch(nid, n)
            elif k == 'loop': self.loop(nid, n)
            elif k == 'action' and n.get('player'): self.for_player(n)
            elif k == 'objective': self.objective(n)
            elif k == 'random': self.random(nid, n)
            elif k == 'cases': self.cases(nid, n)
            elif k == 'choice': self.choice(nid, n)
        for nid in [i for i, n in self.N.items() if n['kind'] == 'waituntil']: self.wait_until(nid)
        delay = (self.T.get('fires') or {}).get('delay') or 0
        if delay and (self.T['fires'].get('mode') in ('repeat', 'times')): self.delay_ends(delay)
        nodes = list(self.N.values())
        exec_ = [{'from': [a, p], 'to': b} for a, d in self.out.items() for p, b in d.items() if b is not None and a in self.N and b in self.N]
        return dict(nodes=nodes, exec=exec_, data=[]), self.conts

    # ---- endings ----
    def ending(self, nid, n):
        plays = self.C.M.get('plays_as', 'uprising'); k = n['kind']
        if k != 'sidewins' and plays != 'skirmish':
            n.update(kind='action', action='a_endMission', params=['victory' if k == 'victory' else 'failed', n.get('final', 'false'), n.get('stats', 'true')])
            return
        side = n.get('side', 1 if k == 'victory' else 2)
        # seat check: for seat 1..4, a_gotoIf(g_s_playerN=="player", sN); end; per seat a label and a_endMission
        nxt = self.out.get(nid, {}).get('next'); seq = n['seq']; heads = []
        ends = {}
        for seat in (1, 2, 3, 4):
            won = (seat in (1, 4)) == (side == 1)
            ends[seat] = self.add('action', seq + 0.5 + seat / 100, action='a_endMission', params=['victory' if won else 'failed', 'prm=?', 'true'])
        prev = None
        for seat in (1, 2, 3, 4):
            b = self.add('branch', seq + seat / 1000, test='a_gotoIf', params=[swt.esc('g_s_player%d=="player"' % seat)])
            self.link(b, 'true', ends[seat]); heads.append(b)
            if prev: self.link(prev, 'next', b)
            prev = b
        self.link(prev, 'next', None)
        for seat in (1, 2, 3, 4): self.link(ends[seat], 'next', None)
        n.update(kind='signal', name='', silent=True); self.link(nid, 'next', heads[0])   # the node itself writes nothing

    # ---- readability nodes (📄5.2g §12) ----
    def for_player(self, n):
        tw = PLAYER.get(n['action'])
        if not tw: raise ValueError('%s: %s has no multiplayer form (For player)' % (self.T['name'], n['action']))
        n.update(action=tw[0], params=tw[1](n['params'], swt.esc(str(n['player']))))
    def objective(self, n):
        key = n.get('key') or ''
        ps = [n.get('icon') or 'prm=?', 'hide' if n.get('mode') == 'hide' else 'show', n.get('target') or 'zone', n.get('name') or 'prm=?',
              key or 'prm=?', n.get('priority') or 'Priority', (key + '_task') if key else 'prm=?', 'true' if n.get('marker', True) else 'false']
        n.update(kind='action', action='a_setIcon', params=[swt.esc(str(p)) for p in ps])
        if n.get('player'): self.for_player(n)
    def outs(self, nid):
        """the numbered outputs c1..cN of a node -> {k: target} (and the node loses them)"""
        d = self.out.get(nid, {}); res = {}
        for p in list(d):
            m = OUTS.match(p)
            if m: res[int(m.group(1))] = d.pop(p)
        return res
    def chain(self, nid, seq, tests, last):
        """a_gotoIf per (expression, target), the last falling through to `last`; the node itself writes nothing"""
        head = last; prev = None
        for i, (e, tgt) in enumerate(tests):
            b = self.add('branch', seq + 0.001 * (i + 1), test='a_gotoIf', params=[swt.esc(e)]); self.link(b, 'true', tgt)
            if prev: self.link(prev, 'next', b)
            else: head = b
            prev = b
        if prev: self.link(prev, 'next', last)
        return head
    def random(self, nid, n):
        k = max(1, int(n.get('n', 2))); O = self.outs(nid); seq = n['seq']
        v = n.get('var') or 'ed_random_%s_%s' % (self.T['id'], nid)
        if not n.get('var'): self.C.declare(v, 'int', '0')
        n.update(kind='action', action='a_setVariable', params=[v, 'random', str(k - 1)])
        head = self.chain(nid, seq, [('%s==%d' % (v, i), O.get(i + 1)) for i in range(k - 1)], O.get(k))
        self.link(nid, 'next', head)
    def cases(self, nid, n):
        O = self.outs(nid); seq = n['seq']; var = n.get('var') or ''
        if not var: raise ValueError('%s: a Switch with no variable' % self.T['name'])
        ty = next((v.get('type') for v in self.C.M.get('variables', []) if v['name'] == var), None)
        q = (lambda x: '"%s"' % x) if ty == 'string' else (lambda x: x)
        tests = [('%s==%s' % (var, q(swt.value(c))), O.get(i + 1)) for i, c in enumerate(n.get('cases') or [])]
        dflt = self.out.get(nid, {}).get('next')
        n.update(kind='signal', name='', silent=True)
        self.link(nid, 'next', self.chain(nid, seq, tests, dflt))
    def choice(self, nid, n):
        O = self.outs(nid); seq = n['seq']; ans = [swt.value(a) for a in n.get('answers') or [] if swt.value(a)]
        if not n.get('dialog') or not ans: raise ValueError('%s: a Choice needs its dialog and at least one answer' % self.T['name'])
        v = 'ed_choice_%s_%s' % (self.T['id'], nid); self.C.declare(v, 'string', swt.esc(','.join(ans)))
        n.update(kind='action', action='a_showAnswers', params=[n['dialog'], v]); self.link(nid, 'next', None)
        for i, a in enumerate(ans):                        # the game jumps to the label named by the picked answer's key
            h = O.get(i + 1); hs = (self.N.get(h) or {}).get('seq')         # just before its first step when that has its place already
            lb = self.add('action', hs - 0.0001 if hs is not None else seq + 0.5 + (i + 1) / 1000, action='a_label', params=[swt.esc(a)]); self.link(lb, 'next', h)

    # ---- branch on wired logic ----
    def expr(self, node, pin):
        n = self.N.get(node)
        if not n: return ('true',)
        if n['kind'] == 'compare': return ('cmp', n['var'], CMP.get(n.get('op', '=='), '=='), n.get('value', ''))
        if n['kind'] == 'condition': return ('cond', n)
        if n['kind'] == 'logic':
            ins = [self.expr(*self.data[(node, 'in%d' % i)]) for i in range(1, n.get('inputs', 1) + 1) if (node, 'in%d' % i) in self.data]
            op = n['op']
            if op == 'NOT': return ('not', ins[0])
            if op in ('AND', 'OR'): return (op.lower(), ins)
            if op == 'NAND': return ('not', ('and', ins))
            if op == 'NOR': return ('not', ('or', ins))
        if n['kind'] == 'var': return ('cmp', n['var'], '==', 'true')
        raise ValueError('%s cannot feed a Branch' % n['kind'])

    def cmp_text(self, e, neg=False):
        """compares-only logic -> one a_gotoIf expression (&& / || measured to combine, ST2); None if anything else is in it"""
        t = e[0]
        if t == 'cmp':
            op = NEG[e[2]] if neg else e[2]; v = str(e[3])
            return '%s%s%s' % (e[1], op, v)
        if t == 'not': return self.cmp_text(e[1], not neg)
        if t in ('and', 'or'):
            parts = [self.cmp_text(x, neg) for x in e[1]]
            if any(p is None for p in parts): return None
            j = '&&' if (t == 'and') != neg else '||'
            return '(' + j.join(parts) + ')' if len(parts) > 1 else parts[0]
        return None

    def branch(self, nid, n):
        src = self.data.get((nid, 'condition'))
        if not src: raise ValueError('%s: a Branch with nothing on its Condition' % self.T['name'])
        e = self.expr(*src); T_, F_ = self.out.get(nid, {}).get('true'), self.out.get(nid, {}).get('next')
        n.update(kind='signal', name='', silent=True)
        head = self.jump(e, T_, F_, n['seq'])
        self.link(nid, 'next', head); self.link(nid, 'true', None)

    def jump(self, e, T_, F_, seq):
        """a chain of branch nodes that goes to T_ when e holds and F_ otherwise; returns its first node"""
        txt = self.cmp_text(e)
        if txt is not None:
            if txt.startswith('(') and txt.endswith(')'): txt = txt[1:-1]
            b = self.add('branch', seq + 0.001, test='a_gotoIf', params=[swt.esc(txt)]); self.link(b, 'true', T_); self.link(b, 'next', F_); return b
        t = e[0]
        if t == 'not': return self.jump(e[1], F_, T_, seq)
        if t == 'and':
            head = None; nxt = T_
            for x in reversed(e[1]): nxt = self.jump(x, nxt, F_, seq); head = nxt
            return head
        if t == 'or':
            nxt = F_
            for x in reversed(e[1]): nxt = self.jump(x, T_, nxt, seq)
            return nxt
        if t == 'cond':
            c = e[1]; mc = (self.C.E.get(c['cond']) or {}).get('midchain'); v = [swt.value(p) for p in c['params']]
            if mc == 'alive' and c['cond'] == 'c_killedUnit':          # destroyed = NOT alive
                b = self.add('branch', seq + 0.001, test='a_gotoIfObjectAlive', params=['name' if v[0] == 'unit' else 'sysname', c['params'][1], 'normal'])
                self.link(b, 'true', F_); self.link(b, 'next', T_); return b
            if mc == 'alive' and c['cond'] == 'c_killedUnitGroup':
                b = self.add('branch', seq + 0.001, test='a_gotoIfObjectAlive', params=['group', c['params'][0], 'normal'])
                self.link(b, 'true', F_); self.link(b, 'next', T_); return b
            if mc == 'object_in' and c['cond'] == 'c_unitInZone':
                b = self.add('branch', seq + 0.001, test='a_gotoIfObjectIn', params=['zone', c['params'][0], 'name' if v[1] == 'unit' else 'sysname', c['params'][2], v[3] if len(v) > 3 else 'normal'])
                self.link(b, 'true', T_); self.link(b, 'next', F_); return b
            var = self.C.watcher(c)
            b = self.add('branch', seq + 0.001, test='a_gotoIf', params=[swt.esc('%s==true' % var)]); self.link(b, 'true', T_); self.link(b, 'next', F_); return b
        if t == 'true': return T_
        raise ValueError('cannot branch on %r' % (e,))

    # ---- loop ----
    def loop(self, nid, n):
        body, exit_ = self.out.get(nid, {}).get('body'), self.out.get(nid, {}).get('next')
        seq = n['seq']
        if n.get('mode', 'times') == 'times':
            v = 'ed_loop_%s_%s' % (self.T['id'], nid); self.C.declare(v, 'int', '0')
            n.update(kind='action', action='a_setVariable', params=[v, 'set', '0'])
            head = self.add('branch', seq + 0.01, test='a_gotoIf', params=[swt.esc('%s>=%s' % (v, n.get('n', 1)))])
            inc = self.add('action', seq + 0.9, action='a_calculate', params=[swt.esc('%s=%s+1' % (v, v))])
            self.link(nid, 'next', head); self.link(head, 'true', exit_); self.link(head, 'next', body or inc)
        else:
            src = self.data.get((nid, 'condition'))
            e = self.expr(*src) if src else ('true',)
            inc = self.add('signal', seq + 0.9, name='', silent=True)
            n.update(kind='signal', name='', silent=True)
            head = self.jump(e, body or inc, exit_, seq)
            self.link(nid, 'next', head)
        for x in self.chain_ends(body): self.link(x, 'next', inc)
        self.link(inc, 'next', head); self.link(nid, 'body', None)

    def chain_ends(self, start):
        """nodes of a chain from start whose next is missing (the body's last steps)"""
        out = []; seen = set(); st = [start] if start else []
        while st:
            x = st.pop()
            if x in seen or x not in self.N: continue
            seen.add(x); d = self.out.get(x, {})
            if self.N[x]['kind'] == 'end': continue
            if d.get('next') is None: out.append(x)
            st += [v for v in d.values() if v]
        return out

    # ---- wait until ----
    def wait_until(self, nid):
        n = self.N[nid]; tail = self.out.get(nid, {}).get('next')
        src = self.data.get((nid, 'condition'))
        if not src: raise ValueError('%s: a Wait until with nothing on its Condition' % self.T['name'])
        reach = set(); st = [tail] if tail else []
        while st:
            x = st.pop()
            if x in reach or x not in self.N: continue
            reach.add(x); st += [v for v in self.out.get(x, {}).values() if v]
        cid = 'ed_cont_%s_%d' % (self.T['name'], len(self.conts) + 1)
        sub = dict(nodes=[dict(id='s', kind='start')] + [self.N.pop(x) for x in sorted(reach, key=lambda x: self.N[x].get('seq', 0))],
                   exec=[{'from': ['s', 'next'], 'to': tail}] if tail else [])
        for x in reach:
            for p, b in self.out.pop(x, {}).items():
                if b: sub['exec'].append({'from': [x, p], 'to': b})
        self.conts.append(dict(name=cid, cond=src, graph=sub, data={k: v for k, v in self.data.items() if k[0] in reach}))
        n.update(kind='action', action='a_switchTriggerState', params=['activate', '@' + cid])
        self.link(nid, 'next', None)

    def delay_ends(self, delay):
        start = self.out.get('s', {}).get('next')
        for x in self.chain_ends(start):
            w = self.add('action', (self.N[x].get('seq') or 0) + 0.5, action='a_waitTime', params=[str(delay)]); self.link(x, 'next', w)
