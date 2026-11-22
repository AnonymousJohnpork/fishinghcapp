// CH Trucking dashboard. No tracking, no analytics, no third-party requests except the relay.
// Data from the relay is end-to-end encrypted (AES-256-GCM, key = PBKDF2 of the session code)
// and is validated and escaped before it is shown.
(() => {
"use strict";
const $ = id => document.getElementById(id);
const WEB_VERSION = "Web.1.1.06";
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
           speed: lv.speed == null ? null : num(lv.speed), offer},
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
  $("earned").textContent = money(s.earned);
  $("perHour").textContent = money(s.per_hour);
  $("trips").textContent = String(Math.round(s.trips));
  const m = Math.round(s.minutes);
  $("mins").textContent = m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m";
  $("dist").textContent = s.distance.toFixed(1);
  $("state").textContent = st.ended ? "Session ended" : (lv.state || "Idle");
  $("detail").textContent = st.ended ? "Start a new session in the Mac app to get a new code." : ((lv.speed != null ? lv.speed + " mph · " : "") + lv.detail);
  const pct = v => v == null ? "–" : Math.round(v * 100) + "%";
  $("loadBar").style.width = lv.load == null ? "0" : pct(lv.load); $("loadPct").textContent = pct(lv.load);
  $("fuelBar").style.width = lv.fuel == null ? "0" : pct(lv.fuel); $("fuelPct").textContent = pct(lv.fuel);
  $("fuelWrap").classList.toggle("low", lv.fuel != null && lv.fuel < 0.2);
  $("offer").textContent = lv.offer ? `Current contract: ${money(lv.offer.price)} · ${lv.offer.distance} ${lv.offer.unit}` : "";
  const trips = st.trips.slice().reverse();
  $("noTrips").classList.toggle("hide", trips.length > 0);
  $("tripRows").innerHTML = trips.map(t => `<tr><td>${esc(hhmm(t.end))}</td><td>${t.distance != null ? esc(t.distance + " " + t.unit) : "–"}</td><td class="r">${Math.round(t.minutes)}</td><td class="r">${t.earned == null ? "–" : esc(money(t.earned))}</td></tr>`).join("");
  const ev = st.events.slice().reverse();
  $("feed").innerHTML = ev.length ? ev.map(e => `<li><time>${esc(hhmm(e.t))}</time><div><b>${esc(e.title)}</b><br><span class="dim">${esc(e.message)}</span></div></li>`).join("") : '<li class="empty">Nothing yet.</li>';
  for (const e of st.events) {
    if (e.t > lastEventT) {
      if (lastEventT && notifyOn) try { new Notification("CH Trucking: " + e.title, {body: e.message}); } catch (x) {}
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
  const body = (appList.length ? releasesHTML(appList, true) : '<p class="dim small">No releases yet.</p>') +
    (webList.length ? `<p class="cl-sub">Website</p>${releasesHTML(webList, false)}` : "");
  $("changelogDash").innerHTML = body;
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
  es.onopen = () => setConn("Live", true);
  es.onerror = () => setConn("Reconnecting…", false);
  es.onmessage = async ev => {
    try {
      const m = JSON.parse(ev.data);
      if (m.event === "message") render(await decrypt(key, m.message));
    } catch (x) { /* not ours or tampered: ignore */ }
  };
}

async function tryLocal() {
  // When this page is served by the CH Trucking app on your Mac (home Wi-Fi), read it directly.
  try {
    const r = await fetch("api/state?code=" + encodeURIComponent(norm(code)), {cache: "no-store", credentials: "omit"});
    if (!r.ok) return false;
    render(await r.json()); setConn("Live (Wi-Fi)", true); return true;
  } catch (x) { return false; }
}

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
  if (es) es.close(); clearInterval(pollT); code = key = null; store.del("hc_code");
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
})();

// announcement from the site's admin (only when hosted with the CH Trucking server; ignored on static hosts)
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
