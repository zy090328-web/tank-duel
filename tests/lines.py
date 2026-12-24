# Snapshots over several connections: only changes are sent, any one line may die or get stuck, and only
# a player's own page can add lines. Starts its own server. python3 tests/lines.py
import asyncio, json, os, re, subprocess, tempfile, time
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PORT = 8799; URL = f'http://127.0.0.1:{PORT}/'
fails = []
def check(name, ok, more=''):
  print(('PASS ' if ok else 'FAIL ') + name, more); fails.extend([] if ok else [name])
# the server's diff and the page's applyDiff undo each other, and never touch the older snapshot
UNIT = r'''
const fs=require('fs'), S=fs.readFileSync('server.js','utf8'), H=fs.readFileSync('index.html','utf8');
const grab=(s,a,b)=>{const i=s.indexOf(a);return s.slice(i,s.indexOf(b,i));};
const f=new Function(grab(S,'const isObj','function sendSnap')+grab(H,'function applyDiff','// the other way round')+'return {diff,applyDiff};')();
let seed=5; const R=n=>(seed=(seed*1103515245+12345)&0x7fffffff)%n;
const val=d=>{const k=R(d>3?4:7);return k==0?null:k==1?R(3):k==2?'s'+R(3):k==3?!!R(2):k<6?Array.from({length:R(5)},()=>val(d+1)):Object.fromEntries(Array.from({length:R(4)},()=>['k'+R(5),val(d+1)]));};
const mut=v=>R(4)==0?val(1):Array.isArray(v)?v.map(mut):v&&typeof v=='object'?Object.fromEntries(Object.entries(v).map(([k,x])=>[k,mut(x)])):v;
let bad=0; for(let i=0;i<40000;i++){ const a={x:val(0),y:val(0),z:val(0)}, b=mut(a), keep=JSON.stringify(a), d=f.diff(a,b);
  const out=f.applyDiff(a,JSON.parse(JSON.stringify(d===undefined?{}:d)));
  const eq=(p,q)=>{ try{require('assert').deepStrictEqual(p,q);return true;}catch(e){return false;} };
  if(!eq(out,JSON.parse(JSON.stringify(b)))||JSON.stringify(a)!==keep) bad++; }
console.log(bad);'''
async def main():
  r = subprocess.run(['node', '-e', UNIT], cwd=ROOT, capture_output=True, text=True)
  check('40000 random changes survive diff and applyDiff', r.stdout.strip() == '0', r.stdout.strip() + r.stderr[:300])
  srv = subprocess.Popen(['node', 'server.js'], cwd=ROOT, env=dict(os.environ, PORT=str(PORT), DATA_DIR=tempfile.mkdtemp(), TEST_HOOKS='1'), stdout=subprocess.DEVNULL)
  time.sleep(1.2)
  try:
    async with async_playwright() as pw:
      br = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows'])
      errs = []
      async def page(old=False):
        c = await br.new_context(viewport={'width': 1000, 'height': 600}); p = await c.new_page()
        p.on('pageerror', lambda e: errs.append(str(e)))
        await p.add_init_script("window.__ws=[];const W=WebSocket;window.WebSocket=class extends W{constructor(u){super(u);__ws.push(this);this.addEventListener('message',e=>{if(e.data.startsWith('{\"t\":\"joined')&&JSON.parse(e.data).tok)window.__tok=JSON.parse(e.data).tok;});}" +
          ("send(d){super.send(d.replace(',\"x\":1',''));}" if old else '') + "};")
        await p.goto(URL); await p.wait_for_timeout(300); return p
      A, B = await page(), await page(old=True)
      live = lambda p: p.evaluate('__ws.filter(w=>w.readyState===1).length')
      await A.evaluate('__tank.net.createGame()'); await A.wait_for_function('__tank.net.isLeader')
      code = await A.evaluate('__tank.net.code'); await B.evaluate(f'__tank.net.joinGame("{code}")'); await B.wait_for_timeout(1500)
      check('a new page opens 3 lines', await live(A) == 3, await live(A))
      check('a page from before keeps one line', await live(B) == 1, (await live(B), await B.evaluate('[__tank.state,__tank.net.seats.length,__ws.map(w=>w.readyState)]')))
      await A.evaluate("__tank.net.sendCmd('start')"); await A.wait_for_function("__tank.state==='play'", timeout=15000); await B.wait_for_function("__tank.state==='play'")
      same = lambda: asyncio.gather(*[p.evaluate('new Promise(r=>{const m=new Map();const t0=performance.now();const f=()=>{for(const s of __tank.net.snaps)m.set(s.ts,JSON.stringify(s.g));performance.now()-t0<1500?setTimeout(f,40):r([...m]);};f();})') for p in (A, B)])
      a, b = map(dict, await same()); both = [k for k in a if k in b]
      check('both pages hold identical snapshots', len(both) > 20 and all(a[k] == b[k] for k in both), len(both))
      ts = await A.evaluate('__tank.net.snaps.map(s=>s.ts)'); check('no snapshot twice, in order', all(x < y for x, y in zip(ts, ts[1:])))
      fresh = lambda: A.evaluate('new Promise(r=>{let l=0,g=0,s=performance.now(),p=s;const f=()=>{const x=__tank.net.snaps,t=x.length&&x[x.length-1].ts,n=performance.now();if(t!==l){g=Math.max(g,n-p);l=t;p=n;}n-s<1200?setTimeout(f,5):r(Math.max(g,n-p));};f();})')
      await A.evaluate('__ws[1].close()'); g = await fresh()
      check('one extra line gone: no gap', g < 200, f'{g:.0f} ms'); await A.wait_for_timeout(3000)
      check('it is opened again', await live(A) == 3, await live(A))
      seat = await A.evaluate('__tank.net.mySeat'); n0 = await B.evaluate(f'[__tank.tanksNow[{seat}].x,__tank.tanksNow[{seat}].y,__tank.tanksNow[{seat}].angle]')
      await A.evaluate("__ws[0].send=()=>{}")                     # its first line takes nothing any more
      for k in ('ArrowUp', 'ArrowRight', 'ArrowDown', 'ArrowLeft'):
        await A.keyboard.down(k); await A.wait_for_timeout(350); await A.keyboard.up(k)
      n1 = await B.evaluate(f'[__tank.tanksNow[{seat}].x,__tank.tanksNow[{seat}].y,__tank.tanksNow[{seat}].angle]')
      check('inputs still arrive when the first line is stuck', max(abs(x - y) for x, y in zip(n0, n1)) > 0.1, (n0, n1))
      tok = await A.evaluate('window.__tok')
      sneak = lambda t: B.evaluate("t=>new Promise(r=>{const w=new WebSocket(location.origin.replace('http','ws')+'/ws');let got=0;w.onmessage=e=>{const m=JSON.parse(e.data);if(m.t==='hello')w.send(JSON.stringify({t:'line',tok:t}));if(m.t==='s')got++;};w.onclose=()=>r('closed '+got);setTimeout(()=>r('open '+got),900);})", t)
      check('a made-up token is refused', await sneak('0' * 24) == 'closed 0'); check('no more than 3 lines', await sneak(tok) == 'closed 0')
      await A.evaluate('__ws[0].close()'); await A.wait_for_timeout(2500)
      check('back in the same seat after the main line drops', await A.evaluate("__tank.net.mySeat") == seat and await live(A) == 3, (await A.evaluate('__tank.net.mySeat'), await live(A)))
      check('the old token is dead', await sneak(tok) == 'closed 0'); check('no page errors', not errs, errs[:3])
      await br.close()
  finally: srv.kill()
  print('FAILED: ' + ', '.join(fails) if fails else 'all passed'); raise SystemExit(bool(fails))
asyncio.run(main())
