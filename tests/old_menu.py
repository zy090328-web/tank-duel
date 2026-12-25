# The older tests tap the canvas menu, so they open the page with ?oldmenu=1. This runs them as they are and adds it
# to every address they open.
#   python3 tests/old_menu.py                     every older test, one after the other, with the servers they need
#   python3 tests/old_menu.py modes.py keys.py    only these
#   python3 tests/old_menu.py -j3                 three at a time (some measure timing: run what fails again on its own)
#   python3 tests/old_menu.py --one modes.py ...  one test, no server started, any arguments passed on
# run_test.py reads /home/claude/tests/mockpeer.js: copy tests/mockpeer.js there first.
import glob, os, re, runpy, signal, subprocess, sys, tempfile, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
NEW = {'old_menu.py', 'menu_html.py', 'splash.py', 'online_pages.py', 'battle_art.py', 'frames.py'}          # not older tests
OWN = {'accounts.py', 'auto_route.py', 'board.py', 'lines.py', 'server_guard.py', 'maps_check.py'}   # start what they need
# measurements that print figures and need servers of their own: port -> extra settings
EXTRA = {'compare.py': {8803: {'TEST_LAG_MS': '60'}}, 'smooth.py': {8801: {'TEST_LAG_MS': '60'}, 8802: {'TEST_LAG_MS': '60'}},
         'diag.py': {8804: {}}, 'lag.py': {8791: {'TEST_LAG_MS': '60'}}, 'lan.py': {8805: {'TEST_LAG_MS': '60'}}, 'run_test.py': {8765: {}}}

def with_flag(url):
  if not re.match(r'(https?|file):', url) or 'oldmenu=' in url: return url
  base, _, frag = url.partition('#')
  return base + ('&' if '?' in base else '?') + 'oldmenu=1' + ('#' + frag if frag else '')

def one(argv):
  from playwright import async_api, sync_api
  for page in (async_api.Page, sync_api.Page):
    real = page.goto
    page.goto = (lambda real: lambda self, url, **k: real(self, with_flag(url), **k))(real)
  sys.argv = [os.path.join(HERE, argv[0])] + argv[1:]
  sys.path.insert(0, HERE)
  runpy.run_path(sys.argv[0], run_name='__main__')

def serve(port, extra):
  p = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    env=dict(os.environ, PORT=str(port), DATA_DIR=tempfile.mkdtemp(), TEST_HOOKS='1', **extra))
  for _ in range(50):
    try: urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  raise SystemExit(f'no server on port {port}')

def fixed_ports(name):
  text = open(os.path.join(HERE, name)).read()
  if name in EXTRA: return list(EXTRA[name])
  if name in OWN: return [int(p) for p in re.findall(r'PORT = (\d+)', text)]
  return [] if 'sys.argv[1]' in text else [8790]              # takes an address: gets a port of its own

def every(names, jobs):
  out = tempfile.mkdtemp(prefix='oldmenu-'); bad = []; busy = set(); ready = threading.Condition(); free = iter(range(8820, 8900))
  print('logs in', out, flush=True)
  def run(name):
    ports = fixed_ports(name)
    with ready:
      ready.wait_for(lambda: not busy & set(ports)); busy.update(ports)
      port = 0 if ports or name in OWN else next(free)
    args = [f'http://127.0.0.1:{port}/'] if port else []
    servers = [] if name in OWN else [serve(p, EXTRA.get(name, {}).get(p, {})) for p in ports or [port]]
    log = os.path.join(out, name + '.log'); t = time.time()
    try:
      with open(log, 'w') as f:
        try: code = subprocess.run([sys.executable, os.path.abspath(__file__), '--one', name, *args], cwd=out, stdout=f, stderr=subprocess.STDOUT, timeout=600).returncode
        except subprocess.TimeoutExpired: code = 'timeout'
    finally:
      for s in servers: s.send_signal(signal.SIGTERM); s.wait()
      with ready: busy.difference_update(ports); ready.notify_all()
    text = open(log).read()
    fails = [l for l in text.splitlines() if l.startswith('FAIL')]
    ok = code == 0 and not fails
    if not ok: bad.append(name)
    lines = [f"{'ok  ' if ok else 'BAD '} {name}  exit {code}, {len(re.findall('^PASS', text, re.M))} passed, {len(fails)} failed, {time.time() - t:.0f} s"] + ['      ' + l for l in fails]
    if code and not fails: lines += ['      ' + l for l in text.splitlines()[-3:]]
    print('\n'.join(lines), flush=True)
  with ThreadPoolExecutor(jobs) as pool: list(pool.map(run, names))
  print('all fine' if not bad else 'not fine: ' + ' '.join(sorted(bad)))
  return bool(bad)

if __name__ == '__main__':
  a = sys.argv[1:]
  jobs = int(a.pop(0)[2:]) if a and re.match(r'-j\d', a[0]) else 1
  if a[:1] == ['--one']: one(a[1:])
  else: sys.exit(every(a or sorted(set(map(os.path.basename, glob.glob(os.path.join(HERE, '*.py')))) - NEW), jobs))
