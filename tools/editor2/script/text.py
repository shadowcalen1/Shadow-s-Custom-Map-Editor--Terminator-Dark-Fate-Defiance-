"""text.py - a script as compact text, for AI assistants (MCP, 📄5.2g phase 4): ids everywhere so edits can name things,
raw values decoded, nothing repeated. The same ids are what script/edit.py takes.

  outline(M, problems, q=None, offset=0, limit=200)   one line per trigger: id name fires | listen from | run when
  trigger(M, tid)                                      one trigger: pins, what switches it, its Run when as a formula, its graph
  find(entries, q, sort=None, limit=40)                catalogue entries as signatures: name(param:type, select[a|b]) title · category
  entry(entries, name)                                 one entry in full: each parameter's label, type, choices, stock examples

Formula atoms: n12:c_teamInZone(zone_3, player, normal, false) · n3:(timer >= 3) · n4:PULSE(30s) · n5:VAR(flag) · t7.listening
Logic: AND(...) OR(...) NOT(...) NAND NOR XOR XNOR LATCH(...) FIRST_OF:k(...) (output k of a First of node).
Graph lines: <id>: <what> -> <next>; a Branch: -> true X, false Y; a Loop: -> body X, done Y; data: <id> <- <source>."""
import collections
from script import swt

dec = swt.value
def fires(t):
    f = t.get('fires') or {}
    return 'repeat' + (' delay %ss' % f['delay'] if f.get('delay') else '') if f.get('mode') == 'repeat' else '%sx' % f.get('n', 1) if f.get('mode') == 'times' else 'once'
def call(name, params): return '%s(%s)' % (name, ', '.join('?' if dec(p) in ('prm=?', '') else dec(p) for p in params or []))

class View:
    def __init__(self, M):
        self.M = M; self.T = {t['id']: t for t in M['triggers']}; self.N = {n['id']: n for n in M['tgraph']['nodes']}
        self.into = collections.defaultdict(list); self.outof = collections.defaultdict(list)
        for w in M['tgraph']['wires']:
            self.into[tuple(w['to'])].append(w); self.outof[w['from'][0]].append(w)
        cnt = collections.Counter(t['name'] for t in M['triggers']); self.uniq = {t['id']: t['name'] if cnt[t['name']] == 1 else t['id'] for t in M['triggers']}
    def src(self, w):
        a, p = w['from']
        if a in self.T: return '%s.%s' % (self.uniq[a], p)
        n = self.N.get(a)
        return 'Start' if n and n['kind'] == 'start' else a
    def name(self, tid): return self.uniq.get(tid, tid)
    def srcs(self, ws):
        c = collections.Counter(self.src(w) for w in ws); return ', '.join(k + (' x%d' % v if v > 1 else '') for k, v in c.items())
    def expr(self, node, pin, depth=0):
        if depth > 30: return '...'
        if node in self.T: return '%s.%s' % (self.uniq[node], pin)
        n = self.N.get(node)
        if not n: return '?'
        k = n['kind']
        if k == 'condition': return '%s:%s' % (node, call(n['cond'], n.get('params'))) + (' [disabled]' if n.get('disabled') else '')
        if k == 'compare': return '%s:(%s %s %s)' % (node, n.get('var', '?'), n.get('op', '=='), dec(n.get('value', '?')))
        if k == 'pulse': return '%s:PULSE(%ss)' % (node, dec(n.get('seconds', '?')))
        if k == 'var': return '%s:VAR(%s)' % (node, n.get('var', '?'))
        if k == 'start': return 'Start'
        if k == 'logic':
            ins = []
            for i in range(1, (n.get('inputs') or 1) + 1):
                ws = self.into.get((node, 'in%d' % i), [])
                ins.append(self.expr(ws[0]['from'][0], ws[0]['from'][1], depth + 1) if ws else '_')
            op = n['op']
            if op == 'FIRST': return '%s:FIRST_OF:%s(%s)' % (node, pin[3:] if pin.startswith('out') else '?', ', '.join(ins)) + (' [race]' if n.get('race') else '')
            return '%s:%s(%s)' % (node, op, ', '.join(ins))
        return '%s:%s' % (node, k)
    def run_when(self, tid, pin='run_when'):
        ws = self.into.get((tid, pin), [])
        return self.expr(ws[0]['from'][0], ws[0]['from'][1]) if ws else None

def outline(M, problems=(), q=None, offset=0, limit=200, plays_as=None):
    V = View(M); P = collections.Counter(); E = collections.Counter()
    for p in problems or []:
        if p.get('trigger'): (E if p['level'] == 'error' else P)[p['trigger']] += 1
    ts = [t for t in M['triggers'] if not q or q.lower() in t['name'].lower()]
    groups = {m: g['name'] for g in M['tgraph'].get('groups', []) for m in g['members']}
    vs = M.get('variables', [])
    head = ['%d triggers, %d variables%s; errors %d, notes %d' % (len(M['triggers']), len(vs), ', plays as ' + plays_as if plays_as else '',
            sum(1 for p in problems or [] if p['level'] == 'error'), sum(1 for p in problems or [] if p['level'] != 'error'))]
    if vs: head.append('variables: ' + ', '.join('%s:%s=%s%s' % (v['name'], v.get('type'), dec(v.get('default', '')), ' (game)' if v.get('scope') == 'game' else '') for v in vs))
    head.append('triggers (id name fires | listen <- | run when | stop <-)%s:' % (' matching "%s"' % q if q else ''))
    lines = []
    for t in ts[offset:offset + limit]:
        L = V.srcs(V.into.get((t['id'], 'listen'), []))
        S = V.srcs([w for w in V.into.get((t['id'], 'stop'), []) if not w.get('race')])
        rw = V.run_when(t['id'])
        extra = ('  [%d errors]' % E[t['id']] if E[t['id']] else '') + ('  family ' + groups[t['id']] if t['id'] in groups else '')
        lines.append('%s %s %s | %s | %s%s%s' % (t['id'], t['name'], fires(t), L or 'nothing (never runs)', rw or 'always', ' | stop <- ' + S if S else '', extra))
    more = len(ts) - offset - len(lines)
    if more > 0: lines.append('... %d more (offset=%d)' % (more, offset + limit))
    return '\n'.join(head + lines)

def graph_lines(M, tid):
    G = M['graphs'].get(tid) or {'nodes': [], 'exec': []}; N = {n['id']: n for n in G['nodes']}
    out = collections.defaultdict(dict)
    for e in G['exec']: out[e['from'][0]][e['from'][1]] = e['to']
    data = collections.defaultdict(list)
    for d in G.get('data', []): data[d['to'][0]].append((d['to'][1], d['from'][0], d['from'][1]))
    def what(n):
        k = n['kind']
        if k == 'start': return 'start'
        if k == 'action': return call(n['action'], n.get('params')) + (' for %s' % n['player'] if n.get('player') else '') + (' [disabled]' if n.get('disabled') else '')
        if k == 'switch': return 'switch %s %s' % ('on' if n.get('on') else 'off', next((t['name'] for t in M['triggers'] if t['id'] == n.get('target')), n.get('target')))
        if k == 'signal': return 'signal "%s" (output sig:%s on the trigger)' % (n.get('name', ''), n['id'])
        if k == 'end': return 'end' + (' (jump to a missing label)' if n.get('missing_label') else '')
        if k == 'set': return 'set %s %s' % (n.get('var', '?'), ('= ' + dec(n['expr'])) if n.get('expr') is not None else '%s %s' % (n.get('mode', 'set'), dec(n.get('value', '?'))))
        if k == 'wait': return 'wait %ss' % dec(n.get('seconds', '?'))
        if k == 'waituntil': return 'wait until <condition>'
        if k == 'branch': return 'branch ' + (('if ' + dec((n.get('params') or [''])[0])) if n.get('test') == 'a_gotoIf' else call(n['test'], n.get('params')) if n.get('test') else 'on <condition>')
        if k == 'loop': return 'loop while <condition>' if n.get('mode') == 'while' else 'loop %s times' % n.get('n', '?')
        if k in ('victory', 'defeat'): return k
        if k == 'sidewins': return 'side %s wins' % n.get('side', 1)
        if k == 'objective': return '%s objective %s on %s %s%s' % ('hide' if n.get('mode') == 'hide' else 'show', n.get('key') or '(no text)', n.get('target') or 'zone', n.get('name') or '?', (' for ' + n['player']) if n.get('player') else '')
        if k == 'random': return 'random: %s outcomes%s (outputs c1..c%s)' % (n.get('n', 2), (' into ' + n['var']) if n.get('var') else '', n.get('n', 2))
        if k == 'cases': return 'switch on %s: %s (outputs c1..c%d, next = default)' % (n.get('var') or '?', ', '.join('c%d=%s' % (i + 1, dec(c)) for i, c in enumerate(n.get('cases') or [])) or 'no cases', len(n.get('cases') or []))
        if k == 'choice': return 'choice: dialog %s, answers %s (outputs c1..c%d)' % (n.get('dialog') or '?', ', '.join('c%d=%s' % (i + 1, a) for i, a in enumerate(n.get('answers') or [])), len(n.get('answers') or []))
        if k == 'condition': return 'data ' + call(n['cond'], n.get('params'))
        if k == 'compare': return 'data (%s %s %s)' % (n.get('var', '?'), n.get('op', '=='), dec(n.get('value', '?')))
        if k == 'var': return 'data VAR(%s)' % n.get('var', '?')
        if k == 'logic': return 'data %s/%d inputs' % (n['op'], n.get('inputs') or 1)
        return k
    order, seen = [], set()
    def walk(i):
        st = [i]
        while st:
            x = st.pop()
            if x in seen or x not in N: continue
            seen.add(x); order.append(x)
            o = out.get(x, {}); st.extend(o[p] for p in ['next', 'body', 'true'] + sorted((q for q in o if q[0] == 'c' and q[1:].isdigit()), key=lambda q: -int(q[1:])) if p in o)    # outputs c1.. first, then true, body, next
    walk('s')
    for n in G['nodes']:
        if n['id'] not in seen: order.append(n['id']); seen.add(n['id'])
    lines = []
    for i in order:
        n = N[i]; o = out.get(i, {}); k = n['kind']
        if k == 'branch': tail = ' -> true %s, false %s' % (o.get('true', '-'), o.get('next', '-'))
        elif k == 'loop': tail = ' -> body %s, done %s' % (o.get('body', '-'), o.get('next', '-'))
        elif k in ('random', 'cases', 'choice'):
            m = {'random': int(n.get('n', 2) or 0), 'cases': len(n.get('cases') or []), 'choice': len(n.get('answers') or [])}[k]
            tail = ' -> ' + ', '.join('c%d %s' % (i, o.get('c%d' % i, '-')) for i in range(1, m + 1)) + (', default %s' % o.get('next', '-') if k == 'cases' else '')
        else: tail = ' -> %s' % o['next'] if 'next' in o else ''
        ins = ''.join('  %s <- %s%s' % (pin, s, '' if sp == 'out' else '.' + sp) for pin, s, sp in data.get(i, []))
        lines.append('  %s: %s%s%s' % (i, what(n), tail, ins))
    return lines

def trigger(M, tid, max_lines=150):
    V = View(M); t = V.T.get(tid)
    if not t: raise ValueError('no trigger %s' % tid)
    p = t.get('pins') or {}
    on = [k for k in ('stop', 'until', 'started', 'finished', 'listening') if p.get(k)]
    L = ['trigger %s "%s" %s%s' % (tid, t['name'], fires(t), ('; pins on: ' + ', '.join(on)) if on else '')]
    L.append('listen <- ' + (V.srcs(V.into.get((tid, 'listen'), [])) or 'nothing (never runs)'))
    L.append('run_when = ' + (V.run_when(tid) or 'always'))
    st = [V.src(w) + (' [race]' if w.get('race') else '') for w in V.into.get((tid, 'stop'), [])]
    if st: L.append('stop <- ' + ', '.join(st))
    u = V.run_when(tid, 'until')
    if u: L.append('until = ' + u)
    outs = [w for w in V.outof.get(tid, []) if not w.get('race')]
    if outs:                                                           # grouped: pin -> target pin: names (xN when wired more than once)
        grp = collections.OrderedDict()
        for w in outs: grp.setdefault((w['from'][1], w['to'][1]), []).append(V.name(w['to'][0]) if w['to'][0] in V.T else w['to'][0])
        L.append('out: ' + '; '.join('%s -> %s: %s' % (a, b, ', '.join(k + (' x%d' % v if v > 1 else '') for k, v in collections.Counter(ns).items())) for (a, b), ns in grp.items()))
    kept = [n for n in M['tgraph']['nodes'] if n.get('owner') == tid and not V.outof.get(n['id'])]
    if kept: L.append('kept, unwired: ' + '; '.join(V.expr(n['id'], 'out') for n in kept))
    g = graph_lines(M, tid); L.append('graph (%d nodes):' % len(g))
    L += g[:max_lines] + (['  ... %d more lines (max_lines)' % (len(g) - max_lines)] if len(g) > max_lines else [])
    return '\n'.join(L)

def sig(name, e):
    ps = []
    for p in e.get('params') or []:
        ps.append('select[%s]' % '|'.join(p.get('choices') or []) if p['type'] == 'select' else p['type'] + ('#' if p.get('variable') else ''))
    return '%s(%s)' % (name, ', '.join(ps))
def find(entries, q='', sort=None, limit=40, category=None):
    q = (q or '').lower(); out = []
    for n, e in sorted(entries.items()):
        if sort and e.get('sort') != sort: continue
        if category and e.get('category') != category: continue
        if e.get('hidden') or e.get('category') == 'Hidden': continue
        if q and q not in (n + ' ' + e.get('title', '') + ' ' + e.get('text', '') + ' ' + e.get('category', '')).lower(): continue
        out.append('%s  %s · %s%s' % (sig(n, e), e.get('title', ''), e.get('category', ''), ' · untested' if e.get('untested') else ''))
    more = len(out) - limit
    return '\n'.join(out[:limit] + (['... %d more: narrow the search' % more] if more > 0 else [])) or 'nothing matches'
def entry(entries, name):
    e = entries.get(name)
    if not e: raise ValueError('no catalogue entry %s' % name)
    L = ['%s (%s) "%s" · %s%s' % (name, e['sort'], e.get('title', ''), e.get('category', ''), ' · UNTESTED: no stock script uses it in this kind of map' if e.get('untested') else ''),
         'text: ' + e.get('text', '')]
    import re
    labels = re.split(r'\[[^\]]*\]', e.get('text', ''))
    for i, p in enumerate(e.get('params') or []):
        lab = (labels[i] if i < len(labels) else '').strip(' ;,.:') or '-'
        L.append('  %d %s: %s%s%s%s' % (i, ' '.join(lab.split()[-4:]), p['type'], ' [%s]' % '|'.join(p['choices']) if p.get('choices') else '',
                                       ' (takes #variable)' if p.get('variable') else '', ('  e.g. ' + ', '.join(p['stock'][:5])) if p.get('stock') and p['type'] != 'select' else ''))
    if e.get('invertible'): L.append('NOT: flips its normal|invert parameter')
    if e.get('kind') == 'event': L.append('an event: true only at the moment it happens')
    return '\n'.join(L)
