"""Independent check of a migrated section against its v1 source. Shares no code with convert.py.
Usage: check.py V1.yaml V2.yaml  -> prints a JSON verdict.
       check.py --refs BOOK_DIR [REVIEWED.yaml]  -> the book-wide reference sweep (see refs() below);
       exits 1 while any error or unreviewed topic finding remains."""
import sys, re, json, yaml, difflib

ORDER = ['title','updated','version','authors','tags','section_info','lead','overview','learning_objectives',
         'prerequisites','prose_content','reference_materials','deliverables','artifacts','exercises',
         'common_mistakes','section_summary','next','connections']
BLOCK_TYPES = {'heading','prose','lead','list','definition','fields','table','quote','callout','code','figure',
               'steps','comparison','divider','toc','footnotes'}
V1_CODE_KEYS = {'code'}
STRUCTURAL = {'type','lang','variant','style','id','kind','target'}
STOP = {'a','an','the','and','or','of','in','on','at','to','for','vs','via'}
def label(k):
    w = str(k).replace('_', ' ').split()
    return ' '.join(x.capitalize() if i == 0 or x not in STOP else x for i, x in enumerate(w))

# Chapters 1-2 (family F): a marker line is also an item when the line before it ended where the author broke
# it - the marker line's first word would have fitted on it at the file's wrap width (the 97th percentile of the
# lengths of the lines of its multi-line strings), less a margin of 8.
F_WIDTH = [0]

def norm_v1(t):
    t = unq(t)
    t = re.sub(r'(?<=[A-Za-z0-9])-\n[ \t]*(?=[A-Za-z0-9])', '-', t)
    # Profile rule: a marker line is a list item only at the top of a paragraph, after a line ending
    # in ':', or after another item (or an indented continuation of one). Items' markers -> one token.
    M = re.compile(r'^([ \t]{0,4})(?:[-*•]|\d+[.)]|[a-z][.)])[ \t]+')
    out = []
    for para in re.split(r'(\n[ \t]*\n)', t):
        if re.fullmatch(r'\n[ \t]*\n', para): out.append(para); continue
        lines = para.split('\n'); prev = None; res = []
        for i, l in enumerate(lines):
            is_item = bool(M.match(l)) and (i == 0 or prev in ('item', 'cont') or lines[i-1].rstrip().endswith(':')
                                             or (F_WIDTH[0] and not lines[i-1].endswith(' ')
                                                 and len(lines[i-1].rstrip()) + 1 + len(l.split()[0]) <= F_WIDTH[0] - 8))
            if is_item: res.append(M.sub(' \u2022 ', l)); prev = 'item'
            else:
                prev = 'cont' if (prev in ('item', 'cont') and l[:1] in (' ', '\t')) else ('text' if l.strip() else prev)
                res.append(l)
        out.append('\n'.join(res))
    return ''.join(out)

def unq(t):
    """A doubled apostrophe is one apostrophe, except prime marks: f''(x) is a second derivative (2.05)."""
    return re.sub(r"(?<![\w'])([A-Za-z])''(?=\()", "\\1\ue000", t).replace("''", "'").replace("\ue000", "''")

class Words(list):
    """A v1 text already reduced to the word tokens the profile maps it to (YAML written as text)."""

# Profile map, restated (owner decision on chapters 5-6): inside a section_content subsection body, YAML
# written as text -- a run of paragraphs at the margin that reads as one mapping, an indented mapping
# (after an optional prose lead-in ending in ':'), indented sibling entries -- becomes headings, prose,
# lists and fields. Keys become profile-derived headings and labels, so only the values remain, in
# order; a Sigma rule (logsource + detection) stays a code block.
_KEY = re.compile(r'^[a-z_][a-z0-9_]*:(\s|$)')
_TOPKEY = re.compile(r'^(- |[A-Za-z_][\w.|-]*:( |$))')

def _ymap(text):
    try: m = yaml.load(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError: return None
    if not (isinstance(m, dict) and m and not ({'logsource', 'detection'} <= set(m))): return None
    vals = ' '.join(' '.join(str(x).split()) for x in _flat_values(m))
    for l in text.split('\n'):          # a YAML comment the values do not carry: it stays code, as written,
        c = re.search(r'(?:^|\s)(#.*)$', l)   # unless the text is a flat configuration (below)
        if c and ' '.join(c.group(1).split()) not in vals: return _config_with_comments(text)
    return m

def _config_with_comments(text):
    """Profile map, restated (chapter 4, 4.06): lines "name: value  # comment" with snake_case names, at least
    one comment, no nesting -> fields whose label is the name as written and whose value is the value as
    written, a dash, and the comment. Returns {name: shown value}, or None (the text stays code)."""
    out = {}
    for l in text.split('\n'):
        if not l.strip(): continue
        k, sep, rest = l.partition(':')
        if not sep or not re.fullmatch(r'[a-z_][a-z0-9_]*', k) or not rest[:1] in (' ', '\t') or k in out: return None
        val, hs, com = rest.strip().partition(' #')
        val = val.strip()
        if not val or val.startswith('#'): return None
        out[k] = f"{val} \u2014 {com.strip().lstrip('#').strip()}" if hs and com.strip().lstrip('#').strip() else val
    return out if out and any('\u2014' in v for v in out.values()) else None

def _folds_lines(text):
    """Chapter 4 (family D): the text is lines of "Label: value", not YAML, when a value under a label (not a
    snake_case key) continues on a line whose first word would have fitted on the line before (separate
    items, not wrapped prose) or is a quotation over more than one line. Those lines stay text, labels
    and quotation marks included."""
    try: node = yaml.compose(text)
    except yaml.YAMLError: return False
    rows = text.split('\n')
    stack = [(node, None)]
    while stack:
        n, lab = stack.pop()
        if isinstance(n, yaml.MappingNode):
            stack += [(v, getattr(k, 'value', None)) for k, v in n.value]; continue
        if isinstance(n, yaml.SequenceNode): stack += [(v, lab) for v in n.value]; continue
        if n.start_mark.line == n.end_mark.line: continue
        if lab is None or re.fullmatch(r'[a-z_][a-z0-9_]*', str(lab)): continue     # a YAML key, not a label
        if n.style in ('"', "'"): return True
        if n.style: continue
        seg = [r.strip() for r in rows[n.start_mark.line:n.end_mark.line + 1]]
        seg = [r for r in seg if r]
        w = max(map(len, seg))
        for a, b in zip(seg, seg[1:]):
            if len(a) + 1 + len(b.split()[0]) <= w: return True
    return False

def _flat_values(v):
    if isinstance(v, dict): return [y for x in v.values() for y in _flat_values(x)]
    if isinstance(v, list): return [y for x in v for y in _flat_values(x)]
    return [] if v is None else [v]

def _yvalues(v):
    out = []
    if isinstance(v, dict):
        recs = None
        for x in v.values(): out += _yvalues(x)
    elif isinstance(v, list):
        for x in v:
            if isinstance(x, str): out.append('\u2022'); out += _ytext(x)
            elif isinstance(x, dict):
                k0 = next((k for k in ('title', 'name', 'id') if isinstance(x.get(k), str)), None)
                flat = k0 and all(isinstance(y, str) or (isinstance(y, list) and all(isinstance(z, str) for z in y)) for y in x.values())
                if flat:      # a record: its title/name/id is the fields subject, shown first
                    out += _ytext(x[k0]); out += _yvalues({k: y for k, y in x.items() if k != k0})
                else: out += _yvalues(x)
            else: out += words(str(x))
    elif isinstance(v, str): out += _ytext(v)
    elif v is not None: out += words(str(v))
    return out

def _ytext(t):
    """Words of a text in a subsection body, YAML written as text reduced to its values."""
    paras = [p for p in re.split(r'\n[ \t]*\n', t.strip('\n'))]
    out, i = [], 0
    while i < len(paras):
        p = paras[i]
        if _KEY.match(p):                                          # a run at the margin
            got = None
            for j in range(i + 1, len(paras) + 1):
                if j > i + 1 and not (paras[j - 1][:1] in (' ', '\t') or _KEY.match(paras[j - 1])): break
                m = _ymap('\n\n'.join(paras[i:j]))
                if m is not None and FAMILY_D[0] and _folds_lines('\n\n'.join(paras[i:j])): m = None
                if m is not None and (j > i + 1 or re.match(r'[a-z_][a-z0-9_]*:[ \t]*\n[ \t]', p)): got = (j, m)
            if got: out += _yvalues(got[1]); i = got[0]; continue
        lines = p.split('\n')
        first = next((n for n, l in enumerate(lines) if l[:1] in (' ', '\t')), None)
        lead_items = first and any(re.match(r'^( {0,4})([-*•]|\d+[.)]|[a-z][.)])\s+', l) for l in lines[:first])
        if first is not None and not lead_items and all(l[:1] in (' ', '\t') or not l.strip() for l in lines[first:]) \
                and (first == 0 or lines[first - 1].rstrip().endswith(':')):
            body = [l for l in lines[first:] if l.strip()]
            ind = min(len(l) - len(l.lstrip()) for l in body)
            ded = '\n'.join(l[ind:] for l in lines[first:])
            top = [l for l in ded.split('\n') if l.strip() and l[:1] not in (' ', '\t')]
            m = _ymap(ded) if len(body) >= 2 and top and all(_TOPKEY.match(l) for l in top) else None
            if m is None and FAMILY_D[0] and len(body) > len(top) and top and all(re.fullmatch(r'[A-Z][^:]*:\s*', l) for l in top) \
                    and all(re.match(r'\s+[a-z_][a-z0-9_]*: \S', l) for l in ded.split('\n') if l[:1] in (' ', '\t')):
                mm = _ymap(ded)      # chapter 4: labels written as text over snake_case key: value lines
                m = mm if mm and all(isinstance(x, dict) for x in mm.values()) else None
            if m is not None and FAMILY_D[0] and _folds_lines(ded): m = None
            if m is not None:
                out += words(norm_v1('\n'.join(lines[:first]))) + _yvalues(m); i += 1; continue
        out += words(norm_v1(p)); i += 1
    return out

FAMILY_D = [False]

# Profile map, restated for the chapter 4 layout (family D): section_overview is the overview, except a
# prerequisites list, which is the prerequisites slot; every content.subsection_N, the implementation
# mapping (top level or inside content), key_concepts_summary, a 4.17 phase and any other top-level
# mapping beside them is a part of prose_content in v1 order; a top-level purpose string is an overview
# part; exercises are the exercises slot; connections are connections, with further_reading appended to
# them; 4.17's deliverables (records with a path and no code, grouped by kind) are artifacts. Inside those
# parts, numeric pages and estimated_loc are legacy; a list of records sharing one key order, holding
# only scalars and no value of more than one paragraph, is a table whose column headings are the keys'
# labels; a whole value that is Python (a statement other than a bare constant) or a JSON object is code,
# verbatim; any other string is prose in which YAML written as text reduces to its values.
def is_family_d(d):
    c = d.get('content')
    sub = isinstance(c, dict) and c and all(str(k).startswith('subsection_') or k == 'implementation' for k in c)
    none = not any(k in d for k in ('prose_content', 'section_content', 'content', 'topics', 'code_examples'))
    return 'code_examples' not in d and (sub or 'key_concepts_summary' in d or 'further_reading' in d or none)

def _src(t):
    import ast
    if not isinstance(t, str) or '\n' not in t.strip(): return False
    if t.lstrip()[:1] in '{[':
        try:
            if isinstance(json.loads(t), (dict, list)): return True
        except ValueError: pass
    try: tree = ast.parse(t)
    except (SyntaxError, ValueError): return False
    code = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.Assign, ast.AugAssign,
            ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.If, ast.Try, ast.Return, ast.Raise,
            ast.Delete, ast.Assert)
    for n in tree.body:        # definitions, imports, assignments, control flow, calls; not "r: 16" nor '- "text"'
        if isinstance(n, code) or (isinstance(n, ast.AnnAssign) and n.value is not None): return True
        if isinstance(n, ast.Expr) and isinstance(n.value, (ast.Call, ast.Await)): return True
    return False

def _d_restate(n, legacy_out, path=''):
    if isinstance(n, dict):
        out = {}
        for k, v in n.items():
            if k in ('pages', 'estimated_loc') and isinstance(v, (int, float)) and not isinstance(v, bool):
                legacy_out.append(f'{path}.{k}'); continue
            out[k if k != 'code' else 'code in a part'] = _d_restate(v, legacy_out, f'{path}.{k}')   # a code block the reader sees, not a deliverable
        return out
    if isinstance(n, list):
        uniform = (n and all(isinstance(r, dict) for r in n) and len({tuple(r) for r in n}) == 1
                   and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for r in n for x in r.values())
                   and not any(isinstance(x, str) and re.search(r'\n[ \t]*\n', x.strip('\n')) for r in n for x in r.values()))
        if uniform: return {'columns': [label(c) for c in n[0]], 'rows': [list(r.values()) for r in n]}
        return n                 # list items and record values are prose as written (not restructured)
    if isinstance(n, str) and not _src(n): return Words(_ytext(unq(n)))
    return n

def d_slots(d):
    """(slot, sub) -> leaves for a family D section, per the map above."""
    slots, leg = {}, []
    add = lambda s, v: slots.setdefault((s, 0), []).extend(leaves(v))
    so = d.get('section_overview') or {}
    for k, v in so.items():
        if k == 'prerequisites' and isinstance(v, list): add('prerequisites', v)
        else: slots.setdefault(('overview', 1), []).extend(leaves({k: v}))
    for top, v in d.items():
        if top in ('document_info', 'section_overview', 'connections', 'further_reading'): continue
        if top == 'content':
            for k, x in v.items(): add('prose_content', x)          # restated in main
        elif top == 'exercises': add('exercises', v)
        elif top == 'deliverables' and isinstance(v, dict) and all(isinstance(g, dict) and all(isinstance(r, dict) and 'path' in r and 'code' not in r for r in g.values()) for g in v.values()):
            add('artifacts', v)
        elif top == 'purpose' and isinstance(v, (str, Words)): slots.setdefault(('overview', 1), []).extend(leaves(v))
        elif top == 'summary_overview' and isinstance(v, dict):     # 3.21: title and number restate the document's
            for k, x in v.items():
                if k in ('title', 'number'): continue
                slots.setdefault(('overview', 1), []).extend(leaves({k: x}))
        elif isinstance(v, (dict, list)) or isinstance(v, Words) or (isinstance(v, str) and len(v.split()) > 12): add('prose_content', v)
        else: slots.setdefault(('UNMAPPED:' + top, 0), []).extend(leaves(v))
    for top in ('connections', 'further_reading'):
        if top in d: add('connections', d[top])
    return slots

# Profile map, restated for the chapter 3 layout (family E: section_overview / topics / key_takeaways):
# section_overview.title and number restate the document's title and section number (legacy);
# learning_objectives and prerequisites are their slots; every other section_overview entry is an overview
# part. Each topic is a prose_content part: its topic_number is the part's number and its title the heading;
# an implementation entry that is exactly a language and code is a code block in that language (the code is
# compared as text; the language is the block's lang, checked in part_code_langs). key_takeaways:
# common_mistakes records are the common_mistakes slot; integration_with_book and looking_ahead are
# connections; every other entry is one prose_content part after the topics, and final_thoughts the last
# part. Values inside parts follow the family D rules (records with one key order and scalars are tables,
# YAML written as text reduces to its values).
FAMILY_E = [False]
E_CODE_LANGS = []

def is_family_e(d):
    return isinstance(d.get('topics'), list) and not is_family_d(d)

def _e_pre(n, key=None):
    """Before the family D restatement: a mapping holding a language and code is a code block in that
    language (recorded for part_code_langs; the language is the block's lang, not text) followed by its other
    keys; its code is read as v2_stream reads a code block (no '' -> ': ''.join is valid Python). A number
    under count or number is content here (3.02's pair counts), not a count sent to legacy."""
    if isinstance(n, dict):
        if isinstance(n.get('code'), str) and isinstance(n.get('language'), str):
            E_CODE_LANGS.append((n['language'].lower(), n['code'])); c = n['code']
            rest = {k: _e_pre(v, k) for k, v in n.items() if k not in ('language', 'code')}
            return dict({'code block': Words(words(norm_v1(c)) if verbatim_v1(c) else words(c))}, **rest)
        return {k: _e_pre(v, k) for k, v in n.items()}
    if isinstance(n, list): return [_e_pre(v, key) for v in n]
    if key in ('count', 'number') and isinstance(n, (int, float)) and not isinstance(n, bool): return Words([str(n)])
    return n

def e_restate(d):
    leg = []; out = {}
    for top, v in d.items():
        if top == 'section_overview':
            out[top] = {k: (x if k in ('title', 'number', 'learning_objectives', 'prerequisites') else _d_restate(x, leg, k))
                        for k, x in v.items()}
        elif top == 'topics':
            out[top] = [{k: (x if k == 'topic_number' else _d_restate(_e_pre(x), leg, k)) for k, x in t.items()} for t in v]
        elif top == 'key_takeaways' and isinstance(v, dict):
            out[top] = {k: (x if k in ('common_mistakes', 'integration_with_book', 'looking_ahead') else _d_restate(x, leg, k))
                        for k, x in v.items()}
        else: out[top] = v
    return out

def e_slots(d):
    slots = {}
    add = lambda s, v, i=0: slots.setdefault((s, i), []).extend(leaves(v))
    for k, v in (d.get('section_overview') or {}).items():
        if k in ('title', 'number'): continue                            # legacy
        if k in ('learning_objectives', 'prerequisites'): add(k, v)
        else: add('overview', {k: v}, 1)
    for t in d.get('topics') or []: add('prose_content', t)
    kt = d.get('key_takeaways') or {}
    for k, v in kt.items():
        if k == 'common_mistakes' and isinstance(v, list) and all(isinstance(x, dict) for x in v): add('common_mistakes', v)
        elif k in ('integration_with_book', 'looking_ahead'): add('connections', v)
        elif k != 'final_thoughts': add('prose_content', v)
    if 'final_thoughts' in kt: add('prose_content', kt['final_thoughts'])
    for top in d:
        if top not in ('document_info', 'section_overview', 'topics', 'key_takeaways'): slots.setdefault(('UNMAPPED:' + top, 0), [])
    return slots

# Profile map, restated for the chapters 1-2 layout (family F: free-form section_content): overview and
# why_this_matters are overview parts; learning_objectives and prerequisites their slots; key_takeaways given
# as groups of lists is the summary's key_takeaways; every other section_content entry (common_mistakes and
# hands_on_exercises included - categorised records with code in their values) is a prose_content part in v1
# order. Values inside follow the family D rules. A mapping keyed 1..N with one-line values, and strings
# numbered "1. " .. "N. " in order, are ordered lists: the numbers are positions, not text.
FAMILY_F = [False]

def is_family_f(d):
    sc = d.get('section_content')
    return isinstance(sc, dict) and bool(sc) and not all(str(k).startswith('subsection_') for k in sc)

def _f_kt_groups(v):
    return isinstance(v, dict) and all(isinstance(x, list) for x in v.values())

_F_OPEN = re.compile(r'^```([A-Za-z][\w+-]*)?[ \t]*$')

def _f_fence(t):
    """A whole value that is one Markdown fenced listing (1.02, 1.03): (language, the lines between the fences)."""
    ls = t.strip('\n').split('\n')
    if len(ls) < 3: return None
    m = _F_OPEN.match(ls[0].strip())
    if not m or ls[-1].strip() != '```' or any(l.strip().startswith('```') for l in ls[1:-1]): return None
    inner = '\n'.join(ls[1:-1]).strip('\n')
    return ((m.group(1) or 'text').lower(), inner) if inner.strip() else None

def _f_pre(n):
    if isinstance(n, str) and _f_fence(n):
        # a fenced listing is a code block in the fence's language: the fences are markup, the lines between them
        # the block's text (compared as v1 text kept as written; the language is checked in part_code_langs)
        lang, inner = _f_fence(n); E_CODE_LANGS.append((lang, inner))
        return Words(words(norm_v1(inner)))
    if isinstance(n, dict):
        if n and list(n) == list(range(1, len(n) + 1)) and all(isinstance(x, str) and '\n' not in x.strip() for x in n.values()):
            return list(n.values())
        return {k: _f_pre(v) for k, v in n.items()}
    if isinstance(n, list):
        if n and all(isinstance(x, str) for x in n):
            ms = [re.match(r'(\d+)\. (.*)$', x.strip('\n'), re.S) for x in n]
            if all(ms) and [int(m.group(1)) for m in ms] == list(range(1, len(n) + 1)): return [m.group(2) for m in ms]
        return [_f_pre(v) for v in n]
    return n

def f_restate(d):
    leg = []; sc = d['section_content']
    new = {k: (v if k in ('learning_objectives', 'prerequisites') or (k == 'key_takeaways' and _f_kt_groups(v))
               else _d_restate(_f_pre(v), leg, k)) for k, v in sc.items()}
    return dict(d, section_content=new)

def f_slots(d):
    slots = {}
    add = lambda s, v, i=0: slots.setdefault((s, i), []).extend(leaves(v))
    for k, v in d['section_content'].items():
        if k in ('overview', 'why_this_matters'): add('overview', {k: v}, 1)
        elif k in ('learning_objectives', 'prerequisites'): add(k, v)
        elif k == 'key_takeaways' and _f_kt_groups(v): add('section_summary', v, 1)
        else: add('prose_content', {k: v})
    for top in d:
        if top not in ('document_info', 'section_content'): slots.setdefault(('UNMAPPED:' + top, 0), [])
    return slots

def structure_subsections(d):
    """v1 with each subsection body (chapters 5-6 layout) reduced to its profile word stream."""
    sc = d.get('section_content')
    if not (isinstance(sc, dict) and sc and all(str(k).startswith('subsection_') for k in sc)): return d
    new = {}
    for k, v in sc.items():
        if isinstance(v, dict) and isinstance(v.get('content'), str):
            v = dict(v, content=Words(_ytext(unq(v['content']))))
        new[k] = v
    return dict(d, section_content=new)

def words(t): return ['\u2022' if w == '-' else w for w in t.split()]   # a bare dash and a list marker are one token: YAML lists in code vs items in prose

def v1_stream(d):
    """Text of a v1 section in document order: every string except code, document_info and tags."""
    out = []
    d = {k: strip_ordinals(k, v) for k, v in d.items()}
    def w(n, k=None, path=''):
        if isinstance(n, dict):
            for kk, v in n.items():
                if path == '' and kk == 'document_info': continue
                if path == '.metadata' and kk == 'tags': continue
                if kk in V1_CODE_KEYS: continue
                w(v, kk, f'{path}.{kk}')
        elif isinstance(n, list) and not isinstance(n, Words):
            for v in n:
                if isinstance(v, str) or (isinstance(v, dict) and 'takeaway' in v): out.append('\u2022')
                w(v, k, path)
        elif isinstance(n, Words): out.extend(n)
        elif isinstance(n, str) and k == 'rows': out.extend(words(unq(n)))   # a table cell is a value, not a paragraph: '1. Schema' keeps its number
        elif isinstance(n, str): out.extend(words(norm_v1(n)))
        elif n is not None and not isinstance(n, bool): out.append(str(n))
    w(d); return out

V1_STRINGS = []
def verbatim_v1(t):
    """A code block whose text (more than one line) occurs as written in a v1 string is v1 text kept
    verbatim, so it is compared under the same normalisation as v1. A dedented block (chapter 11) is not."""
    t = t.rstrip('\n')
    return '\n' in t and any(t in s for s in V1_STRINGS)

def v2_stream(d):
    """Text of a v2 section in document order, minus frontmatter, section_info, profile-derived labels."""
    out = []
    heads = [None]
    def w(n, k=None, path=''):
        if isinstance(n, dict):
            derived_heading = 'id' in n and (n.get('heading') == label(n['id']) or n.get('subject') == label(n['id']))
            if n.get('type') == 'fields' and n.get('subject') == heads[-1]: derived_heading = True; n = dict(n, id=None)
            if 'heading' in n and 'blocks' in n or 'heading' in n and 'parts' in n:
                heads.append(n['heading']); w2(n, k, path, derived_heading); heads.pop(); return
            w2(n, k, path, derived_heading); return
        w2(n, k, path, False)
    def w2(n, k, path, derived_heading):
        if isinstance(n, dict):
            for kk, v in n.items():
                if path == '' and kk in ('title','updated','version','authors','tags','section_info'): continue
                if kk in STRUCTURAL and k != 'legacy': continue
                if k == 'legacy' and kk == 'id': continue                    # v1 id kept verbatim; checked in v1_ids_kept
                if kk == 'heading' and v == n.get('filename'): continue      # untitled deliverable: heading shows the filename
                if kk == 'text' and n.get('type') == 'code' and n.get('lang') != 'text':
                    if verbatim_v1(v): out.extend(words(norm_v1(v))); continue     # chapter 5: v1 text kept as written, so v1's normalisation
                    out.extend(words(v)); continue                           # shell/YAML block: no list-marker normalisation
                if kk == 'code' and path.startswith('.deliverables'): continue
                if kk in ('heading', 'subject') and derived_heading and (n.get('id') is None or n.get(kk) == label(n['id'])): continue
                if kk == 'label' and n.get('value') is not None: continue          # fields label = v1 key
                if kk == 'title' and n.get('type') == 'callout': continue          # callout title = v1 key
                if kk == 'groups' or (path.endswith('.groups')): pass
                w(v, kk, f'{path}.{kk}')
        elif isinstance(n, list):
            for v in n:
                if isinstance(v, str): out.append('\u2022')
                w(v, k, path)
        elif isinstance(n, str):
            if k == 'text' and '\n' in n: n = norm_v1(n).replace("'", "'")          # literal text keeps line-start markers
            elif FAMILY_D[0] and '\n' in n and path.startswith('.connections'): n = norm_v1(n)   # chapter 4: lines kept as paragraphs
            out.extend(words(n))
        elif n is not None and not isinstance(n, bool): out.append(str(n))
    w(d); return out

def literal_paths(text):
    node = yaml.compose(text); bad = []
    def w(n, path):
        if isinstance(n, yaml.MappingNode):
            m = {k.value: v for k, v in n.value}
            for k, v in n.value: w(v, path + [k.value, m])
        elif isinstance(n, yaml.SequenceNode):
            for i, v in enumerate(n.value): w(v, path + [i, None])
        elif n.style == '|':
            key, parent = path[-2], path[-1]
            ok = (key == 'text' and parent.get('type') is not None and parent['type'].value == 'code') or \
                 (key == 'code' and 'deliverables' in path)
            if not ok: bad.append('.'.join(str(p) for p in path[::2]))
    w(node, []); return bad

def blocks_ok(d):
    errs = []
    def w(n, path):
        if isinstance(n, dict):
            if 'type' in n and isinstance(n['type'], str) and path.endswith('blocks[]'):
                if n['type'] not in BLOCK_TYPES: errs.append(f'{path}: unknown block {n["type"]}')
                req = {'prose': ['text'], 'list': ['style', 'items'], 'code': ['lang', 'text'], 'callout': ['variant', 'text'],
                       'fields': ['subject', 'entries'], 'table': ['columns', 'rows']}.get(n['type'], [])
                for r in req:
                    if r not in n: errs.append(f'{path}: {n["type"]} missing {r}')
            for k, v in n.items(): w(v, f'{path}.{k}')
        elif isinstance(n, list):
            for v in n: w(v, path + '[]')
    w(d, ''); return errs

def records_as_tables(d):
    """Profile map, restated (chapter 8): a reference item with no columns/rows holds named bodies. A list of
    records that all share one key order and hold only scalars is a table whose column headings are the
    keys' labels; any other list of records is one fields block per record. Column headings are profile-
    derived text, so v1 is given them here as leaves ahead of the rows, as a v1 table would carry them.
    Code-less deliverables that describe an artifact are the artifacts slot (checked in v1_slot)."""
    rm = d.get('reference_materials')
    if not isinstance(rm, dict): return d
    def uniform(v):
        return (isinstance(v, list) and v and all(isinstance(r, dict) for r in v) and len({tuple(r) for r in v}) == 1
                and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for r in v for x in r.values()))
    new = {}
    for k, t in rm.items():
        if not isinstance(t, dict) or 'columns' in t or 'rows' in t: new[k] = t; continue
        nt = {}
        for kk, v in t.items():
            if kk == 'title' and v == label(k): continue    # equals the label of its id: v2_stream skips it as derived
            nt[kk] = {'columns': [label(c) for c in v[0]], 'rows': [list(r.values()) for r in v]} if uniform(v) else v
        new[k] = nt
    return dict(d, reference_materials=new)

C_TOPS = {'content', 'code_examples', 'exercises', 'cross_references', 'section_metadata', 'key_takeaways', 'document_info'}

def c_slot(top, key, val, parent):
    """Profile map, restated for the chapter 7 layout (content, code_examples, exercises, cross_references,
    section_metadata): content.opening is the overview, subsections the parts, common_mistakes its slot,
    chapter_N_preview the next slot, any other content key a part; code_examples are deliverables,
    cross_references connections, section_metadata legacy. A top-level mapping beside content is a part,
    except numbers (counts) and a mapping holding only counts and one-line labels, which are legacy."""
    if top == 'content':
        if key == 'opening': return ('overview', 1)
        if key == 'common_mistakes': return ('common_mistakes', 0)
        if re.fullmatch(r'chapter_\d+_preview', str(key)): return ('next', 0)
        return ('prose_content', 0)
    if top == 'code_examples': return ('deliverables', 0)
    if top == 'exercises': return ('exercises', 0)
    if top == 'cross_references': return ('connections', 0)
    if top == 'section_metadata': return ('legacy', 0)
    stats = all(isinstance(x, (int, float)) or (isinstance(x, str) and '\n' not in x.strip()) for x in parent.values())
    if stats or (isinstance(val, (int, float)) and not isinstance(val, bool)): return ('legacy', 0)
    return ('prose_content', 0)

def v1_slot(top, key, val, sc_family=None):
    """Which v2 slot (and sub-order) a v1 path feeds, per the profile's v1_sources. Independent of convert.py."""
    if top == 'section_overview' and key == 'title': return ('legacy', 0)     # chapter 8: restates the section title
    if top == 'section_overview': return ('lead', 0) if key == 'one_line_summary' else ('overview', 0)
    if top in ('learning_objectives', 'prerequisites', 'prose_content', 'reference_materials', 'common_mistakes'): return (top, 0)
    if top == 'implementations': return ('deliverables', 0)
    if top == 'deliverables' and isinstance(val, dict) and 'artifact' in val and 'code' not in val: return ('artifacts', 0)   # chapter 8
    if top == 'deliverables' and isinstance(val, dict) and 'title' in val and 'code' not in val: return ('artifacts', 0)     # chapter 5
    if top == 'section_summary' and key == 'next_section': return ('next', 0)                                             # chapter 5
    if top == 'deliverables': return ('artifacts', 0) if key == 'items' else (('legacy', 0) if key == 'count' else ('deliverables', 0))
    if top == 'section_summary': return ('section_summary', 1) if key == 'key_takeaways' else ('section_summary', 0)
    if top == 'key_takeaways': return ('legacy', 0) if key == 'count' else ('section_summary', 1)
    if top == 'assessment': return ('exercises', 0)                  # chapters 16 and 17
    if top.startswith('preview_'): return ('next', 0)
    if top == 'metadata' and not isinstance(val, (list, dict)): return ('legacy', 0)   # counts and ids
    if top in ('metadata', 'connections'): return ('connections', 0)
    if top == 'section_content':
        if sc_family == 'subsections': return ('prose_content', 0)
        if key in ('overview', 'why_this_matters'): return ('overview', 1)
        if key == 'key_takeaways': return ('section_summary', 1)
        if key in ('learning_objectives', 'prerequisites', 'common_mistakes'): return (key, 0)
        return ('prose_content', 0)
    return ('UNMAPPED:' + top, 0)

def leaves(n, skip_num_keys=('number', 'count')):
    """(key, text) leaves in order; numeric ordering/count fields are form, handled as legacy/ordered lists."""
    out = []
    def w(n, k):
        if isinstance(n, dict):
            for kk, v in n.items():
                if kk in V1_CODE_KEYS: continue
                if kk == 'language' and 'code' in n: continue              # becomes lang; checked in deliverable_langs
                if kk == 'id' and isinstance(v, str): continue             # kept as an id; checked in v1_ids_kept
                w(v, kk)
        elif isinstance(n, list) and not isinstance(n, Words):
            for v in n:
                if isinstance(v, str) or (isinstance(v, dict) and 'takeaway' in v): out.append(['\u2022'])
                w(v, k)
        elif isinstance(n, Words): out.append(list(n))
        elif isinstance(n, str) and k == 'rows': out.append(words(unq(n)))   # table cell: no list-marker normalisation
        elif isinstance(n, str): out.append(words(norm_v1(n)))
        elif n is not None and not isinstance(n, bool) and k not in skip_num_keys: out.append([str(n)])
    w(n, None); return out

# List-shaped slots (chapters 9 and 12 summaries): each item carries its own number, which becomes its
# v2 id (prefix_N), stated here independently of convert.py and checked in list_item_ids.
LIST_ORDINAL = {'prose_content': ('part', 'part'), 'reference_materials': ('table', 'table'),
                'deliverables': ('id', 'deliverable'), 'implementations': ('id', 'deliverable'),
                'code_examples': ('id', 'deliverable'),
                'common_mistakes': ('id', 'mistake')}

def strip_ordinals(top, v):
    if top not in LIST_ORDINAL or not isinstance(v, list): return v
    key = LIST_ORDINAL[top][0]
    return [{k: x for k, x in it.items() if not (k == key and str(x).isdigit())} if isinstance(it, dict) else it for it in v]

def split_key_terms(d):
    """Profile map, restated: section_summary.key_terms given as "Term: definition" strings (chapter 13)
    is the chapter 11 term/definition list, split at the first colon. Returns (v1 as mapped, the strings)."""
    ss = d.get('section_summary')
    kt = ss.get('key_terms') if isinstance(ss, dict) else None
    if not (isinstance(kt, list) and kt and all(isinstance(x, str) and ':' in x for x in kt)): return d, None
    pairs = [{'term': x.split(':', 1)[0].strip(), 'definition': x.split(':', 1)[1].strip()} for x in kt]
    return dict(d, section_summary=dict(ss, key_terms=pairs)), kt

def takeaways_as_list(d):
    """Profile map, restated (chapter 5): key_takeaways given as takeaway_01..takeaway_NN strings is an
    ordered list in that order; the keys are positions. Returns v1 as mapped, or None when they are not 1..n."""
    kt = d.get('key_takeaways')
    if not (isinstance(kt, dict) and kt and all(re.fullmatch(r'takeaway_\d+', k) and isinstance(v, str) for k, v in kt.items())): return d
    if [int(k.split('_')[1]) for k in kt] != list(range(1, len(kt) + 1)): return None
    return dict(d, key_takeaways=list(kt.values()))

def v1_slots(d):
    if FAMILY_F[0]: return f_slots(d)
    if FAMILY_E[0]: return e_slots(d)
    if FAMILY_D[0]: return d_slots(d)
    slots = {}
    fam_c = isinstance(d.get('content'), dict) and 'code_examples' in d
    di = d.get('document_info') or {}
    if isinstance(di.get('prerequisites'), list) and 'prerequisites' not in d:    # chapter 7: document_info lists
        slots.setdefault(('prerequisites', 0), []).extend(leaves(di['prerequisites']))
    if isinstance(di.get('leads_to'), list): slots.setdefault(('connections', 0), []).extend(leaves(di['leads_to']))
    for k, v in di.items():                     # chapter 5 (5.7): a note to the reader is an overview part
        if k.endswith('_note') and isinstance(v, str) and len(v.split()) > 12: slots.setdefault(('overview', 1), []).extend(leaves(v))
    for top, v in d.items():
        if top == 'document_info': continue
        if isinstance(v, str) and 'section_content' in d and len(v.split()) > 12 and top != 'section_summary':   # chapter 5 (5.15): closing note -> a part (chapter 6: a string section_summary is the compact summary)
            slots.setdefault(('prose_content', 0), []).extend(leaves(v)); continue
        if fam_c and top != "key_takeaways":
            items = v.items() if isinstance(v, dict) else [(None, v)]
            for key, val in items:
                slot = c_slot(top, key, val, v if isinstance(v, dict) else {})
                slots.setdefault(slot, []).extend(leaves(val if key is not None else v))
            continue
        if top == 'metadata': v = {k: x for k, x in v.items() if k != 'tags'}
        v = strip_ordinals(top, v)
        fam = 'subsections' if top == 'section_content' and all(k.startswith('subsection_') for k in v) else None
        items = v.items() if isinstance(v, dict) else [(None, v)]
        for key, val in items:
            slot = v1_slot(top, key, val, fam)
            node = val if key is not None else v
            slots.setdefault(slot, []).extend(leaves({key: node} if key and slot[0] in ('overview','prose_content') and isinstance(node, str) else node))
    return slots

def v2_slot_streams(d):
    out = {}
    for k, v in d.items():
        if k in ('title','updated','version','authors','tags','section_info'): continue
        if k == 'section_summary' and isinstance(v, dict):
            for sub, i in (('compact', 0), ('key_takeaways', 1), ('key_terms', 0)):     # key_terms sits with compact, as in v1_slot
                if sub in v: out.setdefault((k, i), []).extend(v2_stream({sub: v[sub]}))
            continue
        out[(k, 0)] = v2_stream({k: v})
    return out

def main(a, b):
    v1 = [x for x in yaml.safe_load_all(open(a)) if x is not None]
    text = open(b).read()
    docs = list(yaml.safe_load_all(text)); res = {'file': b.split('/')[-1]}
    res['parses_single_document'] = len(docs) == 1
    v1, v2 = v1[0], docs[0]
    def strs(n):
        if isinstance(n, dict): [strs(x) for x in n.values()]
        elif isinstance(n, list): [strs(x) for x in n]
        elif isinstance(n, str) and '\n' in n: V1_STRINGS.append(unq(n))
    strs(v1)
    FAMILY_E[0] = is_family_e(v1)
    FAMILY_F[0] = is_family_f(v1)
    FAMILY_D[0] = is_family_d(v1) or FAMILY_E[0] or FAMILY_F[0]     # chapters 1-3 prose follows chapter 4's text rules
    if FAMILY_F[0]:
        ls = sorted(len(l.rstrip()) for t in _flat_values(v1['section_content'])
                    if isinstance(t, str) and '\n' in t.strip() for l in t.split('\n'))
        F_WIDTH[0] = ls[int(len(ls) * 0.97)] if ls else 80
        v1 = f_restate(v1)
    elif FAMILY_E[0]: v1 = e_restate(v1)
    elif FAMILY_D[0]:     # the text stream compares the same restated values the slots do
        _leg = []
        v1 = {k: (_d_restate(v, _leg, k) if k not in ('document_info', 'section_overview', 'exercises', 'connections', 'further_reading', 'deliverables') else v) for k, v in v1.items()}
    v1, kt_strings = split_key_terms(v1)
    v1 = records_as_tables(v1)
    v1 = structure_subsections(v1)
    tk = takeaways_as_list(v1); res['takeaway_numbering'] = 'ok' if tk is not None else 'NOT 1..n'; v1 = tk or v1
    if kt_strings is not None:     # each v2 term/definition must rejoin to its v1 string exactly
        got = [f"{x.get('term')}: {x.get('definition')}" for x in (v2.get('section_summary') or {}).get('key_terms') or []]
        want = [' '.join(unq(s).split()) for s in kt_strings]
        res['key_terms_rejoin'] = 'match' if [' '.join(g.split()) for g in got] == want else {'v1': want, 'v2': got}
    keys = list(v2)
    res['layout_keys_in_profile_order'] = all(k in ORDER for k in keys) and keys == sorted(keys, key=ORDER.index)
    res['frontmatter_has_title_updated'] = 'title' in v2 and 'updated' in v2
    res['prose_literals_outside_code'] = literal_paths(text)
    res['block_shape_errors'] = blocks_ok(v2)
    # per-slot accounting: every v1 text leaf contiguous in its slot, and slot word multisets equal
    import collections
    s1slots, s2slots = v1_slots(v1), v2_slot_streams(v2)
    merged = {}
    for (slot, sub), lv in s1slots.items():
        if slot == 'legacy': continue
        merged.setdefault((slot, sub), []).extend(lv)
    acct = []
    for key in sorted(set(merged) | set(s2slots), key=str):
        if key[0] == 'overview': continue
        lv = merged.get(key, []); st = s2slots.get(key, [])
        w1 = collections.Counter(x for l in lv for x in l); w2 = collections.Counter(st)
        if w1 != w2: acct.append({'slot': key[0] + ('/' + str(key[1]) if key[1] else ''), 'missing_in_v2': dict((w1 - w2).most_common(12)), 'extra_in_v2': dict((w2 - w1).most_common(12))})
        joined = ' ' + ' '.join(st) + ' '
        for l in lv:
            if l and (' ' + ' '.join(l) + ' ') not in joined: acct.append({'slot': key[0], 'leaf_not_contiguous': ' '.join(l)[:160]})
    ov1 = [x for (sl, _), lv in merged.items() if sl == 'overview' for l in lv for x in l]
    ov2 = s2slots.get(('overview', 0), [])
    if collections.Counter(ov1) != collections.Counter(ov2): acct.append({'slot': 'overview', 'missing_in_v2': dict((collections.Counter(ov1) - collections.Counter(ov2)).most_common(12)), 'extra_in_v2': dict((collections.Counter(ov2) - collections.Counter(ov1)).most_common(12))})
    res['slot_accounting_problems'] = acct
    res['unmapped_v1_keys'] = sorted({k[0] for k in s1slots if k[0].startswith('UNMAPPED')})
    # text stream (whole document, order-sensitive; informative when slots reorder content)
    s1, s2 = v1_stream(v1), v2_stream(v2)
    res['text_words_v1'], res['text_words_v2'] = len(s1), len(s2)
    diffs = []
    if s1 != s2:
        sm = difflib.SequenceMatcher(None, s1, s2, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op != 'equal':
                diffs.append({'op': op, 'v1': ' '.join(s1[max(0,i1-6):i2+6]), 'v2': ' '.join(s2[max(0,j1-6):j2+6])})
    res['text_differences_ordered'] = diffs if acct else ('none' if not diffs else f'{len(diffs)} order-only differences (slot reordering; per-slot accounting is clean)')
    # code
    def v1code(dl):
        if isinstance(dl, dict) and 'items' not in dl: return [x['code'] for x in dl.values() if isinstance(x, dict) and 'code' in x]
        if isinstance(dl, list): return [x['code'] for x in dl if 'code' in x]
        return []
    c1 = v1code(v1.get('implementations')) + v1code(v1.get('deliverables')) + v1code(v1.get('code_examples'))
    c2 = [d['code'] for d in v2.get('deliverables') or []]
    res['code_blocks'] = len(c1)
    res['code_count_match'] = len(c1) == len(c2)
    res['code_differences'] = []
    for i, (x, y) in enumerate(zip(c1, c2)):
        if x != y:
            xl, yl = x.split('\n'), y.split('\n')
            res['code_differences'].append({'deliverable': i + 1, 'lines': [
                {'line': n + 1, 'v1': p, 'v2': q} for n, (p, q) in enumerate(zip(xl, yl)) if p != q] +
                ([{'note': 'line count differs'}] if len(xl) != len(yl) else [])})
    def ids(n, out, top=True):
        if isinstance(n, dict):
            for kk, v in n.items():
                if top and kk == 'document_info': continue
                if kk == 'id' and isinstance(v, str): out.append(v)
                else: ids(v, out, False)
        elif isinstance(n, list):
            for v in n: ids(v, out, False)
        return out
    v2ids = ids(v2, [])
    res['v1_ids_kept'] = [i for i in ids(v1, []) if i not in v2ids] or 'all'
    lid = []
    for top, (key, prefix) in LIST_ORDINAL.items():
        v = v1.get(top)
        if not isinstance(v, list): continue
        slot = 'deliverables' if top in ('implementations', 'code_examples') else top
        want = [f'{prefix}_{it[key]}' if str(it.get(key, '')).isdigit() else str(it.get(key, f'{prefix}_{i + 1}')) for i, it in enumerate(v)]
        got = [x.get('id') for x in v2.get(slot) or []]
        if want != got: lid.append({'slot': slot, 'expected': want, 'v2': got})
    res['list_item_ids'] = lid or 'match'
    def langs(dl):
        items = dl.values() if isinstance(dl, dict) else dl if isinstance(dl, list) else []
        return [str(x.get('language')).lower() for x in items if isinstance(x, dict) and 'code' in x and x.get('language')]
    l1 = langs(v1.get('implementations')) + langs(v1.get('deliverables')) + langs(v1.get('code_examples'))
    res['deliverable_langs'] = 'match' if all(a == b.get('lang') for a, b in zip(l1, [x for x in v2.get('deliverables') or []])) else 'MISMATCH'
    if FAMILY_E[0] or FAMILY_F[0]:     # each language+code entry (and each fenced listing) is a code block in that language
        got = []
        def cb(n):
            if isinstance(n, dict):
                if n.get('type') == 'code': got.append((n.get('lang'), n.get('text'))); got.append((n.get('lang'), str(n.get('text')).rstrip('\n')))
                for x in n.values(): cb(x)
            elif isinstance(n, list): [cb(x) for x in n]
        cb(v2.get('prose_content'))
        res['part_code_langs'] = 'match' if all((l, c) in got for l, c in E_CODE_LANGS) else [l for l, c in E_CODE_LANGS if (l, c) not in got]
    fm = re.search(r'section_(\d+)_(\d+)', b.split('/')[-1])     # the numbers section_info carries are the file's
    si = v2.get('section_info') or {}
    res['section_numbers_match_filename'] = not fm or (si.get('chapter') == int(fm.group(1)) and si.get('section') == int(fm.group(2)))
    res['title_identical'] = v2.get('title') == unq(v1['document_info']['title'])
    res['updated_equals_created'] = str(v2.get('updated')) == str(v1['document_info']['created'])
    v1tags = list(v1['document_info'].get('tags') or []) + list((v1.get('metadata') or {}).get('tags') or [])
    res['tags_preserved'] = list(dict.fromkeys(v1tags)) == (v2.get('tags') or [])
    res['PASS'] = (res['parses_single_document'] and res['section_numbers_match_filename'] and res['layout_keys_in_profile_order'] and not res['prose_literals_outside_code']
                   and not res['block_shape_errors'] and not acct and not res['unmapped_v1_keys'] and res['code_count_match'] and res['title_identical']
                   and res['updated_equals_created'] and res['tags_preserved'] and res['v1_ids_kept'] == 'all'
                   and res['deliverable_langs'] == 'match' and res['list_item_ids'] == 'match'
                   and res.get('key_terms_rejoin', 'match') == 'match' and res['takeaway_numbering'] == 'ok'
                   and res.get('part_code_langs', 'match') == 'match')
    return res

# ---- Book-wide reference sweep: check.py --refs BOOK_DIR [REVIEWED.yaml] ----
# Finds every "Chapter N", "Section N.M" (also N_M, 0N_0M, lists and ranges, "Chapter N.M", "Chapter N Section
# N.M" and a bare "Section M" read in the file's own chapter) in every string of every section, chapter index
# and the book index, and resolves it against the real chapters and section titles. Hard errors: a target that
# does not exist, a "Chapter N Section M.K" whose chapters differ, an OWASP LLMnn written within 40 characters
# after a reference to a section whose title gives an LLM range that excludes it. Topic checks, for a reference with a
# descriptor ("Section N.M: topic", "Section N.M (topic)", "Section N.M -- topic", "topic (Section N.M)"):
# not_covered - the descriptor's content words, weighted by rarity across the book's sections (idf), are
# under 60% present anywhere in the target section; better_match - another section's title, tags and headings
# carry the descriptor clearly better (weighted score at least 0.67 and 0.5 above the target's); title_match -
# another section's title holds every word of the descriptor and the target's title under half of them.
# A bare "Section M" inside a "Chapter K Preview/Structure" block is read in chapter K; a reference written as
# a fields label takes the value beside it as its descriptor; "Section N" of another document (EO 14110
# Section 4.2, Article 15, a model card) is skipped. Topic findings are heuristic: each one is read, and one judged correct as written is listed in
# REVIEWED (file, ref, descriptor) so the sweep reports only unreviewed findings; a hard error judged correct
# as written (a proposed future chapter) is listed there with its error text in place of the descriptor.
# The short form a code string or table cell uses ("Ch6 S6.17", "S6.2-S6.5", "(S12.04)") is read as the long form.
REF_WORD = re.compile(r'\b(Chapters?|Sections?|CHAPTER|SECTION|chapters?|sections?)[ \t\n]+'
                      r'(\d{1,2}(?:[._]\d{1,2})*(?:(?:[ \t]*(?:,|-|–|\bto\b|\band\b|\bor\b|&|\bthrough\b)[ \t]*)'
                      r'\d{1,2}(?:[._]\d{1,2})*(?![\w%]))*)(?![\w%]|\.\d)')
REF_NUM = re.compile(r'\d{1,2}(?:[._]\d{1,2})*')
REF_STOP = STOP | {'is','are','be','this','that','these','those','with','from','by','as','its','it','into','used','use',
                   'uses','using','see','section','sections','chapter','chapters','covers','covered','built','builds',
                   'build','introduced','introduces','foundation','foundations','concept','concepts','basics','fundamentals',
                   'throughout','how','what','why','which','where','when','here','there','your','you','we','our','all','each',
                   'every','both','one','two','three','first','second','also','not','no','than','then','more','most','w.r.t',
                   'wrt','i.e','e.g','etc','part','previous','next','earlier','later','above','below','same','new','deliverable',
                   'deliverables','demo','prerequisite','prerequisites','required','review','context','background','understanding'}

def _ref_words(t):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9+&'-]*", t.lower().replace('’', "'"))
            if w not in REF_STOP and not w.isdigit() and len(w) > 1]

def _vocab(words):
    """A word set plus the five-letter stems of its longer words."""
    return set(words) | {'~' + w[:5] for w in words if len(w) >= 5}

def _ref_has(word, vocab):
    w = word.strip("'-").removesuffix("'s")
    return w in vocab or (len(w) >= 5 and '~' + w[:5] in vocab)

def _strings(n, path=''):
    if isinstance(n, dict):
        for k, v in n.items(): yield from _strings(v, f'{path}/{k}')
    elif isinstance(n, list):
        for i, v in enumerate(n): yield from _strings(v, f'{path}/{i}')
    elif isinstance(n, str): yield path, n

PREVIEW = re.compile(r'\bChapter (\d+)\b.*\b(?:Preview|Structure)\b|\b(?:Preview|Structure)\b.*\bChapter (\d+)\b')
EXTERNAL = re.compile(r'(?:\bEO \d+|\bOrder \d+|\bAct\b[^.]{0,25}|\bChapter [IVXLC]+,?|\bArticle \d+|\bmodel card|\bcard'
                      r'|\breport|\bpaper|\bRFC \d+|\bSP 800-\d+)\s*$', re.I)

SHORT_PAIR = re.compile(r'\bCh(\d{1,2})[ \t]+(?=S\d{1,2}\.\d)')
SHORT = re.compile(r'(?<![\w.$/-])S(\d{1,2}\.\d{1,2})(?:(\s*[-\u2013]\s*)S(\d{1,2}\.\d{1,2}))?(?![\w%]|\.\d)')

def _ref_strings(n, path='', ctx=None, sib=None):
    """Every string with its path, the chapter a preview block names (a bare "Section M" inside a
    "Chapter K Preview" or "Chapter K Structure" block is a section of chapter K), and, for a fields
    label, the value beside it (a label that is only a reference names its topic in the value)."""
    if isinstance(n, dict):
        for k in ('heading', 'subject'):
            mm = isinstance(n.get(k), str) and PREVIEW.search(n[k])
            if mm: ctx = int(mm.group(1) or mm.group(2))
        for k, v in n.items():
            yield from _ref_strings(v, f'{path}/{k}', ctx, n.get('value') if k == 'label' and isinstance(n.get('value'), str) else None)
    elif isinstance(n, list):
        for i, v in enumerate(n): yield from _ref_strings(v, f'{path}/{i}', ctx)
    elif isinstance(n, str): yield path, n, ctx, sib

def _headings(n, out):
    if isinstance(n, dict):
        for k, v in n.items():
            if k in ('heading', 'title', 'subject', 'label') and isinstance(v, str): out.append(v)
            elif k != 'text': _headings(v, out)
    elif isinstance(n, list): [_headings(x, out) for x in n]
    return out

def _descriptor(text, s, e):
    """The topic a single-target reference names, as written next to it: "Section N.M: topic", "Section N.M
    (topic)", "Section N.M -- topic" or "topic (Section N.M)". A topic written as several parts joined by
    " -- " is returned as its parts, each checked on its own. Anything else names no topic."""
    after = text[e:e + 240]
    m = re.match(r':[ \t]+([^()\[\]\n]+)', after) or re.match(r'[ \t]+(?:--|\u2014|\u2013|-)[ \t]+([^()\[\]\n]+)', after)
    if m:
        d = re.split(r'(?<=[a-z0-9])[.;]\s|[.;]$|\s\(|\'', m.group(1))[0]
    elif re.match(r'[ \t]*\(([^()\n]{3,90})\)', after):
        d = re.match(r'[ \t]*\(([^()\n]{3,90})\)', after).group(1)
    elif text[s - 1:s] == '(' and text[e:e + 1] == ')':
        d = re.split(r'[.;:()\[\]\n,]|\s--\s|\s\u2014\s', text[max(0, s - 120):s - 1])[-1]
        d = ' '.join(d.split()[-8:])
    else:
        return []
    parts = [p.strip(" '\"") for p in re.split(r'\s--\s|\s\u2014\s|\s\u2013\s|\s-\s', d)]
    return [p for p in parts if p and p.lower() not in ('ai security mastery', 'this section', 'this chapter')
            and not re.fullmatch(r'\w{1,4}', p)]

def refs(book, reviewed_path=None):
    import glob, os
    secs, chaps = {}, {}
    for f in sorted(glob.glob(os.path.join(book, 'section_*.yaml'))):
        c, s = map(int, re.match(r'section_(\d+)_(\d+)', os.path.basename(f)).groups())
        d = yaml.safe_load(open(f))
        heads = _headings({k: v for k, v in d.items() if k not in ('title', 'tags')}, [])
        secs[(c, s)] = {'file': os.path.basename(f), 'title': d['title'],
                        'tvocab': _vocab(_ref_words(re.sub(r'^Section \d+\.\d+:\s*', '', d['title']).replace('-', ' '))),
                        'head': _vocab(_ref_words(' '.join([d['title']] + list(d.get('tags') or []) + heads).replace('-', ' '))),
                        'all': _vocab(_ref_words(' '.join(t for _, t in _strings(d)).replace('-', ' ')))}
        secs[(c, s)]['all'] |= secs[(c, s)]['head']
    for f in sorted(glob.glob(os.path.join(book, 'chapter_*_index.yaml'))):
        c = int(re.search(r'chapter_(\d+)', f).group(1))
        chaps[c] = re.sub(r'^Chapter \d+:\s*|\s*- Index$', '', yaml.safe_load(open(f))['title'])
    import math
    df = {}
    for v in secs.values():
        for w in v['all']: df[w] = df.get(w, 0) + 1
    N = len(secs)
    def idf(w):     # rarer words name a topic; book-wide words (data, model, attack) say little
        w = w.strip("'-").removesuffix("'s")
        return math.log(N / max(1, df.get(w) or (len(w) >= 5 and df.get('~' + w[:5])) or 1))
    def score(words, vocab):
        tot = sum(idf(w) for w in words)
        return sum(idf(w) for w in words if _ref_has(w, vocab)) / tot if tot else 1.0
    reviewed = set()
    if reviewed_path and os.path.exists(reviewed_path):
        for r in yaml.safe_load(open(reviewed_path)) or []: reviewed.add((r['file'], r['ref'], r.get('descriptor', r.get('error'))))
    found, errors, topics = [], [], []
    files = sorted(glob.glob(os.path.join(book, 'section_*.yaml')) + glob.glob(os.path.join(book, 'chapter_*_index.yaml'))
                   + glob.glob(os.path.join(book, 'ai_security_mastery_book_index.yaml')))
    for f in files:
        name = os.path.basename(f)
        mc = re.match(r'(?:section|chapter)_(\d+)', name); own = int(mc.group(1)) if mc else None
        for path, text, pctx, sib in _ref_strings(yaml.safe_load(open(f))):
            if re.fullmatch(r'Sections \d{1,2}(?: \d{1,2})+', text.strip()):     # a label "Sections 03 05" is a range
                text = text.strip().replace(' ', '-').replace('Sections-', 'Sections ')
            text = SHORT_PAIR.sub(r'Chapter \1 S', text)      # the short form "Ch6 S6.17" and "(S12.04)"
            text = SHORT.sub(lambda s: 'Section ' + s.group(1) + (s.group(2) + s.group(3) if s.group(3) else ''), text)
            ms = list(REF_WORD.finditer(text))
            for i, m in enumerate(ms):
                word, nums = m.group(1).lower(), REF_NUM.findall(m.group(2))
                if EXTERNAL.search(text[max(0, m.start() - 30):m.start()]): continue     # a section of another document
                ctx = text[max(0, m.start() - 60):m.end() + 80].replace('\n', ' ')
                rec = {'file': name, 'path': path, 'ref': m.group(0).strip(), 'context': ctx}
                pair_ch = None     # "Chapter N Section N.M": the chapter word before a section reference
                if word.startswith('section') and i and ms[i - 1].group(1).lower() == 'chapter' \
                        and re.fullmatch(r',?[ \t\n]*', text[ms[i - 1].end():m.start()]):
                    pair_ch = int(REF_NUM.findall(ms[i - 1].group(2))[0])
                if word.startswith('chapter') and i + 1 < len(ms) and ms[i + 1].group(1).lower().startswith('section') \
                        and re.fullmatch(r',?[ \t\n]*', text[m.end():ms[i + 1].start()]) and len(nums) == 1:
                    continue      # checked with the section that follows
                sep = re.split(r'\d{1,2}(?:[._]\d{1,2})*', m.group(2))[1:-1]
                targets = []
                for j, n in enumerate(nums):
                    p = [int(x) for x in re.split(r'[._]', n)]
                    if word.startswith('chapter') and len(p) == 1: targets.append(('chapter', p[0]))
                    elif len(p) >= 2: targets.append(('section', p[0], p[1]))
                    elif pair_ch or pctx or own: targets.append(('section', pair_ch or pctx or own, p[0]))
                    else: targets.append(('bare', p[0]))
                for j, s in enumerate(sep):
                    if re.search(r'-|–|to|through', s) and targets[j][0] == targets[j + 1][0] == 'section' \
                            and targets[j][1] == targets[j + 1][1] and targets[j][2] < targets[j + 1][2]:
                        targets += [('section', targets[j][1], k) for k in range(targets[j][2] + 1, targets[j + 1][2])]
                rec['targets'] = [list(t) for t in targets]
                found.append(rec)
                for t in targets:
                    if t[0] == 'chapter' and t[1] not in chaps: errors.append(dict(rec, error=f'no chapter {t[1]}'))
                    if t[0] == 'section' and (t[1], t[2]) not in secs:
                        errors.append(dict(rec, error=f'no section {t[1]}.{t[2]}'))
                    if t[0] == 'bare' and not any((c, t[1]) in secs for c in chaps):
                        errors.append(dict(rec, error=f'no chapter has a section {t[1]}'))
                if pair_ch and targets and targets[0][0] == 'section' and len(re.split(r'[._]', nums[0])) >= 2 \
                        and targets[0][1] != pair_ch:
                    errors.append(dict(rec, error=f'Chapter {pair_ch} paired with section {targets[0][1]}.{targets[0][2]}'))
                if not targets or any(t[0] != 'section' or (t[1], t[2]) not in secs for t in targets): continue
                if len(targets) == 1:     # an OWASP id written with the reference must be one its target covers
                    rng = re.search(r'LLM(\d\d)\s*[\u2013-]\s*LLM(\d\d)', secs[(targets[0][1], targets[0][2])]['title'])
                    near = re.match(r'[^.;()\n]{0,40}?\bLLM(\d\d)\b(?!\s*[\u2013-]\s*LLM)', text[m.end():m.end() + 60])
                    if rng and near and not int(rng.group(1)) <= int(near.group(1)) <= int(rng.group(2)):
                        errors.append(dict(rec, error=f'LLM{near.group(1)} is outside {targets[0][1]}.{targets[0][2]} '
                                                      f'(LLM{rng.group(1)}-LLM{rng.group(2)})'))
                t = targets[0]
                tg = secs[(t[1], t[2])]
                if len(targets) > 1:     # a list or range: its topic is checked against the sections together
                    tg = {'title': ' + '.join(secs[(x[1], x[2])]['title'] for x in targets),
                          'all': set().union(*(secs[(x[1], x[2])]['all'] for x in targets)),
                          'head': set().union(*(secs[(x[1], x[2])]['head'] for x in targets)),
                          'tvocab': set().union(*(secs[(x[1], x[2])]['tvocab'] for x in targets))}
                whole = len(ms) == 1 and text.strip() == m.group(0).strip() and sib
                for d in ([sib] if whole else _descriptor(text, m.start() if not pair_ch else ms[i - 1].start(), m.end())):
                    words = _ref_words(d.replace('-', ' '))
                    if not words: continue
                    cover, head = score(words, tg['all']), score(words, tg['head'])
                    own_t = {(x[1], x[2]) for x in targets}
                    best = max(((score(words, v['head']), k) for k, v in secs.items() if k not in own_t), default=(0, None))
                    finding = None
                    if cover < 0.6: finding = 'not_covered'
                    elif len(targets) == 1 and best[0] >= 0.67 and best[0] >= head + 0.5: finding = 'better_match'
                    elif len(words) >= 2 and score(words, tg['tvocab']) < 0.5 and any(
                            score(words, v['tvocab']) >= 0.99 for k, v in secs.items() if k not in own_t):
                        finding = 'title_match'
                    if finding:
                        topics.append(dict(rec, descriptor=d, finding=finding,
                                           target=', '.join(f'{x[1]}.{x[2]}' for x in targets) + ' ' + tg['title'],
                                           cover=round(cover, 2), head=round(head, 2),
                                           best=f'{best[1][0]}.{best[1][1]} {secs[best[1]]["title"]}' if best[1] else None,
                                           reviewed=(name, rec['ref'], d) in reviewed))
    for e in errors: e['reviewed'] = (e['file'], e['ref'], e['error']) in reviewed
    open_topics = [x for x in topics if not x['reviewed']]
    open_errors = [e for e in errors if not e['reviewed']]
    return {'files': len(files), 'references': len(found), 'targets': sum(len(r['targets']) for r in found),
            'errors': open_errors, 'errors_reviewed': len(errors) - len(open_errors), 'topic_findings': len(topics),
            'reviewed': len(topics) - len(open_topics), 'unreviewed': open_topics, 'PASS': not open_errors and not open_topics}

if __name__ == '__main__' and sys.argv[1:2] == ['--refs']:
    r = refs(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(r, indent=1, ensure_ascii=False)); sys.exit(0 if r['PASS'] else 1)

if __name__ == '__main__':
    print(json.dumps(main(sys.argv[1], sys.argv[2]), indent=1, ensure_ascii=False))
