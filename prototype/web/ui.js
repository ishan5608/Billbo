// Billbo workspace: shared helpers, the page shell and the chat. Plain JavaScript, no libraries.
(function () {
  let t; try { t = localStorage.getItem("billbo_theme"); } catch (e) {}
  if (!t) t = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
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
  try { localStorage.setItem("billbo_theme", next); } catch (e) {}
  const b = $("#themeBtn"); if (b) b.textContent = next === "dark" ? "Light theme" : "Dark theme";
}

async function signOut() { await api("/signout", {}); location.href = "/"; }

// The page shell: sidebar with who is signed in and the sections; returns the work area.
function shell({ who, sub, nav, extra = "" }) {
  document.body.innerHTML = `<div class="shell"><aside class="side" aria-label="Sections">
    <a class="brand" href="/"><b>Billbo</b><span>No more bag of bills</span></a>
    <div class="who"><div class="n">${esc(who)}</div><div class="s">${esc(sub)}</div></div>
    <nav class="nav">${nav.map(n => `<a href="#${n.id}" data-id="${n.id}">${esc(n.label)}<span class="count" data-count="${n.id}" hidden></span></a>`).join("")}</nav>
    <div class="foot">${extra}<button id="themeBtn" type="button">${document.documentElement.dataset.theme === "dark" ? "Light theme" : "Dark theme"}</button>
    <button id="outBtn" type="button">Sign out</button></div></aside><main class="work" id="work" tabindex="-1"></main></div>`;
  $("#themeBtn").onclick = toggleTheme; $("#outBtn").onclick = signOut;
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
const PLAN_OPTIONS = [["free", "Free"], ["plus", "Billbo Plus"], ["ultra", "Billbo Ultra (Master Accountant)"]];
const draftLabel = d => ({ eway: "E-way bill draft", notice_pack: "GST notice", bill_photo: "Bill photo to enter", supplier_reminder: "Supplier reminder", question: "Question for the accountant" }[d.kind] || d.kind);
const draftStatus = s => ({ needs_vehicle: '<span class="mark warn">Waiting for vehicle number</span>', ready: '<span class="mark ok">Ready to generate on the portal</span>',
  sent_to_accountant: '<span class="mark warn">With the accountant</span>', generated_simulated: '<span class="mark ok">Generated (simulated)</span>',
  approved_by_owner: '<span class="mark ok">Drafted for the owner to forward</span>', answered: '<span class="mark ok">Answered</span>' }[s] || `<span class="mark">${esc(s)}</span>`);

function dueList(deadlines) {
  return deadlines.map(d => {
    const n = Math.abs(d.days_left), days = `${n} day${n === 1 ? "" : "s"}`;
    const when = d.days_left > 0 ? `in ${days}` : d.days_left === 0 ? "today" : `date passed ${days} ago`;
    const [day, mon] = d.label.split(" ");
    return `<div class="due ${d.days_left < 0 ? "past" : ""}"><div class="d"><b>${esc(day)}</b>${esc(mon)}</div><div><div>${esc(d.title)}</div><div class="small muted">${when}</div></div></div>`;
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

// mode "owner": talk to Billbo (text, photo/PDF, voice). mode "accountant": read the client's chat and write to them.
function mountChat(el, { mode, ownerId, onChange, placeholder }) {
  el.innerHTML = `<div class="chat"><div class="msgs" aria-live="polite"></div><div class="status"></div>
    <form class="bar">${mode === "owner" ? `<label class="btn quiet" title="Send a bill or notice photo, or a PDF bill">Photo or PDF<input type="file" accept="image/*,application/pdf" hidden></label>
    <button type="button" class="quiet rec">Record</button>` : ""}
    <input type="text" maxlength="1500" autocomplete="off" aria-label="Message" placeholder="${esc(placeholder || "Type a message")}"><button type="submit">Send</button></form></div>`;
  const box = $(".msgs", el), status = $(".status", el), input = $("input[type=text]", el);
  let last = 0, busy = false, stopped = false, rec = null;
  const q = ownerId ? `&owner_id=${ownerId}` : "";
  const who = m => m.sender === "owner" ? "You" : m.sender === "accountant" ? (m.agent || "Accountant") : (m.agent ? `Billbo, ${m.agent}` : "Billbo");
  const label = m => mode === "accountant" && m.sender === "owner" ? "Client" : who(m);
  async function poll() {
    if (busy || stopped) return; busy = true;
    try {
      const d = await api(`/messages?after=${last}${q}`);
      for (const m of d.messages) {
        last = Math.max(last, m.id);
        box.insertAdjacentHTML("beforeend", `<div class="msg ${esc(m.sender)}"><span class="by">${esc(label(m))}</span>${esc(m.text)}<time>${ftime(m.ts)}</time></div>`);
      }
      if (d.messages.length) { box.scrollTop = box.scrollHeight; onChange && onChange(); }
    } catch (e) { status.textContent = e.message; } finally { busy = false; }
  }
  async function send(fn, waiting) {
    status.textContent = waiting; const t = setInterval(poll, 800);
    try { await fn(); status.textContent = ""; } catch (e) { status.textContent = e.message; } finally { clearInterval(t); poll(); }
  }
  $("form", el).onsubmit = e => {
    e.preventDefault(); const text = input.value.trim(); if (!text) return; input.value = "";
    if (mode === "owner") send(() => api("/chat", { text }), "Billbo is working on it…");
    else send(() => api("/note", { owner_id: ownerId, text }).then(r => { if (r.sent_to && r.sent_to.length) toast("Sent. Also delivered to the client's Telegram."); }), "Sending…");
  };
  if (mode === "owner") {
    $("input[type=file]", el).onchange = async e => {
      const f = e.target.files[0]; e.target.value = ""; if (!f) return;
      const [mime, buf] = await shrinkPhoto(f);
      send(() => api("/chat/media", { kind: "photo", mime, data: b64(buf) }), "Reading the bill…");
    };
    const recBtn = $(".rec", el);
    const stopRec = async () => {
      if (!rec) return; const r = rec; rec = null; clearTimeout(r.timer);
      r.proc.disconnect(); r.stream.getTracks().forEach(t => t.stop());
      const rate = r.ctx.sampleRate; await r.ctx.close(); recBtn.textContent = "Record";
      if (Date.now() - r.started < 700) { status.textContent = "Too short. Hold on a little longer."; return; }
      send(() => api("/chat/media", { kind: "audio", mime: "audio/wav", data: b64(wavFrom(r.chunks, rate)) }), "Listening…");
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
