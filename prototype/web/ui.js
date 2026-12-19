// Billbo workspace: shared helpers, the page shell and the chat. Plain JavaScript, no libraries.
(function () {
  let t; try { t = localStorage.getItem("billbo_theme_v2"); } catch (e) {}
  if (t !== "light") t = "dark";  // dark is Billbo's default look
  document.documentElement.dataset.theme = t;
})();

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inr = n => (Number(n) < 0 ? "-₹" : "₹") + Math.abs(Math.round(Number(n) || 0)).toLocaleString("en-IN");
const fdate = s => s ? new Date(s + "T00:00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "No date";
const ftime = ts => new Date(ts * 1000).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
function ago(ts) {
  const s = Math.floor(Date.now() / 1000 - ts);
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} d ago`;
}

async function api(path, body) {
  const r = await fetch("/api/v2" + path, body === undefined ? { credentials: "same-origin" } :
    { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let j = {};
  try { j = await r.json(); } catch (e) {}
  if (r.status === 403 && /sign in/i.test(j.error || "")) { location.href = "/"; throw new Error("Please sign in."); }
  if (!r.ok) throw new Error(j.error || "Something went wrong. Try again.");
  return j;
}

function toast(msg, bad) {
  $$(".toast").forEach(x => x.remove());
  const d = document.createElement("div");
  d.className = "toast" + (bad ? " bad" : ""); d.setAttribute("role", "status"); d.textContent = msg;
  document.body.appendChild(d); setTimeout(() => d.remove(), bad ? 6000 : 3200);
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("billbo_theme_v2", next); } catch (e) {}
  const b = $("#themeBtn"); if (b) b.textContent = next === "dark" ? "Light theme" : "Dark theme";
}

async function signOut() { await api("/signout", {}); location.href = "/"; }

const reduceMotion = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
// Billbo's mark: a lime bill with a torn edge, two printed lines and a tick ("your bills, sorted").
const LOGO_MARK = `<svg class="mark" viewBox="5 4 22 24" aria-hidden="true"><path d="M9 5.5h14a2 2 0 0 1 2 2V26l-2.5-1.8L20 26l-2.5-1.8L15 26l-2.5-1.8L10 26 7 24.2V7.5a2 2 0 0 1 2-2z" fill="#86C232"/><path d="M11 10.5h10M11 14.5h7" stroke="#222629" stroke-width="2" stroke-linecap="round"/><path d="M11.5 19.4l2.4 2.4 5.2-5.3" fill="none" stroke="#222629" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const brandHTML = (tag = true) => `<a class="brand" href="/">${LOGO_MARK}<span class="wm"><b>Billbo</b>${tag ? "<span>No more bag of bills</span>" : ""}</span></a>`;

// A figure that counts up once when a page first shows it (skipped when the user prefers less motion).
function countUp(el, value, ms = 700) {
  if (!el) return;
  if (reduceMotion()) { el.textContent = inr(value); return; }
  const t0 = performance.now();
  const step = now => { const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = inr(Math.round(value * e)); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

// Placeholder blocks shaped like the page that is loading.
const skeleton = () => `<div class="skel" aria-busy="true" aria-label="Loading"><div class="b w40"></div><div class="b w60 thin"></div>
  <div class="grid2"><div class="b tall"></div><div class="b tall"></div></div></div>`;

// ---- the background grid: faint ledger lines that light up in lime around the pointer ----
function bgGrid() {
  if ($("canvas.grid-bg")) return;
  const cv = document.createElement("canvas"); cv.className = "grid-bg"; cv.setAttribute("aria-hidden", "true");
  document.body.prepend(cv);
  const ctx = cv.getContext("2d"), base = document.createElement("canvas"), bctx = base.getContext("2d");
  const GAP = 32, R = 170;
  let w = 0, h = 0, dpr = 1, px = -9999, py = -9999, ripples = [], frame = 0, colors = {};
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const rgba = (hex, a) => { const m = hex.replace("#", ""), n = parseInt(m.length === 3 ? m.replace(/./g, "$&$&") : m, 16);
    return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
  function paintBase() {
    colors = { line: css("--rule") || "#474B4F", hi: css("--green") || "#86C232" };
    dpr = Math.min(window.devicePixelRatio || 1, 2); w = innerWidth; h = innerHeight;
    for (const c of [cv, base]) { c.width = w * dpr; c.height = h * dpr; }
    cv.style.width = w + "px"; cv.style.height = h + "px";
    bctx.setTransform(dpr, 0, 0, dpr, 0, 0); bctx.clearRect(0, 0, w, h);
    bctx.strokeStyle = rgba(colors.line, .28); bctx.lineWidth = 1; bctx.beginPath();
    for (let x = .5; x < w; x += GAP) { bctx.moveTo(x, 0); bctx.lineTo(x, h); }
    for (let y = .5; y < h; y += GAP) { bctx.moveTo(0, y); bctx.lineTo(w, y); }
    bctx.stroke();
    bctx.fillStyle = rgba(colors.line, .55);
    for (let x = .5; x < w; x += GAP) for (let y = .5; y < h; y += GAP) bctx.fillRect(x - 1, y - 1, 2, 2);
    draw();
  }
  function glow(cx, cy, radius, strength) {  // lines and dots near (cx, cy) take the lime colour
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
    g.addColorStop(0, rgba(colors.hi, .55 * strength)); g.addColorStop(1, rgba(colors.hi, 0));
    ctx.strokeStyle = g; ctx.lineWidth = 1; ctx.beginPath();
    const x0 = Math.max(.5, Math.floor((cx - radius) / GAP) * GAP + .5), x1 = Math.min(w, cx + radius);
    const y0 = Math.max(.5, Math.floor((cy - radius) / GAP) * GAP + .5), y1 = Math.min(h, cy + radius);
    for (let x = x0; x <= x1; x += GAP) { ctx.moveTo(x, cy - radius); ctx.lineTo(x, cy + radius); }
    for (let y = y0; y <= y1; y += GAP) { ctx.moveTo(cx - radius, y); ctx.lineTo(cx + radius, y); }
    ctx.stroke();
    for (let x = x0; x <= x1; x += GAP) for (let y = y0; y <= y1; y += GAP) {
      const d = Math.hypot(x - cx, y - cy); if (d > radius) continue;
      const k = (1 - d / radius) * strength, s = 2 + 3 * k;
      ctx.fillStyle = rgba(colors.hi, .25 + .75 * k); ctx.fillRect(x - s / 2, y - s / 2, s, s);
    }
  }
  function draw() {
    frame = 0;
    ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, cv.width, cv.height); ctx.drawImage(base, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (px > -999) glow(px, py, R, 1);
    const now = performance.now();
    ripples = ripples.filter(r => now - r.t < 900);
    for (const r of ripples) {  // a ring of light that spreads from a click
      const k = (now - r.t) / 900, rad = 40 + k * 260;
      ctx.strokeStyle = rgba(colors.hi, .45 * (1 - k)); ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(r.x, r.y, rad, 0, Math.PI * 2); ctx.stroke();
    }
    if (ripples.length) ask();
  }
  const ask = () => { if (!frame) frame = requestAnimationFrame(draw); };
  const calm = () => reduceMotion() || !matchMedia("(hover: hover)").matches;
  addEventListener("pointermove", e => { if (calm()) return; px = e.clientX; py = e.clientY; ask(); }, { passive: true });
  document.addEventListener("pointerleave", () => { px = py = -9999; ask(); });
  addEventListener("pointerdown", e => { if (calm()) return; ripples.push({ x: e.clientX, y: e.clientY, t: performance.now() }); ask(); }, { passive: true });
  addEventListener("resize", () => paintBase());
  new MutationObserver(paintBase).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  paintBase();
}

// ---- the command palette: Ctrl+K (or /) to jump to any page, client or action ----
let paletteSource = () => [];
function openPalette() {
  if ($(".palette")) return;
  const dlg = document.createElement("dialog"); dlg.className = "palette";
  dlg.innerHTML = `<input type="text" placeholder="Jump to a page, a client or an action" aria-label="Search pages and actions" autocomplete="off">
    <ul role="listbox"></ul><p class="keys"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Esc</kbd> close</span></p>`;
  document.body.appendChild(dlg);
  const input = $("input", dlg), list = $("ul", dlg);
  let items = [], shown = [], at = 0;
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    shown = items.filter(i => !q || (i.label + " " + (i.hint || "") + " " + (i.group || "")).toLowerCase().includes(q)).slice(0, 12);
    at = Math.min(at, Math.max(shown.length - 1, 0));
    list.innerHTML = shown.map((i, n) => `<li role="option" data-n="${n}" aria-selected="${n === at}"><span>${esc(i.label)}${i.hint ? `<small>${esc(i.hint)}</small>` : ""}</span><em>${esc(i.group || "")}</em></li>`).join("")
      || '<li class="none">Nothing matches. Try a page name like "bills", or a client\'s name.</li>';
  };
  const go = i => { dlg.close(); if (!i) return; if (i.href) location.href = i.href; if (i.run) i.run(); };
  input.oninput = () => { at = 0; draw(); };
  input.onkeydown = e => {
    if (e.key === "ArrowDown") { at = Math.min(at + 1, shown.length - 1); draw(); e.preventDefault(); }
    if (e.key === "ArrowUp") { at = Math.max(at - 1, 0); draw(); e.preventDefault(); }
    if (e.key === "Enter") { e.preventDefault(); go(shown[at]); }
  };
  list.onclick = e => { const li = e.target.closest("[data-n]"); if (li) go(shown[+li.dataset.n]); };
  dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
  dlg.addEventListener("close", () => dlg.remove());
  dlg.showModal(); input.focus();
  Promise.resolve(paletteSource()).then(x => { items = x; draw(); });
  draw();
}
document.addEventListener("keydown", e => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || "")) || e.target.isContentEditable;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
  else if (e.key === "/" && !typing && !$("dialog[open]")) { e.preventDefault(); openPalette(); }
});

// The page shell: sidebar with who is signed in and the sections; returns the work area.
function shell({ who, sub, nav, extra = "", commands }) {
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform || "");
  document.body.innerHTML = `<div class="shell"><aside class="side" aria-label="Sections">
    ${brandHTML()}
    <div class="who"><div class="n">${esc(who)}</div><div class="s">${esc(sub)}</div></div>
    <button class="jump" type="button" id="jumpBtn"><span>Search or jump to…</span><kbd>${isMac ? "⌘" : "Ctrl"} K</kbd></button>
    <nav class="nav">${nav.map(n => `<a href="#${n.id}" data-id="${n.id}">${esc(n.label)}<span class="count" data-count="${n.id}" hidden></span></a>`).join("")}</nav>
    <div class="foot">${extra}<button id="themeBtn" type="button">${document.documentElement.dataset.theme === "dark" ? "Light theme" : "Dark theme"}</button>
    <button id="outBtn" type="button">Sign out</button></div></aside><main class="work" id="work" tabindex="-1"></main></div>`;
  $("#themeBtn").onclick = toggleTheme; $("#outBtn").onclick = signOut; $("#jumpBtn").onclick = openPalette;
  bgGrid();
  paletteSource = async () => [
    ...nav.map(n => ({ label: n.label, group: "Page", href: "#" + n.id })),
    ...(commands ? await commands() : []),
    { label: document.documentElement.dataset.theme === "dark" ? "Switch to the light theme" : "Switch to the dark theme", group: "Action", run: toggleTheme },
    { label: "Sign out", group: "Action", run: signOut }];
  return $("#work");
}
function markNav(id) { $$(".nav a").forEach(a => a.dataset.id === id ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")); }
function setCount(id, n) { const c = $(`[data-count="${id}"]`); if (c) { c.hidden = !n; c.textContent = n; } }

// A form in a dialog. fields: [{name,label,type,options,value,full,hint,required,step}]. onSave(data) may throw.
function dialogForm({ title, fields, save = "Save", onSave, extra = "" }) {
  const dlg = document.createElement("dialog");
  const input = f => {
    const v = f.value ?? "";
    if (f.type === "select") return `<select name="${f.name}" ${f.required ? "required" : ""}>${f.options.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    if (f.type === "textarea") return `<textarea name="${f.name}" rows="3">${esc(v)}</textarea>`;
    return `<input name="${f.name}" type="${f.type || "text"}" value="${esc(v)}" ${f.required ? "required" : ""} ${f.step ? `step="${f.step}"` : ""} ${f.placeholder ? `placeholder="${esc(f.placeholder)}"` : ""} autocomplete="off">`;
  };
  dlg.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2><div class="form">${fields.map(f =>
    `<label class="f ${f.full ? "full" : ""}">${esc(f.label)}${input(f)}${f.hint ? `<span class="hint">${esc(f.hint)}</span>` : ""}</label>`).join("")}</div>
    ${extra}<p class="err" aria-live="polite"></p><div class="end"><button type="button" class="quiet" value="cancel">Cancel</button><button type="submit">${esc(save)}</button></div></form>`;
  document.body.appendChild(dlg);
  dlg.querySelector("button.quiet").onclick = () => dlg.close();
  dlg.addEventListener("close", () => dlg.remove());
  dlg.querySelector("form").onsubmit = async e => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target).entries());
    const btn = e.target.querySelector("button[type=submit]"); btn.disabled = true;
    try { await onSave(data, dlg); dlg.close(); } catch (err) { dlg.querySelector(".err").textContent = err.message; }
    finally { btn.disabled = false; }
  };
  dlg.showModal();
  return dlg;
}
function confirmBox(title, text, yes, onYes) {
  return dialogForm({ title, fields: [], save: yes, extra: `<p>${esc(text)}</p>`, onSave: onYes });
}

const statusMark = s => ({ posted: '<span class="mark ok">Counted</span>', needs_review: '<span class="mark warn">Needs review</span>',
  void: '<span class="mark">Removed</span>' }[s] || `<span class="mark">${esc(s)}</span>`);
const PLAN_NAMES = { free: "Free plan", plus: "Billbo Plus", ultra: "Billbo Ultra" };
const planName = p => PLAN_NAMES[p] || p;
const planTag = (p, free = "") => p === "ultra" ? '<span class="tag ultra">Ultra</span>' : p === "plus" ? '<span class="tag plus">Plus</span>' : free;
const PLAN_OPTIONS = [["free", "Free"], ["plus", "Billbo Plus"], ["ultra", "Billbo Ultra (Billbom, the AI Accountant)"]];
const draftLabel = d => ({ eway: "E-way bill draft", notice_pack: "GST notice", bill_photo: "Bill photo to enter", supplier_reminder: "Supplier reminder", question: "Question for the accountant" }[d.kind] || d.kind);
const draftStatus = s => ({ needs_vehicle: '<span class="mark warn">Waiting for vehicle number</span>', ready: '<span class="mark ok">Ready to generate on the portal</span>',
  sent_to_accountant: '<span class="mark warn">With the accountant</span>', generated_simulated: '<span class="mark ok">Generated (simulated)</span>',
  approved_by_owner: '<span class="mark ok">Drafted for the owner to forward</span>', drafted: '<span class="mark warn">Drafted, not sent</span>',
  sent: '<span class="mark ok">Sent on WhatsApp</span>', sending: '<span class="mark warn">Sending</span>', dismissed: '<span class="mark">Not sent</span>', answered: '<span class="mark ok">Answered</span>' }[s] || `<span class="mark">${esc(s)}</span>`);

function dueList(deadlines) {
  return deadlines.map(d => {
    const n = Math.abs(d.days_left), days = `${n} day${n === 1 ? "" : "s"}`;
    const when = d.days_left > 0 ? `in ${days}` : d.days_left === 0 ? "today" : `date passed ${days} ago`;
    const [day, mon] = d.label.split(" ");
    const level = d.days_left < 0 ? "past" : d.days_left <= 3 ? "soon" : "later";
    const fill = d.days_left < 0 ? 100 : Math.max(6, 100 - Math.round(d.days_left / 20 * 100));  // fuller as the date nears
    return `<div class="due ${level}"><div class="d"><b>${esc(day)}</b>${esc(mon)}</div><div class="w"><div>${esc(d.title)}</div><div class="small muted">${when}</div>
      <div class="meter" aria-hidden="true"><i style="width:${fill}%"></i></div></div></div>`;
  }).join("");
}

// ---- chat: the same conversation the phone sees (Telegram, WhatsApp) ----
const b64 = buf => { let s = "", a = new Uint8Array(buf); for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768)); return btoa(s); };
async function shrinkPhoto(file) {
  if (!file.type.startsWith("image/") || file.type === "image/heic") return [file.type, await file.arrayBuffer()];
  const img = await createImageBitmap(file), k = Math.min(1, 2000 / Math.max(img.width, img.height));
  const c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.88));
  return ["image/jpeg", await blob.arrayBuffer()];
}
function wavFrom(chunks, rate) {  // 16 kHz mono WAV, which every speech model reads
  const n = chunks.reduce((a, c) => a + c.length, 0), all = new Float32Array(n); let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  const step = rate / 16000, len = Math.floor(n / step), buf = new ArrayBuffer(44 + len * 2), v = new DataView(buf);
  const str = (p, s) => { for (let i = 0; i < s.length; i++) v.setUint8(p + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + len * 2, true); str(8, "WAVE"); str(12, "fmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data"); v.setUint32(40, len * 2, true);
  for (let i = 0; i < len; i++) { const x = Math.max(-1, Math.min(1, all[Math.floor(i * step)])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true); }
  return buf;
}

// WhatsApp-style ticks on your own bubbles: a clock while sending, ✓ once the server has it, ✓✓ once the
// other side (`reply`, a selector) has answered after it. Worked out from the bubbles on screen, so history
// loaded on the first poll shows the right state too. The glyph comes from CSS off data-s, so a tick changing
// is an attribute change, which the chat's aria-live region does not keep reading out.
const TICK_LABEL = { wait: "Sending", sent: "Sent", read: "Replied to" };
function markTicks(box, mine, reply) {
  let replied = false;
  $$(".msg", box).reverse().forEach(b => {
    if (b.matches(reply) && !b.matches(".typing, .pending")) { replied = true; return; }
    if (!b.matches(mine)) return;
    const time = $("time", b); if (!time) return;
    const t = $(".tick", time) || time.appendChild(Object.assign(document.createElement("span"), { className: "tick" }));
    const s = b.matches(".failed") ? "" : b.matches(".pending") ? "wait" : replied ? "read" : "sent";
    t.hidden = !s;
    if (t.dataset.s !== s) { t.dataset.s = s; t.setAttribute("role", "img"); t.setAttribute("aria-label", TICK_LABEL[s] || ""); }
  });
}
// a send that failed: the bubble stays, dashed, with "Not sent · Retry". Retry takes it away and sends again
// through the same path (`retry` closes over the original text or photo/voice payload, kept only as long as this
// bubble exists), so the new attempt shows at the end like any new message and there is never a duplicate.
function markFailed(b, retry) {
  b.classList.remove("pending"); b.classList.add("failed");
  b.insertAdjacentHTML("beforeend", `<span class="retry">Not sent · <button type="button" class="link" aria-label="Not sent. Retry sending this message">Retry</button></span>`);
  $(".retry button", b).onclick = () => { b.remove(); retry(); };
}
// Tap-to-answer buttons under a Billbo message (m.buttons: JSON [{label, reply}]). A tap sends the reply word
// exactly as if it were typed. Only the newest message's buttons stay: older ones go once anything follows them.
function quickReplies(m) {
  let b = []; try { b = JSON.parse(m.buttons || "[]") || []; } catch (e) {}
  return m.sender === "billbo" && b.length ? `<div class="qr" role="group" aria-label="Quick replies">${b.map(x =>
    `<button type="button" class="chip" data-reply="${esc(x.reply)}">${esc(x.label)}</button>`).join("")}</div>` : "";
}
function keepLatestReplies(box) {
  $$(".qr", box).forEach(q => { let n = q.nextElementSibling; while (n && n.matches(".typing")) n = n.nextElementSibling; if (n) q.remove(); });
}

// mode "owner": talk to Billbo (text, photo/PDF, voice). mode "accountant": read the client's chat and write to them.
function mountChat(el, { mode, ownerId, onChange, placeholder, chips = [] }) {
  el.innerHTML = `<div class="chat"><div class="msgs" aria-live="polite"></div><div class="status"></div>
    ${chips.length ? `<div class="chips" aria-label="Quick messages">${chips.map((c, n) => `<button type="button" class="chip" data-n="${n}">${esc(c.label)}</button>`).join("")}</div>` : ""}
    <form class="bar">${mode === "owner" ? `<label class="btn quiet" title="Send a bill or notice photo, or a PDF bill">Photo or PDF<input type="file" accept="image/*,application/pdf" hidden></label>
    <button type="button" class="quiet rec">Record</button>` : ""}
    <input type="text" maxlength="1500" autocomplete="off" aria-label="Message" placeholder="${esc(placeholder || "Type a message")}"><button type="submit">Send</button></form></div>`;
  const box = $(".msgs", el), status = $(".status", el), input = $("input[type=text]", el);
  let last = 0, busy = false, stopped = false, rec = null, first = true, waitLine = "";
  const q = ownerId ? `&owner_id=${ownerId}` : "";
  const who = m => m.sender === "owner" ? "You" : m.sender === "accountant" ? (m.agent || "Accountant") :
    /^Billbom/.test(m.agent || "") ? m.agent : (m.agent ? `Billbo, ${m.agent}` : "Billbo");
  const label = m => mode === "accountant" && m.sender === "owner" ? "Client" : who(m);
  const self = mode === "owner" ? "owner" : "accountant";  // whose messages this chat sends
  // ✓✓ means answered: by Billbo or the accountant for the owner, by the client for the accountant
  const ticks = () => markTicks(box, `.msg.${self}`, mode === "owner" ? ".msg.billbo, .msg.accountant" : ".msg.owner");
  // the "working" dots always stay the last bubble: our own messages go above them, a reply replaces them
  function place(html, mine) {  // returns the new bubble
    const typing = $(".typing", box);
    if (typing && mine) { typing.insertAdjacentHTML("beforebegin", html); return typing.previousElementSibling; }
    if (typing) typing.remove(); box.insertAdjacentHTML("beforeend", html); return box.lastElementChild;
  }
  // a voice reply (billbo/voice.py) plays under Billbo's bubble; the clip may be ready just after the text
  const player = id => `<audio controls preload="none" src="/api/v2/voice/${+id}" aria-label="Billbo's voice reply"></audio>`;
  function addPlayer(id) {
    const b = $(`.msg[data-id="${+id}"]`, box);
    if (b && !$("audio", b)) { $("time", b).insertAdjacentHTML("beforebegin", player(id)); box.scrollTop = box.scrollHeight; }
  }
  async function poll() {
    if (busy || stopped) return; busy = true;
    try {
      const d = await api(`/messages?after=${last}${q}`);
      for (const m of d.messages) {
        last = Math.max(last, m.id);
        const mine = m.sender === self, echo = mine && $(".msg.pending", box);
        const msg = `<div class="msg ${esc(m.sender)}${m.kind === "billbom" ? " k-billbom" : ""}${first || echo ? "" : " new"}" data-id="${m.id}"><span class="by">${esc(label(m))}</span>${esc(m.text)}${m.voice ? player(m.id) : ""}<time>${ftime(m.ts)}</time></div>${mode === "owner" ? quickReplies(m) : ""}`;
        if (echo) echo.outerHTML = msg;  // the server's copy of a message we already showed
        else place(msg, mine);
      }
      first = false; ticks(); keepLatestReplies(box);
      if (waitLine) status.textContent = d.working || waitLine;  // live: "Reading the bill…", "Billbo Assistant is writing…"
      if (d.messages.length) { box.scrollTop = box.scrollHeight; onChange && onChange(); }
    } catch (e) { status.textContent = e.message; } finally { busy = false; }
  }
  async function send(fn, waiting, shown) {
    // what was sent shows at once, then a "Billbo is typing" bubble under it while the agents work
    const mine = shown && place(`<div class="msg ${self} pending new"><span class="by">${mode === "owner" ? "You" : "Accountant"}</span>${esc(shown)}<time>${ftime(Date.now() / 1000)}</time></div>`, true);
    keepLatestReplies(box); ticks(); status.textContent = waitLine = waiting; const t = setInterval(poll, 400);
    document.dispatchEvent(new CustomEvent("billbo:working"));  // Billbom (the mascot) switches to its active look
    if (!$(".typing", box)) box.insertAdjacentHTML("beforeend", `<div class="msg billbo typing" aria-label="${mode === "owner" ? "Billbo is working" : "Sending"}"><i></i><i></i><i></i></div>`);
    box.scrollTop = box.scrollHeight;
    let failed = false, spoken = null;
    try { const r = await fn(); spoken = r && r.voice; waitLine = ""; status.textContent = ""; } catch (e) { waitLine = ""; status.textContent = e.message; failed = true; }
    finally {
      clearInterval(t); while (busy) await new Promise(r => setTimeout(r, 30)); await poll();
      const ty = $(".typing", box); if (ty) ty.remove();
      if (spoken) addPlayer(spoken);
      // still pending: the poll never brought the server's copy back (it failed, or it went but is not listed)
      if (mine && mine.matches(".pending")) failed ? markFailed(mine, () => { input.focus(); send(fn, waiting, shown); }) : mine.classList.remove("pending");
      ticks();
      document.dispatchEvent(new CustomEvent("billbo:done"));
    }
  }
  box.addEventListener("click", e => { const b = e.target.closest(".qr button"); if (b) { input.value = b.dataset.reply; $("form", el).requestSubmit(); } });
  $$(".chip", el).forEach(b => b.onclick = () => { const c = chips[+b.dataset.n]; if (c.run) return c.run(); input.value = c.text; $("form", el).requestSubmit(); });
  $("form", el).onsubmit = e => {
    e.preventDefault(); const text = input.value.trim(); if (!text) return; input.value = "";
    if (mode === "owner") send(() => api("/chat", { text }), "Billbo is working on it…", text);
    else send(() => api("/note", { owner_id: ownerId, text }).then(r => { if (r.sent_to && r.sent_to.length) toast("Sent. Also delivered to the client's Telegram."); }), "Sending…", text);
  };
  if (mode === "owner") {
    $("input[type=file]", el).onchange = async e => {
      const f = e.target.files[0]; e.target.value = ""; if (!f) return;
      const [mime, buf] = await shrinkPhoto(f);
      send(() => api("/chat/media", { kind: "photo", mime, data: b64(buf) }), "Reading the bill…", f.type === "application/pdf" ? "PDF: " + f.name : "Photo");
    };
    const recBtn = $(".rec", el);
    const stopRec = async () => {
      if (!rec) return; const r = rec; rec = null; clearTimeout(r.timer);
      r.proc.disconnect(); r.stream.getTracks().forEach(t => t.stop());
      const rate = r.ctx.sampleRate; await r.ctx.close(); recBtn.textContent = "Record";
      if (Date.now() - r.started < 700) { status.textContent = "Too short. Hold on a little longer."; return; }
      send(() => api("/chat/media", { kind: "audio", mime: "audio/wav", data: b64(wavFrom(r.chunks, rate)) }), "Listening…", "Voice note");
    };
    recBtn.onclick = async () => {
      if (rec) return stopRec();
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const ctx = new (window.AudioContext || window.webkitAudioContext)(), src = ctx.createMediaStreamSource(stream);
        const proc = ctx.createScriptProcessor(4096, 1, 1), chunks = [];
        proc.onaudioprocess = ev => chunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
        src.connect(proc); proc.connect(ctx.destination);
        rec = { stream, ctx, proc, chunks, started: Date.now(), timer: setTimeout(stopRec, 60000) };
        recBtn.textContent = "Stop and send"; status.textContent = "Recording. Speak in any language, up to 60 seconds.";
      } catch (err) { status.textContent = "Microphone not available: " + err.message; }
    };
  }
  poll(); const timer = setInterval(poll, 2500);
  return { stop() { stopped = true; clearInterval(timer); if (rec) rec.stream.getTracks().forEach(t => t.stop()); }, poll };
}

// ---------- Tally export (owner's Bills page and the accountant's client Bills tab) ----------
// A "Download for Tally" button plus a fold-out with the month, the review option, the ledgers file and
// how to import. mountTally wires the links; the accountant passes ownerId, the owner's session picks itself.
function tallyPanel() {
  return `<details class="tally"><summary class="btn quiet">Download for Tally</summary><div class="tally-body">
    <p class="small">A Tally XML file of this month's purchase and sales vouchers, with CGST/SGST or IGST already split. Void bills are left out.</p>
    <div class="actions"><label class="small">Month <input type="month" data-tally="period" aria-label="Month to export"></label>
      <label class="small"><input type="checkbox" data-tally="review"> Include bills still waiting for review</label></div>
    <div class="actions" style="margin-top:8px"><a class="btn" data-tally-link="" href="#">Vouchers for Tally</a><a class="btn quiet" data-tally-link="_masters" href="#">Ledgers for Tally</a></div>
    <p class="small muted">To import: open the company in TallyPrime or Tally.ERP 9. First time only, Gateway of Tally &gt; Import &gt; Masters and pick the ledgers file. Then Gateway of Tally &gt; Import &gt; Transactions (Vouchers) and pick the vouchers file. Leave the month empty for the month Billbo is preparing now.</p>
  </div></details>`;
}
function mountTally(root, ownerId) {
  const box = root.querySelector(".tally"); if (!box) return;
  const draw = () => {
    const qs = new URLSearchParams();
    if (ownerId) qs.set("owner_id", ownerId);
    const month = box.querySelector('[data-tally="period"]').value; if (month) qs.set("period", month);
    if (box.querySelector('[data-tally="review"]').checked) qs.set("review", "include");
    box.querySelectorAll("[data-tally-link]").forEach(a => a.href = `/api/v2/export/tally${a.dataset.tallyLink}.xml?${qs}`);
  };
  box.querySelectorAll("[data-tally]").forEach(x => x.onchange = draw);
  draw();
}
