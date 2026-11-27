// CH Stats dashboard. No tracking, no analytics, no third-party requests (the relay is only a fallback).
// Everything the app sends is end-to-end encrypted (AES-256-GCM, key = PBKDF2 of the session code) and is
// validated and escaped before it's shown. Built to stay light: no libraries, charts drawn only when visible
// and changed, polling slows down while the tab is in the background, lists only rebuilt when they change.
(() => {
"use strict";
const $ = id => document.getElementById(id);
const WEB_VERSION = "Web.1.3.05";
const STAGE = "Alpha";
const RELAY = String((window.HC_CONFIG || {}).relay || "https://ntfy.sh").replace(/\/+$/, "");
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const enc = new TextEncoder();

// ---------------------------------------------------------------- helpers
const norm = c => [...String(c).toUpperCase()].filter(ch => ALPHABET.includes(ch)).join("").slice(0, 10);
const fmtCode = c => { const n = norm(c); return n.length > 5 ? n.slice(0, 5) + "-" + n.slice(5) : n; };
const num = (v, d = 0) => { const n = Number(v); return Number.isFinite(n) ? n : d; };
const clamp01 = v => v == null ? null : Math.min(1, Math.max(0, num(v)));
const str = (v, n) => String(v ?? "").slice(0, n);
const esc = s => String(s ?? "").slice(0, 200).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const hhmm = t => new Date(num(t) * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
const pct = (v, d = 0) => v == null ? "–" : (v * 100).toFixed(d) + "%";
const dur = m => { m = Math.round(num(m)); return m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m"; };
const lbs = v => v == null ? "–" : (v >= 100 ? Math.round(v) : +num(v).toFixed(1)) + " lb";
// estimated time to the next one: 50% chance within this many minutes of fishing (or catches)
const eta = (n50, min50) => min50 != null ? (min50 < 90 ? "~" + Math.max(1, Math.round(min50)) + " min" : "~" + (min50 / 60).toFixed(1) + " h")
  : n50 != null ? "~" + n50 + " catches" : "–";
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
  del(k) { try { localStorage.removeItem(k); } catch (e) {} }
};
const hasCrypto = !!(window.crypto && crypto.subtle);
const shown = new Map();                          // only touch the page when a value really changed
function setText(id, v) { v = String(v); if (shown.get(id) !== v) { shown.set(id, v); const el = $(id); if (el) el.textContent = v; } }
function setHTML(id, sig, html) { if (shown.get(id) !== sig) { shown.set(id, sig); $(id).innerHTML = html; } }
const RAR = {Common: "#8a93a2", Uncommon: "#3ecf8e", Rare: "#4ea1ff", Epic: "#a78bfa", Legendary: "#f5a524",
             Mythic: "#f472b6", Exotic: "#facc15", Other: "#4b5260"};
const RAR_ORDER = Object.keys(RAR);

// ---------------------------------------------------------------- crypto
async function sha24(label, c) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode(label + "|" + norm(c)));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 24);
}
async function codeFp(c) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode("chcode|" + norm(c)));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("");
}
async function deriveKey(c) {
  const base = await crypto.subtle.importKey("raw", enc.encode(norm(c)), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({name: "PBKDF2", hash: "SHA-256", salt: enc.encode("hc-driver-v1"), iterations: 150000},
    base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
}
async function decrypt(k, text, max = 60000) {
  if (typeof text !== "string" || !text.startsWith("hc1.") || text.length > max) throw new Error("bad");
  const raw = Uint8Array.from(atob(text.slice(4)), c => c.charCodeAt(0));
  const pt = await crypto.subtle.decrypt({name: "AES-GCM", iv: raw.slice(0, 12), additionalData: enc.encode("hc1")}, k, raw.slice(12));
  return JSON.parse(new TextDecoder().decode(pt));
}

// ---------------------------------------------------------------- strict shape checks (anything unexpected is dropped)
const numMap = (o, n) => Object.fromEntries(Object.entries(o && typeof o === "object" ? o : {}).slice(0, n)
  .map(([k, v]) => [str(k, 60), num(v)]));
function validate(st) {
  if (!st || typeof st !== "object" || st.v !== 1) return null;
  const s = st.summary || {}, lv = st.live || {}, a = st.agg && typeof st.agg === "object" ? st.agg : null;
  return {
    app: typeof st.app === "string" && /^vA\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/.test(st.app) ? st.app : null,
    ended: !!st.ended, statsT: num(st.stats_t), started: num(st.started),
    minutes: num(s.minutes),
    live: {state: str(lv.state, 40), detail: str(lv.detail, 120),
           caught: num(lv.caught), escaped: num(lv.escaped), dropped: num(lv.dropped), per_hour: num(lv.per_hour),
           last_fish: str(lv.last_fish, 60), inv_used: lv.inv_used == null ? null : num(lv.inv_used),
           inv_total: lv.inv_total == null ? null : num(lv.inv_total),
           tension: clamp01(lv.tension), progress: clamp01(lv.progress), mood: str(lv.mood, 8)},
    agg: a ? {n: num(a.n), rar: numMap(a.rar, 12), kept: num(a.kept), dropped: num(a.dropped),
              best: a.best && typeof a.best === "object" ? {name: str(a.best.name, 60), lb: num(a.best.lb)} : null,
              tl: (Array.isArray(a.tl) ? a.tl : []).slice(0, 288).map(x => num(x))} : null,
    catches: (Array.isArray(st.catches) ? st.catches : []).slice(-30).map(c => ({t: num(c.t), name: str(c.name, 60),
      r: RAR[c.r] ? c.r : null, lb: c.lb == null ? null : num(c.lb), kept: c.kept === true ? true : c.kept === false ? false : null})),
    events: (Array.isArray(st.events) ? st.events : []).slice(-20).map(e => ({t: num(e.t), title: str(e.title, 40), message: str(e.message, 140)}))
  };
}
function validLife(o) {
  if (!o || typeof o !== "object" || o.v !== 1) return null;
  const L = o.life || {}, an = o.analytics && typeof o.analytics === "object" ? o.analytics : {};
  const species = Object.entries(o.species && typeof o.species === "object" ? o.species : {}).slice(0, 400).map(([n, v]) => ({
    name: str(n, 60), n: num(v && v.n), best: v && v.best != null ? num(v.best) : null,
    rar: v && v.rarity && typeof v.rarity === "object" ? Object.entries(v.rarity).sort((x, y) => num(y[1]) - num(x[1]))[0]?.[0] : null}));
  const chances = {};
  (Array.isArray(o.chances) ? o.chances : []).slice(0, 80).forEach(f => {
    if (f && f.species) chances[str(f.species, 60)] = {now: num(f.now), lo: f.lo == null ? null : num(f.lo), hi: f.hi == null ? null : num(f.hi),
      n50: f.n50 == null ? null : num(f.n50), min50: f.min50 == null ? null : num(f.min50)};
  });
  const weights = {};
  Object.entries(an.weights && typeof an.weights === "object" ? an.weights : {}).slice(0, 80).forEach(([k, w]) => {
    if (w && typeof w === "object") weights[str(k, 60)] = {avg: num(w.avg), med: num(w.med), max: num(w.max), n: num(w.n)};
  });
  const land = an.land && typeof an.land === "object" ? {p: num(an.land.p), lo: num(an.land.lo), hi: num(an.land.hi), n: num(an.land.n)} : null;
  return {
    updated: num(o.updated),
    life: {seconds: num(L.seconds), caught: num(L.caught), escaped: num(L.escaped), sessions: Array.isArray(L.sessions) ? L.sessions.length : 0},
    species, chances, weights, land,
    perHour: an.per_hour == null ? null : num(an.per_hour), recentPerHour: an.recent_per_hour == null ? null : num(an.recent_per_hour),
    rarity: numMap(an.rarity, 12),
    hours: (Array.isArray(an.hours) ? an.hours : []).slice(0, 24).map(h => [num(h && h[0]), num(h && h[1])]),
    days: (Array.isArray(an.days) ? an.days : []).slice(-14).map(d => ({d: str(d && d.d, 10), n: num(d && d.n), min: num(d && d.min)})),
    rare: (Array.isArray(o.rare) ? o.rare : []).slice(0, 12).filter(g => g && typeof g === "object"),
    nextKeeper: o.next_keeper && typeof o.next_keeper === "object" && o.next_keeper.p != null ? {p: num(o.next_keeper.p),
      n50: o.next_keeper.n50 == null ? null : num(o.next_keeper.n50), min50: o.next_keeper.min50 == null ? null : num(o.next_keeper.min50)} : null,
    rareMeta: o.rare_meta && typeof o.rare_meta === "object" ? o.rare_meta : {}
  };
}

// ---------------------------------------------------------------- charts (canvas, no libraries)
const charts = new Map();          // id -> draw function; drawn only when its view is visible and something changed
const dirty = new Set();
let rafPending = false;
function markDirty(id) { dirty.add(id); if (!rafPending) { rafPending = true; requestAnimationFrame(flushCharts); } }
function flushCharts() {
  rafPending = false;
  for (const id of [...dirty]) {
    const cv = $(id);
    if (!cv || !cv.offsetParent) continue;           // hidden view: draw when shown
    dirty.delete(id);
    const f = charts.get(id);
    if (f) f(cv);
  }
}
function ctx2d(cv) {
  const w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return null;
  const d = Math.min(2, window.devicePixelRatio || 1);
  if (cv.width !== Math.round(w * d) || cv.height !== Math.round(h * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); }
  const c = cv.getContext("2d");
  c.setTransform(d, 0, 0, d, 0, 0);
  c.clearRect(0, 0, w, h);
  return {c, w, h};
}
const FONT = "12px -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,system-ui,sans-serif";
function axes(c, w, h, max, pad) {
  c.font = FONT; c.fillStyle = "#5b6372"; c.strokeStyle = "#1f242c"; c.lineWidth = 1;
  const steps = 4;
  for (let i = 0; i <= steps; i++) {
    const y = pad.t + (h - pad.t - pad.b) * (1 - i / steps);
    c.beginPath(); c.moveTo(pad.l, Math.round(y) + .5); c.lineTo(w - pad.r, Math.round(y) + .5); c.stroke();
    const v = max * i / steps;
    c.textAlign = "right"; c.fillText(v >= 10 || v === 0 ? String(Math.round(v)) : v.toFixed(1), pad.l - 8, y + 4);
  }
}
const niceMax = v => { if (v <= 4) return 4; const p = Math.pow(10, Math.floor(Math.log10(v))); for (const m of [1, 2, 2.5, 5, 10]) if (v <= m * p) return m * p; return v; };
function lineChart(cv, vals, labels) {
  const g = ctx2d(cv); if (!g) return; const {c, w, h} = g;
  const pad = {l: 34, r: 10, t: 12, b: 26};
  const max = niceMax(Math.max(1, ...vals));
  axes(c, w, h, max, pad);
  const n = vals.length, iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
  const X = i => pad.l + (n <= 1 ? iw / 2 : iw * i / (n - 1)), Y = v => pad.t + ih * (1 - v / max);
  c.textAlign = "center"; c.fillStyle = "#5b6372";
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 70))));
  labels.forEach((l, i) => {                      // evenly spaced labels, always the last one, never overlapping
    if (i === n - 1 || (i % every === 0 && n - 1 - i >= every * .6)) { c.textAlign = i === n - 1 && n > 1 ? "right" : "center"; c.fillText(l, i === n - 1 && n > 1 ? X(i) + 4 : X(i), h - 8); }
  });
  if (!n) return;
  c.beginPath();
  vals.forEach((v, i) => {
    if (!i) { c.moveTo(X(0), Y(v)); return; }
    const x0 = X(i - 1), y0 = Y(vals[i - 1]), x1 = X(i), y1 = Y(v), mx = (x0 + x1) / 2;
    c.bezierCurveTo(mx, y0, mx, y1, x1, y1);             // smooth, never overshoots below 0
  });
  c.strokeStyle = "#3ecf8e"; c.lineWidth = 2.5; c.lineJoin = "round"; c.stroke();
  c.lineTo(X(n - 1), pad.t + ih); c.lineTo(X(0), pad.t + ih); c.closePath();
  const gr = c.createLinearGradient(0, pad.t, 0, pad.t + ih); gr.addColorStop(0, "rgba(62,207,142,.28)"); gr.addColorStop(1, "rgba(62,207,142,0)");
  c.fillStyle = gr; c.fill();
  const lx = X(n - 1), ly = Y(vals[n - 1]);
  c.beginPath(); c.arc(lx, ly, 4.5, 0, 7); c.fillStyle = "#0b0d10"; c.fill(); c.lineWidth = 2.5; c.strokeStyle = "#3ecf8e"; c.stroke();
}
function barChart(cv, vals, labels, opt = {}) {
  const g = ctx2d(cv); if (!g) return; const {c, w, h} = g;
  const pad = {l: 34, r: 10, t: 12, b: 26};
  const max = niceMax(Math.max(opt.minMax || 1, ...vals));
  axes(c, w, h, max, pad);
  const n = vals.length, iw = w - pad.l - pad.r, ih = h - pad.t - pad.b, slot = iw / Math.max(1, n), bw = Math.max(3, Math.min(26, slot * .62));
  c.textAlign = "center";
  const every = Math.max(1, Math.ceil(n / (w < 420 ? 6 : 12)));
  vals.forEach((v, i) => {
    const x = pad.l + slot * i + (slot - bw) / 2, bh = ih * v / max, y = pad.t + ih - bh;
    c.fillStyle = opt.muted && opt.muted[i] ? "#232831" : (opt.hi === i ? "#3ecf8e" : "#2b6a4c");
    const r = Math.min(6, bw / 2, bh);
    c.beginPath();
    if (bh > 0) { c.moveTo(x, pad.t + ih); c.lineTo(x, y + r); c.quadraticCurveTo(x, y, x + r, y); c.lineTo(x + bw - r, y); c.quadraticCurveTo(x + bw, y, x + bw, y + r); c.lineTo(x + bw, pad.t + ih); c.fill(); }
    if (i % every === 0 || i === n - 1) { c.fillStyle = "#5b6372"; c.fillText(labels[i], x + bw / 2, h - 8); }
  });
}
function donut(cv, parts) {
  const g = ctx2d(cv); if (!g) return; const {c, w, h} = g;
  const total = parts.reduce((a, p) => a + p.v, 0), cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 6, lw = 18;
  c.lineWidth = lw; c.lineCap = "butt";
  if (!total) { c.strokeStyle = "#1f242c"; c.beginPath(); c.arc(cx, cy, R - lw / 2, 0, 7); c.stroke(); return; }
  let a = -Math.PI / 2;
  const gap = parts.filter(p => p.v > 0).length > 1 ? .035 : 0;
  for (const p of parts) {
    if (!p.v) continue;
    const da = Math.PI * 2 * p.v / total;
    c.strokeStyle = p.color; c.beginPath(); c.arc(cx, cy, R - lw / 2, a + gap / 2, a + Math.max(gap / 2 + .001, da - gap / 2)); c.stroke();
    a += da;
  }
}
function legend(id, parts, total) {
  const el = $(id), sig = parts.map(p => p.label + p.v).join("|");
  if (shown.get(id) === sig) return; shown.set(id, sig);
  el.textContent = "";
  for (const p of parts) {
    const s = document.createElement("span"), i = document.createElement("i"), b = document.createElement("b");
    i.style.background = p.color; s.append(i, p.label); const sh = total ? p.v / total : 0; b.textContent = sh > 0 && sh < .01 ? "<1%" : Math.round(sh * 100) + "%"; s.append(b);
    el.append(s);
  }
}
function mixParts(rar) {
  const out = [];
  let other = 0;
  for (const [k, v] of Object.entries(rar)) { if (RAR[k] && k !== "Other") out.push({label: k, v, color: RAR[k]}); else other += v; }
  if (other) out.push({label: "Other", v: other, color: RAR.Other});
  return out.filter(p => p.v > 0).sort((a, b) => RAR_ORDER.indexOf(a.label) - RAR_ORDER.indexOf(b.label));
}

// ---------------------------------------------------------------- views
let view = "overview";
function showView(v) {
  if (!document.querySelector(`[data-v="${v}"]`)) v = "overview";
  view = v;
  document.querySelectorAll("[data-v]").forEach(s => s.classList.toggle("hide", s.dataset.v !== v));
  document.querySelectorAll(".nav-b").forEach(b => { if (b.dataset.view === v) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  for (const id of charts.keys()) markDirty(id);
  if (v === "fish") renderFish();
  try { history.replaceState(null, "", "#" + v); } catch (e) {}
  window.scrollTo(0, 0);
}
document.querySelectorAll(".nav-b").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));
document.querySelectorAll("[data-go]").forEach(b => b.addEventListener("click", () => showView(b.dataset.go)));
if ("ResizeObserver" in window) {
  let t = 0;
  new ResizeObserver(() => { clearTimeout(t); t = setTimeout(() => { for (const id of charts.keys()) markDirty(id); }, 120); }).observe(document.body);
}
function greet() {
  const h = new Date().getHours();
  setText("hello", h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening");
}

// ---------------------------------------------------------------- live session
let code = null, key = null, fp = null, lastSeen = 0, lastEventT = 0, notifyOn = false, statsT = 0, sess = null;
function setConn(text, ok) { setText("conn", text); const d = $("dot"); const c = "dot " + (ok === true ? "on" : ok === false ? "off" : ""); if (d.className !== c) d.className = c; }
function bar(barId, pctId, wrapId, v, mood) {
  $(barId).style.transform = "scaleX(" + (v == null ? 0 : v) + ")";
  setText(pctId, pct(v));
  if (wrapId) { const w = $(wrapId), cls = "track tens" + (mood === "run" || (v != null && v > .85) ? " run" : mood === "warn" ? " warn" : ""); if (w.className !== cls) w.className = cls; }
}
function render(raw, ageMs) {
  const st = validate(raw);
  if (!st) return;
  sess = st;
  lastSeen = Date.now();
  const lv = st.live, ag = st.agg;
  setText("caught", Math.round(lv.caught));
  setText("perHour", Math.round(lv.per_hour));
  const fights = lv.caught + lv.escaped;
  setText("landRate", fights ? pct(lv.caught / fights) : "–");
  setText("sessTime", dur(st.minutes));
  setText("sessNote", st.started ? "Session started " + hhmm(st.started) : "");
  setText("escaped", Math.round(lv.escaped));
  setText("escPct", fights ? pct(lv.escaped / fights) : "–");
  const kept = ag ? ag.kept : st.catches.filter(c => c.kept === true).length;
  setText("kept", kept);
  setText("keptPct", lv.caught ? pct(Math.min(1, kept / lv.caught)) : "–");
  setText("dropped", Math.round(Math.max(lv.dropped, ag ? ag.dropped : 0)));
  setText("invTile", lv.inv_used != null && lv.inv_total ? `${lv.inv_used}/${lv.inv_total}` : "–");
  setText("invLine", lv.inv_used != null && lv.inv_total ? `Inventory ${lv.inv_used}/${lv.inv_total} units` : "Inventory –");
  const best = ag && ag.best;
  setText("bestLb", best ? lbs(best.lb) : "–");
  setText("bestName", best ? best.name.replace(/\s*\(.*\)$/, "") : "Best fish this session");
  setText("sessLen", dur(st.minutes));
  const stateTxt = st.ended ? "Session paused" : (lv.state || "Idle");
  const detailTxt = st.ended ? "Start fishing in the app - your code stays the same." : lv.detail;
  for (const sfx of ["", "2"]) {
    setText("state" + sfx, stateTxt); setText("detail" + sfx, detailTxt);
    bar("progBar" + sfx, "progPct" + sfx, null, lv.progress);
    bar("tensBar" + sfx, "tensPct" + sfx, "tensWrap" + sfx, lv.tension, lv.mood);
    setText("lastFish" + sfx, lv.last_fish ? "Last: " + lv.last_fish : "No catch yet");
  }
  const age = ageMs == null ? "Live" : ageMs < 15000 ? "Live" : Math.round(ageMs / 1000) < 120 ? Math.round(ageMs / 1000) + " s ago" : Math.round(ageMs / 60000) + " min ago";
  setText("liveAge", st.ended ? "Paused" : age); setText("liveAge2", st.ended ? "Paused" : age);

  // activity chart: catches per 5 minutes (from the app's session totals; older apps: from the catch list)
  let tl = ag && ag.tl.length ? ag.tl : null;
  if (!tl && st.catches.length) {
    const t0 = st.catches[0].t; tl = [];
    for (const c of st.catches) { const b = Math.floor((c.t - t0) / 300); while (tl.length <= b) tl.push(0); tl[b]++; }
  }
  const slots = Math.max(1, Math.ceil(st.minutes / 5));
  const series = (tl || []).slice(); while (series.length < Math.min(slots, 288)) series.push(0);
  const tlSig = series.join(",");
  if (shown.get("tl") !== tlSig) {
    shown.set("tl", tlSig);
    const labels = series.map((_, i) => { const m = i * 5; return m >= 60 ? Math.floor(m / 60) + "h" + (m % 60 ? String(m % 60).padStart(2, "0") : "") : m + "m"; });
    charts.set("cActivity", cv => lineChart(cv, series, labels));
    $("noActivity").classList.toggle("hide", series.some(v => v > 0));
    markDirty("cActivity");
  }
  // rarity mix this session
  let rar = ag ? ag.rar : null;
  if (!rar || !Object.keys(rar).length) { rar = {}; st.catches.forEach(c => { const k = c.r || "Other"; rar[k] = (rar[k] || 0) + 1; }); }
  const parts = mixParts(rar), tot = parts.reduce((a, p) => a + p.v, 0);
  const mixSig = parts.map(p => p.label + p.v).join("|");
  if (shown.get("mix") !== mixSig) {
    shown.set("mix", mixSig);
    charts.set("cMix", cv => donut(cv, parts)); markDirty("cMix");
    legend("mixLegend", parts, tot); setText("mixTotal", tot);
  }
  renderCatches(st);
  renderFeed(st);
  if (st.ended) setConn("Session paused", false);
  showAppVersion(st.app);
  if (st.statsT && st.statsT > statsT) loadLiveStats();       // the app just sent fresh statistics (after a catch)
}
function renderCatches(st) {
  const cs = st.catches.slice().reverse();
  setText("catchCount", cs.length);
  $("noCatches").classList.toggle("hide", cs.length > 0);
  setHTML("catchRows", cs.map(c => c.t + c.name + c.kept).join("|"), cs.map(c => {
    const nm = c.name.replace(/\s*\(.*\)$/, "");
    return `<tr><td class="dim">${esc(hhmm(c.t))}</td><td>${c.r ? `<span class="rar" data-r="${esc(c.r)}"></span>` : ""}${esc(nm)}</td>` +
      `<td class="r">${esc(lbs(c.lb))}</td><td class="r ${c.kept === true ? "kept" : "drop"}">${c.kept === true ? "Kept" : c.kept === false ? "Dropped" : "–"}</td></tr>`;
  }).join(""));
  $("catchRows").querySelectorAll(".rar").forEach(el => { el.style.background = RAR[el.dataset.r] || RAR.Other; });
}
function renderFeed(st) {
  const ev = st.events.slice().reverse();
  setHTML("feed", ev.map(e => e.t + e.title).join("|"), ev.length ? ev.map(e => `<li><time>${esc(hhmm(e.t))}</time><div><b>${esc(e.title)}</b><br><span class="dim">${esc(e.message)}</span></div></li>`).join("")
    : '<li class="empty">Nothing yet.</li>');
  for (const e of st.events) {
    if (e.t > lastEventT) {
      if (lastEventT && notifyOn) try { new Notification(e.title, {body: e.message, icon: "icon.svg"}); } catch (x) {}
      lastEventT = e.t;
    }
  }
}

// ---------------------------------------------------------------- all-time statistics
let life = null;
function applyLife(raw) {
  const L = validLife(raw);
  if (!L || (life && L.updated && life.updated && L.updated < life.updated)) return;   // never go back to older stats
  life = L;
  statsT = Math.max(statsT, L.updated);
  const secs = L.life.seconds;
  setText("lifeFish", Math.round(L.life.caught).toLocaleString());
  setText("lifeTime", dur(secs / 60));
  setText("lifeSessions", L.life.sessions);
  const today = L.days.length ? L.days[L.days.length - 1] : null;
  setText("lifeToday", today ? today.n + " fish" : "–");
  // catches per hour of real fishing time; fall back to totals for older apps
  const rate = L.perHour != null ? L.perHour : secs > 60 ? L.life.caught / (secs / 3600) : null;
  setText("lifeRate", rate == null ? "–" : rate.toFixed(rate < 10 ? 1 : 0));
  setText("recentRate", L.recentPerHour == null ? "–" : L.recentPerHour.toFixed(L.recentPerHour < 10 ? 1 : 0) + "/h");
  const land = L.land && L.land.n ? L.land : null;
  setText("lifeLand", land ? pct(land.p, 1) : "–");
  setText("lifeLandR", land ? `${pct(land.lo)}–${pct(land.hi)}` : "–");
  const ago = Math.max(0, Date.now() / 1000 - L.updated);
  setText("statsAge", L.updated ? (ago < 90 ? "updated just now" : "updated " + Math.round(ago / 60) + " min ago") : "–");
  // all-time best
  let best = null;
  for (const s of L.species) if (s.best != null && (!best || s.best > best.best)) best = s;
  setText("allBest", best ? lbs(best.best) : "–");
  // last 14 days
  const days = L.days, dl = days.map(d => String(Number(d.d.slice(8, 10)) || ""));
  charts.set("cDays", cv => barChart(cv, days.map(d => d.n), dl, {hi: days.length - 1}));
  markDirty("cDays");
  // best hours: catches per hour of fishing in each hour of the day (only hours with 10+ minutes of fishing)
  const hrs = L.hours.length === 24 ? L.hours : Array.from({length: 24}, () => [0, 0]);
  const rates = hrs.map(([n, m]) => m >= 10 ? n / (m / 60) : 0), muted = hrs.map(([, m]) => m < 10);
  let hi = -1, bestR = 0; rates.forEach((r, i) => { if (r > bestR) { bestR = r; hi = i; } });
  charts.set("cHours", cv => barChart(cv, rates, hrs.map((_, i) => String(i).padStart(2, "0")), {hi, muted, minMax: 4}));
  markDirty("cHours");
  // rarity all time
  const parts = mixParts(L.rarity), tot = parts.reduce((a, p) => a + p.v, 0);
  charts.set("cMixAll", cv => donut(cv, parts)); markDirty("cMixAll");
  legend("mixAllLegend", parts, tot); setText("mixAllTotal", tot.toLocaleString());
  const rare = parts.filter(p => !["Common", "Uncommon", "Other"].includes(p.label)).reduce((a, p) => a + p.v, 0);
  setText("mixAllSub", tot ? `${pct(rare / tot, 1)} rare or better` : "No catches yet");
  const nk = L.nextKeeper;
  setText("nextKeeper", nk ? eta(nk.n50, nk.min50) : "–");
  setText("nextKeeperP", nk ? pct(nk.p, 1) + " a catch" : "–");
  const sh = L.rare.find(g => /shark/i.test(String(g.group || "")));
  setText("nextShark", sh && sh.p != null ? eta(sh.n50 == null ? null : num(sh.n50), sh.min50 == null ? null : num(sh.min50)) : "–");
  setText("nextSharkP", sh && sh.p != null ? pct(num(sh.p), 1) : sh && sh.rarer_than ? "< 1 in " + num(sh.rarer_than) : "–");
  setText("bestHour", hi >= 0 && bestR > 0 ? String(hi).padStart(2, "0") + ":00" : "–");
  setText("bestHourR", hi >= 0 && bestR > 0 ? bestR.toFixed(bestR < 10 ? 1 : 0) : "–");
  setText("kinds", L.species.length);
  setText("kindsRare", L.species.filter(x => ["Rare", "Epic", "Legendary", "Mythic", "Exotic"].includes(x.rar)).length + " kinds");
  renderRare(L);
  if (view === "fish") renderFish(); else shown.delete("fishRows");
}
function renderFish() {
  if (!life) return;
  const q = ($("fishSearch").value || "").trim().toLowerCase();
  const total = life.species.reduce((a, s) => a + s.n, 0);
  const rows = life.species.map(s => {
    const ch = life.chances[s.name], w = life.weights[s.name];
    const share = total ? s.n / total : 0;
    return {...s, share, now: ch ? ch.now : share, lo: ch && ch.lo != null ? ch.lo : null, hi: ch && ch.hi != null ? ch.hi : null, avg: w ? w.avg : null,
            n50: ch ? ch.n50 : null, min50: ch ? ch.min50 : null};
  }).filter(r => !q || r.name.toLowerCase().includes(q)).sort((a, b) => b.now - a.now || b.n - a.n).slice(0, 200);
  $("noFish").classList.toggle("hide", rows.length > 0);
  setText("chanceNote", total ? `From ${total.toLocaleString()} catches. Chance next weighs recent catches most` + (total < 40 ? " - still rough, it sharpens as you fish." : ".") : "No catches yet.");
  const p2 = v => (v * 100).toFixed(v > 0 && v < .01 ? 2 : 1) + "%";
  setHTML("fishRows", life.updated + "|" + q, rows.map(r => `<tr><td><span class="rar" data-r="${esc(r.rar || "Other")}"></span>${esc(r.name)}</td>` +
    `<td class="r">${r.n.toLocaleString()}</td><td class="r"><b>${p2(r.now)}</b></td><td class="r">${r.now > 0 ? Math.round(1 / r.now).toLocaleString() : "–"}</td>` +
    `<td class="r">${p2(r.share)}${r.lo != null ? `<br><span class="rng">${p2(r.lo)}–${p2(r.hi)}</span>` : ""}</td>` +
    `<td class="r">${esc(eta(r.n50, r.min50))}</td><td class="r">${esc(lbs(r.avg))}</td><td class="r">${esc(lbs(r.best))}</td></tr>`).join(""));
  $("fishRows").querySelectorAll(".rar").forEach(el => { el.style.background = RAR[el.dataset.r] || RAR.Other; });
}
let searchT = 0;
$("fishSearch").addEventListener("input", () => { clearTimeout(searchT); searchT = setTimeout(renderFish, 150); });
function renderRare(L) {
  const rows = L.rare, meta = L.rareMeta;
  $("noRare").classList.toggle("hide", rows.length > 0 && num(meta.logged) > 0);
  const ago = t => {
    if (!t) return "–";
    const m = (Date.now() / 1000 - num(t)) / 60;
    return m < 1 ? "just now" : m < 90 ? `${Math.round(m)} min ago` : m < 2880 ? `${(m / 60).toFixed(1)} h ago`
      : new Date(num(t) * 1000).toLocaleDateString([], {month: "short", day: "numeric"});
  };
  const when = (n, mins) => n == null ? "–" : `${num(n)} catches` + (mins == null ? "" : ` · ${Math.round(num(mins))} min`);
  setHTML("rareCards", String(L.updated), rows.map(g => {
    const p = g.p == null ? null : num(g.p);
    const chance = p == null ? (g.rarer_than ? `&lt; 1 in ${num(g.rarer_than)} <small>none yet</small>` : "–")
      : `${(p * 100).toFixed(1)}% <small>per catch${g.confidence === "low" ? " · rough" : ""}</small>`;
    const hours = Array.isArray(g.best_hours) && g.best_hours.length ? g.best_hours.slice(0, 3).map(h => String(num(h)).padStart(2, "0") + ":00").join(", ") : "";
    return `<div class="rare${p != null && p >= .1 ? " hot" : ""}"><div class="rt"><b>${esc(str(g.group, 30))}</b><span class="dim">${num(g.count)} caught</span></div>
      <div class="ch">${chance}</div>
      ${p == null ? "" : `<div class="ln">50% chance within <b>${when(g.n50, g.min50)}</b></div><div class="ln">90% within <b>${when(g.n90, g.min90)}</b></div>`}
      <div class="ln">Last one <b>${ago(g.last_t)}</b>${g.since_n == null ? "" : ` · ${num(g.since_n)} catches ago`}</div>
      ${hours ? `<div class="ln">Best hours <b>${esc(hours)}</b></div>` : ""}</div>`;
  }).join(""));
  setText("rareWhen", meta.generated ? "worked out " + ago(meta.generated) : "–");
  setText("rareNote", rows.length ? "Every catch is a fresh roll - a long wait doesn't make one due" + (meta.pace ? ` · your pace: ${num(meta.pace).toFixed(1)} fish a minute` : "") : "");
}
async function getStats(url, max) {
  const r = await fetch(url, {cache: "no-store", credentials: "omit"});
  if (!r.ok) return null;
  const j = await r.json();
  if (!j.blob) return null;
  return decrypt(key, j.blob, max);
}
let statsBusy = false;
async function loadLiveStats() {                    // the copy the app sends right after each catch
  if (statsBusy || !fp || !key) return;
  statsBusy = true;
  try { const o = await getStats(`api/live/get?slot=stats&fp=${fp}`, 200000); if (o) applyLife(o); }
  catch (x) { /* not ours or offline */ }
  finally { statsBusy = false; }
}
async function loadSavedStats() {                    // the copy saved for your code (from the last sync)
  if (!fp || !key) return;
  try { const o = await getStats("api/stats/get?fp=" + fp, 200000); if (o) applyLife(o); } catch (x) {}
}

// ---------------------------------------------------------------- data sources
let pollT = 0, liveSince = 0, es = null, waitT = 0, local = false;
async function pollLive() {
  clearTimeout(pollT);
  if (!code) return;
  try {
    if (local) {
      const r = await fetch("api/state?code=" + encodeURIComponent(norm(code)), {cache: "no-store", credentials: "omit"});
      if (r.ok) { render(await r.json(), 0); setConn("Live (Wi-Fi)", true); } else local = false;
    } else if (fp && key) {
      const r = await fetch(`api/live/get?fp=${fp}&since=${liveSince}`, {cache: "no-store", credentials: "omit"});
      if (r.ok) {
        const j = await r.json();
        if (j.blob) {
          liveSince = j.t;
          const st = await decrypt(key, j.blob);
          render(st, num(j.age));
          if (es) { es.close(); es = null; }               // the website works again: drop the relay fallback
          if (!st.ended) setConn(j.age > 90000 ? "Last update " + Math.round(j.age / 60000) + " min ago" : "Live", j.age <= 90000);
        } else if (j.same && sess && !sess.ended) {
          const age = Date.now() - lastSeen;
          if (age > 90000) setConn("No update for " + Math.round(age / 60000) + " min", false);
        } else if (!j.t && !lastSeen && !es && Date.now() - openedAt > 25000) connectRelay();
      }
    }
  } catch (x) { /* offline for a moment: try again next time */ }
  // fast while you're looking, slow in the background (saves battery, data and memory)
  pollT = setTimeout(pollLive, document.hidden ? 20000 : 2500);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && code) { pollLive(); greet(); for (const id of charts.keys()) markDirty(id); } });
function connectRelay() {                               // fallback only: the app sends a backup copy here when this website fails
  if (!hasCrypto || es || !code) return;
  sha24("data", code).then(t => {
    if (!code || es) return;
    es = new EventSource(`${RELAY}/hcd-${t}/sse?since=1h`);
    es.onmessage = async ev => {
      try { const m = JSON.parse(ev.data); if (m.event === "message") { render(await decrypt(key, m.message)); setConn("Live (backup relay)", true); } } catch (x) {}
    };
  });
}
let openedAt = 0;
async function open(c) {
  code = fmtCode(c);
  if ($("remember").checked) store.set("hc_code", code); else store.del("hc_code");
  setText("codeOut", code);
  $("join").classList.add("hide"); $("dash").classList.remove("hide");
  greet();
  showView((location.hash || "").slice(1) || "overview");
  if (!hasCrypto) { setConn("Needs HTTPS", false); return; }
  setConn("Connecting…");
  openedAt = Date.now();
  key = await deriveKey(code);
  fp = await codeFp(code);
  const pt = "hcp-" + await sha24("push", code);
  setText("topicOut", pt); $("ntfyLink").href = `${RELAY}/${pt}`;
  try { const r = await fetch("api/state?code=" + encodeURIComponent(norm(code)), {cache: "no-store", credentials: "omit"}); local = r.ok; } catch (x) { local = false; }
  liveSince = 0; lastSeen = 0;
  pollLive();
  loadSavedStats().then(loadLiveStats);
  clearTimeout(waitT);
  waitT = setTimeout(() => { if (!lastSeen) setConn("No data yet - is the app open with this code?", false); }, 20000);
}
setInterval(() => { if (code && !document.hidden) loadLiveStats(); }, 5 * 60000);   // safety net if a catch update was missed

// ---------------------------------------------------------------- versions & changelog
let changelog = {app: [], web: []}, lastAppVersion = null;
const verParts = v => (String(v).match(/\d+/g) || []).map(Number);
const newer = (a, b) => { const x = verParts(a), y = verParts(b); for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; };
const releasesHTML = list => list.slice(0, 25).map((r, i) => `<details class="release"${i === 0 ? " open" : ""}><summary><span class="v">${esc(r.version)}</span><span class="d">${esc(r.date)} · ${esc(r.title)}</span></summary><ul>${r.changes.map(c => `<li>${esc(c)}</li>`).join("")}</ul></details>`).join("");
function showAppVersion(v) {
  lastAppVersion = v || lastAppVersion;
  const latest = changelog.app[0] && changelog.app[0].version;
  let tag = latest ? "Latest " + latest : "–", cls = "tag", msg = "", side = "Waiting for the app…";
  if (lastAppVersion) {
    if (latest && newer(latest, lastAppVersion)) { tag = "Update available"; cls = "tag warn"; msg = `Your Mac app is ${lastAppVersion}. ${latest} is available.`; side = `${lastAppVersion} · update to ${latest} in the app`; }
    else { tag = lastAppVersion; msg = `Your Mac app is up to date (${lastAppVersion}).`; side = `${lastAppVersion} · up to date`; }
  }
  setText("appTag", tag); if ($("appTag").className !== cls) $("appTag").className = cls;
  setText("appStatus", msg); setText("appStatusSide", side);
}
const validRelease = r => r && typeof r === "object" && typeof r.version === "string" ? {version: str(r.version, 20), date: str(r.date, 20),
  title: str(r.title, 60), changes: (Array.isArray(r.changes) ? r.changes : []).slice(0, 40).map(c => str(c, 300))} : null;
(async () => {
  try {
    const j = await (await fetch("changelog.json", {cache: "no-cache", credentials: "omit"})).json();
    changelog = {app: (j.app || []).map(validRelease).filter(Boolean).slice(0, 25), web: (j.web || []).map(validRelease).filter(Boolean).slice(0, 25)};
  } catch (x) {}
  $("changelogApp").innerHTML = changelog.app.length ? releasesHTML(changelog.app) : '<div class="empty">No releases yet.</div>';
  $("changelogWeb").innerHTML = changelog.web.length ? releasesHTML(changelog.web) : '<div class="empty">No releases yet.</div>';
  setText("appVerFoot", "Latest app: " + (changelog.app[0] ? changelog.app[0].version : "–"));
  showAppVersion(lastAppVersion);
})();
setText("webVer", WEB_VERSION + " " + STAGE);
setText("webTag", WEB_VERSION);

// ---------------------------------------------------------------- UI
$("codeIn").addEventListener("input", e => { e.target.value = fmtCode(e.target.value); });
$("joinForm").addEventListener("submit", e => {
  e.preventDefault();
  const c = fmtCode($("codeIn").value);
  if (norm(c).length !== 10) { $("joinErr").textContent = "Codes look like K7P3Q-X9MRT."; return; }
  $("joinErr").textContent = ""; open(c);
});
$("leave").addEventListener("click", () => {
  if (es) es.close();
  es = null; clearTimeout(pollT); clearTimeout(waitT);
  code = key = fp = sess = life = null; statsT = 0; shown.clear(); charts.clear(); store.del("hc_code");
  $("dash").classList.add("hide"); $("join").classList.remove("hide");
});
$("notifyBtn").addEventListener("click", async () => {
  if (!("Notification" in window)) { $("notifyMsg").textContent = "This browser can't show page alerts. On iPhone, add this page to your Home Screen first."; return; }
  try { notifyOn = (await Notification.requestPermission()) === "granted"; $("notifyMsg").textContent = notifyOn ? "On - alerts show while this page is open." : "Alerts are blocked in the browser settings."; }
  catch (x) { $("notifyMsg").textContent = "Couldn't turn on alerts here."; }
});

// start: ?code=… from the Mac's QR code (removed from the address bar right away), or a remembered code
const q = new URLSearchParams(location.search).get("code");
if (q) { history.replaceState(null, "", location.pathname); open(q); }
else { const last = store.get("hc_code"); if (last) { $("codeIn").value = fmtCode(last); $("remember").checked = true; } }

// download link: latest version (the download itself needs an access code)
(async () => {
  try {
    const d = await (await fetch("downloads.json", {cache: "no-cache", credentials: "omit"})).json();
    if (typeof d.version === "string" && /^vA\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/.test(d.version)) setText("homeDl", "Get the Mac app " + d.version);
  } catch (x) {}
})();
// announcement from the site's admin
(async () => {
  try {
    const r = await fetch("api/status", {cache: "no-store", credentials: "omit"});
    if (!r.ok) return;
    const a = (await r.json() || {}).announcement;
    if (a && typeof a.text === "string" && a.text) { const el = $("announce"); el.textContent = a.text.slice(0, 280); el.className = "announce" + (a.level === "warning" ? " warning" : ""); }
  } catch (x) {}
})();
})();
