"use strict";
/*
 * CH Fishing website server (Pterodactyl Node.js egg). Zero dependencies: only Node's built-in modules.
 *
 *   node server.js        (Pterodactyl: set the startup file to server/server.js, or use index.js at the repo root)
 *
 * Serves the static site from the repo root (whitelisted files only) and adds:
 *   GET  /api/status                 public: announcement + maintenance flag (website and app read this)
 *   POST /api/ping                   public: anonymous app ping {v: version, s: random session id}; counts only
 *   POST /api/live/put, GET /api/live/get   the app's live session and, with slot=stats, its statistics
 *                                           (encrypted with the session code; memory only)
 *   /admin                           admin page (login: password + 2-step code)
 *   /api/admin/...                   admin API (cookie session + CSRF header + same-origin check)
 *
 * Privacy: no request logs, no IP addresses stored. IPs are held in memory only for a few minutes to
 * block password guessing on the admin login. Stats are aggregate counts (per day / per version).
 *
 * Data written by the admin area lives in server/data/ (git-ignored) so `git pull` never conflicts:
 * uploaded releases, changelog edits, announcement, maintenance and stats.
 */
const http = require("node:http");
const crypto = require("node:crypto");
const fs = require("node:fs");
const fsp = require("node:fs/promises");
const path = require("node:path");

// ------------------------------------------------------------------ .env (optional, no dependencies)
// Reads KEY=value lines from .env in the repo root (or server/.env). Real environment variables win.
// .env is git-ignored and never served (the site only serves whitelisted files).
for (const envFile of [path.resolve(__dirname, "..", ".env"), path.join(__dirname, ".env")]) {
  let text;
  try { text = fs.readFileSync(envFile, "utf8"); } catch (e) { continue; }
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const m = line.match(/^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
    if (!m) continue;
    let v = m[2].trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
    else v = v.replace(/\s+#.*$/, "");                     // allow trailing comments
    if (!(m[1] in process.env)) process.env[m[1]] = v;
  }
  try { if ((fs.statSync(envFile).mode & 0o077) !== 0) fs.chmodSync(envFile, 0o600); } catch (e) {}
  break;
}
const num = (v, d, lo, hi) => { const n = Number(v); return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : d; };

const SITE = process.env.HC_SITE || (fs.existsSync(path.resolve(__dirname, "..", "index.html"))
  ? path.resolve(__dirname, "..")                            // website repo: files at the root
  : path.resolve(__dirname, "..", "web"));                   // main project: files in web/
const DATA = path.join(__dirname, "data");
const PORT = Number(process.env.SERVER_PORT || process.env.PORT || 8080);
const TRUST_PROXY = process.env.TRUST_PROXY === "1";        // set when behind Cloudflare / a reverse proxy
const DEV = process.env.HC_DEV === "1";                     // local testing over plain http only
const MAX_JSON = 256 * 1024;
const MAX_UPLOAD = 300 * 1024 * 1024;
const SESSION_IDLE = num(process.env.SESSION_IDLE_MINUTES, 60, 5, 720) * 60 * 1000;     // default 1 h idle
const SESSION_MAX = num(process.env.SESSION_MAX_HOURS, 12, 1, 72) * 60 * 60 * 1000;      // default 12 h absolute
const LOGIN_MAX_TRIES = num(process.env.LOGIN_MAX_TRIES, 5, 3, 20);
const LOGIN_LOCK_MS = num(process.env.LOGIN_LOCK_MINUTES, 15, 1, 1440) * 60 * 1000;
const PUBLIC_URL = String(process.env.PUBLIC_URL || "https://<your-domain>").replace(/\/+$/, "");
const RELAY_HOST = (() => { try { return new URL(process.env.RELAY_URL || "https://ntfy.sh").origin; } catch (e) { return "https://ntfy.sh"; } })();
const VERSION_RE = /^vA\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/;                 // vA1.6.18, or vA1.6.18.1 = its Patch Note 1
const BETA_RE = /^vB\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/;                    // the native Beta app: vB1.0.00 (stable apps never see it)
const isBeta = v => BETA_RE.test(String(v || ""));

fs.mkdirSync(path.join(DATA, "downloads"), {recursive: true, mode: 0o700});

// ------------------------------------------------------------------ small helpers
const now = () => Date.now();
const today = () => new Date().toISOString().slice(0, 10);
const sha256 = buf => crypto.createHash("sha256").update(buf).digest("hex");
const readJSON = (file, dflt) => { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) { return dflt; } };
async function writeJSON(file, obj) {                       // atomic write
  const tmp = file + "." + crypto.randomBytes(4).toString("hex") + ".tmp";
  await fsp.writeFile(tmp, JSON.stringify(obj, null, 2), {mode: 0o600});
  await fsp.rename(tmp, file);
}
const str = (v, n) => String(v ?? "").slice(0, n);
function verParts(v) { return (String(v).match(/\d+/g) || []).map(Number); }
function verCmp(a, b) { const x = verParts(a), y = verParts(b); for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0); } return 0; }

const SEC_HEADERS = {
  "Content-Security-Policy": `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' ${RELAY_HOST}; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "no-referrer",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Cross-Origin-Opener-Policy": "same-origin",
  "Cross-Origin-Resource-Policy": "same-origin",
  "Strict-Transport-Security": "max-age=31536000",
};
// never kept by a cache in between (Cloudflare): the version list, changelog, downloads and every JSON/API answer
// must be fresh - a cached downloads.json kept offering apps an old version
const NO_STORE = {"Cache-Control": "no-store, max-age=0", "CDN-Cache-Control": "no-store", "Cloudflare-CDN-Cache-Control": "no-store"};

function send(res, status, body, type = "application/json; charset=utf-8", extra = {}) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(typeof body === "string" ? body : JSON.stringify(body));
  const fresh = String(type).startsWith("application/json") ? NO_STORE : {"Cache-Control": "no-cache"};
  res.writeHead(status, {...SEC_HEADERS, "Content-Type": type, "Content-Length": buf.length, ...fresh, ...extra});
  res.end(buf);
}
const sendErr = (res, status, msg) => send(res, status, {error: msg});

// Only believe CF-Connecting-IP / X-Forwarded-For when the request really comes from the tunnel / proxy.
// TRUSTED_PROXIES: comma-separated IPs or prefixes (e.g. "127.0.0.1,172.18.0."). Empty = trust any (not recommended).
const TRUSTED_PROXIES = String(process.env.TRUSTED_PROXIES || "").split(",").map(x => x.trim()).filter(Boolean);
function fromTrustedProxy(req) {
  if (!TRUSTED_PROXIES.length) return true;
  const ip = String(req.socket.remoteAddress || "").replace(/^::ffff:/, "");
  return TRUSTED_PROXIES.some(p => ip === p || (p.endsWith(".") && ip.startsWith(p)));
}
function clientIp(req) {
  if (TRUST_PROXY && fromTrustedProxy(req)) {
    const h = req.headers["cf-connecting-ip"] || String(req.headers["x-forwarded-for"] || "").split(",")[0].trim();
    if (h) return h;
  }
  return req.socket.remoteAddress || "?";
}

async function readBody(req, limit) {
  let size = 0; const chunks = [];
  for await (const c of req) { size += c.length; if (size > limit) throw Object.assign(new Error("too large"), {status: 413}); chunks.push(c); }
  return Buffer.concat(chunks);
}
async function readJsonBody(req) {
  if (!String(req.headers["content-type"] || "").startsWith("application/json")) throw Object.assign(new Error("json expected"), {status: 415});
  try { return JSON.parse((await readBody(req, MAX_JSON)).toString("utf8")); }
  catch (e) { throw Object.assign(new Error(e.status ? e.message : "bad json"), {status: e.status || 400}); }
}

// ------------------------------------------------------------------ state (data/)
const F = {
  admin: path.join(DATA, "admin.json"),
  site: path.join(DATA, "site.json"),
  stats: path.join(DATA, "stats.json"),
  changelog: path.join(DATA, "changelog.json"),
  downloads: path.join(DATA, "downloads.json"),
  downloadsBeta: path.join(DATA, "downloads_beta.json"),             // the Beta channel (vB): never offered to vA apps
  codes: path.join(DATA, "codes.json"),
  sessionCodes: path.join(DATA, "session_codes.json"),
  secrets: path.join(DATA, "secrets.json"),
};
// server secrets (cookie signing; app update key if .env doesn't set one), created once
let secrets = readJSON(F.secrets, null);
if (!secrets) {
  secrets = {cookie: crypto.randomBytes(32).toString("hex"), updateKey: crypto.randomBytes(24).toString("base64url")};
  fs.writeFileSync(F.secrets, JSON.stringify(secrets, null, 2), {mode: 0o600});
}
const UPDATE_KEY = String(process.env.UPDATE_KEY || secrets.updateKey);
const DEPLOY_KEY = String(process.env.DEPLOY_KEY || "");     // optional: lets GitHub builds publish releases
let deployFails = [];
let codes = readJSON(F.codes, []);                          // [{id,label,hash,hint,created,expires,maxUses,uses,revoked}]
let site = readJSON(F.site, {announcement: {text: "", level: "info", on: false, updated: 0},
                             maintenance: {on: false, message: "We're updating CH Fishing. Back soon."}});
let stats = readJSON(F.stats, {days: {}, versions: {}, totals: {downloads: 0}});
const active = new Map();                                   // anonymous session id -> {v, t} (memory only)

function day() { const d = today(); stats.days[d] = stats.days[d] || {downloads: 0, views: 0, checks: 0, starts: 0, sessions: 0}; return stats.days[d]; }
function pruneStats() { const keys = Object.keys(stats.days).sort(); while (keys.length > 120) delete stats.days[keys.shift()]; }
let statsDirty = false;
setInterval(async () => { if (statsDirty) { statsDirty = false; pruneStats(); await writeJSON(F.stats, stats).catch(() => {}); } }, 30000).unref();
setInterval(() => { const cut = now() - 15 * 60 * 1000; for (const [k, v] of active) if (v.t < cut) active.delete(k); }, 60000).unref();

// effective changelog / downloads: admin-uploaded (data/) wins if it's newer than the repo's
function effective(name) {
  const repo = readJSON(path.join(SITE, name + ".json"), null);
  const data = readJSON(F[name], null);
  if (!data) return {obj: repo, from: "repo"};
  if (!repo) return {obj: data, from: "data"};
  const rv = name === "downloads" ? repo.version : (repo.app && repo.app[0] && repo.app[0].version);
  const dv = name === "downloads" ? data.version : (data.app && data.app[0] && data.app[0].version);
  return verCmp(dv, rv) >= 0 ? {obj: data, from: "data"} : {obj: repo, from: "repo"};
}

// ------------------------------------------------------------------ download gate (access codes)
const CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const normCode = c => String(c || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 40);
const codeHash = c => sha256("ch-access|" + normCode(c));
function codeUsable(c) {
  return c && !c.revoked && (!c.expires || c.expires > now()) && (!c.maxUses || c.uses < c.maxUses);
}
const DL_COOKIE = DEV ? "chdl" : "__Host-chdl";
const DL_TTL = 24 * 60 * 60 * 1000;
function signDl(payload) {
  const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
  return body + "." + crypto.createHmac("sha256", secrets.cookie).update(body).digest("base64url");
}
function dlAccess(req) {                                     // valid download cookie whose code is still usable
  const raw = String(req.headers.cookie || "").split(/;\s*/).find(c => c.startsWith(DL_COOKIE + "="));
  if (!raw) return false;
  const [body, sig] = raw.slice(DL_COOKIE.length + 1).split(".");
  if (!body || !sig) return false;
  const good = crypto.createHmac("sha256", secrets.cookie).update(body).digest("base64url");
  if (sig.length !== good.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(good))) return false;
  let p; try { p = JSON.parse(Buffer.from(body, "base64url").toString()); } catch (e) { return false; }
  if (!p || p.exp < now()) return false;
  const c = codes.find(x => x.id === p.cid);
  return !!(c && !c.revoked && (!c.expires || c.expires > now()));
}
function updateKeyOk(req) {
  const k = String(req.headers["x-ch-update-key"] || "");
  return k.length === UPDATE_KEY.length && crypto.timingSafeEqual(Buffer.from(k), Buffer.from(UPDATE_KEY));
}
const dlFails = new Map();                                   // ip -> {n, until} (memory only)
// session code registry (fingerprints only)
const SESSION_CODE_TTL = 30 * 24 * 3600 * 1000;
const STATS_DIR = path.join(DATA, "stats");
fs.mkdirSync(STATS_DIR, {recursive: true, mode: 0o700});

// Encrypted per-code storage (all-time stats + the app's learned memory). Uses MySQL when MYSQL_HOST is set in
// .env (and the mysql2 package is installed: npm install), otherwise files in server/data/. Either way the
// server only ever holds data encrypted with the user's session code.
const store = (() => {
  const kinds = new Set(["stats", "memory"]);
  const fileOf = (kind, fp) => path.join(kind === "stats" ? STATS_DIR : path.join(DATA, "memory"), fp + ".txt");
  fs.mkdirSync(path.join(DATA, "memory"), {recursive: true, mode: 0o700});
  const files = {
    name: "files",
    async get(kind, fp) { try { return await fsp.readFile(fileOf(kind, fp), "utf8"); } catch (e) { return null; } },
    async put(kind, fp, blob) { await fsp.writeFile(fileOf(kind, fp), blob, {mode: 0o600}); },
    async del(kind, fp) { await fsp.rm(fileOf(kind, fp), {force: true}); },
  };
  if (!process.env.MYSQL_HOST) return {kinds, ...files};
  let mysql;
  try { mysql = require("mysql2/promise"); }
  catch (e) { console.log("MYSQL_HOST is set but the mysql2 package isn't installed (run: npm install) - using files"); return {kinds, ...files}; }
  const pool = mysql.createPool({host: process.env.MYSQL_HOST, port: Number(process.env.MYSQL_PORT || 3306),
    user: process.env.MYSQL_USER, password: process.env.MYSQL_PASSWORD, database: process.env.MYSQL_DATABASE,
    connectionLimit: 4, ssl: process.env.MYSQL_SSL === "1" ? {} : undefined});
  const ready = pool.query(`CREATE TABLE IF NOT EXISTS ch_store (kind VARCHAR(16) NOT NULL, fp CHAR(64) NOT NULL,
      data MEDIUMTEXT NOT NULL, updated BIGINT NOT NULL, PRIMARY KEY (kind, fp))`)
    .then(() => console.log("Storage: MySQL"))
    .catch(e => { console.log("MySQL not reachable (" + e.code + ") - using files"); throw e; });
  let ok = true;
  ready.catch(() => { ok = false; });
  return {
    kinds, name: "mysql",
    async get(kind, fp) {
      if (!ok) return files.get(kind, fp);
      try { await ready; const [r] = await pool.query("SELECT data FROM ch_store WHERE kind=? AND fp=?", [kind, fp]); return r.length ? r[0].data : null; }
      catch (e) { return files.get(kind, fp); }
    },
    async put(kind, fp, blob) {
      if (!ok) return files.put(kind, fp, blob);
      try { await ready; await pool.query("REPLACE INTO ch_store (kind, fp, data, updated) VALUES (?,?,?,?)", [kind, fp, blob, now()]); }
      catch (e) { return files.put(kind, fp, blob); }
    },
    async del(kind, fp) {
      await files.del(kind, fp);
      if (ok) try { await ready; await pool.query("DELETE FROM ch_store WHERE kind=? AND fp=?", [kind, fp]); } catch (e) {}
    },
  };
})();
let sessionCodes = readJSON(F.sessionCodes, {}) || {};
const liveStore = new Map();                       // fp -> {blob, t}: latest encrypted live snapshot (memory only)
const liveStats = new Map();                       // fp -> {blob, t}: latest encrypted statistics (memory only)
const LIVE_TTL = 12 * 3600 * 1000;
setInterval(() => {
  for (const m of [liveStore, liveStats]) for (const [k, v] of m) if (now() - v.t > LIVE_TTL) m.delete(k);
}, 600000).unref();
let sessionCodesDirty = false;
const claimHits = new Map();                                 // in memory only, cleared every few minutes
function claimThrottled(ip) {
  const h = claimHits.get(ip) || {n: 0, t: now()};
  if (now() - h.t > 10 * 60 * 1000) { h.n = 0; h.t = now(); }
  h.n += 1; claimHits.set(ip, h);
  return h.n > 60;
}
function claimFailed(ip) { const h = claimHits.get(ip); if (h) h.n += 2; }
setInterval(async () => {
  for (const [k, h] of claimHits) if (now() - h.t > 10 * 60 * 1000) claimHits.delete(k);
  for (const [fp, e] of Object.entries(sessionCodes)) if (now() - e.seen > SESSION_CODE_TTL) { delete sessionCodes[fp]; sessionCodesDirty = true; }
  if (sessionCodesDirty) { sessionCodesDirty = false; await writeJSON(F.sessionCodes, sessionCodes).catch(() => {}); }
}, 60 * 1000).unref();

function dlThrottled(ip) { const f = dlFails.get(ip); return f && f.until > now(); }
function dlFailed(ip) {
  const f = dlFails.get(ip) || {n: 0, until: 0}; f.n += 1;
  if (f.n >= 10) { f.until = now() + 15 * 60 * 1000; f.n = 0; }
  dlFails.set(ip, f);
}
setInterval(() => { for (const [k, f] of dlFails) if (f.until < now() && f.n === 0) dlFails.delete(k); }, 5 * 60 * 1000).unref();
function newRandomCode() {
  const raw = Array.from(crypto.randomBytes(12), x => CODE_ALPHABET[x % CODE_ALPHABET.length]).join("");   // 31^12
  return {raw, pretty: raw.match(/.{4}/g).join("-")};
}
function issueCode({label, days, maxUses}) {
  let code;
  do { code = newRandomCode(); } while (codes.some(c => c.hash === codeHash(code.raw)));
  return {code: code.pretty, entry: {id: crypto.randomBytes(8).toString("hex"), label, hash: codeHash(code.raw),
    hint: code.raw.slice(-4), created: now(), days: days || 0, expires: days ? now() + days * 86400000 : null,
    maxUses: maxUses || null, uses: 0, revoked: false}};
}
function publicCode(c) {
  return {id: c.id, label: c.label, hint: c.hint, created: c.created, expires: c.expires, maxUses: c.maxUses,
          uses: c.uses, revoked: c.revoked, usable: !!codeUsable(c), days: c.days || 0};
}

// ------------------------------------------------------------------ admin auth
let admin = readJSON(F.admin, null);                        // {salt, hash, totp, created}
let setupCode = null;
if (!admin) {
  setupCode = crypto.randomBytes(6).toString("hex").toUpperCase().match(/.{4}/g).join("-");
  console.log("\n==============================================================");
  console.log(" CH Fishing admin is not set up yet.");
  console.log(` Open ${PUBLIC_URL}/admin and enter this one-time setup code:`);
  console.log("     " + setupCode);
  console.log(" (Only shown here in the server console. Restarting makes a new one.)");
  console.log("==============================================================\n");
}
const SCRYPT = {N: 32768, r: 8, p: 1, maxmem: 64 * 1024 * 1024};
const hashPw = (pw, salt) => new Promise((ok, bad) => crypto.scrypt(pw, salt, 64, SCRYPT, (e, k) => e ? bad(e) : ok(k)));

// TOTP (RFC 6238, SHA-1, 30 s, 6 digits): works with Google Authenticator, Authy, 1Password, Apple Passwords…
const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
function b32encode(buf) { let bits = "", out = ""; for (const b of buf) bits += b.toString(2).padStart(8, "0"); for (let i = 0; i + 5 <= bits.length; i += 5) out += B32[parseInt(bits.slice(i, i + 5), 2)]; return out; }
function b32decode(s) { let bits = ""; for (const c of s.replace(/=+$/, "").toUpperCase()) { const v = B32.indexOf(c); if (v < 0) continue; bits += v.toString(2).padStart(5, "0"); } const out = []; for (let i = 0; i + 8 <= bits.length; i += 8) out.push(parseInt(bits.slice(i, i + 8), 2)); return Buffer.from(out); }
function totpAt(secret, step) {
  const msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(step));
  const h = crypto.createHmac("sha1", b32decode(secret)).update(msg).digest();
  const o = h[h.length - 1] & 15;
  return String(((h.readUInt32BE(o) & 0x7fffffff) % 1000000)).padStart(6, "0");
}
const usedSteps = new Set();                                 // block replay of a code within its window
function checkTotp(secret, code) {
  code = String(code || "").replace(/\s/g, "");
  if (!/^\d{6}$/.test(code)) return false;
  const step = Math.floor(now() / 30000);
  for (const d of [-1, 0, 1]) {
    const s = step + d;
    if (crypto.timingSafeEqual(Buffer.from(totpAt(secret, s)), Buffer.from(code)) && !usedSteps.has(s)) {
      usedSteps.add(s); setTimeout(() => usedSteps.delete(s), 120000).unref(); return true;
    }
  }
  return false;
}

// login throttling: per IP (memory only) + global
const fails = new Map();                                     // ip -> {n, until, first}
let globalFails = [];
function throttled(ip) {
  const f = fails.get(ip);
  globalFails = globalFails.filter(t => t > now() - 60000);
  return (f && f.until > now()) || globalFails.length > 30;
}
function failed(ip) {
  const f = fails.get(ip) || {n: 0, until: 0, first: now()};
  f.n += 1; globalFails.push(now());
  if (f.n >= LOGIN_MAX_TRIES) { f.until = now() + LOGIN_LOCK_MS; f.n = 0; }
  fails.set(ip, f);
}
setInterval(() => { for (const [k, f] of fails) if (f.until < now() && f.first < now() - 30 * 60 * 1000) fails.delete(k); }, 60000).unref();

const sessions = new Map();                                  // sha256(token) -> {created, seen}
const COOKIE = DEV ? "hcadmin" : "__Host-hcadmin";
function cookieOf(req) {
  const m = String(req.headers.cookie || "").split(/;\s*/).find(c => c.startsWith(COOKIE + "="));
  return m ? m.slice(COOKIE.length + 1) : null;
}
function newSession(res) {
  const token = crypto.randomBytes(32).toString("base64url");
  sessions.set(sha256(token), {created: now(), seen: now()});
  return `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Strict${DEV ? "" : "; Secure"}; Max-Age=${SESSION_MAX / 1000}`;
}
function authed(req) {
  const t = cookieOf(req); if (!t) return false;
  const s = sessions.get(sha256(t)); if (!s) return false;
  if (now() - s.seen > SESSION_IDLE || now() - s.created > SESSION_MAX) { sessions.delete(sha256(t)); return false; }
  s.seen = now(); return true;
}
function sameOrigin(req) {                                   // CSRF: custom header + Origin must match Host
  if (req.headers["x-hc-admin"] !== "1") return false;
  const origin = req.headers.origin;
  if (!origin) return false;
  try { return new URL(origin).host === req.headers.host; } catch (e) { return false; }
}

// ------------------------------------------------------------------ static files (whitelist)
const PUBLIC = new Map(Object.entries({
  "/": "index.html", "/index.html": "index.html", "/download.html": "download.html", "/admin": "admin.html",
  "/app.js": "app.js", "/download.js": "download.js", "/admin.js": "admin.js", "/style.css": "style.css",
  "/dash.css": "dash.css", "/config.js": "config.js", "/manifest.webmanifest": "manifest.webmanifest", "/icon.svg": "icon.svg",
}));
const TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
               ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
               ".zip": "application/zip", ".dmg": "application/x-apple-diskimage"};
const MAINT_PAGES = new Set(["/", "/index.html", "/download.html"]);

function maintenancePage() {
  const msg = str(site.maintenance.message, 300).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><link rel="stylesheet" href="style.css"><title>CH Stats: maintenance</title></head><body><div class="wrap"><section class="maint panel"><img src="icon.svg" alt="" width="84" height="84"><h1>Under maintenance</h1><p class="dim">${msg}</p></section></div></body></html>`;
}

// Pages get "?v=<fingerprint>" added to their CSS/JS links, so every browser (and Cloudflare) always loads
// the files that match the page. Fixes desktop browsers holding on to an old app.js / style.css.
const ASSET_RE = /\b(href|src)="(style\.css|dash\.css|app\.js|download\.js|admin\.js|config\.js|icon\.svg|manifest\.webmanifest)"/g;
const assetTags = new Map();
async function assetTag(name) {
  const st = await fsp.stat(path.join(SITE, name));
  const key = name + ":" + st.mtimeMs + ":" + st.size;
  if (!assetTags.has(key)) {
    const h = crypto.createHash("sha256").update(await fsp.readFile(path.join(SITE, name))).digest("hex").slice(0, 10);
    assetTags.set(key, h);
  }
  return assetTags.get(key);
}
async function servePage(req, res, file, extra = {}) {
  try {
    let html = await fsp.readFile(file, "utf8");
    const names = [...new Set([...html.matchAll(ASSET_RE)].map(m => m[2]))];
    const tags = {};
    for (const n of names) { try { tags[n] = await assetTag(n); } catch (e) { tags[n] = "0"; } }
    html = html.replace(ASSET_RE, (m, attr, n) => `${attr}="${n}?v=${tags[n]}"`);
    send(res, 200, html, "text/html; charset=utf-8", {"Cache-Control": "no-store", ...extra});
  } catch (e) { sendErr(res, 404, "not found"); }
}

async function serveFile(req, res, file, extra = {}) {
  if (file.endsWith(".html")) return servePage(req, res, file, extra);
  try {
    const st = await fsp.stat(file);
    if (!st.isFile()) return sendErr(res, 404, "not found");
    const type = TYPES[path.extname(file)] || "application/octet-stream";
    const fresh = /\.(json|zip|dmg|pkg)$/.test(file) ? NO_STORE : {"Cache-Control": "no-cache"};   // never a stale copy
    res.writeHead(200, {...SEC_HEADERS, "Content-Type": type, "Content-Length": st.size, ...fresh, ...extra});
    if (req.method === "HEAD") return res.end();
    fs.createReadStream(file).pipe(res);
  } catch (e) { sendErr(res, 404, "not found"); }
}

// ------------------------------------------------------------------ admin API
const SAFE_LEVEL = new Set(["info", "warning"]);
function validChangelog(c) {
  if (!c || typeof c !== "object" || !Array.isArray(c.app) || !Array.isArray(c.web)) return null;
  const rel = r => (r && typeof r.version === "string" && r.version.length <= 20) ? {
    version: r.version, date: str(r.date, 10), title: str(r.title, 80),
    changes: (Array.isArray(r.changes) ? r.changes : []).slice(0, 60).map(x => str(x, 300)).filter(Boolean)} : null;
  const out = {app: c.app.slice(0, 100).map(rel).filter(Boolean), web: c.web.slice(0, 100).map(rel).filter(Boolean)};
  if (out.app.some(r => !VERSION_RE.test(r.version))) return null;
  if (Array.isArray(c.beta)) {
    out.beta = c.beta.slice(0, 100).map(rel).filter(Boolean);
    if (out.beta.some(r => !BETA_RE.test(r.version))) return null;
  }
  return out;
}

function summaryStats() {
  const days = Object.keys(stats.days).sort().slice(-14).map(d => ({day: d, ...stats.days[d]}));
  const versions = {}; for (const v of active.values()) versions[v.v] = (versions[v.v] || 0) + 1;
  return {days, totals: stats.totals, versionsSeen: stats.versions, activeNow: active.size, activeVersions: versions};
}

async function handleAdmin(req, res, route) {
  const ip = clientIp(req);
  if (req.method !== "GET" && !sameOrigin(req)) return sendErr(res, 403, "forbidden");

  if (route === "/api/admin/state" && req.method === "GET") {
    if (!admin) return send(res, 200, {setup: true});
    if (!authed(req)) return send(res, 200, {login: true});
    return send(res, 200, {ok: true, site, stats: summaryStats(), changelog: effective("changelog").obj,
                           downloads: effective("downloads").obj, totp: !!admin.totp,
                           codes: codes.map(publicCode), updateKeyFromEnv: !!process.env.UPDATE_KEY,
                           updateKeyHint: UPDATE_KEY.slice(0, 4) + "…" + UPDATE_KEY.slice(-4)});
  }
  if (route === "/api/admin/setup" && req.method === "POST") {
    if (admin) return sendErr(res, 409, "already set up");
    if (throttled(ip)) return sendErr(res, 429, "too many attempts, wait 15 minutes");
    const b = await readJsonBody(req);
    const code = str(b.setupCode, 40).toUpperCase().replace(/\s/g, "");
    if (!setupCode || code.length !== setupCode.length || !crypto.timingSafeEqual(Buffer.from(code), Buffer.from(setupCode))) { failed(ip); return sendErr(res, 401, "wrong setup code"); }
    const pw = String(b.password || "");
    if (pw.length < 12 || pw.length > 200) return sendErr(res, 400, "password must be 12-200 characters");
    if (!b.totpSecret || !/^[A-Z2-7]{32}$/.test(b.totpSecret) || !checkTotp(b.totpSecret, b.totpCode)) return sendErr(res, 400, "authenticator code didn't match. Check the key and your phone's clock");
    const salt = crypto.randomBytes(16).toString("hex");
    admin = {salt, hash: (await hashPw(pw, salt)).toString("hex"), totp: b.totpSecret, created: now()};
    await writeJSON(F.admin, admin);
    setupCode = null;
    return send(res, 200, {ok: true}, undefined, {"Set-Cookie": newSession(res)});
  }
  if (route === "/api/admin/totp-secret" && req.method === "GET") {   // used during setup only
    if (admin) return sendErr(res, 409, "already set up");
    return send(res, 200, {secret: b32encode(crypto.randomBytes(20))});
  }
  if (route === "/api/admin/login" && req.method === "POST") {
    if (!admin) return sendErr(res, 409, "not set up");
    if (throttled(ip)) return sendErr(res, 429, "too many attempts, wait 15 minutes");
    const b = await readJsonBody(req);
    const pw = String(b.password || "").slice(0, 200);
    const h = await hashPw(pw, admin.salt);
    const pwOk = crypto.timingSafeEqual(h, Buffer.from(admin.hash, "hex"));
    const codeOk = checkTotp(admin.totp, b.code);
    if (!pwOk || !codeOk) { failed(ip); await new Promise(r => setTimeout(r, 400 + Math.random() * 400)); return sendErr(res, 401, "wrong password or code"); }
    fails.delete(ip);
    return send(res, 200, {ok: true}, undefined, {"Set-Cookie": newSession(res)});
  }
  if (route === "/api/admin/logout" && req.method === "POST") {
    const t = cookieOf(req); if (t) sessions.delete(sha256(t));
    return send(res, 200, {ok: true}, undefined, {"Set-Cookie": `${COOKIE}=; Path=/; HttpOnly; SameSite=Strict${DEV ? "" : "; Secure"}; Max-Age=0`});
  }

  // everything below needs a logged-in admin
  if (!admin || !authed(req)) return sendErr(res, 401, "login required");

  if (route === "/api/admin/password" && req.method === "POST") {
    const b = await readJsonBody(req);
    const h = await hashPw(String(b.current || "").slice(0, 200), admin.salt);
    if (!crypto.timingSafeEqual(h, Buffer.from(admin.hash, "hex")) || !checkTotp(admin.totp, b.code)) { failed(ip); return sendErr(res, 401, "wrong password or code"); }
    const pw = String(b.password || "");
    if (pw.length < 12 || pw.length > 200) return sendErr(res, 400, "password must be 12-200 characters");
    const salt = crypto.randomBytes(16).toString("hex");
    admin = {...admin, salt, hash: (await hashPw(pw, salt)).toString("hex")};
    await writeJSON(F.admin, admin);
    sessions.clear();                                          // log out everywhere
    return send(res, 200, {ok: true}, undefined, {"Set-Cookie": newSession(res)});
  }
  if (route === "/api/admin/announcement" && req.method === "POST") {
    const b = await readJsonBody(req);
    site.announcement = {text: str(b.text, 280).trim(), level: SAFE_LEVEL.has(b.level) ? b.level : "info", on: !!b.on && !!str(b.text, 280).trim(), updated: now()};
    await writeJSON(F.site, site);
    return send(res, 200, {ok: true, site});
  }
  if (route === "/api/admin/maintenance" && req.method === "POST") {
    const b = await readJsonBody(req);
    site.maintenance = {on: !!b.on, message: str(b.message, 300).trim() || "We're updating CH Fishing. Back soon."};
    await writeJSON(F.site, site);
    return send(res, 200, {ok: true, site});
  }
  if (route === "/api/admin/changelog" && req.method === "PUT") {
    const c = validChangelog(await readJsonBody(req));
    if (!c) return sendErr(res, 400, "changelog format is invalid (app versions must look like vA1.0.02)");
    await writeJSON(F.changelog, c);
    return send(res, 200, {ok: true});
  }
  if (route === "/api/admin/release" && req.method === "POST") return handleRelease(req, res);
  if (route === "/api/admin/codes" && req.method === "POST") {
    // Codes are always randomly generated by the server (no custom codes): 12 characters, ~59 bits.
    const b = await readJsonBody(req);
    const days = num(b.expiresDays, 0, 0, 3650), max = num(b.maxUses, 0, 0, 100000);
    const {code, entry} = issueCode({label: str(b.label, 60).trim() || "Access code", days, maxUses: max || null});
    codes.push(entry); await writeJSON(F.codes, codes);
    return send(res, 200, {ok: true, code, entry: publicCode(entry)});        // shown once; only a fingerprint is stored
  }
  if (route === "/api/admin/codes/replace" && req.method === "POST") {
    // New random code with the same label and settings. The old code and everything it unlocked stop working.
    const b = await readJsonBody(req);
    const i = codes.findIndex(c => c.id === str(b.id, 32));
    if (i < 0) return sendErr(res, 404, "code not found");
    const old = codes[i];
    const days = b.expiresDays === undefined ? (old.days || 0) : num(b.expiresDays, 0, 0, 3650);
    const {code, entry} = issueCode({label: old.label, days, maxUses: old.maxUses});
    codes[i] = entry; await writeJSON(F.codes, codes);
    return send(res, 200, {ok: true, code, entry: publicCode(entry)});
  }
  if ((route === "/api/admin/codes/revoke" || route === "/api/admin/codes/delete") && req.method === "POST") {
    const b = await readJsonBody(req);
    const i = codes.findIndex(c => c.id === str(b.id, 32));
    if (i < 0) return sendErr(res, 404, "code not found");
    if (route.endsWith("revoke")) codes[i].revoked = true; else codes.splice(i, 1);
    await writeJSON(F.codes, codes);
    return send(res, 200, {ok: true});
  }
  return sendErr(res, 404, "not found");
}

// Release upload: raw body = the file. Metadata in headers (no multipart parser needed):
//   X-HC-Version, X-HC-Kind (zip|dmg), X-HC-Title, X-HC-Notes (base64 JSON array), X-HC-Signature (optional)
async function handleRelease(req, res) {
  const version = str(req.headers["x-hc-version"], 20);
  const kind = req.headers["x-hc-kind"] === "dmg" ? "dmg" : "zip";
  const beta = isBeta(version);
  if (!VERSION_RE.test(version) && !beta) return sendErr(res, 400, "version must look like vA1.0.02 (or vA1.0.02.1 for a patch note, vB1.0.00 for the Beta)");
  const tmp = path.join(DATA, "downloads", "upload-" + crypto.randomBytes(6).toString("hex") + ".part");
  let hash = crypto.createHash("sha256"); let size = 0; let head = Buffer.alloc(0);
  try {
    const out = fs.createWriteStream(tmp, {mode: 0o600});
    for await (const chunk of req) {
      size += chunk.length;
      if (size > MAX_UPLOAD) throw Object.assign(new Error("file too large (max 300 MB)"), {status: 413});
      if (head.length < 8) head = Buffer.concat([head, chunk.subarray(0, 8)]);
      hash.update(chunk);
      if (!out.write(chunk)) await new Promise(r => out.once("drain", r));
    }
    await new Promise((ok, bad) => out.end(e => e ? bad(e) : ok()));
    if (size < 1000) throw Object.assign(new Error("file is empty or too small"), {status: 400});
    if (kind === "zip") {
      if (head.subarray(0, 4).toString("hex") !== "504b0304")
        throw Object.assign(new Error("not a zip file. If Safari unzipped the download, right-click CH Fishing.app -> Compress, and upload that zip"), {status: 400});
      const raw = await fsp.readFile(tmp);
      const clean = normalizeZip(raw, beta);                  // drops Finder's extra files / unwraps GitHub's zip
      const inside = beta ? zipBetaVersion(clean) : zipAppVersion(clean);   // opens the zip and reads its version
      if (inside !== version) throw Object.assign(new Error(`zip contains ${inside}, not ${version}`), {status: 400});
      if (clean !== raw) {
        await fsp.writeFile(tmp, clean, {mode: 0o600});
        size = clean.length;
        hash = crypto.createHash("sha256").update(clean);
      }
    }
    const name = beta ? (kind === "zip" ? "CH_Fishing_Beta_mac.zip" : "CH_Fishing_Beta.dmg")
                      : (kind === "zip" ? "CH_Fishing_mac.zip" : "CH_Fishing.dmg");
    await fsp.rename(tmp, path.join(DATA, "downloads", name));
    const dlFile = beta ? F.downloadsBeta : F.downloads;
    const dl = readJSON(dlFile, null) || (beta ? null : effective("downloads").obj) || {};
    const digest = hash.digest("hex");
    const info = {...dl, version, date: today()};
    const zipName = beta ? "CH_Fishing_Beta_mac.zip" : "CH_Fishing_mac.zip", dmgName = beta ? "CH_Fishing_Beta.dmg" : "CH_Fishing.dmg";
    if (kind === "zip") {
      Object.assign(info, {update_file: "downloads/" + zipName, update_size: size, update_sha256: digest});
      const sig = str(req.headers["x-hc-signature"], 200);
      if (sig) info.signature = sig; else delete info.signature;
      if (!info.file || !fs.existsSync(path.join(DATA, "downloads", dmgName)) || dl.version !== version) Object.assign(info, {file: "downloads/" + zipName, size, sha256: digest});
    } else {
      Object.assign(info, {file: "downloads/" + dmgName, size, sha256: digest});
    }
    await writeJSON(dlFile, info);
    // changelog entry for the new version (zip upload carries the notes)
    const title = str(Buffer.from(String(req.headers["x-hc-title"] || ""), "base64").toString("utf8"), 80);
    let notes = [];
    try { notes = JSON.parse(Buffer.from(String(req.headers["x-hc-notes"] || ""), "base64").toString("utf8")); } catch (e) {}
    if (kind === "zip" && Array.isArray(notes) && notes.length) {
      const cl = validChangelog(effective("changelog").obj) || {app: [], web: []};
      const part = beta ? "beta" : "app";
      cl[part] = (cl[part] || []).filter(r => r.version !== version);
      cl[part].unshift({version, date: today(), title: title || "Update", changes: notes.slice(0, 60).map(x => str(x, 300))});
      await writeJSON(F.changelog, cl);
    }
    return send(res, 200, {ok: true, downloads: info});
  } catch (e) {
    await fsp.rm(tmp, {force: true});
    return sendErr(res, e.status || 500, e.status ? e.message : "upload failed");
  }
}

// ------------------------------------------------------------------ zip inspection (no dependencies)
const zlib = require("node:zlib");
function zipEntries(buf) {
  let eocd = -1;
  for (let i = buf.length - 22; i >= Math.max(0, buf.length - 65557); i--) if (buf.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  if (eocd < 0) throw Object.assign(new Error("not a valid zip"), {status: 400});
  const count = buf.readUInt16LE(eocd + 10); let off = buf.readUInt32LE(eocd + 16); const out = [];
  for (let i = 0; i < count; i++) {
    if (off + 46 > buf.length || buf.readUInt32LE(off) !== 0x02014b50) throw Object.assign(new Error("damaged zip"), {status: 400});
    const method = buf.readUInt16LE(off + 10), csize = buf.readUInt32LE(off + 20), usize = buf.readUInt32LE(off + 24);
    const n = buf.readUInt16LE(off + 28), e = buf.readUInt16LE(off + 30), c = buf.readUInt16LE(off + 32), local = buf.readUInt32LE(off + 42);
    out.push({name: buf.toString("utf8", off + 46, off + 46 + n), method, csize, usize, local,
              central: buf.subarray(off, off + 46 + n + e + c), flags: buf.readUInt16LE(off + 8),
              time: buf.readUInt16LE(off + 12), date: buf.readUInt16LE(off + 14), crc: buf.readUInt32LE(off + 16), n});
    off += 46 + n + e + c;
  }
  return out;
}
function zipRead(buf, entry, max = 4 * 1024 * 1024) {
  const o = entry.local;
  if (buf.readUInt32LE(o) !== 0x04034b50 || entry.usize > max) throw Object.assign(new Error("damaged zip"), {status: 400});
  const start = o + 30 + buf.readUInt16LE(o + 26) + buf.readUInt16LE(o + 28);
  const data = buf.subarray(start, start + entry.csize);
  return entry.method === 0 ? data : zlib.inflateRawSync(data, {maxOutputLength: max});
}
// Zips made by Finder (right-click -> Compress) add __MACOSX/ and .DS_Store files; GitHub build downloads wrap
// CH_Fishing_mac.zip inside another zip. Both are accepted: this returns a clean zip of just the app.
const APP_ROOT = /^CH (Trucking|Fishing)\.app\//;          // the app's folder in the zip (old name accepted)
const BETA_ROOT = /^CH Fishing Beta\.app\//;                // the native Beta app
const JUNK = n => n.startsWith("__MACOSX/") || n.split("/").pop() === ".DS_Store";
function normalizeZip(buf, beta = false) {
  let entries = zipEntries(buf);
  const root = beta ? BETA_ROOT : APP_ROOT;
  if (!entries.some(en => root.test(en.name))) {
    const inner = entries.find(en => !JUNK(en.name) && (beta ? /(^|\/)CH_Fishing_Beta_mac[^/]*\.zip$/ : /(^|\/)CH_(Trucking|Fishing)_mac[^/]*\.zip$/).test(en.name));
    if (inner) { buf = Buffer.from(zipRead(buf, inner, MAX_UPLOAD)); entries = zipEntries(buf); }
  }
  if (!entries.some(en => JUNK(en.name))) return buf;
  const parts = [], central = []; let off = 0;
  for (const en of entries.filter(x => !JUNK(x.name))) {
    const o = en.local;
    const start = o + 30 + buf.readUInt16LE(o + 26) + buf.readUInt16LE(o + 28);
    const data = buf.subarray(start, start + en.csize);
    const name = Buffer.from(en.name, "utf8");
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0); lh.writeUInt16LE(20, 4); lh.writeUInt16LE(en.flags & ~8 & 0xffff, 6);
    lh.writeUInt16LE(en.method, 8); lh.writeUInt16LE(en.time, 10); lh.writeUInt16LE(en.date, 12);
    lh.writeUInt32LE(en.crc, 14); lh.writeUInt32LE(en.csize, 18); lh.writeUInt32LE(en.usize, 22);
    lh.writeUInt16LE(name.length, 26); lh.writeUInt16LE(0, 28);
    const cd = Buffer.from(en.central);
    cd.writeUInt16LE(en.flags & ~8 & 0xffff, 8); cd.writeUInt32LE(off, 42);
    parts.push(lh, name, data); central.push(cd);
    off += lh.length + name.length + data.length;
  }
  const cdBuf = Buffer.concat(central), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(central.length, 8); end.writeUInt16LE(central.length, 10);
  end.writeUInt32LE(cdBuf.length, 12); end.writeUInt32LE(off, 16);
  return Buffer.concat([...parts, cdBuf, end]);
}

function zipAppVersion(buf) {
  const entries = zipEntries(buf);
  for (const en of entries) {
    if (!APP_ROOT.test(en.name) || en.name.split("/").includes("..") || en.name.includes("\\"))
      throw Object.assign(new Error("zip contains files outside the app"), {status: 400});
  }
  const main = entries.find(en => /^CH (Trucking|Fishing)\.app\/Contents\/Resources\/hc_driver\.py$/.test(en.name));
  if (!main) throw Object.assign(new Error("zip doesn't contain CH Fishing.app"), {status: 400});
  const m = zipRead(buf, main).toString("utf8").match(/APP_VERSION = "(vA\d{1,3}\.\d{1,3}\.\d{2}(?:\.\d{1,2})?)"/);
  if (!m) throw Object.assign(new Error("couldn't find the app version inside the zip"), {status: 400});
  return m[1];
}

function zipBetaVersion(buf) {
  const entries = zipEntries(buf);
  for (const en of entries) {
    if (!BETA_ROOT.test(en.name) || en.name.split("/").includes("..") || en.name.includes("\\"))
      throw Object.assign(new Error("zip contains files outside the app"), {status: 400});
  }
  const main = entries.find(en => en.name === "CH Fishing Beta.app/Contents/Resources/VERSION");
  if (!main) throw Object.assign(new Error("zip doesn't contain CH Fishing Beta.app"), {status: 400});
  const v = zipRead(buf, main, 1024).toString("utf8").trim();
  if (!BETA_RE.test(v)) throw Object.assign(new Error("couldn't find the Beta version inside the zip"), {status: 400});
  return v;
}

// ------------------------------------------------------------------ router
let firstSourceShown = false;
const server = http.createServer(async (req, res) => {
  try {
    if (!firstSourceShown && TRUST_PROXY) {                  // one-time hint for TRUSTED_PROXIES (not a request log)
      firstSourceShown = true;
      console.log(`First connection came from ${String(req.socket.remoteAddress).replace(/^::ffff:/, "")}` +
                  (fromTrustedProxy(req) ? " (trusted)" : ". Add it to TRUSTED_PROXIES in .env if this is your tunnel"));
    }
    let url;
    try { url = new URL(req.url, "http://x"); } catch (e) { return sendErr(res, 400, "bad request"); }
    const route = decodeURIComponent(url.pathname);
    if (route.includes("\0") || route.includes("..")) return sendErr(res, 400, "bad request");

    if (route.startsWith("/api/admin/")) return await handleAdmin(req, res, route);

    // Automatic publishing from GitHub builds: same checks as the admin upload, authorised by DEPLOY_KEY
    // (a separate secret in .env and in the GitHub repo's secrets). Off unless DEPLOY_KEY is set.
    if (route === "/api/deploy/release" && req.method === "POST") {
      if (DEPLOY_KEY.length < 24) return sendErr(res, 404, "not found");
      const t = now();
      deployFails = deployFails.filter(x => t - x < 15 * 60 * 1000);
      if (deployFails.length >= 10) return sendErr(res, 429, "too many tries, wait 15 minutes");
      const k = String(req.headers["x-ch-deploy-key"] || "");
      const ok = k.length === DEPLOY_KEY.length && crypto.timingSafeEqual(Buffer.from(k), Buffer.from(DEPLOY_KEY));
      if (!ok) { deployFails.push(t); return sendErr(res, 401, "wrong deploy key"); }
      return handleRelease(req, res);
    }

    if (route === "/api/status" && req.method === "GET") {
      const a = site.announcement;
      return send(res, 200, {announcement: a.on ? {text: a.text, level: a.level, updated: a.updated} : null,
                             maintenance: site.maintenance.on ? {message: site.maintenance.message} : null,
                             features: ["live_stats"]});     // the app sends live statistics only to sites that say so
    }
    if (route === "/api/download/unlock" && req.method === "POST") {
      const ip = clientIp(req);
      if (dlThrottled(ip)) return sendErr(res, 429, "too many tries, wait 15 minutes");
      const b = await readJsonBody(req);
      const h = codeHash(b.code);
      const c = codes.find(x => crypto.timingSafeEqual(Buffer.from(x.hash), Buffer.from(h)));
      if (!c || !codeUsable(c)) { dlFailed(ip); await new Promise(r => setTimeout(r, 300)); return sendErr(res, 401, "that access code isn't valid"); }
      c.uses += 1; await writeJSON(F.codes, codes);
      dlFails.delete(ip); day().unlocks = (day().unlocks || 0) + 1; statsDirty = true;
      const cookie = `${DL_COOKIE}=${signDl({cid: c.id, exp: now() + DL_TTL})}; Path=/; HttpOnly; SameSite=Strict${DEV ? "" : "; Secure"}; Max-Age=${DL_TTL / 1000}`;
      return send(res, 200, {ok: true}, undefined, {"Set-Cookie": cookie});
    }
    if (route === "/api/download/info" && req.method === "GET") {
      if (!dlAccess(req)) return sendErr(res, 401, "access code required");
      const dl = effective("downloads").obj;
      if (!dl) return sendErr(res, 404, "no release published yet");
      const b = readJSON(F.downloadsBeta, null);
      return send(res, 200, {version: dl.version, date: dl.date, file: dl.file, size: dl.size, sha256: dl.sha256,
                             beta: b && isBeta(b.version) ? {version: b.version, date: b.date, file: b.file, size: b.size, sha256: b.sha256} : null});
    }
    // Session code registry: every app's session code is registered (as a fingerprint - the code itself never
    // reaches this server, it's the key to the encrypted dashboard). A code someone else is using can't be
    // registered again until they release it or it goes unused for 30 days.
    if ((route === "/api/session/claim" || route === "/api/session/release") && req.method === "POST") {
      const ip = clientIp(req);
      if (claimThrottled(ip)) return sendErr(res, 429, "too many requests, wait a few minutes");
      const b = await readJsonBody(req).catch(() => ({}));
      const fp = String(b.fp || ""), owner = String(b.owner || "");
      if (!/^[a-f0-9]{64}$/.test(fp) || !/^[a-f0-9]{64}$/.test(owner)) return sendErr(res, 400, "bad request");
      const o = sha256("owner|" + owner);                    // stored hashed again
      const e = sessionCodes[fp];
      const fresh = e && now() - e.seen < SESSION_CODE_TTL;
      if (route === "/api/session/release") {
        if (e && e.owner === o) { delete sessionCodes[fp]; sessionCodesDirty = true; }
        return send(res, 200, {ok: true});
      }
      if (fresh && e.owner !== o) { claimFailed(ip); return sendErr(res, 409, "taken"); }
      if (!e && Object.keys(sessionCodes).length >= 200000) return sendErr(res, 503, "registry full");
      sessionCodes[fp] = {owner: o, seen: now()}; sessionCodesDirty = true;
      return send(res, 200, {ok: true});
    }
    // All-time stats per session code, stored ENCRYPTED with that code (the server can't read them; the
    // dashboard decrypts them in your browser). Only the code's owner (the app that registered it) can write.
    const sm = route.match(/^\/api\/(stats|memory)\/(get|put|delete)$/);
    if (sm) {
      const kind = sm[1], action = sm[2];
      const ip = clientIp(req);
      if (claimThrottled(ip)) return sendErr(res, 429, "too many requests, wait a few minutes");
      const isGet = action === "get" && req.method === "GET";
      const b = isGet ? {fp: url.searchParams.get("fp")} : await readJsonBody(req).catch(() => ({}));
      const fp = String(b.fp || "");
      if (!/^[a-f0-9]{64}$/.test(fp)) return sendErr(res, 400, "bad request");
      if (isGet) {
        const blob = await store.get(kind, fp);
        return blob ? send(res, 200, {blob}) : sendErr(res, 404, "nothing saved yet");
      }
      if (req.method !== "POST") return sendErr(res, 405, "method not allowed");
      const owner = String(b.owner || "");
      if (!/^[a-f0-9]{64}$/.test(owner)) return sendErr(res, 400, "bad request");
      const o = sha256("owner|" + owner);
      const e = sessionCodes[fp];
      if (e && e.owner !== o && now() - e.seen < SESSION_CODE_TTL) { claimFailed(ip); return sendErr(res, 403, "not your code"); }
      if (action === "delete") { await store.del(kind, fp); return send(res, 200, {ok: true}); }
      const blob = String(b.blob || "");
      const max = kind === "memory" ? 180000 : 131072;
      if (blob.length > max + 8 || !/^hc1\.[A-Za-z0-9+/=]{20,}$/.test(blob)) return sendErr(res, 400, "bad data");
      sessionCodes[fp] = {owner: o, seen: now()}; sessionCodesDirty = true;   // using it keeps the code reserved
      await store.put(kind, fp, blob);
      return send(res, 200, {ok: true});
    }
    // Live session: the app sends its latest ENCRYPTED session snapshot every few seconds; the dashboard reads it
    // from here (same website - no third-party relay needed). Kept in memory only, for 12 hours.
    if (route === "/api/live/put" && req.method === "POST") {
      const b = await readJsonBody(req).catch(() => ({}));
      const fp = String(b.fp || ""), owner = String(b.owner || ""), blob = String(b.blob || "");
      const slot = b.slot === "stats" ? "stats" : "live";        // stats: your all-time statistics, sent after each catch
      if (!/^[a-f0-9]{64}$/.test(fp) || !/^[a-f0-9]{64}$/.test(owner)) return sendErr(res, 400, "bad request");
      const max = slot === "stats" ? 120000 : 24000;
      if (blob.length > max || !/^hc1\.[A-Za-z0-9+/=]{20,}$/.test(blob)) return sendErr(res, 400, "bad data");
      const o = sha256("owner|" + owner);
      const e = sessionCodes[fp];
      if (e && e.owner !== o && now() - e.seen < SESSION_CODE_TTL) { claimFailed(clientIp(req)); return sendErr(res, 403, "not your code"); }
      const store_ = slot === "stats" ? liveStats : liveStore;
      const prev = store_.get(fp);
      if (prev && now() - prev.t < (slot === "stats" ? 2500 : 900)) return sendErr(res, 429, "too fast");
      if (!prev && store_.size >= 5000) return sendErr(res, 503, "busy");
      store_.set(fp, {blob, t: now()});
      if (!e) { sessionCodes[fp] = {owner: o, seen: now()}; sessionCodesDirty = true; }
      return send(res, 200, {ok: true, t: now()});
    }
    if (route === "/api/live/get" && req.method === "GET") {
      const fp = String(url.searchParams.get("fp") || "");
      if (!/^[a-f0-9]{64}$/.test(fp)) return sendErr(res, 400, "bad request");
      const since = Number(url.searchParams.get("since") || 0);
      const e = (url.searchParams.get("slot") === "stats" ? liveStats : liveStore).get(fp);
      if (!e || now() - e.t > LIVE_TTL) return send(res, 200, {t: 0});
      if (since && e.t <= since) return send(res, 200, {t: e.t, same: true});
      return send(res, 200, {t: e.t, blob: e.blob, age: now() - e.t});
    }
    if (route === "/api/ping" && req.method === "POST") {
      const b = await readJsonBody(req).catch(() => ({}));
      const v = VERSION_RE.test(b.v) || BETA_RE.test(b.v) ? b.v : "other";
      const sid = /^[a-f0-9]{16,64}$/.test(b.s || "") ? b.s : null;
      const d = day();
      if (b.e === "start") { d.starts += 1; stats.versions[v] = (stats.versions[v] || 0) + 1; }
      if (sid) { if (!active.has(sid)) d.sessions += 1; active.set(sid, {v, t: now()}); }
      if (b.e === "end" && sid) active.delete(sid);
      statsDirty = true;
      return send(res, 204, "");
    }
    if (req.method !== "GET" && req.method !== "HEAD") return sendErr(res, 405, "method not allowed");

    // maintenance: public pages show the maintenance page; app update offers are paused
    if (site.maintenance.on && MAINT_PAGES.has(route)) return send(res, 503, maintenancePage(), "text/html; charset=utf-8", {"Retry-After": "600"});

    if (route === "/downloads.json") {
      const dl = effective("downloads").obj;
      if (!dl) return sendErr(res, 404, "not found");
      if (String(req.headers["user-agent"] || "").startsWith("hc-driver-updater")) { day().checks += 1; statsDirty = true; }
      return send(res, 200, site.maintenance.on ? {...dl, paused: true} : dl, undefined, NO_STORE);
    }
    if (route === "/downloads_beta.json") {                   // the Beta channel (vB apps only ask here)
      const dl = readJSON(F.downloadsBeta, null);
      if (!dl) return sendErr(res, 404, "no beta published");
      if (String(req.headers["user-agent"] || "").startsWith("ch-fishing-beta-updater")) { day().checks += 1; statsDirty = true; }
      return send(res, 200, site.maintenance.on ? {...dl, paused: true} : dl, undefined, NO_STORE);
    }
    if (route === "/changelog.json") { const c = effective("changelog").obj; return c ? send(res, 200, c, undefined, NO_STORE) : sendErr(res, 404, "not found"); }

    const dm = route.match(/^\/downloads\/(CH_Fishing_mac\.zip|CH_Fishing\.dmg|CH_Trucking_mac\.zip|CH_Trucking\.dmg|CH_Fishing_Beta_mac\.zip|CH_Fishing_Beta\.dmg)$/);
    if (dm) {
      // gated: a browser needs an unlocked access code; the installed app sends its update key
      if (!dlAccess(req) && !updateKeyOk(req)) return sendErr(res, 403, "access code required");
      const fromData = path.join(DATA, "downloads", dm[1]);
      const eff = effective("downloads");
      const file = dm[1].includes("_Beta") ? fromData
        : eff.from === "data" && fs.existsSync(fromData) ? fromData : path.join(SITE, "downloads", dm[1]);
      if (req.method === "GET") { day().downloads += 1; stats.totals.downloads += 1; statsDirty = true; }
      return serveFile(req, res, file, {"Content-Disposition": `attachment; filename="${dm[1]}"`});
    }
    if (PUBLIC.has(route)) {
      if (route === "/" || route === "/index.html" || route === "/download.html") { day().views += 1; statsDirty = true; }
      return serveFile(req, res, path.join(SITE, PUBLIC.get(route)), route === "/admin" ? {"X-Robots-Tag": "noindex, nofollow"} : {});
    }
    return sendErr(res, 404, "not found");
  } catch (e) {
    if (!res.headersSent) sendErr(res, e.status || 500, e.status ? e.message : "server error");
    else res.destroy();
  }
});
server.headersTimeout = 20000;
server.requestTimeout = 10 * 60 * 1000;                     // big uploads
const HOST = process.env.HOST || "0.0.0.0";                   // 127.0.0.1 if cloudflared runs on the same machine
server.listen(PORT, HOST, () => console.log(`CH Fishing site running on port ${PORT}${DEV ? " (DEV: http cookies)" : ""}`));
process.on("SIGTERM", async () => { await writeJSON(F.stats, stats).catch(() => {}); process.exit(0); });
