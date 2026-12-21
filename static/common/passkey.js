"use strict";
// Passkeys: Face ID / Touch ID / fingerprint. Shared helper for the login page and the settings.
// Passkey.supported: the browser supports passkeys; Passkey.create(options) / Passkey.get(options) open the system dialog
// and return the response in the form the server expects (binary fields as base64url).
(function () {
  const toBuf = (s) => { s = s.replace(/-/g, "+").replace(/_/g, "/"); const b = atob(s + "===".slice((s.length + 3) % 4)); const u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
  const toB64 = (buf) => { const u = new Uint8Array(buf); let s = ""; for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); };
  const supported = !!(window.PublicKeyCredential && navigator.credentials && navigator.credentials.create);
  function friendly(e) {
    const n = e && e.name;
    if (n === "NotAllowedError" || n === "AbortError") return new Error(t("Cancelled or timed out."));
    if (n === "InvalidStateError") return new Error(t("This key has already been added on this device."));
    if (n === "SecurityError") return new Error(t("Passkeys only work on a site served over HTTPS."));
    if (n === "NotSupportedError") return new Error(t("This device does not support passkeys."));
    return e instanceof Error ? e : new Error(String(e));
  }
  async function create(o) {
    const pk = Object.assign({}, o, {
      challenge: toBuf(o.challenge),
      user: Object.assign({}, o.user, { id: toBuf(o.user.id) }),
      excludeCredentials: (o.excludeCredentials || []).map((c) => Object.assign({}, c, { id: toBuf(c.id) })),
    });
    let c; try { c = await navigator.credentials.create({ publicKey: pk }); } catch (e) { throw friendly(e); }
    return { id: c.id, type: c.type, response: { clientDataJSON: toB64(c.response.clientDataJSON), attestationObject: toB64(c.response.attestationObject) } };
  }
  async function get(o) {
    const pk = Object.assign({}, o, { challenge: toBuf(o.challenge) });
    if (o.allowCredentials) pk.allowCredentials = o.allowCredentials.map((c) => Object.assign({}, c, { id: toBuf(c.id) }));
    let c; try { c = await navigator.credentials.get({ publicKey: pk }); } catch (e) { throw friendly(e); }
    const r = c.response;
    return { id: c.id, type: c.type, response: { clientDataJSON: toB64(r.clientDataJSON), authenticatorData: toB64(r.authenticatorData),
      signature: toB64(r.signature), userHandle: r.userHandle ? toB64(r.userHandle) : null } };
  }
  window.Passkey = { supported, create, get };
})();
