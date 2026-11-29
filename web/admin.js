// CH Fishing admin page. Talks only to this server's /api/admin/* (same origin, cookie session).
(() => {
"use strict";
const $ = id => document.getElementById(id);
const show = id => { for (const s of ["setup", "login", "dash"]) $(s).classList.toggle("hide", s !== id); };
const msg = (id, text, ok) => { const el = $(id); el.textContent = text; el.className = "msg " + (ok ? "ok" : "bad"); };

async function api(path, method = "GET", body) {
  const opt = {method, credentials: "same-origin", cache: "no-store", headers: {"X-HC-Admin": "1"}};
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(j.error || ("error " + r.status));
  return j;
}

function render(st) {
  const s = st.stats, dl = st.downloads || {}, site = st.site;
  const t = s.days.length ? s.days[s.days.length - 1] : {};
  const isToday = t.day === new Date().toISOString().slice(0, 10);
  $("kActive").textContent = s.activeNow;
  $("kDlToday").textContent = isToday ? t.downloads : 0;
  $("kDlTotal").textContent = s.totals.downloads || 0;
  $("kStarts").textContent = isToday ? t.starts : 0;
  $("kChecks").textContent = isToday ? t.checks : 0;
  $("kViews").textContent = isToday ? t.views : 0;
  const days = s.days.slice().reverse();
  $("days").innerHTML = "";
  for (const d of days) {
    const tr = document.createElement("tr");
    for (const [v, r] of [[d.day, false], [d.views, true], [d.downloads, true], [d.starts, true], [d.sessions, true]]) {
      const td = document.createElement("td"); td.textContent = String(v ?? 0); if (r) td.className = "r"; tr.appendChild(td);
    }
    $("days").appendChild(tr);
  }
  const av = Object.entries(s.activeVersions || {}).map(([v, n]) => `${v}: ${n}`).join(", ");
  $("versions").textContent = av ? "Active now by version: " + av : "No active sessions right now.";
  $("annText").value = site.announcement.text || ""; $("annLevel").value = site.announcement.level || "info"; $("annOn").checked = !!site.announcement.on;
  $("mntText").value = site.maintenance.message || ""; $("mntOn").checked = !!site.maintenance.on;
  $("curVer").textContent = dl.version ? dl.version + " Alpha" : "–";
  renderCodes(st.codes || []);
  $("updKey").textContent = `App update key: ${st.updateKeyHint} (${st.updateKeyFromEnv ? "from .env UPDATE_KEY" : "auto-generated: set UPDATE_KEY in .env to the key built into the app"}). Installed apps use it to download updates without a code.`;
  if (document.activeElement !== $("clText")) $("clText").value = JSON.stringify(st.changelog || {app: [], web: []}, null, 2);
}

function showNewCode(code, title) {
  $("newCodeTitle").textContent = title;
  $("newCodeText").textContent = code; $("newCode").classList.remove("hide");
  $("newCode").scrollIntoView({block: "nearest"});
}
async function replaceCode(c) {
  const extra = c.days ? ` It will expire ${c.days} day${c.days === 1 ? "" : "s"} from now.` : "";
  if (!window.confirm(`Replace the code for "${c.label}"? The old code and every download it unlocked stop working right away.${extra}`)) return;
  try {
    const r = await api("api/admin/codes/replace", "POST", {id: c.id});
    showNewCode(r.code, `Replacement code for "${c.label}" (copy it now; it won't be shown again):`);
    msg("codeMsg", "Code replaced. Give the new code to its owner.", true); load();
  } catch (x) { msg("codeMsg", x.message); }
}
function renderCodes(list) {
  $("noCodes").classList.toggle("hide", list.length > 0);
  const tb = $("codeRows"); tb.innerHTML = "";
  for (const c of list.slice().reverse()) {
    const tr = document.createElement("tr");
    const cell = (t, cls) => { const td = document.createElement("td"); td.textContent = t; if (cls) td.className = cls; tr.appendChild(td); return td; };
    cell(`${c.label} (…${c.hint})`);
    cell(c.expires ? new Date(c.expires).toLocaleDateString() : "Never");
    cell(`${c.uses}${c.maxUses ? " / " + c.maxUses : ""}`, "r");
    cell(c.revoked ? "Revoked" : c.usable ? "Active" : "Used up / expired");
    const act = cell("");
    const rb = document.createElement("button"); rb.className = "ghost small-btn"; rb.textContent = "Replace"; rb.onclick = () => replaceCode(c); act.appendChild(rb);
    if (!c.revoked) { const b = document.createElement("button"); b.className = "ghost small-btn"; b.textContent = "Revoke"; b.onclick = () => codeAction("revoke", c.id, `Revoke "${c.label}"? People who unlocked with it lose access.`); act.appendChild(b); }
    const d = document.createElement("button"); d.className = "ghost small-btn"; d.textContent = "Delete"; d.onclick = () => codeAction("delete", c.id, `Delete "${c.label}" permanently?`); act.appendChild(d);
    tb.appendChild(tr);
  }
}
async function codeAction(kind, id, question) {
  if (!window.confirm(question)) return;
  try { await api(`api/admin/codes/${kind}`, "POST", {id}); msg("codeMsg", kind === "revoke" ? "Code revoked." : "Code deleted.", true); load(); }
  catch (x) { msg("codeMsg", x.message); }
}

async function load() {
  let st;
  try { st = await api("api/admin/state"); }
  catch (e) { $("noServer").classList.remove("hide"); return; }
  if (st.setup) {
    show("setup");
    const {secret} = await api("api/admin/totp-secret");
    $("sSecret").textContent = secret.match(/.{4}/g).join(" ");
    $("sSecret").dataset.secret = secret;
    $("sOtp").href = `otpauth://totp/HC%20Driver:admin?secret=${secret}&issuer=HC%20Driver&period=30&digits=6`;
  } else if (st.login) show("login");
  else { show("dash"); render(st); }
}

$("setupForm").addEventListener("submit", async e => {
  e.preventDefault();
  if ($("sPw").value !== $("sPw2").value) return msg("setupErr", "Passwords don't match.");
  try {
    await api("api/admin/setup", "POST", {setupCode: $("sCode").value.trim(), password: $("sPw").value,
      totpSecret: $("sSecret").dataset.secret, totpCode: $("sTotp").value.trim()});
    $("sPw").value = $("sPw2").value = ""; load();
  } catch (x) { msg("setupErr", x.message); }
});
$("loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  try { await api("api/admin/login", "POST", {password: $("lPw").value, code: $("lCode").value.trim()}); $("lPw").value = $("lCode").value = ""; load(); }
  catch (x) { msg("loginErr", x.message); $("lCode").value = ""; }
});
$("logout").addEventListener("click", async () => { try { await api("api/admin/logout", "POST", {}); } catch (x) {} load(); });

$("codeForm").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("api/admin/codes", "POST", {label: $("cLabel").value, maxUses: Number($("cMax").value) || 0,
      expiresDays: Number($("cDays").value) || 0});
    showNewCode(r.code, `New code for "${r.entry.label}" (copy it now; it won't be shown again):`);
    $("cLabel").value = ""; msg("codeMsg", "Code generated.", true); load();
  } catch (x) { msg("codeMsg", x.message); }
});
$("copyCode").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("newCodeText").textContent); msg("codeMsg", "Copied.", true); } catch (x) { msg("codeMsg", "Select the code and copy it."); }
});

$("annForm").addEventListener("submit", async e => {
  e.preventDefault();
  try { await api("api/admin/announcement", "POST", {text: $("annText").value, level: $("annLevel").value, on: $("annOn").checked}); msg("annMsg", "Saved.", true); }
  catch (x) { msg("annMsg", x.message); }
});
$("mntForm").addEventListener("submit", async e => {
  e.preventDefault();
  try { await api("api/admin/maintenance", "POST", {on: $("mntOn").checked, message: $("mntText").value}); msg("mntMsg", $("mntOn").checked ? "Maintenance mode is ON." : "Site is live.", true); }
  catch (x) { msg("mntMsg", x.message); }
});
$("clSave").addEventListener("click", async () => {
  let obj; try { obj = JSON.parse($("clText").value); } catch (x) { return msg("clMsg", "That isn't valid JSON."); }
  try { await api("api/admin/changelog", "PUT", obj); msg("clMsg", "Changelog saved.", true); load(); }
  catch (x) { msg("clMsg", x.message); }
});
$("pwForm").addEventListener("submit", async e => {
  e.preventDefault();
  try { await api("api/admin/password", "POST", {current: $("pCur").value, password: $("pNew").value, code: $("pCode").value.trim()});
        $("pCur").value = $("pNew").value = $("pCode").value = ""; msg("pwMsg", "Password changed. Other sessions were logged out.", true); }
  catch (x) { msg("pwMsg", x.message); }
});

const b64 = s => btoa(String.fromCharCode(...new TextEncoder().encode(s)));
function upload(file, kind, meta) {
  return new Promise((ok, bad) => {
    const x = new XMLHttpRequest();
    x.open("POST", "api/admin/release");
    x.withCredentials = true;
    x.setRequestHeader("X-HC-Admin", "1");
    x.setRequestHeader("X-HC-Kind", kind);
    x.setRequestHeader("X-HC-Version", meta.version);
    if (kind === "zip") {
      x.setRequestHeader("X-HC-Title", b64(meta.title));
      x.setRequestHeader("X-HC-Notes", b64(JSON.stringify(meta.notes)));
      if (meta.sig) x.setRequestHeader("X-HC-Signature", meta.sig);
    }
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = e => { if (e.lengthComputable) $("rBar").style.width = Math.round(e.loaded / e.total * 100) + "%"; };
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) {} x.status === 200 ? ok(j) : bad(new Error(j.error || "upload failed")); };
    x.onerror = () => bad(new Error("network error"));
    x.send(file);
  });
}
$("relForm").addEventListener("submit", async e => {
  e.preventDefault();
  const version = $("rVer").value.trim();
  if (!/^v[AB]\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?$/.test(version)) return msg("relMsg", "Version must look like vA1.0.03 (patch note: vA1.0.03.1; the Beta: vB1.0.00).");
  const notes = $("rNotes").value.split("\n").map(s => s.trim()).filter(Boolean);
  const meta = {version, title: $("rTitle").value.trim(), notes, sig: $("rSig").value.trim()};
  $("rBarWrap").classList.remove("hide");
  try {
    $("rBar").style.width = "0"; msg("relMsg", "Uploading update package…", true);
    await upload($("rZip").files[0], "zip", meta);
    if ($("rDmg").files[0]) { $("rBar").style.width = "0"; msg("relMsg", "Uploading installer…", true); await upload($("rDmg").files[0], "dmg", meta); }
    msg("relMsg", `${version} is published.`, true); $("relForm").reset(); load();
  } catch (x) { msg("relMsg", x.message); }
});

load();
setInterval(() => { if (!$("dash").classList.contains("hide")) api("api/admin/state").then(st => st.ok ? render(st) : load()).catch(() => {}); }, 30000);
})();
