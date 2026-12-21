"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const err = (t) => { $("err").textContent = t || ""; };
  const show = (id) => { document.querySelectorAll("form, #codes").forEach((x) => x.classList.add("hidden")); $(id).classList.remove("hidden"); const i = $(id).querySelector("input"); if (i) i.focus(); };
  const token = location.pathname.split("/")[2] || "";
  // after login: back to the VPN panel if we came from there, otherwise to the home page
  const nextUrl = (() => { const n = new URLSearchParams(location.search).get("next") || ""; return n.startsWith("/auth/vpn?") ? n : "/"; })();
  async function post(url, body) {
    const r = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (e) {}
    if (!r.ok) { const x = new Error(d.error || t("Error {n}", { n: r.status })); x.data = d; throw x; }
    return d;
  }
  function bind(id, fn) {
    const f = $(id); if (!f) return;
    f.addEventListener("submit", async (e) => {
      e.preventDefault(); err("");
      const b = f.querySelector("button[type=submit]"); b.disabled = true;
      try { await fn(Object.fromEntries(new FormData(f).entries()), f); }
      catch (x) { err(x.message); if (x.data && x.data.restart) setTimeout(() => location.reload(), 1500); }
      b.disabled = false;
    });
  }
  function setup(d) { $("qr").src = d.qr; $("secret").textContent = d.secret; show("f-setup"); }
  function codes(list) { $("codes-list").textContent = list.join("\n"); show("codes"); }
  const page = document.body.dataset.page;
  if ((page === "invite" || page === "reset") && document.body.dataset.valid !== "1") {
    document.querySelectorAll("form").forEach((x) => x.classList.add("hidden"));
    err(t("The link is invalid, expired or already used. Ask the administrator to send a new one."));
  }
  bind("f-unlock", async (v) => { const d = await post("/auth/unlock", { code: v.code }); if (d.backup_left !== null && d.backup_left !== undefined) alert(t("Backup code used. Codes left: {n}", { n: d.backup_left })); location.replace(nextUrl); });
  if ($("lock-out")) $("lock-out").onclick = async () => { try { await post("/auth/logout", {}); } catch (e) {} location.replace("/login"); };
  bind("f-login", async (v, f) => { await post("/auth/login", { username: v.username, password: v.password }); f.reset(); show("f-code"); });
  bind("f-code", async (v) => { const d = await post("/auth/code", { code: v.code }); if (d.backup_left !== null && d.backup_left !== undefined) alert(t("You signed in with a backup code. Codes left: {n}", { n: d.backup_left })); location.replace(nextUrl); });
  bind("f-invite", async (v) => { if (v.password !== v.password2) throw new Error(t("Passwords do not match.")); setup(await post("/auth/invite", { token, username: v.username, password: v.password })); });
  bind("f-reset", async (v) => { if (v.new_password !== v.password2) throw new Error(t("Passwords do not match.")); setup(await post("/auth/reset", { token, new_password: v.new_password })); });
  bind("f-setup", async (v) => { const d = await post("/auth/confirm", { code: v.code }); codes(d.backup_codes); });
  // passkey: Face ID / Touch ID instead of password and code
  async function passkeyGo(btn) {
    err(""); btn.disabled = true;
    try {
      const b = await post("/auth/passkey/begin", {});
      const credential = await window.Passkey.get(b.options);
      await post("/auth/passkey/finish", { ticket: b.ticket, credential });
      location.replace(nextUrl);
    } catch (x) { err(x.message); }
    btn.disabled = false;
  }
  if (window.Passkey && window.Passkey.supported) {
    for (const id of ["pk-login", "pk-unlock", "pk-or", "pk-or2", "pk-code"]) if ($(id)) $(id).classList.remove("hidden");
    if ($("pk-login")) $("pk-login").onclick = () => passkeyGo($("pk-login"));
    if ($("pk-unlock")) $("pk-unlock").onclick = () => passkeyGo($("pk-unlock"));
    if ($("pk-code")) $("pk-code").onclick = () => passkeyGo($("pk-code"));    // instead of the 2FA code after the password
  }
  // language switcher
  document.querySelectorAll(".lang-switch [data-lang]").forEach((b) => {
    if (b.dataset.lang === window.I18N.lang) b.classList.add("on");
    b.onclick = () => window.I18N.setLang(b.dataset.lang);
  });
  if ($("back")) $("back").onclick = () => location.reload();
  if ($("codes-copy")) $("codes-copy").onclick = async () => { try { await navigator.clipboard.writeText($("codes-list").textContent); $("codes-copy").textContent = t("Copied"); } catch (e) {} };
  if ($("codes-done")) $("codes-done").onclick = () => location.replace(nextUrl);
})();
