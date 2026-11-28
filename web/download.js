// Download page: reads downloads.json (written by macos/build_app.sh) and changelog.json.
// No tracking: the only "detection" is a local check of whether this is a Mac, used to show a hint.
(() => {
"use strict";
const $ = id => document.getElementById(id);
const WEB_VERSION = "Web.1.3.06";
const STAGE = "Alpha";
const CFG = window.HC_CONFIG || {};
const esc = s => String(s ?? "").slice(0, 300).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeUrl = u => { if (!u || typeof u !== "string") return null; try { const x = new URL(String(u), location.href); return (x.protocol === "https:" || x.origin === location.origin) ? x.href : null; } catch (e) { return null; } };
const mb = n => (Number(n) / 1048576).toFixed(n > 1048576 ? 1 : 2) + " MB";

$("webVer").innerHTML = `${esc(WEB_VERSION)} <span class="stage">${esc(STAGE)}</span>`;
const isMac = /Macintosh|Mac OS X/.test(navigator.userAgent) && !/iPhone|iPad|iPod/.test(navigator.userAgent) && !(navigator.maxTouchPoints > 1);
if (!isMac) $("notMac").classList.remove("hide");



async function getJSON(path) {
  const r = await fetch(path, {cache: "no-cache", credentials: "omit"});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

function showDetails(d) {
  const version = typeof d.version === "string" && /^vA\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/.test(d.version) ? d.version : null;
  const file = typeof d.file === "string" && /^downloads\/[\w.\-]+\.(zip|dmg)$/.test(d.file) ? d.file : null;
  const sha = typeof d.sha256 === "string" && /^[a-f0-9]{64}$/.test(d.sha256) ? d.sha256 : null;
  const isDmg = !!file && /\.dmg$/.test(file);
  const fname = file ? file.split("/").pop() : "CH_Fishing_mac.zip";
  if (file) { $("dlBtn").href = file; $("dlBtn").setAttribute("download", ""); }
  $("cmd").textContent = "shasum -a 256 ~/Downloads/" + fname;
  $("step1").innerHTML = isDmg
    ? "<b>Open CH_Fishing.dmg</b> and drag <b>CH Fishing</b> onto the Applications folder. No unzipping needed."
    : "<b>Open the download.</b> Safari unzips it for you; in other browsers double-click the .zip. Then drag <b>CH Fishing</b> into Applications.";
  if (version) { $("dlBtn").textContent = `Download ${version}${isDmg ? " (.dmg)" : ""}`; $("dlVer").innerHTML = `${esc(version)} <span class="stage">${esc(STAGE)}</span>`; $("appVerFoot").innerHTML = `Latest app: ${esc(version)} <span class="stage">${esc(STAGE)}</span>`; }
  if (d.date) $("dlDate").textContent = String(d.date).slice(0, 10);
  if (Number(d.size) > 0) $("dlSize").textContent = mb(d.size);
  $("sha").textContent = sha || "–";
  $("copySha").disabled = !sha;
  $("copySha").onclick = async () => {
    try { await navigator.clipboard.writeText(sha); $("copyMsg").textContent = "Copied."; }
    catch (e) { $("copyMsg").textContent = "Couldn't copy. Select the fingerprint above instead."; }
  };
  $("unlock").classList.add("hide"); $("dlContent").classList.remove("hide");
  showBeta(d.beta);
}

// the native Beta (vB), offered next to the stable app
function showBeta(b) {
  if (!b || typeof b !== "object") return;
  const v = typeof b.version === "string" && /^vB\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/.test(b.version) ? b.version : null;
  const file = typeof b.file === "string" && /^downloads\/CH_Fishing_Beta[\w.\-]*\.(zip|dmg)$/.test(b.file) ? b.file : null;
  if (!v || !file) return;
  const pn = v.split(".").length === 4 ? ` (Patch Note #${v.split(".")[3]})` : "";
  $("betaBtn").href = file; $("betaBtn").setAttribute("download", "");
  $("betaBtn").textContent = `Download ${v}${pn} Beta${/\.dmg$/.test(file) ? " (.dmg)" : ""}`;
  $("betaTag").textContent = v + pn + " Beta";
  if (b.date) $("betaDate").textContent = String(b.date).slice(0, 10);
  if (Number(b.size) > 0) $("betaSize").textContent = mb(b.size);
  $("betaSha").textContent = typeof b.sha256 === "string" && /^[a-f0-9]{64}$/.test(b.sha256) ? b.sha256 : "–";
  $("betaCard").classList.remove("hide");
}

async function loadInfo() {
  let r;
  try { r = await fetch("api/download/info", {cache: "no-store", credentials: "same-origin"}); }
  catch (e) { r = null; }
  if (r && r.ok) return showDetails(await r.json());
  if (r && r.status === 401) { $("unlock").classList.remove("hide"); return; }
  $("dlUnavailable").textContent = r && r.status === 404 && (await r.json().catch(() => ({}))).error
    ? "No app release has been published yet. Check back soon."
    : "Downloads aren't available on this host. They need the CH Fishing server.";
  $("dlUnavailable").classList.remove("hide");
}

$("accessIn").addEventListener("input", e => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ""); });
$("unlockForm").addEventListener("submit", async e => {
  e.preventDefault();
  $("unlockErr").textContent = "";
  try {
    const r = await fetch("api/download/unlock", {method: "POST", credentials: "same-origin", cache: "no-store",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({code: $("accessIn").value})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { $("unlockErr").textContent = j.error || "That access code isn't valid."; return; }
    $("accessIn").value = ""; loadInfo();
  } catch (x) { $("unlockErr").textContent = "Couldn't reach the server. Try again."; }
});
loadInfo();

(async () => {
  try {
    const cl = await getJSON("changelog.json");
    const r = Array.isArray(cl.app) && cl.app[0];
    if (r && typeof r.version === "string") {
      $("newTag").textContent = r.version.slice(0, 20) + " " + STAGE;
      if (!$("appVerFoot").textContent) $("appVerFoot").innerHTML = `Latest app: ${esc(r.version.slice(0, 20))} <span class="stage">${esc(STAGE)}</span>`;
      $("whatsNew").innerHTML = `<p class="dim small">${esc(r.date)} · ${esc(r.title)}</p><ul class="plain">${(Array.isArray(r.changes) ? r.changes : []).slice(0, 40).map(c => `<li>${esc(c)}</li>`).join("")}</ul>`;
    }
    const b = Array.isArray(cl.beta) && cl.beta[0];
    if (b && typeof b.version === "string") {
      $("betaNew").innerHTML = `<p class="dim small">What's new in ${esc(b.version)} · ${esc(b.date)} · ${esc(b.title)}</p><ul class="plain">${(Array.isArray(b.changes) ? b.changes : []).slice(0, 40).map(c => `<li>${esc(c)}</li>`).join("")}</ul>`;
    }
  } catch (e) { $("whatsNew").innerHTML = '<p class="dim small">Changelog unavailable.</p>'; }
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
