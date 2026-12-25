# What a frame of a match has to do. A wall that breaks, a ring that closes or a kill does not hold the match up; what is
# painted anew in places looks like what is painted as a whole; the screen is drawn in one go; and a device that cannot
# keep up gets fewer pixels. Clocks are made up, so a slow computer finds the same. Starts its own server on port 8815.
#   python3 tests/frames.py
#   python3 tests/frames.py --time     measures, by the real clock: a broken wall, a closing ring, a new round, an ordinary frame
#                                      (run it alone; ROOT=FOLDER before it measures the version in that folder)
import asyncio, json, os, re, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
ROOT = os.environ.get('ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8815; URL = f'http://127.0.0.1:{PORT}/?nosplash=1'
errors = []
def check(cond, msg, more=''):
  print(('PASS ' if cond else 'FAIL ') + msg + ('' if cond or more == '' else f'  ({more})'), flush=True)
  if not cond: check.failed = True
check.failed = False
def start():
  p = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=dict(os.environ, PORT=str(PORT), DATA_DIR=tempfile.mkdtemp(), TEST_HOOKS='1'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  for _ in range(50):
    try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  raise SystemExit('no server')
# the page draws a frame only when it is told to: beat(ms) is one refresh of the screen, ms after the one before
CLOCK = """(() => { let cb = null; window.__t = 1000; window.requestAnimationFrame = f => { cb = f; return 1; };
  window.beat = (ms = 1000 / 60) => { __t += ms; const f = cb; cb = null; if (f) f(__t); };
  window.reseed = a => { Math.random = () => (a = (a * 16807) % 2147483647) / 2147483647; }; })();"""
OURS = "Object.defineProperty(navigator, 'webdriver', { get: () => false });"        # (a browser driven by a script is not given fewer pixels)
MATCH = """([map, game, weather]) => { reseed(4242); const T = __tank; let now = 1e5; performance.now = () => now += 0.01;
  T.setSettings(Object.assign({}, T.settings(), { game, cpu: 3, terrain: true, soft: true, powerups: true, maps: 'classic', diff: 'hard' })); T.setWeatherOn(weather); T.goMenu(); T.beginFromMenu(); T.loadMap(map); T.resetEntities(); T.state = 'play'; dispatchEvent(new Event('resize'));
  const cv = document.getElementById('game'), g = cv.getContext('2d');
  // the same moment, drawn again and again; the picture of it; how two of them differ
  window.still = (n = 1) => { const r = Math.random, p = performance.now; Math.random = () => 0.5; performance.now = () => 2e5; for (let i = 0; i < n; i++) T.render(); Math.random = r; performance.now = p; };
  window.shot = () => g.getImageData(0, 0, cv.width, cv.height).data;
  window.apart = (a, b) => { let sum = 0, far = 0; for (let i = 0; i < a.length; i++) { const d = Math.abs(a[i] - b[i]); sum += d; if (d > 24) far++; } return { mean: +(sum / a.length).toFixed(4), far }; };
  window.cell = (T.PX * cv.width / innerWidth) ** 2;
  window.paints = f => { const a = T.painted; f(); return T.painted - a; };
  const far = i => Math.hypot(i % T.COLS + 0.5 - T.tanksNow[0].x, ((i / T.COLS) | 0) + 0.5 - T.tanksNow[0].y);
  window.soft = () => [...T.soft.keys()].filter(i => T.soft[i] && T.walls[(i / T.COLS) | 0][i % T.COLS]).sort((a, b) => far(a) - far(b));       // breakable walls, the nearest first
  window.whole = () => { dispatchEvent(new Event('resize')); still(2); return shot(); }; }"""

async def opened(br, size=(844, 390), dpr=2, q='', init='', ctx=None):
  ctx = ctx or await br.new_context(viewport={'width': size[0], 'height': size[1]}, device_scale_factor=dpr, has_touch=True); p = await ctx.new_page()
  p.on('pageerror', lambda e: errors.append(str(e))); await p.add_init_script(CLOCK + init); await p.goto(URL + q)
  await p.wait_for_function("window.__tank && Object.keys(__tank.sheets).length === 3", polling=30); return p

async def patches(br):
  for map, name, flip in [(2, 'mist', 0), (31, 'dark, rain', 0), (3, 'snow', 0), (4, 'sand', 0), (12, 'embers', 0), (24, 'large, followed', 0), (23, 'large, sand', 0)]:
    p = await opened(br); await p.evaluate(MATCH, [map, 'dm', False])
    r = await p.evaluate("""() => { const T = __tank, out = {}; for (let i = 0; i < 6; i++) beat(); for (let i = 0; i < 400 && paints(beat); i++);
      out.idle = paints(() => { for (let i = 0; i < 20; i++) still(); });
      const s = soft(); out.soft = s.length; out.one = paints(() => { T.breakWall(s[0]); still(); }) / cell; out.more = paints(() => { for (const i of s.slice(1, 6)) T.breakWall(i); still(); }) / cell;
      still(2); const a = shot(); out.apart = apart(a, whole()); return out; }""")
    check(r['idle'] == 0, f'{name}: nothing that stands still is painted again', r)
    check(0 < r['one'] < 12 and r['more'] < 12 * 5, f'{name}: a wall that breaks costs a few cells of painting', r)
    check(r['apart']['mean'] < 0.02 and r['apart']['far'] < 120, f'{name}: and it looks as if the map had been painted anew', r)
    await p.context.close()

async def rings(br):
  for rounds in [[(2, 'mist'), (1, 'snow, the round after')], [(31, 'dark, rain')], [(24, 'large, followed'), (25, 'large, the round after')]]:
    p = await opened(br)
    for map, name in rounds:
      await p.evaluate(MATCH, [map, 'classic', False])
      r = await p.evaluate("""() => { const T = __tank, out = { most: 0, rings: 0 }, C = T.C; T.tanksNow.forEach(t => { t.inv = 1e9; }); for (let i = 0; i < 400 && (paints(beat) || i < 6); i++);
        T.roundT = C.SUDDEN_DEATH_TIME - 0.05; let was = T.sdClosed; const each = [];
        for (let i = 0; i < 60 * (C.SHRINK_INTERVAL * 2 + 0.3) && T.state === 'play'; i++) { T.tanksNow.forEach(t => { t.x = T.COLS / 2; t.y = T.ROWS / 2; t.inv = 9; }); const n = paints(beat); each.push(n); if (T.sdClosed !== was) { was = T.sdClosed; out.rings++; out.shut = Math.max(out.shut || 0, n); } }
        out.most = Math.max(...each); out.bit = 384 * 384; out.state = T.state; for (let i = 0; i < 4; i++) still(); const a = shot(); out.apart = apart(a, whole()); return out; }""")
      check(r['rings'] == 2 and r['shut'] <= r['bit'] and r['most'] <= r['bit'], f'{name}: a closing ring is painted ahead, a little in every frame', r)
      check(r['apart']['mean'] < 0.02 and r['apart']['far'] < 120, f'{name}: and it looks as if the map had been painted anew', r)
    await p.context.close()
  p = await opened(br); await p.evaluate(MATCH, [24, 'dm', False])
  r = await p.evaluate("""() => { const T = __tank; let n = 0; while (n < 400 && (paints(beat) || n < 6)) n++; const me = T.tanksNow[0]; me.x = T.COLS - 2; me.y = T.ROWS - 2; return { n, then: paints(() => { for (let i = 0; i < 3; i++) beat(); }) }; }""")
  check(5 < r['n'] < 400 and r['then'] == 0, 'large map: painted before the view gets there', r); await p.context.close()

async def kills(br):
  p = await opened(br); await p.evaluate(MATCH, [2, 'dm', True])
  r = await p.evaluate("""() => { const T = __tank; for (let i = 0; i < 30; i++) beat(); const a = T.roundT; T.kill(T.tanksNow[1], 0); const h = T.hitstop; for (let i = 0; i < 6; i++) beat(); return { dead: !T.tanksNow[1].alive, h, went: +(T.roundT - a).toFixed(4) }; }""")
  check(r['dead'] and r['h'] > 0 and abs(r['went'] - 0.1) < 0.009, 'a kill does not stop the clock', r); await p.context.close()

# after its first look at the screen's canvas a frame must not go back to another one (a graphics chip would have to put the screen away and fetch it again)
SPY = """() => { const main = document.getElementById('game'), P = CanvasRenderingContext2D.prototype; window.seen = null;
  for (const n of ['fill', 'stroke', 'fillRect', 'strokeRect', 'clearRect', 'drawImage', 'fillText', 'strokeText']) { const f = P[n]; P[n] = function (...a) { if (window.seen) { const m = this.canvas === main; if (m) seen.main++; else if (seen.main) seen.back.push(n); else seen.other++; if (n === 'drawImage' && Math.max(a[0].width, a[0].height) > 2600) seen.big++; } return f.apply(this, a); }; } }"""
async def one_go(br):
  for map, name in [(2, 'mist'), (31, 'dark, rain'), (4, 'sand'), (24, 'large, followed')]:
    p = await opened(br, size=(1180, 820)); await p.evaluate(MATCH, [map, 'dm', True]); await p.evaluate(SPY)
    r = await p.evaluate("""() => { const T = __tank; for (let i = 0; i < 260; i++) { T.update(T.C.STEP); if (i % 20 === 0) T.render(); } still(3); seen = { main: 0, other: 0, back: [], big: 0 }; still(); return seen; }""")
    check(r['main'] > 40 and not r['back'] and not r['big'], f'{name}: the screen is drawn in one go, from small pictures', {k: (v[:6] if k == 'back' else v) for k, v in r.items()}); await p.context.close()

async def words(br):
  p = await opened(br, size=(1180, 820)); await p.evaluate(MATCH, [2, 'classic', False])
  r = await p.evaluate("""() => { let texts = 0; const P = CanvasRenderingContext2D.prototype, f = P.fillText; P.fillText = function (...a) { texts++; return f.apply(this, a); };
    dispatchEvent(new Event('resize')); still(); const a = shot(), first = texts; still(2); texts = 0; still(); return { first, then: texts, apart: apart(a, shot()) }; }""")
  check(r['first'] > 8 and r['then'] == 0 and r['apart']['far'] == 0 and r['apart']['mean'] < 0.02, 'words that stay the same are kept as pictures, and look the same', r); await p.context.close()

# cost(k): milliseconds a frame takes on a made-up device when k of all pixels are drawn; hz: its screen; cap: it is held at that rate
RUN = """([secs, cost, hz, cap]) => { const T = __tank, cv = document.getElementById('game'), full = innerWidth * Math.min(devicePixelRatio, 2.5), dt = 1000 / hz, held = cap ? 1000 / cap : dt, f = eval(cost), log = []; let t = 0, w = cv.width;
  while (t < secs * 1000) { const gap = Math.max(held, Math.ceil(f((cv.width / full) ** 2) / dt - 1e-9) * dt); beat(gap); t += gap; if (cv.width !== w) { w = cv.width; log.push(+(w / full).toFixed(2)); } }
  return { log, now: +(cv.width / full).toFixed(2), every: T.pace.every, lit: T.tankLit }; }"""
async def pace(br):
  async def device(cost, hz=60, cap=0, secs=24, dpr=2, q='', init=OURS, visits=1):
    ctx = await br.new_context(viewport={'width': 600, 'height': 400}, device_scale_factor=dpr, has_touch=True); out = []
    for _ in range(visits):
      p = await opened(br, q=q, init=init, ctx=ctx); await p.evaluate(RUN, [2.5, '(k => 5)', hz, cap]); menu = await p.evaluate(RUN, [0.1, '(k => 5)', hz, cap])
      await p.evaluate("() => { const T = __tank; T.setSettings(Object.assign({}, T.settings(), { game: 'dm', cpu: 3, maps: 'classic' })); T.goMenu(); T.beginFromMenu(); T.state = 'play'; }")
      r = await p.evaluate(RUN, [secs, cost, hz, cap]); r['menu'] = menu['now']; out.append(r); await p.close()
    await ctx.close(); return out
  a, b = await asyncio.gather(device('(k => 8)', secs=12), device('(k => 2 + 22 * k)', secs=14, visits=2))
  check(a[0]['log'] == [] and a[0]['now'] == 1 and a[0]['lit'], 'a device that keeps up gets every pixel', a)
  check(b[0]['log'] == [0.8] and b[0]['now'] == 0.8, 'one that does not gets fewer, no more than it takes', b)
  check(b[1]['menu'] == 1 and b[1]['log'] == [0.8] and b[1]['now'] == 0.8, 'its next match starts like that; its menus stay sharp', b)
  a, b = await asyncio.gather(device('(k => 4 + 56 * k)', secs=22), device('(k => 8)', cap=30, secs=14))
  check(a[0]['now'] == 0.5 and len(a[0]['log']) <= 3 and not a[0]['lit'], 'a very slow one gets a quarter of them, and flat tanks', a)
  check(b[0]['log'] == [] and b[0]['lit'], 'one that is held at 30 frames a second is left alone', b)
  a, b = await asyncio.gather(device('(k => 30)', visits=2), device('(k => 40 * k)', dpr=1, secs=16))
  check(a[0]['log'][-1:] == [1] and a[0]['now'] == 1 and a[1]['log'] == [], 'if fewer pixels do not help, all of them come back for good', a)
  check(b[0]['now'] == 0.7, 'an ordinary screen is never drawn coarser than 0.7', b)
  a, d, b, c = await asyncio.gather(device('(k => 9 * k)', hz=144, secs=9), device('(k => 2 + 22 * k)', hz=120, secs=22), device('(k => 40 * k)', q='&sharp=1', secs=9), device('(k => 40 * k)', init='', secs=9))
  check(a[0]['log'] == [] and a[0]['every'] == 2, 'a 144 Hz screen that cannot be served every time is served every second time', a)
  check(d[0]['every'] == 2 and d[0]['now'] == 0.8 and len(d[0]['log']) == 1, 'a 120 Hz one that is too slow even for that gets fewer pixels, no more than it takes', d)
  check(b[0]['log'] == [] and c[0]['log'] == [], '?sharp=1, or a browser driven by a script, keeps every pixel', [b, c])
  p = await opened(br, q='&perf=1'); await p.evaluate(MATCH, [2, 'dm', True]); t = await p.evaluate("() => { for (let i = 0; i < 190; i++) beat(); return document.getElementById('perf').textContent; }")
  check(re.match(r'60 fps, slowest frame 17 ms\ncode [\d.]+ ms, at most [\d.]+ ms\n1688x780, 100%, screen 60 Hz$', t), '?perf=1 shows how it is running', t); await p.context.close()
  p = await opened(br); await p.evaluate("() => { for (let i = 0; i < 70; i++) beat(); }"); check(await p.evaluate("!document.getElementById('perf')"), 'and nothing is shown without it'); await p.context.close()

# the real clock: how long the page's own work takes in a frame in which something happens, and how long the next frame then keeps one waiting
WATCH = """(() => { const raf = window.requestAnimationFrame.bind(window); window.frames_ = []; window.todo = null; let last = 0;
  window.requestAnimationFrame = cb => raf(t => { const T = window.__tank, k = T ? T.sdClosed : 0, a = performance.now(); let name = ''; if (todo) { name = todo[0]; todo[1](); todo = null; } cb(t);
    if (T && T.sdClosed > k) name = 'ring'; if (frames_.length) frames_[frames_.length - 1].wait = t - last; frames_.push({ name, ms: performance.now() - a, wait: 0 }); last = t; if (window.hold) hold(); });
  window.reseed = a => { Math.random = () => (a = (a * 16807) % 2147483647) / 2147483647; }; })();"""
TIME = """async map => { reseed(4242); const T = __tank, nap = ms => new Promise(r => setTimeout(r, ms)); T.setSettings(Object.assign({}, T.settings(), { game: 'classic', cpu: 3, terrain: true, soft: true, powerups: true, maps: 'classic', diff: 'hard' })); T.goMenu(); T.beginFromMenu(); T.loadMap(map); T.resetEntities(); T.state = 'play'; dispatchEvent(new Event('resize'));
  window.hold = () => { if (T.state === 'play') T.tanksNow.forEach(t => { t.inv = 9; t.x = T.COLS / 2; t.y = T.ROWS / 2; }); };
  const soft = () => [...T.soft.keys()].filter(i => T.soft[i] && T.walls[(i / T.COLS) | 0][i % T.COLS]).sort((a, b) => Math.hypot(a % T.COLS - T.COLS / 2, a / T.COLS - T.ROWS / 2) - Math.hypot(b % T.COLS - T.COLS / 2, b / T.COLS - T.ROWS / 2));
  await nap(1500); frames_.length = 0; for (let i = 0; i < 3; i++) { todo = ['wall', () => T.breakWall(soft()[0])]; await nap(350); } todo = ['five walls', () => soft().slice(0, 5).forEach(i => T.breakWall(i))]; await nap(350);
  T.roundT = T.C.SUDDEN_DEATH_TIME - 0.2; await nap(T.C.SHRINK_INTERVAL * 2000 + 700); todo = ['new round', () => T.startRound()]; await nap(500);
  const out = {}; for (const f of frames_) (out[f.name || 'the rest'] = out[f.name || 'the rest'] || []).push(f); const mid = l => l.sort((a, b) => a - b)[l.length >> 1], top = l => Math.max(...l);
  return Object.entries(out).map(([k, l]) => `${k}: ${(k === 'the rest' ? mid : top)(l.map(f => f.ms)).toFixed(1)} (${(k === 'the rest' ? mid : top)(l.map(f => f.wait)).toFixed(0)})`).join(', '); }"""
async def times(br):
  print('ms of work in the frame (and until the next one); of several the longest, of the rest the middle one')
  for size, dpr, map in [((1180, 820), 2, 3), ((1180, 820), 2, 31), ((844, 390), 3, 4), ((844, 390), 3, 24)]:
    ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, device_scale_factor=dpr, has_touch=True); p = await ctx.new_page(); await p.add_init_script(WATCH); await p.goto(URL)
    await p.wait_for_function("window.__tank && Object.keys(__tank.sheets).length === 3"); print(f'{size[0] * dpr}x{size[1] * dpr}, map {map}:', await p.evaluate(TIME, map), flush=True); await ctx.close()

async def main():
  srv = start()
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows'])
      if '--time' in sys.argv: await times(br)
      else:
        only = [a for a in sys.argv[1:] if not a.startswith('-')]
        await asyncio.gather(*(f(br) for f in (patches, rings, kills, one_go, words, pace) if not only or f.__name__ in only))
        check(not errors, 'no page errors', errors[:3])
      await br.close()
  finally: srv.terminate()
asyncio.run(main())
sys.exit(1 if check.failed else 0)
