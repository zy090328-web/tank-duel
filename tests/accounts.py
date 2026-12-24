# Accounts: the server's rules (names, emails, passwords, guessing limits, other sites, what is on disk), then the
# sheet in the game: sign up, reload, another device by email, recovery code, sign out, delete.
# Starts its own server on port 8798 with a fresh data folder. SHOTS=<folder> also saves screenshots.
import asyncio, http.cookiejar, json, os, shutil, subprocess, tempfile, time, urllib.error, urllib.request
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8798; URL = f'http://127.0.0.1:{PORT}/'; SHOTS = os.environ.get('SHOTS')
errors = []
def check(cond, msg):
  print(('PASS ' if cond else 'FAIL ') + msg)
  if not cond: check.failed = True
check.failed = False
DATA = tempfile.mkdtemp()
FILE = os.path.join(DATA, 'accounts.json')
def start():
  p = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=dict(os.environ, PORT=str(PORT), DATA_DIR=DATA), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  for _ in range(50):
    try: urllib.request.urlopen(URL + 'healthz', timeout=1); return p
    except Exception: time.sleep(0.1)
  return p
def stop(p): p.terminate(); p.wait()
class Device:
  def __init__(self): self.jar = http.cookiejar.CookieJar(); self.o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
  def __call__(self, what, data=None, headers=None, raw=None):
    body = raw if raw is not None else None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(URL + 'api/' + what, data=body, headers={'content-type': 'application/json', **(headers or {})})
    try: x = self.o.open(r, timeout=10); return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

def server_rules():
  A, B = Device(), Device()
  check(A('me') == (200, {'user': None}), 'nobody is signed in at first')
  bad = [({'name': 'A'}, 'name'), ({'name': 'x' * 13}, 'name'), ({'name': 'a@b'}, 'name'), ({'name': 'CPU 1'}, 'name'), ({'name': 'a\u200bb'}, 'name'), ({'name': 5}, 'name'),
    ({'email': 'nope'}, 'email'), ({'password': 'short'}, 'password'), ({'password': '12345678'}, 'password'), ({'password': None}, 'password')]
  got = [A('register', {'name': 'Ethan', 'password': 'tank-tank-1', **d}) for d, _ in bad]
  check(all(s == 400 and o['field'] == f for (s, o), (_, f) in zip(got, bad)), f'bad names, emails and passwords are refused {[s for s, _ in got]}')
  s, o = A('register', {'name': ' Ethan ', 'email': 'Ethan@Example.com', 'password': 'tank-tank-1', 'skin': 'frost'})
  code = o.get('recovery', '')
  check(s == 200 and o['user']['name'] == 'Ethan' and o['user']['email'] == 'ethan@example.com' and o['user']['skin'] == 'frost' and len(code) == 19, f"sign up {o.get('user')}")
  check(A('me')[1]['user']['name'] == 'Ethan', 'signed in straight away')
  c = next(iter(A.jar)); check(c.has_nonstandard_attr('HttpOnly') and c.get_nonstandard_attr('SameSite') == 'Lax', 'the cookie is out of reach of scripts and other sites')
  s1, o1 = B('register', {'name': 'eTHAN', 'password': 'other-pass-1'}); s2, o2 = B('register', {'name': 'Mia', 'email': 'ETHAN@example.com', 'password': 'other-pass-1'})
  check((s1, o1['field'], s2, o2['field']) == (409, 'name', 409, 'email'), 'a name or an email is used once, whatever the capitals')
  check(B('register', {'name': '小明', 'password': 'other-pass-1'})[0] == 200, 'a Chinese name and no email will do')
  check(Device()('login', {'id': 'ethan', 'password': 'tank-tank-1'})[0] == 200 and Device()('login', {'id': ' ETHAN@example.com', 'password': 'tank-tank-1'})[0] == 200 and Device()('login', {'id': '小明', 'password': 'other-pass-1'})[0] == 200, 'sign in by name or by email')
  w, n = Device()('login', {'id': 'ethan', 'password': 'wrong-one'}), Device()('login', {'id': 'nobody', 'password': 'wrong-one'})
  check(w[0] == n[0] == 401 and w[1] == n[1], 'a wrong password and an unknown name get the same answer')
  # other sites, odd requests
  check(A('delete', {'password': 'tank-tank-1'}, {'origin': 'https://evil.example'})[0] == 403 and A('delete', {'password': 'tank-tank-1'}, {'content-type': 'text/plain'})[0] == 403, 'another site cannot act for a signed-in player')
  check([A('login', raw=b'[1]')[0], A('login', raw=b'{')[0], A('login', raw=b'"' + b'x' * 9000 + b'"')[0], A('constructor', {})[0], A('login')[0], Device()('profile', {})[0]] == [400, 400, 413, 404, 405, 401], 'odd requests are turned away')
  # what is on disk
  raw = open(FILE, encoding='utf8').read()
  check('tank-tank-1' not in raw and code not in raw and code.replace('-', '') not in raw and c.value not in raw, 'no password, recovery code or cookie in the file')
  check(oct(os.stat(FILE).st_mode & 0o777) == '0o600', 'only the server can read the file')
  # password and recovery code
  E = Device(); E('login', {'id': 'Ethan', 'password': 'tank-tank-1'})
  check(A('password', {'old': 'nope-nope', 'password': 'tank-tank-2'})[0] == 401, 'changing the password needs the old one')
  check(A('password', {'old': 'tank-tank-1', 'password': 'tank-tank-2'})[0] == 200 and A('me')[1]['user'] and not E('me')[1]['user'], 'a new password signs the other devices out, not this one')
  check(E('reset', {'id': 'Ethan', 'code': 'AAAA-AAAA-AAAA-AAAA', 'password': 'tank-tank-3'})[0] == 401, 'a made-up recovery code does not work')
  s, o = E('reset', {'id': 'ethan@example.com', 'code': code.lower().replace('-', ' '), 'password': 'tank-tank-3'})
  check(s == 200 and o['recovery'] != code and not A('me')[1]['user'], 'the recovery code sets a new password and signs everyone else out')
  check(Device()('reset', {'id': 'Ethan', 'code': code, 'password': 'tank-tank-4'})[0] == 401, 'a recovery code works once')
  # two sign-ups for one name at the same moment
  import concurrent.futures as cf
  with cf.ThreadPoolExecutor(4) as ex: r = sorted(x[0] for x in ex.map(lambda i: Device()('register', {'name': 'Twin', 'password': f'twin-pass-{i}'}), range(4)))
  check(r == [200, 409, 409, 409], f'four sign-ups for one name at once: one gets it {r}')
  # guessing
  r = [Device()('login', {'id': 'Twin', 'password': f'guess-{i}'})[0] for i in range(10)]
  check(r == [401] * 8 + [429] * 2, f'guessing is stopped {r}')
  check(Device()('login', {'id': 'Ethan', 'password': 'tank-tank-3'})[0] == 200, 'which does not lock out a friend on the same Wi-Fi')
  check(E('delete', {'password': 'tank-tank-3'})[0] == 200 and not E('me')[1]['user'] and Device()('login', {'id': 'Ethan', 'password': 'tank-tank-3'})[0] == 401, 'a deleted account is gone')
  return B

async def in_the_game():
  async with async_playwright() as pw:
    br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    async def device(w, h, touch=True):
      ctx = await br.new_context(viewport={'width': w, 'height': h}, has_touch=touch); p = await ctx.new_page()
      p.on('pageerror', lambda e: errors.append(str(e)))
      p.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'Failed to load resource' not in m.text else None)
      await p.goto(URL); await p.wait_for_selector('#accountbtn:visible'); return p
    async def shot(p, name):
      if SHOTS: await p.wait_for_timeout(200); await p.screenshot(path=f'{SHOTS}/{name}.png')
    ev = lambda p, js: p.evaluate(js)
    async def fill(p, **f):
      for k, v in f.items(): await p.fill(f'#acc-{k}', v)
    A = await device(1180, 820)
    await shot(A, 'title')
    await ev(A, "__tank.setMySkin('titan')")
    await A.tap('#accountbtn'); await shot(A, 'login')
    await A.tap('text=Create account'); await shot(A, 'register')
    await A.tap('.go'); check('Player name' in await A.inner_text('.err'), 'an empty form says what is missing')
    await A.fill('#acc-name', 'Leo'); await A.fill('#acc-email', 'leo@example.com'); await A.fill('#acc-password', 'short'); await A.tap('.go')
    await A.wait_for_function("document.querySelector('.err').textContent.includes('8 characters')"); await shot(A, 'error')
    await A.fill('#acc-password', 'leo-password'); await A.keyboard.press('Enter')
    await A.wait_for_selector('.code'); code = await A.inner_text('.code'); await shot(A, 'code')
    await A.keyboard.press('Escape'); check(await A.is_visible('.code'), 'Escape does not lose the recovery code')
    await A.tap('.go'); await A.wait_for_timeout(200)
    check(await ev(A, '[__tank.myName, __tank.state, document.getElementById("accountbtn").textContent]') == ['Leo', 'title', 'Leo'], 'signed up in the game: the player name is the account’s, still on the title')
    await shot(A, 'title_in'); await A.reload(); await A.wait_for_function("__tank.account && __tank.account.name === 'Leo'"); check(True, 'still signed in after a reload')
    # a phone, by email: same name and hero; a hero picked there is on the tablet after a reload
    B = await device(844, 390)
    await B.tap('#accountbtn'); await shot(B, 'phone_login'); await fill(B, id='leo@example.com', password='leo-password'); await B.tap('.go')
    await B.wait_for_function('!!__tank.account')
    check(await ev(B, '[__tank.myName, __tank.mySkin]') == ['Leo', 'titan'], 'another device gets the name and the hero')
    await ev(B, "__tank.setMySkin('blade')"); await B.wait_for_timeout(1000); await A.reload(); await A.wait_for_function('!!__tank.account')
    check(await ev(A, '__tank.mySkin') == 'blade', 'a hero picked on one device is there on the other')
    # the name chip on the online screen opens the account; its button goes away in a game
    await ev(A, '__tank.net.goOnline()'); await A.wait_for_timeout(500); await shot(A, 'online')
    await ev(A, "__tank.applyMenu(__tank.net.netItems().find(i => i.kind === 'name'))"); await A.wait_for_selector('#account dl'); await A.wait_for_timeout(300); await shot(A, 'me')
    check('Leo' in await A.inner_text('#account h2'), 'the name on the online screen opens the account')
    await A.tap('.x'); await ev(A, '__tank.goMenu(); __tank.setupLocal(); __tank.startMatch()'); await A.wait_for_timeout(300)
    check(not await A.is_visible('#accountbtn'), 'no account button during a game'); await ev(A, '__tank.goMenu()')
    # forgotten password on a phone held upright; that signs the others out
    C = await device(390, 844)
    await C.tap('#accountbtn'); await C.tap('text=Forgot your password?'); await fill(C, id='Leo', code=code, password='leo-password-2'); await shot(C, 'phone_reset'); await C.tap('.go')
    await C.wait_for_selector('.code'); check(await C.inner_text('.code') != code, 'recovery code sets a new password and gives a new code'); await shot(C, 'phone_code'); await C.tap('.go')
    await A.tap('#accountbtn'); await A.wait_for_selector('#acc-id'); check(await ev(A, '__tank.account === null && __tank.myName === ""'), 'a device signed out elsewhere notices'); await A.tap('.x')
    # a keyboard: typing in the sheet leaves the menus alone, Enter on the button opens it
    K = await device(1280, 720, False)
    await K.focus('#accountbtn'); await K.keyboard.press('Enter'); await K.wait_for_selector('#acc-id'); before = await ev(K, 'JSON.stringify(__tank.settings())')
    await K.keyboard.type('gpmnbco 1'); check(await K.input_value('#acc-id') == 'gpmnbco 1' and await ev(K, 'JSON.stringify(__tank.settings())') == before and await ev(K, '__tank.state') == 'title', 'typing in the sheet does not press menu keys')
    await K.keyboard.press('Escape'); check(not await K.is_visible('#account'), 'Escape closes the sheet')
    # sign out, delete
    await C.tap('#accountbtn'); await C.wait_for_timeout(300); await shot(C, 'phone_me'); await C.tap('text=Sign out'); await C.wait_for_function('!__tank.account')
    check(await ev(C, '[__tank.myName, localStorage.getItem("tankduel-name")]') == ['', ''], 'signing out clears the name on that device')
    await C.wait_for_selector('#account', state='hidden')
    await C.tap('#accountbtn'); await fill(C, id='leo', password='leo-password-2'); await C.tap('.go'); await C.wait_for_function('!!__tank.account')
    await C.tap('#accountbtn'); await C.tap('text=Delete account'); await shot(C, 'phone_delete'); await C.fill('#acc-password', 'leo-password-2'); await C.tap('.go'); await C.wait_for_function('!__tank.account')
    check('deleted' in await C.inner_text('.err'), 'account deleted from the game')
    # a page from somewhere without this server has no button
    D = await (await br.new_context(has_touch=True)).new_page(); await D.route('**/api/me', lambda r: r.fulfill(status=404, body='not found')); await D.goto(URL); await D.wait_for_timeout(800)
    check(not await D.is_visible('#accountbtn'), 'no button where there are no accounts')
    await br.close()

srv = start()
try:
  B = server_rules()
  stop(srv); srv = start()
  check(B('me')[1]['user']['name'] == '小明', 'accounts and sign-ins survive a restart')
  if SHOTS: os.makedirs(SHOTS, exist_ok=True)
  asyncio.run(in_the_game())
  stop(srv); open(FILE, 'w').write('{"accounts": [{'); srv = start()
  check(Device()('register', {'name': 'Zed', 'password': 'zed-zed-zed'})[0] == 503 and open(FILE).read() == '{"accounts": [{', 'a damaged file is left alone')
finally:
  stop(srv); shutil.rmtree(DATA, ignore_errors=True)
if errors: print('ERRORS:'); [print('  ', e) for e in errors[:20]]
print('ALL PASS' if not check.failed and not errors else 'SOME FAILED')
