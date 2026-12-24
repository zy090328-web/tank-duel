# The opening: plays once when the page is opened on the home menu, lets nothing through to the menu, leaves nothing
# behind, loads only the pictures it needs, and works without pictures or sound.
# Starts its own server on port 8807 with a fresh data folder. python3 tests/splash.py
#   python3 tests/splash.py --shots FOLDER     only take pictures of it at 0, 1.4, 2.1 and 3.0 seconds
import asyncio, glob, hashlib, json, os, re, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8807; URL = f'http://127.0.0.1:{PORT}/'
errors = []
def check(cond, msg, more=''):
  print(('PASS ' if cond else 'FAIL ') + msg + ('' if cond or more == '' else f'  ({more})'), flush=True)
  if not cond: check.failed = True
check.failed = False
def start():
  p = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=dict(os.environ, PORT=str(PORT), DATA_DIR=tempfile.mkdtemp(), TEST_HOOKS='1'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  for _ in range(50):
    try: urllib.request.urlopen(URL + 'healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  raise SystemExit('no server')
# counts: the opening's end, sounds started, and anything that reaches the menu
WATCH = """window.ends = []; window.sounds = 0; window.t0 = 0; window.leaks = [];
document.addEventListener('tankduel:splash-done', () => ends.push(performance.now()));
for (const C of [window.AudioBufferSourceNode, window.OscillatorNode]) if (C) { const s = C.prototype.start; C.prototype.start = function (...a) { window.sounds++; return s.apply(this, a); }; }
addEventListener('DOMContentLoaded', () => { for (const id of ['menu', 'game', 'accountbtn']) for (const t of ['click', 'pointerdown', 'keydown']) document.getElementById(id).addEventListener(t, e => leaks.push(id + ' ' + t), true); });"""
UP = "!!document.getElementById('splash')"
AFTER = """() => { const T = window.__tank, pts = [[.5,.5],[.1,.3],[.9,.9],[.02,.02],[.4,.8]].map(([x, y]) => document.elementFromPoint(innerWidth * x, innerHeight * y));
  return { gone: !document.getElementById('splash') && !T.splashUp, ends: ends.length, leaks, state: T.state, step: T.menuStep, game: T.settings().game, account: !document.getElementById('account').hidden,
    free: pts.every(n => n && (T.menuUp ? n.closest('#menu') : n.id === 'game' || n.id === 'accountbtn')), inert: document.getElementById('menu').inert || document.getElementById('accountbtn').inert }; }"""
SIZES = [(844, 390), (932, 430), (1180, 820), (1366, 768), (390, 844)]

async def shots(br, folder):
  os.makedirs(folder, exist_ok=True)
  async def one(size):
    ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True, device_scale_factor=2); p = await ctx.new_page()
    await p.goto(URL); await p.wait_for_load_state('networkidle'); await p.wait_for_timeout(300)
    for at in (0, 1.4, 2.1, 3.0):
      if at == 1.4: await p.touchscreen.tap(size[0] / 2, size[1] / 2)
      # held still at exactly this moment (the end is a timer of its own, so be quick)
      if at: await p.evaluate("ms => { for (const a of document.getElementById('splash').getAnimations({ subtree: true })) { a.pause(); a.currentTime = ms; } }", at * 1000)
      await p.screenshot(path=os.path.join(folder, f'splash-{size[0]}x{size[1]}-{at:.1f}s.png'))
    await ctx.close()
  for size in SIZES: await one(size)

async def main():
  srv = start()
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-background-timer-throttling', '--disable-renderer-backgrounding'])
      if sys.argv[1:2] == ['--shots']: await shots(br, sys.argv[2]); return
      async def page(name, size=(1180, 820), query='', before='', route=None, **more):
        ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True, **more); p = await ctx.new_page(); p.asked = []
        p.on('request', lambda r: p.asked.append(r.url)); p.on('pageerror', lambda e: errors.append(f'{name}: {e}'))
        await p.add_init_script(WATCH + before)
        if route: await p.route('**/assets/splash/*', route)
        await p.goto(URL + query, wait_until='domcontentloaded'); await p.wait_for_function('window.__tank'); await p.wait_for_timeout(350); return p
      ev = lambda p, js, a=None: p.evaluate(js, a)
      async def ended(p, secs=8):
        try: await p.wait_for_function('ends.length > 0', timeout=secs * 1000)
        except Exception: pass
        await p.wait_for_timeout(350); return await ev(p, AFTER)
      good = lambda a: a['gone'] and a['ends'] == 1 and not a['leaks'] and a['state'] == 'title' and a['step'] == 'mode' and a['game'] == 'classic' and a['free'] and not a['inert'] and not a['account']

      async def full():
        for size in ((1180, 820), (390, 844)):
          p = await page(f'full {size}', size); x, y = size[0] * .4, size[1] * .8
          wait = [await ev(p, UP), await ev(p, 'ends.length'), await ev(p, 'sounds')]
          top = await ev(p, "() => { const s = document.getElementById('splash'), b = s.getBoundingClientRect(), v = document.createElement('div'); v.style.cssText = 'position:fixed;height:100vh'; document.body.append(v); const h = v.offsetHeight; v.remove(); return [b.top, b.left, b.width === innerWidth, b.height === h, document.elementFromPoint(innerWidth / 2, innerHeight / 2) === s]; }")
          await ev(p, "() => { document.getElementById('splash').addEventListener('click', () => { window.t0 = window.t0 || performance.now(); }, true); }")
          await p.touchscreen.tap(x, y); a = await ended(p); took = await ev(p, '(ends[0] - t0) / 1000')
          check(wait == [True, 0, 0] and top == [0, 0, True, True, True], f'{size}: it waits for a tap, over the whole screen', [wait, top])
          check(good(a) and 4.0 < took < 4.6 and await ev(p, 'sounds') == 3, f'{size}: played to the end with its sound, then the menu, once, nothing left over it', [a, took])
          await p.wait_for_timeout(700); check(await ev(p, 'ends.length') == 1 and not await ev(p, UP), f'{size}: it does not come back')
          if size[0] > size[1]:
            await p.tap('#menu [data-v="dm"]'); check(await ev(p, '__tank.menuStep') == 'who', 'the menu takes a tap straight after it')
            await p.tap('#menu .player[data-v="1"]'); await p.tap('#menu .start'); await p.wait_for_timeout(200); await ev(p, '__tank.goMenu()'); await p.wait_for_timeout(200)
            check(await ev(p, '__tank.state') == 'title' and not await ev(p, UP), 'back from a match: it is not played again')
          await p.context.close()

      async def taps():
        x, y = 470, 650                                        # on top of a mode's tile
        for name, wait, again in (('skipped half-way', 900, 1), ('two taps in a row', 0, 1), ('three taps in a row', 0, 2)):
          p = await page(name); await p.touchscreen.tap(x, y); await p.wait_for_timeout(wait)
          for _ in range(again): await p.touchscreen.tap(x, y) if await ev(p, UP) else None
          a = await ended(p, 2); check(good(a), f'{name}: the menu comes once and no button of it is pressed', a); await p.context.close()
        # someone who goes on tapping after it is skipped: none of it reaches the menu, until 0.4 seconds without a tap
        for gap in (0, 60, 150, 300):
          p = await page(f'six taps {gap}')
          for _ in range(6 if gap < 150 else 9): await p.touchscreen.tap(590, 700); await p.wait_for_timeout(gap)
          shut = await ev(p, "[ends.length, document.getElementById('menu').inert]"); await p.wait_for_timeout(400); a = await ended(p, 2); check(good(a) and shut == [1, True], f'tapping on fast ({gap} ms between taps): the menu stays shut, and on its first page', [shut, a])
          await p.touchscreen.tap(470, 650); check(await ev(p, '__tank.menuStep') == 'who', f'and takes the next tap ({gap} ms)'); await p.context.close()
        p = await page('double click'); await p.mouse.dblclick(x, y); a = await ended(p, 2); check(good(a), 'a double click', a); await p.context.close()
        # a tap that begins on the opening and ends once it has gone
        p = await page('late tap'); await ev(p, "document.addEventListener('tankduel:splash-done', () => { window.wasDown = true; })")
        await p.mouse.click(x, y); await p.wait_for_timeout(3700); await p.mouse.down()
        await p.wait_for_function('ends.length > 0'); await p.mouse.up(); await p.wait_for_timeout(400); a = await ev(p, AFTER)
        check(good(a), 'a press held past the end of it does not press what is under it', a)
        await p.mouse.click(x, y); check(await ev(p, '__tank.menuStep') == 'who', 'the next one does'); await p.context.close()

      async def keys():
        for key in ('Enter', 'Space'):
          p = await page(key); await p.keyboard.press(key); on = [await ev(p, UP), await ev(p, 'ends.length')]; a = await ended(p)
          check(on == [True, 0] and good(a), f'{key} plays it, and the menu comes once', [on, a]); await p.context.close()
          p = await page(key + ' x4')
          for _ in range(4): await p.keyboard.press(key)       # play, skip, and two more while it fades out
          a = await ended(p, 2); check(good(a), f'{key} pressed again and again: skipped, and the menu is not pressed', a); await p.context.close()
        p = await page('Escape'); await p.keyboard.press('Escape'); a = await ended(p, 2); check(good(a), 'Escape skips it before it starts', a); await p.context.close()
        p = await page('Escape later'); await p.keyboard.press('Enter'); await p.wait_for_timeout(700); await p.keyboard.press('Escape'); a = await ended(p, 2); check(good(a), 'Escape half-way', a); await p.context.close()
        p = await page('held'); await p.keyboard.down('Enter')
        for _ in range(12): await p.keyboard.down('Enter'); await p.wait_for_timeout(20)
        on = await ev(p, UP); await p.keyboard.up('Enter'); await p.keyboard.press('Escape'); a = await ended(p, 2); check(on and good(a), 'Enter held down plays it and no more', a); await p.context.close()
        p = await page('others'); was = await ev(p, 'JSON.stringify(__tank.settings())')
        for k in ('g', 'c', 'o', 'p', 'm', 'n', 'b', '3', 'ArrowRight', 'Tab', 'Tab'): await p.keyboard.press(k)
        inside = await ev(p, "document.getElementById('menu').contains(document.activeElement)"); up = await ev(p, UP); await p.keyboard.press('Escape'); a = await ended(p, 2)
        check(up and was == await ev(p, 'JSON.stringify(__tank.settings())') and not inside and good(a), 'no other key gets to the menu', [up, inside, a]); await p.context.close()

      async def sound():
        p = await page('muted', before="localStorage.setItem('tankduel-muted', '1');"); await p.keyboard.press('Enter'); await p.wait_for_timeout(300)
        check(await ev(p, UP) and await ev(p, 'sounds') == 0, 'muted: no sound', await ev(p, 'sounds')); await p.context.close()
        p = await page('no audio', before='window.AudioContext = window.webkitAudioContext = undefined;'); await p.keyboard.press('Enter'); await p.wait_for_timeout(300); up = await ev(p, UP); await p.keyboard.press('Enter'); a = await ended(p, 2)
        check(up and good(a), 'a device without sound: it plays all the same', a); await p.context.close()
        # against the game's explosion, at the end of the game's own chain
        p = await page('volume')
        await ev(p, "() => { const T = __tank; T.audioInit(); const { actx, out } = T.audio, s = actx.createScriptProcessor(1024, 1, 1); window.rec = []; s.onaudioprocess = e => rec.push(...e.inputBuffer.getChannelData(0)); out.connect(s); s.connect(actx.destination); window.keep = s; }")
        loud = "() => { const n = __tank.audio.actx.sampleRate / 5 | 0; let m = 0; for (let i = 0; i + n <= rec.length; i += n >> 1) { let q = 0; for (let j = i; j < i + n; j++) q += rec[j] * rec[j]; m = Math.max(m, q / n); } rec = []; return 10 * Math.log10(m + 1e-12); }"
        await p.mouse.click(500, 500); await ended(p); jet = await ev(p, loud); await ev(p, '__tank.sfx.boom()'); await p.wait_for_timeout(1000); boom = await ev(p, loud)
        check(boom - 9 < jet < boom + 2.5, 'it is about as loud as an explosion in the game', f'{jet:.1f} against {boom:.1f} dB'); await p.context.close()

      async def pictures():
        name = lambda u: re.search(r'splash/([\w-]+)\.', u).group(1); got = lambda p: sorted({name(u) for u in p.asked if '/assets/splash/' in u})
        p = await page('wide'); check(got(p) == ['hangar-far', 'hangar-far-lit', 'hangar-mid', 'hangar-mid-lit', 'hangar-near'], 'held wide: five pictures', got(p)); await p.context.close()
        p = await page('upright', (390, 844)); check(got(p) == ['hangar-far-lit-p', 'hangar-far-p', 'hangar-mid-lit-p', 'hangar-mid-p'], 'held upright: four', got(p)); await p.context.close()
        async def never(route): pass
        p = await page('slow', route=never); await p.touchscreen.tap(470, 650); await p.wait_for_timeout(300); on = await ev(p, "document.querySelector('.s-stage').getAnimations().length > 0"); await p.touchscreen.tap(470, 650); a = await ended(p, 2)
        check(on and good(a), 'a tap starts it while the pictures are still on their way', a); await p.unroute_all(behavior='ignoreErrors'); await p.context.close()
        p = await page('none', route=lambda r: r.abort()); dark = await ev(p, "getComputedStyle(document.querySelector('.s-far')).backgroundColor"); await p.touchscreen.tap(470, 650); a = await ended(p)
        check(dark == 'rgb(3, 6, 13)' and good(a), 'no pictures at all: played on a dark ground, then the menu', [dark, a]); await p.context.close()
        css = open(os.path.join(ROOT, 'index.html'), encoding='utf8').read(); used = sorted(re.findall(r'url\(assets/splash/([^)]+)\)', css)); disk = sorted(os.path.basename(f) for f in glob.glob(os.path.join(ROOT, 'assets/splash/*')))
        sums = all(hashlib.sha256(open(os.path.join(ROOT, 'assets/splash', f), 'rb').read()).hexdigest()[:10] == f.split('.')[1] for f in disk)
        check(used == disk and len(disk) == 9 and sums and all(urllib.request.urlopen(URL + 'assets/splash/' + f).status == 200 for f in disk), 'the nine pictures are served under their right names', used)
        design = open(os.path.join(ROOT, 'design/muse/splash/tank-duel-splash.html'), encoding='utf8').read(); part = lambda t, k: t.split(f'SPLASH START ({k}) */')[1].split(f'/* SPLASH END ({k})')[0]
        flat = lambda t: re.sub(r'\s+', ' ', re.sub(r'url\([^)]*/([\w-]+?)(\.[0-9a-f]{10})?\.webp\)', r'url(\1)', t)).strip()
        check(all(flat(part(css, k)) == flat(part(design, k)) for k in ('css', 'js')) and len(re.findall(r'<script\b', css)) == 1, 'its style and script are the ones of the design, in the one <script>')

      async def when():
        for q in ('?nosplash=1', '?oldmenu=1', '?a=1&nosplash=1'):
          p = await page(q, query=q); a = await ev(p, UP); check(not a and not await ev(p, '__tank.splashUp') and not any('/splash/' in u for u in p.asked) and await ev(p, '__tank.menuUp') == ('oldmenu' not in q), q + ': straight to the menu'); await p.context.close()
        last = "localStorage.setItem('tankduel-last', JSON.stringify({ code: '1234', at: Date.now() - %d }));"
        p = await page('rejoin', before=last % 60000); check(not await ev(p, UP) and await ev(p, '__tank.menuUp'), 'a reload with a room to go back to: not played'); await p.context.close()
        p = await page('long ago', before=last % 3600000); check(await ev(p, UP), 'a room of an hour ago does not count'); await p.context.close()
        p = await page('kept match', before="window.claude = { hot: { data: { inMatch: true, scores: [1, 0], settings: { game: 'classic', ammo: 'unlimited', powerups: false, maps: 'all', winScore: 5 } } } };")
        check(not await ev(p, UP) and await ev(p, '__tank.menuStep') == 'rules', 'a match kept over a reload: not played', await ev(p, '__tank.menuStep')); await p.context.close()
        p = await page('turned'); await p.set_viewport_size({'width': 820, 'height': 1180}); await p.wait_for_timeout(150); await p.touchscreen.tap(400, 800); await p.set_viewport_size({'width': 1180, 'height': 820}); a = await ended(p)
        check(good(a), 'turned while it plays: the menu is right afterwards', a); await p.context.close()
        p = await page('less motion', reduced_motion='reduce'); await ev(p, "document.getElementById('splash').addEventListener('click', () => { window.t0 = performance.now(); }, true)"); await p.touchscreen.tap(470, 650)
        still = await ev(p, "[document.querySelector('.s-stage').getAnimations().length, getComputedStyle(document.querySelector('.s-name')).opacity]"); a = await ended(p); took = await ev(p, '(ends[0] - t0) / 1000')
        check(still == [0, '1'] and 1.0 < took < 1.5 and good(a), 'less motion asked for: the still one, 1.1 seconds', [still, took, a]); await p.context.close()

      await asyncio.gather(full(), taps(), when()); await asyncio.gather(keys(), pictures(), sound())
      await br.close()
      check(not errors, 'no errors on any page', errors[:5])
  finally: srv.kill()
asyncio.run(main())
raise SystemExit(1 if check.failed else 0)
