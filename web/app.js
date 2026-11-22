// CH Fishing dashboard. No tracking, no analytics, no third-party requests except the relay.
// Data from the relay is end-to-end encrypted (AES-256-GCM, key = PBKDF2 of the session code)
// and is validated and escaped before it is shown.
(() => {
"use strict";
const $ = id => document.getElementById(id);
const WEB_VERSION = "Web.1.3.03";
const STAGE = "Alpha";                    // release stage shown next to versions (versions themselves stay plain)
const RELAY = String((window.HC_CONFIG || {}).relay || "https://ntfy.sh").replace(/\/+$/, "");
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const enc = new TextEncoder();

// ---------------------------------------------------------------- helpers
const norm = c => [...String(c).toUpperCase()].filter(ch => ALPHABET.includes(ch)).join("").slice(0, 10);
const fmtCode = c => { const n = norm(c); return n.length > 5 ? n.slice(0, 5) + "-" + n.slice(5) : n; };
const num = (v, d = 0) => { const n = Number(v); return Number.isFinite(n) ? n : d; };
const money = v => "$" + Math.round(num(v)).toLocaleString();
const hhmm = t => new Date(num(t) * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
const esc = s => String(s ?? "").slice(0, 200).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const store = {
  get(k){ try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v){ try { localStorage.setItem(k, v); } catch (e) {} },
  del(k){ try { localStorage.removeItem(k); } catch (e) {} }
};
const hasCrypto = !!(window.crypto && crypto.subtle);

async function sha24(label, code) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode(label + "|" + norm(code)));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 24);
}
async function deriveKey(code) {
  const base = await crypto.subtle.importKey("raw", enc.encode(norm(code)), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({name: "PBKDF2", hash: "SHA-256", salt: enc.encode("hc-driver-v1"), iterations: 150000},
    base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
}
async function decrypt(key, text) {
  if (typeof text !== "string" || !text.startsWith("hc1.") || text.length > 60000) throw new Error("bad");
  const raw = Uint8Array.from(atob(text.slice(4)), c => c.charCodeAt(0));
  const pt = await crypto.subtle.decrypt({name: "AES-GCM", iv: raw.slice(0, 12), additionalData: enc.encode("hc1")}, key, raw.slice(12));
  return JSON.parse(new TextDecoder().decode(pt));
}

// strict shape check: anything unexpected is dropped
function validate(st) {
  if (!st || typeof st !== "object" || st.v !== 1) return null;
  const s = st.summary || {}, lv = st.live || {};
  const offer = lv.offer && typeof lv.offer === "object" ? {price: num(lv.offer.price), distance: num(lv.offer.distance), unit: String(lv.offer.unit || "").slice(0, 10)} : null;
  const app = typeof st.app === "string" && /^vA\d{1,3}\.\d{1,3}\.\d{2}$/.test(st.app) ? st.app : null;
  return {
    app,
    ended: !!st.ended,
    summary: {earned: num(s.earned), per_hour: num(s.per_hour), trips: num(s.trips), minutes: num(s.minutes), distance: num(s.distance)},
    live: {state: String(lv.state || "").slice(0, 40), detail: String(lv.detail || "").slice(0, 120),
           load: lv.load == null ? null : Math.min(1, Math.max(0, num(lv.load))),
           fuel: lv.fuel == null ? null : Math.min(1, Math.max(0, num(lv.fuel))),
           speed: lv.speed == null ? null : num(lv.speed), offer,
           caught: num(lv.caught), escaped: num(lv.escaped), dropped: num(lv.dropped), per_hour: num(lv.per_hour),
           last_fish: String(lv.last_fish || "").slice(0, 60), inv_used: lv.inv_used == null ? null : num(lv.inv_used),
           inv_total: lv.inv_total == null ? null : num(lv.inv_total),
           tension: lv.tension == null ? null : Math.min(1, Math.max(0, num(lv.tension))),
           progress: lv.progress == null ? null : Math.min(1, Math.max(0, num(lv.progress)))},
    catches: (Array.isArray(st.catches) ? st.catches : []).slice(-30).map(c => ({t: num(c.t), name: String(c.name || "").slice(0, 60),
           kept: c.kept === true ? true : c.kept === false ? false : null})),
    trips: (Array.isArray(st.trips) ? st.trips : []).slice(-30).map(t => ({end: num(t.end), minutes: num(t.minutes),
           earned: t.earned == null ? null : num(t.earned), distance: t.distance == null ? null : num(t.distance), unit: String(t.unit || "").slice(0, 10)})),
    events: (Array.isArray(st.events) ? st.events : []).slice(-20).map(e => ({t: num(e.t), title: String(e.title || "").slice(0, 40), message: String(e.message || "").slice(0, 140)}))
  };
}

// ---------------------------------------------------------------- state
let code = null, es = null, pollT = null, lastSeen = 0, lastEventT = 0, notifyOn = false, key = null;

function setConn(text, ok) { $("conn").textContent = text; $("dot").className = "dot " + (ok === true ? "on" : ok === false ? "off" : ""); }

function render(raw) {
  const st = validate(raw);
  if (!st) return;
  lastSeen = Date.now();
  const s = st.summary, lv = st.live;
  $("caught").textContent = String(Math.round(lv.caught));
  $("perHour").textContent = String(Math.round(lv.per_hour));
  $("escaped").textContent = String(Math.round(lv.escaped));
  $("dropped").textContent = String(Math.round(lv.dropped));
  const m = Math.round(s.minutes);
  $("mins").textContent = m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m";
  $("state").textContent = st.ended ? "Session paused" : (lv.state || "Idle");
  $("detail").textContent = st.ended ? "Start fishing in the Mac app - your code stays the same." : lv.detail;
  const pct = v => v == null ? "–" : Math.round(v * 100) + "%";
  $("progBar").style.width = lv.progress == null ? "0" : pct(lv.progress); $("progPct").textContent = pct(lv.progress);
  $("tensBar").style.width = lv.tension == null ? "0" : pct(lv.tension); $("tensPct").textContent = pct(lv.tension);
  $("tensWrap").classList.toggle("low", lv.tension != null && lv.tension > 0.8);
  $("lastFish").textContent = lv.last_fish ? "Last catch: " + lv.last_fish : "";
  $("invLine").textContent = lv.inv_used != null && lv.inv_total ? `Inventory: ${lv.inv_used}/${lv.inv_total} units` : "";
  const cs = st.catches.slice().reverse();
  $("noCatches").classList.toggle("hide", cs.length > 0);
  $("catchRows").innerHTML = cs.map(c => `<tr><td>${esc(hhmm(c.t))}</td><td>${esc(c.name)}</td><td class="r">${c.kept === true ? "Kept" : c.kept === false ? "Dropped" : "–"}</td></tr>`).join("");
  const ev = st.events.slice().reverse();
  $("feed").innerHTML = ev.length ? ev.map(e => `<li><time>${esc(hhmm(e.t))}</time><div><b>${esc(e.title)}</b><br><span class="dim">${esc(e.message)}</span></div></li>`).join("") : '<li class="empty">Nothing yet.</li>';
  for (const e of st.events) {
    if (e.t > lastEventT) {
      if (lastEventT && notifyOn) try { new Notification("CH Fishing: " + e.title, {body: e.message}); } catch (x) {}
      lastEventT = e.t;
    }
  }
  if (st.ended) setConn("Ended", false);
  showAppVersion(st.app);
}

// ---------------------------------------------------------------- versions & changelog
let changelog = {app: [], web: []};
const verParts = v => (String(v).match(/\d+/g) || []).map(Number);
const newer = (a, b) => { const x = verParts(a), y = verParts(b); for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; };

function releasesHTML(list, openFirst) {
  return list.map((r, i) => `<details class="release"${openFirst && i === 0 ? " open" : ""}><summary><span class="v">${esc(r.version)}</span><span class="stage">${esc(STAGE)}</span><span class="d">${esc(r.date)} · ${esc(r.title)}</span></summary><ul>${(r.changes || []).map(c => `<li>${esc(c)}</li>`).join("")}</ul></details>`).join("");
}
function renderChangelog() {
  const appList = changelog.app, webList = changelog.web;
  const latest = appList[0] ? appList[0].version : "–";
  $("appVerFoot").innerHTML = `Latest app: ${esc(latest)} <span class="stage">${esc(STAGE)}</span>`;
  $("changelogDash").innerHTML = appList.length ? releasesHTML(appList, true) : '<p class="dim small">No releases yet.</p>';
  $("changelogWeb").innerHTML = webList.length ? releasesHTML(webList, true) : '<p class="dim small">No releases yet.</p>';
  $("webTag").textContent = WEB_VERSION + " " + STAGE;
  showAppVersion(lastAppVersion);
}
let lastAppVersion = null;
function showAppVersion(v) {
  lastAppVersion = v || lastAppVersion;
  const latest = changelog.app[0] && changelog.app[0].version;
  const tag = $("appTag"), st = $("appStatus");
  if (!lastAppVersion) { tag.textContent = latest ? "Latest " + latest : ""; tag.className = "tag"; st.textContent = ""; return; }
  if (latest && newer(latest, lastAppVersion)) {
    tag.textContent = "Update available"; tag.className = "tag warn";
    st.textContent = `Your Mac app is ${lastAppVersion}. ${latest} is available.`;
  } else {
    tag.textContent = lastAppVersion + " " + STAGE; tag.className = "tag";
    st.textContent = `Your Mac app is up to date (${lastAppVersion}).`;
  }
}
function validRelease(r) {
  return r && typeof r === "object" && typeof r.version === "string" ? {
    version: r.version.slice(0, 20), date: String(r.date || "").slice(0, 20), title: String(r.title || "").slice(0, 60),
    changes: (Array.isArray(r.changes) ? r.changes : []).slice(0, 40).map(c => String(c).slice(0, 300))
  } : null;
}
async function loadChangelog() {
  try {
    const r = await fetch("changelog.json", {cache: "no-cache", credentials: "omit"});
    const j = await r.json();
    changelog = {app: (j.app || []).map(validRelease).filter(Boolean).slice(0, 50),
                 web: (j.web || []).map(validRelease).filter(Boolean).slice(0, 50)};
  } catch (x) { changelog = {app: [], web: []}; }
  renderChangelog();
}
$("webVer").innerHTML = `${esc(WEB_VERSION)} <span class="stage">${esc(STAGE)}</span>`;
loadChangelog();

$("webVer").innerHTML = `${esc(WEB_VERSION)} <span class="stage">${esc(STAGE)}</span>`;
loadChangelog();

// ---------------------------------------------------------------- data sources
async function connectRelay() {
  if (!hasCrypto) { setConn("Needs HTTPS for remote mode", false); return; }
  if (es) es.close();
  setConn("Connecting…");
  key = await deriveKey(code);
  const topic = "hcd-" + await sha24("data", code);
  es = new EventSource(`${RELAY}/${topic}/sse?since=12h`);
  es.onopen = () => { if (!lastSeen) setConn("Connected - waiting for the app…"); };
  es.onerror = () => { if (Date.now() - lastSeen > 30000) setConn("Reconnecting…", false); };
  es.onmessage = async ev => {
    try {
      const m = JSON.parse(ev.data);
      if (m.event === "message") render(await decrypt(key, m.message));
    } catch (x) { /* not ours or tampered: ignore */ }
  };
}

// Live session through this website (the app sends it here every few seconds, encrypted with your code)
let liveT = null, liveSince = 0, liveFp = null, waitT = null;
async function codeFp(c) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode("chcode|" + norm(c)));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("");
}
async function pollLive() {
  if (!liveFp || !key) return;
  try {
    const r = await fetch(`api/live/get?fp=${liveFp}&since=${liveSince}`, {cache: "no-store", credentials: "omit"});
    if (!r.ok) return;
    const j = await r.json();
    if (j.blob) {
      liveSince = j.t;
      const st = await decrypt(key, j.blob);
      render(st);
      if (!st.ended) setConn(j.age > 90000 ? "Last update " + Math.round(j.age / 60000) + " min ago" : "Live", j.age <= 90000);
    } else if (j.t && Date.now() - j.t > 90000 && Date.now() - lastSeen > 90000) {
      setConn("No update from the app for " + Math.round((Date.now() - j.t) / 60000) + " min", false);
    }
  } catch (x) { /* offline for a moment, or not our data: try again next time */ }
}
function startLive() {
  clearInterval(liveT); clearTimeout(waitT);
  liveSince = 0; lastSeen = 0;
  pollLive(); liveT = setInterval(pollLive, 2500);
  waitT = setTimeout(() => {
    if (!lastSeen) setConn("No data from the app yet - is CH Fishing open with this code? (Session page in the app)", false);
  }, 20000);
}

async function tryLocal() {
  // When this page is served by the CH Fishing app on your Mac (home Wi-Fi), read it directly.
  try {
    const r = await fetch("api/state?code=" + encodeURIComponent(norm(code)), {cache: "no-store", credentials: "omit"});
    if (!r.ok) return false;
    render(await r.json()); setConn("Live (Wi-Fi)", true); return true;
  } catch (x) { return false; }
}

// ---------------------------------------------------------------- all-time stats (saved for your code, encrypted)
// Rare fish & big catches: how often, and when the next one is likely (worked out in the app, sent encrypted)
function renderRare(life) {
  const rows = Array.isArray(life.rare) ? life.rare.slice(0, 12) : [];
  const meta = life.rare_meta && typeof life.rare_meta === "object" ? life.rare_meta : {};
  $("noRare").classList.toggle("hide", rows.length > 0 && num(meta.logged) > 0);
  const ago = t => {
    if (!t) return "–";
    const m = (Date.now() / 1000 - num(t)) / 60;
    return m < 1 ? "just now" : m < 90 ? `${Math.round(m)} min ago` : m < 2880 ? `${(m / 60).toFixed(1)} h ago`
      : new Date(num(t) * 1000).toLocaleDateString([], {month: "short", day: "numeric"});
  };
  const when = (n, mins) => n == null ? "–" : `${num(n)} catches` + (mins == null ? "" : ` · ${Math.round(num(mins))} min`);
  const clock = t => t ? new Date(num(t) * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : "";
  $("rareCards").innerHTML = rows.map(g => {
    const p = g.p == null ? null : num(g.p);
    const chance = p == null ? (g.rarer_than ? `&lt; 1 in ${num(g.rarer_than)} <small>none yet</small>` : "–")
      : `${(p * 100).toFixed(1)}% <small>per catch${g.confidence === "low" ? " (rough)" : ""}</small>`;
    const hours = Array.isArray(g.best_hours) && g.best_hours.length
      ? g.best_hours.map(h => String(num(h)).padStart(2, "0") + ":00").join(", ") : "";
    const eta = g.eta_t && num(g.eta_t) * 1000 > Date.now() ? ` (~${clock(g.eta_t)})` : "";
    return `<div class="rare${p != null && p >= 0.1 ? " hot" : ""}">
      <div class="top"><span class="name">${esc(String(g.group || "").slice(0, 30))}</span>
        <span class="cnt">${num(g.count)} caught</span></div>
      <div class="chance">${chance}</div>
      ${p == null ? "" : `<div class="line">Likely by <b>${when(g.n50, g.min50)}</b>${esc(eta)}</div>
      <div class="line">Almost sure by <b>${when(g.n90, g.min90)}</b></div>`}
      <div class="line">Last one <b>${ago(g.last_t)}</b>${g.since_n == null ? "" : ` · ${num(g.since_n)} catches ago`}</div>
      ${hours ? `<div class="line">Best hours <b>${esc(hours)}</b></div>` : ""}
    </div>`;
  }).join("");
  $("rareWhen").textContent = meta.generated ? "worked out " + ago(meta.generated) : "";
  $("rareNote").textContent = rows.length ? "Likely by = 50% chance by then, almost sure by = 90%"
    + (meta.pace ? `, in minutes at your recent pace (${num(meta.pace).toFixed(1)} fish a minute)` : "")
    + ". Every catch is a fresh roll - a long wait doesn't make one due." : "";
}

async function loadLife() {
  if (!code || !hasCrypto) return;
  try {
    const d = await crypto.subtle.digest("SHA-256", enc.encode("chcode|" + norm(code)));
    const fp = [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("");
    const r = await fetch("api/stats/get?fp=" + fp, {cache: "no-store", credentials: "omit"});
    if (!r.ok) return;
    const j = await r.json();
    const k = key || await deriveKey(code);
    const life = await decrypt(k, j.blob);
    if (!life || life.v !== 1) return;
    const L = life.life || {};
    const secs = num(L.seconds), h = Math.floor(secs / 3600), mm = Math.round((secs % 3600) / 60);
    $("lifeFish").textContent = String(Math.round(num(L.caught)));
    $("lifeTime").textContent = h ? `${h}h ${mm}m` : `${mm}m`;
    $("lifeSessions").textContent = String((Array.isArray(L.sessions) ? L.sessions : []).length);
    const raw = Object.entries(life.species && typeof life.species === "object" ? life.species : {})
      .map(([n, v]) => ({n: String(n).slice(0, 60), c: num(v && v.n), b: v && v.best != null ? num(v.best) : null}));
    const total = raw.reduce((a, x) => a + x.c, 0);
    const chances = {};
    (Array.isArray(life.chances) ? life.chances : []).forEach(f => { if (f && f.species) chances[String(f.species).slice(0, 60)] = f; });
    const sp = raw.map(x => {
      const f = chances[x.n];
      const share = total ? x.c / total : 0;
      const now = f && f.now != null ? num(f.now) : share;      // older app versions: all-time share only
      return {...x, share, now};
    }).sort((a, b) => b.now - a.now || b.c - a.c).slice(0, 40);
    const pct = v => (v * 100).toFixed(v > 0 && v < 0.01 ? 2 : 1) + "%";
    $("noLife").classList.toggle("hide", sp.length > 0 || num(L.caught) > 0);
    $("speciesRows").innerHTML = sp.map(x => `<tr><td>${esc(x.n)}</td><td class="r">${x.c}</td><td class="r"><b>${pct(x.now)}</b></td><td class="r">${x.now > 0 ? Math.round(1 / x.now).toLocaleString() : "–"}</td><td class="r">${pct(x.share)}</td><td class="r">${x.b == null ? "–" : esc(x.b + " lb")}</td></tr>`).join("");
    $("chanceNote").textContent = sp.length ? `From ${total} catches. Chance next = how likely your next catch is that fish; recent catches count most`
      + (total < 40 ? " (still rough - it sharpens as you fish)" : "") + "." : "";
    renderRare(life);
  } catch (x) { /* no stats yet, or not readable */ }
}
setInterval(() => { if (code) loadLife(); }, 120000);

async function open(c) {
  code = fmtCode(c);
  if ($("remember").checked) store.set("hc_code", code); else store.del("hc_code");
  $("codeOut").textContent = code;
  $("join").classList.add("hide"); $("dash").classList.remove("hide");
  if (hasCrypto) {
    const pt = "hcp-" + await sha24("push", code);
    $("topicOut").textContent = pt;
    $("ntfyLink").href = `${RELAY}/${pt}`;
  } else {
    $("topicOut").textContent = "Shown in the Mac app";
    $("ntfyLink").classList.add("hide");
  }
  if (hasCrypto && !key) key = await deriveKey(code);
  loadLife();
  if (hasCrypto) { liveFp = await codeFp(code); startLive(); }
  if (await tryLocal()) {
    clearInterval(pollT);
    pollT = setInterval(async () => { if (!(await tryLocal())) { clearInterval(pollT); connectRelay(); } }, 3000);
  } else connectRelay();
}

// ---------------------------------------------------------------- UI
$("codeIn").addEventListener("input", e => { e.target.value = fmtCode(e.target.value); });
$("joinForm").addEventListener("submit", e => {
  e.preventDefault();
  const c = fmtCode($("codeIn").value);
  if (norm(c).length !== 10) { $("joinErr").textContent = "Codes look like K7P3Q-X9MRT."; return; }
  $("joinErr").textContent = ""; open(c);
});
$("leave").addEventListener("click", () => {
  if (es) es.close(); clearInterval(pollT); clearInterval(liveT); clearTimeout(waitT); code = key = liveFp = null; store.del("hc_code");
  $("dash").classList.add("hide"); $("join").classList.remove("hide");
});
$("notifyBtn").addEventListener("click", async () => {
  if (!("Notification" in window)) { $("notifyMsg").textContent = "This browser can't show page alerts. On iPhone, add this page to your Home Screen first, or use the ntfy app."; return; }
  try { notifyOn = (await Notification.requestPermission()) === "granted"; $("notifyMsg").textContent = notifyOn ? "On — alerts show while this page is open." : "Alerts are blocked in browser settings."; }
  catch (x) { $("notifyMsg").textContent = "Couldn't turn on alerts here; use the ntfy app."; }
});
setInterval(() => { if (code && lastSeen && Date.now() - lastSeen > 60000) setConn("No update for " + Math.round((Date.now() - lastSeen) / 60000) + " min", false); }, 15000);

// start: ?code=… from the Mac's QR code (removed from the address bar right away), or a remembered code
const q = new URLSearchParams(location.search).get("code");
if (q) { history.replaceState(null, "", location.pathname); open(q); }
else { const last = store.get("hc_code"); if (last) { $("codeIn").value = fmtCode(last); $("remember").checked = true; } }

// home page download card: show the latest version (the download itself needs an access code)
(async () => {
  try {
    const r = await fetch("downloads.json", {cache: "no-cache", credentials: "omit"});
    const d = await r.json();
    const v = typeof d.version === "string" && /^vA\d{1,3}\.\d{1,3}\.\d{2}$/.test(d.version) ? d.version : null;
    if (v) { $("homeDl").textContent = "Get " + v; $("homeDlInfo").textContent = "Access code required · macOS 11 or later"; }
  } catch (x) { /* keep the default text */ }
  // install steps link: only for people who have unlocked downloads with an access code (guests don't see it)
  try {
    const a = await fetch("api/download/info", {cache: "no-store", credentials: "same-origin"});
    if (a.ok) $("homeSteps").classList.remove("hide");
  } catch (x) { /* stays hidden */ }
})();

// announcement from the site's admin (only when hosted with the CH Fishing server; ignored on static hosts)
(async () => {
  try {
    const r = await fetch("api/status", {cache: "no-store", credentials: "omit"});
    if (!r.ok) return;
    const st = await r.json();
    const a = st && st.announcement;
    if (a && typeof a.text === "string" && a.text) {
      const el = document.getElementById("announce");
      el.textContent = a.text.slice(0, 280);
      el.className = "announce" + (a.level === "warning" ? " warning" : "");
    }
  } catch (x) {}
})();
})();
