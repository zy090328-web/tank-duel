# The game finds the fastest way between players by itself: direct links are tried again, a dead one is noticed, a host
# far from guests it cannot reach takes the room to the server. Starts its own server. python3 tests/auto_route.py
import asyncio, os, subprocess, tempfile, time
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PORT = 8801; URL = f'http://127.0.0.1:{PORT}/'
fails = []
def check(name, ok, more=''):
  print(('PASS ' if ok else 'FAIL ') + name, more, flush=True); fails.extend([] if ok else [name])
UNIT = r'''
const fs=require('fs'), S=fs.readFileSync('server.js','utf8'), H=fs.readFileSync('index.html','utf8');
const grab=(s,a,b)=>{const i=s.indexOf(a);return s.slice(i,s.indexOf(b,i));};
const d=new Function(grab(H,'const isObj','class RelayPeer')+'return snapDiff;')(), ap=new Function('const isObj = v => v !== null && typeof v === "object";'+grab(S,'function applyDiff','function fromHost')+'return applyDiff;')();
let seed=9; const R=n=>(seed=(seed*1103515245+12345)&0x7fffffff)%n;
const val=q=>{const k=R(q>3?4:7);return k==0?null:k==1?R(3):k==2?'s'+R(3):k==3?!!R(2):k<6?Array.from({length:R(5)},()=>val(q+1)):Object.fromEntries(Array.from({length:R(4)},()=>['k'+R(5),val(q+1)]));};
const mut=v=>R(4)==0?val(1):Array.isArray(v)?v.map(mut):v&&typeof v=='object'?Object.fromEntries(Object.entries(v).map(([k,x])=>[k,mut(x)])):v;
let bad=0; for(let i=0;i<30000;i++){const a={x:val(0),y:val(0)},b=mut(a),q=d(a,b),o=ap(a,JSON.parse(JSON.stringify(q===undefined?{}:q)));try{require('assert').deepStrictEqual(o,JSON.parse(JSON.stringify(b)));}catch(e){bad++;}}
console.log(bad, Object.keys(ap({a:1},{b:2})).length);'''
NO_RTC = 'delete window.RTCPeerConnection;'
CUT = "window.__cut=false;{const s=RTCDataChannel.prototype.send;RTCDataChannel.prototype.send=function(d){if(!window.__cut)s.call(this,d);};}"      # the link goes dead without a word
FIRST_FAILS = "{let n=0;const r=RTCPeerConnection.prototype.setRemoteDescription;RTCPeerConnection.prototype.setRemoteDescription=function(d){return n++?r.call(this,d):Promise.reject(new Error('blocked'));};}"
GAP = 'ms=>new Promise(r=>{let l=0,g=0,s=performance.now(),p=s;const f=()=>{const x=__tank.net.snaps,t=x.length&&x[x.length-1].ts,n=performance.now();if(t!==l){g=Math.max(g,n-p);l=t;p=n;}n-s<ms?setTimeout(f,5):r(Math.round(Math.max(g,n-p)));};f();})'
async def main():
  r = subprocess.run(['node', '-e', UNIT], cwd=ROOT, capture_output=True, text=True)
  check('snapDiff and the server\'s applyDiff agree; no new keys', r.stdout.strip() == '0 1', r.stdout.strip() + r.stderr[:300])
  srv = subprocess.Popen(['node', 'server.js'], cwd=ROOT, env=dict(os.environ, PORT=str(PORT), DATA_DIR=tempfile.mkdtemp(), TEST_HOOKS='1'), stdout=subprocess.DEVNULL)
  time.sleep(1.2)
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows', '--disable-features=WebRtcHideLocalIpsWithMdns'])
      errs = []
      async def page(init=''):
        c = await br.new_context(viewport={'width': 1000, 'height': 600}); p = await c.new_page()
        p.on('pageerror', lambda e: errs.append(str(e)))
        if init: await p.add_init_script(init)
        await p.goto(URL); await p.wait_for_timeout(300); return p
      async def room(*inits):
        ps = [await page(i) for i in inits]
        await ps[0].evaluate('__tank.net.hostGame()'); await ps[0].wait_for_timeout(700); code = await ps[0].evaluate('__tank.net.code')
        for g in ps[1:]: await g.evaluate(f'__tank.net.joinGame("{code}")')
        await ps[0].wait_for_timeout(1500); return code, ps
      async def shut(ps):
        for p in ps: await p.context.close()

      code, ps = await room(CUT, CUT); H, G = ps
      check('two devices link directly', await H.evaluate('__tank.net.direct') == 1 and await G.evaluate('__tank.net.direct') == 1)
      await H.evaluate('__tank.net.hostGo()'); await H.wait_for_function("__tank.state==='play'", timeout=9000); await G.wait_for_function("__tank.state==='play'")
      check('START with direct links plays on this device', await H.evaluate('__tank.net.mode') == 'host' and await G.evaluate('__tank.net.code') == code)
      for p in ps: await p.evaluate('window.__cut=true')
      g = await G.evaluate(GAP, 2500); check('a link that dies silently: the server takes over', g < 1500, f'longest gap {g} ms')
      seat = await G.evaluate('__tank.net.mySeat'); at = f'[__tank.tanksNow[{seat}].x,__tank.tanksNow[{seat}].y,__tank.tanksNow[{seat}].angle]'; a = await H.evaluate(at)
      for k in ('ArrowUp', 'ArrowRight', 'ArrowDown'): await G.keyboard.down(k); await G.wait_for_timeout(350); await G.keyboard.up(k)
      b = await H.evaluate(at); check('and inputs still arrive', max(abs(x - y) for x, y in zip(a, b)) > 0.1, (a, b))
      for p in ps: await p.evaluate('window.__cut=false')
      await H.wait_for_timeout(1500); check('the link is used again when it works', await H.evaluate('__tank.net.direct') == 1 and await G.evaluate('__tank.net.direct') == 1)
      await shut(ps)

      code, ps = await room('', FIRST_FAILS); H, G = ps
      check('first try fails: playing through the server', await H.evaluate('__tank.net.direct') == 0 and await G.evaluate('__tank.net.snaps.length') > 0)
      t = time.time()
      try: await H.wait_for_function('__tank.net.direct===1', timeout=20000); ok = True
      except Exception: ok = False
      check('it is tried again and works', ok, f'{time.time() - t:.0f} s later'); await shut(ps)

      code, ps = await room('', NO_RTC, NO_RTC); H, G, G2 = ps
      await H.evaluate("__tank.setSettings({...__tank.settings(),game:'dm',winScore:7})"); await H.evaluate("__tank.applyMenu({kind:'bots',v:1})")
      await G.evaluate("window.__log=[];setInterval(()=>{const s=__tank.state+' '+__tank.net.msg;if(__log[__log.length-1]!==s)__log.push(s)},50)")
      await H.evaluate('__tank.net.hostGo()'); t = time.time()
      try:
        for p in ps: await p.wait_for_function("__tank.state==='play'", timeout=25000)
      except Exception: pass
      st = [await p.evaluate('[__tank.state,__tank.net.mode,__tank.net.dedicated,__tank.net.code,__tank.settings().game,__tank.settings().winScore,__tank.net.seats.length||__tank.net.NP]') for p in ps]
      check('no direct link: everyone is taken to a server room and it starts', all(s[0] == 'play' and s[1] == 'guest' and s[2] and s[3] == st[0][3] != code for s in st), st)
      check('settings and computer tank come along', all(s[4:6] == ['dm', 7] for s in st) and await H.evaluate('__tank.net.NP') == 4, f'{time.time() - t:.1f} s'); print('   guest saw', await G.evaluate('__log'))
      check('the old room is gone', not await H.evaluate('__tank.net.moving')); await shut(ps)

      A = await page(); await A.evaluate('__tank.net.startHosting()'); await A.wait_for_timeout(400)
      await A.evaluate('__tank.net.goOnline()'); await A.wait_for_timeout(400); kinds = await A.evaluate('__tank.net.netItems().map(i=>i.kind)')
      check('one button to create a game', 'lan' not in kinds and kinds[:2] == ['host', 'join'], kinds)
      await A.evaluate('__tank.net.startHosting()'); await A.wait_for_timeout(1500); check('near the server: a server room', await A.evaluate('__tank.net.dedicated') and await A.evaluate('__tank.net.mode') == 'guest'); await A.context.close()
      A = await page("{const f=window.fetch;window.fetch=async(...a)=>{await new Promise(r=>setTimeout(r,200));return f(...a);};}"); await A.evaluate('__tank.net.goOnline()'); await A.wait_for_timeout(500)
      await A.evaluate('__tank.net.startHosting()'); await A.wait_for_timeout(2000); check('far from it: this device hosts', await A.evaluate('__tank.net.mode') == 'host', await A.evaluate('__tank.state'))
      check('no page errors', not errs, errs[:3]); await br.close()
  finally: srv.kill()
  print('FAILED: ' + ', '.join(fails) if fails else 'all passed'); raise SystemExit(bool(fails))
asyncio.run(main())
