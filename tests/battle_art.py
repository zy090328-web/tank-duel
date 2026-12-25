# The pictures of a match: the three heroes that are pictures stand, turn and are sized as the old drawings, every state
# shows, colours can be told apart, a missing picture falls back to the old drawing, ?oldart=1 keeps the old look, and
# nothing but the look changes. Starts its own server on port 8814.
#   python3 tests/battle_art.py
#   python3 tests/battle_art.py --perf            time to draw one frame with five tanks, new and old (run it alone)
#   python3 tests/battle_art.py --shots FOLDER    the same scene, new and old, on four maps and two screens
import asyncio, glob, hashlib, os, re, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8814; URL = f'http://127.0.0.1:{PORT}/?nosplash=1'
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
# the same chances on every page, from when it is called (not before: two pages must not make up the same player)
SEED = "window.reseed = a => { Math.random = () => (a = (a * 16807) % 2147483647) / 2147483647; };"
READY = "Object.keys(__tank.sheets).length === 3"
# five tanks: a room of our own with four computer tanks. Then the clock and the game stand still, and only what a check asks for is drawn.
HOST = "(g) => { const T = __tank; T.setSettings(Object.assign({}, T.settings(), { game: g, terrain: true, soft: true, powerups: true, maps: 'all' })); T.net.goOnline(); T.net.hostGame(); }"
HOLD = """() => { window.requestAnimationFrame = () => 0; const at = 1e5; performance.now = () => at; const T = __tank; T.setWeatherOn(false);
  const cv = document.getElementById('game'), g = cv.getContext('2d'), k = cv.width / innerWidth;
  // a clean floor with one of each wall, and the tanks where they are put; tanks: [[x, y, angle, hero, {state}]]
  window.scene = (map, list, more = {}) => {
    reseed(9); T.loadMap(map); T.resetEntities();
    for (let r = 0; r < T.ROWS; r++) for (let c = 0; c < T.COLS; c++) { const i = r * T.COLS + c; T.walls[r][c] = false; T.soft[i] = T.crushed[i] = T.water[i] = T.grass[i] = 0; }
    for (const [r, c, kind] of more.walls || []) { const i = r * T.COLS + c; T.walls[r][c] = true; T.soft[i] = kind === 'soft' ? 1 : 0; T.crushed[i] = kind === 'shut' ? 1 : 0; }
    for (const a of [T.pickups, T.missiles, T.mines, T.bullets, T.lamps, T.barrels, T.portals, T.puddles, T.banks]) a.length = 0;
    T.artCache.clear(); dispatchEvent(new Event('resize'));
    T.tanksNow.forEach((t, i) => { const q = list[i]; Object.assign(t, { alive: !!q, inv: 0, cloak: 0, recoil: 0, power: null, gat: 0, shield: 0, armor: 0, reflect: 0, stun: 0, x: -9, y: -9, _rx: undefined }); if (q) Object.assign(t, { x: q[0], y: q[1], angle: q[2], skin: q[3] }, q[4]); });
    if (T.zed) T.tanksNow.forEach((t, i) => { T.zed[i] = (more.zed || []).includes(i) ? 1 : 0; });
    for (const n of ['pickups', 'missiles', 'mines']) for (const o of more[n] || []) T[n].push(o);
    T.tankLit = more.lit !== false; const rnd = Math.random; Math.random = () => 0.5; T.render(); T.render(); Math.random = rnd;      // (0.5: a shake left over moves nothing)
  };
  // pixels of a square of the arena, h cells to each side of (x, y)
  window.px = (x, y, h) => { const L = T.layout, s = Math.round(h * 2 * L.P * k); return g.getImageData(Math.round((L.AX + (x - h) * L.P) * k), Math.round((L.AY + (y - h) * L.P) * k), s, s); };
  window.sum = d => { let h = 7; const a = d.data; for (let i = 0; i < a.length; i++) h = (Math.imul(h, 31) + a[i]) | 0; return h; };
  window.differ = (a, b) => { let n = 0; for (let i = 0; i < a.data.length; i += 4) if (Math.abs(a.data[i] - b.data[i]) + Math.abs(a.data[i + 1] - b.data[i + 1]) + Math.abs(a.data[i + 2] - b.data[i + 2]) > 60) n++; return n / (a.data.length / 4); };
  window.mean = d => { const s = [0, 0, 0], a = d.data; for (let i = 0; i < a.length; i += 4) for (let c = 0; c < 3; c++) s[c] += a[i + c]; return s.map(v => v / (a.length / 4)); };
  window.alike = (a, b) => { let m = 0, sx = 0, sy = 0, xx = 0, yy = 0, xy = 0; for (let i = 0; i < a.data.length; i += 4) { const u = lum(a.data.slice(i, i + 3)), v = lum(b.data.slice(i, i + 3)); m++; sx += u; sy += v; xx += u * u; yy += v * v; xy += u * v; } return (xy - sx * sy / m) / Math.sqrt((xx - sx * sx / m) * (yy - sy * sy / m)); };
  window.lum = c => 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2];
}"""
# how a hero's own picture, turned, moved and scaled in all sorts of ways, fits what is on the screen
FIT = """([hero, row, angle]) => { const T = __tank; scene(2, [[5.5, 5.5, angle, hero]], { lit: false });
  const P = T.layout.P * document.getElementById('game').width / innerWidth, d = px(5.5, 5.5, 0.66), n = d.width, c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d', { willReadFrequently: true });
  const L = i => 0.3 * d.data[i] + 0.59 * d.data[i + 1] + 0.11 * d.data[i + 2];
  const score = (a, k, dx, dy) => { g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, n, n); g.translate(n / 2 + dx, n / 2 + dy); g.rotate(a + Math.PI / 2); const s = 1.2 * P * k;
    for (const q of [0, 1]) g.drawImage(T.sheets.tanks, q * 256, row * 256, 256, 256, -s / 2, -s / 2, s, s);
    const e = g.getImageData(0, 0, n, n).data; let m = 0, sx = 0, sy = 0, xx = 0, yy = 0, xy = 0;
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) { const i = (y * n + x) * 4; if (e[i + 3] < 250 || Math.hypot(x - n / 2, y - n / 2) < 0.24 * P) continue;
      const u = 0.3 * e[i] + 0.59 * e[i + 1] + 0.11 * e[i + 2], v = L(i); m++; sx += u; sy += v; xx += u * u; yy += v * v; xy += u * v; }
    return (xy - sx * sy / m) / Math.sqrt((xx - sx * sx / m) * (yy - sy * sy / m)); };
  const best = (list, f) => list.map(v => [f(v), v]).sort((a, b) => b[0] - a[0])[0];
  const turn = best([0, 1, 2, 3, 4, 5, 6, 7].map(i => i * 45), v => score(angle + v * Math.PI / 180, 1, 0, 0));
  const near = best([-8, -4, 0, 4, 8], v => score(angle + v * Math.PI / 180, 1, 0, 0)), size = best([0.9, 0.95, 1, 1.05, 1.1], v => score(angle, v, 0, 0)), off = [];
  for (let x = -4; x <= 4; x += 2) for (let y = -4; y <= 4; y += 2) off.push([x, y]);
  return { r: turn[0], turn: turn[1], near: near[1], size: size[1], off: best(off, v => score(angle, 1, v[0], v[1]))[1] }; }"""
# plays the same match from the same start, with the picture drawn as it goes
PLAY = """() => { const T = __tank; window.requestAnimationFrame = () => 0; const at = 1e5; performance.now = () => at; Date.now = () => 1.7e12; reseed(4242);
  T.setSettings(Object.assign({}, T.settings(), { game: 'dm', cpu: 3, terrain: true, soft: true, powerups: true, maps: 'classic' })); T.goMenu(); ['heavy', 'stealth', 'frost', 'heavy'].forEach((s, i) => i ? T.setCpuSkin && 0 : T.setMySkin(s)); T.beginFromMenu();
  const out = []; for (let i = 0; i < 2400; i++) { T.update(T.C.STEP); if (i % 6 === 0) { const s = Math.random; let n = 0; Math.random = () => (n = (n + 0.37) % 1); T.render(); Math.random = s; } if (i % 200 === 0) out.push(JSON.stringify([T.tanksNow.map(t => [t.x, t.y, t.angle, t.alive, t.power, t.recoil]), T.bullets.length, T.pickups.map(p => [p.x, p.y, p.type]), T.missiles.length, T.mines.length, T.scores, T.net.buildSnap()])); }
  return out; }"""

async def opened(br, old=False, size=(1180, 820), dpr=2, block=None, wait=True, **kw):
  ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, device_scale_factor=dpr, **kw); p = await ctx.new_page(); p.asked = []
  p.on('pageerror', lambda e: errors.append(str(e))); p.on('request', lambda r: p.asked.append(r.url))
  await p.add_init_script(SEED)
  if block: await p.route('**/assets/battle/**', block)
  await p.goto(URL + ('&oldart=1' if old else '')); await p.wait_for_function('window.__tank')
  if wait and not old and not block: await p.wait_for_function(READY)
  return p
async def five(p, game='dm', hold=True):
  await p.evaluate(HOST, game); await p.wait_for_function("__tank.net.mode === 'host' && !__tank.net.msg")
  await p.evaluate("__tank.applyMenu({ kind: 'bots', v: 4 }); __tank.net.hostStart()"); await p.wait_for_function("__tank.state === 'play' && __tank.tanksNow.length === 5")
  await p.wait_for_timeout(1300)                             # GO! has faded
  if hold: await p.evaluate(HOLD)
  return p

# ---- the same scene for pictures and for timing
SCENE = r"""([which, id]) => { const T = __tank; reseed(9); T.loadMap(id); T.resetEntities(); T.artCache.clear(); dispatchEvent(new Event('resize'));
  const open = [], used = []; for (let r = 1; r < T.ROWS - 1; r++) for (let c = 1; c < T.COLS - 1; c++) if (!T.walls[r][c]) open.push([c + .5, r + .5]);
  const cx = T.COLS / 2, cy = T.ROWS / 2; open.sort((a, b) => Math.hypot(a[0] - cx, a[1] - cy) - Math.hypot(b[0] - cx, b[1] - cy));
  const take = d => { const o = open.find(o => !used.some(u => Math.hypot(u[0] - o[0], u[1] - o[1]) < d)); used.push(o); return o; };
  // two corners are shut, as when sudden death closes in
  for (const [r, c] of [[0, 0], [0, 1], [0, 2], [1, 0], [2, 0]]) for (const [y, x] of [[r, c], [T.ROWS - 1 - r, T.COLS - 1 - c]]) { T.walls[y][x] = true; T.crushed[y * T.COLS + x] = 1; T.soft[y * T.COLS + x] = 0; T.water[y * T.COLS + x] = 0; T.grass[y * T.COLS + x] = 0; }
  dispatchEvent(new Event('resize'));
  const sk = ['heavy', 'stealth', 'frost', 'classic', 'heavy'], an = [-0.6, 0.5, 2.4, 3.6, 1.57];
  // all five where they can be seen: not in grass or in the dark
  T.tanksNow.forEach((t, i) => { Object.assign(t, { alive: true, cloak: 0, reveal: 0 }); const [x, y] = open.find(o => { Object.assign(t, { x: o[0], y: o[1] }); return !used.some(u => Math.hypot(u[0] - o[0], u[1] - o[1]) < 1.9) && !T.grass[(o[1] | 0) * T.COLS + (o[0] | 0)] && T.seenBy(0, t); }); used.push([x, y]); Object.assign(t, { x, y, angle: an[i], skin: sk[i], alive: true, inv: 0, cloak: 0, recoil: 0, power: null, gat: 0, shield: 0, stun: 0 }); });
  for (const n of ['pickups', 'missiles', 'mines', 'bullets']) T[n].length = 0;
  for (const k of ['laser', 'shield', 'bomb', 'gatling', 'homing', 'spread']) { const [x, y] = take(0.95); T.pickups.push({ x, y, type: k, age: 1.1 }); }
  ['homing', 'guided', 'bomb'].forEach((k, i) => { const [x, y] = take(0.95); T.missiles.push({ id: 900 + i, type: k, x, y, angle: -0.8 + i * 1.3, owner: i, target: 3, age: 0.4 }); });
  for (const i of [1, 3]) { const [x, y] = take(0.95); T.mines.push({ x, y, owner: i, armed: false, age: 0.1 }); }
  T.fireballs.length = 0; T.debris.length = 0; T.render(); T.render(); }"""
MAPSETS = [('normal', 2), ('snow', 3), ('sand', 4), ('dark', 31)]; SCREENS = [((1180, 820), 2), ((844, 390), 3)]
async def shots(br, folder):
  os.makedirs(folder, exist_ok=True)
  async def one(size, dpr, old):
    p = await five(await opened(br, old, size, dpr, has_touch=True), hold=False); await p.evaluate("window.requestAnimationFrame = () => 0; __tank.scores.fill(0)")
    for which, i in MAPSETS:
      await p.evaluate(SCENE, [which, i]); await p.wait_for_timeout(100)
      await p.screenshot(path=os.path.join(folder, f"{which}-{size[0]}x{size[1]}-{'old' if old else 'new'}.png"))
  await asyncio.gather(*(one(s, d, o) for s, d in SCREENS for o in (True, False)))
TIME = """() => { const T = __tank, g = document.getElementById('game').getContext('2d'), ms = [];
  for (let i = 0; i < 40; i++) { T.tanksNow.forEach((t, k) => { t.angle += 0.05; t.recoil = (i + k) % 9 ? 0 : 1; }); T.tankLit = true; const a = performance.now(); T.render(); g.getImageData(0, 0, 1, 1); if (i > 7) ms.push(performance.now() - a); }
  return ms; }"""
async def perf(br):
  median = lambda v: sorted(v)[len(v) // 2]
  print('one frame, milliseconds: middle and slowest twentieth (new against old, taken in turns)')
  for size, dpr in SCREENS:
    pages = [await five(await opened(br, old, size, dpr, has_touch=True), hold=False) for old in (True, False)]
    for p in pages: await p.evaluate("window.requestAnimationFrame = () => 0")
    for which, i in MAPSETS:
      ms = [[], []]
      for p in pages: await p.evaluate(SCENE, [which, i])
      for turn in range(6):
        for k in ((0, 1) if turn % 2 else (1, 0)): ms[k] += await pages[k].evaluate(TIME)
      a, b = median(ms[0]), median(ms[1]); hi = [sorted(m)[int(len(m) * 0.95)] for m in ms]
      print(f'{size[0]}x{size[1]} {which:7} old {a:5.1f} / {hi[0]:5.1f}   new {b:5.1f} / {hi[1]:5.1f}   {100 * (b - a) / a:+.0f}%', flush=True)
    for p in pages: await p.context.close()

async def files(br):
  text = open(os.path.join(ROOT, 'index.html'), encoding='utf8').read(); names = dict(re.findall(r"(\w+): '([0-9a-f]{10})'", re.search(r'const BATTLE_PICS = \{(.*?)\}', text).group(1)))
  have = sorted(os.path.basename(f) for f in glob.glob(os.path.join(ROOT, 'assets/battle/*'))); check(have == sorted(f'{n}.{h}.webp' for n, h in names.items()) and len(have) == 3, 'the folder holds just the three sheets the page names', have)
  total = 0
  for n, h in names.items():
    r = urllib.request.urlopen(f'http://127.0.0.1:{PORT}/assets/battle/{n}.{h}.webp'); b = r.read(); total += len(b)
    check(r.headers['content-type'] == 'image/webp' and hashlib.sha256(b).hexdigest()[:10] == h and b'EXIF' not in b and b'XMP ' not in b, f'{n} is served, has the hash in its name and no metadata')
  check(total < 200 * 1024, f'all of them together are small ({total // 1024} KB)')
  old = await opened(br, True); await old.wait_for_load_state('networkidle'); check(not [u for u in old.asked if '/battle/' in u], '?oldart=1 loads none of them'); await old.context.close()

  p = await opened(br, wait=False); await p.goto(URL + '&oldmenu=1'); p.asked.clear(); await p.reload(); await p.wait_for_load_state('networkidle'); a = [u for u in p.asked if '/battle/' in u]
  await p.evaluate('__tank.beginFromMenu()'); await p.wait_for_function(READY); check(not a, 'with the canvas menu they are fetched as a match begins'); await p.context.close()

async def looks(br):
  N, O = await asyncio.gather(five_of(br, False), five_of(br, True))
  for row, hero in enumerate(('heavy', 'stealth', 'frost')):
    for a in (0, 1.5708, 2.5, -0.7):
      f = await N.evaluate(FIT, [hero, row, a]); check(f['r'] > 0.8 and f['turn'] == 0 and f['near'] == 0 and f['size'] == 1 and f['off'] == [0, 0], f'{hero} facing {a:.2f}: the way, the middle and the size are right', f)
  pair = lambda js, *a: asyncio.gather(N.evaluate(js, *a), O.evaluate(js, *a))
  a, b = await pair("() => ['classic', 'scout', 'engineer'].map(s => { scene(2, [[5.5, 5.5, 0.6, s, { recoil: 0.5 }]]); return sum(px(5.5, 5.5, 0.9)); })"); check(a == b and len(set(a)) > 1, 'every other hero is drawn as before, to the pixel', (a, b))
  a, b = await pair("() => { scene(2, [[5.5, 5.5, 0.6, 'heavy']]); return sum(px(5.5, 5.5, 0.9)); }"); check(a != b, 'and Heavy is not (so the check above means something)')
  # states, each against the same tank without it
  st = await N.evaluate("""() => { const out = {}; for (const s of ['heavy', 'stealth', 'frost']) { const at = (o, h = 0.9) => { scene(2, [[5.5, 5.5, 0, s, o]]); return px(5.5, 5.5, h); }, rest = at({}), o = out[s] = {};
    for (const [n, v] of Object.entries({ cloak: { cloak: 2 }, shield: { shield: 1 }, armour: { armor: 2 }, gatling: { power: 'gatling' }, carrying: { power: 'laser' }, recoil: { recoil: 1 }, stun: { stun: 1 } })) o[n] = differ(rest, at(v));
    scene(2, []); const none = px(5.5, 5.5, 0.9); const now = performance.now; const seen = [0, 110].map(ms => { performance.now = () => 1e5 + ms; return differ(none, at({ inv: 2 }, 0.9)); }); performance.now = now; o.flicker = Math.abs(seen[0] - seen[1]); o.body = differ(none, rest); o.faint = differ(none, at({ cloak: 2 }));
  } return out; }""")
  for s, o in st.items():
    check(all(o[k] > 0.004 for k in ('cloak', 'shield', 'armour', 'gatling', 'carrying', 'recoil')), f'{s}: cloak, shield, armour, gatling, a carried power-up and a shot all show', o)
    check(o['flicker'] > 0.05 and o['faint'] < o['body'] * 0.8, f'{s}: blinks while it cannot be hurt, and is faint when cloaked', o)
  # the gun slides back into the turret, the hull stays; and the flash is at the gun's own mouth
  r = await N.evaluate("""() => { const T = __tank, out = {}; for (const [s, m] of [['heavy', 0.42], ['stealth', 0.58], ['frost', 0.53]]) { scene(2, [[5.5, 5.5, 0, s]], { lit: false }); const a = px(5.5 - 0.25, 5.5, 0.12), b = px(5.5 + m, 5.5, 0.05);
    scene(2, [[5.5, 5.5, 0, s, { recoil: 1 }]], { lit: false }); const at = d => alike(a, px(5.5 - 0.25 + d, 5.5, 0.12)); out[s] = [at(0) - Math.max(at(-0.06), at(0.06), at(-0.03), at(0.03)), lum(mean(px(5.5 + m, 5.5, 0.05))) - lum(mean(b))]; } return out; }""")
  check(all(v[0] > 0 and v[1] > 40 for v in r.values()), 'a shot moves the gun, not the hull, and flashes at its mouth', r)
  # whose tank it is: the mark on the turret and the line round the body, for every hero and player
  r = await N.evaluate("""() => { const T = __tank, rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), bad = []; for (const m of [2, 3, 4]) for (const s of ['heavy', 'stealth', 'frost']) { scene(m, [0, 1, 2, 3, 4].map(i => [1.5 + i * 2, 5.5, 0.4, s]));
    for (let i = 0; i < 5; i++) { const near = c => T.COL.pens.slice(0, 5).map(p => rgb(p).reduce((q, v, k) => q + (v - c[k]) ** 2, 0)).reduce((q, v, k, all) => v < all[q] ? k : q, 0);
      if (near(mean(px(1.5 + i * 2 + 0.02, 5.5 + 0.03, 0.035))) !== i) bad.push([m, s, i, mean(px(1.5 + i * 2 + 0.02, 5.53, 0.035))]); } } return bad; }"""); check(r == [], 'the mark on the turret is plainly the player\'s colour, for each hero, player and kind of ground', r)
  # power-ups and weapons
  more = """{ pickups: ['laser', 'homing', 'guided', 'shield', 'spread', 'mine', 'pierce', 'bomb', 'gatling'].map((type, i) => ({ x: 1.5 + i, y: 2.5, type, age: 1.1 })), missiles: ['homing', 'guided', 'bomb', 'homing'].map((type, i) => ({ id: 900 + i, type, x: 1.5 + i * 2, y: 4.5, angle: i, owner: i, target: 0, age: 0.4 })), mines: [0, 1, 2].map(i => ({ x: 1.5 + i * 2, y: 6.5, owner: i, armed: false, age: 0.1 })) }"""
  js = "() => { scene(2, [], " + more + "); return [[...Array(9).keys()].map(i => sum(px(1.5 + i, 2.5, 0.4))), [0, 1, 2, 3].map(i => sum(px(1.5 + i * 2, 4.5, 0.3))), [0, 1, 2].map(i => sum(px(1.5 + i * 2, 6.5, 0.3)))]; }"
  a, b = await pair(js); check(all(x != y for p, q in zip(a, b) for x, y in zip(p, q)) and all(len(set(p)) == len(p) for p in a), 'every power-up, bomb, missile and mine is a picture, no two alike')
  # a mine is as easy to find as it was
  a, b = await pair("() => [2, 3, 4].flatMap(m => [{ armed: false, age: 0.1, owner: 1 }, { armed: true, age: 50, owner: 0 }].map(q => { scene(m, []); const f = px(3.5, 6.5, 0.3); scene(m, [], { mines: [{ x: 3.5, y: 6.5, ...q }] }); const d = px(3.5, 6.5, 0.3); let s = 0; for (let i = 0; i < d.data.length; i++) s += Math.abs(d.data[i] - f.data[i]); return Math.round(s / d.data.length * 100) / 100; }))"); print('mines, new and old:', a, b); check(all(0.7 < x / y < 1.4 for x, y in zip(a, b)), 'a mine stands out from the ground about as much as the old one', (a, b))
  # walls
  r = await N.evaluate("""() => [2, 3, 4, 0].map(m => { const w = []; for (const [k, c] of [['hard', 2], ['soft', 5], ['shut', 8]]) for (const d of [0, 1]) for (const e of [0, 1]) w.push([2 + d, c + e, k]); scene(m, [[2.5, 6.5, 0.4, 'heavy'], [5.5, 6.5, 0.4, 'stealth'], [8.5, 6.5, 0.4, 'frost']], { walls: w });
    return { hard: mean(px(3, 2.8, 0.7)), soft: mean(px(6, 2.8, 0.7)), shut: mean(px(9, 2.8, 0.7)), top: lum(mean(px(3, 2.8, 0.7))), tanks: [2.5, 5.5, 8.5].map(x => lum(mean(px(x, 6.5, 0.24)))), max: (() => { const d = px(3, 2.8, 0.7).data; let q = 0; for (let i = 0; i < d.length; i += 4) q += lum([d[i], d[i + 1], d[i + 2]]) > 170 ? 1 : 0; return q / (d.length / 4); })() }; })""")
  far = lambda p, q: sum((x - y) ** 2 for x, y in zip(p, q)) ** 0.5
  for name, o in zip(('mist', 'snow', 'sand', 'rain'), r):
    check(o['top'] < min(o['tanks'][0], o['tanks'][2]) + 1 and o['max'] < 0.2, f'{name}: a wall is darker than the tanks, with little that is bright', (round(o['top']), [round(v) for v in o['tanks']], round(o['max'], 2)))
    check(o['shut'][0] > o['shut'][2] * 1.3 and far(o['shut'], o['hard']) > 25 and far(o['soft'], o['hard']) > 8, f'{name}: solid, breakable and shut walls differ', [[round(v) for v in o[k]] for k in ('hard', 'soft', 'shut')])
  # tanks turned into zombies look as they did
  await asyncio.gather(N.context.close(), O.context.close())
  N, O = await asyncio.gather(five_of(br, False, 'zombie'), five_of(br, True, 'zombie')); pair = lambda js: asyncio.gather(N.evaluate(js), O.evaluate(js))
  a, b = await pair("() => ['heavy', 'stealth', 'frost'].map(s => { scene(2, [null, [5.5, 5.5, 0.6, s]], { zed: [1] }); return sum(px(5.5, 5.5, 0.9)); })"); check(a == b and len(set(a)) == 1, 'a hero turned into a zombie looks as every zombie does', (a, b))
  a, b = await pair("() => { scene(2, [null, [5.5, 5.5, 0.6, 'frost']], { zed: [0] }); return sum(px(5.5, 5.5, 0.9)); }"); check(a != b, 'and one that is not yet caught is a picture')
  await asyncio.gather(N.context.close(), O.context.close())
async def five_of(br, old, game='dm', **kw): return await five(await opened(br, old, **kw), game)

ALL = "() => { scene(2, [[1.5, 2.5, 0.4, 'heavy'], [3.5, 2.5, 1, 'stealth'], [5.5, 2.5, 2, 'frost', { recoil: 1 }], [7.5, 2.5, 3, 'classic']], { pickups: [{ x: 2.5, y: 5.5, type: 'bomb', age: 1.1 }], missiles: [{ id: 9, type: 'homing', x: 4.5, y: 5.5, angle: 1, owner: 0, target: 1, age: 0.4 }], mines: [{ x: 6.5, y: 5.5, owner: 1, armed: false, age: 0.1 }] }); return [[1.5, 2.5], [3.5, 2.5], [5.5, 2.5], [7.5, 2.5], [2.5, 5.5], [4.5, 5.5], [6.5, 5.5]].map(([x, y]) => sum(px(x, y, 0.8))); }"
async def missing(br):
  held = []
  async def hold(route): held.append(route)
  async def junk(route): await (route.fulfill(status=200, content_type='image/webp', body=b'RIFF0000WEBPnot a picture') if 'tanks' in route.request.url else route.continue_())
  old, gone, late, bad = await asyncio.gather(five_of(br, True), five_of(br, False, block=lambda r: r.abort()), five_of(br, False, block=hold), five_of(br, False, block=junk))
  want = await old.evaluate(ALL)
  check(await gone.evaluate(ALL) == want and await gone.evaluate('Object.keys(__tank.sheets).length') == 0, 'with no pictures to be had, everything on the floor is drawn as before, to the pixel')
  check(len(held) == 3 and await late.evaluate(ALL) == want, 'and so it is while they are still on their way')
  for r in held: await r.continue_()
  await late.wait_for_function(READY); new = await late.evaluate(ALL); check([a != b for a, b in zip(new, want)] == [True, True, True, False, True, True, True], 'as soon as they are there they are used, in the middle of a match', new)
  await bad.wait_for_function("Object.keys(__tank.sheets).length === 2"); r = await bad.evaluate(ALL); check([a == b for a, b in zip(r, want)] == [True, True, True, True, False, False, False], 'one broken picture leaves only its own things as they were')
  for p in (old, gone, late, bad): await p.context.close()

async def same_game(br):
  N, O = await asyncio.gather(opened(br, False, dpr=1), opened(br, True, dpr=1)); a, b = await asyncio.gather(N.evaluate(PLAY), O.evaluate(PLAY))
  k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None); check(len(a) == 12 and k is None and len(set(a)) == 12, 'twenty seconds of the same match go the same way, new look or old: places, shots, scores and what is sent to guests', k)
  await asyncio.gather(N.context.close(), O.context.close())

async def main():
  srv = start()
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows'])
      if '--shots' in sys.argv: return await shots(br, sys.argv[sys.argv.index('--shots') + 1])
      if '--perf' in sys.argv: return await perf(br)
      await files(br); await asyncio.gather(looks(br), missing(br)); await same_game(br); await br.close()
  finally: srv.terminate()
  for e in errors: print('ERROR', e)
  if errors or check.failed: print('SOME FAILED'); sys.exit(1)
  print('ALL PASS')
asyncio.run(main())
