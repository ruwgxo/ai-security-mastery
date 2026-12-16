"""List and classify every figure, rate, latency, cost, accuracy or capability claim the book states to
the reader (added for the reader-facing claims sweep).

A claim is a sentence of reader-facing text (a prose sentence, a list item, a table cell, a fields value,
a heading, a description) that contains a figure - a percentage, a latency, a cost, a multiplier, a count
written 10,000 / 10K / 50+, a metric word with a decimal value, a duration in seconds or minutes - or a
capability phrase (production-ready, guarantees, catches every, undetectable ...) that is not negated
('does not guarantee' claims nothing). Code (code blocks and
deliverables[].code), identifiers, filenames and section_info metadata are not reader-facing claims here;
demo output was audited by the chapter demo reviews.

Each claim gets one class:
  measured      every figure in it is printed by the section's own code (RUNS, see below); for a chapter
                index or a chapter summary section, by any code of that chapter; for the book index, any
                code in the book. Rule 'stdout'.
  cited         a named source says it. Only through an entry in the reviewed file that names the source and
                how it was checked (never automatic: a citation pattern is not proof the source says it).
  illustrative  labelled as an example where the reader sees it: the claim, the sentence before it, or a
                heading, title, description or fields label above it says illustrative, example, for
                instance, e.g., suppose, hypothetical, imagine, scenario, composite, worked, sketch or toy,
                or the sentence starts with If/Assume/Say/Consider. Rule 'label'.
                A file that carries the note sentence NOTE (once, at its start: the section lead or a callout
                at the top of the overview, or the description of an index) labels its remaining figures
                illustrative - rule 'section note' - except a strong claim (STRONG: an outcome, comparison or
                real-world statement - achieves, outperforms, reduces, detects, in production, typically,
                studies, reported ...), which must be resolved on its own.
  target        a value the text sets rather than reports: an SLO, budget, threshold, target, limit,
                default, requirement, configuration value, or an alert condition. Rule 'target'.
  derived       follows from values stated beside it by arithmetic or from a definition (37% out-of-bag =
                1/e, 2^19). Only through the reviewed file, with the derivation.
  structural    a count of the book's own content (18 chapters, 7 sections, 6 detectors, 25+ runnable
                implementations) - checked against the book. Only through the reviewed file.
  no_claim      the pattern matched words that state no figure about the world (a quoted phrase, a title, a
                version number). Only through the reviewed file.
  neither       none of the above: an unsourced figure stated as fact. The check fails on any neither.

The reviewed file (claims_reviewed.yaml) lists claims read by hand: {file, text, class, note}. text is the
start of the claim (whitespace collapsed); an entry matches the claims of that file whose text starts with
it. An entry that matches nothing is stale and fails the check, so a changed claim is re-read.

RUNS is a folder of run results: run_deliverables.py OUTDIR/results.json (runs[].section, stdout) and
run_blocks.py OUTDIR/results.json (inorder[stem][].stdout), in any subfolders.

  python3 tools/claims_audit.py list BOOK_DIR                           every claim, one line each (TSV)
  python3 tools/claims_audit.py check BOOK_DIR REVIEWED.yaml RUNS [OUT.yaml]
                                     classify; print counts by chapter and class and every neither; write the
                                     full table to OUT.yaml; exit 1 on a neither or a stale entry
  python3 tools/claims_audit.py note FILE...                            put the note sentence once at the start of
                                     each file (section lead, or a callout first in the overview, or a chapter
                                     index description); nothing else changes
  python3 tools/claims_audit.py drop-pages BOOK_DIR                     remove every page estimate (section
                                     estimated_pages, index pages, estimated_total_pages, average_pages_per_
                                     section, page_range, estimated_totals.*pages*) by deleting those lines;
                                     every other line stays byte for byte
"""
import glob, json, os, re, sys, collections
import yaml

SKIP = {'code', 'filename', 'id', 'tags', 'section_info', 'updated', 'version', 'authors', 'created', 'note', 'lang',
        'url', 'link', 'ref', 'target', 'kind', 'style', 'variant', 'section_code', 'python_version', 'dependencies',
        'type', 'number', 'section_number', 'chapter', 'section', 'legacy', 'license', 'repository', 'book',
        'next', 'filename', 'documentation', 'contact', 'attribution'}
CONTEXT_KEYS = ('heading', 'title', 'description', 'label', 'subject', 'caption', 'term')

FIG = re.compile(r"""(?ix)
   (?<![\w.])[<>~≈≤≥]?\s?\d+(?:[.,]\d+)*(?:\s?[-–]\s?\d+(?:\.\d+)?)?\s?%                         # 95%, 5-7%
 | (?<![\w.])[<>~≈]?\s?\d+(?:\.\d+)?(?:\s?[-–]\s?\d+(?:\.\d+)?)?\s?(?:ms|milliseconds?|µs|us|microseconds?|ns)\b
 | (?<![\w.])[<>~≈]?\s?\d+(?:\.\d+)?(?:\s?[-–]\s?\d+(?:\.\d+)?)?\s?(?:seconds?|secs?|minutes?|mins?)\b
 | \$\s?\d[\d,.]*\s?[KMB]?\+? | \b\d[\d,.]*\s?(?:USD|cents?)\b
 | (?<![\w.])[<>~≈]?\d+(?:\.\d+)?(?:\s?[-–]\s?\d+(?:\.\d+)?)?\s?[x×](?![\w])
 | (?<![\w.\-])\d{1,3}(?:,\d{3})+\+?(?![\d])
 | (?<![\w.])\d+(?:\.\d+)?\s?[KMBT]\+?(?![\w])
 | (?<![\w.])\d+\+(?![\d\w])
 | \b(?:accuracy|precision|recall|F1|AUC|ROC-AUC|AUROC|FPR|TPR|FNR|false[- ]positive[- ]rate|true[- ]positive[- ]rate|
      detection[- ]rate|success[- ]rate|attack[- ]success|ASR|fidelity|agreement|latency|throughput|P50|P95|P99)
      \b[^.;:\n]{0,40}?(?<![\w.])[01]?\.\d+
""")
CAP = re.compile(r"""(?ix)\bproduction[- ]ready\b|\bproduction[- ]grade\b|\bguarantee[sd]?\b|\bbulletproof\b|
 \bfoolproof\b|\bcatch(?:es)?\s+(?:all|every)\b|\bnever\s+miss|\bzero\s+false\b|\bstate[- ]of[- ]the[- ]art\b|
 \bundetectable\b|\bcannot\s+be\s+(?:bypassed|evaded)\b|\bimpossible\s+to\s+(?:bypass|evade|detect)\b""")
LABEL = re.compile(r"""(?ix)illustrat|\bexamples?\b|for\s+instance|\be\.g\.|\bsuppose|hypothetic|\bimagine|
 \bscenario|\bcomposite|\bworked\b|\bsketch|\btoy\b|\bfor\s+illustration|\bnot\s+measured|\bassum(?:e|ing|ption)""")
LEAD = re.compile(r'^\s*(?:if|assume|assuming|say|consider|suppose|imagine|when)\b', re.I)
TARGET = re.compile(r"""(?ix)\btarget|\bSLOs?\b|\bSLAs?\b|\bbudget|\bthreshold|\brequirement|\brequire[sd]?\b|\bmust\b|
 \bgoal\b|\bset\s+(?:to|at)\b|\bdefault|\blimit|\bcap(?:s|ped)?\b|\bat\s+least\b|\bno\s+more\s+than\b|\bat\s+most\b|
 \balert(?:s|ing)?\s+(?:when|if|at|on|above|below)\b|\bpage[sd]?\s+(?:when|if|at)\b|\bconfigur|\btune[sd]?\s+to\b|
 \bkeep\b[^.]{0,30}\b(?:under|below|within)\b|\bstay(?:s)?\s+(?:under|below|within)\b|\bminimum\b|
 \bmaximum\b|\bfloor\b|\bceiling\b|\bbar\b|\bcutoff|\bcut-off|\bsampl(?:e|ing)\s+rate|
 \bparameter|\bhyperparameter|\blearning\s+rate|\bepsilon|\bε""")
NOTE = re.compile(r'Figures in this (?:section|chapter index|index) that are neither printed by (?:its own|the book\'s|the '
                  r'chapter\'s) code nor attributed to a named source are illustrative values chosen to show the method, '
                  r'not measurements\.')
STRONG = re.compile(r"""(?ix)\b(?:outperform\w*|better\s+than|worse\s+than|faster\s+than|slower\s+than|cheaper\s+than|
 achiev\w*|reach(?:es|ed)?|improv\w*|reduc\w*|cuts?\b|catch(?:es)?|caught|detects?|detected|miss(?:es|ed)?|block(?:s|ed)?|
 succe\w*|in\s+production|real[- ]world|industry|typical\w*|on\s+average|most\s+(?:organi[sz]ations|deployments|companies|teams|
 attacks|models)|studies|research\w*|report(?:s|ed)|observ\w*|measured|benchmark\w*|state[- ]of[- ]the[- ]art|production[- ]ready|
 production[- ]grade|guarantee\w*|bulletproof|foolproof|undetectable|never\s+miss|zero\s+false|cannot\s+be)\b""")
REALCTX = re.compile(r'(?i)\breal\b|real[- ]world|case stud|incident')   # 'Real-World Examples' labels nothing illustrative
NEGCAP = re.compile(r"(?i)\b(?:no|not|n't|without|never|nor|cannot|can't|lacks?|isn't|aren't|doesn't|don't)\b[^.;]{0,40}$")
SENT = re.compile(r'(?<=[.!?])\s+(?=[A-Z(\'"])')


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def strings(node, ctx, path, out):
    """(path, text, context list) for every reader-facing string."""
    if isinstance(node, dict):
        if node.get('type') == 'code':
            return
        here = [str(node[k]) for k in CONTEXT_KEYS if isinstance(node.get(k), str)]
        if isinstance(node.get('table'), dict):
            here.append(' '.join(map(str, node['table'].get('columns') or [])))
        for k, v in node.items():
            if k in SKIP:
                continue
            strings(v, ctx + here + [k.replace('_', ' ')], f'{path}.{k}', out)
    elif isinstance(node, list):
        seen = []                    # earlier blocks of the same list: '(an illustrative case ...)' labels what follows
        for i, v in enumerate(node):
            strings(v, ctx + seen, f'{path}[{i}]', out)
            if isinstance(v, dict) and v.get('type') == 'prose' and isinstance(v.get('text'), str):
                seen = seen + [v['text'][:300]]
    elif isinstance(node, str):
        out.append((path, node, ctx))
    return out


def claims_in(book):
    files = sorted(glob.glob(os.path.join(book, '*.yaml')))
    for f in files:
        base = os.path.basename(f)
        for path, text, ctx in strings(yaml.safe_load(open(f)), [], '', []):
            sents = SENT.split(norm(text)) if len(text) > 80 else [norm(text)]
            prev = ''
            for s in sents:
                figs = [m.group(0).strip() for m in FIG.finditer(s)] + \
                       [m.group(0) for m in CAP.finditer(s) if not NEGCAP.search(s[:m.start()])]   # 'no guarantee' claims none
                if figs:
                    yield dict(file=base, path=path, text=s, figures=figs, prev=prev, ctx=ctx)
                prev = s


def scope(base):
    """Which run outputs a claim in this file may be measured by."""
    m = re.match(r'section_(\d\d)_(\d\d)_', base)
    if m:
        summary = re.search(r'summary|conclusion', base)
        return ('chapter', m.group(1)) if summary else ('section', f'{m.group(1)}_{m.group(2)}')
    m = re.match(r'chapter_(\d\d)_index', base)
    if m:
        return ('chapter', m.group(1))
    return ('book', None)


def load_runs(runs):
    """{'SS_SS': stdout text} from every results.json under runs."""
    out = collections.defaultdict(str)
    for p in glob.glob(os.path.join(runs, '**', 'results.json'), recursive=True):
        d = json.load(open(p))
        for r in d.get('runs', []):
            m = re.match(r'section_(\d\d_\d\d)', r['section'])
            if m:
                out[m.group(1)] += '\n' + (r.get('stdout') or '')
        for stem, blocks in (d.get('inorder') or {}).items():
            m = re.match(r'section_(\d\d_\d\d)', stem)
            if m:
                out[m.group(1)] += '\n' + '\n'.join(b.get('stdout') or '' for b in blocks)
    return out


NUM = re.compile(r'(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?(?![\d])')


def specific(tok):
    """A number a program prints rather than a round figure a writer types: it has decimals, or it is an
    integer above 10 that is not a multiple of 5."""
    if '.' in tok:
        return True
    v = int(tok.replace(',', ''))
    return v > 10 and v % 5 != 0


def nums_of(text):
    return set(NUM.findall(text))


def measured(c, printed):
    """Every figure is exact (no ~, +, <, >, range) and every number in it is specific and printed, as written."""
    if not printed:
        return False
    toks = []
    for f in c['figures']:
        if re.search(r'[~≈<>≤≥+]|\d\s?[-–]\s?\d', f) or not NUM.search(f):
            return False
        toks += NUM.findall(f)
    return bool(toks) and all(specific(t) and t in printed for t in toks)


def classify(c, reviewed, nums, noted=frozenset()):
    for i, e in enumerate(reviewed):
        if e['file'] == c['file'] and c['text'].startswith(norm(e['text'])):
            return e['class'], 'reviewed', i
    kind, key = scope(c['file'])
    pool = nums.get((kind, key))
    if pool and measured(c, pool):
        return 'measured', 'stdout', None
    near = ' '.join([c['text'], c['prev']] + [x for x in c['ctx'] if not REALCTX.search(x)])
    if LABEL.search(near) or LEAD.search(c['text']):
        return 'illustrative', 'label', None
    if (TARGET.search(c['text']) or any(TARGET.search(x) for x in c['ctx'][-3:])) and not STRONG.search(c['text']):
        return 'target', 'target', None
    if c['file'] in noted and not STRONG.search(c['text']):
        return 'illustrative', 'section note', None
    return 'neither', '', None


def number_pools(runs):
    by_sec = load_runs(runs)
    pools = {}
    allnums = set()
    chap = collections.defaultdict(set)
    for sec, out in by_sec.items():
        n = nums_of(out)
        pools[('section', sec)] = n
        chap[sec[:2]] |= n
        allnums |= n
    for c, n in chap.items():
        pools[('chapter', c)] = n
    return pools                  # the book index restates; its figures are matched by hand (reviewed file)


def check(book, reviewed_path, runs, out=None):
    reviewed = (yaml.safe_load(open(reviewed_path)) or []) if reviewed_path and os.path.exists(reviewed_path) else []
    pools = number_pools(runs)
    noted = {os.path.basename(f) for f in glob.glob(os.path.join(book, '*.yaml')) if NOTE.search(norm(re.sub(r"\n\s*", ' ', open(f).read()).replace("''", "'")))}
    used = set()
    rows = []
    for c in claims_in(book):
        cls, rule, idx = classify(c, reviewed, pools, noted)
        if idx is not None:
            used.add(idx)
        row = dict(file=c['file'], where=c['path'].lstrip('.'), text=c['text'][:160],
                   figures=c['figures'], cls=cls, basis=rule)
        if idx is not None and reviewed[idx].get('note'):
            row['basis'] = 'reviewed: ' + reviewed[idx]['note']
        rows.append(row)
    stale = [e for i, e in enumerate(reviewed) if i not in used]
    by = collections.defaultdict(collections.Counter)
    for r in rows:
        m = re.match(r'(?:section|chapter)_(\d\d)', r['file'])
        by[m.group(1) if m else 'book'][r['cls']] += 1
    classes = ['measured', 'cited', 'derived', 'structural', 'target', 'illustrative', 'no_claim', 'neither']
    print('chapter\t' + '\t'.join(classes) + '\ttotal')
    tot = collections.Counter()
    for k in sorted(by):
        tot.update(by[k])
        print(k + '\t' + '\t'.join(str(by[k][c]) for c in classes) + f'\t{sum(by[k].values())}')
    print('all\t' + '\t'.join(str(tot[c]) for c in classes) + f'\t{sum(tot.values())}')
    for r in rows:
        if r['cls'] == 'neither':
            print('NEITHER\t' + r['file'] + '\t' + r['where'] + '\t' + r['text'])
    for e in stale:
        print('STALE\t' + e['file'] + '\t' + e['text'])
    if out:
        yaml.safe_dump(rows, open(out, 'w'), sort_keys=False, allow_unicode=True, width=200)
    ok = tot['neither'] == 0 and not stale
    print('PASS' if ok else 'FAIL', f'({sum(tot.values())} claims, {tot["neither"]} neither, {len(stale)} stale)')
    return ok


PAGE_KEY = re.compile(r'^\s*(?:- )?(estimated_pages|pages|estimated_total_pages|average_pages_per_section|page_range|'
                      r'total_pages|[\w.]+\.pages):\s*\S.*$')


def scalar_lines(lines):
    """Indexes of lines inside block scalars (code, folded prose): never page keys, whatever they say."""
    inside, ind = set(), None
    for i, l in enumerate(lines):
        if ind is not None:
            if not l.strip() or len(l) - len(l.lstrip()) > ind:
                inside.add(i)
                continue
            ind = None
        if re.search(r'(?:^|:|-)\s*[|>][-+]?\s*$', l):
            ind = len(l) - len(l.lstrip())
    return inside


def drop_pages(book):
    n = 0
    for f in sorted(glob.glob(os.path.join(book, '*.yaml'))):
        lines = open(f).read().split('\n')
        before = yaml.safe_load('\n'.join(lines))
        skip = scalar_lines(lines)
        keep = [l for i, l in enumerate(lines) if i in skip or not PAGE_KEY.match(l)]
        if len(keep) == len(lines):
            continue
        after = yaml.safe_load('\n'.join(keep))
        if strip_pages(before) != after:
            raise SystemExit(f'{f}: removing page lines changed something else')
        open(f, 'w').write('\n'.join(keep))
        n += len(lines) - len(keep)
    print(n, 'page lines removed')


def strip_pages(node):
    if isinstance(node, dict):
        return {k: strip_pages(v) for k, v in node.items() if not PAGE_KEY.match(f'{k}: x')}
    if isinstance(node, list):
        return [strip_pages(v) for v in node]
    return node


NOTE_TEXT = {'section': ('Figures in this section that are neither printed by its own code nor attributed to a named '
                         'source are illustrative values chosen to show the method, not measurements.'),
             'index': ('Figures in this chapter index that are neither printed by the chapter\'s code nor attributed '
                       'to a named source are illustrative values chosen to show the method, not measurements.')}


def add_note(path):
    """Put the note once at the start of a file: appended to the last paragraph of a section lead, else a
    callout first in the first part of the overview (or of prose_content); for a chapter index, appended to
    its description (or chapter_overview.purpose). Checks that nothing else changed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from emit import _wrap, WIDTH
    lines = open(path).read().split('\n')
    before = yaml.safe_load('\n'.join(lines))
    index = os.path.basename(path).startswith('chapter_')
    text = NOTE_TEXT['index' if index else 'section']
    if NOTE.search(norm(' '.join(lines))):
        return 'already'
    keys = [r'^  description: >$', r'^  purpose: >$'] if index else [r'^lead: >$']
    at = next((i for k in keys for i, l in enumerate(lines) if re.match(k, l)), None)
    if at is not None:
        ind = len(lines[at]) - len(lines[at].lstrip()) + 2
        k = at + 1
        while k < len(lines) and (not lines[k].strip() or len(lines[k]) - len(lines[k].lstrip()) >= ind):
            k += 1
        while not lines[k - 1].strip():
            k -= 1
        start = max([at + 1] + [i + 1 for i in range(at + 1, k) if not lines[i].strip()])   # the last paragraph
        para = norm(' '.join(lines[start:k])) + ' ' + text
        lines[start:k] = [' ' * ind + l for l in _wrap(para, WIDTH - ind)]
        where = lines[at].strip().rstrip(' >:')
    else:
        top = next(l for l in lines if l in ('overview:', 'prose_content:'))
        at = lines.index(top)
        b = next(i for i in range(at, len(lines)) if lines[i].strip() == 'blocks:')
        ind = len(lines[b]) - len(lines[b].lstrip()) + 2
        pad = ' ' * ind
        block = [pad + '- type: callout', pad + '  variant: note', pad + "  title: 'About the Figures'",
                 pad + '  text: >'] + [pad + '    ' + l for l in _wrap(text, WIDTH - ind - 4)]
        lines[b + 1:b + 1] = block
        where = 'callout in ' + top.rstrip(':')
    after = yaml.safe_load('\n'.join(lines))
    if where.startswith('callout'):
        def drop(n):                                 # remove the inserted callout (the first block list in order)
            if isinstance(n, dict):
                if 'blocks' in n:
                    first = n['blocks'].pop(0)
                    assert first.get('type') == 'callout' and first['text'].strip() == text, first
                    return True
                return any(drop(v) for v in n.values())
            if isinstance(n, list):
                return any(drop(v) for v in n)
            return False
        assert drop(after[top.rstrip(':')])
    else:
        node_a, node_b = (after['section_info'], before['section_info']) if where == 'description' else \
            (after['chapter_overview'], before['chapter_overview']) if where == 'purpose' else (after, before)
        key = 'lead' if where == 'lead' else where
        assert node_a[key] == node_b[key].rstrip('\n') + ' ' + text + '\n', (node_a[key][-200:], node_b[key][-200:])
        node_a[key] = node_b[key]
    if after != before:
        raise SystemExit(f'{path}: adding the note changed something else')
    open(path, 'w').write('\n'.join(lines))
    return where


if __name__ == '__main__':
    cmd = sys.argv[1:2]
    if cmd == ['list']:
        for c in claims_in(sys.argv[2]):
            print('\t'.join([c['file'], c['path'].lstrip('.'), ' | '.join(c['figures']), c['text']]))
    elif cmd == ['check']:
        a = sys.argv[2:]
        sys.exit(0 if check(a[0], a[1], a[2], a[3] if len(a) > 3 else None) else 1)
    elif cmd == ['note']:
        for f in sys.argv[2:]:
            print(os.path.basename(f), add_note(f))
    elif cmd == ['drop-pages']:
        drop_pages(sys.argv[2])
    else:
        sys.exit(__doc__)
