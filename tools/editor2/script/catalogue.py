"""catalogue.py - the script editor's catalogue, built from the user's own game files (📄5.2j §1-3; a job like units.py).

  python -m script.catalogue build <game dir> <out dir> [lang]     # writes <out>/catalogue.json (the editor: cache/script/)

Nothing from the game ships with the editor. Read through gamepak (base archives, then each DLC's own, later winning):
  localization/<lang>/*.pak and dlc/*/localization/<lang>/*.pak  locale/trigger_actions.xml, trigger_conditions.xml (sheet:
      sysname, text): the actions and conditions with their typed placeholders; fallback: the root copies (Russian)
  spawns/*.swt of base and every DLC                     the stock scripts: usage index (counts per mode, values per slot,
      variable-capable slots) and the list the round-trip test and templates use
  locale/messages.xml, tasks.xml, dialogs.xml            stock text keys with an English preview
  scripts/species/forces.xml, reinforcements.xml, ammunition.xml, console_messages.xml, airstrikes.xml, inventory_items.xml,
      scripts/themes.xml, scripts/difficulty_modes.xml, textures/ui/pictures/trigger_pic/*   picker lists
  spawns/globalvariables.swt                             the game variables (g_*)
The editor's own metadata (titles, categories, latent, kinds, ...: tools/data/script_meta.json, 📄5.2j §2) is merged in.
"""
import os, re, sys, json, glob, zipfile, html, collections, time
HERE = os.path.dirname(os.path.abspath(__file__)); ED = os.path.dirname(HERE); sys.path.insert(0, ED)
import gamepak
from units import sheets, table
from script import swt

META = os.path.join(ED, '..', 'data', 'script_meta.json')
SKIRMISH = re.compile(r'(1vs1|2vs2|2vs1|3vs3|4vs4|scavenger|coop|skirmish)', re.I)
RX_PH = re.compile(r'\[([^\]]*)\]')

def placeholders(text):
    """the game's sentence -> its parameters in order: {type, choices?} ([select:a,b] -> select with choices)"""
    out = []
    for raw in RX_PH.findall(text or ''):
        m = re.match(r'\s*select\s*:\s*(.*)$', raw, re.S)
        if m: out.append(dict(type='select', choices=[c.strip() for c in re.split(r'[,/]', m.group(1)) if c.strip()]))
        else: out.append(dict(type=re.sub(r'\W.*$', '', raw.strip()) or 'text'))
    return out

def family(source, name):
    """the kind of game a stock script belongs to: sector (an Uprising sector battle), skirmish, campaign, global_map, menu"""
    b = name.lower()
    if b.startswith('global_map'): return 'global_map'
    if b.startswith('main_menu'): return 'menu'
    if source == 'Resistance': return 'sector'
    if SKIRMISH.search(b): return 'skirmish'
    return 'campaign'

class Src:
    """the game's archives, kept per source so DLC files that share a name with base ones stay apart"""
    def __init__(self, game):
        self.game = game; self.base = gamepak._index(game)
        self.dlc = {d: gamepak._index(game, d, own_only=True) for d in gamepak.dlcs(game)}
        self.all = dict(self.base)
        for ix in self.dlc.values(): self.all.update(ix)
    def read(self, path, ix=None):
        e = (ix or self.all).get(path.lower()); return gamepak._read(e) if e else None
    def locale_paks(self, lang):
        """[(source, pak path)]: base language paks, then each DLC's (name order, later winning)"""
        out = [('base', p) for p in sorted(glob.glob(os.path.join(self.game, 'localization', lang, '*.pak')))]
        for d in sorted(self.dlc): out += [(d, p) for p in sorted(glob.glob(os.path.join(self.game, 'dlc', d, 'localization', lang, '*.pak')))]
        return out

def locale_files(S, lang, names):
    """{(source, table): text} for locale/<table>.xml in the language paks"""
    out = {}
    for src, p in S.locale_paks(lang):
        try:
            with zipfile.ZipFile(p) as z:
                z.setpassword(gamepak.PASSWORD)
                for i in z.infolist():
                    m = re.match(r'locale/(\w+)\.xml$', i.filename)
                    if m and m.group(1) in names: out[(src, m.group(1))] = z.read(i).decode('utf-8', 'replace')
        except (zipfile.BadZipFile, OSError): continue
    return out

def rows(x):
    """the first sheet's rows as lists (header first)"""
    sh = sheets(x); return next(iter(sh.values())) if sh else []

def entries(S, lang, report):
    """{sysname: {sort (action or condition), text, params, source}}: the language's texts (base, then DLC copies adding entries), root as fallback"""
    out = {}
    def take(x, kind, src, fallback=False):
        r = rows(x); h = [c.strip().lower() for c in (r[0] if r else [])]
        if 'sysname' not in h or 'text' not in h: return
        si, ti = h.index('sysname'), h.index('text')
        for row in r[1:]:
            if len(row) <= max(si, ti): continue
            k = row[si].strip(); t = row[ti].strip()
            if not k or k.startswith('#') or not t: continue
            if k in out and (fallback or out[k]['source'] == 'base'): continue
            out[k] = dict(sort=kind, text=t, params=placeholders(t), source=src, lang='ru' if fallback else lang)
    files = locale_files(S, lang, ('trigger_actions', 'trigger_conditions'))
    for (src, tb), x in sorted(files.items(), key=lambda kv: kv[0][0] != 'base'):
        take(x, 'action' if tb == 'trigger_actions' else 'condition', src)
    for tb, kind in (('trigger_actions', 'action'), ('trigger_conditions', 'condition')):
        b = S.read('locale/%s.xml' % tb, S.base)
        if b: take(b.decode('utf-8', 'replace'), kind, 'base', fallback=True)
    report['texts'] = len(files)
    return out

def stock_scripts(S):
    """[(source, name, family, Script)] for every stock spawns/*.swt but globalvariables"""
    out = []
    for src, ix in [('base', S.base)] + sorted(S.dlc.items()):
        for k, e in sorted(ix.items()):
            m = re.match(r'spawns/([^/]+)\.swt$', k)
            if not m or m.group(1) == 'globalvariables': continue
            name = os.path.basename(e[1])[:-4]
            try: out.append((src, name, family(src, name), swt.parse(swt.decode(gamepak._read(e)))))
            except Exception as ex: print('skipped', src, name, ex)
    return out

def usage(scripts):
    """per sysname: uses per family; per (sysname, slot): the commonest values; the slots stock fills with #variables"""
    uses = collections.defaultdict(collections.Counter); vals = collections.defaultdict(collections.Counter); var_slots = set()
    for src, name, fam, s in scripts:
        for t in s.triggers:
            for it in t.items:
                uses[it.name][fam] += 1
                for i, p in enumerate(it.params):
                    v = swt.value(p)
                    if v.startswith('#') and re.fullmatch(r'#\w+', v): var_slots.add((it.name, i))
                    elif p != 'prm=?' and len(v) <= 80: vals[(it.name, i)][v] += 1
    return uses, vals, var_slots

def text_tables(S, lang):
    """stock keys: messages {key: [[speaker, text], ...]} (sysname key$n), tasks {key: text}, dialogs {key: [speaker, text]}"""
    files = locale_files(S, lang, ('messages', 'tasks', 'dialogs')); out = dict(messages={}, tasks={}, dialogs={})
    for (src, tb), x in sorted(files.items(), key=lambda kv: kv[0][0] != 'base'):
        r = rows(x); h = [c.strip().lower() for c in (r[0] if r else [])]
        col = lambda row, n: row[h.index(n)].strip() if n in h and h.index(n) < len(row) else ''
        for row in r[1:]:
            k = col(row, 'sysname')
            if not k or k.startswith('#'): continue
            if tb == 'messages':
                key = k.split('$')[0]; out['messages'].setdefault(key, []).append([col(row, 'name'), col(row, 'content')[:200]])
            elif tb == 'tasks': out['tasks'].setdefault(k, col(row, 'content')[:200])
            else: out['dialogs'].setdefault(k, [col(row, 'name'), col(row, 'content')[:200]])
    return out

def game_tables(S):
    def keys(path):
        b = S.read(path)
        return sorted(table(b.decode('utf-8', 'replace'))) if b else []
    icons = sorted({re.sub(r'\.\w+$', '', k[len('textures/'):]) for k in S.all if k.startswith('textures/ui/pictures/trigger_pic/')})
    return dict(teams=keys('scripts/species/forces.xml'), reinforcements=keys('scripts/species/reinforcements.xml'),
                ammunition=keys('scripts/species/ammunition.xml'), console_messages=keys('scripts/species/console_messages.xml'),
                airstrikes=keys('scripts/species/airstrikes.xml'), items=keys('scripts/species/inventory_items.xml'),
                themes=keys('scripts/themes.xml'), difficulty_modes=keys('scripts/difficulty_modes.xml'), icons=icons)

def load_meta(path=META):
    try: return json.load(open(path, encoding='utf-8'))
    except FileNotFoundError: return dict(entries={})

def build(game, out_dir, lang='en'):
    t0 = time.time(); report = {}
    S = Src(game)
    E = entries(S, lang, report)
    scripts = stock_scripts(S)
    uses, vals, var_slots = usage(scripts)
    meta = load_meta(); M = meta.get('entries', {})
    for name in uses:                                  # names the scripts use that no text table has: kept, untyped
        if name not in E: E[name] = dict(sort='condition' if name.startswith('c_') else 'action', text='', params=[], source='scripts', lang=None)
    battle = ('sector', 'skirmish', 'campaign')
    for k, e in E.items():
        u = uses.get(k, {})
        e['uses'] = dict(u); e['modes'] = [f for f in battle if u.get(f)]
        e['untested'] = not e['modes']                 # no stock battle uses it (📄5.2g §12.11)
        e['campaign_only'] = e['modes'] == ['campaign']
        for i, p in enumerate(e['params']):
            v = vals.get((k, i))
            if v: p['stock'] = [x for x, _ in v.most_common(12)]
            if (k, i) in var_slots: p['variable'] = True
        if e['sort'] == 'condition':
            e['invertible'] = any(p['type'] == 'select' and p.get('choices') == ['normal', 'invert'] for p in e['params'])
        m = M.get(k, {})
        for f, v in m.items():
            if f == 'params':
                for i, pm in v.items():
                    if int(i) < len(e['params']): e['params'][int(i)].update(pm)
            else: e[f] = v
        if e['sort'] == 'condition' and e.get('not') == 'param' and not e.get('invertible'): e['not'] = 'refuse'
        e.setdefault('title', k); e.setdefault('category', 'Other')
    game_vars = []; seen = set()                       # each DLC has its own globalvariables.swt: all of them, base first
    for src, ix in [('base', S.base)] + sorted(S.dlc.items()):
        gv = S.read('spawns/globalvariables.swt', ix)
        for v in (swt.parse(swt.decode(gv)).variables if gv else []):
            if v['name'] not in seen: seen.add(v['name']); game_vars.append(dict(v, source=src))
    cat = dict(version=1, made=time.strftime('%Y-%m-%d %H:%M'), lang=lang, game=game, entries=dict(sorted(E.items())),
               stock=[dict(source=src, name=n, family=f, triggers=len(s.triggers)) for src, n, f, s in scripts],
               game_variables=[dict(name=v['name'], type=v['type'], default=v['default'], source=v['source']) for v in game_vars],
               text=text_tables(S, lang), tables=game_tables(S), hud_variables=meta.get('hud_variables', []))
    os.makedirs(out_dir, exist_ok=True); f = os.path.join(out_dir, 'catalogue.json')
    json.dump(cat, open(f + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(f + '.tmp', f)
    print('catalogue: %d entries (%d untested), %d stock scripts, %d game variables, %.1f s -> %s' % (
        len(E), sum(e['untested'] for e in E.values()), len(scripts), len(game_vars), time.time() - t0, f))
    return cat

if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == 'build': build(sys.argv[2], sys.argv[3], *(sys.argv[4:5] or ['en']))
    else: print(__doc__)
