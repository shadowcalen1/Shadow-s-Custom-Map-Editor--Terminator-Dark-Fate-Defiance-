"""swt.py - read and write the game's trigger scripts (.swt) without loss, and resolve a trigger's jumps into a graph
(📄5.2g §9 phase 1; the language: 📄2j; grown from Tools/gamedata/swt_graph_probe.py).

parse(text) -> Script; write(Script) -> text. A stock script parses and writes back byte for byte (tests/test_swt.py).
Parameter values are kept as written in the file (XML-escaped); value() and esc() convert.
flow(acts) resolves labels and jumps: nodes (the actions that are not labels) and, per node, (next, jump) indexes.
"""
import re, html

BRANCH = ('a_gotoIf', 'a_gotoIfObjectIn', 'a_gotoIfObjectAlive')      # the label is the last parameter
WIRING = ('a_label', 'a_gotoLabel', 'a_endTrigger')
RX_T = re.compile(r'<Trigger ([^>]*)>(.*?)</Trigger>\n?', re.S)
RX_I = re.compile(r'<(Action|Condition) ([^>]*)><Name>(.*?)</Name>\n?(.*?)</\1>\n?', re.S)
RX_V = re.compile(r'<Variable ([^>]*?)\s*/>')
RX_A = re.compile(r'(\w+)="([^"]*)"')

def value(raw): return html.unescape(raw)

def decode(b):
    """file bytes -> text. The game's files are UTF-8; two stock scripts hold stray single-byte Cyrillic letters in names
    (1st_mission, dlc3_4th_mission), kept as surrogate escapes so they write back unchanged."""
    return b.decode('utf-8', 'surrogateescape')
def encode(text): return text.encode('utf-8', 'surrogateescape')
def read(path):
    with open(path, 'rb') as f: return parse(decode(f.read()))
def save(path, s):
    with open(path, 'wb') as f: f.write(encode(write(s)))
def esc(v): return v.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')

class Item:
    """one <Action> or <Condition>: kind, attrs [(key, value)] in file order, name, params (raw text)"""
    __slots__ = ('kind', 'attrs', 'name', 'params')
    def __init__(self, kind, name, params=(), guid='0', disabled='0', attrs=None):
        self.kind, self.name, self.params = kind, name, list(params)
        self.attrs = attrs if attrs is not None else [('guid', str(guid)), ('disabled', str(disabled))]
    def get(self, k, d=None): return next((v for a, v in self.attrs if a == k), d)
    def set(self, k, v):
        for i, (a, _) in enumerate(self.attrs):
            if a == k: self.attrs[i] = (k, v); return
        self.attrs.append((k, v))
    guid = property(lambda s: s.get('guid'))
    disabled = property(lambda s: s.get('disabled') == '1')
    def values(self): return [value(p) for p in self.params]
    def __repr__(self): return '<%s %s %s>' % (self.kind, self.name, self.params)

class Trigger:
    """attrs [(key, value)] in file order (any, active, cutsceneActive, guid, and anything else kept), name, exec (text or
    None when the file has no ExecNumber), items in file order (conditions, then actions in every stock script)"""
    __slots__ = ('attrs', 'name', 'exec', 'items')
    def __init__(self, name, attrs, exec_='1', items=()):
        self.name, self.attrs, self.exec, self.items = name, attrs, exec_, list(items)
    def get(self, k, d=None): return next((v for a, v in self.attrs if a == k), d)
    def set(self, k, v):
        for i, (a, _) in enumerate(self.attrs):
            if a == k: self.attrs[i] = (k, v); return
        self.attrs.append((k, v))
    guid = property(lambda s: s.get('guid'))
    conds = property(lambda s: [i for i in s.items if i.kind == 'Condition'])
    acts = property(lambda s: [i for i in s.items if i.kind == 'Action'])

class Script:
    """variables [{name, type, default, attrs}], triggers; head/tail keep any text the writer would not reproduce"""
    def __init__(self, variables=(), triggers=(), head=None, tail='</Root>\n'):
        self.variables, self.triggers, self.head, self.tail = list(variables), list(triggers), head, tail
    def trigger(self, guid): return next((t for t in self.triggers if t.guid == str(guid)), None)
    def max_guid(self):
        g = [int(t.guid) for t in self.triggers if (t.guid or '').lstrip('-').isdigit()]
        g += [int(i.guid) for t in self.triggers for i in t.items if (i.guid or '').lstrip('-').isdigit()]
        return max(g + [0])

def parse(text):
    if text.startswith('﻿'): text = text[1:]
    first = text.find('<Trigger ')
    head = text if first < 0 else text[:first]
    variables = []
    for m in RX_V.finditer(head):
        at = RX_A.findall(m.group(1)); d = dict(at)
        variables.append(dict(name=d.get('name', ''), type=d.get('type', ''), default=value(d.get('default', '')), attrs=at))
    triggers = []; pos = first if first >= 0 else len(text)
    for m in RX_T.finditer(text, pos):
        if m.start() != pos: raise ValueError('unexpected text before a trigger at %d: %r' % (pos, text[pos:m.start()][:60]))
        body = m.group(2)
        nm = re.match(r'<Name>(.*?)</Name>\n?', body, re.S)
        if not nm: raise ValueError('trigger without a name at %d' % m.start())
        rest = body[nm.end():]
        ex = re.match(r'<ExecNumber>(.*?)</ExecNumber>\n?', rest)
        if ex: rest = rest[ex.end():]
        items = []; ip = 0
        for im in RX_I.finditer(rest):
            if im.start() != ip: raise ValueError('unexpected text in trigger %s: %r' % (nm.group(1), rest[ip:im.start()][:60]))
            items.append(Item(im.group(1), im.group(3), re.findall(r'<Param>(.*?)</Param>', im.group(4), re.S), attrs=RX_A.findall(im.group(2))))
            ip = im.end()
        if rest[ip:].strip(): raise ValueError('unexpected text at the end of trigger %s: %r' % (nm.group(1), rest[ip:][:60]))
        triggers.append(Trigger(nm.group(1), RX_A.findall(m.group(1)), ex.group(1) if ex else None, items))
        pos = m.end()
    s = Script(variables, triggers, head, text[pos:])
    if write_head(s) == head: s.head = None                       # the head is the standard one: rebuilt from variables
    return s

def write_head(s):
    return '<Root>\n' + ''.join('<Variable %s />\n' % ' '.join('%s="%s"' % kv for kv in v.get('attrs') or
                                 [('name', v['name']), ('type', v['type']), ('default', esc(str(v['default'])))]) for v in s.variables)

def write_item(i):
    return '<%s %s><Name>%s</Name>\n%s</%s>\n' % (i.kind, ' '.join('%s="%s"' % kv for kv in i.attrs), i.name,
                                                   ''.join('<Param>%s</Param>\n' % p for p in i.params), i.kind)

def write_trigger(t):
    return '<Trigger %s><Name>%s</Name>\n%s%s</Trigger>\n' % (' '.join('%s="%s"' % kv for kv in t.attrs), t.name,
            '' if t.exec is None else '<ExecNumber>%s</ExecNumber>\n' % t.exec, ''.join(write_item(i) for i in t.items))

def write(s):
    return (s.head if s.head is not None else write_head(s)) + ''.join(write_trigger(t) for t in s.triggers) + s.tail

# ---------- control flow ----------
def flow(acts):
    """acts: a trigger's actions. Returns (nodes, edges, labels, issues): nodes = the actions that are not enabled labels, in
    order; edges[i] = (next, jump), each a node index, None (the run ends) or 'MISSING' (a jump to a label that does not exist:
    the game ends the run there, 📄2j). An enabled a_endTrigger has next None; an enabled a_gotoLabel has next = its target.
    A label resolves to the node after it; the first of two labels with one name counts. A disabled action is a plain step."""
    labels = {}; nodes = []; pending = []; issues = []
    for a in acts:
        if a.name == 'a_label' and not a.disabled:
            lb = value(a.params[0]) if a.params else ''
            if lb in labels or lb in pending: issues.append(('dup_label', lb)); continue
            pending.append(lb)
        else:
            for lb in pending: labels[lb] = len(nodes)
            pending = []; nodes.append(a)
    for lb in pending: labels[lb] = None
    edges = []
    for i, a in enumerate(nodes):
        nxt = i + 1 if i + 1 < len(nodes) else None
        if a.disabled: edges.append((nxt, None)); continue
        if a.name == 'a_endTrigger': edges.append((None, None))
        elif a.name == 'a_gotoLabel':
            lb = value(a.params[0]) if a.params else ''
            if lb not in labels: issues.append(('missing_label', lb))
            edges.append((labels.get(lb, 'MISSING'), None))
        elif a.name in BRANCH:
            lb = value(a.params[-1]) if a.params else ''
            if lb not in labels: issues.append(('missing_label', lb))
            edges.append((nxt, labels.get(lb, 'MISSING')))
        else: edges.append((nxt, None))
    return nodes, edges, labels, issues

def is_wire(a): return a.name in ('a_gotoLabel', 'a_endTrigger') and not a.disabled

def collapse(nodes, edges):
    """edges with plain jumps and ends followed through, so the layout of jumps does not matter. 'LOOP' = a jump cycle."""
    def follow(j):
        seen = set()
        while j not in (None, 'MISSING') and is_wire(nodes[j]):
            if nodes[j].name == 'a_endTrigger': return None
            if j in seen: return 'LOOP'
            seen.add(j); j = edges[j][0]
        return j
    return [(follow(n), follow(j)) for n, j in edges]

def entry(nodes, edges):
    """the first real node a run reaches (a leading jump is followed), or None"""
    if not nodes: return None
    return collapse(nodes, edges)[0][0] if is_wire(nodes[0]) else 0

def signature(acts):
    """a trigger's actions in a layout-free form (📄5.2i §6): the entry node, then per node (guid, name, parameters except a
    jump's label, disabled, next, jump) with plain jumps and ends followed through. Two action lists with one signature run
    the same way."""
    nodes, edges, _, _ = flow(acts); ce = collapse(nodes, edges)
    g = lambda j: j if j in (None, 'MISSING', 'LOOP') else nodes[j].guid
    out = []
    for a, (n, j) in zip(nodes, ce):
        if is_wire(a): continue
        ps = a.params[:-1] if (a.name in BRANCH and not a.disabled) else a.params
        out.append((a.guid, a.name, tuple(ps), a.disabled, g(n), g(j)))
    e = entry(nodes, edges)
    return (g(e) if e is not None else None, sorted(out, key=str))

def cond_signature(conds):
    import collections
    return collections.Counter((c.name, tuple(c.params), c.disabled) for c in conds)
