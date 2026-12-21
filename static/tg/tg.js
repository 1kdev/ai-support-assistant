"use strict";
// Telegram mini-app for AI-Support. Its own interface on top of the same APIs as the site.
// Login: Telegram signs the user data (initData), the server verifies the signature and issues a session,
// which travels in the X-TG-Session header. There are no external scripts: we talk to Telegram directly (postEvent).
(function () {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };

  // ---------- icons (the same as on the site) ----------
  const ICONS = {
    chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    ticket: '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/><path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>',
    bulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    image: '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
    send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    sparkles: '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    reply: '<path d="m9 14-5-5 5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5v0a5.5 5.5 0 0 1-5.5 5.5H11"/>',
    pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  };
  const icUrl = (name) => 'url("data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + ICONS[name] + "</svg>") + '")';
  const paintIcons = (root) => (root || document).querySelectorAll("[data-ic]").forEach((n) => n.style.setProperty("--ic", icUrl(n.dataset.ic)));
  const setIc = (n, name) => { n.dataset.ic = name; n.style.setProperty("--ic", icUrl(name)); };

  // ---------- Telegram bridge ----------
  const hash = new URLSearchParams(location.hash.slice(1));
  let initData = hash.get("tgWebAppData") || sessionStorage.getItem("tgInit") || "";
  if (initData) sessionStorage.setItem("tgInit", initData);
  function postEvent(type, data) {
    const body = JSON.stringify(data || {});
    try {
      if (window.TelegramWebviewProxy) window.TelegramWebviewProxy.postEvent(type, body);
      else if (window.external && "notify" in window.external) window.external.notify(JSON.stringify({ eventType: type, eventData: data || {} }));
      else if (window.parent !== window) window.parent.postMessage(JSON.stringify({ eventType: type, eventData: data || {} }), "https://web.telegram.org");
    } catch (e) { /* outside Telegram */ }
  }
  const haptic = (kind) => postEvent("web_app_trigger_haptic_feedback", kind === "ok" ? { type: "notification", notification_type: "success" } : { type: "impact", impact_style: "light" });
  function applyTheme(raw) {
    let t = {}; try { t = JSON.parse(raw || "{}"); } catch (e) {}
    const r = document.documentElement.style, set = (k, v) => { if (v) r.setProperty(k, v); };
    set("--tg-bg", t.bg_color); set("--tg-card", t.section_bg_color || t.secondary_bg_color); set("--tg-text", t.text_color);
    set("--tg-hint", t.hint_color); set("--tg-accent", t.button_color); set("--tg-accent-text", t.button_text_color);
    if (t.bg_color) { postEvent("web_app_set_header_color", { color: t.bg_color }); postEvent("web_app_set_background_color", { color: t.bg_color }); }
  }
  applyTheme(hash.get("tgWebAppThemeParams") || sessionStorage.getItem("tgTheme"));
  if (hash.get("tgWebAppThemeParams")) sessionStorage.setItem("tgTheme", hash.get("tgWebAppThemeParams"));
  window.addEventListener("message", (e) => {                   // Telegram Web announces a theme change with a message
    try { const m = JSON.parse(e.data); if (m.eventType === "theme_changed") applyTheme(JSON.stringify(m.eventData.theme_params)); } catch (x) {}
  });
  postEvent("web_app_ready"); postEvent("web_app_expand");
  try { postEvent("web_app_setup_swipe_behavior", { allow_vertical_swipe: false }); } catch (e) {}


  // ---------- session and requests ----------
  const S = { sid: "", csrf: "", role: "user" };
  async function auth() {
    if (!initData) throw new Error(t("Open the app through the bot in Telegram."));
    const r = await fetch("/tg/auth", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ initData }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || t("Sign-in failed ({n}).", { n: r.status }));
    Object.assign(S, { sid: d.session, csrf: d.csrf, role: d.role });
  }
  const headers = () => ({ "Content-Type": "application/json", "X-TG-Session": S.sid, "X-CSRF-Token": S.csrf });
  async function api(method, url, body, again) {
    const r = await fetch(url, { method, headers: headers(), body: body === undefined ? undefined : JSON.stringify(body) });
    if (r.status === 401 && !again) { await auth(); return api(method, url, body, true); }   // the session closed due to inactivity: sign in again with the Telegram signature
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || t("Error {n}", { n: r.status }));
    return d;
  }
  let toastT = 0;
  function toast(text) { const t = $("toast"); t.textContent = text; t.classList.add("show"); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), 2200); }
  async function copy(text, btn) {
    try { await navigator.clipboard.writeText(text); }
    catch (e) { const ta = el("textarea"); ta.value = text; document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
    haptic("ok"); toast(t("Copied"));
    if (btn) { setIc(btn, "check"); setTimeout(() => setIc(btn, "copy"), 1400); }
  }
  const money = (u) => { if (u && typeof u.cost_usd === "number") $("cost").textContent = "$" + u.cost_usd.toFixed(4); };

  // ---------- input field: auto-grow, Enter, images ----------
  function autosize(ta) { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, window.innerHeight * .34) + "px"; }
  function imagePicker(btnId, fileId, thumbsId) {
    const shots = [];
    const draw = () => {
      const box = $(thumbsId); box.replaceChildren();
      shots.forEach((src, i) => { const t = el("div", "thumb"); const img = el("img"); img.src = src; const x = el("button", "", "×"); x.type = "button"; x.onclick = () => { shots.splice(i, 1); draw(); }; t.append(img, x); box.append(t); });
    };
    $(btnId).onclick = () => $(fileId).click();
    $(fileId).onchange = async () => {
      for (const f of [...$(fileId).files].slice(0, 4 - shots.length)) shots.push(await shrink(f));
      $(fileId).value = ""; draw();
    };
    return { list: () => shots.slice(), clear: () => { shots.length = 0; draw(); } };
  }
  function shrink(file) {             // phone photos are large: scale them down to 1600 px on the long side
    return new Promise((res) => {
      const rd = new FileReader();
      rd.onload = () => {
        const img = new Image();
        img.onload = () => {
          const k = Math.min(1, 1600 / Math.max(img.width, img.height)), c = document.createElement("canvas");
          c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); res(c.toDataURL("image/jpeg", .85));
        };
        img.onerror = () => res(rd.result); img.src = rd.result;
      };
      rd.readAsDataURL(file);
    });
  }
  function bindComposer(taId, send) {
    const ta = $(taId);
    ta.addEventListener("input", () => autosize(ta));
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); } });
  }
  const scrollEnd = (box) => requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; });

  // ---------- Customer chat ----------
  const C = { mode: "chat", chat: "", projects: [], busy: false, reply: null };
  function answerCard(text, opts) {
    const a = el("div", "a" + (opts.wait ? " wait" : "")), tx = el("div", "txt", text || ""), f = el("div", "a-f");
    if (opts.entry) a.dataset.entry = opts.entry.id || "";
    a._entry = opts.entry || null;
    if (opts.topic) { const tp = el("div", "topic"); tp.append(el("span", "topic-l", t("Topic")), el("span", "topic-t", opts.topic)); a.append(tp); }
    if (opts.source === "cache") f.append(el("span", "badge cache", t("from cache")));
    if (opts.unknown) f.append(el("span", "badge unk", t("UNKNOWN")));
    f.append(el("span", "meta", opts.meta || ""));
    if (!opts.wait && text) {
      const fix = el("button", "act", t("Refine")); fix.type = "button"; setIc(fix, "sparkles"); fix.onclick = () => openFix(a);
      const b = el("button", "ic-btn sm"); b.type = "button"; b.setAttribute("aria-label", t("Copy")); setIc(b, "copy"); b.onclick = () => copy(tx.textContent, b);
      f.append(fix, b);
    }
    a.append(tx, f); return a;
  }
  // "Refine": you write what is wrong, the main model rewrites the answer; the new text is saved in the window history
  function openFix(card) {
    if (card.querySelector(".fix")) { card.querySelector(".fix textarea").focus(); return; }
    const box = el("div", "fix"), ta = el("textarea"), row = el("div", "fix-row"), cancel = el("button", "", t("Cancel")), go = el("button", "go", t("Rewrite"));
    ta.placeholder = t("What is wrong? For example: shorter, no link, softer, add steps"); ta.rows = 2;
    cancel.type = go.type = "button"; cancel.onclick = () => box.remove();
    go.onclick = async () => {
      const corr = ta.value.trim(); if (corr.length < 3) { toast(t("Write what to fix")); return; }
      const e = card._entry || {}, txt = card.querySelector(".txt");
      go.disabled = true; go.textContent = t("Rewriting…"); haptic();
      try {
        const r = await api("POST", "/api/answer/fix", { answer: txt.textContent, correction: corr, mode: C.mode, project: e.project || $("project").value, question: e.question || "" });
        txt.textContent = r.text; money(r.usage); box.remove(); haptic("ok"); toast(t("Answer rewritten"));
        if (e.id && C.chat) api("PUT", "/api/chatlog/" + C.mode + "/entry/" + C.chat + "/" + e.id, { answer: r.text }).catch(() => {});
      } catch (x) { toast(x.message); go.disabled = false; go.textContent = t("Rewrite"); }
    };
    row.append(cancel, go); box.append(ta, row); card.append(box); ta.focus();
  }
  // long press on a message: a sheet with "Reply / Copy / Refine"; "Cancel" or a tap outside closes it
  function openSheet(text, acts) {
    $("sheet-quote").textContent = text;
    const list = $("sheet-acts"); list.replaceChildren();
    for (const [ic, label, fn, danger] of acts) { const b = el("button", danger ? "danger" : "", label); b.type = "button"; setIc(b, ic); b.onclick = () => { closeSheet(); fn(); }; list.append(b); }
    $("sheet").classList.remove("hidden"); haptic();
  }
  function closeSheet() { $("sheet").classList.add("hidden"); }
  $("sheet-cancel").onclick = closeSheet;
  $("sheet").addEventListener("click", (e) => { if (e.target === $("sheet") || e.target.classList.contains("sheet-box")) closeSheet(); });
  function longPress(box, onHold) {
    let timer = 0, sx = 0, sy = 0, target = null;
    const stop = () => { clearTimeout(timer); timer = 0; if (target) target.classList.remove("pressed"); target = null; };
    box.addEventListener("touchstart", (e) => {
      const m = e.target.closest(".q, .a, .am"); if (!m || e.target.closest("button, textarea")) return;
      const p = e.touches[0]; sx = p.clientX; sy = p.clientY; target = m; m.classList.add("pressed");
      timer = setTimeout(() => { const t = target; stop(); if (t) onHold(t); }, 450);
    }, { passive: true });
    box.addEventListener("touchmove", (e) => { const p = e.touches[0]; if (Math.abs(p.clientX - sx) > 10 || Math.abs(p.clientY - sy) > 10) stop(); }, { passive: true });
    box.addEventListener("touchend", stop); box.addEventListener("touchcancel", stop);
    box.addEventListener("contextmenu", (e) => { const m = e.target.closest(".q, .a, .am"); if (m) { e.preventDefault(); onHold(m); } });   // with a mouse: right button
  }
  function setReply(entry, node) {
    document.querySelectorAll(".reply-to").forEach((n) => n.classList.remove("reply-to"));
    C.reply = entry ? { answer: entry.answer || "", question: entry.question || "", entry_id: entry.id } : null;
    $("chat-reply").classList.toggle("hidden", !entry);
    if (entry) { $("chat-reply-text").textContent = (entry.answer || entry.question || "").replace(/\s+/g, " "); if (node) node.classList.add("reply-to"); $("chat-input").focus(); }
  }
  $("chat-reply-x").onclick = () => setReply(null);
  function renderChat(v) {
    C.chat = v.current;
    const sel = $("win"); sel.replaceChildren();
    v.chats.forEach((c) => sel.add(new Option((c.title || t("New window")) + (c.count ? " · " + c.count : ""), c.id, false, c.id === v.current)));
    const cur = v.chats.find((c) => c.id === v.current);
    if (cur && cur.project && C.projects.includes(cur.project)) $("project").value = cur.project;
    const box = $("chat-list"); box.replaceChildren();
    if (!v.entries.length) box.append(el("div", "empty", C.mode === "chat" ? t("Paste the customer's question: the answer will appear here.") : t("Paste the customer's email: the reply will follow the email template.")));
    for (const e of v.entries) {
      const q = el("div", "q", e.question || t("(screenshot)")); q._entry = e; box.append(q);
      box.append(answerCard(e.answer || (e.source === "unknown" ? t("The model found no answer in the knowledge base.") : ""), { entry: e, source: e.source, unknown: e.source === "unknown", topic: e.topic || "", meta: e.project || "" }));
    }
    setReply(null);
    scrollEnd(box);
  }
  const loadChat = async (id) => renderChat(await api("GET", "/api/chatlog/" + C.mode + (id ? "?chat=" + encodeURIComponent(id) : "")));
  const chatShots = imagePicker("chat-attach", "chat-file", "chat-thumbs");
  async function sendChat() {
    const ta = $("chat-input"), q = ta.value.trim(), images = chatShots.list();
    if ((!q && !images.length) || C.busy) return;
    C.busy = true; $("chat-send").disabled = true; $("chat-send").classList.add("busy"); haptic();
    const box = $("chat-list"); const empty = box.querySelector(".empty"); if (empty) empty.remove();
    box.append(el("div", "q", q || t("(screenshot)"))); const card = answerCard("", { wait: true }); box.append(card); scrollEnd(box);
    ta.value = ""; autosize(ta); chatShots.clear();
    const txt = card.querySelector(".txt");
    const body = { mode: C.mode, project: $("project").value, question: q, images, chat: C.chat };
    if (C.reply) body.reply_to = C.reply;
    setReply(null);
    try {
      let r = await fetch("/api/answer/stream", { method: "POST", headers: headers(), body: JSON.stringify(body) });
      if (r.status === 401) { await auth(); r = await fetch("/api/answer/stream", { method: "POST", headers: headers(), body: JSON.stringify(body) }); }
      if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.error || t("Error {n}", { n: r.status })); }
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "", result = null;
      for (;;) {
        const { value, done } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i; while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 1); if (!line.trim()) continue;
          const ev = JSON.parse(line);
          if (ev.event === "delta") { txt.textContent += ev.text; scrollEnd(box); }
          else if (ev.event === "reset") txt.textContent = "";
          else if (ev.event === "error") throw new Error(ev.error);
          else if (ev.event === "result") result = ev.result;
        }
      }
      if (result) {
        money(result.usage);
        const meta = [body.project, result.seconds != null ? t("{n} s", { n: result.seconds }) : ""].filter(Boolean).join(" · ");
        const entry = { id: result.log && result.log.entry, question: q, answer: result.answer, project: body.project };
        const qn = card.previousElementSibling; if (qn && qn.classList.contains("q")) qn._entry = entry;
        card.replaceWith(answerCard(result.answer, { entry, source: result.source, unknown: result.unknown, topic: result.topic || "", meta }));
        haptic("ok"); scrollEnd(box);
        if (result.log && result.log.chat && result.log.chat !== C.chat) C.chat = result.log.chat;
        api("GET", "/api/chatlog/" + C.mode + "?chat=" + encodeURIComponent(C.chat)).then((v) => {
          const sel = $("win"); sel.replaceChildren();
          v.chats.forEach((c) => sel.add(new Option((c.title || t("New window")) + (c.count ? " · " + c.count : ""), c.id, false, c.id === v.current)));
        }).catch(() => {});
      }
    } catch (e) {
      card.classList.remove("wait"); txt.textContent = e.message; txt.classList.add("err");
      if (!ta.value && C.chat === body.chat && C.mode === body.mode) {
        ta.value = q;
        if (!C.reply && body.reply_to) setReply({ ...body.reply_to, id: body.reply_to.entry_id });
      }
      autosize(ta);
    }
    C.busy = false; $("chat-send").disabled = false; $("chat-send").classList.remove("busy");
  }
  $("mode").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || b.dataset.v === C.mode) return;
    C.mode = b.dataset.v; $("mode").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    $("chat-input").placeholder = C.mode === "chat" ? t("Customer question…") : t("Customer email…"); haptic();
    loadChat().catch((x) => toast(x.message));
  });
  $("win").onchange = () => loadChat($("win").value).catch((x) => toast(x.message));
  $("win-new").onclick = async () => { haptic(); try { renderChat(await api("POST", "/api/chatlog/" + C.mode + "/chat", { project: $("project").value, after: C.chat })); toast(t("New window")); } catch (x) { toast(x.message); } };
  // deleting windows: the open one or all at once (confirmation in the action sheet; "Cancel" or a tap outside closes it)
  $("win-del").onclick = () => {
    const sel = $("win"), title = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : t("window");
    openSheet(t("Window “{title}” and its history will be deleted from the site and from Telegram.", { title }), [
      ["trash", t("Delete this window"), async () => { try { renderChat(await api("DELETE", "/api/chatlog/" + C.mode + "/chat/" + encodeURIComponent(C.chat))); haptic("ok"); toast(t("Window deleted")); } catch (x) { toast(x.message); } }, true],
      ["trash", t("Delete all windows ({n})", { n: sel.options.length }), async () => {
        try {
          let v = null;
          for (const o of [...sel.options]) v = await api("DELETE", "/api/chatlog/" + C.mode + "/chat/" + encodeURIComponent(o.value));
          if (v) renderChat(v); haptic("ok"); toast(t("All windows deleted"));
        } catch (x) { toast(x.message); loadChat().catch(() => {}); }
      }, true],
    ]);
  };
  $("project").onchange = () => { try { localStorage.setItem("tgProject", $("project").value); } catch (e) {} api("PUT", "/api/chatlog/" + C.mode + "/chat/" + C.chat, { project: $("project").value }).catch(() => {}); };
  $("chat-send").onclick = sendChat; bindComposer("chat-input", sendChat);
  longPress($("chat-list"), (m) => {
    const e = m._entry || (m.classList.contains("q") && m.nextElementSibling ? m.nextElementSibling._entry : null);
    const card = m.classList.contains("a") ? m : m.nextElementSibling;
    const text = m.classList.contains("a") ? m.querySelector(".txt").textContent : m.textContent;
    const acts = [];
    if (e) acts.push(["reply", t("Reply"), () => setReply(e, m)]);
    acts.push(["copy", t("Copy"), () => copy(text)]);
    if (card && card.classList.contains("a") && card.querySelector(".act")) acts.push(["sparkles", t("Refine with AI"), () => openFix(card)]);
    openSheet(text, acts);
  });

  // ---------- Ticket ----------
  $("t-go").onclick = async () => {
    const text = $("t-text").value.trim(); if (!text) { toast(t("Paste the text of the request")); return; }
    const b = $("t-go"); b.disabled = true; b.lastChild.textContent = t("Thinking…"); haptic();
    try {
      const r = await api("POST", "/api/ticket", { text, project: $("t-project").value });
      $("t-title").textContent = r.title; $("t-desc").textContent = r.description; $("t-out").classList.remove("hidden"); money(r.usage); haptic("ok");
    } catch (x) { toast(x.message); }
    b.disabled = false; b.lastChild.textContent = t("Create ticket");
  };
  document.querySelectorAll("[data-copy]").forEach((b) => { b.onclick = () => copy($(b.dataset.copy).textContent, b); });

  // ---------- Assistant ----------
  const A = { chat: "", busy: false };
  function renderAssistant(v) {
    A.chat = v.current;
    const sel = $("as-win"); sel.replaceChildren();
    v.chats.slice().reverse().forEach((c) => sel.add(new Option((c.title || t("New chat")) + (c.count ? " · " + c.count : ""), c.id, false, c.id === v.current)));
    const box = $("as-list"); box.replaceChildren();
    if (!v.messages.length) box.append(el("div", "empty", t("Ask anything: code, a message to a customer, an idea, an error analysis. “Remember: …” saves a fact to memory.")));
    for (const m of v.messages) box.append(el("div", m.role === "user" ? "q" : "am", m.content || (m.photo ? t("(photo)") : "")));
    scrollEnd(box);
  }
  const loadAssistant = async (id) => renderAssistant(await api("GET", "/api/assistant" + (id ? "?chat=" + encodeURIComponent(id) : "")));
  const asShots = imagePicker("as-attach", "as-file", "as-thumbs");
  async function sendAssistant() {
    const ta = $("as-input"), text = ta.value.trim(), images = asShots.list();
    if ((!text && !images.length) || A.busy) return;
    A.busy = true; $("as-send").disabled = true; $("as-send").classList.add("busy"); haptic();
    const box = $("as-list"); const empty = box.querySelector(".empty"); if (empty) empty.remove();
    box.append(el("div", "q", text || t("(photo)"))); const wait = el("div", "am", "…"); box.append(wait); scrollEnd(box);
    ta.value = ""; autosize(ta); asShots.clear();
    try { const r = await api("POST", "/api/assistant", { text, images, chat: A.chat }); money(r.usage); await loadAssistant(r.current); haptic("ok"); }
    catch (x) { wait.textContent = x.message; wait.classList.add("err"); if (!ta.value) ta.value = text; autosize(ta); }
    A.busy = false; $("as-send").disabled = false; $("as-send").classList.remove("busy");
  }
  $("as-win").onchange = () => loadAssistant($("as-win").value).catch((x) => toast(x.message));
  $("as-new").onclick = async () => { haptic(); try { renderAssistant(await api("POST", "/api/assistant/chat", {})); toast(t("New chat")); } catch (x) { toast(x.message); } };
  $("as-del").onclick = () => {
    const sel = $("as-win"), title = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : t("chat");
    openSheet(t("Chat “{title}” will be deleted along with its messages.", { title }), [
      ["trash", t("Delete this chat"), async () => { try { renderAssistant(await api("DELETE", "/api/assistant/chat/" + encodeURIComponent(A.chat))); haptic("ok"); toast(t("Chat deleted")); } catch (x) { toast(x.message); } }, true],
      ["trash", t("Delete all chats ({n})", { n: sel.options.length }), async () => {
        try {
          let v = null;
          for (const o of [...sel.options]) v = await api("DELETE", "/api/assistant/chat/" + encodeURIComponent(o.value));
          if (v) renderAssistant(v); haptic("ok"); toast(t("All chats deleted"));
        } catch (x) { toast(x.message); loadAssistant().catch(() => {}); }
      }, true],
    ]);
  };
  $("as-send").onclick = sendAssistant; bindComposer("as-input", sendAssistant);
  longPress($("as-list"), (m) => openSheet(m.textContent, [["copy", t("Copy"), () => copy(m.textContent)]]));

  // ---------- tabs ----------
  const loaded = {};
  function show(view) {
    ["chat", "ticket", "assistant"].forEach((v) => $("v-" + v).classList.toggle("hidden", v !== view));
    $("tabs").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
    if (view === "assistant" && !loaded.assistant) { loaded.assistant = true; loadAssistant().catch((x) => toast(x.message)); }
    try { localStorage.setItem("tgView", view); } catch (e) {}
  }
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { haptic(); show(b.dataset.view); } });

  // ---------- language switcher (shows the other language) ----------
  const langBtn = $("lang");
  if (langBtn) { const other = window.I18N.lang === "ru" ? "en" : "ru"; langBtn.textContent = other === "ru" ? "RU" : "EN"; langBtn.onclick = () => window.I18N.setLang(other); }

  // ---------- startup ----------
  paintIcons();
  (async function start() {
    try {
      await auth();
      const s = await api("GET", "/api/status");
      money(s.usage);
      C.projects = s.projects.map((p) => p.name);
      for (const id of ["project", "t-project"]) { const sel = $(id); s.projects.forEach((p) => sel.add(new Option(p.name, p.name))); }
      let saved = ""; try { saved = localStorage.getItem("tgProject") || ""; } catch (e) {}
      if (C.projects.includes(saved)) { $("project").value = saved; $("t-project").value = saved; }
      $("project").addEventListener("change", () => { $("t-project").value = $("project").value; });
      await loadChat();
      $("gate").classList.add("hidden"); $("tabs").classList.remove("hidden");
      let view = "chat"; try { view = localStorage.getItem("tgView") || "chat"; } catch (e) {}
      show(["chat", "ticket", "assistant"].includes(view) ? view : "chat");
      if (!s.api_ready) toast(t("The model is not connected: no OpenRouter key"));
    } catch (e) {
      $("gate").classList.add("fail"); $("gate-text").textContent = e.message;
    }
  })();
})();
