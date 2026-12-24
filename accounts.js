// Ethan’s Tank Duel - player accounts.
// Sign up with a player name and a password (an email address is optional), then sign in on any device with
// the name or the email. The account keeps the player's name and hero; playing without one still works.
// Everything is in accounts.json next to the leaderboard. Passwords and recovery codes are kept only as scrypt
// hashes, sign-in cookies only as SHA-256 hashes, so the file does not hold anything one could sign in with.
// No email is ever sent: a forgotten password is reset with the recovery code shown at sign-up.
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const COOKIE = 'td_session';
const SESSION_DAYS = 180, MAX_SESSIONS = 10, MAX_ACCOUNTS = 20000, MAX_BODY = 4096;
const SCRYPT = { N: 16384, r: 8, p: 1 }, MAX_HASHING = 12;
const CODE_CHARS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';        // no 0/O, 1/I/L

class Refused extends Error { constructor(status, message, field) { super(message); this.status = status; this.field = field; } }
const refuse = (status, message, field) => { throw new Refused(status, message, field); };
const sha = s => crypto.createHash('sha256').update(s).digest('hex');
const nameKey = n => n.normalize('NFKC').toLowerCase();

module.exports = function accounts({ dir, record, ipOf }) {
  const FILE = path.join(dir, 'accounts.json');
  const byId = new Map(), byName = new Map(), byEmail = new Map(), bySession = new Map();

  /* ---------- the file ---------- */
  const index = a => { byId.set(a.id, a); byName.set(nameKey(a.name), a); if (a.email) byEmail.set(a.email, a); for (const s of a.sessions) bySession.set(s.h, a); };
  const unindex = a => { byId.delete(a.id); byName.delete(nameKey(a.name)); if (a.email) byEmail.delete(a.email); for (const s of a.sessions) bySession.delete(s.h); };
  let broken = false;
  if (fs.existsSync(FILE)) {
    try { for (const a of JSON.parse(fs.readFileSync(FILE, 'utf8')).accounts) index(a); }
    // never write over a file that could not be read: accounts stay off until someone has looked at it
    catch (e) { broken = true; console.error('accounts.json could not be read, accounts are off:', e.message); }
  }
  console.log(`accounts: ${byId.size} in ${FILE}`);
  function save() {
    try {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(FILE + '.tmp', JSON.stringify({ accounts: [...byId.values()] }), { mode: 0o600 });
      fs.renameSync(FILE + '.tmp', FILE);
    } catch (e) { console.error('accounts not saved:', e.message); refuse(503, 'The server could not save that. Try again in a moment.'); }
  }

  /* ---------- secrets ---------- */
  let hashing = 0;
  const scrypt = (secret, salt) => new Promise((resolve, reject) => {
    // runs on Node's worker threads, so games on this server keep their pace; a flood is turned away
    if (hashing >= MAX_HASHING) { reject(new Refused(503, 'The server is busy. Try again in a moment.')); return; }
    hashing++;
    crypto.scrypt(secret, salt, 32, SCRYPT, (e, key) => { hashing--; e ? reject(e) : resolve(key); });
  });
  async function hash(secret) { const salt = crypto.randomBytes(16); return salt.toString('hex') + ':' + (await scrypt(secret, salt)).toString('hex'); }
  const NOBODY = '00'.repeat(16) + ':' + '00'.repeat(32);    // checked when there is no such account, so both take as long
  async function matches(secret, stored) {
    const [salt, key] = (stored || NOBODY).split(':');
    return crypto.timingSafeEqual(await scrypt(secret, Buffer.from(salt, 'hex')), Buffer.from(key, 'hex')) && !!stored;
  }
  const newCode = () => Array.from({ length: 16 }, (_, i) => (i && i % 4 === 0 ? '-' : '') + CODE_CHARS[crypto.randomInt(CODE_CHARS.length)]).join('');
  const cleanCode = c => String(c).toUpperCase().replace(/[^A-Z0-9]/g, '');

  /* ---------- limits on guessing ---------- */
  // Friends often share one Wi-Fi address, so the limit per address is loose and the one per account and address tight.
  const tries = new Map();
  const spent = (key, max) => { const t = tries.get(key); return !!t && t.until > Date.now() && t.n >= max; };
  const note = (key, minutes) => { const t = tries.get(key); if (t && t.until > Date.now()) t.n++; else tries.set(key, { n: 1, until: Date.now() + minutes * 60e3 }); };
  setInterval(() => { for (const [k, t] of tries) if (t.until < Date.now()) tries.delete(k); }, 60e3).unref();
  // checks a password or code, counting wrong ones
  async function check(ip, who, secret, stored, message, field) {
    const mine = `${ip}|${who}`;
    if (spent(mine, 8) || spent(ip, 60)) refuse(429, 'Too many wrong tries. Wait 15 minutes and try again.');
    note(mine, 15); note(ip, 15);                             // counted first, so many at once do not slip through
    if (!await matches(secret, stored)) refuse(401, message, field);
    tries.delete(mine); const t = tries.get(ip); if (t) t.n--;
  }

  /* ---------- what people type ---------- */
  const str = v => typeof v === 'string' ? v : '';
  function readName(v) {
    const n = str(v).normalize('NFC').replace(/\s+/g, ' ').trim();
    if (n.length < 2 || n.length > 12) refuse(400, 'Use 2 to 12 characters for your name.', 'name');
    if (/[<>@\p{C}]/u.test(n)) refuse(400, 'A name cannot have < > or @ in it.', 'name');
    if (/^(cpu( ?\d+)?|you|host|player ?\d*)$/i.test(n)) refuse(400, 'The game uses that name itself. Pick another.', 'name');
    return n;
  }
  function readEmail(v) {
    const e = str(v).trim().toLowerCase();
    if (!e) return '';
    if (e.length > 254 || !/^[^\s@<>]+@[^\s@<>.]+(\.[^\s@<>.]+)+$/.test(e)) refuse(400, 'That email address does not look right.', 'email');
    return e;
  }
  function readPassword(v, name) {
    const p = str(v);
    if (p.length < 8) refuse(400, 'Use at least 8 characters for the password.', 'password');
    if (p.length > 200) refuse(400, 'That password is too long.', 'password');
    if (/^(.)\1*$/.test(p) || /^(12345678|123456789|1234567890|password|qwertyui|qwertyuiop|11223344|88888888)$/i.test(p) || (name && nameKey(p) === nameKey(name)))
      refuse(400, 'That password is too easy to guess.', 'password');
    return p;
  }
  const readSkin = v => /^[a-z]{1,12}$/.test(str(v)) ? v : '';
  const find = id => { const s = str(id).trim(); return s.includes('@') ? byEmail.get(s.toLowerCase()) : byName.get(nameKey(s.normalize('NFC').replace(/\s+/g, ' '))); };

  /* ---------- signing in ---------- */
  const tokenOf = req => { const m = /(?:^|;\s*)td_session=([a-f0-9]{64})(?:;|$)/.exec(req.headers.cookie || ''); return m ? m[1] : ''; };
  function whoIs(req) {
    const t = tokenOf(req), h = t && sha(t), a = h && bySession.get(h);
    if (!a) return null;
    const s = a.sessions.find(x => x.h === h);
    return s && Date.now() - s.t < SESSION_DAYS * 864e5 ? { a, s, t } : null;
  }
  const cookie = (req, value, days) => `${COOKIE}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${days * 86400}` +
    (String(req.headers['x-forwarded-proto'] || '').startsWith('https') ? '; Secure' : '');
  function openSession(req, res, a) {
    const t = crypto.randomBytes(32).toString('hex'), s = { h: sha(t), t: Date.now() };
    a.sessions.push(s); bySession.set(s.h, a);
    a.sessions.sort((x, y) => y.t - x.t);
    for (const old of a.sessions.splice(MAX_SESSIONS)) bySession.delete(old.h);
    save();
    res.setHeader('set-cookie', cookie(req, t, SESSION_DAYS));
  }
  const closeSessions = (a, keep) => { for (const s of a.sessions) if (s !== keep) bySession.delete(s.h); a.sessions = keep ? [keep] : []; };
  const view = a => ({ name: a.name, email: a.email || '', skin: a.skin || '', since: a.made, record: record(a.name) });

  /* ---------- requests: POST /api/<name>, a JSON object in and out ---------- */
  const open = {
    async register(b, req, res, ip) {
      const name = readName(b.name), email = readEmail(b.email), password = readPassword(b.password, name);
      const free = () => {
        if (byName.has(nameKey(name))) refuse(409, 'That name is taken. Pick another, or sign in if it is yours.', 'name');
        if (email && byEmail.has(email)) refuse(409, 'There is already an account with that email. Sign in instead.', 'email');
      };
      free();
      if (spent('new|' + ip, 20)) refuse(429, 'Too many new accounts from here. Try again in an hour.');
      if (byId.size >= MAX_ACCOUNTS) refuse(503, 'No more accounts can be made right now.');
      const code = newCode(), pw = await hash(password), rc = await hash(cleanCode(code));
      free();                                                  // someone may have taken it meanwhile
      const a = { id: crypto.randomBytes(8).toString('hex'), name, email, pw, rc, skin: readSkin(b.skin), made: Date.now(), sessions: [] };
      index(a);
      try { openSession(req, res, a); } catch (e) { unindex(a); throw e; }
      note('new|' + ip, 60);
      return { user: view(a), recovery: code };
    },
    async login(b, req, res, ip) {
      const a = find(b.id), pw = str(b.password).slice(0, 200);
      await check(ip, a ? a.id : 'none|' + nameKey(str(b.id)).slice(0, 80), pw, a && a.pw, 'Wrong name, email or password.', 'password');
      if (byId.get(a.id) !== a) refuse(401, 'Wrong name, email or password.', 'password');
      openSession(req, res, a);
      return { user: view(a) };
    },
    async reset(b, req, res, ip) {
      const a = find(b.id), password = readPassword(b.password, a && a.name);
      await check(ip, 'rc|' + (a ? a.id : nameKey(str(b.id)).slice(0, 80)), cleanCode(str(b.code)).slice(0, 64), a && a.rc, 'That name or email and recovery code do not match.', 'code');
      const used = a.rc, code = newCode(), pw = await hash(password), rc = await hash(cleanCode(code));
      if (byId.get(a.id) !== a || a.rc !== used) refuse(409, 'That recovery code has just been used.', 'code');
      Object.assign(a, { pw, rc });
      closeSessions(a);
      openSession(req, res, a);
      return { user: view(a), recovery: code };
    },
    async logout(b, req, res) {
      const me = whoIs(req);
      if (me) { bySession.delete(me.s.h); me.a.sessions = me.a.sessions.filter(s => s !== me.s); save(); }
      res.setHeader('set-cookie', cookie(req, '', 0));
      return { user: null };
    }
  };
  const signedIn = {
    async profile(b, me) {
      const skin = readSkin(b.skin);
      if (skin && skin !== me.a.skin) { me.a.skin = skin; save(); }
      return { ok: true };
    },
    async password(b, me, req, res, ip) {
      const password = readPassword(b.password, me.a.name);
      await check(ip, me.a.id, str(b.old).slice(0, 200), me.a.pw, 'The current password is wrong.', 'old');
      me.a.pw = await hash(password);
      closeSessions(me.a, me.s);                               // every other device has to sign in again
      save();
      return { user: view(me.a) };
    },
    async recovery(b, me, req, res, ip) {
      await check(ip, me.a.id, str(b.password).slice(0, 200), me.a.pw, 'The password is wrong.', 'password');
      const code = newCode();
      me.a.rc = await hash(cleanCode(code));
      save();
      return { user: view(me.a), recovery: code };
    },
    async delete(b, me, req, res, ip) {
      await check(ip, me.a.id, str(b.password).slice(0, 200), me.a.pw, 'The password is wrong.', 'password');
      unindex(me.a);
      try { save(); } catch (e) { index(me.a); throw e; }
      res.setHeader('set-cookie', cookie(req, '', 0));
      return { user: null };
    }
  };

  function body(req) {
    return new Promise((resolve, reject) => {
      const parts = []; let size = 0;
      req.on('data', d => { size += d.length; if (size <= MAX_BODY) parts.push(d); });
      req.on('error', reject);
      req.on('end', () => {
        if (size > MAX_BODY) { reject(new Refused(413, 'That is too much text.')); return; }
        let b; try { b = JSON.parse(Buffer.concat(parts).toString('utf8')); } catch (e) {}
        b && typeof b === 'object' && !Array.isArray(b) ? resolve(b) : reject(new Refused(400, 'Bad request.'));
      });
    });
  }
  // a page on another site must not be able to act for someone signed in here
  function sameSite(req) {
    if (!/^application\/json\b/i.test(req.headers['content-type'] || '')) return false;
    const o = req.headers.origin;
    if (!o) return true;
    try { return [req.headers.host, req.headers['x-forwarded-host']].includes(new URL(o).host); } catch (e) { return false; }
  }
  // answers /api/... requests; false for any other address
  return function handle(req, res, url) {
    if (!url.startsWith('/api/')) return false;
    const what = url.slice(5);
    const reply = (status, obj) => { res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' }); res.end(JSON.stringify(obj)); };
    (async () => {
      if (broken) refuse(503, 'Accounts are not available right now.');
      if (what === 'me' && req.method === 'GET') {
        const me = whoIs(req);
        if (me && Date.now() - me.s.t > 864e5) {               // used again: the 180 days start over
          me.s.t = Date.now(); save();
          res.setHeader('set-cookie', cookie(req, me.t, SESSION_DAYS));
        }
        return { user: me ? view(me.a) : null };
      }
      const isOpen = Object.hasOwn(open, what), isMine = Object.hasOwn(signedIn, what);
      if (!isOpen && !isMine) refuse(404, 'Not found.');
      if (req.method !== 'POST') refuse(405, 'Not allowed.');
      if (!sameSite(req)) refuse(403, 'Not allowed.');
      const b = await body(req);
      if (isOpen) return open[what](b, req, res, ipOf(req));
      const me = whoIs(req);
      if (!me) refuse(401, 'You are signed out. Sign in again.', 'session');
      return signedIn[what](b, me, req, res, ipOf(req));
    })().then(o => reply(200, o), e => {
      if (e instanceof Refused) { reply(e.status, { error: e.message, field: e.field }); return; }
      console.error('account request failed:', what, e);
      reply(500, { error: 'Something went wrong on the server. Try again.' });
    });
    return true;
  };
};
