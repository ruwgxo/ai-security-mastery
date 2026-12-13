"""Run extracted python blocks: in section order (shared namespace) and standalone.
Usage: run_blocks.py BLOCKDIR OUTDIR PYTHON"""
import sys, os, re, json, glob, subprocess, collections
bd, out, py = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
secs = collections.OrderedDict()
for p in sorted(glob.glob(bd + '/*.py'), key=lambda p: (os.path.basename(p).rsplit('.', 2)[0], int(p.rsplit('.', 2)[1]))):
    secs.setdefault(os.path.basename(p).rsplit('.', 2)[0], []).append(p)
INORDER = r'''
import sys, io, json, signal, traceback, contextlib
res = []; ns = {'__name__': '__main__'}
def alarm(*a): raise TimeoutError('block timeout')
signal.signal(signal.SIGALRM, alarm)
for p in sys.argv[1:]:
    buf = io.StringIO(); err = None
    signal.alarm(300)
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(open(p).read(), p, 'exec'), ns)
    except BaseException as e:
        err = type(e).__name__ + ': ' + str(e)[:300]
    signal.alarm(0)
    try:
        import matplotlib.pyplot as plt; plt.close('all')
    except Exception: pass
    res.append(dict(block=p.split('/')[-1], ok=err is None, err=err, stdout=buf.getvalue()[-4000:]))
sys.__stdout__.write('\n@@RESULT@@' + json.dumps(res))
'''
env = dict(os.environ, MPLBACKEND='Agg', OMP_NUM_THREADS='1', PYTHONHASHSEED='0')
R = {'inorder': {}, 'standalone': {}}
for s, ps in secs.items():
    wd = os.path.join(out, 'wd_' + s); os.makedirs(wd, exist_ok=True)
    r = subprocess.run([py, '-c', INORDER] + [os.path.abspath(p) for p in ps], cwd=wd, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, timeout=3600)
    try: R['inorder'][s] = json.loads(r.stdout.split('@@RESULT@@')[-1])
    except Exception: R['inorder'][s] = [dict(block='?', ok=False, err='runner crashed: ' + r.stderr[-300:], stdout='')]
    for p in ps:
        wd2 = os.path.join(out, 'sa_' + s); os.makedirs(wd2, exist_ok=True)
        try:
            q = subprocess.run([py, os.path.abspath(p)], cwd=wd2, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, timeout=300)
            rc, e = q.returncode, (q.stderr.strip().split('\n') or [''])[-1][:200]
        except subprocess.TimeoutExpired: rc, e = 'timeout', ''
        R['standalone'][os.path.basename(p)] = dict(rc=rc, err=e)
    io = R['inorder'][s]
    print(s, len(ps), 'blocks; in order ok', sum(x['ok'] for x in io), '; standalone exit0', sum(R['standalone'][os.path.basename(p)]['rc'] == 0 for p in ps), flush=True)
json.dump(R, open(os.path.join(out, 'results.json'), 'w'), indent=1)
