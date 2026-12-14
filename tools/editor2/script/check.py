"""check.py - the script check (📄5.2g §8): runs live and before export; errors block export, notes do not.

  problems = check(model, catalogue, names=None)    # names: {'zone_name': set, 'building_name': set, 'decal_name': set, 'unit_name': set}
  -> [{level: 'error'|'note', trigger, node, text}]

Errors: a name the map lacks (when the map's names are given), a variable used but not declared or of the wrong type, an
expression that does not parse, a variable wired into a slot that takes none, Wait until inside a Loop, Side wins outside
Skirmish, a trigger name used twice, NOT on a condition the game cannot invert, Run when logic that cannot be written.
Notes: nothing on Listen (it never runs), a group used but never made, an unused variable, a watcher (◇), a new game global,
an untested entry (📄5.2g §12.11), a global-map entry in a Skirmish, a known crash."""
import re, collections
from script import swt, model
from script.compile import Compiler
from script.lower import PLAYER

RX_EXPR_OK = re.compile(r'^[\w\s.+\-*/%()<>=!&|"\'#,;]*$')
WORD = re.compile(r'"[^"]*"|\'[^\']*\'|[A-Za-z_]\w*')

def exprs_ok(e):
    """a light parse check: allowed characters, balanced brackets, no operator at either end"""
    if not RX_EXPR_OK.match(e): return 'unexpected character'
    d = 0
    for ch in re.sub(r'"[^"]*"', '', e):
        d += ch == '('; d -= ch == ')'
        if d < 0: return 'a ) without its ('
    if d: return 'a ( without its )'
    if re.search(r'^\s*(&&|\|\||[<>=!]=?)|(&&|\|\||[<>=!+*/-]=?)\s*$', e): return 'an operator with nothing on one side'
    return None

def check(M, cat, names=None):
    E = cat.get('entries', {}) if 'entries' in cat else cat
    gvars = {v['name']: v['type'] for v in cat.get('game_variables', [])} if 'entries' in cat else {}
    P = []; add = lambda lvl, t, n, txt: P.append(dict(level=lvl, trigger=t, node=n, text=txt))
    for p in model.validate(M, E): add('error', None, None, p)
    T = {t['id']: t for t in M['triggers']}
    for nm, k in collections.Counter(t['name'] for t in M['triggers']).items():
        if k > 1: add('note' if nm in (M.get('report') or {}).get('dup_names', []) else 'error', None, None,
                      'the trigger name %s is used %d times%s' % (nm, k, ' (as in the original script)' if nm in (M.get('report') or {}).get('dup_names', []) else ''))
    mvars = {v['name']: v for v in M.get('variables', [])}; used = set()
    stock_undeclared = set((M.get('report') or {}).get('undeclared', []))
    untested = collections.Counter()
    def var_use(tid, nid, name, want=None):
        used.add(name)
        if name.startswith('ed_') or name in ('true', 'false'): return
        t = mvars.get(name, {}).get('type') or gvars.get(name)
        if t is None and name.startswith('g_'): add('note', tid, nid, 'game variable %s is not in globalvariables.swt: it would be a new game global' % name); return
        if t is None:
            if name in stock_undeclared: add('note', tid, nid, 'variable %s is used but not declared (as in the original script)' % name)
            else: add('error', tid, nid, 'variable %s is used but not declared' % name)
        elif want and t not in want: add('error', tid, nid, 'variable %s is %s; this needs %s' % (name, t, ' or '.join(want)))
    def expr_use(tid, nid, e):
        bad = exprs_ok(e)
        if bad: add('error', tid, nid, 'expression %r does not parse: %s' % (e, bad)); return
        for w in WORD.findall(e):
            if w[0] in '"\'' or re.fullmatch(r'\d\w*', w): continue
            var_use(tid, nid, w)
    plays = M.get('plays_as', 'uprising')
    made_groups = set(names.get('group_name', ())) if names else set()
    group_uses = []
    def item_use(tid, nid, name, params):
        e = E.get(name) or {}; vals = [swt.value(p) for p in params]
        if e.get('untested') and plays != 'global_map': untested[(name, e.get('title', name))] += 1
        if e.get('category') == 'Global map' and plays == 'skirmish': add('note', tid, nid, '%s acts on the campaign map, which a Skirmish does not have' % e.get('title', name))
        if name == 'a_calculateTeamForceInZone': add('note', tid, nid, 'Count units in zone: known to crash with a zone made by Make zone (📄5.2f)')
        ps = e.get('params') or []
        for i, v in enumerate(vals):
            if i >= len(ps) or v == 'prm=?' or v == '': continue
            p = ps[i]; ty = p.get('type')
            if p.get('by') and p['by'].get('select') is not None and p['by']['select'] < len(vals): ty = p['by']['types'].get(vals[p['by']['select']], ty)
            if v.startswith('#'):
                if not p.get('variable'): add('error', tid, nid, '%s: parameter %d takes no variable' % (name, i + 1))
                var_use(tid, nid, v[1:], ('string',)); continue
            if ty == 'variable_name': var_use(tid, nid, v)
            elif ty == 'text' and p.get('subtype') == 'expression': expr_use(tid, nid, v)
            elif ty == 'group_name':
                if name in ('a_spawnUnitGroupToZone', 'a_setGroupNameByTag', 'a_changeUnitSysnameParams') or (name in ('a_setGroupName',) and i == 2) or (name == 'a_setUnitGroupInZone' and i == 2): made_groups.add(v)
                else: group_uses.append((tid, nid, v))
            elif names and ty in names and v not in names[ty] and ty in ('zone_name', 'building_name', 'decal_name', 'unit_name'):
                if not (ty == 'zone_name' and v in made_zones): add('error', tid, nid, '%s: %s %s is not on the map' % (e.get('title', name), ty.split('_')[0], v))
        if name == 'a_spawnUnitGroupToZone' and len(vals) > 1 and vals[1] not in ('', 'prm=?'): made_groups.add(vals[1])
    made_zones = set()
    for G in M['graphs'].values():
        for n in G.get('nodes', []):
            if n.get('action') == 'a_makeZone' and n.get('params'): made_zones.add(swt.value(n['params'][0]))
    # Trigger Graph
    listen = {w['to'][0] for w in M['tgraph']['wires'] if w['to'][1] == 'listen'}
    for t in M['triggers']:
        if t['id'] not in listen: add('note', t['id'], None, '%s: nothing on Listen: it never runs' % t['name'])
    for n in M['tgraph']['nodes']:
        if n['kind'] == 'condition':
            item_use(n.get('owner'), n['id'], n['cond'], n['params'])
            if n['cond'] == 'c_variableOperations' and n['params']: var_use(n.get('owner'), n['id'], swt.value(n['params'][0]))
    for w in M['tgraph']['wires']:                         # NOT on something the game cannot invert
        a = next((x for x in M['tgraph']['nodes'] if x['id'] == w['to'][0] and x['kind'] == 'logic' and x['op'] in ('NOT', 'NAND', 'NOR', 'XOR', 'XNOR')), None)
        src = next((x for x in M['tgraph']['nodes'] if x['id'] == w['from'][0] and x['kind'] in ('condition', 'pulse')), None)
        if a and src:
            e = E.get(src.get('cond', 'c_triggerTimeOut')) or {}
            if e.get('not') == 'refuse' or src['kind'] == 'pulse': add('error', src.get('owner'), src['id'], 'NOT on %s: the game cannot write its opposite%s' % (e.get('title', src.get('cond', 'Pulse')), ' (an event: true only at the moment it happens)' if e.get('kind') == 'event' else ''))
    # trigger graphs
    for tid, G in M['graphs'].items():
        if G.get('raw'): continue
        N = {n['id']: n for n in G['nodes']}; out = collections.defaultdict(list)
        for x in G.get('exec', []): out[x['from'][0]].append((x['from'][1], x['to']))
        for n in G['nodes']:
            k = n['kind']
            if k == 'action':
                item_use(tid, n['id'], n['action'], n['params'])
                if n.get('player') and n['action'] not in PLAYER: add('error', tid, n['id'], '%s has no multiplayer form: For player cannot be set' % (E.get(n['action']) or {}).get('title', n['action']))
            elif k == 'branch' and n.get('test'): item_use(tid, n['id'], n['test'], list(n['params']) + ['L'])
            elif k == 'set':
                var_use(tid, n['id'], n['var'])
                if n.get('expr'): expr_use(tid, n['id'], n['expr'])
            elif k == 'compare': var_use(tid, n['id'], n['var'])
            elif k == 'objective':
                if not n.get('name'): add('error', tid, n['id'], 'Objective: no %s named to show it on' % (n.get('target') or 'zone'))
                elif (n.get('target') or 'zone') == 'zone': item_use(tid, n['id'], 'a_setIcon', ['prm=?', 'show', 'zone', n['name']])
                if n.get('mode') != 'hide' and not n.get('key'): add('note', tid, n['id'], 'Objective: no objective text picked (only the marker shows)')
            elif k == 'random':
                if n.get('var'): var_use(tid, n['id'], n['var'], ('int',))
                if not 1 <= int(n.get('n') or 0) <= 20: add('error', tid, n['id'], 'Random: 1 to 20 outcomes')
            elif k == 'cases':
                if not n.get('var'): add('error', tid, n['id'], 'Switch: no variable picked')
                else: var_use(tid, n['id'], n['var'])
                if not n.get('cases'): add('note', tid, n['id'], 'Switch: no cases, only Default runs')
            elif k == 'choice':
                if not n.get('dialog') or not [a for a in n.get('answers') or [] if a]: add('error', tid, n['id'], 'Choice: needs its dialog and at least one answer')
                if plays == 'skirmish': add('note', tid, n['id'], 'Choice: the stock battles use dialog answers in campaign and Uprising battles only; untested in a Skirmish')
            elif k == 'sidewins' and plays != 'skirmish': add('error', tid, n['id'], 'Side wins is for Skirmish missions; use Victory or Defeat here')
            elif k == 'loop':
                seen = set(); st = [b for p, b in out[n['id']] if p == 'body']
                while st:
                    x = st.pop()
                    if x in seen or x == n['id']: continue
                    seen.add(x)
                    if N.get(x, {}).get('kind') == 'waituntil': add('error', tid, x, 'Wait until inside a Loop cannot be written (📄5.2h §5, 4)')
                    st += [b for _, b in out[x]]
    for (name, title), k in sorted(untested.items()):
        add('note', None, None, '%s (%s), used %d time%s: no stock battle uses it; it may not work (Untested)' % (title, name, k, '' if k == 1 else 's'))
    for tid, nid, g in group_uses if names else []:
        if g not in made_groups: add('note', tid, nid, 'group %s is used but nothing makes it (no spawn, set-group or unit stamp names it)' % g)
    for v in M.get('variables', []):
        if v['name'] not in used: add('note', None, None, 'variable %s is never used' % v['name'])
        if v.get('scope') == 'game': add('note', None, None, 'game variable %s is new: two map mods adding globals overwrite each other\'s globalvariables.swt unless the Mod Manager merges it (📄5.3f)' % v['name'])
    try:
        C = Compiler(M, E); C.run()
        for x in C.notes: add('note', None, None, x)
    except Exception as ex: add('error', None, None, 'cannot be written: %s' % ex)
    return P
