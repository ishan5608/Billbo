// Billbom: Billbo's AI Accountant as a mascot that floats around the owner's workspace.
//
// Billbom is one living octopus (web/octopus.js, Ishan's single-rig design, 13 Dec). Two behaviours: resting
// while idle, when it only shows the mood of the books (calmer, half-lidded, slower), and awake while active:
// chatting in its window, or working on a message from the main chat (full motion, eyes follow the pointer).
// Four moods glide into each other: ready (teal), thinking (indigo), happy (emerald), alert (coral).
// Billbom controls itself: with every answer the AI Accountant agent picks its own mood, a gesture and its
// speech-bubble line, and when the books change it looks at them again on its own (GET /api/v2/billbom says
// by: "billbom"). Until it has chosen, or without the AI, the mood is computed from the figures. Tapping Billbom opens its chat window,
// the same as typing "/Billbom <question>" in Telegram, WhatsApp or the chat page.
const Billbom = (() => {
  const MOODS = { ready: "Ready", thinking: "Waiting on something", happy: "All clear", alert: "Needs you" };
  const strip = t => String(t || "").replace(/^\s*\/billbom(?:@\w+)?[\s:,.-]*/i, "");
  const POS_KEY = "billbom_pos_v1";

  let el, btn, oct, say, win, info = { mood: "ready", line: "", points: [], ultra: false, messages: [] };
  let look = { ver: "", mood: "" }, open = false, working = 0, flash = null, flashTimer = 0;
  let pos = { x: -1, y: -1 }, parked = 0, wanderTimer = 0, moodTimer = 0, chatTimer = 0, last = 0, busy = false;
  let opts = {}, near = 0, lastChoice = -1;

  const calm = () => reduceMotion();
  const mobile = () => innerWidth <= 900;
  const size = () => (open ? (mobile() ? 82 : 100) : (mobile() ? 78 : 96));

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
    const label = open ? "Billbom, your AI Accountant. Close the chat" :
      `Billbom, your AI Accountant. ${MOODS[info.mood]}: ${info.line} Open the chat`;
    btn.setAttribute("aria-label", label);
    if (w.ver === look.ver && w.mood === look.mood) return;
    const woke = look.ver && look.ver !== w.ver;
    look = w;
    oct.setMood(w.mood); oct.setActive(w.ver === "v2");  // the octopus glides into the new mood
    if (woke && !calm()) { el.classList.remove("switch"); void el.offsetWidth; el.classList.add("switch"); if (w.ver === "v2") oct.boop(); }
  }
  function flashMood(m, ms) { flash = m; clearTimeout(flashTimer); render(); flashTimer = setTimeout(() => { flash = null; render(); }, ms); }

  // ---------- where Billbom floats ----------
  function place(x, y, glide, peek) {
    const s = size();
    x = Math.max(4, Math.min(innerWidth - s * (peek ? .45 : 1) - 4, x)); y = Math.max(4, Math.min(innerHeight - s - 4, y));
    const dx = x - pos.x;
    el.classList.toggle("glide", !!glide && !calm());
    el.classList.toggle("dash", glide === "fast" && !calm());  // getting out of the way is quick; wandering is slow
    el.classList.toggle("peek", !!peek);
    if (glide) setTimeout(() => { if (pos.x === x && pos.y === y) el.classList.remove("glide", "dash"); }, glide === "fast" ? 700 : 2700);
    if (glide && !calm() && Math.abs(dx) > 30) oct.swim(dx);  // leans in, arms trailing
    pos = { x, y };
    el.style.setProperty("--s", s + "px");
    el.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0)`;
    sayPlace();
  }

  // Billbom stays out of the way: it only rests where nothing is under it (no card, text, button or field), and
  // moves to the nearest such spot whenever the page changes (navigating, scrolling, a dialog, a toast).
  // If a page has no empty spot big enough, it tucks into the right edge and peeks out.
  const BLOCK = ".side, .sheet, .statement, .strip, .chat, .head > *, .tabs, .channel, .skel, table, dialog[open], .palette, " +
    ".toast, .msg, form, h1, h2, h3, p, button, a[href], input, select, textarea, label";
  const CONTAINERS = ".side, .sheet, .statement, .strip, .chat, .head > *, .tabs, .channel, .skel, table, dialog, .palette, form";
  function obstacles() {
    const out = [], vw = innerWidth, vh = innerHeight;
    for (const e of document.querySelectorAll(BLOCK)) {
      if (el.contains(e) || win.contains(e)) continue;
      const parent = e.parentElement && e.parentElement.closest(CONTAINERS);
      if (parent && !el.contains(parent) && !win.contains(parent)) continue;  // its box already covers this one
      const r = e.getBoundingClientRect();
      if (r.width && r.height && r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw) out.push(r);
    }
    return out;
  }
  const hits = (x, y, s, obs, pad = 10) => {  // the octopus's own shape, not its whole square
    const l = x + s * .12, t = y + s * .1, r = x + s * .88, b = y + s * .94;
    return obs.some(o => l < o.right + pad && r > o.left - pad && t < o.bottom + pad && b > o.top - pad);
  };
  let pointer = { x: -999, y: -999 }, busyUntil = 0;
  function freeSpots(obs) {
    const s = size(), out = [];
    for (let y = 8; y <= innerHeight - s - 8; y += 16) for (let x = 8; x <= innerWidth - s - 8; x += 16) {
      if (Math.hypot(x + s / 2 - pointer.x, y + s / 2 - pointer.y) < s) continue;  // never right under the pointer
      if (!hits(x, y, s, obs)) out.push([x, y]);
    }
    return out;
  }
  function peekSpot(obs) {  // half tucked into the right edge, where it covers the least
    const s = size(), x = innerWidth - s * .45;
    let best = null;
    for (let y = 70; y <= innerHeight - s - 8; y += 16) {
      const cover = obs.reduce((a, o) => a + Math.max(0, Math.min(innerWidth, o.right + 8) - x) * Math.max(0, Math.min(y + s, o.bottom + 8) - Math.max(y, o.top - 8)), 0);
      if (!best || cover < best[2] - 1 || (cover <= best[2] + 1 && y > best[1])) best = [x, y, cover];
    }
    return best;
  }
  function settle(glide = true) {  // go to the nearest free spot (stay put if already in one)
    if (open || el.classList.contains("held")) return;
    const s = size(), obs = obstacles();
    if (!el.classList.contains("peek") && pos.x >= 0 && !hits(pos.x, pos.y, s, obs)) return;
    if (Date.now() < parked) return;  // you parked it there yourself (navigating to another page clears this)
    const spots = freeSpots(obs);
    const how = glide && pos.x >= 0 ? "fast" : false;
    if (!spots.length) { const p = peekSpot(obs); if (p) place(p[0], p[1], how, true); return; }
    const from = pos.x >= 0 ? pos : { x: innerWidth, y: innerHeight };  // first time: start bottom right
    const edge = (x, y) => Math.min(x, innerWidth - s - x, innerHeight - s - y) * .3;
    spots.sort((a, b) => Math.hypot(a[0] - from.x, a[1] - from.y) + edge(...a) - Math.hypot(b[0] - from.x, b[1] - from.y) - edge(...b));
    parked = 0; place(spots[0][0], spots[0][1], how);
  }
  let settleTimer = 0;
  const settleSoon = (ms = 260) => { clearTimeout(settleTimer); settleTimer = setTimeout(() => settle(), ms); };
  function wander() {  // now and then, while you are not using the page, float to another free spot
    clearTimeout(wanderTimer);
    wanderTimer = setTimeout(wander, 11000 + Math.random() * 9000);
    if (open || calm() || document.hidden || Date.now() < parked || Date.now() < near || Date.now() < busyUntil ||
        el.matches(":hover") || el.contains(document.activeElement)) return;
    const far = freeSpots(obstacles()).filter(([x, y]) => Math.hypot(x - pos.x, y - pos.y) > 160);
    if (far.length) { const p = far[Math.floor(Math.random() * far.length)]; place(p[0], p[1], true); }
  }
  function hold() {  // the pointer is coming for Billbom: stop where it is, mid-glide or not
    near = Date.now() + 5000;
    if (!el.classList.contains("glide")) return;
    const m = new DOMMatrix(getComputedStyle(el).transform);
    el.classList.remove("glide", "dash"); pos = { x: m.m41, y: m.m42 };
    el.style.transform = `translate3d(${Math.round(m.m41)}px, ${Math.round(m.m42)}px, 0)`; sayPlace();
  }
  function home() {
    let saved = null; try { saved = JSON.parse(sessionStorage.getItem(POS_KEY) || "null"); } catch (e) {}
    if (saved && Date.now() < saved.until) { parked = saved.until; place(saved.x * innerWidth, saved.y * innerHeight); settle(false); return; }
    settle(false);
  }
  function dock() {  // perched on the top-left corner of the chat window
    const r = win.getBoundingClientRect(), s = size();
    place(r.left - s * (mobile() ? .1 : .42), r.top - s * .74, true);
  }

  // ---------- the speech bubble: Billbom's mood, for a quick look ----------
  function sayText() {
    const more = (info.points || []).slice(1, 4);
    say.innerHTML = `<b>${esc(info.by === "billbom" ? "Billbom" : MOODS[info.mood])}</b><span>${esc(info.line)}</span>
      ${more.length ? `<ul>${more.map(p => `<li>${esc(p)}</li>`).join("")}</ul>` : ""}
      <em>${info.ultra ? "Tap me to talk it through." : "Tap me: I am the AI Accountant in Billbo Ultra."}</em>`;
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
      let spoke = false;
      if (d.by === "billbom" && d.since !== lastChoice) {  // Billbom chose something new for itself
        const first = lastChoice === -1; lastChoice = d.since;
        if (!first && !open) { spoke = true; oct.gesture(d.gesture); if (!el.classList.contains("peek") && Date.now() > busyUntil) showSay(4500); }
      }
      if (lastChoice === -1) lastChoice = d.since || 0;
      if (d.asking) setTimeout(refresh, 15000);  // Billbom is looking at the books right now: check back soon
      if (!spoke && changed && d.mood === "alert" && !open && !el.classList.contains("peek") && Date.now() > busyUntil) {  // once per line per visit, never over your work
        let seen = ""; try { seen = sessionStorage.getItem("billbom_said") || ""; } catch (e) {}
        if (seen !== d.line) { try { sessionStorage.setItem("billbom_said", d.line); } catch (e) {} showSay(4500); }
      }
      if (open && !info.ultra !== !win.dataset.ultra) drawWindow();
    } catch (e) { /* the mascot is decoration; the page itself shows any error */ }
  }

  // ---------- the chat window ----------
  function drawWindow() {
    win.dataset.ultra = info.ultra ? "1" : "";
    const body = $(".bb-body", win);
    if (!info.ultra) {
      body.innerHTML = `<div class="bb-up"><p>I am Billbom, the AI Accountant in <b>Billbo Ultra</b>. I review your month, tell you what to do first,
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
        ["Is my credit safe?", "Is my credit safe, and what should I do about anything held back?"], ["Cash for GST", "How much cash should I keep aside for GST this month?"],
        ["This week's digest", "Send me this week's digest"]]
        .map(([l, t]) => `<button type="button" class="chip" data-t="${esc(t)}">${esc(l)}</button>`).join("")}</div>
      <label class="small muted bb-digest" style="display:flex;gap:6px;align-items:center;padding:0 12px 6px"><input type="checkbox" ${info.digest ? "checked" : ""}> Weekly digest from Billbom, Mondays at 9:00</label>
      <form class="bar"><input type="text" maxlength="1500" autocomplete="off" aria-label="Message to Billbom" placeholder="Ask Billbom anything about your GST"><button type="submit">Send</button></form></div>`;
    last = 0;
    const box = $(".msgs", body);
    box.innerHTML = `<div class="msg billbo"><span class="by">Billbom</span>Hi ${esc(info.name || "")}, I am Billbom, your AI Accountant. ${esc(info.line)} Ask me anything, or tap a question below. I advise from your bills; your accountant still checks and files.</div>`;
    $$(".chip", body).forEach(c => c.onclick = () => ask(c.dataset.t));
    $(".bb-digest input", body).onchange = async e => {  // a quiet switch: the setting changes, no chat message
      try { info.digest = (await api("/digest", { on: e.target.checked })).digest; toast(info.digest ? "Billbom will send your digest every Monday." : "Weekly digest off."); }
      catch (err) { e.target.checked = !e.target.checked; toast(err.message, true); }
    };
    box.addEventListener("click", e => { const b = e.target.closest(".qr button"); if (b) ask(strip(b.dataset.reply)); });  // a tap = typing it here
    $("form", body).onsubmit = e => { e.preventDefault(); const i = $("input", e.target), t = strip(i.value.trim()); if (!t) return; i.value = ""; ask(t); };
    pull();
  }
  function bubble(m) {
    const mine = m.sender === "owner";
    const by = mine ? "You" : m.sender === "accountant" ? (m.agent || "Accountant") : /^Billbom/.test(m.agent || "") ? m.agent : `Billbo, ${m.agent || ""}`;
    return `<div class="msg ${mine ? "owner" : "billbo"}${last ? " new" : ""}"><span class="by">${esc(by)}</span>${esc(mine ? (strip(m.text) || "Hi Billbom") : m.text)}<time>${ftime(m.ts)}</time></div>${quickReplies(m)}`;
  }
  async function pull() {
    if (busy || !open || !info.ultra) return; busy = true;
    try {
      const d = await api(`/billbom?thread=1&after=${last}`), box = $(".bb-chatbox .msgs", win);
      if (!box) return;
      for (const m of d.messages) {  // the "thinking" dots stay last: your messages go above them, a reply replaces them
        last = Math.max(last, m.id);
        const mine = m.sender === "owner", echo = mine && $(".msg.pending", box), ty = $(".typing", box);
        if (echo) echo.outerHTML = bubble(m).replace(" new", "");  // the server's copy of a message already shown
        else if (ty && mine) ty.insertAdjacentHTML("beforebegin", bubble(m));
        else { if (ty) ty.remove(); box.insertAdjacentHTML("beforeend", bubble(m)); }
      }
      markTicks(box, ".msg.owner", ".msg.billbo");
      if (d.messages.length) { keepLatestReplies(box); box.scrollTop = box.scrollHeight; }
      const st = $(".bb-chatbox .status", win);
      if (working && st && d.working) st.textContent = d.working;  // live: what Billbom is doing right now
      const dg = $(".bb-digest input", win);  // "/Billbom stop digest" typed anywhere moves the switch too
      if (dg && "digest" in d) dg.checked = info.digest = d.digest;
      if (d.mood !== info.mood || d.line !== info.line) { Object.assign(info, d, { messages: [] }); render(); }
    } catch (e) { const st = $(".bb-chatbox .status", win); if (st) st.textContent = e.message; }
    finally { busy = false; }
  }
  async function ask(text) {
    const box = $(".bb-chatbox .msgs", win), st = $(".bb-chatbox .status", win);
    if (!box) return;
    st.textContent = "Billbom is working it out from your figures…";
    working++; render();
    const t = setInterval(pull, 450);
    // your question shows at once, with the thinking dots under it
    const ty0 = $(".typing", box), mine = bubble({ sender: "owner", text, ts: Date.now() / 1000 }).replace('class="msg owner', 'class="msg owner pending new');
    if (ty0) ty0.insertAdjacentHTML("beforebegin", mine); else box.insertAdjacentHTML("beforeend", mine);
    const sent = ty0 ? ty0.previousElementSibling : box.lastElementChild; markTicks(box, ".msg.owner", ".msg.billbo");
    keepLatestReplies(box);
    if (!$(".typing", box)) box.insertAdjacentHTML("beforeend", '<div class="msg billbo typing" aria-label="Billbom is thinking"><i></i><i></i><i></i></div>');
    box.scrollTop = box.scrollHeight;
    let replies = [], failed = false;
    try { replies = (await api("/billbom", { text })).replies || []; st.textContent = ""; }
    catch (e) { st.textContent = e.message; failed = true; }
    finally {
      clearInterval(t); working = Math.max(0, working - 1);
      while (busy) await new Promise(r => setTimeout(r, 30)); await pull();
      const ty = $(".typing", box); if (ty) ty.remove();
      if (sent.matches(".pending")) failed ? markFailed(sent, () => { $("input", $(".bb-chatbox", win)).focus(); ask(text); }) : sent.classList.remove("pending");
      markTicks(box, ".msg.owner", ".msg.billbo");
    }
    const passed = replies.some(r => /passed your question|cannot be reached|needs Billbo's AI/i.test(r.text));
    const own = replies.map(r => r.mascot).filter(Boolean).pop();  // Billbom chose its own mood and gesture
    if (own) { flashMood(own.mood, 6000); setTimeout(() => oct.gesture(own.gesture), 250); }
    else flashMood(!replies.length || passed ? "alert" : "happy", passed ? 5000 : 3500);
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
    render(); setTimeout(() => settle(), 200); btn.focus();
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
      if (!start) return; start = null; el.classList.remove("held"); if (moved) oct.boop();
      if (moved && !open) { parked = Date.now() + 5 * 60000;
        try { sessionStorage.setItem(POS_KEY, JSON.stringify({ x: pos.x / innerWidth, y: pos.y / innerHeight, until: parked })); } catch (e) {} }
    };
    btn.addEventListener("pointerup", end); btn.addEventListener("pointercancel", end);
    btn.addEventListener("click", e => { if (moved) { e.preventDefault(); moved = false; return; } oct.boop(); open ? closeChat() : openChat(); });
  }

  function mount(o = {}) {
    if (el) return api_;
    opts = o;
    el = document.createElement("div"); el.className = "billbom"; el.dataset.ver = "v1";
    el.innerHTML = `<button type="button" class="bb-me" aria-expanded="false" aria-controls="bbWin"><span class="bb-ring" aria-hidden="true"></span>
      <span class="bb-oct"></span></button><div class="bb-say" role="status"></div>`;
    win = document.createElement("section"); win.id = "bbWin"; win.className = "bb-win"; win.hidden = true;
    win.setAttribute("role", "dialog"); win.setAttribute("aria-label", "Chat with Billbom, your AI Accountant");
    win.innerHTML = `<header><div><b>Billbom</b><span>Your AI Accountant. Also on Telegram: type /Billbom</span></div>
      <button type="button" class="bb-x" aria-label="Close the chat with Billbom">Close</button></header><div class="bb-body"></div>`;
    document.body.append(win, el);
    btn = $(".bb-me", el); say = $(".bb-say", el);
    oct = BillbomOctopus.create($(".bb-oct", el), { mood: "ready", active: false });
    $(".bb-x", win).onclick = closeChat;
    win.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); closeChat(); } });
    el.addEventListener("pointerenter", () => { if (!open && !el.classList.contains("held")) showSay(); });
    el.addEventListener("pointerleave", () => el.classList.remove("talk"));
    btn.addEventListener("focus", () => { if (!open) showSay(); });
    btn.addEventListener("blur", () => el.classList.remove("talk"));
    draggable();
    addEventListener("pointermove", e => {
      pointer = { x: e.clientX, y: e.clientY }; busyUntil = Date.now() + 5000;  // you are using the page: no wandering
      if (open) return;
      const r = el.getBoundingClientRect();
      if (Math.hypot(e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2)) < 190) hold();
    }, { passive: true });
    btn.addEventListener("pointerdown", hold);
    render(); home(); refresh(); setTimeout(() => settle(), 900);
    document.addEventListener("billbo:working", () => { working++; render(); });
    document.addEventListener("billbo:done", () => { working = Math.max(0, working - 1); flashMood("happy", 2600); refresh(); });
    document.addEventListener("billbo:changed", refresh);
    addEventListener("hashchange", () => { parked = 0; settleSoon(450); refresh(); });  // a new page: find a new free spot
    addEventListener("resize", () => { open ? dock() : settleSoon(150); });
    addEventListener("scroll", () => { busyUntil = Date.now() + 6000; settleSoon(); }, { capture: true, passive: true });
    addEventListener("keydown", () => { busyUntil = Date.now() + 6000; }, true);
    const work = $("#work");
    new MutationObserver(() => settleSoon()).observe(document.body, { childList: true });  // dialogs, toasts
    if (work) new MutationObserver(() => settleSoon(320)).observe(work, { childList: true, subtree: true });  // the page rendered
    moodTimer = setInterval(refresh, 60000);
    wanderTimer = setTimeout(wander, 6000);
    return api_;
  }
  const api_ = { mount, open: openChat, close: closeChat, ask: t => { openChat(); setTimeout(() => info.ultra && ask(t), 80); }, refresh };
  return api_;
})();
