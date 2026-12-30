// Logins of the Signal Reader Bot. An Edge Function in the bot's own Supabase project; nothing to do with Dragora's shop.
//
//   POST { action: 'login', username, password, device, version }   -> token
//   POST { action: 'check', token, device, version, mt5, trading, open, history }   -> still allowed? (every 2 minutes; mt5 = account number
//        while trading; history = { login, mode, days } of the bot's own trades, only when it changed)
//   POST { action: 'logout' | 'password', token, device, ... }
//   POST { action: 'list' | 'days' | 'add' | 'active' | 'reset' | 'remove', token, device, ... }   (the admin, inside the app)
//
// The admin row is made once in the database without a password (`claim_until`): the first login with that username, typed twice,
// sets it. After that time, or once it is set, nobody can do it again.
// One login = one computer: logging in somewhere else ends the session on the first one. The app itself is open code, so this
// keeps honest people honest; it is not a lock against someone who changes the program.
// "Verify JWT" must be OFF for this function: it checks its own tokens.

const FIELDS = 'id,username,name,role,active,session_ver,device,last_seen,app_version,mt5_key,mt5_seen,trading,open_trades,created_at';
const NAME = /^[A-Za-z0-9._-]{3,40}$/;
const LOCK_AFTER = 5;
const LOCK_MINUTES = 15;
const TOKEN_DAYS = 365; // ends earlier with a pause, a new password or a login on another computer
const MT5_MINUTES = 5; // an account counts as in use this long after its last check
const MAX_USERS = 100;
const ONLINE = 290; // seconds since the last check

// ---- the database, with the project's own secret key (given to every function by Supabase) ----
const DB = `${Deno.env.get('SUPABASE_URL')}/rest/v1/`;
const KEY = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') || Object.values(JSON.parse(Deno.env.get('SUPABASE_SECRET_KEYS') || '{}'))[0] || '';
async function serviceDb(path, init = {}) {
  const res = await fetch(DB + path, { ...init, headers: { apikey: KEY, ...(KEY.startsWith('eyJ') && { Authorization: `Bearer ${KEY}` }), 'Content-Type': 'application/json', ...init.headers } });
  const t = await res.text();
  return { ok: res.ok, status: res.status, body: t ? JSON.parse(t) : null };
}
const need = (r) => { if (!r.ok) throw new Error(`database ${r.status} ${r.body?.code || ''}`); return r.body; };

// ---- small tools ----
const enc = new TextEncoder();
const b64 = (u) => btoa(String.fromCharCode(...new Uint8Array(u)));
const url64 = (u) => b64(u).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const bytes = (t) => Uint8Array.from(atob(t.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
const same = (a, b) => { if (a.length !== b.length) return false; let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0; };
const text = (v, max) => String(v ?? '').trim().slice(0, max);
const uuid = (v) => /^[0-9a-f-]{36}$/.test(String(v || ''));
let own = ''; // this project's own secret, made in the database when the tables were made
async function hmac(use, data) {
  own ||= need(await serviceDb('bot_secret?select=value&limit=1'))[0].value;
  const k = await crypto.subtle.importKey('raw', enc.encode(`${use}:${own}`), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return url64(await crypto.subtle.sign('HMAC', k, enc.encode(data)));
}
const hidden = (v) => hmac('hash', String(v));

// ---- passwords: PBKDF2, 600,000 rounds, never saved as typed ----
const ROUNDS = 600000;
async function derive(pw, salt) {
  const k = await crypto.subtle.importKey('raw', enc.encode(pw), 'PBKDF2', false, ['deriveBits']);
  return b64(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: ROUNDS }, k, 256));
}
async function hashPassword(pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  return `p1$${b64(salt)}$${await derive(pw, salt)}`;
}
const NOBODY = `p1$${b64(new Uint8Array(16))}$${b64(new Uint8Array(32))}`; // same work when the username does not exist
async function checkPassword(pw, stored) {
  const [v, salt, key] = String(stored || '').split('$');
  return v === 'p1' && Boolean(key) && same(await derive(pw, bytes(salt)), key);
}
const COMMON = new Set(['password1', 'password123', 'qwerty123', 'qwertyuiop', 'abc12345', 'iloveyou', 'dragora123', 'srilanka123', 'welcome1', 'admin123', 'letmein1', 'asdfghjk']);
function passwordProblem(pw, who = []) {
  if (pw.length < 8) return 'Use at least 8 characters for the password.';
  if (pw.length > 200) return 'That password is too long.';
  const low = pw.toLowerCase();
  if (COMMON.has(low) || /^(.)\1+$/.test(pw) || /^\d+$/.test(pw)) return 'That password is too easy to guess. Mix letters and numbers.';
  if (who.some((w) => w && w.length >= 3 && low.includes(String(w).toLowerCase()))) return 'Do not use the username in the password.';
  return null;
}

// the address Supabase's own front door saw; the other header can be made up by the sender
const address = (req) => (req.headers.get('cf-connecting-ip') || (req.headers.get('x-forwarded-for') || 'unknown').split(',')[0]).trim();

// ---- too many tries from one connection (its address is only kept scrambled) ----
async function tooMany(req, what, [max, mins]) {
  const key = await hidden(`${what}|${address(req)}`);
  const row = need(await serviceDb(`bot_tries?key=eq.${key}&select=hits,window_start&limit=1`))[0];
  const fresh = !row || Date.now() - new Date(row.window_start).getTime() > mins * 60000;
  if (!fresh && row.hits >= max) return true;
  need(await serviceDb('bot_tries?on_conflict=key', { method: 'POST', headers: { Prefer: 'resolution=merge-duplicates,return=minimal' }, body: JSON.stringify(fresh ? { key, hits: 1, window_start: new Date().toISOString() } : { key, hits: row.hits + 1, window_start: row.window_start }) }));
  return false;
}

const answer = (code, body) => new Response(JSON.stringify(body), { status: code, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
const res = { status: (code) => ({ json: (body) => answer(code, body) }) };
const bad = (_, code, error, why) => answer(code, why ? { error, why } : { error });
async function makeToken(u, device) {
  const d = url64(enc.encode(JSON.stringify({ id: u.id, v: u.session_ver, d: device, exp: Date.now() + TOKEN_DAYS * 86400000 })));
  return `${d}.${await hmac('session', d)}`;
}
const mine = (u) => ({ username: u.username, name: u.name || u.username, role: u.role });
const patch = (id, row) => serviceDb(`bot_users?id=eq.${id}`, { method: 'PATCH', headers: { Prefer: 'return=minimal' }, body: JSON.stringify(row) });
const mt5Today = () => new Date(Date.now() + 2 * 3600000).toISOString().slice(0, 10); // the trading day changes at MT5's midnight

/** The app's days [["2026-12-31", total, won, lost, made, lost $], ...] as rows, or [] when anything looks wrong. */
async function dayRows(userId, h) {
  if (!h || !/^\d{3,20}$/.test(String(h.login || '')) || !['DEMO', 'REAL'].includes(h.mode) || !Array.isArray(h.days)) return [];
  const money = (v) => { const n = Math.round(Number(v) * 100) / 100; return Number.isFinite(n) && Math.abs(n) < 1e9 ? n : null; };
  const count = (v) => (Number.isInteger(v) && v >= 0 && v < 100000 ? v : null);
  const account = await hidden(`mt5:${h.login}`), latest = new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10), seen = new Set(), rows = [];
  for (const d of h.days.slice(-450)) {
    if (!Array.isArray(d) || !/^20\d\d-\d\d-\d\d$/.test(d[0]) || Number.isNaN(Date.parse(d[0])) || d[0] > latest || seen.has(d[0])) continue;
    const r = { user_id: userId, account, day: d[0], mode: h.mode, net: money(d[1]), won: count(d[2]), lost: count(d[3]), made: money(d[4] ?? 0), gave: money(d[5] ?? 0) };
    if (Object.values(r).includes(null)) continue;
    seen.add(d[0]); rows.push(r);
  }
  return rows;
}

async function byName(username) {
  if (!NAME.test(username)) return null;
  // "_" means "any letter" in ilike, so the exact name is compared here
  const rows = need(await serviceDb(`bot_users?username=ilike.${encodeURIComponent(username.replace(/_/g, '\\_'))}&select=${FIELDS},password_hash,fails,locked_until,claim_until&limit=5`));
  return (rows || []).find((u) => u.username.toLowerCase() === username.toLowerCase()) || null;
}

/** The person behind a token, or { why }: login (again), paused, other (another computer) */
async function who(b) {
  const [d, mac] = String(b.token || '').split('.');
  if (!d || !mac) return { why: 'login' };
  if (!same(await hmac('session', d), mac)) return { why: 'login' };
  let p;
  try { p = JSON.parse(new TextDecoder().decode(bytes(d))); } catch { return { why: 'login' }; }
  if (!uuid(p?.id) || !(p.exp > Date.now())) return { why: 'login' };
  const u = need(await serviceDb(`bot_users?id=eq.${p.id}&select=${FIELDS}&limit=1`))?.[0];
  if (!u) return { why: 'login' };
  if (!u.active) return { why: 'paused' };
  if (u.session_ver !== p.v) return { why: 'login' };
  if (p.d !== (await hidden(b.device)) || u.device !== p.d) return { why: 'other' };
  return { user: u };
}

async function login(req, res, b) {
  if (await tooMany(req, 'botlogin', [20, 15])) return bad(res, 429, 'Too many tries. Wait a few minutes and try again.');
  const username = text(b.username, 40), password = String(b.password || '').slice(0, 200), device = text(b.device, 80);
  if (!username || !password) return bad(res, 400, 'Type your username and your password.');
  if (device.length < 16) return bad(res, 400, 'Please update the app first.');
  const u = await byName(username);
  if (u && new Date(u.locked_until || 0) > new Date()) return bad(res, 429, 'Too many wrong passwords. Wait 15 minutes and try again.');
  if (u && u.role === 'admin' && u.active && !u.password_hash && new Date(u.claim_until || 0) > new Date()) {
    const wrong = passwordProblem(password, [u.username]);
    if (wrong) return bad(res, 400, wrong);
    if (String(b.again || '') !== password) return bad(res, 409, b.again ? 'The two passwords are not the same. Type them again.' : 'This is your first login. Type the same password once more to save it.', 'first');
    // only while it is still empty, so two people can never both do it
    const done = need(await serviceDb(`bot_users?id=eq.${u.id}&password_hash=is.null`, { method: 'PATCH', headers: { Prefer: 'return=representation' }, body: JSON.stringify({ password_hash: await hashPassword(password), claim_until: null }) }));
    if (!done?.length) return bad(res, 409, 'Please try again.');
    u.password_hash = await hashPassword(password);
  }
  if (!(await checkPassword(password, u?.password_hash || NOBODY)) || !u) {
    if (u) {
      const fails = u.fails + 1;
      await patch(u.id, fails >= LOCK_AFTER ? { fails: 0, locked_until: new Date(Date.now() + LOCK_MINUTES * 60000).toISOString() } : { fails });
    }
    return bad(res, 401, 'The username or password is not right.');
  }
  if (!u.active) return bad(res, 403, 'This login is paused. Ask the person who gave it to you.', 'paused');
  const dev = await hidden(device);
  need(await patch(u.id, { fails: 0, locked_until: null, device: dev, last_seen: new Date().toISOString(), app_version: text(b.version, 12), ...(u.device !== dev && { mt5_key: null, mt5_seen: null }) }));
  return res.status(200).json({ token: await makeToken(u, dev), user: mine(u) });
}

async function check(res, b, u) {
  const now = new Date(), row = { last_seen: now.toISOString(), app_version: text(b.version, 12), mt5_key: null, mt5_seen: null, trading: ['DEMO', 'REAL'].includes(b.trading) ? b.trading : '', open_trades: Math.min(999, Math.max(0, Math.trunc(Number(b.open)) || 0)) };
  let conflict = false;
  if (/^\d{3,20}$/.test(String(b.mt5 || ''))) {
    const k = await hidden(`mt5:${b.mt5}`), since = new Date(now - MT5_MINUTES * 60000).toISOString();
    const others = need(await serviceDb(`bot_users?mt5_key=eq.${k}&id=neq.${u.id}&active=is.true&mt5_seen=gt.${encodeURIComponent(since)}&select=id&limit=1`));
    conflict = others.length > 0;
    if (!conflict) Object.assign(row, { mt5_key: k, mt5_seen: now.toISOString() });
  }
  if (conflict) row.trading = '';
  need(await patch(u.id, row));
  const days = await dayRows(u.id, b.history);
  if (days.length) need(await serviceDb('bot_days?on_conflict=user_id,account,day', { method: 'POST', headers: { Prefer: 'resolution=merge-duplicates,return=minimal' }, body: JSON.stringify(days) }));
  return res.status(200).json({ user: mine(u), conflict });
}

async function setPassword(id, password, username, ver, extra = {}) {
  const wrong = passwordProblem(password, [username]);
  if (wrong) return wrong;
  need(await patch(id, { password_hash: await hashPassword(password), session_ver: ver + 1, fails: 0, locked_until: null, ...extra }));
  return null;
}

async function admin(res, b, me) {
  if (b.action === 'list') {
    const rows = need(await serviceDb(`bot_users?select=${FIELDS}&order=created_at.asc&limit=${MAX_USERS + 10}`));
    const today = need(await serviceDb(`bot_days?day=eq.${mt5Today()}&select=user_id,mode,net,won,lost&limit=1000`));
    const ago = (u) => (u.last_seen ? Math.max(0, Math.round((Date.now() - new Date(u.last_seen)) / 1000)) : null);
    return res.status(200).json({ users: rows.map((u) => ({ id: u.id, username: u.username, name: u.name, role: u.role, active: u.active, version: u.app_version, seen: ago(u), online: u.active && ago(u) !== null && ago(u) < ONLINE, trading: u.trading, open: u.open_trades, today: today.filter((d) => d.user_id === u.id).map(({ mode, net, won, lost }) => ({ mode, net: Number(net), won, lost })) })) });
  }
  if (b.action === 'add') {
    const username = text(b.username, 40), name = text(b.name, 60), password = String(b.password || '');
    if (!NAME.test(username)) return bad(res, 400, 'The username needs 3 to 40 letters or numbers, without spaces.');
    const wrong = passwordProblem(password, [username]);
    if (wrong) return bad(res, 400, wrong);
    if (await byName(username)) return bad(res, 409, 'That username is taken. Choose another.');
    if (need(await serviceDb('bot_users?select=id&limit=200')).length >= MAX_USERS) return bad(res, 400, `You can have ${MAX_USERS} logins at most.`);
    const r = await serviceDb('bot_users', { method: 'POST', headers: { Prefer: 'return=minimal' }, body: JSON.stringify({ username, name, password_hash: await hashPassword(password), role: 'user' }) });
    if (r.status === 409) return bad(res, 409, 'That username is taken. Choose another.');
    need(r);
    return res.status(200).json({ ok: true });
  }
  if (!uuid(b.id)) return bad(res, 400, 'Pick a person first.');
  const u = need(await serviceDb(`bot_users?id=eq.${b.id}&select=${FIELDS}&limit=1`))?.[0];
  if (!u) return bad(res, 404, 'That login is gone already.');
  if (b.action === 'days') {
    const rows = need(await serviceDb(`bot_days?user_id=eq.${u.id}&select=day,mode,net,won,lost,made,gave&order=day.desc&limit=1000`));
    return res.status(200).json({ since: u.created_at, today: mt5Today(), days: rows.map((d) => ({ ...d, net: Number(d.net), made: Number(d.made), gave: Number(d.gave) })) });
  }
  if (u.id === me.id || u.role === 'admin') return bad(res, 400, 'The admin login cannot be changed here. Press your name at the top to change your password.');
  if (b.action === 'active') need(await patch(u.id, b.active === true ? { active: true } : { active: false, session_ver: u.session_ver + 1, mt5_key: null, trading: '' }));
  if (b.action === 'reset') {
    const wrong = await setPassword(u.id, String(b.password || ''), u.username, u.session_ver);
    if (wrong) return bad(res, 400, wrong);
  }
  if (b.action === 'remove') need(await serviceDb(`bot_users?id=eq.${u.id}&role=eq.user`, { method: 'DELETE', headers: { Prefer: 'return=minimal' } }));
  return res.status(200).json({ ok: true });
}

const ADMIN = new Set(['list', 'days', 'add', 'active', 'reset', 'remove']);
async function handle(req) {
  if (req.method !== 'POST') return bad(res, 405, 'POST only');
  if (req.headers.get('origin')) return bad(res, 403, 'Only for the app.'); // no website may use this in somebody's browser
  const raw = await req.text();
  if (raw.length > 200000) return bad(res, 413, 'Too much.');
  let b;
  try { b = JSON.parse(raw || '{}'); } catch { return bad(res, 400, 'Not readable.'); }
  if (!b || typeof b !== 'object') return bad(res, 400, 'Not readable.');
  if (b.action === 'login') return login(req, res, b);
  const { user, why } = await who(b);
  if (!user) return bad(res, 401, { paused: 'This login is paused. Ask the person who gave it to you.', other: 'This login was used on another computer. One login works on one computer.' }[why] || 'Please log in again.', why);
  if (b.action === 'check') return check(res, b, user);
  if (b.action === 'logout') { need(await patch(user.id, { device: null, mt5_key: null, mt5_seen: null, trading: '' })); return res.status(200).json({ ok: true }); }
  if (b.action === 'password') {
    if (await tooMany(req, 'botpass', [10, 15])) return bad(res, 429, 'Too many tries. Wait a few minutes and try again.');
    const full = await byName(user.username);
    if (!(await checkPassword(String(b.old || ''), full?.password_hash))) return bad(res, 400, 'Your old password is not right.');
    const wrong = await setPassword(user.id, String(b.password || ''), user.username, user.session_ver);
    if (wrong) return bad(res, 400, wrong);
    return res.status(200).json({ token: await makeToken({ ...user, session_ver: user.session_ver + 1 }, user.device), user: mine(user) });
  }
  if (ADMIN.has(b.action)) return user.role === 'admin' ? admin(res, b, user) : bad(res, 403, 'Only the admin can do this.');
  return bad(res, 400, 'Unknown action');
}

Deno.serve(async (req) => {
  try { return await handle(req); } catch (e) {
    console.error('logins', e?.message);
    return bad(res, 500, 'Something went wrong. Please try again.');
  }
});
