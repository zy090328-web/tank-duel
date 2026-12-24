# The menu on a wide screen (an HTML page over the canvas): every mode from the menu to a match, the keyboard, nothing left
# over the game, when the old menu is used instead, whether the text fits, and the pictures.
# Starts its own server on port 8806 with a fresh data folder.
#   python3 tests/menu_html.py                 all of it, about a minute
#   python3 tests/menu_html.py fits heroes     only these parts: files modes keyboard where heroes fits
import asyncio, glob, hashlib, http.client, json, os, re, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8806; URL = f'http://127.0.0.1:{PORT}/'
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

TABLET, PHONE = (1180, 820), (844, 390)
GAMES = ['classic', 'dm', 'hill', 'zombie', 'potato', 'gun', 'teams', 'soccer', 'base']
STATE = 'window.__tank.state'; STEP = 'window.__tank.menuStep'
FOCUS = "document.activeElement && (document.activeElement.dataset.v || document.activeElement.className)"
# text that runs out of its box or is cut off with dots, and buttons that are too small, too close to the edge or on top of each other
LAYOUT = """() => {
  const bad = [], box = document.getElementById('menu'), W = innerWidth, H = innerHeight, label = n => (n.className + ' ' + n.textContent).trim().slice(0, 50);
  const seen = n => n.offsetParent && getComputedStyle(n).visibility !== 'hidden';
  for (const n of box.querySelectorAll('.name, .desc, .step, h1, h2, .nav-btn, .toggle, .opt, .rule-name, .play-title, .play-mode, .tab, .tab span, .atk, .skill, .chip, .detail, .detail p, .info, .count, .start')) {
    if (!seen(n) || !n.textContent || n.closest('.side')) continue;
    if (n.scrollWidth > n.clientWidth + 1 && n.clientWidth) bad.push('cut: ' + label(n));
    if (n.scrollHeight > n.clientHeight + 4 && n.clientHeight && !n.matches('h1, h2, .name, .skill, .play-title')) bad.push('too tall: ' + label(n));
    const r = document.createRange(); r.selectNodeContents(n); const a = r.getBoundingClientRect();
    for (let p = n.parentElement; p && p !== box.parentElement; p = p.parentElement) {
      if (getComputedStyle(p).overflowX === 'visible') continue;
      const b = p.getBoundingClientRect();
      if (a.left < b.left - 0.5 || a.right > b.right + 0.5 || a.top < b.top - 0.5 || a.bottom > b.bottom + 0.5) bad.push('outside its box: ' + label(n));
    }
  }
  const btns = [...box.querySelectorAll('button')].filter(n => seen(n) && !n.matches('.seg, .side'));
  for (const n of btns) {
    const b = n.getBoundingClientRect();
    if (b.width < 43.5 || b.height < (H < 380 ? 36 : 43.5)) bad.push(`small ${b.width | 0}x${b.height | 0}: ` + label(n));
    if (b.left < 0 || b.top < 0 || b.right > W || b.bottom > H) bad.push('off the screen: ' + label(n));
    for (const m of btns) { if (m === n || n.contains(m) || m.contains(n)) continue; const c = m.getBoundingClientRect(); if (b.left < c.right - 1 && c.left < b.right - 1 && b.top < c.bottom - 1 && c.top < b.bottom - 1) bad.push('overlap: ' + label(n) + ' / ' + label(m)); }
  }
  return [...new Set(bad)];
}"""

async def main():
  srv = start()
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
      async def page(name, size=TABLET, query='', settings=None, touch=True):
        ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=touch); p = await ctx.new_page()
        p.asked = []
        p.on('request', lambda r: p.asked.append(r.url))
        p.on('pageerror', lambda e: errors.append(f'{name}: {e}'))
        p.on('console', lambda m: errors.append(f'{name}: {m.text} {m.location.get("url")}') if m.type == 'error' and 'favicon' not in m.location.get('url', '') else None)
        await p.goto(URL + (query or '?nosplash=1'));     # the opening has a test of its own, splash.py
        await p.wait_for_function('window.__tank')
        if settings: await p.evaluate("s => window.__tank.setSettings(Object.assign({}, window.__tank.settings(), s))", settings)
        await p.wait_for_timeout(500); return p
      ev = lambda p, js, a=None: p.evaluate(js, a)
      # one press = one tick of the menu, and at most one START
      count_starts = "() => { const T = window.__tank; window.starts = 0; let was = T.state; const f = () => { if (was === 'title' && T.state !== 'title' && T.state !== 'skins' && T.state !== 'board' && T.state !== 'online') window.starts++; was = T.state; requestAnimationFrame(f); }; f(); }"
      shown = lambda p: ev(p, "document.getElementById('menu').offsetParent !== null || getComputedStyle(document.getElementById('menu')).display !== 'none'")

      async def nine_modes():
        p = await page('modes')
        for i, g in enumerate(GAMES):
          size = PHONE if i % 2 else TABLET
          await p.set_viewport_size({'width': size[0], 'height': size[1]})
          await p.reload(); await p.wait_for_function('window.__tank && window.__tank.menuUp')
          await p.tap(f'#menu [data-v="{g}"]')
          who = await ev(p, STEP); n = i % 3 + 1 if g != 'classic' else 0
          await p.tap(f'#menu .player[data-v="{n}"]')
          step = await ev(p, STEP)
          rows = await ev(p, "[...document.querySelectorAll('#menu .rule-name')].map(n => n.textContent)")
          want = await ev(p, "window.__tank.ruleRows(0).items.filter(i => i.kind === 'label').map(i => i.text)")
          was = await ev(p, 'window.__tank.settings().ammo')
          await p.tap('#menu .opt[data-kind="ammo"]:not(.selected) >> nth=0'); ammo = await ev(p, 'window.__tank.settings().ammo')
          await p.tap('#menu .opt[data-kind="win"] >> nth=0'); s = await ev(p, 'window.__tank.settings()')
          ticked = await ev(p, "[...document.querySelectorAll('#menu .opt.selected')].map(n => n.textContent)")
          on = await ev(p, "window.__tank.ruleRows(0).items.filter(i => i.on).map(i => i.text)")
          await p.tap('#menu .start'); up = await shown(p)
          await p.wait_for_timeout(300)
          under = await ev(p, "[[.5,.5],[.1,.1],[.9,.9],[.1,.9],[.9,.1]].map(([x, y]) => document.elementFromPoint(innerWidth * x, innerHeight * y).id)")
          state = await ev(p, STATE); tanks = await ev(p, 'window.__tank.tanksNow.filter(t => !t.minion).length')
          ok = who == 'who' and step == 'rules' and s['game'] == g and s['cpu'] == n and state in ('countdown', 'play') and not up and under == ['game'] * 5 and tanks >= 2
          check(ok, f'{g}: mode, who plays, rules, START, and the match is on', [who, step, s['game'], s['cpu'], state, up, under, tanks])
          check(rows == want and ('Maps' in rows) == (g != 'base'), f'{g}: a row for each of its rules', rows)
          check(ammo != was and ticked == on, f'{g}: a changed rule is the game\'s setting and shows as chosen', [was, ammo, ticked, on])
        # the match takes input at once
        await p.set_viewport_size({'width': 1180, 'height': 820}); await p.reload(); await p.wait_for_function('window.__tank && window.__tank.menuUp')
        await p.tap('#menu [data-v="classic"]'); await p.tap('#menu .player[data-v="1"]'); await p.tap('#menu .start')
        for _ in range(40):
          if await ev(p, STATE) == 'play': break
          await p.wait_for_timeout(200)
        at = '(t => [t.x, t.y])(window.__tank.tanksNow[0])'; x0 = await ev(p, at)
        for k in 'wasd':                                        # there may be a wall on one side
          await p.keyboard.down(k); await p.wait_for_timeout(250); await p.keyboard.up(k)
          x1 = await ev(p, at)
          if x1 != x0: break
        check(x0 != x1, 'the match takes keys straight after the menu', [await ev(p, STATE), x0, x1])

      async def keyboard():
        for key in ('Enter', 'Space'):
          p = await page('keys ' + key, touch=False); await ev(p, count_starts)
          trail = []
          async def press(k=key): await p.keyboard.press(k); await p.wait_for_timeout(120); trail.append([await ev(p, STATE), await ev(p, STEP), await ev(p, 'window.starts')])
          await press(); await press()
          check(trail == [['title', 'who', 0], ['title', 'rules', 0]], f'{key} with no focus presses only the chosen card', trail)
          await p.focus('#menu .opt[data-kind="pu"]:not(.selected)'); before = await ev(p, 'window.__tank.settings().powerups')
          await press()
          check(await ev(p, 'window.__tank.settings().powerups') != before and trail[-1] == ['title', 'rules', 0], f'{key} on a rule changes it and does not start a match', trail[-1])
          await p.focus('#menu .foot .nav-btn'); await press()
          check(trail[-1] == ['title', 'who', 0], f'{key} on Back goes back and does not start a match', trail[-1])
          await press(); check(await ev(p, FOCUS) == 'start', f'{key}: the focus comes to START on the rules page', await ev(p, FOCUS))
          await press(); check(trail[-1][2] == 1 and trail[-1][0] != 'title', f'{key} on START starts one match', trail[-1])
          await p.context.close()
        p = await page('held', touch=False); await ev(p, count_starts)
        await p.keyboard.down('Enter')
        for _ in range(8): await p.keyboard.down('Enter')
        await p.keyboard.up('Enter'); await p.wait_for_timeout(100)
        check([await ev(p, STEP), await ev(p, 'window.starts')] == ['who', 0], 'Enter held down moves on one page, not three', await ev(p, STEP))
        await p.focus('#menu footer .nav-btn'); await p.keyboard.down('Enter')
        for _ in range(8): await p.keyboard.down('Enter')
        await p.keyboard.up('Enter'); await p.wait_for_timeout(100)
        check(await ev(p, STEP) == 'mode' and await ev(p, STATE) == 'title', 'Enter held on a button presses it once')
        await p.keyboard.press('ArrowRight'); a = await ev(p, FOCUS); await p.keyboard.press('ArrowRight'); b = await ev(p, FOCUS); await p.keyboard.press('ArrowRight'); c = await ev(p, FOCUS); await p.keyboard.press('ArrowLeft'); d = await ev(p, FOCUS)
        check(a == 'dm' and b == 'teams' and c not in (a, b) and d == 'teams', 'the arrows move from card to card', [a, b, c, d])
        await p.keyboard.press('Tab'); check(await ev(p, "document.getElementById('menu').contains(document.activeElement)"), 'Tab moves the focus as on any page')
        await p.keyboard.press('Space'); await p.keyboard.press('Escape'); await p.wait_for_timeout(80); check(await ev(p, STEP) == 'mode', 'Escape goes back')
        g = await ev(p, 'window.__tank.settings().game'); await p.keyboard.press('g'); await p.wait_for_timeout(80)
        check(await ev(p, 'window.__tank.settings().game') != g and await ev(p, "document.querySelector('#menu .selected').dataset.v === window.__tank.settings().game"), 'the letter keys still work, and the menu follows')
        await p.context.close()

      async def where():
        p = await page('old', query='?oldmenu=1'); check(not await shown(p) and await ev(p, "document.getElementById('menu').childElementCount") == 0 and not any('/assets/' in u for u in p.asked), '?oldmenu=1: the old menu, no pictures loaded'); await p.context.close()
        p = await page('turned'); await p.tap('#menu [data-v="hill"]'); await p.tap('#menu .player[data-v="2"]')
        await p.set_viewport_size({'width': 820, 'height': 1180}); await p.wait_for_timeout(250)
        up = [await shown(p), await ev(p, STEP), await ev(p, "document.elementFromPoint(410, 590).id")]
        await p.set_viewport_size({'width': 1180, 'height': 820}); await p.wait_for_timeout(250)
        check(up == [False, 'rules', 'game'] and await shown(p) and await ev(p, STEP) == 'rules' and await p.is_visible('#menu .start'), 'turned upright and back: the old menu and then this one, on the same step', up)
        await p.tap('#menu .opt.pick'); await p.wait_for_timeout(100)
        names = await ev(p, "[[...document.querySelectorAll('#menu .card .name')].map(n => n.textContent), Object.values(window.__tank.MUTS).map(m => m.name)]")
        check(names[0] == names[1] and len(names[0]) == 8, 'Pick one: a page with the eight party rules', names)
        await p.tap('#menu .card >> nth=3'); await p.wait_for_timeout(100)
        check(await ev(p, STEP) == 'rules' and names[0][3] in await p.inner_text('#menu .opt.pick'), 'the party rule picked is on the rules page')
        await p.tap('#menu .foot .nav-btn >> nth=0'); await p.tap('#menu footer .nav-btn >> nth=0')
        await p.tap('#menu .toggle >> nth=0'); await p.tap('#menu .toggle >> nth=1')
        check([await p.inner_text('#menu .toggle >> nth=0'), await p.inner_text('#menu .toggle >> nth=1')] == ['sound off', 'weather off'] and await ev(p, "localStorage.getItem('tankduel-weather')") is not None, 'the sound and weather buttons')
        for sel, state in (('.play', 'online'), ('nav .nav-btn >> nth=1', 'board')):
          await p.tap('#menu ' + sel); now = [await ev(p, STATE), await ev(p, '__tank.menuPage()')]; await p.keyboard.press('Escape'); await p.wait_for_timeout(120)
          check(now == [state, 'lobby' if state == 'online' else 'board'] and await shown(p) and await ev(p, STEP) == 'mode' and await ev(p, STATE) == 'title', f'{state} opens its page, and coming back brings the menu', now)
        await p.tap('#menu .signin'); await p.wait_for_timeout(80)
        sheet = [await p.is_visible('#account .sheet'), await ev(p, "document.getElementById('menu').inert"), await p.is_visible('#accountbtn')]
        check(sheet == [True, True, False], 'Sign in opens the account sheet, one button only', sheet)
        await p.click('#account button:has-text("Create")') if await p.locator('#account button:has-text("Create")').count() else None
        await ev(p, 'window.__tank.closeAccount()'); await p.wait_for_timeout(80)
        check(not await ev(p, "document.getElementById('menu').inert"), 'the menu works again once the sheet is closed')
        await p.context.close()
        # a match and back: the menu comes up again
        p = await page('again', settings={'cpu': 1}); await p.tap('#menu [data-v="dm"]'); await p.tap('#menu .player[data-v="1"]'); await p.tap('#menu .start'); await p.wait_for_timeout(200)
        gone = await ev(p, "getComputedStyle(document.getElementById('menu')).display + document.getElementById('menu').childElementCount")
        await p.keyboard.press('Escape'); await p.wait_for_timeout(150)
        check(gone == 'none0' and await shown(p), 'in a match the menu is not there at all; Escape brings it back', gone); await p.context.close()

      async def fits():
        for size in (TABLET, PHONE, (667, 375), (740, 360), (1024, 768), (932, 430), (1366, 1024), (1920, 1080)):
          p = await page(f'fits {size}', size); bad = []
          async def look(name):
            await p.wait_for_timeout(60); bad.extend(f'{name}: {t}' for t in await ev(p, LAYOUT))
          await p.add_style_tag(content='#menu * { animation: none !important }')
          await look('home')
          for g in GAMES if size in (TABLET, PHONE) else ['classic', 'gun']:
            await ev(p, "g => { const T = window.__tank; T.menuStep = 'who'; T.setSettings(Object.assign({}, T.settings(), { game: g, cpu: 3, mut: 'off' })); }", g); await look(g + ' who')
            await ev(p, "() => { window.__tank.menuStep = 'rules'; }"); await look(g + ' rules')
          # the explanation of a setting may scroll, but its box has to be there and nothing else may move
          for i in range(await p.locator('#menu .opt:not(.pick)').count()):
            await p.locator('#menu .opt:not(.pick)').nth(i).tap(); await p.wait_for_timeout(20)
            bad.extend(f'rule {i}: {t}' for t in await ev(p, LAYOUT) if 'step' not in t)
            if (await ev(p, "document.querySelector('#menu .step').clientHeight < Math.min(32, document.querySelector('#menu .step').scrollHeight)")): bad.append(f'rule {i}: no room for its explanation')
          await ev(p, "() => { window.__tank.menuStep = 'mut'; }"); await look('party')
          await ev(p, "() => { window.__tank.menuStep = 'rules'; window.__tank.openSkins(); }")
          for i in range(24):
            await ev(p, "i => window.__tank.setMySkin(window.__tank.SKINS[i].id)", i); await look(f'hero {i + 1}')
          # signed in, with the longest name there can be (the button may cut it off with dots)
          user = f'WWWWWW{size[0]:06d}'[:12]
          await ev(p, "async n => { const r = await fetch('/api/register', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: n, password: 'long-enough-1' }) }); if (!r.ok) throw new Error('sign up ' + r.status + await r.text()); }", user)
          await p.reload(); await p.wait_for_function('window.__tank && window.__tank.account && window.__tank.menuUp')
          await p.add_style_tag(content='#menu * { animation: none !important }')
          for step in ('mode', 'who', 'rules'):
            await ev(p, "s => { window.__tank.menuStep = s; }", step); await p.wait_for_timeout(60); bad.extend(f'signed in, {step}: {t}' for t in await ev(p, LAYOUT) if not t.startswith(('cut: nav-btn signin', 'outside its box: nav-btn signin')))
          await ev(p, "() => { const T = window.__tank; T.setSettings(Object.assign({}, T.settings(), { cpu: 3 })); T.setMySkin('blackhole'); for (let i = 0; i < 3; i++) T.setCpuSkin(i, 'blackhole'); T.openSkins(); }"); await p.wait_for_timeout(60)
          bad.extend(f'signed in, skins: {t}' for t in await ev(p, LAYOUT) if not t.startswith(('cut: nav-btn signin', 'outside its box: nav-btn signin')))
          check(not bad, f'{size[0]}x{size[1]}: no text cut, nothing small, overlapping or off the screen', list(dict.fromkeys(bad))[:12])
          if size == PHONE:
            await ev(p, "() => { window.__tank.closeSkins(); window.__tank.menuStep = 'mode'; }"); await p.wait_for_timeout(60)
            m = await ev(p, "() => { const n = document.querySelector('#menu [data-v=dm] .name'), r = document.createRange(); r.selectNodeContents(n); const a = r.getBoundingClientRect(), b = n.closest('.tile').getBoundingClientRect(); return [a.left - b.left, b.right - a.right]; }")
            check(min(m) >= 6, 'DEATHMATCH keeps clear of the edges of its tile on a phone', m)
          await p.context.close()

      async def heroes():
        p = await page('heroes'); pics = lambda: sorted({re.search(r'hero-(\w+)', u).group(1) for u in p.asked if 'hero-' in u})
        ids = await ev(p, 'window.__tank.SKINS.map(s => s.id)')
        check(pics() == [], 'no hero pictures before the skins page', pics())
        await p.tap('#menu nav .nav-btn >> nth=0'); await p.wait_for_timeout(300)
        check(pics() == sorted([ids[0], ids[1], ids[-1]]), 'the skins page loads this hero and the two beside it', pics())
        await p.tap('#menu .turn.next'); await p.wait_for_timeout(300)
        check(await ev(p, 'window.__tank.mySkin') == ids[1] and pics() == sorted([ids[0], ids[1], ids[2], ids[-1]]), 'the next one loads one more', pics())
        await ev(p, """() => { const s = document.querySelector('#menu .garage'), o = (t, x) => s.dispatchEvent(new PointerEvent(t, { bubbles: true, clientX: x, clientY: 400, pointerId: 5 })); o('pointerdown', 700); o('pointerup', 560); document.querySelector('#menu .side.next').click(); }"""); await p.wait_for_timeout(100)
        check(await ev(p, 'window.__tank.mySkin') == ids[2], 'a swipe turns one hero, not two', await ev(p, 'window.__tank.mySkin'))
        await p.wait_for_timeout(450); await p.keyboard.press('ArrowLeft'); await p.wait_for_timeout(80); check(await ev(p, 'window.__tank.mySkin') == ids[1], 'the arrow keys turn the heroes')
        await p.tap('#menu .seg >> nth=10'); check(await p.inner_text('#menu h2') == (await ev(p, 'window.__tank.SKINS[10].name')).upper(), 'a bar at the bottom jumps to that hero')
        await p.tap('#menu .tab >> nth=1'); await p.tap('#menu .turn.next'); await p.wait_for_timeout(100)
        two = await ev(p, "[window.__tank.mySkin, window.__tank.p2Skin, document.getElementById('menu').className]"); check(two[0] == ids[10] and two[1] != ids[0] and 'other' in two[2], 'player 2 has a pick of their own', two)
        n = len(pics()); await p.tap('#menu footer .amber'); await p.wait_for_timeout(900); mid = len(pics()); roll = await ev(p, '!!window.__tank.skinRoll')
        for _ in range(60):
          if not await ev(p, 'window.__tank.skinRoll && !window.__tank.skinRoll.done'): break
          await p.wait_for_timeout(200)
        await p.wait_for_timeout(300); pick = await ev(p, 'window.__tank.p2Skin')
        check(roll and mid == n and pick in pics() and await p.inner_text('#menu h2') == (await ev(p, 'id => window.__tank.SKINS.find(s => s.id === id).name', pick)).upper(), 'Random rolls, loads no pictures until it stops, and shows its pick', [roll, n, mid, pick])
        seen = await ev(p, """async () => { const out = []; const T = window.__tank; T.skinSlot = 0; for (const s of T.SKINS) { T.setMySkin(s.id); for (let k = 0; k < 60 && document.querySelector('#menu h2').textContent !== s.name; k++) await new Promise(r => setTimeout(r, 30)); const i = document.querySelector('#menu .art img'); try { await i.decode(); } catch (e) { out.push(s.id + ' no picture'); } if (!document.querySelector('#menu .detail p').textContent || document.querySelector('#menu .skill').textContent !== s.skill) out.push(s.id + ' text'); } return out; }""")
        check(not seen, 'all 24 heroes have their picture, skill and Chinese text', seen)
        await p.tap('#menu footer .nav-btn >> nth=0'); await p.wait_for_timeout(80); check(await ev(p, STATE) == 'title' and await shown(p), 'Back leaves the skins page')
        await ev(p, "() => { const T = window.__tank; T.setSettings(Object.assign({}, T.settings(), { cpu: 3 })); T.openSkins(); }"); await p.wait_for_timeout(80)
        check(await p.locator('#menu .tab').count() == 4, 'with three CPUs: a tab for you and each of them'); await p.context.close()

      def files():
        html = open(os.path.join(ROOT, 'index.html'), encoding='utf8').read()
        check(len(re.findall(r'<script\b', html)) == 1, 'the page still has one <script>')
        used = dict(re.findall(r"\b((?:mode|who|hero)-\w+|lobby|leaderboard)'?: '([0-9a-f]{10})'", html)); disk = {}
        for f in glob.glob(os.path.join(ROOT, 'assets/menu/*')):
          k, h, _ = os.path.basename(f).split('.'); disk[k] = h if hashlib.sha256(open(f, 'rb').read()).hexdigest().startswith(h) else 'wrong'
        check(used == disk and len(used) == 34, 'every picture is there and its name has the hash of its contents', set(used.items()) ^ set(disk.items()))
        def ask(path, method='GET'):
          c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=3); c.putrequest(method, path, skip_host=False); c.endheaders(); r = c.getresponse(); return r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read()
        pic = '/assets/menu/hero-classic.' + used['hero-classic'] + '.webp'; s, h, body = ask(pic)
        check(s == 200 and h['content-type'] == 'image/webp' and 'immutable' in h['cache-control'] and body[:4] == b'RIFF', 'a picture comes with a long cache time', [s, h])
        s, h, body = ask(pic, 'HEAD'); check(s == 200 and body == b'', 'HEAD works')
        bad = ['/assets/', '/assets/menu', '/assets/../server.js', '/assets/menu/../../server.js', '/assets/%2e%2e/server.js', '/assets/menu/..%2f..%2fserver.js', '/assets/..\\server.js', '/assets//etc/passwd', '/assets/menu/hero-classic.webp', '/assets/menu/hero-classic.0000000000.webp', pic + '%00', pic + '/', '/assets/menu/%zz']
        got = [(b, ask(b)[0], len(ask(b)[2])) for b in bad]; check(all(s in (400, 404) and n < 40 for _, s, n in got), 'nothing outside the pictures is served', [g for g in got if g[1] not in (400, 404)])
        check(ask('/')[0] == 200 and ask(pic, 'POST')[0] != 200 and ask('/healthz')[0] == 200, 'the rest of the server answers as before')

      part = {'modes': nine_modes, 'keyboard': keyboard, 'where': where, 'heroes': heroes, 'fits': fits}; want = sys.argv[1:] or ['files', *part]
      if 'files' in want: await asyncio.to_thread(files)
      for some in (('modes', 'keyboard'), ('where', 'heroes', 'fits')): await asyncio.gather(*(part[k]() for k in some if k in want))
      await br.close()
      check(not errors, 'no errors on any page', errors[:5])
  finally: srv.kill()
asyncio.run(main())
raise SystemExit(1 if check.failed else 0)
