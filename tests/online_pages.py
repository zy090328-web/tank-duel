# The online pages of a wide screen (HTML over the canvas): the waiting room, walked through with two browsers, and the
# leaderboard. Every part has a server of its own (ports 8808 to 8813), so they run at the same time.
#   python3 tests/online_pages.py                 all of it, about a minute
#   python3 tests/online_pages.py walk board      only these parts: walk device drop board where fits
#   python3 tests/online_pages.py --shots FOLDER  only take pictures, at 1180x820 and 844x390
import asyncio, json, os, re, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTS = {'walk': 8808, 'device': 8809, 'drop': 8810, 'board': 8811, 'where': 8812, 'fits': 8813}
TABLET, PHONE = (1180, 820), (844, 390)
errors = []; failed = []
def check(cond, msg, more=''):
  print(('PASS ' if cond else 'FAIL ') + msg + ('' if cond or more == '' else f'  ({more})'), flush=True)
  if not cond: failed.append(msg)
def start(port, matches=None):
  data = tempfile.mkdtemp()
  if matches: json.dump({'matches': matches}, open(os.path.join(data, 'board.json'), 'w'))
  p = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=dict(os.environ, PORT=str(port), DATA_DIR=data, TEST_HOOKS='1'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  for _ in range(50):
    try: urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  raise SystemExit('no server')

ev = lambda p, js, a=None: p.evaluate(js, a)
async def until(p, js, secs=10):
  try: await p.wait_for_function(js, timeout=secs * 1000); return True
  except Exception: return False
async def opened(br, port, name, size=TABLET, query='?nosplash=1', before='', scale=1, own=''):
  ctx = await br.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True, device_scale_factor=scale); p = await ctx.new_page()
  p.on('pageerror', lambda e: errors.append(f'{name}: {e}'))
  p.on('console', lambda m: errors.append(f'{name}: {m.text}') if m.type == 'error' and 'Failed to load resource' not in m.text and not (name.startswith('drop') and 'WebSocket' in m.text) else None)
  if own: await p.add_init_script(f"localStorage.getItem('tankduel-name') === null && localStorage.setItem('tankduel-name', {json.dumps(own)});")
  if before: await p.add_init_script(before)
  await p.goto(f'http://127.0.0.1:{port}/{query}'); await p.wait_for_function('window.__tank'); await p.wait_for_timeout(300); return p
online = lambda p: p.tap('#menu .play')
in_room = "!!document.querySelector('.lo-code') && !!document.querySelector('.lo-code').offsetParent"
# the rows of the room as they are read: name, hero, tags, team (with * when it can be pressed)
ROWS = """() => [...document.querySelectorAll('.lo-slot')].filter(n => !n.classList.contains('empty')).map(n => { const i = n.querySelector('input'), t = n.querySelector('.lo-team');
  return [i ? i.value : n.querySelector('.lo-pname').textContent, (n.querySelector('.lo-selfskin span') || n.querySelector('.lo-pskin')).textContent, [...n.querySelectorAll('.lo-tag')].filter(x => !x.hidden).map(x => x.textContent).join(' '), t.hidden ? '' : t.textContent + (t.disabled ? '' : '*')]; })"""
rows = lambda p: ev(p, ROWS)
names = lambda r: [x[0] for x in r]
async def see(p, want, secs=6):                              # waits until the rows are as wanted; the rows
  for _ in range(int(secs * 10)):
    r = await rows(p)
    if want(r): return r
    await p.wait_for_timeout(100)
  return await rows(p)
text = lambda p, sel: ev(p, "s => document.querySelector(s).textContent", sel)
async def join(p, code): await p.fill('.lo-type', code); await p.tap('.lo-join')
async def end_item(p, kind):                                 # a button of the results, drawn on the canvas
  q = await ev(p, "k => { const i = __tank.endItems().find(i => i.kind === k); return i && [i.x + i.w / 2, i.y + i.h / 2]; }", kind); await p.touchscreen.tap(*q)

async def walk(br, port):
  A = await opened(br, port, 'walk A'); B = await opened(br, port, 'walk B', PHONE)
  await online(A); await A.wait_for_timeout(150)
  first = await ev(A, "() => [__tank.menuPage(), document.querySelector('.lo-pre').offsetParent !== null, document.querySelector('.lo-code').offsetParent !== null, document.querySelector('.lo-rejoin').hidden, document.querySelector('.lo-join').disabled, __tank.net.mode]")
  check(first == ['lobby', True, False, True, True, 'local'], 'Play online: name, hero, create or join; no room, no code and nothing sent yet', first)
  await A.fill('.lo-name', 'Ann'); await A.press('.lo-name', 'Enter'); await A.tap('.lo-step >> nth=1')
  check(await ev(A, "[localStorage.getItem('tankduel-name'), __tank.mySkin, document.querySelector('.lo-skin-count').textContent]") == ['Ann', await ev(A, '__tank.SKINS[1].id'), '2 / 24'], 'the name and the hero are kept')
  # create: nothing of the room shows until the server has opened it
  await ev(A, """() => { window.early = []; const box = document.querySelector('.lo-code'); new MutationObserver(() => { if (box.offsetParent && !__tank.lobby.seats.length) early.push(box.textContent); }).observe(document.getElementById('menu'), { subtree: true, attributes: true, childList: true, characterData: true }); }""")
  await A.tap('.lo-create'); await A.tap('.lo-create', force=True, no_wait_after=True) if await ev(A, "!!document.querySelector('.lo-create').offsetParent") else None
  await until(A, in_room); code = await text(A, '.lo-code'); r = await rows(A)
  check(re.fullmatch(r'\d{4}', code) and code == await ev(A, '__tank.net.code') and await ev(A, 'early') == [] and r[0][0] == 'Ann' and r[0][2] == 'you leader' and len(r) == 1, 'create: the room comes when the game is in it, with its real code', [code, r])
  check(await ev(A, "document.querySelector('.lo-start').disabled && document.querySelector('.lo-hint').textContent") == 'Need at least 2 players', 'alone: START waits, and it says why')
  # a wrong code
  await online(B); await B.fill('.lo-name', 'Bo'); wrong = '0000' if code != '0000' else '1111'
  await join(B, wrong); await until(B, "__tank.state === 'joinCode'")
  await B.wait_for_timeout(100); no = await ev(B, "() => [document.querySelector('.lo-msg').textContent, document.querySelector('.lo-type').value, document.querySelector('.lo-create').disabled, __tank.net.mode]")
  check(wrong in no[0] and no[1:] == ['', False, 'local'] and not await ev(B, in_room), 'a wrong code: it says so, and another can be typed', no)
  # Bo joins while Ann is in the middle of typing a name
  await A.tap('.lo-self'); await A.press('.lo-self', 'End'); await A.keyboard.type('ie')
  await ev(A, "() => { window.box = document.querySelector('.lo-self'); window.blurs = 0; box.addEventListener('blur', () => blurs++); box.setSelectionRange(2, 2); }")
  await join(B, code); ok = await until(B, in_room); ra = await see(A, lambda r: names(r) == ['Annie', 'Bo'])
  typing = await ev(A, "() => [document.activeElement === box && box.isConnected, box.value, box.selectionStart, blurs]")
  check(ok and names(ra) == ['Annie', 'Bo'] and typing == [True, 'Annie', 2, 0], 'join: Bo appears in Ann’s room; the name Ann is typing, the cursor and the focus stay', [ra, typing])
  await A.press('.lo-self', 'End'); await A.keyboard.type(' K'); await A.keyboard.press('Enter')
  rb = await see(B, lambda r: names(r) == ['Annie K', 'Bo'])
  check(names(rb) == ['Annie K', 'Bo'] and rb[0][2] == 'leader' and rb[1][2] == 'you' and await ev(A, "document.activeElement !== box"), 'the new name, once Enter is pressed, on both', rb)
  await B.fill('.lo-self', 'a&amp;b'); await B.press('.lo-self', 'Enter'); ra = await see(A, lambda r: r[1][0] == 'a&amp;b')
  check(ra[1][0] == 'a&amp;b' and '&amp;' in await ev(A, "document.querySelector('.lo-slot:not(.self) .lo-pname').textContent"), 'a name is shown as text, never as HTML', ra); await B.fill('.lo-self', 'Bo'); await B.press('.lo-self', 'Enter')
  await B.fill('.lo-self', 'Nope'); await B.press('.lo-self', 'Escape'); check(await B.input_value('.lo-self') == 'Bo' and await ev(B, '__tank.state') == 'guestWait', 'Escape in the name takes the typing back and stays in the room')
  await B.tap('.lo-selfskin'); await B.tap('.lo-selfskin'); mine = (await rows(B))[1][1]; ra = await see(A, lambda r: r[1][1] == mine)
  check(ra[1][1] == mine != 'Classic', 'a new hero, on both', [mine, ra])
  # who may do what: Bo has no controls
  can = await ev(B, "() => [...document.querySelectorAll('.lo-ops button')].filter(n => n.offsetParent).map(n => n.textContent)"); await B.keyboard.press('Enter'); await B.wait_for_timeout(200)
  check(can == ['‹ Leave'] and 'leader starts' in await text(B, '.lo-note') and await ev(B, '__tank.state') == 'guestWait', 'the other player only sees the mode and rules, and Leave', can)
  # computers, also tapped faster than the server answers
  for _ in range(3): await A.tap('.lo-cpu >> nth=1')
  rb = await see(B, lambda r: len(r) == 5); full = await ev(A, "document.querySelectorAll('.lo-cpu')[1].disabled")
  await A.tap('.lo-cpu >> nth=0'); await A.tap('.lo-cpu >> nth=0'); rb2 = await see(B, lambda r: len(r) == 3)
  check(len(rb) == 5 and all(x[2] == 'computer' for x in rb[2:]) and full and len(rb2) == 3 and len(await see(A, lambda r: len(r) == 3)) == 3, 'three computers more and two fewer, on both', [rb, rb2])
  # modes: six fast taps are six steps
  for _ in range(6): await A.tap('.lo-mode')
  await until(B, "__tank.settings().game === 'teams'"); ra = await see(A, lambda r: r[0][3] != ''); rb = await see(B, lambda r: r[0][3] != '')
  check(await ev(A, '__tank.settings().game') == 'teams' and [x[3][-1:] for x in ra] == ['*'] * 3 and [x[3].endswith('*') for x in rb] == [False, True, False] and 'Teams' in await text(B, '.lo-sum'), 'Teams: the leader may move everybody, Bo only Bo', [ra, rb])
  icon = "k => getComputedStyle(document.querySelectorAll('.lo-slot')[k].querySelector('.lo-tank')).color"; pens = await ev(A, "() => { const n = document.createElement('i'); document.body.append(n); return __tank.COL.pens.map(c => (n.style.color = c, getComputedStyle(n).color)); }")
  flip = {'Red': 'Blue', 'Blue': 'Red'}; was = [x[3].strip('*') for x in ra]
  await A.tap('.lo-slot:not(.self) .lo-team >> nth=0'); rb = await see(B, lambda r: r[1][3] == flip[was[1]] + '*'); step1 = rb[1][3]
  await B.tap('.lo-slot.self .lo-team'); ra = await see(A, lambda r: r[1][3] == was[1] + '*'); step2 = ra[1][3]
  await A.tap('.lo-slot.self .lo-team'); rb = await see(B, lambda r: r[0][3] == flip[was[0]])
  await A.tap('.lo-slot:not(.self) .lo-team >> nth=1'); rb3 = await see(B, lambda r: r[2][3] == flip[was[2]])
  check([step1, step2, rb[0][3], rb3[2][3]] == [flip[was[1]] + '*', was[1] + '*', flip[was[0]], flip[was[2]]], 'teams changed: Bo by the leader, Bo by Bo, the leader, a computer', [was, step1, step2, rb, rb3])
  await see(A, lambda r: r[2][3] == flip[was[2]] + '*'); now = [x[3].strip('*') for x in await rows(A)]
  check([await ev(A, icon, k) for k in range(3)] == [pens[0 if t == 'Red' else 1] for t in now], 'the tanks have the colours of their teams', now)
  # rules and party rules, on the pages of the menu
  await A.tap('.lo-rules'); await A.wait_for_timeout(150); page = [await ev(A, '__tank.menuPage()'), await text(A, '#menu .start')]
  await A.tap('#menu .opt.pick'); await A.wait_for_timeout(150); cards = await ev(A, "[__tank.menuPage(), document.querySelectorAll('#menu .card').length]"); await A.tap('#menu .card >> nth=2'); await A.wait_for_timeout(200)
  await A.tap('#menu .rule .opt:text-is("First to 3")'); await until(B, '__tank.settings().winScore === 3'); await A.tap('#menu .start'); await A.wait_for_timeout(200)
  mut = await ev(A, 'Object.values(__tank.MUTS)[2].name'); told = await text(B, '.lo-sum')
  check(page == ['rules', 'Done'] and cards == ['mut', 8] and await ev(A, in_room) and 'First to 3' in told and mut.lower() in told.lower(), 'Rules: the same page as in the menu, party rules too, and Done goes back; Bo sees them', [page, cards, told, mut])
  await A.tap('.lo-rules'); await A.wait_for_timeout(120); await A.keyboard.press('Escape'); await A.wait_for_timeout(120); check(await ev(A, in_room), 'Escape closes the rules, not the room')
  await ev(A, "__tank.applyMenu({ kind: 'mut', v: 'off' })"); await ev(A, "__tank.applyMenu({ kind: 'game', v: 'classic' })"); await A.tap('.lo-cpu >> nth=0'); await see(A, lambda r: len(r) == 2 and r[0][3] == '')
  check(await ev(A, icon, 0) == pens[0] and await ev(A, icon, 1) == pens[1], 'no teams: everybody has their own colour again')
  for _ in range(2):                                         # the buttons say how it is
    t = await text(A, '.lo-foot .toggle'); await A.tap('.lo-foot .toggle >> nth=0'); await A.wait_for_timeout(80)
    check(t != await text(A, '.lo-foot .toggle') and t in ('sound on', 'sound off'), 'the sound button follows the sound', t)
  await A.context.grant_permissions(['clipboard-read', 'clipboard-write']); await A.tap('.lo-copy'); await A.wait_for_timeout(200)
  check([await ev(A, 'navigator.clipboard.readText()'), await text(A, '.lo-copy')] == [code, 'Copied'], 'Copy copies the code')
  # START, while Bo is typing a name
  await B.tap('.lo-self'); await B.press('.lo-self', 'End'); await B.keyboard.type('b'); await A.tap('.lo-start')
  on = await until(A, "['countdown', 'play'].includes(__tank.state)") and await until(B, "['countdown', 'play'].includes(__tank.state)"); await A.wait_for_timeout(300)
  clear = [await ev(p, "[__tank.menuUp, document.elementFromPoint(innerWidth / 2, innerHeight / 2).id, document.activeElement === document.body || document.activeElement.id]") for p in (A, B)]
  check(on and all(c[:2] == [False, 'game'] for c in clear) and await ev(B, "localStorage.getItem('tankduel-name')") == 'Bob', 'START: the match begins on both, nothing is left over it, the name being typed is kept', [on, clear])
  async def finish():
    for _ in range(40):
      if await ev(B, '__tank.state') == 'matchEnd': break
      urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/test/endround', method='POST')).read(); await B.wait_for_timeout(600)
    await until(A, "__tank.state === 'matchEnd'"); await A.wait_for_timeout(1500)
  await finish(); await end_item(A, 'rematch')
  check(await until(B, "['countdown', 'play'].includes(__tank.state)") and not await ev(B, '__tank.menuUp'), 'Rematch: both play again')
  await finish(); await end_item(A, 'lobby'); back = await until(A, in_room) and await until(B, in_room); ra = await see(A, lambda r: names(r) == ['Annie K', 'Bob'])
  check(back and names(ra) == ['Annie K', 'Bob'] and await text(A, '.lo-code') == code, 'Lobby: back in the same room', ra)
  # leave, and join again with the code
  await B.tap('.lo-leave:visible'); ra = await see(A, lambda r: len(r) == 1 or 'away' in r[1][2]); await B.wait_for_timeout(150)
  pre = await ev(B, "() => [__tank.net.mode, __tank.state, document.querySelector('.lo-pre').offsetParent !== null, document.querySelector('.lo-rejoin').hidden]")
  check(len(ra) == 1 and pre == ['local', 'online', True, True], 'Leave: gone from the room, back at create or join', [ra, pre])
  await join(B, code); ok = await until(B, in_room); ra = await see(A, lambda r: names(r) == ['Annie K', 'Bob'])
  check(ok and names(ra) == ['Annie K', 'Bob'], 'and in again with the code', ra)
  # a page that is loaded again comes back with one button
  await B.reload(); await B.wait_for_function('window.__tank'); await B.wait_for_timeout(300); await online(B); await B.wait_for_timeout(200); t = await text(B, '.lo-rejoin'); await B.tap('.lo-rejoin')
  ok = await until(B, in_room); ra = await see(A, lambda r: len(r) == 2 and 'away' not in r[1][2])
  check(t == 'Rejoin game ' + code and ok and names(ra) == ['Annie K', 'Bob'], 'the page loaded again: Rejoin game brings Bo back', [t, ra])
  await A.tap('.lo-leave:visible'); rb = await see(B, lambda r: len(r) == 1)
  check(rb[0][2] == 'you leader' and await until(B, "!!document.querySelector('.lo-start').offsetParent", 2), 'the leader leaves: Bo leads now and gets the controls', rb)
  await A.context.close(); await B.context.close()

async def device(br, port):                                  # a room that runs on the first player's own device
  H = await opened(br, port, 'host', own='Hal'); G = await opened(br, port, 'guest', PHONE, own='Gia')
  await online(H); await online(G); await ev(H, '__tank.net.hostGame()'); await until(H, in_room); code = await text(H, '.lo-code')
  await H.tap('.lo-self'); await H.keyboard.press('End'); await H.keyboard.type('le'); await join(G, code); await until(G, in_room, 15); r = await see(H, lambda r: len(r) == 2)
  check([x[0] for x in r] == ['Halle', 'Gia'] and r[0][2] == 'you host' and await ev(H, "document.activeElement.className") == 'lo-self', 'a room on this device: the host’s typing goes on while someone joins', r)
  await H.keyboard.press('Enter'); rg = await see(G, lambda r: r[0][0] == 'Halle'); check(rg[0][0] == 'Halle' and rg[0][2] == 'host' and rg[1][2] == 'you' and 'host starts' in await text(G, '.lo-note'), 'the guest sees the host', rg)
  await H.tap('.lo-cpu >> nth=1'); await H.tap('.lo-cpu >> nth=1'); await ev(H, "__tank.applyMenu({ kind: 'game', v: 'soccer' })"); rg = await see(G, lambda r: len(r) == 4 and r[1][3] != '')
  was = rg[1][3].strip('*'); await H.tap('.lo-slot:not(.self) .lo-team >> nth=0'); rg = await see(G, lambda r: r[1][3].strip('*') != was); a = rg[1][3]; await G.tap('.lo-slot.self .lo-team'); rh = await see(H, lambda r: r[1][3].strip('*') == was)
  check(a.strip('*') != was and rh[1][3].strip('*') == was and [x[3].endswith('*') for x in rg] == [False, True, False, False], 'computers and teams there', [rg, rh])
  await G.tap('.lo-selfskin'); skin = (await rows(G))[1][1]; rh = await see(H, lambda r: r[1][1] == skin); check(rh[1][1] == skin != 'Classic', 'the guest’s hero reaches the host', rh)
  await H.tap('.lo-start'); check(await until(G, "['countdown', 'play'].includes(__tank.state)", 15) and not await ev(H, '__tank.menuUp') and not await ev(G, '__tank.menuUp'), 'START there')
  await H.context.close(); await G.context.close()

async def drop(br, port):                                    # messages, and a line that goes away
  srv = start(port); A = None
  try:
    A = await opened(br, port, 'drop A', own='Ann'); B = await opened(br, port, 'drop B', PHONE, own='Bo'); await online(A); await online(B)
    await A.tap('.lo-create'); await until(A, in_room); code = await text(A, '.lo-code')
    await ev(B, """() => { window.said = []; const m = document.querySelector('.lo-msg'); new MutationObserver(() => said.push([m.textContent, document.querySelector('.lo-join').disabled, document.querySelector('.lo-create').disabled])).observe(m, { childList: true, characterData: true, subtree: true }); }""")
    await join(B, code); await until(B, in_room); said = await ev(B, 'said'); check(any(code in s[0] and s[1] and s[2] for s in said), 'connecting: it says so, and nothing can be pressed twice', said)
    srv.kill(); srv.wait(); gone = await until(B, "document.querySelector('.lo-hint').textContent.startsWith('Reconnecting')", 20)
    check(gone and await ev(B, in_room) and names(await rows(B)) == ['Ann', 'Bo'], 'the server is gone: Reconnecting, with the room still shown', await text(B, '.lo-hint'))
    await B.tap('.lo-leave:visible'); await B.wait_for_timeout(200); await B.tap('.lo-create'); told = await until(B, "__tank.state === 'netLost' && document.querySelector('.lo-msg').textContent.length > 5", 40)
    check(told and not await ev(B, in_room) and not await ev(B, "document.querySelector('.lo-create').disabled"), 'no server: it says so and can be tried again', await text(B, '.lo-msg'))
  finally: srv.kill()
  await A.context.close(); await B.context.close()

LONG = ['WWWWWWWWWWWW', 'MMMMMMMMMMMM', '中文名字很长的玩家十二个', '<b>bold</b>', 'Leo', 'Zoe', 'Eli', 'Ruby', 'Max', 'Ava', 'Kit']
def played():                                                # matches of this week, the first name winning most
  now = int(time.time() * 1000); out = []
  for i, n in enumerate(LONG):
    for k in range(12 - i):
      o = LONG[(i + 1 + k) % len(LONG)]
      if o != n: out.append({'t': now - len(out) * 60000, 'm': ['classic', 'soccer', 'dm'][i % 3], 'u': 'x', 'p': [{'n': n, 'w': 1, 'k': 20 - i, 'd': 1, 'bot': 0, 's': 'railgun'}, {'n': o, 'w': 0, 'k': 1, 'd': 5, 'bot': 0, 's': 'heavy'}]})
  return out
SHOWN = "() => [...document.querySelectorAll('.bd-state')].map(n => !n.hidden && !!n.offsetParent)"      # loading, empty, error
TABLE = "() => [...document.querySelectorAll('.bd-row')].map(n => [...n.children].map(c => c.textContent))"
CUT = """() => { const bad = []; for (const n of document.querySelectorAll('.bd-n, .bd-val b, .bd-mode, .bd-rank, .bd-tab, .bd-cwins, .bd-cell small, .bd-head span')) { if (!n.offsetParent || !n.textContent) continue;
    const r = document.createRange(); r.selectNodeContents(n); const a = r.getBoundingClientRect(), b = (n.closest('.bd-cell') || n.closest('.bd-grid') || n).getBoundingClientRect(); if (a.left < b.left - .5 || a.right > b.right + .5 || n.scrollWidth > n.clientWidth + 1 && getComputedStyle(n).display !== 'inline') bad.push('cut: ' + n.textContent); }
  for (const row of document.querySelectorAll('.bd-grid')) { const c = [...row.children].map(n => { const r = document.createRange(); r.selectNodeContents(n); const a = r.getBoundingClientRect(), b = n.getBoundingClientRect(); return n.classList.contains('bd-name') ? b : a; }); c.forEach((x, i) => { if (i && c[i - 1].width && x.width && x.left < c[i - 1].right - .5) bad.push('over the one before: ' + row.children[i].textContent + ' in ' + row.textContent); }); } return bad; }"""
async def board(br, port):
  real = json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/board'))
  for size in (TABLET, PHONE, (667, 375)):
    p = await opened(br, port, f'board {size}', size, own='wwwwwwwwwwww'); await p.tap('#menu nav .nav-btn >> nth=1'); await until(p, "document.querySelectorAll('.bd-row').length > 1"); await p.wait_for_timeout(700)
    t = await ev(p, TABLE); want = real['players'][:10]
    check([[r[1].removesuffix('YOU'), r[2], r[3], r[5]] for r in t] == [[o['name'], str(o['games']), str(o['wins']), str(o['kills'])] for o in want] and await ev(p, SHOWN) == [False] * 3, f'{size}: the first ten players of /board', t[:2])
    check([r[7] for r in t[:3]] == [await ev(p, 'k => __tank.GAME_NAME[k]', o['fav']) for o in want[:3]] and t[0][1].endswith('YOU') and await ev(p, "document.querySelectorAll('.bd-row.self').length") == 1 and not await ev(p, "document.querySelector('.bd-row b')"), f'{size}: what they play most, this player’s row, names as text', t[:3])
    week = await ev(p, "() => [...document.querySelectorAll('.bd-cell')].map(n => n.textContent)"); ti = {x['label']: x for x in real['titles']}
    check(all(ti[k]['name'] in w and str(ti[k]['n']).rstrip('0').rstrip('.') in w for k, w in zip(['most wins', 'most kills', 'best K/D', 'most games'], week)), f'{size}: this week', week)
    bad = await ev(p, CUT); check(not bad, f'{size}: every number is whole and no name runs over them', bad[:4])
    await p.tap('.bd-row >> nth=1'); await p.wait_for_timeout(300); n = real['players'][1]['name']; h = real['h2h']
    vs = dict(await ev(p, "() => [...document.querySelectorAll('.bd-vrow')].map(n => [n.children[0].textContent, n.children[1].textContent])")); get = lambda a, b: h.get(a.lower(), {}).get(b.lower(), 0)
    check(await text(p, '.bd-vhead h2') == n and vs == {o['name']: f"{get(n, o['name'])}:{get(o['name'], n)}" for o in real['players'] if o['name'] != n and get(n, o['name']) + get(o['name'], n)}, f'{size}: a tap on a player shows wins and losses against the others', vs)
    await p.keyboard.press('Escape'); await p.wait_for_timeout(100); check(await ev(p, "document.querySelector('.bd-vs').hidden") and await ev(p, '__tank.state') == 'board', f'{size}: Escape closes it and stays')
    await p.tap('.bd-tab >> nth=1'); await p.wait_for_timeout(700); t = await ev(p, TABLE); bad = await ev(p, CUT)
    check([r[0] for r in t] == [await ev(p, 'k => __tank.SKINS.find(s => s.id === k).name', o['id']) for o in real['heroes']] and not bad, f'{size}: the heroes by their names', [t, bad[:3]])
    await p.tap('.bd-back'); await p.wait_for_timeout(150); check(await ev(p, '[__tank.state, __tank.menuPage()]') == ['title', 'mode'], f'{size}: Back'); await p.context.close()
  # the answers that are not a table: one after the other on one page, with Retry in between
  p = await opened(br, port, 'states', PHONE); how = {'v': 'fail'}
  async def answer(route):
    if how['v'] == 'fail': await route.fulfill(status=500, body='no')
    elif how['v'] == 'odd': await route.fulfill(json={'hello': 1})
    elif how['v'] == 'none': await route.fulfill(json={'players': [], 'titles': [], 'h2h': {}, 'heroes': [], 'total': 0})
    elif how['v'] == 'off': await route.abort()
    elif how['v'] == 'slow': await asyncio.sleep(1); await route.continue_()
    else: await route.continue_()
  await p.route('**/board', answer); await p.tap('#menu nav .nav-btn >> nth=1'); await p.wait_for_timeout(300); seen = [await ev(p, SHOWN)]
  for v, wait in (('odd', 300), ('off', 300), ('slow', 300), ('', 1100)):
    how['v'] = v or how['v']
    if v: await p.tap('.bd-state .bd-go')
    await p.wait_for_timeout(wait); seen.append(await ev(p, SHOWN) + ([await ev(p, "document.querySelectorAll('.bd-row').length")] if not v else []))
  E, L = [False, False, True], [True, False, False]
  check(seen == [E, E, E, L, [False] * 3 + [10]], 'the server refuses, answers nonsense or is away: an error; Retry loads, then the table is back', seen)
  await p.tap('.bd-back'); how['v'] = 'none'; await p.wait_for_timeout(150); await p.tap('#menu nav .nav-btn >> nth=1'); await p.wait_for_timeout(300)
  check(await ev(p, SHOWN) == [False, True, False] and await ev(p, "document.querySelector('.bd-champ').hidden"), 'nobody has played: No games yet, and no champion')
  await p.tap('.bd-back'); await p.wait_for_timeout(100); await online(p); await p.tap('.lo-board'); await p.wait_for_timeout(200); await p.tap('.bd-back'); await p.wait_for_timeout(200); check(await ev(p, '[__tank.state, __tank.menuPage()]') == ['online', 'lobby'], 'opened from the online page, Back goes there'); await p.context.close()
  p = await opened(br, port, 'demo', PHONE, '?nosplash=1&demo=1'); await p.route('**/board', lambda r: r.abort()); await p.tap('#menu nav .nav-btn >> nth=1'); await p.wait_for_timeout(300)
  src = open(os.path.join(ROOT, 'index.html'), encoding='utf8').read()
  check(await ev(p, SHOWN) == E and not re.search(r"'Mia'|\bMia\b|Computer 1|get\('demo'\)", src) and len(re.findall(r'<script\b', src)) == 1, 'nothing of the design’s made-up rooms and players is left, in the one <script>'); await p.context.close()

async def where(br, port):                                   # the canvas pages are still there
  for size, q in (((390, 844), '?nosplash=1'), (TABLET, '?oldmenu=1')):
    p = await opened(br, port, f'old {size}', size, q); seen = []
    for js in ('__tank.net.goOnline()', '__tank.openBoard()'): await ev(p, js); await p.wait_for_timeout(200); seen.append(await ev(p, "[__tank.menuUp, document.elementFromPoint(innerWidth / 2, innerHeight / 2).id]"))
    await ev(p, '__tank.goMenu()'); await ev(p, '__tank.net.goOnline()'); await ev(p, '__tank.net.startHosting()'); await until(p, '__tank.lobby.seats.length === 1'); seen.append(await ev(p, "[__tank.menuUp, document.elementFromPoint(innerWidth / 2, innerHeight / 2).id]"))
    check(seen == [[False, 'game']] * 3, f'{size} {q}: the pages drawn on the canvas, as before', seen); await p.context.close()
  # turned while in a room and typing
  p = await opened(br, port, 'turned', TABLET, own='Ann'); await online(p); await p.tap('.lo-create'); await until(p, in_room); code = await text(p, '.lo-code')
  await p.tap('.lo-self'); await p.keyboard.press('End'); await p.keyboard.type('a'); await p.set_viewport_size({'width': 390, 'height': 844}); await p.wait_for_timeout(300); up = await ev(p, '[__tank.menuUp, __tank.myName || localStorage.getItem("tankduel-name")]')
  await p.set_viewport_size({'width': 1180, 'height': 820}); await p.wait_for_timeout(300); check(up == [False, 'Anna'] and await ev(p, in_room) and await text(p, '.lo-code') == code, 'turned upright and back: the same room, the name kept', up)
  # keys: only typing is typing
  was = await ev(p, 'JSON.stringify(__tank.settings())'); await p.fill('.lo-self', ''); await p.tap('.lo-self'); await p.keyboard.type('g o mb 12'); v = await p.input_value('.lo-self'); await p.keyboard.press('Enter'); await p.wait_for_timeout(100)
  check(v == 'g o mb 12' and was == await ev(p, 'JSON.stringify(__tank.settings())') and await ev(p, in_room), 'letters, digits and spaces typed in the name are only the name', v)
  await p.keyboard.press('Escape'); await p.wait_for_timeout(150); check(await ev(p, '[__tank.state, __tank.menuPage()]') == ['title', 'mode'], 'Escape in the room: the home menu'); await p.context.close()

FITS = """() => { const bad = [], W = innerWidth, H = innerHeight, seen = n => n.offsetParent, name = n => (n.className + ' ' + (n.textContent || n.value)).slice(0, 40);
  const all = [...document.querySelectorAll('#menu button, #menu input')].filter(seen), box = new Map(all.map(n => [n, n.getBoundingClientRect()]));
  for (const [n, b] of box) { if (b.left < -.5 || b.top < -.5 || b.right > W + .5 || b.bottom > H + .5) bad.push('off the screen: ' + name(n)); if (b.height < (H < 385 ? 29.5 : n.disabled ? 29.5 : 43.5)) bad.push('small: ' + b.height + ' ' + name(n)); if (n.scrollWidth > n.clientWidth + 1) bad.push('cut: ' + name(n)); }
  all.forEach((a, i) => all.slice(i + 1).forEach(b => { const x = box.get(a), y = box.get(b); if (x.left < y.right - 1 && y.left < x.right - 1 && x.top < y.bottom - 1 && y.top < x.bottom - 1) bad.push('on top of each other: ' + name(a) + ' / ' + name(b)); }));
  for (const n of document.querySelectorAll('.lo-pname, .lo-pskin, .lo-tag, .lo-count, .lo-code, .lo-msg, .lo-skin-text, .lo-in h1')) if (seen(n) && n.scrollWidth > n.clientWidth + 1 && getComputedStyle(n).display !== 'inline') bad.push('cut: ' + name(n));
  return bad; }"""
async def fits(br, port):
  async def one(size, own):
    p = await opened(br, port, f'fits {size}', size, own=own); await online(p); await p.wait_for_timeout(700)
    await ev(p, "localStorage.setItem('tankduel-last', JSON.stringify({ code: '1234', at: Date.now() }))"); await ev(p, "[...Array(22)].forEach(() => document.querySelectorAll('.lo-step')[1].click())"); await p.wait_for_timeout(150); a = await ev(p, FITS)
    await p.tap('.lo-create'); await until(p, in_room); await ev(p, "__tank.applyMenu({ kind: 'game', v: 'soccer' })"); await p.wait_for_timeout(300)
    for _ in range(4): await p.tap('.lo-cpu >> nth=1')
    r = await see(p, lambda r: len(r) == 5 and r[0][3] != ''); b = await ev(p, FITS)
    check(len(r) == 5 and not a and not b, f'{size}: a full room with the longest name ({own}), nothing cut, covered or off the screen', [len(r), a[:4], b[:4]]); await p.context.close()
  # the widest twelve, on every size; the two smallest are phones whose browser still shows its bars
  sizes = [TABLET, PHONE, (932, 430), (1366, 768), (667, 375), (844, 340)]
  for k in range(0, len(sizes), 2): await asyncio.gather(*(one(s, n) for s, n in zip(sizes[k:k + 2], ('WWWWWWWWWWWW', '中文名字很长的玩家十二个' if k else 'MMMMMMMMMMMM'))))

async def shots(br, port, folder):
  os.makedirs(folder, exist_ok=True)
  async def one(size):
    pic = lambda p, n: p.screenshot(path=os.path.join(folder, f'{n}-{size[0]}x{size[1]}.png'))
    A = await opened(br, port, 'shots', size, own='Annie', scale=2); B = await opened(br, port, 'shots', PHONE, own='Leo'); await online(A); await A.wait_for_timeout(900); await pic(A, 'lobby')
    await A.tap('.lo-create'); await until(A, in_room); await online(B); await join(B, await text(A, '.lo-code')); await until(B, in_room); await A.tap('.lo-cpu >> nth=1'); await ev(A, "__tank.applyMenu({ kind: 'game', v: 'teams' })")
    await see(A, lambda r: len(r) == 3 and r[2][3] != ''); await A.wait_for_timeout(500); await pic(A, 'room'); await A.tap('.lo-leave:visible'); await A.tap('.lo-board'); await A.wait_for_timeout(1300); await pic(A, 'leaderboard')
    await A.context.close(); await B.context.close()
  await asyncio.gather(one(TABLET), one(PHONE))

PARTS = dict(walk=walk, device=device, drop=drop, board=board, where=where, fits=fits)
async def main():
  pics = sys.argv[1:2] == ['--shots']; todo = ['board'] if pics else sys.argv[1:] or list(PARTS); servers = []
  try:
    for n in todo:
      if n != 'drop': servers.append(start(PORTS[n], played() if n == 'board' else None))
    async with async_playwright() as pw:
      async def run(n):
        br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'])
        try: await (shots(br, PORTS[n], sys.argv[2]) if pics else PARTS[n](br, PORTS[n]))
        except Exception as e: check(False, f'{n} ran to its end', repr(e)[:600])
        await br.close()
      # the walk-through first, on its own two browsers' time; the others two by two beside it
      two = asyncio.Semaphore(2)
      async def turn(n):
        async with two: await run(n)
      await asyncio.gather(*(run(n) if n == 'walk' else turn(n) for n in todo))
    check(not errors, 'no script errors', errors[:4])
  finally:
    for s in servers: s.kill()
  sys.exit(1 if failed else 0)
asyncio.run(main())
