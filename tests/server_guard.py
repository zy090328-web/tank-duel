# The server's own rules: the page comes compressed and a new version is picked up at once; a match result only counts
# from the browser that hosted the room, with the players who were in it; limits; the leaderboard export with a key.
# Starts its own server on port 8797, from a copy of the game in a temporary folder.
import asyncio, base64, gzip, json, os, re, shutil, socket, subprocess, tempfile, time, urllib.error, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8797; URL = f'http://127.0.0.1:{PORT}/'
KEY = 'only-for-this-test'
errors = []
def check(cond, msg):
  print(('PASS ' if cond else 'FAIL ') + msg)
  if not cond: check.failed = True
check.failed = False
APP = tempfile.mkdtemp(); PAGE = os.path.join(APP, 'index.html')
for f in ('server.js', 'accounts.js', 'index.html'): shutil.copy(os.path.join(ROOT, f), APP)
DATA = tempfile.mkdtemp()
def start(**more):
  env = {k: v for k, v in os.environ.items() if k not in ('BOARD_EXPORT_KEY', 'RAILWAY_PROJECT_ID')}
  env.update(PORT=str(PORT), DATA_DIR=DATA, **more)
  p = subprocess.Popen(['node', os.path.join(APP, 'server.js')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  for _ in range(50):
    try: urllib.request.urlopen(URL + 'healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  raise SystemExit('FAIL the server did not start')
def stop(p): p.terminate(); p.wait()
def req(path, headers={}, data=None, method=None):
  try:
    with urllib.request.urlopen(urllib.request.Request(URL + path, data=data, headers=headers, method=method), timeout=5) as r: return r.status, r.headers, r.read()
  except urllib.error.HTTPError as e: return e.code, e.headers, e.read()
def total(): return json.loads(req('board')[2])['total']
n = 0
def result(names, cookie='', id=None, ip=None, bots=()):
  global n; n += 1
  p = [{'n': x, 'w': i == 0, 'k': 1, 'd': 0, 'bot': x in bots, 's': 'scout'} for i, x in enumerate(names)]
  h = {'content-type': 'application/json'}
  if cookie: h['cookie'] = cookie
  if ip: h['x-real-ip'] = ip
  return req('result', h, json.dumps({'id': id or f'm{n}', 'm': 'classic', 'p': p}).encode())[0]

class Line:                                  # a player's line to the server: just enough WebSocket
  def __init__(self, cookie=''):
    self.s = socket.create_connection(('127.0.0.1', PORT), timeout=5); self.f = self.s.makefile('rb')
    self.s.sendall((f'GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n'
      f'Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n' + (f'Cookie: {cookie}\r\n' if cookie else '') + '\r\n').encode())
    head = b''
    while not head.endswith(b'\r\n\r\n'): head += self.f.read(1)
    m = re.search(rb'Set-Cookie: ([^;]+)', head); self.cookie = m.group(1).decode() if m else cookie
    self.wait('hello')
  def send(self, o):
    d = json.dumps(o).encode()
    self.s.sendall(bytes([0x81]) + (bytes([0x80 | len(d)]) if len(d) < 126 else bytes([0xFE]) + len(d).to_bytes(2, 'big')) + b'\0\0\0\0' + d)
  def wait(self, t):
    while True:
      a, b = self.f.read(2); ln = b & 127
      if ln == 126: ln = int.from_bytes(self.f.read(2), 'big')
      d = self.f.read(ln)
      if a == 0x81:
        m = json.loads(d)
        if m['t'] == t: return m
  def close(self): self.f.close(); self.s.close()
def new_cookie(): return req('relay.json')[1]['set-cookie'].split(';')[0]
def room(code, *guests, cookie=None):        # a tablet hosts, guests with these names join
  H = Line(new_cookie() if cookie is None else cookie); H.send({'t': 'host', 'code': code, 'key': 'host' + code}); H.wait('hosting')
  G = []
  for g in guests:
    L = Line(); L.send({'t': 'join', 'code': code}); L.wait('joined'); L.send({'t': 'd', 'd': {'n': g, 'sk': 'scout'}}); H.wait('from'); G.append(L)
  return H, G

def page_checks():
  raw = open(PAGE, 'rb').read()
  st, h, body = req('', {'accept-encoding': 'gzip, br'})
  check(st == 200 and h['content-encoding'] == 'gzip' and gzip.decompress(body) == raw, f'the page comes compressed, {len(raw) // 1024} KB as {len(body) // 1024} KB')
  tag = h['etag']
  check(bool(tag) and h['cache-control'] == 'no-cache' and h['vary'] == 'Accept-Encoding', f'it carries a tag and must be checked on every load ({tag})')
  st, h, body = req('', {'accept-encoding': 'gzip;q=0'})
  check(h['content-encoding'] is None and body == raw and h['etag'] == tag, 'a browser that takes no gzip gets the plain page')
  st, h, body = req('', {'if-none-match': f'"other", {tag}', 'accept-encoding': 'gzip'})
  check(st == 304 and body == b'' and h['etag'] == tag, 'unchanged page: 304 and no download')
  open(PAGE, 'ab').write(b'<!-- v2 -->')
  st, h, body = req('', {'if-none-match': tag, 'accept-encoding': 'gzip'})
  check(st == 200 and h['etag'] != tag and gzip.decompress(body).endswith(b'<!-- v2 -->'), 'changed page: the old tag gets the new version at once')

def result_checks():
  t0 = total()
  c = new_cookie()
  check('tankduel=' in c and req('relay.json', {'cookie': c})[1]['set-cookie'] is None, 'a browser gets one cookie and keeps it')
  check(result(['Al', 'Bea']) == 403, 'a result without a cookie is refused')
  check(result(['Al', 'Bea'], c) == 403, 'a result from a browser that hosted nothing is refused')
  H, G = room('5001', 'Bea', 'Cal')
  check(result(['Al', 'Bea'], G[0].cookie) == 403, 'a guest cannot report for the host')
  check(result(['Al', 'Zed'], H.cookie) == 403, 'a player who was never in the room is refused')
  check(result(['Al', 'Bea', 'Cal', 'Bea'], H.cookie) == 403, 'more players than were in the room are refused')
  check(total() == t0, 'nothing of that is on the board')
  check(result(['Al', 'Bea', 'Cal', 'CPU 1'], H.cookie, 'real', bots=('CPU 1',)) == 200 and total() == t0 + 1, 'the host\'s own result counts')
  check(result(['Al', 'Bea', 'Cal'], H.cookie, 'real') == 400 and total() == t0 + 1, 'sent twice, it counts once')
  H.send({'t': 'end'}); H.close(); [g.close() for g in G]; time.sleep(0.3)
  check(result(['Al', 'Bea'], H.cookie) == 200, 'it still counts when the host has just closed the room')
  codes = [result(['Al', 'Bea'], H.cookie) for _ in range(8)]
  check(codes[0] == 200 and codes[-1] == 429, f'one host sending results without pause is stopped {codes}')
  # a page open since before the update has no cookie: its line brings one
  H, G = room('5002', 'Eve', cookie='')
  check(H.cookie.startswith('tankduel=') and result(['Dee', 'Eve'], H.cookie) == 200, 'a page without a cookie gets one with its line')
  H.close(); [g.close() for g in G]

def limit_checks():
  codes = [result(['Al', 'Bea']) for _ in range(45)]
  check(codes[0] == 403 and codes[-1] == 429, f'one address is limited after {codes.count(403)} more tries')

def railway_checks():
  codes = [result(['Al', 'Bea'], ip='203.0.113.5') for _ in range(41)]
  check(codes[-1] == 429 and result(['Al', 'Bea'], ip='203.0.113.6') == 403, 'behind Railway\'s proxy each player\'s own address is counted')
  codes = [result(['Al', 'Bea'], ip=f'2001:db8:1:2::{i:x}') for i in range(1, 42)]
  check(codes[-1] == 429 and result(['Al', 'Bea'], ip='2001:db8:1:3::1') == 403, 'one IPv6 network counts as one address')

def export_checks():
  auth = {'authorization': 'Bearer ' + KEY}
  check(req('board/export')[0] == 401 and req('board/export', {'authorization': 'Bearer nope'})[0] == 401 and req('board/export?key=' + KEY)[0] == 401, 'export without the right key is refused')
  st, h, body = req('board/export', auth); b = json.loads(body)
  check(st == 200 and len(b['matches']) == b['total'] == total() > 0 and len(b['players']) >= 2 and h['cache-control'] == 'no-store', f'with the key it gives everything: {b["total"]} matches, {len(b["players"])} players')
  check('tankduel=' not in body.decode() and KEY not in body.decode(), 'no cookie or key in it')
  codes = [req('board/export', {'authorization': 'Bearer nope'})[0] for _ in range(12)]
  check(codes[-1] == 429, 'guessing the key is slowed down')

async def browser_checks():
  srv = start()
  async with async_playwright() as pw:
    br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-features=WebRtcHideLocalIpsWithMdns', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows'])
    async def page(name):
      ctx = await br.new_context(viewport={'width': 1000, 'height': 640}); p = await ctx.new_page()
      p.on('pageerror', lambda e: errors.append(f'{name}: {e}'))
      await p.add_init_script(f"if (!localStorage.getItem('tankduel-name')) localStorage.setItem('tankduel-name', '{name}')")
      await p.goto(URL); await p.wait_for_timeout(400); return p
    async def until(p, js, secs):
      for _ in range(int(secs * 4)):
        if await p.evaluate(js): return True
        await p.wait_for_timeout(250)
      return False

    # a player who has the page gets the new version with an ordinary reload
    H = await page('Hal')
    open(PAGE, 'ab').write(b'<i id="v3" hidden></i>')
    await H.reload()
    check(await H.evaluate("!!document.getElementById('v3')"), 'browser: a normal reload shows the new version')
    size = "performance.getEntriesByType('navigation')[0].transferSize"
    await H.reload(); again = await H.evaluate(size)
    check(again < 2000 and await H.evaluate("!!document.getElementById('v3')"), f'browser: a reload with nothing new transfers {again} bytes')

    # Same Wi-Fi game over a direct link; the guest sets its name when the server can no longer hear it
    G = await page('')
    await H.evaluate("__tank.setSettings({ ammo: 'unlimited', powerups: false, maps: 'all', winScore: 3, game: 'classic', soft: false, terrain: false })")
    await H.evaluate('__tank.net.goOnline()'); await H.wait_for_timeout(400)
    await H.evaluate('__tank.net.hostGame()'); await H.wait_for_timeout(1500)
    await G.evaluate(f"__tank.net.joinGame('{await H.evaluate('__tank.net.code')}')")
    check(await until(H, '__tank.net.direct === 1', 8), 'browser: the guest has a direct link')
    await G.evaluate("(() => { const el = document.querySelector('input'); __tank.applyMenu({ kind: 'name' }); el.value = 'Ivy'; el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); })()")
    check(await until(H, "__tank.net.buildSnap().nm.includes('Ivy')", 5), 'browser: the guest\'s new name reaches the host over it')
    end = "(() => { const T = __tank; T.scores[0] = 3; T.state = 'result'; })()"
    async def play(during=None):
      await H.evaluate('__tank.net.hostStart()'); await H.wait_for_timeout(2600)
      if during: await during()
      await H.evaluate(end); await until(H, "__tank.state === 'matchEnd'", 8); await H.wait_for_timeout(1000)
    t0 = total(); await play()
    check(total() == t0 + 1, 'browser: its match is recorded')

    # the server restarts in the middle of a match (an update): the match still counts
    async def restart():
      nonlocal srv
      await H.wait_for_timeout(1200); stop(srv); srv = start()
      check(await until(H, '!!__tank.peer && !__tank.peer.dead && __tank.awaySince === 0', 15), 'browser: the host is back after the server restarted')
    t0 = total(); await play(restart)
    check(total() == t0 + 1, 'browser: a match the server restarted under is recorded')
    await br.close()
  stop(srv)

srv = start(); page_checks(); result_checks(); limit_checks()
check(req('board/export')[0] == 404 and req('board/export', {'authorization': 'Bearer '})[0] == 404, 'no key set on the server: no export at all')
time.sleep(1.8); stop(srv)
srv = start(BOARD_EXPORT_KEY=KEY, RAILWAY_PROJECT_ID='test'); railway_checks(); export_checks(); stop(srv)
asyncio.run(browser_checks())
shutil.rmtree(DATA, ignore_errors=True); shutil.rmtree(APP, ignore_errors=True)
if errors: print('ERRORS:'); [print('  ', e) for e in errors[:20]]
print('ALL PASS' if not check.failed and not errors else 'SOME FAILED')
