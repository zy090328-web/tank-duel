// Ethan’s Tank Duel - game server.
// Serves the game page and its menu pictures and runs online rooms. For each room created with POST /create, the server
// starts its own copy of the game script (the same code a host tablet runs, with drawing switched
// off) in a sandbox. That copy is the room's host; every player is a guest, so nobody's tablet or
// connection holds the others up. Messages travel over WebSocket; the relay below also still lets
// a tablet host a room itself. No dependencies: a small WebSocket implementation (RFC 6455, text
// frames) sits on Node's http module. Player accounts are in accounts.js.
'use strict';
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const vm = require('vm');
const zlib = require('zlib');

const PORT = process.env.PORT || 8080;
const MAX_FRAME = 64 * 1024;          // nothing in this game is anywhere near this
const MAX_LINES = 3;                  // connections one player may use at once (see 'snapshots over several lines')
const MAX_GUESTS = 4;                 // 5 tanks in all
const TEST_LAG = +process.env.TEST_LAG_MS || 0;   // tests only: delay every message this many ms
const TEST_SPIKE = +process.env.TEST_SPIKE || 0;  // tests only: chance of an extra 150 ms stall
const MAX_ROOMS = 30;                 // server-run rooms at once
const TICK_MS = 1000 / 60;            // how often each room's game loop is driven
const EXPORT_KEY = process.env.BOARD_EXPORT_KEY || '';   // unlocks GET /board/export; without it there is no export

// The page, kept in memory with its gzip copy and a tag made from its contents. It is read again as soon
// as the file changes. Browsers must ask on every load (no-cache); the tag lets them skip the download
// when nothing changed. The tag is weak because the plain and the gzip copy share it.
const PAGE_FILE = path.join(__dirname, 'index.html');
let pageCache = null;
function page() {
  try {
    const st = fs.statSync(PAGE_FILE), sig = `${st.ino}-${st.size}-${st.mtimeMs}`;
    if (pageCache && pageCache.sig === sig) return pageCache;
    const raw = fs.readFileSync(PAGE_FILE);
    pageCache = { sig, raw, gz: zlib.gzipSync(raw, { level: 9 }), etag: `W/"${crypto.createHash('sha256').update(raw).digest('base64url').slice(0, 22)}"` };
  } catch (e) { if (!pageCache) throw e; }        // being replaced this instant: the old copy will do
  return pageCache;
}
page();                                // compress now, not while rooms are running
const takesGzip = h => String(h || '').split(',').some(x => /^\s*(gzip|\*)\s*(;|$)/i.test(x) && !/;\s*q=0(\.0*)?\s*$/i.test(x));
const tagMatches = (h, etag) => String(h || '').split(',').some(x => { x = x.trim(); return x === '*' || x.replace(/^W\//, '') === etag.replace(/^W\//, ''); });

// The menu's pictures. Only a plain name with a hash of its contents in it is ever looked up (no dots, escapes or
// backslashes can get through), and only a real file inside assets/ is sent. A changed picture gets a new name, so
// browsers may keep each one for good.
const ASSET_DIR = path.join(__dirname, 'assets');
const assets = new Map();              // path -> contents, read once
function asset(url) {
  if (!/^\/assets\/(?:[a-z0-9-]+\/)*[a-z0-9-]+\.[0-9a-f]{10}\.webp$/.test(url)) return null;
  if (assets.has(url)) return assets.get(url);
  try {
    const file = fs.realpathSync(path.join(__dirname, url));
    if (!file.startsWith(fs.realpathSync(ASSET_DIR) + path.sep) || !fs.statSync(file).isFile()) return null;
    const body = fs.readFileSync(file);
    assets.set(url, body);
    return body;
  } catch (e) { return null; }
}

/* ---------- leaderboard: the results of online matches between players with names ---------- */
// Kept in a JSON file on a disk that survives deploys (a volume mounted at /data on Railway).
const DATA_DIR = process.env.DATA_DIR || (fs.existsSync('/data') ? '/data' : path.join(__dirname, 'data'));
const BOARD_FILE = path.join(DATA_DIR, 'board.json');
const MAX_MATCHES = 5000;
let board = { matches: [] };
try { const b = JSON.parse(fs.readFileSync(BOARD_FILE, 'utf8')); if (Array.isArray(b.matches)) board = b; } catch (e) {}
console.log(`leaderboard: ${board.matches.length} matches in ${BOARD_FILE}`);
let saveTimer = null;
function saveBoard() {
  if (saveTimer) return;
  saveTimer = setTimeout(() => {
    saveTimer = null;
    try { fs.mkdirSync(DATA_DIR, { recursive: true }); fs.writeFileSync(BOARD_FILE + '.tmp', JSON.stringify(board)); fs.renameSync(BOARD_FILE + '.tmp', BOARD_FILE); }
    catch (e) { console.error('leaderboard not saved:', e.message); }
  }, 1500);
}
const MODES = ['classic', 'teams', 'dm', 'hill', 'base', 'zombie', 'potato', 'gun', 'soccer'];
const seenIds = new Map();                 // match ids already recorded (a result can arrive twice)
const cleanName = v => String(v || '').replace(/[\u0000-\u001f<>]/g, '').trim().slice(0, 12);   // as the game does it
const count = v => Math.max(0, Math.min(999, v | 0));
function addResult(r) {
  if (!r || typeof r !== 'object' || !Array.isArray(r.p) || r.p.length < 2 || r.p.length > 5) return false;
  const id = String(r.id || '').slice(0, 16);
  if (!id || seenIds.has(id)) return false;
  const p = r.p.map(q => ({ n: cleanName(q && q.n), w: !!(q && q.w), k: count(q && q.k), d: count(q && q.d), bot: !!(q && q.bot), s: /^[a-z]{1,12}$/.test(String(q && q.s)) ? String(q.s) : '' }));
  if (p.filter(q => q.n && !q.bot).length < 2) return false;   // it takes two people with names
  seenIds.set(id, Date.now());
  for (const [k, t] of seenIds) if (Date.now() - t > 3600e3) seenIds.delete(k);
  board.matches.push({ t: Date.now(), m: MODES.includes(r.m) ? r.m : 'classic', u: String(r.u || '').slice(0, 12), p });
  if (board.matches.length > MAX_MATCHES) board.matches.splice(0, board.matches.length - MAX_MATCHES);
  saveBoard();
  return true;
}
// totals per player (all time), the week's leaders, and who has beaten whom
function boardStats(limit = 40) {
  const weekAgo = Date.now() - 7 * 864e5, all = new Map(), week = new Map(), h2h = Object.create(null), heroes = new Map();   // no prototype: names are the keys
  const key = n => n.toLowerCase();
  const add = (map, q, m) => {
    const o = map.get(key(q.n)) || { name: q.n, games: 0, wins: 0, kills: 0, deaths: 0, modes: {} };
    o.name = q.n; o.games++; if (q.w) o.wins++; o.kills += q.k; o.deaths += q.d; o.modes[m.m] = (o.modes[m.m] || 0) + 1;
    map.set(key(q.n), o);
  };
  for (const m of board.matches) {
    const people = m.p.filter(q => q.n && !q.bot);
    for (const q of people) {
      add(all, q, m); if (m.t >= weekAgo) add(week, q, m);
      if (q.s) { const h = heroes.get(q.s) || { id: q.s, games: 0, wins: 0, kills: 0, deaths: 0 }; h.games++; if (q.w) h.wins++; h.kills += q.k; h.deaths += q.d; heroes.set(q.s, h); }
    }
    for (const a of people) if (a.w) for (const b of people) if (!b.w && key(a.n) !== key(b.n)) {
      const x = h2h[key(a.n)] || (h2h[key(a.n)] = Object.create(null));
      x[key(b.n)] = (x[key(b.n)] || 0) + 1;
    }
  }
  const fav = o => Object.keys(o.modes).sort((a, b) => o.modes[b] - o.modes[a])[0] || '';
  const players = [...all.values()].map(o => ({ name: o.name, games: o.games, wins: o.wins, kills: o.kills, deaths: o.deaths, fav: fav(o) }))
    .sort((a, b) => b.wins - a.wins || a.games - b.games || b.kills - a.kills).slice(0, limit);
  const w = [...week.values()], top = f => w.length ? w.reduce((a, b) => f(b) > f(a) ? b : a) : null;
  const most = (f, label) => { const o = top(f); return o && f(o) > 0 ? { name: o.name, n: Math.round(f(o) * 100) / 100, label } : null; };
  const titles = [most(o => o.wins, 'most wins'), most(o => o.kills, 'most kills'),
    most(o => o.games >= 5 ? o.kills / Math.max(1, o.deaths) : 0, 'best K/D'), most(o => o.games, 'most games')].filter(Boolean);
  const heroList = [...heroes.values()].sort((a, b) => b.games - a.games || b.wins - a.wins);
  return { players, titles, h2h, heroes: heroList, total: board.matches.length };
}

/* ---------- who may report a result ---------- */
// A Same Wi-Fi game is played on the tablets, so the server cannot see the score. It does see the room: the host
// opens it here and every guest joins here, even when the game itself then goes over a direct link. Each browser
// gets a random cookie; a result counts only if it comes from the browser that hosted a room, and its players are
// the guests who were in that room. Records outlive the room and a server restart, as a match can end after either.
const hash = v => crypto.createHash('sha256').update(String(v)).digest('hex');
const COOKIE = 'tankduel';
const cookieOf = req => (/(?:^|;\s*)tankduel=([0-9a-f]{32})(?:;|$)/.exec(req.headers.cookie || '') || [])[1] || '';
const newCookie = () => { const v = crypto.randomBytes(16).toString('hex'); return { v, header: `${COOKIE}=${v}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict` }; };
const SEEN_KEEP = 30 * 60000, MAX_SEEN = 2000;
const SEEN_FILE = path.join(DATA_DIR, 'rooms.json');
const seenRooms = new Set();             // { by: hash of the host's cookie, at, guests: Map(id -> { names, direct }) }
try {
  for (const x of JSON.parse(fs.readFileSync(SEEN_FILE, 'utf8'))) if (Date.now() - x.at < SEEN_KEEP) seenRooms.add({ by: x.by, at: x.at, guests: new Map(x.guests) });
} catch (e) {}
let seenTimer = null;
function saveSeen() {
  if (seenTimer) return;
  seenTimer = setTimeout(() => {
    seenTimer = null;
    const list = [...seenRooms].filter(x => x.guests.size).map(x => ({ by: x.by, at: x.at, guests: [...x.guests] }));
    try { fs.mkdirSync(DATA_DIR, { recursive: true }); fs.writeFileSync(SEEN_FILE + '.tmp', JSON.stringify(list)); fs.renameSync(SEEN_FILE + '.tmp', SEEN_FILE); }
    catch (e) { console.error('rooms not saved:', e.message); }
  }, 1000);
}
function newSeen(c) {
  const x = { by: c.cookie ? hash(c.cookie) : '', at: Date.now(), guests: new Map() };
  seenRooms.add(x);
  if (seenRooms.size > MAX_SEEN) seenRooms.delete([...seenRooms].reduce((a, b) => b.at < a.at ? b : a));
  return x;
}
function sawGuest(x, id, d) {
  if (!x) return;
  let g = x.guests.get(id);
  if (!g) { if (x.guests.size >= 64) x.guests.delete(x.guests.keys().next().value); x.guests.set(id, g = { names: [], direct: false }); saveSeen(); }
  if (!d || typeof d !== 'object') return;
  if (typeof d.n === 'string') { const n = cleanName(d.n); if (n && !g.names.includes(n)) { g.names.push(n); if (g.names.length > 8) g.names.shift(); saveSeen(); } }
  // a guest that answers the host's offer may get a direct link; a name it sets after that no longer passes through here
  if (!g.direct && d.sig && d.sig.d && d.sig.d.type === 'answer') { g.direct = true; saveSeen(); }
}
function resultFits(r, by) {
  if (!by || !r || !Array.isArray(r.p) || r.p.length > 5 || !r.p[0] || r.p[0].bot) return false;   // the host has the first seat
  const others = r.p.slice(1).filter(q => q && !q.bot);
  for (const x of seenRooms) {
    if (x.by !== by || !others.length || others.length > x.guests.size) continue;
    const gs = [...x.guests.values()];
    const unknown = others.filter(q => { const n = cleanName(q.n); return n && !gs.some(g => g.names.includes(n)); }).length;
    if (unknown <= gs.filter(g => g.direct).length) return true;
  }
  return false;
}
setInterval(() => {
  const now = Date.now();
  for (const r of rooms.values()) if (r.seen) r.seen.at = now;
  for (const x of seenRooms) if (now - x.at > SEEN_KEEP) seenRooms.delete(x);
  if (seenRooms.size) saveSeen();
  for (const [k, b] of buckets) if (now > b.full) buckets.delete(k);
}, 60000);

// rate limits: each key may do `burst` things at once and then one every `every` ms
const buckets = new Map();
function allow(key, burst, every, spend = true) {
  const now = Date.now(), b = buckets.get(key), used = b ? Math.max(0, (b.full - now) / every) : 0;
  if (used + 1 > burst) return false;
  if (spend) buckets.set(key, { full: now + (used + 1) * every });
  return true;
}
// Railway's proxy names the client in X-Real-IP; anywhere else that header could be made up, so it is not used.
const ON_RAILWAY = !!process.env.RAILWAY_PROJECT_ID;
function ipOf(req) {
  const ip = String((ON_RAILWAY && req.headers['x-real-ip']) || req.socket.remoteAddress || '').trim().replace(/^::ffff:(?=\d+\.)/, '');
  if (!ip.includes(':')) return ip;
  const [a, b] = ip.split('::'), h = a ? a.split(':') : [];       // one IPv6 home is a /64
  if (b !== undefined) { const t = b ? b.split(':') : []; while (h.length + t.length < 8) h.push('0'); h.push(...t); }
  return h.slice(0, 4).map(v => v.replace(/^0+(?=.)/, '')).join(':');
}

// one player's totals, for their account page
function recordOf(name) {
  const k = name.toLowerCase(), o = { games: 0, wins: 0, kills: 0, deaths: 0 };
  for (const m of board.matches) for (const q of m.p) if (!q.bot && q.n.toLowerCase() === k) { o.games++; if (q.w) o.wins++; o.kills += q.k; o.deaths += q.d; }
  return o;
}
const accounts = require('./accounts')({ dir: DATA_DIR, record: recordOf, ipOf });

/* ---------- http: the page, and a marker that tells the page a relay is here ---------- */
const server = http.createServer((req, res) => {
  const url = req.url.split('?')[0];
  if (url === '/' || url === '/index.html') {
    const pg = page(), gz = takesGzip(req.headers['accept-encoding']);
    const head = { 'cache-control': 'no-cache', etag: pg.etag, vary: 'Accept-Encoding' };
    if (tagMatches(req.headers['if-none-match'], pg.etag)) { res.writeHead(304, head); return res.end(); }
    const body = gz ? pg.gz : pg.raw;
    if (gz) head['content-encoding'] = 'gzip';
    res.writeHead(200, { ...head, 'content-type': 'text/html; charset=utf-8', 'content-length': body.length });
    return res.end(body);
  }
  if (url.startsWith('/assets/') && (req.method === 'GET' || req.method === 'HEAD')) {
    const body = asset(url);
    if (!body) { res.writeHead(404, { 'cache-control': 'no-store' }); return res.end('not found'); }
    res.writeHead(200, { 'content-type': 'image/webp', 'content-length': body.length, 'cache-control': 'public, max-age=31536000, immutable', 'x-content-type-options': 'nosniff' });
    return res.end(req.method === 'HEAD' ? undefined : body);
  }
  if (url === '/relay.json') {
    const head = { 'content-type': 'application/json', 'cache-control': 'no-store' };
    if (!cookieOf(req)) head['set-cookie'] = newCookie().header;       // every page asks for this before it hosts
    res.writeHead(200, head);
    return res.end(JSON.stringify({ relay: true, rooms: rooms.size }));
  }
  if (url === '/create' && req.method === 'POST') {
    const reply = (status, obj) => { res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' }); res.end(JSON.stringify(obj)); };
    createRoom().then(code => reply(200, { code }), e => reply(503, { error: String(e.message || e) }));
    return;
  }
  if (accounts(req, res, url)) return;
  if (url === '/healthz') { res.writeHead(200); return res.end('ok'); }
  if (url === '/board' && req.method === 'GET') {
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' });
    return res.end(JSON.stringify(boardStats()));
  }
  if (url === '/board/export' && req.method === 'GET' && EXPORT_KEY) {
    // everything on the leaderboard, for whoever has the key: Authorization: Bearer <BOARD_EXPORT_KEY>
    const reply = (status, obj, more) => { res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...more }); res.end(JSON.stringify(obj)); };
    const tries = 'export ' + ipOf(req);
    if (!allow(tries, 10, 60000, false)) return reply(429, { error: 'too many wrong keys' }, { 'retry-after': '60' });
    const m = /^Bearer +(.+)$/i.exec(req.headers.authorization || '');
    if (!m || !crypto.timingSafeEqual(Buffer.from(hash(m[1])), Buffer.from(hash(EXPORT_KEY)))) {
      allow(tries, 10, 60000);
      return reply(401, { error: 'wrong or missing key' }, { 'www-authenticate': 'Bearer' });
    }
    return reply(200, { exportedAt: new Date().toISOString(), ...boardStats(Infinity), matches: board.matches },
      { 'content-disposition': `attachment; filename="tank-duel-board-${new Date().toISOString().slice(0, 10)}.json"` });
  }
  if (url === '/result' && req.method === 'POST') {
    // a tablet that hosted a Same Wi-Fi game reports how it ended. The limits leave room for a class behind one address.
    const reply = (status, obj) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(obj)); };
    if (!allow('result ' + ipOf(req), 40, 3000)) {
      res.writeHead(429, { 'content-type': 'application/json', 'retry-after': '3', connection: 'close' });
      return res.end(JSON.stringify({ ok: false }), () => req.destroy());
    }
    let body = '';
    req.on('data', d => { body += d; if (body.length > 8192) req.destroy(); });
    req.on('end', () => {
      let r = null; try { r = JSON.parse(body); } catch (e) {}
      const by = cookieOf(req) && hash(cookieOf(req));
      if (!resultFits(r, by)) { console.log('result refused: no room of this browser had these players'); return reply(403, { ok: false }); }
      if (!allow('host ' + by, 6, 15000)) return reply(429, { ok: false });
      const ok = addResult(r);
      reply(ok ? 200 : 400, { ok });
    });
    return;
  }
  if (process.env.TEST_HOOKS && url === '/test/endround' && req.method === 'POST') {
    // tests only: in every server-run room, knock out all tanks but the first one still alive
    for (const room of hosted) {
      const t = room.env.__tank, alive = t.tanksNow.filter(k => k.alive);
      if (t.state === 'play') alive.slice(1).forEach(k => t.kill(k));
    }
    res.writeHead(200); return res.end('ok');
  }
  res.writeHead(404); res.end('not found');
});

/* ---------- websocket ---------- */
server.on('upgrade', (req, socket) => {
  if (req.url.split('?')[0] !== '/ws' || (req.headers.upgrade || '').toLowerCase() !== 'websocket') { socket.destroy(); return; }
  const key = req.headers['sec-websocket-key'];
  if (!key) { socket.destroy(); return; }
  const accept = crypto.createHash('sha1').update(key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
  // a page that was open across an update may have no cookie yet: it gets one here
  const fresh = cookieOf(req) ? null : newCookie();
  socket.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n' +
    (fresh ? `Set-Cookie: ${fresh.header}\r\n` : '') + `Sec-WebSocket-Accept: ${accept}\r\n\r\n`);
  socket.setNoDelay(true);
  const c = wrap(socket);
  c.cookie = fresh ? fresh.v : cookieOf(req);
  onClient(c);
});

function wrap(socket) {
  const c = { socket, buf: Buffer.alloc(0), alive: true, onmsg: null, onclose: null, closed: false };
  c.send = obj => {
    if (TEST_LAG) {
      // tests only: delay with jitter and occasional stalls, but keep order like a real TCP connection
      let t = Date.now() + TEST_LAG * (0.7 + Math.random() * 0.6) + (Math.random() < TEST_SPIKE ? 150 : 0);
      t = Math.max(t, c.lastOut || 0); c.lastOut = t;
      setTimeout(() => sendNow(obj), t - Date.now());
      return;
    }
    sendNow(obj);
  };
  const sendNow = obj => {
    if (c.closed) return;
    const data = Buffer.from(JSON.stringify(obj));
    let head;
    if (data.length < 126) head = Buffer.from([0x81, data.length]);
    else if (data.length < 65536) { head = Buffer.alloc(4); head[0] = 0x81; head[1] = 126; head.writeUInt16BE(data.length, 2); }
    else { head = Buffer.alloc(10); head[0] = 0x81; head[1] = 127; head.writeBigUInt64BE(BigInt(data.length), 2); }
    socket.write(Buffer.concat([head, data]));
  };
  c.close = () => {
    if (c.closed) return;
    c.closed = true;
    try { socket.write(Buffer.from([0x88, 0])); } catch (e) {}
    socket.end();
    if (c.onclose) c.onclose();
  };
  const control = (op, payload) => { try { socket.write(Buffer.concat([Buffer.from([0x80 | op, payload.length]), payload])); } catch (e) {} };
  // network round trip as the server sees it: browsers answer a ping with a pong carrying the same bytes
  c.ping = () => control(0x9, Buffer.from(String(Math.round(performance.now()))));
  socket.on('data', chunk => {
    c.buf = Buffer.concat([c.buf, chunk]);
    while (c.buf.length >= 2) {
      const b0 = c.buf[0], b1 = c.buf[1], op = b0 & 0x0f, masked = b1 & 0x80;
      let len = b1 & 0x7f, off = 2;
      if (len === 126) { if (c.buf.length < 4) return; len = c.buf.readUInt16BE(2); off = 4; }
      else if (len === 127) { if (c.buf.length < 10) return; len = Number(c.buf.readBigUInt64BE(2)); off = 10; }
      if (len > MAX_FRAME || !masked) { c.close(); return; }          // clients must mask; frames stay small
      if (c.buf.length < off + 4 + len) return;
      const mask = c.buf.subarray(off, off + 4), body = Buffer.from(c.buf.subarray(off + 4, off + 4 + len));
      for (let i = 0; i < body.length; i++) body[i] ^= mask[i & 3];
      c.buf = c.buf.subarray(off + 4 + len);
      c.alive = true;
      if (op === 0x8) { c.close(); return; }
      if (op === 0x9) { control(0xA, body.subarray(0, 125)); continue; }
      if (op === 0xA) {
        const sent = Number(body.toString());
        if (sent > 0) { const r = performance.now() - sent; c.rtt = c.rtt ? c.rtt * 0.7 + r * 0.3 : r; c.rttMax = Math.max(c.rttMax || 0, r); }
        continue;
      }
      if (op !== 0x1) continue;                                        // only whole text frames are used
      let msg; try { msg = JSON.parse(body.toString('utf8')); } catch (e) { continue; }
      if (msg && typeof msg === 'object' && c.onmsg) try { c.onmsg(msg); } catch (e) { console.error('bad message:', e.message); c.close(); }
    }
  });
  const gone = () => { if (!c.closed) { c.closed = true; if (c.onclose) c.onclose(); } };
  socket.on('close', gone);
  socket.on('error', gone);
  return c;
}

// keepalive: a ping every 20 s keeps proxies from closing quiet connections, and finds dead ones
const clients = new Set();
setInterval(() => {
  for (const c of clients) {
    if (c.virtual) continue;                      // server-run hosts live in this process
    if (!c.alive) { c.close(); clients.delete(c); continue; }
    c.alive = false;
    try { c.socket.write(Buffer.from([0x89, 0])); } catch (e) {}
  }
}, 20000);

// every 2 s: measure each player's network round trip and tell them, so the game can show it next to
// its own figure; every 10 s: log each busy room (network times, unsent bytes, server tick gaps)
setInterval(() => {
  for (const c of clients) {
    if (c.virtual || c.closed) continue;
    c.ping();
    const best = x => Math.round(Math.min(x.rtt || 9999, ...(x.extra || []).map(l => l.rtt || Infinity)));
    const r = c.role === 'host' && rooms.get(c.room);
    if (c.rtt && c.role !== 'line') c.send({ t: 'net', rtt: best(c), g: r ? Object.fromEntries([...r.guests].map(([id, g]) => [id, best(g)])) : undefined });
  }
}, 2000);
setInterval(() => {
  for (const [code, r] of rooms) {
    if (!r.guests.size) continue;
    const room = [...hosted].find(h => h.code === code);
    const ps = [...r.guests.values()].map(g => `${g.id.slice(-4)} ${Math.round(g.rtt || 0)}/${Math.round(g.rttMax || 0)}ms q${g.socket ? g.socket.writableLength : 0}`
      + (g.extra && g.seq ? ` lines ${[g, ...g.extra].map(l => `${Math.round(l.rtt || 0)}/${Math.round(l.rttMax || 0)}ms held ${l.held || 0}`).join(', ')}` : '') + (g.stat ? ` [${g.stat}]` : ''));
    console.log(`room ${code}${room ? ` server-run tick gap max ${Math.round(room.maxGap || 0)}ms` : ` tablet-hosted ${r.host ? Math.round(r.host.rtt || 0) + 'ms' : 'away'}`} | ${ps.join(' | ')}`);
    for (const g of r.guests.values()) for (const l of [g, ...(g.extra || [])]) { l.rttMax = 0; l.held = 0; }
    if (room) room.maxGap = 0;
  }
}, 10000);

/* ---------- snapshots over several lines ----------
   A browser can only reach this server over TCP, where one lost packet holds back everything behind it for
   at least a round trip: over an ocean, a third of a second of frozen game. So a player's page opens a few
   connections ('lines') at once and gets every snapshot on each of them; whichever copy arrives first is used, and
   a line that is stuck does not matter while another one runs. Three things keep that cheap:
   - each line carries only what changed since the last snapshot sent on that line;
   - the page confirms each snapshot, and a line that stops confirming gets nothing more until it recovers,
     so old snapshots never pile up in front of new ones;
   - the page's inputs come on every line too, and only the first copy of each is used. */
// What turns `a` into `b`: undefined = the same; a plain value = the new value; [x] = the new array or object x;
// an object = changes by key or index. The page's applyDiff does the reverse.
const isObj = v => v !== null && typeof v === 'object';
function diff(a, b) {
  if (!isObj(b)) return a === b ? undefined : b;
  const arr = Array.isArray(b);
  if (!isObj(a) || Array.isArray(a) !== arr) return [b];
  const kb = Object.keys(b);
  if (arr ? a.length !== b.length : Object.keys(a).length !== kb.length || kb.some(k => !Object.hasOwn(a, k))) return [b];
  let out, n = 0;
  for (const k of kb) { const d = diff(a[k], b[k]); if (d !== undefined) { (out || (out = {}))[k] = d; n++; } }
  return arr && n > 2 && n > kb.length * 0.7 && !b.some(isObj) ? [b] : out;     // nearly all new: the whole list is shorter
}
function sendSnap(g, snap) {
  if (!g.multi) { g.send({ t: 'd', d: { s: snap } }); return; }                 // a page from before this existed
  const now = performance.now();
  for (const l of [g, ...g.extra]) {
    if (l.closed) continue;
    const wait = l.out.length ? now - l.out[0].at : 0;
    if (l.out.length >= 60 || wait > Math.max(250, (l.best || 300) * 1.4 + 80)) { l.held = (l.held || 0) + 1; continue; }
    l.seq++;
    l.out.push({ n: l.seq, at: now });
    const d = l.base ? diff(l.base, snap) : [snap];
    l.base = snap;
    l.send({ t: 's', n: l.seq, d: d === undefined ? {} : d });
  }
}
function gotAck(l, n) {
  if (!l.out || !Number.isInteger(n)) return;
  const now = performance.now();
  while (l.out.length && l.out[0].n <= n) {
    const r = now - l.out.shift().at;
    l.best = l.best ? Math.min(r, l.best + 0.05) : r;       // the line at its quickest, following slow changes
  }
}
// A tablet that hosts sends its snapshots the same way: on several lines, only what changed, each confirmed.
// What changed may only touch keys that are there, and a whole snapshot has to come now and then, so nothing grows.
function applyDiff(a, d) {
  if (!isObj(d)) return d;
  if (Array.isArray(d)) return d[0];
  if (!isObj(a)) return a;
  const out = Array.isArray(a) ? a.slice() : Object.assign({}, a);
  for (const k of Object.keys(d)) if (k !== '__proto__' && Object.hasOwn(a, k)) out[k] = applyDiff(a[k], d[k]);
  return out;
}
function fromHost(r, l, m) {
  if (Array.isArray(m.d)) l.sinceWhole = 0;
  else if (!l.inBase || ++l.sinceWhole > 400) { l.close(); return; }
  l.inBase = applyDiff(l.inBase, m.d);
  l.send({ t: 'a', n: m.n });
  const snap = l.inBase;
  if (!isObj(snap) || Array.isArray(snap) || r.got.includes(snap.ts)) return;     // another line was quicker
  r.got.push(snap.ts); if (r.got.length > 90) r.got.shift();
  for (const [id, g] of r.guests) if (!Array.isArray(m.to) || m.to.includes(id)) sendSnap(g, snap);
}
// a guest's message for the host; inputs go on every line the host has, and it uses the first copy
function toHost(r, msg) {
  const h = r.host;
  h.send(msg);
  if (h.multi && msg.d && Array.isArray(msg.d.i)) for (const l of h.extra) if (!l.closed && !(l.socket && l.socket.writableLength > 4096)) l.send(msg);
}
const canMulti = c => { c.multi = true; c.extra = []; c.tok = crypto.randomBytes(12).toString('hex'); openLine(c); tokens.set(c.tok, c); };
const openLine = c => { c.seq = 0; c.out = []; c.base = null; c.best = 0; };
// an input from a guest; copies that come later on another line, or older ones a stuck line lets go of, are dropped
function freshInput(g, d) {
  if (!g.multi || !d || !Array.isArray(d.i) || typeof d.p !== 'number') return true;
  if (d.p <= (g.lastP || 0)) return false;
  g.lastP = d.p;
  return true;
}

/* ---------- rooms: code -> { host, hostKey, hostAway, guests: Map(id -> client), seen } ---------- */
const rooms = new Map();
const tokens = new Map();              // token -> the player whose page may open more lines with it
let nextId = 1;
// A player who joins with the key their device keeps gets the same id every time, so after dropping out
// (browser in the background, network gone) they come back as themselves. A tablet host that drops out
// keeps its room for HOST_GRACE; the guests are told it is away and wait.
const HOST_GRACE = 180000;
const validKey = k => typeof k === 'string' && /^[a-z0-9]{6,16}$/.test(k);
setInterval(() => {
  const now = Date.now();
  for (const [code, r] of rooms) {
    if (r.host || !r.hostAway || now - r.hostAway < HOST_GRACE) continue;
    for (const g of r.guests.values()) { g.send({ t: 'hostleft' }); g.room = null; g.role = null; }
    rooms.delete(code);
  }
}, 5000);

function onClient(c) {
  clients.add(c);
  c.id = 'p' + (nextId++).toString(36) + crypto.randomBytes(3).toString('hex');
  c.room = null; c.role = null;
  c.send({ t: 'hello', id: c.id });
  c.onmsg = m => {
    if (m.t === 'host' && !c.room) {
      const code = /^[0-9]{4}$/.test(m.code) ? m.code : null, key = validKey(m.key) ? m.key : null;
      const r0 = code && rooms.get(code);
      if (r0 && key && r0.hostKey === key) {
        // the same host coming back: take the room over (from a line the server may not yet know is dead)
        const old = r0.host;
        if (old && old !== c) { old.room = null; old.role = null; try { old.close(); } catch (e) {} }
        r0.host = c; r0.hostAway = 0;
        if (r0.seen && c.cookie) r0.seen.by = hash(c.cookie);
        c.room = code; c.role = 'host'; r0.got = [];
        if (m.x === 1) canMulti(c);
        c.send({ t: 'hosting', code, tok: c.tok, lines: c.multi ? MAX_LINES : undefined });
        for (const g of r0.guests.values()) { c.send({ t: 'guest', id: g.id }); g.send({ t: 'hostback' }); }
        return;
      }
      if (!code || r0) { c.send({ t: 'taken' }); return; }
      rooms.set(code, { host: c, hostKey: key, hostAway: 0, guests: new Map(), got: [], seen: c.virtual ? null : newSeen(c) });
      c.room = code; c.role = 'host';
      if (m.x === 1 && !c.virtual) canMulti(c);
      c.send({ t: 'hosting', code, tok: c.tok, lines: c.multi ? MAX_LINES : undefined });
      if (c.onHosting) c.onHosting(code);
    } else if (m.t === 'join' && !c.room) {
      const r = rooms.get(String(m.code));
      if (!r) { c.send({ t: 'nogame' }); return; }
      if (validKey(m.key)) {
        c.id = 'k' + m.key;
        const old = r.guests.get(c.id);
        if (old && old !== c) { r.guests.delete(c.id); old.room = null; old.role = null; try { old.close(); } catch (e) {} }   // the same player again
      }
      if (r.guests.size >= MAX_GUESTS + 8) { c.send({ t: 'full' }); return; }   // a few spectators beyond the seats
      r.guests.set(c.id, c);
      sawGuest(r.seen, c.id);
      c.room = String(m.code); c.role = 'guest';
      if (m.x === 1) canMulti(c);
      c.send({ t: 'joined', id: c.id, tok: c.tok, lines: c.multi ? MAX_LINES : undefined });
      if (r.host) r.host.send({ t: 'guest', id: c.id });
      else c.send({ t: 'hostaway' });
    } else if (m.t === 'line' && !c.room && !c.role) {
      // one more line for a player who is already in a room; the token was given to that player's page only
      const g = tokens.get(String(m.tok));
      if (!g || g.closed || g.extra.length >= MAX_LINES - 1) { c.close(); return; }
      c.role = 'line'; c.main = g; openLine(c); g.extra.push(c);
    } else if (m.t === 'a' && (c.role === 'line' || c.role === 'guest' || c.role === 'host')) gotAck(c, m.n);
    else if (m.t === 'd' && c.role === 'line') {
      const g = c.main, r = g.room && rooms.get(g.room);
      if (r && r.host && r.guests.get(g.id) === g && m.d && Array.isArray(m.d.i) && freshInput(g, m.d)) toHost(r, { t: 'from', id: g.id, d: m.d });
    } else if (m.t === 'd' && c.role === 'guest') {
      const r = rooms.get(c.room);
      if (!freshInput(c, m.d)) return;
      if (r) sawGuest(r.seen, c.id, m.d);
      if (r && r.host) toHost(r, { t: 'from', id: c.id, d: m.d });
    } else if (m.t === 'hs' && (c.role === 'host' || c.role === 'line')) {
      const h = c.main || c, r = h.multi && rooms.get(h.room);
      if (r && r.host === h) fromHost(r, c, m);
    } else if (m.t === 'stat' && c.role === 'guest') {
      const n = v => Math.max(0, Math.min(99999, Math.round(+v) || 0));       // how the game feels to this player, for the log
      c.stat = `${m.d ? 'direct' : 'by server'} ${n(m.r)}ms gap ${n(m.g)}ms`;
    } else if (m.t === 'to' && c.role === 'host') {
      const r = rooms.get(c.room);
      if (!r) return;
      const snap = m.d && isObj(m.d.s) && !Array.isArray(m.d.s) ? m.d.s : null;
      const give = g => snap ? sendSnap(g, snap) : g.send({ t: 'd', d: m.d });
      if (m.id) { const g = r.guests.get(m.id); if (g) give(g); }
      else for (const g of r.guests.values()) give(g);
    } else if (m.t === 'end' && c.role === 'host') {
      const r = rooms.get(c.room);
      if (r && r.host === c) { for (const g of r.guests.values()) { g.send({ t: 'hostleft' }); g.room = null; g.role = null; } rooms.delete(c.room); }
      c.room = null; c.role = null;
    } else if (m.t === 'kick' && c.role === 'host') {
      const r = rooms.get(c.room), g = r && r.guests.get(m.id);
      if (g) { r.guests.delete(m.id); g.send({ t: 'hostleft' }); }
    }
  };
  c.onclose = () => {
    clients.delete(c);
    if (c.role === 'line') { c.main.extra = c.main.extra.filter(l => l !== c); return; }
    if (c.tok) { tokens.delete(c.tok); for (const l of [...c.extra]) l.close(); }
    const r = c.room && rooms.get(c.room);
    if (!r) return;
    if (c.role === 'host' && r.host === c) {
      if (r.hostKey && !c.virtual) {
        // a tablet host dropped out: keep the room a while; it may come back
        r.host = null; r.hostAway = Date.now();
        for (const g of r.guests.values()) g.send({ t: 'hostaway' });
        return;
      }
      for (const g of r.guests.values()) { g.send({ t: 'hostleft' }); g.room = null; g.role = null; }
      rooms.delete(c.room);
    } else if (c.role === 'guest' && r.guests.get(c.id) === c) {
      r.guests.delete(c.id);
      if (r.host) r.host.send({ t: 'left', id: c.id });
    }
  };
}

/* ---------- server-run rooms ---------- */
// The game's inline script, compiled once and run in a fresh sandbox per room.
const gameScript = (() => {
  const m = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8').match(/<script>([\s\S]*)<\/script>/);
  if (!m) throw new Error('game script not found in index.html');
  return new vm.Script(m[1], { filename: 'game-host.js' });
})();
const hosted = new Set();

// Just enough of a browser for the game to run without a screen: drawing calls go nowhere,
// and the game loop is driven by the room's timer instead of requestAnimationFrame.
function makeSandbox() {
  const noop = () => {};
  const ctx2d = new Proxy({}, { get: (t, k) => k === 'measureText' ? () => ({ width: 0 }) : noop, set: () => true });
  const canvas = () => ({ width: 0, height: 0, style: {}, getContext: () => ctx2d, addEventListener: noop,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 1000, height: 700 }), setPointerCapture: noop, releasePointerCapture: noop });
  const store = new Map();
  let rafCb = null;
  const env = {
    __headless: true, console, setTimeout, clearTimeout, setInterval, clearInterval, queueMicrotask, AbortController,
    performance: { now: () => performance.now() },
    innerWidth: 1000, innerHeight: 700, devicePixelRatio: 1,
    navigator: { maxTouchPoints: 0 },
    matchMedia: () => ({ matches: false, addEventListener: noop, addListener: noop }),
    getComputedStyle: () => ({ getPropertyValue: () => '' }),
    document: { getElementById: () => canvas(), createElement: t => t === 'canvas' ? canvas() : { remove: noop },
      head: { appendChild: noop }, documentElement: {}, addEventListener: noop },
    localStorage: { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) },
    addEventListener: noop, removeEventListener: noop,
    requestAnimationFrame: cb => { rafCb = cb; return 1; },
    location: { protocol: 'http:', host: 'server' },
    fetch: async () => ({ ok: true, json: async () => ({ relay: true }) })
  };
  env.window = env;
  env.__report = r => { try { addResult(JSON.parse(JSON.stringify(r))); } catch (e) {} };
  env.__tick = () => { const cb = rafCb; rafCb = null; if (cb) cb(performance.now()); };
  return env;
}

function createRoom() {
  return new Promise((resolve, reject) => {
    if (hosted.size >= MAX_ROOMS) { reject(new Error('The server is full. Try again in a few minutes.')); return; }
    const env = makeSandbox();
    const room = { env, client: null, code: null, timer: null, emptySince: Date.now(), everJoined: false, done: false };
    const fail = setTimeout(() => { destroy(room); reject(new Error('room did not start')); }, 5000);
    // The game opens a WebSocket to its relay; here that socket is a pipe into this process.
    env.WebSocket = class {
      constructor() {
        this.readyState = 1;
        const ws = this;
        const c = this._c = {
          virtual: true, closed: false, alive: true,
          send: obj => { const data = JSON.stringify(obj); setImmediate(() => { if (!c.closed && ws.onmessage) ws.onmessage({ data }); }); },
          close: () => { if (c.closed) return; c.closed = true; if (c.onclose) c.onclose(); setImmediate(() => { if (ws.onclose) ws.onclose(); }); },
          onHosting: code => { room.code = code; clearTimeout(fail); resolve(code); }
        };
        room.client = c;
        onClient(c);
      }
      send(str) {
        const c = this._c;
        if (c.closed) return;
        let m; try { m = JSON.parse(str); } catch (e) { return; }
        setImmediate(() => { if (!c.closed && c.onmsg) c.onmsg(m); });
      }
      close() { this._c.close(); }
    };
    vm.createContext(env);
    try { gameScript.runInContext(env); env.__tank.net.hostGame(); }
    catch (e) { clearTimeout(fail); destroy(room); reject(e); return; }
    hosted.add(room);
    room.timer = setInterval(() => {
      const now = performance.now();
      if (room.lastTick) room.maxGap = Math.max(room.maxGap || 0, now - room.lastTick);
      room.lastTick = now;
      try { env.__tick(); } catch (e) { console.error('room', room.code, e); destroy(room); return; }
      if (room.code) watch(room);
    }, TICK_MS);
  });
}

// Close a room once nobody has been in it for a while (5 minutes once someone had joined, so players who
// all dropped out can come back), or if its game gave up.
function watch(room) {
  if (room.env.__tank.net.mode !== 'host') { destroy(room); return; }
  const r = rooms.get(room.code), n = r ? r.guests.size : 0;
  if (n > 0) { room.everJoined = true; room.emptySince = 0; return; }
  if (!room.emptySince) room.emptySince = Date.now();
  if (Date.now() - room.emptySince > (room.everJoined ? 300000 : 120000)) destroy(room);
}
function destroy(room) {
  if (room.done) return;
  room.done = true;
  clearInterval(room.timer);
  hosted.delete(room);
  if (room.client) room.client.close();      // tells anyone left that the game has ended
}

server.listen(PORT, () => console.log(`tank duel server on :${PORT}`));
