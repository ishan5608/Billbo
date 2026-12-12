// Billbom: Billbo's Master Accountant as a mascot that floats around the owner's workspace.
//
// Two looks (web/mascot): v1 while Billbom is idle and only shows the mood of the books; v2 while it is
// active: chatting in its window, or working on a message from the main chat. Four moods, one creature each:
// ready = lobster, thinking = octopus, happy = sea turtle, alert = pufferfish. The mood comes from
// GET /api/v2/billbom (computed from the owner's own figures, no AI). Tapping Billbom opens its chat window,
// the same as typing "/Billbom <question>" in Telegram, WhatsApp or the chat page.
const Billbom = (() => {
  const FILES = { ready: "master", thinking: "master-thinking", happy: "master-happy", alert: "master-alert" };
  const MOODS = { ready: "Ready", thinking: "Waiting on something", happy: "All clear", alert: "Needs you" };
  const src = (ver, mood) => `/mascot/${ver === "v2" ? "v2/" : ""}${FILES[mood] || FILES.ready}.svg`;
  const strip = t => String(t || "").replace(/^\s*\/billbom(?:@\w+)?[\s:,.-]*/i, "");
  const POS_KEY = "billbom_pos_v1";

  let el, btn, imgs, say, win, info = { mood: "ready", line: "", points: [], ultra: false, messages: [] };
  let look = { ver: "", mood: "" }, open = false, working = 0, flash = null, flashTimer = 0;
  let pos = { x: -1, y: -1 }, parked = 0, wanderTimer = 0, moodTimer = 0, chatTimer = 0, last = 0, busy = false;
  let opts = {}, flip = 0, near = 0;

  const calm = () => reduceMotion();
  const mobile = () => innerWidth <= 900;
  const size = () => (open ? (mobile() ? 76 : 92) : (mobile() ? 72 : 88));

  // ---------- the look: which creature, which version ----------
  function wanted() {
    if (working) return { ver: "v2", mood: "thinking" };
    if (flash) return { ver: "v2", mood: flash };
    if (open) return { ver: "v2", mood: "ready" };
    return { ver: "v1", mood: info.mood };
  }
  function render() {
    const w = wanted();
    el.dataset.ver = w.ver; el.dataset.mood = w.mood;
    const label = open ? "Billbom, your Master Accountant. Close the chat" :
      `Billbom, your Master Accountant. ${MOODS[info.mood]}: ${info.line} Open the chat`;
    btn.setAttribute("aria-label", label);
    if (w.ver === look.ver && w.mood === look.mood) return;
    const switched = look.ver && look.ver !== w.ver;
    look = w;
    const next = imgs[flip ^= 1], prev = imgs[flip ^ 1], url = src(w.ver, w.mood);
    next.onload = () => { if (next.getAttribute("src") !== url) return; next.classList.add("on"); prev.classList.remove("on"); };
    next.setAttribute("src", url);
    if (switched && !calm()) { el.classList.remove("switch"); void el.offsetWidth; el.classList.add("switch"); }
  }
  function flashMood(m, ms) { flash = m; clearTimeout(flashTimer); render(); flashTimer = setTimeout(() => { flash = null; render(); }, ms); }

  // ---------- where Billbom floats ----------
  function place(x, y, glide) {
    const s = size();
    x = Math.max(4, Math.min(innerWidth - s - 4, x)); y = Math.max(4, Math.min(innerHeight - s - 4, y));
    const dx = x - pos.x;
    el.classList.toggle("glide", !!glide && !calm());
    if (glide) setTimeout(() => { if (pos.x === x && pos.y === y) el.classList.remove("glide"); }, 2700);
    if (glide && !calm() && Math.abs(dx) > 30) { el.dataset.lean = dx > 0 ? "r" : "l"; setTimeout(() => { delete el.dataset.lean; }, 2400); }
    pos = { x, y };
    el.style.setProperty("--s", s + "px");
    el.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0)`;
    sayPlace();
  }
  function perches() {  // the edges of the work area, never the sidebar; on the chat page, away from the message bar
    const s = size(), vw = innerWidth, vh = innerHeight, side = $(".side");
    const left = side && !mobile() ? side.getBoundingClientRect().right + 20 : 12;
    const right = vw - s - 18, bottom = vh - s - 14, onChat = (location.hash || "").slice(1) === "chat";
    const r = (a, b) => a + Math.random() * Math.max(0, b - a), out = [];
    for (let i = 0; i < 5; i++) out.push([right, r(mobile() ? 90 : 120, onChat ? vh - s - 170 : bottom)]);
    if (!onChat) for (let i = 0; i < 4; i++) out.push([r(left + (vw - left) * .35, right), bottom]);
    return out;
  }
  function wander() {
    clearTimeout(wanderTimer);
    wanderTimer = setTimeout(wander, 11000 + Math.random() * 9000);
    if (open || calm() || document.hidden || Date.now() < parked || Date.now() < near || el.matches(":hover") || el.contains(document.activeElement)) return;
    const p = perches().sort(() => Math.random() - .5).find(([x, y]) => Math.hypot(x - pos.x, y - pos.y) > 140);
    if (p) place(p[0], p[1], true);
  }
  function hold() {  // the pointer is coming for Billbom: stop where it is, mid-glide or not
    near = Date.now() + 5000;
    if (!el.classList.contains("glide")) return;
    const m = new DOMMatrix(getComputedStyle(el).transform);
    el.classList.remove("glide"); pos = { x: m.m41, y: m.m42 };
    el.style.transform = `translate3d(${Math.round(m.m41)}px, ${Math.round(m.m42)}px, 0)`; sayPlace();
  }
  function home() {
    let saved = null; try { saved = JSON.parse(sessionStorage.getItem(POS_KEY) || "null"); } catch (e) {}
    if (saved && Date.now() < saved.until) { parked = saved.until; place(saved.x * innerWidth, saved.y * innerHeight); return; }
    const s = size(); place(innerWidth - s - 18, innerHeight - s - (((location.hash || "").slice(1) === "chat") ? 170 : 14));
  }
  function dock() {  // perched on the top-left corner of the chat window
    const r = win.getBoundingClientRect(), s = size();
    place(r.left - s * (mobile() ? .1 : .42), r.top - s * .74, true);
  }

  // ---------- the speech bubble: Billbom's mood, for a quick look ----------
  function sayText() {
    const more = (info.points || []).slice(1, 4);
    say.innerHTML = `<b>${esc(MOODS[info.mood])}</b><span>${esc(info.line)}</span>
      ${more.length ? `<ul>${more.map(p => `<li>${esc(p)}</li>`).join("")}</ul>` : ""}
      <em>${info.ultra ? "Tap me to talk it through." : "Tap me: I am the Master Accountant in Billbo Ultra."}</em>`;
  }
  function sayPlace() {
    if (!say) return;
    const s = size(), leftSide = pos.x + s / 2 < innerWidth / 2, low = pos.y > innerHeight / 2;
    say.dataset.x = leftSide ? "r" : "l"; say.dataset.y = low ? "up" : "down";
  }
  function showSay(ms) { if (open) return; sayText(); el.classList.add("talk"); if (ms) setTimeout(() => { if (!el.matches(":hover")) el.classList.remove("talk"); }, ms); }

  // ---------- mood from the books ----------
  async function refresh() {
    try {
      const d = await api("/billbom");
      const changed = d.mood !== info.mood || d.line !== info.line;
      Object.assign(info, d, { messages: info.messages });
      render(); sayText();
      if (changed && d.mood === "alert" && !open) {  // say it once per line per visit
        let seen = ""; try { seen = sessionStorage.getItem("billbom_said") || ""; } catch (e) {}
        if (seen !== d.line) { try { sessionStorage.setItem("billbom_said", d.line); } catch (e) {} showSay(6500); }
      }
      if (open && !info.ultra !== !win.dataset.ultra) drawWindow();
    } catch (e) { /* the mascot is decoration; the page itself shows any error */ }
  }

  // ---------- the chat window ----------
  function drawWindow() {
    win.dataset.ultra = info.ultra ? "1" : "";
    const body = $(".bb-body", win);
    if (!info.ultra) {
      body.innerHTML = `<div class="bb-up"><p>I am Billbom, the Master Accountant in <b>Billbo Ultra</b>. I review your month, tell you what to do first,
        and answer any GST question about your business, using only figures Billbo computed from your bills.</p>
        <ul>${(info.features || []).map(f => `<li>${esc(f[0].toUpperCase() + f.slice(1))}</li>`).join("")}</ul>
        <div class="bb-price"><span>Billbo Ultra<small>target price, per month</small></span><b>${inr(info.price)}</b></div>
        <button type="button" id="bbUltra">Switch to Billbo Ultra</button><p class="small muted">Demo: switching plans takes no payment.</p></div>`;
      $("#bbUltra").onclick = async e => {
        e.target.disabled = true;
        try { await api("/profile", { plan: "ultra" }); toast("Billbo Ultra is on. Say hello to Billbom."); opts.onPlan && opts.onPlan(); await refresh(); drawWindow(); flashMood("happy", 3500); }
        catch (err) { toast(err.message, true); e.target.disabled = false; }
      };
      return;
    }
    body.innerHTML = `<div class="chat bb-chatbox"><div class="msgs" aria-live="polite"></div><div class="status"></div>
      <div class="chips" aria-label="Quick questions">${[["Review my month", "review"], ["What should I do first?", "What should I do first this month?"],
        ["Is my credit safe?", "Is my credit safe, and what should I do about anything held back?"], ["Cash for GST", "How much cash should I keep aside for GST this month?"]]
        .map(([l, t]) => `<button type="button" class="chip" data-t="${esc(t)}">${esc(l)}</button>`).join("")}</div>
      <form class="bar"><input type="text" maxlength="1500" autocomplete="off" aria-label="Message to Billbom" placeholder="Ask Billbom anything about your GST"><button type="submit">Send</button></form></div>`;
    last = 0;
    const box = $(".msgs", body);
    box.innerHTML = `<div class="msg billbo"><span class="by">Billbom</span>Hi ${esc(info.name || "")}, I am Billbom, your Master Accountant. ${esc(info.line)} Ask me anything, or tap a question below. I advise from your bills; your accountant still checks and files.</div>`;
    $$(".chip", body).forEach(c => c.onclick = () => ask(c.dataset.t));
    $("form", body).onsubmit = e => { e.preventDefault(); const i = $("input", e.target), t = strip(i.value.trim()); if (!t) return; i.value = ""; ask(t); };
    pull();
  }
  function bubble(m) {
    const mine = m.sender === "owner";
    const by = mine ? "You" : m.sender === "accountant" ? (m.agent || "Accountant") : /^Billbom/.test(m.agent || "") ? m.agent : `Billbo, ${m.agent || ""}`;
    return `<div class="msg ${mine ? "owner" : "billbo"}${last ? " new" : ""}"><span class="by">${esc(by)}</span>${esc(mine ? (strip(m.text) || "Hi Billbom") : m.text)}<time>${ftime(m.ts)}</time></div>`;
  }
  async function pull() {
    if (busy || !open || !info.ultra) return; busy = true;
    try {
      const d = await api(`/billbom?thread=1&after=${last}`), box = $(".bb-chatbox .msgs", win);
      if (!box) return;
      let html = "";
      for (const m of d.messages) { html += bubble(m); last = Math.max(last, m.id); }
      if (html) { const ty = $(".typing", box); if (ty) ty.remove(); box.insertAdjacentHTML("beforeend", html); box.scrollTop = box.scrollHeight; }
      if (d.mood !== info.mood || d.line !== info.line) { Object.assign(info, d, { messages: [] }); render(); }
    } catch (e) { const st = $(".bb-chatbox .status", win); if (st) st.textContent = e.message; }
    finally { busy = false; }
  }
  async function ask(text) {
    const box = $(".bb-chatbox .msgs", win), st = $(".bb-chatbox .status", win);
    if (!box) return;
    st.textContent = "Billbom is working it out from your figures…";
    working++; render();
    const t = setInterval(pull, 900);
    setTimeout(() => { if (working && !$(".typing", box)) { box.insertAdjacentHTML("beforeend", '<div class="msg billbo typing" aria-label="Billbom is thinking"><i></i><i></i><i></i></div>'); box.scrollTop = box.scrollHeight; } }, 300);
    let replies = [];
    try { replies = (await api("/billbom", { text })).replies || []; st.textContent = ""; }
    catch (e) { st.textContent = e.message; }
    finally { clearInterval(t); working = Math.max(0, working - 1); await pull(); const ty = $(".typing", box); if (ty) ty.remove(); }
    const passed = replies.some(r => /passed your question|cannot be reached|needs Billbo's AI/i.test(r.text));
    flashMood(!replies.length || passed ? "alert" : "happy", passed ? 5000 : 3500);
    $("input", $(".bb-chatbox", win)).focus();
    document.dispatchEvent(new CustomEvent("billbo:changed"));
  }
  function openChat() {
    if (open) return;
    open = true; el.classList.remove("talk"); btn.setAttribute("aria-expanded", "true");
    win.hidden = false; win.classList.remove("closing");
    drawWindow(); render(); requestAnimationFrame(dock);
    clearInterval(chatTimer); chatTimer = setInterval(pull, 4000);  // Telegram /Billbom answers show up here too
    setTimeout(() => { const i = $("input", win) || $("button", $(".bb-body", win)); if (i) i.focus(); }, 60);
  }
  function closeChat() {
    if (!open) return;
    open = false; btn.setAttribute("aria-expanded", "false"); clearInterval(chatTimer);
    if (calm()) win.hidden = true; else { win.classList.add("closing"); setTimeout(() => { if (!open) win.hidden = true; }, 180); }
    render(); home(); btn.focus();
  }

  // ---------- drag to park Billbom somewhere ----------
  function draggable() {
    let start = null, moved = false;
    btn.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      start = { x: e.clientX, y: e.clientY, px: pos.x, py: pos.y }; moved = false; btn.setPointerCapture(e.pointerId);
    });
    btn.addEventListener("pointermove", e => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 6) return;
      moved = true; el.classList.add("held"); el.classList.remove("talk"); place(start.px + dx, start.py + dy);
    });
    const end = () => {
      if (!start) return; start = null; el.classList.remove("held");
      if (moved && !open) { parked = Date.now() + 5 * 60000;
        try { sessionStorage.setItem(POS_KEY, JSON.stringify({ x: pos.x / innerWidth, y: pos.y / innerHeight, until: parked })); } catch (e) {} }
    };
    btn.addEventListener("pointerup", end); btn.addEventListener("pointercancel", end);
    btn.addEventListener("click", e => { if (moved) { e.preventDefault(); moved = false; return; } open ? closeChat() : openChat(); });
  }

  function mount(o = {}) {
    if (el) return api_;
    opts = o;
    el = document.createElement("div"); el.className = "billbom"; el.dataset.ver = "v1";
    el.innerHTML = `<button type="button" class="bb-me" aria-expanded="false" aria-controls="bbWin"><span class="bb-ring" aria-hidden="true"></span>
      <img alt="" draggable="false" class="on"><img alt="" draggable="false"></button><div class="bb-say" role="status"></div>`;
    win = document.createElement("section"); win.id = "bbWin"; win.className = "bb-win"; win.hidden = true;
    win.setAttribute("role", "dialog"); win.setAttribute("aria-label", "Chat with Billbom, your Master Accountant");
    win.innerHTML = `<header><div><b>Billbom</b><span>Your Master Accountant. Also on Telegram: type /Billbom</span></div>
      <button type="button" class="bb-x" aria-label="Close the chat with Billbom">Close</button></header><div class="bb-body"></div>`;
    document.body.append(win, el);
    btn = $(".bb-me", el); imgs = $$("img", el); say = $(".bb-say", el);
    for (const v of ["v1", "v2"]) for (const m in FILES) new Image().src = src(v, m);  // switch without a blink
    $(".bb-x", win).onclick = closeChat;
    win.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); closeChat(); } });
    el.addEventListener("pointerenter", () => { if (!open && !el.classList.contains("held")) showSay(); });
    el.addEventListener("pointerleave", () => el.classList.remove("talk"));
    btn.addEventListener("focus", () => { if (!open) showSay(); });
    btn.addEventListener("blur", () => el.classList.remove("talk"));
    draggable();
    addEventListener("pointermove", e => {
      if (open) return;
      const r = el.getBoundingClientRect();
      if (Math.hypot(e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2)) < 190) hold();
    }, { passive: true });
    btn.addEventListener("pointerdown", hold);
    render(); home(); refresh();
    document.addEventListener("billbo:working", () => { working++; render(); });
    document.addEventListener("billbo:done", () => { working = Math.max(0, working - 1); flashMood("happy", 2600); refresh(); });
    document.addEventListener("billbo:changed", refresh);
    addEventListener("hashchange", () => { if (!open && Date.now() > parked) home(); refresh(); });
    addEventListener("resize", () => { open ? dock() : home(); });
    moodTimer = setInterval(refresh, 60000);
    wanderTimer = setTimeout(wander, 6000);
    return api_;
  }
  const api_ = { mount, open: openChat, close: closeChat, ask: t => { openChat(); setTimeout(() => info.ultra && ask(t), 80); }, refresh };
  return api_;
})();
