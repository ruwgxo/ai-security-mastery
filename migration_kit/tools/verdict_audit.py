"""List and test every Python deliverable function that returns a verdict (added for the decision-logic audit).

A verdict is a decision someone acts on: promote, page, alert, block, escalate, allow, a severity or risk level,
a policy action, a pass/fail gate. A function is listed when any rule below matches (the rule is reported):
  enum      its return annotation names an Enum (from any deliverable) whose members are verdict words
  record    its return annotation names a dataclass/NamedTuple whose fields carry a verdict
            (verdict, action, decision, level, severity, status, tier, recommendation, should_*, is_alert ...)
  literal   it returns a verdict word directly (a string literal or an Enum member)
  gate      it returns (not reasons, reasons): a pass/fail with the reasons it failed
  bool      it returns bool and its name asks a verdict question (should_*, is_alert, *_page, *_block ...)
  typename  its return annotation names a deliverable class called *Verdict, *Decision, *Alert, *Disposition,
            *Recommendation, *Classification, *Assessment, *Level, *Tier, *Severity, GateReport or GateResult
  name      it is named for a verdict, decision or readiness (whatever it returns or prints), or it returns str,
            a list of str, a dict or (bool, ...) and its name says it decides (classify, *_level, severity, recommend, decision, verdict, *_action, actions_for, gate, tier, triage, route)
  dict      it returns a dict literal with a verdict key
  flow      a verdict word appears in what it returns, directly or through a local assigned from one
Annotations inside Optional[...], List[...], Tuple[...] and unions count.

  python3 tools/verdict_audit.py list BOOK_DIR                 every listed function, one line each (TSV)
  python3 tools/verdict_audit.py test BOOK_DIR CASES.yaml OUT [PREFIX]   extract every deliverable into OUT, run the
                                                               cases, write OUT/verdict_audit.json and print the
                                                               table (only keys starting with PREFIX); exit 1 if a
                                                               case fails or a listed function has no entry in
                                                               CASES.yaml

CASES.yaml maps 'SS.SS filename::qualname' to either
  {not_a_verdict: reason}                    listed by a rule but returns no decision (sample data, a transport ack)
or {setup: python run before each case, cases: [...], na: {category: reason}}
                                           every category in CATEGORIES is covered by a case or marked n/a
Each case: {category, run: python statements that set r (may import the module), expect: python expression on r}
or {category, run, raises: ExceptionName}. A case runs in a fresh interpreter in the deliverable folder.
"""
import ast, glob, json, os, re, subprocess, sys, textwrap
import yaml

CATEGORIES = ['empty', 'class_missing', 'tie', 'on_threshold', 'spike_vs_sustained', 'nan_none']
WORDS = {'promote', 'page', 'alert', 'block', 'escalate', 'allow', 'deny', 'flag', 'review', 'quarantine',
         'throttle', 'warn', 'warning', 'critical', 'high', 'medium', 'low', 'rollback', 'retrain', 'reject',
         'approve', 'monitor', 'investigate', 'redact', 'pass', 'fail', 'go', 'no_go', 'candidate_wins',
         'inconclusive', 'stopped_regression', 'exhausted', 'fail_open', 'fail_closed', 'shed', 'degrade',
         'sanitise', 'sanitize', 'challenge', 'hold', 'benign', 'malicious', 'suspicious', 'elevated', 'severe'}
FIELDS = re.compile(r'^(verdict|action|decision|level|severity|status|tier|risk_level|risk_tier|recommendation|'
                    r'disposition|outcome|policy|policy_action|state|alert|alerted|is_alert|page|block|blocked|'
                    r'escalate|promote|allow|allowed|fire|fires|triggered|should_\w+|go_no_go|passed|verdict_\w+|'
                    r'\w+_verdict|\w+_action|\w+_level|\w+_tier|flagged|is_flagged|anomalous|is_anomalous|is_anomaly|'
                    r'detected|is_detected|is_attack|is_malicious|is_bot|is_sybil|is_campaign|is_member|'
                    r'is_regression|regressed|retrain|should_retrain|fired|exhausted|admitted|admit|\w+_status|category|breach|breached)$')
TYPENAME = re.compile(r'(Verdict|Decision|Alert|Disposition|Recommendation|Classification|Assessment|Level|Tier|'
                      r'Severity|GateReport|GateResult)$')
NAMEV = re.compile(r'(classify|blocklist|_level$|^level_|severity|recommend|decision|verdict|_action|actions_for|^gate$|_gate$|'
                   r'tier|triage|^route|_route)')
BOOLNAME = re.compile(r'(^_?should_|^check_alert|_route_to|_detected$|^is_alert|^is_blocked|^is_allowed|^alert|_alert$|page|block|escalat|promot|'
                      r'^allow|_allow|^passes|^passed|^is_go|^fire|triggered|^is_malicious|^is_attack)')


def deliverables(book):
    """(section 'SS.SS', yaml path, filename, code) for every .py deliverable."""
    for f in sorted(glob.glob(os.path.join(book, 'section_*.yaml'))):
        sec = os.path.basename(f)[8:13].replace('_', '.')
        for x in yaml.safe_load(open(f)).get('deliverables') or []:
            fn = str(x.get('filename') or '')
            if 'code' in x and fn.endswith('.py'):
                yield sec, f, fn, x['code']


def type_index(mods):
    """class name -> ('enum', member words) or ('record', field names), across every deliverable."""
    idx = {}
    for _, _, _, tree in mods:
        for n in ast.walk(tree):
            if not isinstance(n, ast.ClassDef):
                continue
            bases = {ast.unparse(b) for b in n.bases}
            if any('Enum' in b for b in bases):
                vals = set()
                for s in n.body:
                    if isinstance(s, ast.Assign):
                        for t in s.targets:
                            if isinstance(t, ast.Name): vals.add(t.id.lower())
                        if isinstance(s.value, ast.Constant) and isinstance(s.value.value, str):
                            vals.add(s.value.value.lower())
                idx.setdefault(n.name, ('enum', set()))[1].update(vals)
            else:
                flds = {s.target.id for s in n.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
                flds |= {s.name for s in n.body if isinstance(s, ast.FunctionDef)
                         and any(ast.unparse(d) == 'property' for d in s.decorator_list)}
                if flds:
                    kind, old = idx.get(n.name, ('record', set()))
                    if kind == 'record': idx[n.name] = ('record', old | flds)
    return idx


def verdict_enum(idx, name):
    e = idx.get(name)
    return e and e[0] == 'enum' and len(e[1] & WORDS) >= 2


def verdict_record(idx, name):
    e = idx.get(name)
    if not e or e[0] != 'record': return False
    return any(FIELDS.match(f) for f in e[1])


def returns(fn):
    """Return nodes of fn itself, not of nested functions."""
    out, stack = [], list(fn.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)): continue
        if isinstance(n, ast.Return) and n.value is not None: out.append(n)
        stack.extend(ast.iter_child_nodes(n))
    return out


def rule(fn, idx):
    ann = ast.unparse(fn.returns) if fn.returns else ''
    names = set(re.findall(r'[A-Za-z_]\w*', ann))
    for nm in sorted(names):
        if verdict_enum(idx, nm): return 'enum', nm
    for nm in sorted(names):
        if verdict_record(idx, nm): return 'record', nm
    for nm in sorted(names):
        if TYPENAME.search(nm) and nm in idx: return 'typename', nm
    for r in returns(fn):
        v = r.value
        cands = [v] + (list(v.elts) if isinstance(v, ast.Tuple) else []) + \
                ([v.body, v.orelse] if isinstance(v, ast.IfExp) else [])
        for c in cands:
            if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.lower() in WORDS:
                return 'literal', c.value
            if isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name) and verdict_enum(idx, c.value.id):
                return 'literal', ast.unparse(c)
        if isinstance(v, ast.Dict):
            for k in v.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and FIELDS.match(k.value):
                    return 'dict', k.value
    for r in returns(fn):                            # a gate: return (not reasons, reasons)
        v = r.value
        if isinstance(v, ast.Tuple) and len(v.elts) == 2 and isinstance(v.elts[0], ast.UnaryOp) \
                and isinstance(v.elts[0].op, ast.Not) and ast.unparse(v.elts[0].operand) == ast.unparse(v.elts[1]):
            return 'gate', ast.unparse(v.elts[1])[:40]
    if ann == 'bool' and BOOLNAME.search(fn.name):
        return 'bool', fn.name
    if re.search(r'(verdict|decide|decision|readiness|ready|go_no_go)', fn.name, re.I):
        return 'name', fn.name                       # named for a verdict, whatever it returns (or prints)
    if re.fullmatch(r'(str|Optional\[str\]|List\[str\]|list\[str\]|Dict|dict|tuple\[bool, .*\]|Tuple\[bool, .*\]|)', ann) \
            and NAMEV.search(fn.name) and returns(fn):
        return 'name', fn.name
    def vlit(c):
        return ((isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.lower() in WORDS) or
                (isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name) and verdict_enum(idx, c.value.id)))
    held = set()
    for n in ast.walk(fn):
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value is not None \
                and any(vlit(c) for c in ast.walk(n.value)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                held |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
    for r in returns(fn):
        for c in ast.walk(r.value):
            if vlit(c) or (isinstance(c, ast.Name) and c.id in held):
                return 'flow', ast.unparse(c)[:40]
    return None


def listing(book):
    mods = []
    for sec, f, fn, code in deliverables(book):
        mods.append((sec, f, fn, ast.parse(code)))
    idx = type_index(mods)
    rows = []
    for sec, f, fn, tree in mods:
        def visit(body, prefix):
            for n in body:
                if isinstance(n, ast.ClassDef):
                    visit(n.body, prefix + n.name + '.')
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if n.name in ('demo', 'main') or n.name.startswith('print_') or n.name.startswith('render'):
                        continue
                    m = rule(n, idx)
                    if m: rows.append(dict(key=f'{sec} {fn}::{prefix}{n.name}', section=sec, file=fn,
                                           func=prefix + n.name, rule=m[0], why=m[1], yaml=f))
        visit(tree.body, '')
    return rows


RUNNER = r'''
import json, math, sys, traceback
import os
sys.path.insert(0, os.getcwd())          # the deliverable's own folder first (a collision subfolder)
case = json.loads(sys.argv[1])
ns = {'math': math, 'nan': float('nan')}
try:
    exec(case['run'], ns)
    if case.get('raises'):
        res = dict(ok=False, got='no exception')
    else:
        r = ns['r']
        ok = bool(eval(case['expect'], ns))
        res = dict(ok=ok, got=repr(r)[:300])
except Exception as e:
    if case.get('raises') and type(e).__name__ == case['raises']:
        res = dict(ok=True, got=type(e).__name__ + ': ' + str(e)[:200])
    else:
        res = dict(ok=False, got='EXC ' + type(e).__name__ + ': ' + str(e)[:200],
                   tb=traceback.format_exc()[-800:])
print('@@' + json.dumps(res))
'''


def extract(book, out):
    '''Write every deliverable to OUT/<filename>. A filename an earlier section already used goes to
    OUT/<section file stem>/<filename> (as run_deliverables.py does) and is reported as a collision.'''
    os.makedirs(out, exist_ok=True)
    seen, where, coll = {}, {}, []
    for sec, f, fn, code in deliverables(book):
        rel = fn
        if fn in seen:
            coll.append((fn, seen[fn], sec))
            rel = os.path.join(os.path.basename(f)[:-5], fn)
        seen.setdefault(fn, sec)
        where[(sec, fn)] = rel
        p = os.path.join(out, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w').write(code)
    for fn, a, b in coll:
        print(f'COLLISION {fn}: sections {a} and {b}')
    return where, coll


def test(book, cases_path, out, only=''):
    rows = [r for r in listing(book) if r['key'].startswith(only)]
    where, coll = extract(book, out)
    cases = yaml.safe_load(open(cases_path)) or {}
    py = os.environ.get('PYTHON') or sys.executable
    runner = os.path.join(out, '_verdict_runner.py')
    open(runner, 'w').write(RUNNER)
    report, bad = [], 0
    listed = {r['key'] for r in rows}
    for k in sorted(k for k in set(cases) - listed if k.startswith(only)):
        print('STALE entry (no longer listed):', k); bad += 1
    for r in rows:
        e = cases.get(r['key'])
        line = dict(r, results=[])
        if e is None:
            line['state'] = 'MISSING'; bad += 1
        elif 'not_a_verdict' in e:
            line['state'] = 'not a verdict'; line['reason'] = e['not_a_verdict']
        else:
            cov = {c['category'] for c in e.get('cases', [])} | set(e.get('na') or {})
            line['missing_categories'] = [c for c in CATEGORIES if c not in cov]
            line['na'] = e.get('na') or {}
            for c in e.get('cases', []):
                d = os.path.join(out, os.path.dirname(where[(r['section'], r['file'])]))
                env = dict(os.environ, PYTHONPATH=os.path.abspath(out), PYTHONHASHSEED='0', MPLBACKEND='Agg')
                run = textwrap.dedent(e.get('setup', '')) + '\n' + textwrap.dedent(c['run'])
                p = subprocess.run([py, runner, json.dumps(dict(c, run=run))], cwd=d,
                                   capture_output=True, text=True, timeout=300, env=env)
                got = [l for l in p.stdout.splitlines() if l.startswith('@@')]
                res = json.loads(got[-1][2:]) if got else dict(ok=False, got='no result: ' + p.stderr[-400:])
                line['results'].append(dict(category=c['category'], name=c.get('name', ''), **res))
            fails = [x for x in line['results'] if not x['ok']]
            line['state'] = 'FAIL' if fails or line['missing_categories'] else 'PASS'
            bad += bool(fails or line['missing_categories'])
        report.append(line)
    json.dump(dict(collisions=coll, functions=report), open(os.path.join(out, 'verdict_audit.json'), 'w'), indent=1)
    for line in report:
        n = len(line['results']); ok = sum(x['ok'] for x in line['results'])
        extra = line.get('reason', '') or ', '.join(f"{x['category']}:{x['name']} -> {x['got']}"
                                                    for x in line['results'] if not x['ok'])
        if line.get('missing_categories'): extra += ' missing ' + ','.join(line['missing_categories'])
        print(f"{line['state']:13} {line['key']:80} {ok}/{n} {extra[:300]}")
    verdicts = [l for l in report if l['state'] in ('PASS', 'FAIL')]
    bad += len(coll)
    print(f"{len(coll)} filename collisions; {len(rows)} listed; {len(verdicts)} verdict functions; "
          f"{sum(l['state'] == 'PASS' for l in verdicts)} PASS; {bad} problems")
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1] == 'list':
        for r in listing(sys.argv[2]):
            print(f"{r['key']}\t{r['rule']}\t{r['why']}")
    elif sys.argv[1] == 'test':
        sys.exit(test(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else ''))
    else:
        raise SystemExit(__doc__)
