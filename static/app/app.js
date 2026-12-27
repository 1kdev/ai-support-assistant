// Sign-in: the CSRF token from the page is added to every request that changes data; if the session has expired, the sign-in page opens.
let CSRF = document.querySelector('meta[name="csrf-token"]').content;
(function () {
  const orig = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    init = init || {};
    const method = (init.method || (input && input.method) || "GET").toUpperCase();
    const url = typeof input === "string" ? input : input.url;
    if (method !== "GET" && method !== "HEAD" && (url.startsWith("/") || url.startsWith(location.origin))) {
      const h = new Headers(init.headers || {}); h.set("X-CSRF-Token", CSRF); init.headers = h;
    }
    init.credentials = "same-origin";
    const r = await orig(input, init);
    if (r.status === 401 && (url.startsWith("/api/") || url.startsWith(location.origin + "/api/"))) { location.href = "/login"; }
    return r;
  };
})();
const $ = (id) => document.getElementById(id);
const state = { mode: "chat", last: null, editing: false };

// ---------- icons ----------
// An icon is set with the data-ic="name" attribute on any element: it is drawn before the text (as a ::before pseudo-element),
// so it does not disappear when a script changes the button text. New icon: add a line to ICONS.
const ICONS = {
  "thumbs-up": '<path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
  "thumbs-down": '<path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>',
  bot: '<rect x="4" y="8" width="16" height="12" rx="2"/><path d="M12 8V4"/><circle cx="12" cy="3" r="1"/><path d="M9 13v1"/><path d="M15 13v1"/><path d="M2 14h2"/><path d="M20 14h2"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
  ticket: '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/><path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>',
  cap: '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
  settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  key: '<path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  sparkles: '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/><path d="M5 3v4"/><path d="M19 17v4"/><path d="M3 5h4"/><path d="M17 19h4"/>',
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
  eye: '<path d="M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0"/><circle cx="12" cy="12" r="3"/>',
  brain: '<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/><path d="M15 13a4.5 4.5 0 0 1-3-4 4.5 4.5 0 0 1-3 4"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  chart: '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  palette: '<circle cx="13.5" cy="6.5" r=".5"/><circle cx="17.5" cy="10.5" r=".5"/><circle cx="8.5" cy="7.5" r=".5"/><circle cx="6.5" cy="12.5" r=".5"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.93 0 1.65-.75 1.65-1.69 0-.44-.18-.84-.44-1.12-.29-.29-.44-.65-.44-1.13a1.64 1.64 0 0 1 1.67-1.67h2c3.05 0 5.55-2.5 5.55-5.55C21.97 6.01 17.46 2 12 2z"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  pencil: '<path d="M21.17 6.81a1 1 0 0 0-3.99-3.99L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/><path d="m15 5 4 4"/>',
  bookmark: '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  image: '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  shrink: '<path d="M4 14h6v6"/><path d="M20 10h-6V4"/><path d="m14 10 7-7"/><path d="m3 21 7-7"/>',
  expand: '<path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="m21 3-7 7"/><path d="m3 21 7-7"/>',
  heart: '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
  columns: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  "chevron-down": '<path d="m6 9 6 6 6-6"/>',
  "chevron-up": '<path d="m18 15-6-6-6 6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  dollar: '<path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
  code: '<path d="m16 18 6-6-6-6"/><path d="m8 6-6 6 6 6"/>',
  bulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
  checks: '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
  route: '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>',
  gauge: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
  languages: '<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>',
  type: '<path d="M4 7V4h16v3"/><path d="M9 20h6"/><path d="M12 4v16"/>',
  panel: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>',
  expand: '<path d="M15 3h6v6"/><path d="m21 3-7 7"/><path d="m3 21 7-7"/><path d="M9 21H3v-6"/>',
  round: '<path d="M12 3H8a5 5 0 0 0-5 5v8a5 5 0 0 0 5 5h8a5 5 0 0 0 5-5v-4"/><path d="M16 3h2a3 3 0 0 1 3 3v2"/>',
  rows: '<path d="M3 6h18"/><path d="M3 12h18"/><path d="M3 18h18"/>',
  link: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  cpu: '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/><path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/>',
  thermo: '<path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/>',
  wallet: '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
  star: '<path d="M11.53 2.3a.53.53 0 0 1 .95 0l2.31 4.68a2.12 2.12 0 0 0 1.6 1.16l5.16.76a.53.53 0 0 1 .3.9l-3.74 3.64a2.12 2.12 0 0 0-.61 1.88l.88 5.14a.53.53 0 0 1-.77.56l-4.62-2.43a2.12 2.12 0 0 0-1.97 0L6.4 21.01a.53.53 0 0 1-.77-.56l.88-5.14a2.12 2.12 0 0 0-.61-1.88L2.16 9.8a.53.53 0 0 1 .3-.91l5.16-.75a2.12 2.12 0 0 0 1.6-1.16z"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  tag: '<path d="M12.59 2.59A2 2 0 0 0 11.17 2H4a2 2 0 0 0-2 2v7.17a2 2 0 0 0 .59 1.42l8.7 8.7a2.43 2.43 0 0 0 3.42 0l6.58-6.58a2.43 2.43 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".5"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
  layers: '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
  user: '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  bolt: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
  sliders: '<path d="M21 4h-7"/><path d="M10 4H3"/><path d="M21 12h-9"/><path d="M8 12H3"/><path d="M21 20h-5"/><path d="M12 20H3"/><path d="M14 2v4"/><path d="M8 10v4"/><path d="M16 18v4"/>',
  archive: '<rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
  list: '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
  undo: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
  alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  hash: '<path d="M4 9h16"/><path d="M4 15h16"/><path d="M10 3 8 21"/><path d="m16 3-2 18"/>',
};
(function installIcons() {
  const base = ' xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';
  const rules = Object.entries(ICONS).map(([name, body]) => {
    const url = 'url("data:image/svg+xml,' + encodeURIComponent("<svg" + base + ">" + body + "</svg>") + '")';
    return '[data-ic="' + name + '"]::before{-webkit-mask-image:' + url + ";mask-image:" + url + "}";
  });
  const style = document.createElement("style");
  style.id = "icon-css";
  style.textContent = rules.join("\n");
  document.head.append(style);
})();
// While you use the site (taps, keys, scrolling), the server is told every 2 minutes that you are here: the 2FA code is asked for
// only after 10 minutes of real inactivity, not in the middle of work, e.g. when you write or read for a long time without server requests.
(function keepAlive() {
  let active = false;
  for (const ev of ["pointerdown", "keydown", "input", "wheel", "touchstart", "scroll"]) document.addEventListener(ev, () => { active = true; }, { passive: true, capture: true });
  setInterval(() => {
    if (!active || document.hidden) return;
    active = false;
    fetch("/api/version", { credentials: "same-origin" }).then((r) => { if (r.status === 401) location.href = "/login"; }).catch(() => {});
  }, 2 * 60 * 1000);
})();
// Back on the tab after 10+ minutes: check access right away, so that if the site has locked, the code entry page opens instead of an error on the first action.
(function lockCheck() {
  let hiddenAt = 0;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (hiddenAt && Date.now() - hiddenAt > 10 * 60 * 1000) fetch("/api/version", { credentials: "same-origin" }).then((r) => { if (r.status === 401) location.href = "/login"; }).catch(() => {});
    hiddenAt = 0;
  });
})();
// icons on already existing elements: selector -> icon name
const ICON_MAP = {
  "body > header h1": "bot", "#nav-answer": "chat", "#nav-ticket": "ticket", "#nav-assistant": "bulb", "#nav-training": "play", "#nav-cache": "database", "#nav-settings": "settings", "#nav-lang": "globe",
  '[data-mode="chat"]': "chat", '[data-mode="email"]': "mail",
  "#attach, #t-attach, #tu-attach, #as-attach": "image", "#web-btn": "globe", "#think-btn": "brain", "#ask, #tu-go, #as-go": "send", "#t-go": "sparkles",
  "#nav-notif": "bell", "#copy, #t-copy-title, #t-copy-desc, #t-copy-all": "copy", "#save": "database", "#edit": "pencil", "#retry": "refresh", 
  '[data-tu="chat"]': "chat", '[data-tu="code"]': "code", '[data-tu="quiz"]': "checks", '[data-tu="idea"]': "bulb", '[data-tu="progress"]': "chart",
  "#tu-memory": "brain", "#tu-clear, #c-clear, #ch-clear": "trash", "#tu-new": "sparkles", "#tu-hist": "clock",
  "#like": "thumbs-up", "#dislike": "thumbs-down", "#rw-translate": "languages", "#rw-undo": "undo", "#pr-ask": "chat", "#pr-check": "play", "#pr-finish": "check", "#or-refresh, #zoom-reset": "refresh", "#s-reset": "trash",
};
// on a phone the Ctrl+V hint is pointless
if (matchMedia("(pointer: coarse)").matches) document.querySelectorAll("textarea[placeholder]").forEach((ta) => { ta.placeholder = ta.placeholder.replace(/\s*\((скриншот|фото|screenshot|photo)[^)]*Ctrl\+V\)/i, "").replace(/\s*\((скриншот|screenshot)[^)]*\)/i, ""); });   // Cyrillic alternatives: Russian wording of the hint
for (const [selector, name] of Object.entries(ICON_MAP)) {
  document.querySelectorAll(selector).forEach((node) => { if (!node.dataset.ic) node.dataset.ic = name; });
}


// ---------- shared helpers ----------
// Streamed reply: the server sends JSON lines (delta, reset, result, error). The text is shown as it is being written.
async function askStream(body, onEvent) {
  let response;
  try {
    response = await fetch("/api/answer/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (e) {
    throw new Error(t("No connection to the local server. Check that python app.py is running."));
  }
  if (!response.ok || !response.body) {                       // old browser or a failure: a plain full request
    let data = null;
    try { data = await response.json(); } catch (e) { /* not JSON */ }
    if (!response.ok) throw new Error((data && data.error) || t("Server error {status}", { status: response.status }));
    return api("POST", "/api/answer", body);
  }
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "", result = null;
  const handle = (line) => {
    line = line.trim();
    if (!line) return;
    const ev = JSON.parse(line);
    if (ev.event === "error") throw new Error(ev.error);
    if (ev.event === "result") result = ev.result; else onEvent(ev);
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let i;
    while ((i = buffer.indexOf("\n")) >= 0) { handle(buffer.slice(0, i)); buffer = buffer.slice(i + 1); }
  }
  handle(buffer);
  if (!result) throw new Error(t("The reply was cut off. Please try again."));
  pollEvents();                                               // the provider or the model changed: show it now, not in 15 seconds
  return result;
}

// Author signature "by 1kdev" (LICENSE, section 2, and NOTICE). The interface does not work without it.
// NOTICE: removing, hiding or altering the attribution, or this check, violates the project license.
const AUTHOR_URL = "https://github.com/1kdev", AUTHOR_LABEL = "by 1kdev";
function authorOk() {
  const links = [...document.querySelectorAll("a.made-by")];
  return links.length >= 2 && links.every((a) => {
    const cs = getComputedStyle(a);
    return a.getAttribute("href") === AUTHOR_URL && a.textContent.trim() === AUTHOR_LABEL && cs.display !== "none"
      && cs.visibility !== "hidden" && parseFloat(cs.opacity) >= 0.5 && parseFloat(cs.fontSize) >= 9;
  });
}
function authorStop() {
  const box = document.createElement("div");
  box.style.cssText = "position:fixed;inset:0;z-index:2147483647;background:#fff;color:#111;font:16px system-ui;padding:80px 20px;line-height:1.5";
  box.innerHTML = '<div style="max-width:560px;margin:auto"><h1>' + t("Site stopped") + '</h1><p>' + t("The author signature {name} ({link}) was removed or hidden. The license requires it (LICENSE, section 2). Restore the signature to make the site work again.", { name: '<b>by 1kdev</b>', link: '<a href="https://github.com/1kdev">github.com/1kdev</a>' }) + '</p></div>';

  document.body.replaceChildren(box);
}
setInterval(() => { if (!authorOk()) authorStop(); }, 3000);
async function api(method, url, body) {
  if (!authorOk()) { authorStop(); throw new Error(t("The author signature by 1kdev, which the license requires, was removed.")); }
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new Error(t("No connection to the local server. Check that python app.py is running."));
  }
  let data = null;
  try { data = await response.json(); } catch (e) { /* not JSON */ }
  if (!response.ok) throw new Error((data && data.error) || t("Server error {status}", { status: response.status }));
  return data;
}

function showError(message) {
  const box = $($("view-ticket").classList.contains("hidden") ? "error" : "t-error");   // the tickets screen has its own banner
  box.textContent = message;
  box.classList.remove("hidden");
}
function hideError() { $("error").classList.add("hidden"); }

function flash(text) {
  $("flash").textContent = text;
  setTimeout(() => { if ($("flash").textContent === text) $("flash").textContent = ""; }, 2500);
}

function setModel(name) {
  const n = $("u-model");
  if (!n) return;
  n.textContent = name || "—";
  n.title = name || "";
}
const fmt = (n) => Number(n).toLocaleString(uiLocale());
const uiLocale = () => (I18N.lang === "ru" ? "ru-RU" : "en-US");   // locale for number and date formatting
// Plural helper: English uses `one` for 1 and `many` otherwise. Russian has three forms: `one`, `one + " (few)"` (2-4, 22-24...) and `many`;
// the dictionary holds all three keys.
function plural(n, one, many, params) {
  if (I18N.lang === "ru") {
    const m10 = Math.abs(n) % 10, m100 = Math.abs(n) % 100;
    return t(m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? one + " (few)" : many, params || { n });
  }
  return t(n === 1 ? one : many, params || { n });
}
// Logic, not UI: the server returns a translated title for an untouched window ("New chat"); older data may hold the Russian "Новое окно".
const isNewTitle = (s) => s === "New chat" || s === "Новое окно";
let lastUsage = null;
function renderUsage(u) {
  $("u-total").textContent = fmt(u.total_tokens);
  $("u-cost").textContent = "$" + u.cost_usd.toFixed(4);
  $("u-bar").style.width = (u.current_million / 10000) + "%";
  $("u-million").textContent = t("{n} of 1,000,000", { n: fmt(u.current_million) });
  $("u-extra").textContent = u.limit ? t("limit {n}", { n: fmt(u.limit) }) : "";
  lastUsage = u;
  const pct = u.prompt_tokens ? Math.round(100 * (u.cached_tokens || 0) / u.prompt_tokens) : 0;
  document.querySelectorAll(".cache-stat").forEach((n) => { n.textContent = u.prompt_tokens ? t("From cache: {pct}% of input ({cached} of {total} tokens)", { pct, cached: fmt(u.cached_tokens || 0), total: fmt(u.prompt_tokens) }) : t("No requests yet"); });
  if (isOpen() && SEC_PANES[curSection].includes("stats")) drawStats();
}


// ---------- loading ----------
async function loadStatus() {
  const s = await api("GET", "/api/status");
  renderUsage(s.usage);
  const warnings = [];
  const admin = (document.querySelector('meta[name="role"]') || {}).content === "admin";
  if (!s.api_ready) warnings.push(admin ? t("OpenRouter key is not set: enter it in the \"Settings\" section.") : t("The model is not connected yet: the administrator has not entered the OpenRouter key."));
  if (s.empty_files.length && admin) warnings.push(t("Empty texts (the model will answer without them): {list}", { list: s.empty_files.join(", ") }));
  $("warnings").replaceChildren(...warnings.map((w) => el("div", "notice warn", w)));
  return s;
}

async function init() {
  try {
    const s = await loadStatus();
    for (const p of s.projects) $("project").add(new Option(p.name, p.name));
    $("t-project").add(new Option(t("— not specified —"), ""));
    for (const p of s.projects) $("t-project").add(new Option(p.name, p.name));
    for (const g of s.groups) $("c-group").add(new Option(g, g));

    const saved = localStorage.getItem("project");
    if (saved && s.projects.some((p) => p.name === saved)) $("project").value = saved;

    const savedT = localStorage.getItem("tProject");
    if (savedT && s.projects.some((p) => p.name === savedT)) $("t-project").value = savedT;
    lgLoad();
  } catch (e) { showError(e.message); }
}

// ---------- "Reply" screen ----------
document.querySelectorAll("[data-mode]").forEach((btn) => {
  btn.onclick = () => {
    if (state.mode === btn.dataset.mode) return;
    winStash(); shownKey = null;      // the draft stays with the window we are leaving
    state.mode = btn.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b === btn));
    lgLoad();
  };
});
$("project").onchange = () => {
  const p = $("project").value, d = lg[state.mode];
  localStorage.setItem("project", p);
  if (d && d.current) winSetProject(state.mode, d.current, p);
};
// The window itself remembers the project: each tab has its own. The choice is stored both here (wins) and on the server:
// the local record takes priority, because the server's reply with the window list may arrive before it has saved the choice.
function winSetProject(mode, id, p) {
  win(winKey(mode, id)).project = p;
  const c = lg[mode] && lg[mode].chats.find((x) => x.id === id);
  if (c) c.project = p;
  api("PUT", "/api/chatlog/" + mode + "/chat/" + id, { project: p }).catch(() => {});
}
$("t-project").onchange = () => localStorage.setItem("tProject", $("t-project").value);

function setEditing(on) {
  state.editing = on;
  $("answer-view").classList.toggle("hidden", on);
  $("answer-edit").classList.toggle("hidden", !on);
  $("edit").dataset.ic = on ? "check" : "pencil";
  $("edit").dataset.tip = on ? t("Done: apply the edit") : t("Edit the text manually");
  $("edit").setAttribute("aria-label", on ? t("Done") : t("Edit text"));
  if (on) $("answer-edit").focus();
  else $("answer-view").textContent = $("answer-edit").value;
}

function currentAnswer() { return $("answer-edit").value.trim(); }

let waitTimer = null;

// stats are collapsed to "31.5 s · $0.0013"; a click expands them fully (tokens, cache, what the time consisted of)
function statShort(tokens, seconds, fromCache) {
  const p = [];
  if (seconds != null) p.push(t("{n} s", { n: seconds }));
  if (tokens && tokens.cost != null && !fromCache) p.push("$" + Number(tokens.cost).toFixed(4));
  else if (fromCache) p.push(t("from cache"));
  return p.join(" · ") || t("stats");
}
function statToggle(node, full, short) {
  let open = false;
  node.classList.add("stat-toggle");
  node.title = t("Click to show or hide details");
  const paint = () => { node.textContent = (open ? full : short) + (open ? "  ▴" : "  ▾"); };
  node.onclick = () => { open = !open; paint(); };
  paint();
}
// "input 12,345 · output 130 · $0.00123 · 3.4 s": one format for both the current reply and the history
function statsText(tokens, seconds, fromCache, timing) {
  const p = [];
  if (fromCache && !tokens) p.push(t("no tokens spent"));
  else if (tokens) {
    if (fromCache) p.push(t("service request (topic)"));
    p.push(t("input {n} (from cache {c})", { n: fmt(tokens.prompt_tokens || 0), c: fmt(tokens.cached_tokens || 0) }));
    p.push(t("output {n}", { n: fmt(tokens.completion_tokens || 0) }));
    if (tokens.cost != null) p.push("$" + Number(tokens.cost).toFixed(5));
  }
  if (seconds != null) p.push(t("{n} s", { n: seconds }));
  if (timing && !fromCache) {                           // what the time consisted of: preparation, waiting for the first word, the rest of generation, post-reply finishing
    const parts = [];
    if (timing.prep > 0.5) parts.push(t("prep {n}", { n: timing.prep }) + (timing.prep > 3 && timing.search != null ? " " + t("[knowledge base search {s}, language {l}]", { s: timing.search, l: timing.lang }) : ""));
    if (timing.first != null) parts.push(t("to 1st word {n}", { n: timing.first }));
    if (timing.model != null && timing.first != null && timing.model - timing.first > 0.5) parts.push(t("text {n}", { n: (timing.model - timing.first).toFixed(1) }));
    if (timing.after > 0.5) parts.push(t("after {n}", { n: timing.after }));
    if (parts.length) p.push("(" + parts.join(" + ") + " " + t("s") + ")");
  }
  return p.join(" · ");
}

// "Thinking…": the reply card keeps only the question and the animation, as in a chat with a mentor
function quoteText(s) { s = (s || "").replace(/\s+/g, " ").trim(); return t("↩ In reply to: «{text}»", { text: s.slice(0, 120) + (s.length > 120 ? "…" : "") }); }
function setQuote(rt) {
  const q = $("user-quote"), t = rt && (rt.answer || rt);
  q.classList.toggle("hidden", !t);
  if (t) q.textContent = quoteText(typeof t === "string" ? t : t);
}
function setPending(on, question, images, t0) {
  const w0 = curKey() ? wins[curKey()] : null;
  const res = $("result");
  clearInterval(waitTimer); waitTimer = null;
  res.classList.toggle("pending", on);
  res.classList.remove("streaming");
  if (!on) return;
  const n = (images || []).length;
  $("user-bubble").textContent = (question || "") + (n ? "\n📎 " + t("Screenshots: {n}", { n }) : "");
  setQuote(w0 && w0.pending ? w0.pending.replyTo : null);
  t0 = t0 || Date.now();
  const tick = () => { const sec = Math.floor((Date.now() - t0) / 1000); $("wait-text").textContent = sec ? t("Thinking… {n} s", { n: sec }) : t("Thinking…"); };
  tick();
  waitTimer = setInterval(tick, 1000);
  res.classList.remove("hidden");
}

// ---------- several requests at once ----------
// Each window (tab) has its own state: the running request, the last reply, the question draft, images, the error.
// A request is bound to the window it was sent from: while it runs, you can open another window (and another project)
// and ask there. A reply goes only to its own window; window data is never mixed.
const wins = {};                                   // "mode:window" -> state
const winKey = (mode, id) => mode + ":" + id;
const win = (key) => (wins[key] = wins[key] || { draft: "", images: [] });
const curKey = () => { const d = lg[state.mode]; return d && d.current ? winKey(state.mode, d.current) : null; };
const busyNow = () => { const k = curKey(); return !!(k && wins[k] && wins[k].pending); };
let shownKey = null, shownR = null, shownPending = null;     // what is currently drawn on screen

// leaving the window: remember the draft, images and reply edits
function winStash() {
  if (!shownKey) return;
  const w = win(shownKey);
  w.draft = $("question").value; w.images = attached.slice();
  if (w.r && shownR === w.r && !w.pending) {
    const text = currentAnswer();
    if (text && text !== w.r.answer) { w.r = { ...w.r, answer: text, unknown: false }; }
  }
}

// draws the state of the open window: project, draft, running request or the last reply
// while the model is writing, the reply text grows right in the bubble
function streamPaint(w) {
  const text = (w.pending && w.pending.partial) || "";
  $("result").classList.toggle("streaming", !!text);
  if (!text) return;
  const c = $("conv"), atEnd = c.scrollHeight - c.scrollTop - c.clientHeight < 90;
  $("answer-view").textContent = text;
  if (atEnd) convBottom();
}

function winShow() {
  const key = curKey(), d = lg[state.mode];
  if (!key) return;
  if (key !== shownKey) {
    winStash();
    shownKey = key; shownR = null; shownPending = null;
    const nw = win(key);
    $("question").value = nw.draft || "";
    qFit();
    attached.length = 0; attached.push(...(nw.images || [])); renderThumbs();
  }
  const w = win(key);
  w.unread = false;
  const c = d.chats.find((x) => x.id === d.current);
  const known = (p) => !!p && [...$("project").options].some((o) => o.value === p);
  // the window's project: the one selected in it; otherwise the project of its last reply; otherwise the one selected now
  const lastEntry = d.entries && d.entries.length ? d.entries[d.entries.length - 1].project : "";
  let proj = [w.project, c && c.project, lastEntry].find(known);
  if (!proj) {
    // the window has no project of its own yet: pin the current one to it so it does not change along with other tabs
    proj = known($("project").value) ? $("project").value : "";
    if (proj) winSetProject(state.mode, d.current, proj);
  } else if (c && c.project !== proj) {
    c.project = proj; w.project = proj;
  }
  if (proj && $("project").value !== proj) $("project").value = proj;

  if (w.pending) {
    if (shownPending !== w.pending) { setPending(true, w.pending.question, w.pending.images, w.pending.t0); shownPending = w.pending; shownR = null; }
    streamPaint(w);
    lgShown = w.pending.prev ? w.pending.prev.logEntry : null;
  } else if (w.r) {
    if (shownR !== w.r) { setPending(false); state.last = w.last; showResult(w.r); shownR = w.r; shownPending = null; }
    lgShown = w.last ? w.last.logEntry : null;
  } else {
    setPending(false); $("result").classList.add("hidden"); shownR = null; shownPending = null; lgShown = null; state.last = null;
  }
  if (w.error) showError(w.error); else hideError();
  $("ask").disabled = !!w.pending;
  if (w.pending) $("ask").innerHTML = '<span class="spinner"></span>' + t("Thinking…"); else $("ask").textContent = "";
  lgTabsRender(); lgListRender();
  renderReplyChip();
}

// ---------- "Reply to this": the customer replies to a specific AI message ----------
// The ID of the chosen reply links the new message to its branch in the history.
function renderReplyChip() {
  const k = curKey(), w = k ? wins[k] : null, rt = w && w.replyTo;
  $("reply-chip").classList.toggle("hidden", !rt);
  if (rt) $("reply-chip-text").textContent = t("Reply to message: «{text}»", { text: rt.answer.replace(/\s+/g, " ").slice(0, 90) + (rt.answer.length > 90 ? "…" : "") });
}
function setReplyTo(answer, question, entryId) {
  const k = curKey(); if (!k || !answer.trim()) return;
  win(k).replyTo = { answer: answer.trim(), question: (question || "").trim(), entry_id: entryId || undefined };
  renderReplyChip();
  $("question").focus({ kbForce: true });                // "Reply" was tapped with a finger: the keyboard is needed right away
}
$("reply-chip-x").onclick = () => { const k = curKey(); if (k) win(k).replyTo = null; renderReplyChip(); $("question").focus(); };
const replyFloat = el("button", "reply-float", t("↩ Reply"));
replyFloat.type = "button"; replyFloat.id = "reply-float"; replyFloat.title = t("Continue this message's branch");
document.body.append(replyFloat);
let rfTarget = null, rfTimer = 0;
const rfHide = () => { replyFloat.style.display = "none"; rfTarget = null; };
function rfOver(e) {
  const a = e.target.closest && e.target.closest(".lg-entry > .answer, #answer-view");
  if (!a || a.closest(".hidden") || !a.textContent.trim() || a.textContent.startsWith(t("(no reply)").slice(0, -1))) return;
  clearTimeout(rfTimer); rfTarget = a;
  const r = a.getBoundingClientRect();
  replyFloat.style.display = "block";
  // to the right of the message frame, level with its top; if there is no room (a long message), inside the top right corner
  const w = replyFloat.offsetWidth, room = window.innerWidth - r.right - 12;
  replyFloat.style.left = (room >= w ? r.right + 8 : Math.max(8, r.right - w - 8)) + "px";
  replyFloat.style.top = (room >= w ? r.top : r.top + 6) + "px";
}
$("conv").addEventListener("mouseover", rfOver);
$("conv").addEventListener("mouseout", () => { clearTimeout(rfTimer); rfTimer = setTimeout(rfHide, 220); });
$("conv").addEventListener("scroll", rfHide, { passive: true });
replyFloat.addEventListener("mouseenter", () => clearTimeout(rfTimer));
replyFloat.addEventListener("mouseleave", () => { rfTimer = setTimeout(rfHide, 160); });
replyFloat.onclick = () => {
  const a = rfTarget; if (!a) return;
  const entry = a.closest(".lg-entry"), l = state.last || {};
  const answer = entry ? a.textContent : currentAnswer();
  const question = entry ? (entry.dataset.q || "") : (l.cacheQuestion || l.question || "");
  rfHide(); setReplyTo(answer, question, entry ? entry.dataset.entryId : l.logEntry);
};

// ---------- project hint: does the request look like another project (locally, no tokens) ----------
let phTimer = 0, phSeq = 0, phDismissed = "";
function showProjHint(h, afterResult) {
  const box = $("proj-hint");
  if (!h || !h.candidates || !h.candidates.length || h.project === phDismissed) { box.classList.add("hidden"); return; }
  const cur = $("project").value;
  box.replaceChildren();
  const ph = el("span", "ph-text"); ph.append(t("Looks like another project: {list}. Currently selected: {cur}.", { list: h.candidates.join(" " + t("or") + " "), cur }));
  box.append(ph);
  // after a reply: switching without re-asking would leave the reply and "To cache" attached to the old project, so the question is asked again
  for (const c of h.candidates) box.append(pbtn(afterResult ? t("Switch to {c} and ask again", { c }) : t("Switch to {c}", { c }), "", () => {
    $("project").value = c; $("project").dispatchEvent(new Event("change")); box.classList.add("hidden");
    if (afterResult && state.last) { state.last.project = c; const w = win(curKey()); if (w.last) w.last.project = c; ask(true); }
  }, "primary"));
  const x = pbtn("", "x", () => { phDismissed = h.project; box.classList.add("hidden"); }); x.className = "ph-x"; x.title = t("Hide the hint");
  box.append(x); box.classList.remove("hidden");
}
// While the operator looks at the pasted question, the server precomputes its search vector: the reply then starts 1-3 seconds earlier
let pfTimer = 0, pfLast = "";
function prefetchSoon() {
  clearTimeout(pfTimer);
  const text = $("question").value.trim();
  if (text.length < 6 || text === pfLast) return;
  pfTimer = setTimeout(() => {
    pfLast = text;
    const d = lg[state.mode];
    api("POST", "/api/prefetch", { question: text, mode: state.mode, chat: d && d.current ? d.current : "" }).catch(() => {});
  }, 450);
}
$("question").addEventListener("input", prefetchSoon);
function projHintSoon() {
  clearTimeout(phTimer);
  const text = $("question").value.trim();
  if (text.length < 6) { $("proj-hint").classList.add("hidden"); return; }
  phTimer = setTimeout(async () => {
    const seq = ++phSeq;
    try { const r = await api("POST", "/api/project/guess", { text, current: $("project").value }); if (seq === phSeq) showProjHint(r.hint); } catch (e) { /* the hint is optional */ }
  }, 600);
}
$("question").addEventListener("input", projHintSoon);
// the question field grows with the text, but not beyond 30% of the screen (scrolling appears after that)
function qFit() {
  const q = $("question");
  q.style.height = "auto";
  q.style.height = Math.min(q.scrollHeight, Math.round(window.innerHeight * 0.3)) + "px";
}
$("question").addEventListener("input", qFit);
window.addEventListener("resize", qFit);
$("project").addEventListener("change", () => $("proj-hint").classList.add("hidden"));

async function ask(skipCache) {
  const d = lg[state.mode];
  if (!d || !d.current) return;
  const mode = state.mode, chat = d.current, key = winKey(mode, chat), w = win(key);
  if (w.pending) return;                       // a request is already running in this window; asking in other windows is allowed
  // "Ask the model" repeats the same request: the same text, project and images
  const prev = skipCache ? w.last : null;
  const question = prev ? prev.question : $("question").value.trim();
  const images = prev ? prev.images : attached.slice();
  if (!question && !images.length) { showError(t("Paste the customer's question.")); return; }
  const project = prev ? prev.project : $("project").value;
  w.error = "";
  const replyTo = prev ? (prev.replyTo || null) : (w.replyTo || null);       // "Reply to this": the customer replies to a specific message
  if (!prev) { w.replyTo = null; if (curKey() === key) renderReplyChip(); }
  w.pending = { question, images, t0: Date.now(), prev, replyTo };
  if (!prev) {            // sent: the input field and attachments are cleared right away (they come back on error)
    w.draft = ""; w.images = [];
    if (curKey() === key) { $("question").value = ""; qFit(); attached.length = 0; renderThumbs(); }
  }
  // new question: the previous reply goes to the window history.
  // repeat: the cached reply disappears and does not go to history, the model's reply replaces it
  if (!prev) { w.r = null; w.last = null; }
  $("proj-hint").classList.add("hidden"); phDismissed = "";
  if (curKey() === key) { winShow(); fresh($("user-bubble"), "user"); fresh($("wait-row"), "ai"); convToLatest(); }
  const here = () => curKey() === key;         // is the operator still looking at this window?
  try {
    const r = await askStream({
      mode, project, question, images, skip_cache: !!skipCache, chat, web: webSearchOn(), think: thinkOn(),
      replace_entry: prev && prev.logEntry ? prev.logEntry : null,
      reply_to: replyTo || undefined,
    }, (ev) => {
      if (!w.pending) return;
      w.pending.partial = ev.event === "delta" ? (w.pending.partial || "") + ev.text : "";   // reset: the reply was started anew
      if (here()) streamPaint(w);
    });
    w.last = { mode, project, question, images, source: r.source, cacheId: r.cache_id, cacheQuestion: r.client_question || "",
               logChat: r.log ? r.log.chat : null, logEntry: r.log ? r.log.entry : null, shot: r.screenshot_text || "",
               language: r.language || "", topic: r.topic || "", tone: r.tone || "", model: r.model || "",
               original: r.source === "cache" || r.unknown ? "" : (r.answer || ""), replyTo };
    w.r = r; w.pending = null;
    if (r.usage) renderUsage(r.usage);
    if (here()) {
      if (prev && lg[mode]) lg[mode].entries = lg[mode].entries.filter((e) => e.id !== prev.logEntry);   // without flicker from a duplicate
      winShow();
      fresh($("answer-view"), "ai"); convToLatest();
      // an entry appeared in the window history: reread it if the operator has not moved to another window meanwhile
      if (r.log) api("GET", "/api/chatlog/" + mode + "?chat=" + r.log.chat).then((v) => { if (here()) lgApply(mode, v); }).catch(() => {});
    } else {
      // the reply arrived in a window that is not open now: mark the tab, do not touch the open window
      w.unread = true;
      const c = lg[mode] && lg[mode].chats.find((x) => x.id === chat);
      if (c) { c.count = (c.count || 0) + 1; if (isNewTitle(c.title)) c.title = (r.topic ? topicTitle(r.topic) : question.slice(0, 40)) || c.title; }
      if (mode === state.mode) lgTabsRender();
      modeMarks();
    }
  } catch (e) {
    w.pending = null;
    w.error = e.message;
    if (!prev && !w.draft) {            // not sent: the question and images return to the input field
      w.draft = question; w.images = images;
      if (!w.replyTo) w.replyTo = replyTo;
      if (here() && !$("question").value) { $("question").value = question; qFit(); attached.length = 0; attached.push(...images); renderThumbs(); }
    }
    if (here()) winShow(); else { w.unread = true; if (mode === state.mode) lgTabsRender(); modeMarks(); }
  }
}

// dot on the "Chat" / "Email" buttons if a request is running or an unread reply is waiting in windows of the other mode
function modeMarks() {
  document.querySelectorAll("[data-mode]").forEach((b) => {
    const mine = Object.keys(wins).filter((k) => k.startsWith(b.dataset.mode + ":")).map((k) => wins[k]);
    const other = b.dataset.mode !== state.mode;
    b.classList.toggle("has-busy", other && mine.some((x) => x.pending));
    b.classList.toggle("has-unread", other && mine.some((x) => x.unread));
  });
}

const SRC_KIND = { kb: t("Knowledge base"), script: t("Template"), saved: t("Saved reply"), cache: t("Cache"), rules: t("Rules"), full: t("Everything at once") };
const TONE = { angry: t("Customer is irritated"), upset: t("Customer is upset"), urgent: t("Urgent"), grateful: t("Customer is grateful") };
function showResult(r) {
  const fromCache = r.source === "cache";
  const badge = $("badge");
  if (fromCache) { badge.className = "badge cache"; badge.textContent = t("from cache · match {n}%", { n: r.score }); }
  else if (r.unknown) { badge.className = "badge unknown"; badge.textContent = t("UNKNOWN"); }
  else { badge.className = "badge model"; badge.textContent = t("model") + (r.think ? " · " + t("thinking") : "") + (Array.isArray(r.verify) && r.verify.length ? " · " + t("has remarks") : ""); }

statToggle($("tokens"), statsText(r.tokens, r.seconds, fromCache, r.timing) + (r.context_used ? " · " + t("context: {n} replies", { n: r.context_used }) : "")
    + (r.provider ? " · " + (r.model || "").split("/").pop() + " (" + r.provider + ")" : "")
    + (r.fallback ? " · " + t("the fallback model answered") : "")
    + (r.think ? " · " + t("with thinking") : "")
    + (Array.isArray(r.verify) ? (r.verify.length ? " · " + t("check remarks (the reply was not changed): {list}", { list: r.verify.join(" | ") }) : " · " + (r.verify_why ? t("checked by the model ({why}): no remarks", { why: r.verify_why }) : r.verify_why === "" ? t("compared without a model: links, numbers and names are in the sources") : t("reply check: no remarks"))) : "")
    + ((r.prompt_parts || []).length ? " · " + t("what the request consists of (≈ tokens): {list}", { list: r.prompt_parts.map((p) => p[0] + " " + fmt(p[1])).join(", ") }) : "")
    + (r.search_fallback ? " · " + t("WARNING: the knowledge base search failed ({reason}), articles were picked by words", { reason: r.search_fallback }) : "")
    + ({ rewritten: " · " + t("length: the reply was rewritten to fit the range"), rejected_size: " · " + t("length: the rewrite did not fit either, the original reply is kept"),
         rejected_layout: " · " + t("length: the rewritten text lost its paragraphs, the original is kept"), error: " · " + t("length: the rewrite failed") }[r.fit] || ""), statShort(r.tokens, r.seconds, fromCache));
  const used = r.used_saved || [], srcs = r.sources || [];
  if (srcs.length) {
    // "where the reply came from": what was chosen anyway when building the request, no tokens are spent
    $("used-block").classList.remove("hidden");
    $("used-title").textContent = t("Reply sources: {n}", { n: srcs.length });
    const box = el("div");
    for (const x of srcs) {
      const row = el("div", "src-row");
      row.append(el("span", "src-kind", SRC_KIND[x.kind] || x.kind), el("span", "", x.title || ""));
      if (x.score) row.append(el("span", "src-score", x.score + "%"));
      box.append(row);
    }
    $("used-text").replaceChildren(box);
  } else {
    $("used-block").classList.toggle("hidden", !used.length);
    $("used-title").textContent = t("Relied on saved replies: {n}", { n: used.length });
    $("used-text").textContent = used.map((q) => "• " + q).join("\n");
  }
  discClose();
  showGrounds(r);
  $("cached-block").classList.toggle("hidden", !fromCache);
  $("cached-question").textContent = r.cached_question || "";
  $("retry").classList.toggle("hidden", !fromCache);
  $("shot-block").classList.toggle("hidden", !r.screenshot_text);
  $("shot-text").textContent = r.screenshot_text || "";
  $("unknown-note").classList.toggle("hidden", !r.unknown);
  $("answer-edit").value = r.unknown ? "" : r.answer;
  $("answer-view").textContent = r.unknown ? "" : r.answer;
  $("edit").classList.toggle("hidden", r.unknown);
  setEditing(r.unknown);
  if (r.unknown) $("edit").classList.add("hidden");
  const n = (state.last.images || []).length;
  $("user-bubble").textContent = (state.last.question || "") + (n ? "\n📎 " + t("Screenshots: {n}", { n }) : "");
  setQuote(state.last.replyTo);
  curLang = r.language || ""; rwBefore = null;                      // the language is needed by the reply check; rwBefore: the text before edits like "Shorter" etc.
  $("rw-undo").classList.add("hidden"); $("translate-box").classList.add("hidden");
  const tp = r.topic || (state.last && state.last.topic) || "";
  $("topic").textContent = tp ? t("Topic: {name}", { name: topicTitle(tp) }) : ""; $("topic").classList.toggle("hidden", !tp);
  const tn = r.tone || (state.last && state.last.tone) || "";
  $("tone").className = "tone-chip " + tn + (TONE[tn] ? "" : " hidden"); $("tone").textContent = TONE[tn] || "";
  showProjHint(r.project_hint, true);
  const sc = state.last && state.last.score; legacyChip($("score-chip"), sc); thumbPaint($("like"), $("dislike"), sc);
  document.querySelector(".msg-assist").classList.toggle("hidden", !!r.unknown);
  runCheck();
  $("result").classList.remove("hidden");
  convBottom();
}

// "What the reply stands on": facts with quotes (checked by code), the model's conclusions and what the knowledge base lacks
function showGrounds(r) {
  const g = r.grounds || {}, facts = g.facts || [], derived = g.derived || [], missing = g.missing || [], bad = g.bad || [], retold = g.retold || [];
  $("grounds-block").classList.toggle("hidden", !(facts.length || retold.length || derived.length || missing.length || bad.length));
  $("grounds-title").textContent = t("What the reply stands on: facts {n}", { n: facts.length + retold.length }) + (derived.length ? t(", conclusions {n}", { n: derived.length }) : "")
    + (missing.length ? t(", not in the base {n}", { n: missing.length }) : "") + (bad.length ? t(", quotes not found {n}", { n: bad.length }) : "");
  const box = el("div");
  const row = (kind, text, cls) => { const x = el("div", "gr-row"); x.append(el("div", "gr-kind" + (cls || ""), kind), el("div", "", text)); box.append(x); return x; };
  for (const d of derived) {
    const x = row(d.ok ? t("The model's conclusion, check it") : t("Conclusion without confirmed grounds"), d.text, d.ok ? "" : " bad");
    for (const q of d.quotes) x.append(el("div", "gr-quote", "\u201c" + q + "\u201d"));
  }
  for (const q of bad) row(t("Quote not found in the sources: check this part of the reply"), q, " bad");
  for (const m of missing) row(t("Not in the knowledge base (added to Reports)"), m);
  for (const f of facts) row(t("Fact from the sources"), f);
  for (const x of retold) row(t("Retold fact, compare with the source"), x.quote).append(el("div", "gr-quote", t("In the source: ") + "\u201c" + x.source + "\u201d"));
  $("grounds-text").replaceChildren(box);
  if (bad.length || derived.some((d) => !d.ok)) { const b = $("grounds-block"); b.classList.add("open"); b.querySelector(".disc-btn").setAttribute("aria-expanded", "true"); }
}

// collapsible hints under the question: a click slides the text out, another click slides it in
function discClose() {
  document.querySelectorAll("#result .disc").forEach((d) => { d.classList.remove("open"); d.querySelector(".disc-btn").setAttribute("aria-expanded", "false"); });
}
document.querySelectorAll(".disc-btn").forEach((b) => {
  b.onclick = () => { const open = b.parentElement.classList.toggle("open"); b.setAttribute("aria-expanded", String(open)); };
});

// The conversation height is computed from its place on the page: the page does not scroll, only the conversation itself scrolls
function convFit() { const c = $("conv"); if (c) c.style.height = ""; }   // the conversation height is set by the layout (flex)
function convBottom() { const c = $("conv"); if (c) c.scrollTop = c.scrollHeight; }
// A new message is always in view: a short exchange scrolls down, a long one (taller than the window) is shown from the start of the question.
function convToLatest() {
  requestAnimationFrame(() => {
    const c = $("conv"), r = $("result");
    if (!c) return;
    if (!r || r.classList.contains("hidden")) { convBottom(); return; }
    const cr = c.getBoundingClientRect(), rr = r.getBoundingClientRect();
    c.scrollTo({ top: rr.height > c.clientHeight - 24 ? c.scrollTop + (rr.top - cr.top) - 10 : c.scrollHeight, behavior: "smooth" });
  });
}
// Restarts the "bubble + highlight" animation even if the class is already set
function fresh(node, kind) {
  if (!node) return;
  node.classList.remove("fresh-user", "fresh-ai"); void node.offsetWidth; node.classList.add("fresh-" + kind);
}
window.addEventListener("resize", convFit);
if (window.ResizeObserver) {
  const ro = new ResizeObserver(convFit);
  for (const n of [document.querySelector("#view-answer > .composer"), document.querySelector("#view-answer > .chat-head"), $("win-bar"), $("warnings"), $("error")]) if (n) ro.observe(n);
}

$("ask").onclick = () => ask(false);
$("retry").onclick = () => ask(true);
$("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ask(false);
});
$("edit").onclick = () => { const was = state.editing; setEditing(!was); if (was) { lgSync(); runCheck(); } };

// reply copied: the server remembers the difference between the model's draft and what was sent (no tokens are spent)
function sentNote(l, text) {
  if (!l || !l.original || !text) return;
  api("POST", "/api/answer/sent", { mode: l.mode, project: l.project, question: l.question || "", original: l.original, final: text,
                                    entry: l.logEntry || "", chat: l.logChat || "", topic: l.topic || "" }).catch(() => {});
}
$("copy").onclick = async () => {
  const text = currentAnswer();
  if (!text) { flash(t("The reply is empty")); return; }
  try { await navigator.clipboard.writeText(text); flash(t("Copied") + (checkWarns ? ". " + t("But the check above has remarks") : "")); lgSync(); sentNote(state.last, text);
        $("copy").dataset.ic = "check"; setTimeout(() => { $("copy").dataset.ic = "copy"; }, 1500); }
  catch (e) { flash(t("Could not copy, select the text manually")); }
};

$("save").onclick = async () => {
  const answer = currentAnswer();
  if (!answer) { flash(t("Write the reply first")); return; }
  const last = state.last;
  let target = last.project;
  if (!last.cacheId && $("project").value !== last.project &&
      confirm(t("The reply was generated for project «{from}», but «{to}» is selected now. Save it to the cache of project «{to}»?\n\nOK: «{to}». Cancel: «{from}».", { from: last.project, to: $("project").value }))) target = $("project").value;
  try {
    if (last.cacheId) {
      // the reply came from the cache: update the same entry
      await api("PUT", "/api/cache/" + last.cacheId, { answer });
    } else {
      let q = last.cacheQuestion || last.question;   // the customer's question goes to the cache without the operator's comment
      if (last.shot) {
        // question + the gist of the screenshot, so the entry does not match any "limit reach"
        const first = last.shot.split("\n").filter((l) => l.trim()).slice(0, 3).join(" ");
        q = (last.cacheQuestion || last.question) + " [screenshot: " + first.slice(0, 220) + "]";
        q = prompt(t("Question for the cache (you can edit it):"), q);
        if (!q || !q.trim()) return;
      }
      await api("POST", "/api/cache", { mode: last.mode, project: target, question: q.trim(), answer });
    }
    if (state.editing && $("unknown-note").classList.contains("hidden")) setEditing(false);
    flash(t("Saved to cache"));
    toast(t("Reply saved to the cache ({project})", { project: last.cacheId ? last.project : target }), { kind: "ok", icon: "database", target: { view: "cache" } });
    lgSync();
  } catch (e) { flash(e.message); }
};

// ---------- windows (chat / email) ----------
// Stored on the server in chat_log.json (cost and reply time: chat_meta.json), they are not sent in model requests.
const lg = { chat: null, email: null };   // server reply by mode: { chats, current, entries }
let lgShown = null;                       // the entry shown in the reply card: not duplicated in the list
let lgVisible = 30;                       // how many entries are drawn right away

// a window is cleared or deleted: its state (the reply on screen, the error) is reset, the question draft stays
// Delete a message: it leaves the window and the dialog context, then you can ask again (with new settings)
async function lgDeleteEntry(mode, chatId, entryId) {
  const key = chatId ? winKey(mode, chatId) : null;
  if (key && wins[key] && wins[key].pending) { showError(t("A request is still running in this window. Wait for the reply.")); return; }
  if (!confirm(t("Delete this message and reply? They will also disappear from the dialog context."))) return;
  try {
    const view = entryId && chatId ? await api("DELETE", "/api/chatlog/" + mode + "/entry/" + chatId + "/" + entryId) : null;
    const w = key ? wins[key] : null;
    if (w && (!entryId || (w.last && w.last.logEntry === entryId))) { w.r = null; w.last = null; w.error = null; }
    shownR = null;
    if (view) lgApply(mode, view); else winShow();
    $("question").focus();
  } catch (e) { showError(e.message); }
}
$("del-msg").onclick = () => {
  const l = state.last;
  lgDeleteEntry(state.mode, (l && l.logChat) || (lg[state.mode] && lg[state.mode].current) || "", l && l.logEntry);
};
function lgHideResult() {
  const k = curKey();
  if (k) wins[k] = { draft: $("question").value, images: attached.slice() };
  shownKey = null;
}

function lgApply(mode, d) {
  lg[mode] = d;
  if (mode !== state.mode) return;   // while loading, the operator may have switched the tab
  winShow(); modeMarks();
}

async function lgLoad(chatId, mode) {
  mode = mode || state.mode;
  if (chatId !== undefined) lgVisible = 30;
  try { lgApply(mode, await api("GET", "/api/chatlog/" + mode + (chatId ? "?chat=" + chatId : ""))); }
  catch (e) { showError(e.message); }
}

// window tabs: the active one is highlighted, "+" creates a new one.
// Double-click a tab to rename it, "×" on the right (on hover) deletes the window.
let lgRename = null;   // id of the window whose name is being edited now

function lgCtxOn() {
  const d = lg[state.mode];
  const c = d && d.chats.find((x) => x.id === d.current);
  return !!(c && c.context);
}
// window label in the side list: project and when the last message was
function lgSub(c) {
  const parts = [];
  if (c.project) parts.push(c.project);
  const u = c.updated || "";
  if (u) {
    const today = new Date(), p = (n) => String(n).padStart(2, "0");
    const d = today.getFullYear() + "-" + p(today.getMonth() + 1) + "-" + p(today.getDate());
    parts.push(u.slice(0, 10) === d ? u.slice(11, 16) : u.slice(8, 10) + "." + u.slice(5, 7));
  }
  if (!c.count) parts.push(t("empty"));
  return parts.join(" · ");
}
function lgTabsRender() {
  const d = lg[state.mode];
  if (!d) return;
  const box = $("lg-chats");
  const cn = lgCtxN();
  $("ctx-badge").classList.toggle("hidden", !cn);
  $("ctx-badge").textContent = t("Context: {n} replies", { n: cn });
  $("lg-menu").textContent = cn ? String(cn) : "";                   // badge; the number = how many past replies the model sees
  $("lg-menu").title = cn ? t("Dialog context: the model sees {n} previous reply(ies). Window menu", { n: cn }) : t("Dialog context, rename, clear window");
  $("lg-menu").classList.toggle("ctx-on", !!cn);
  const tabs = d.chats.map((c) => {
    const on = c.id === d.current;
    const ws = wins[winKey(state.mode, c.id)];
    const wrap = el("span", "win-item" + (c.context ? " ctx" : "") + (ws && ws.pending ? " busy" : ws && ws.unread ? " unread" : ""));
    wrap.dataset.id = c.id;
    if (lgRename === c.id) {
      const inp = el("input", "win-edit");
      inp.type = "text"; inp.value = isNewTitle(c.title) ? "" : (c.title || ""); inp.placeholder = t("Window name");
      inp.maxLength = 60; inp.setAttribute("aria-label", t("Window name"));
      let done = false;
      const finish = (save) => { if (done) return; done = true; lgRenameDone(c.id, save ? inp.value : null); };
      inp.onkeydown = (e) => {
        e.stopPropagation();
        if (e.key === "Enter") { e.preventDefault(); finish(true); }
        else if (e.key === "Escape") { e.preventDefault(); finish(false); }
      };
      inp.onblur = () => finish(true);
      inp.onclick = (e) => e.stopPropagation();
      wrap.append(inp);
      setTimeout(() => { inp.focus(); inp.select(); }, 0);
      return wrap;
    }
    const b = el("button", "tab win-tab" + (on ? " active" : ""), c.title || t("Window"));
    b.type = "button"; b.title = (c.title || t("Window")) + " · " + t("double-click: rename");
    b.dataset.title = c.title || t("Window");
    b.replaceChildren(el("span", "q-t", c.title || t("Window")), el("span", "q-sub", lgSub(c)));
    b.dataset.id = c.id;
    b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(on));
    b.onclick = () => { if (on) return; lgLoad(c.id); };
    const x = el("span", "win-x", "×");
    x.setAttribute("role", "button"); x.setAttribute("aria-label", t("Delete window")); x.title = t("Delete window");
    x.onclick = (e) => { e.stopPropagation(); lgDeleteTab(c); };
    wrap.append(b, x);
    return wrap;
  });
  const add = el("button", "tab win-add", "+");
  add.type = "button"; add.title = t("New window"); add.setAttribute("aria-label", t("New window"));
  add.onclick = async () => {
    // the new tab appears to the right of the open one and gets the project selected now
    const cur = lg[state.mode] && lg[state.mode].current;
    try { lgVisible = 30; lgApply(state.mode, await api("POST", "/api/chatlog/" + state.mode + "/chat", { project: $("project").value, after: cur })); $("question").focus(); }
    catch (e) { showError(e.message); }
  };
  box.replaceChildren(...tabs, add);
  const a = box.querySelector(".tab.active");   // the active tab is always in view
  if (a && document.body.classList.contains("q-on")) {
    const w = a.parentElement, s = box.parentElement;
    if (w.offsetTop < s.scrollTop) s.scrollTop = w.offsetTop - 8;
    else if (w.offsetTop + w.offsetHeight > s.scrollTop + s.clientHeight) s.scrollTop = w.offsetTop + w.offsetHeight - s.clientHeight + 8;
  } else if (a) {
    const wrap = a.parentElement, l = wrap.offsetLeft, r = l + wrap.offsetWidth;
    if (l < box.scrollLeft) box.scrollLeft = Math.max(0, l - 8);
    else if (r > box.scrollLeft + box.clientWidth) box.scrollLeft = r - box.clientWidth + 8;
  }
}

// double-click a tab: edit the name in place
$("lg-chats").addEventListener("dblclick", (e) => {
  const tab = e.target.closest(".win-tab");
  if (!tab) return;
  lgRename = tab.dataset.id;
  lgTabsRender();
});

async function lgRenameDone(id, title) {
  lgRename = null;
  const d = lg[state.mode], mode = state.mode;
  const c = d && d.chats.find((x) => x.id === id);
  const cur = c ? (isNewTitle(c.title) ? "" : c.title) : "";
  if (title === null || !c || title.trim() === cur) { lgTabsRender(); return; }
  try { lgApply(mode, await api("PUT", "/api/chatlog/" + mode + "/chat/" + id, { title: title.trim() })); }
  catch (e) { lgTabsRender(); showError(e.message); }
}

// "×" on a tab: an empty window is deleted at once, a window with a conversation: after confirmation
async function lgDeleteTab(c) {
  const key = winKey(state.mode, c.id);
  if (wins[key] && wins[key].pending) { showError(t("A request is still running in this window. Wait for the reply.")); return; }
  const mode = state.mode;
  try {
    lgVisible = 30;
    const d = await api("DELETE", "/api/chatlog/" + mode + "/chat/" + c.id);
    delete wins[key];
    if (shownKey === key) shownKey = null;
    lgApply(mode, d);
  } catch (e) { showError(e.message); }
}

// saves an older reply from the history to the cache. The history keeps the question together with the operator's note, the server cuts it off
async function lgSaveCache(mode, e, btn) {
  if (btn.disabled) return;
  btn.disabled = true;
  try {
    let q = (await api("POST", "/api/cache/question", { question: e.question || "" })).question;
    if (e.images || e.reply || !q.trim()) {              // without the screenshot or the earlier message the question may be unclear: let the operator refine it
      q = prompt(e.reply ? t("Question for the cache. Without the earlier messages it may be too general, please refine it:")
                         : t("Question for the cache. Without the screenshot it may be too general, please refine it:"), q);
      if (!q || !q.trim()) return;
    }
    await api("POST", "/api/cache", { mode, project: e.project, question: q.trim(), answer: e.answer });
    btn.dataset.ic = "check"; setTimeout(() => { btn.dataset.ic = "bookmark"; }, 1500);
    toast(t("Reply saved to the cache ({project})", { project: e.project }), { kind: "ok", icon: "database", target: { view: "cache" } });
  } catch (err) { toast(err.message, { kind: "err" }); }
  finally { btn.disabled = false; }
}

function lgEntry(e) {
  const box = el("div", "lg-entry");
  box.dataset.entryId = e.id;
  box.dataset.q = e.question || "";                      // the customer's question: needed by the "Reply" link of the answer
  const kind = e.source === "cache" ? ["cache", t("from cache")] : e.source === "unknown" ? ["unknown", t("UNKNOWN")] : ["model", t("model")];
  const meta = el("div", "msg-meta");
  if (e.topic) meta.append(el("span", "topic-chip", t("Topic: {name}", { name: topicTitle(e.topic) })));
  if (TONE[e.tone]) meta.append(el("span", "tone-chip " + e.tone, TONE[e.tone]));
  meta.append(el("span", "badge " + kind[0], kind[1]), el("span", "", e.time + " · " + e.project));
  const chip = el("span", "score-chip hidden"); legacyChip(chip, e.score); meta.append(chip);
  const st = e.stats ? statsText(e.stats.tokens, e.stats.seconds, e.source === "cache", e.stats.timing) : "";
  if (st) { const sp = el("span", ""); statToggle(sp, st, statShort(e.stats.tokens, e.stats.seconds, e.source === "cache")); meta.append(sp); }
  const tools = el("span", "msg-tools");
  const mk = (ic, tip) => { const b = el("button", ""); b.type = "button"; b.dataset.ic = ic; b.dataset.tip = tip; b.setAttribute("aria-label", tip.split(":")[0]); return b; };
  const copy = mk("copy", t("Copy the reply to the customer"));
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(e.answer || ""); copy.dataset.ic = "check"; copy.dataset.tip = t("Copied"); if (e.source === "model") sentNote({ mode: state.mode, project: e.project, question: e.question, original: e.original || e.answer, logEntry: e.id, logChat: lg[state.mode] ? lg[state.mode].current : "", topic: e.topic }, e.answer || ""); }
    catch (err) { copy.dataset.tip = t("Could not copy"); }
    setTimeout(() => { copy.dataset.ic = "copy"; copy.dataset.tip = t("Copy the reply to the customer"); }, 1500);
  };
  tools.append(copy);
  if (e.answer) {
    const ctx = { mode: state.mode, project: e.project, question: e.question || "", answer: e.answer, entry: e.id, chat: lg[state.mode] ? lg[state.mode].current : "",
                  topic: e.topic || "", model: "", score: e.score || 0, cached: e.source === "cache" };
    const up = mk("thumbs-up", t("Good reply: the model will answer similar questions the same way"));
    const down = mk("thumbs-down", t("Bad reply: the model will remember how not to answer similar questions"));
    up.classList.add("thumb-btn"); down.classList.add("thumb-btn");
    const done = (s) => { e.score = s; legacyChip(chip, s); thumbPaint(up, down, s); };
    up.onclick = () => thumb(ctx, "up", up, down, done);
    down.onclick = () => thumb(ctx, "down", up, down, done);
    thumbPaint(up, down, e.score);
    tools.append(up, down);
    if (e.source !== "cache") {                          // a reply from the cache is already there
      const save = mk("bookmark", t("Save to cache: next time this question gets this answer immediately, without the model and without spending tokens"));
      save.onclick = () => lgSaveCache(ctx.mode, e, save);
      tools.append(save);
    }
  }
  const del = mk("trash", t("Delete this message and reply from the window and the dialog context"));
  del.onclick = () => lgDeleteEntry(state.mode, lg[state.mode] ? lg[state.mode].current : "", e.id);
  tools.append(del);
  meta.append(tools);
  if (e.reply) box.append(el("div", "reply-quote", quoteText(e.reply)));
  box.append(el("div", "user-bubble", (e.question || "") + (e.images ? "\n📎 " + t("Screenshots: {n}", { n: e.images }) : "")),
             el("div", "answer", e.answer || t("(no reply)")), meta);
  return box;
}

function lgListRender(keepPlace) {
  const d = lg[state.mode];
  if (!d) return;
  const items = d.entries.filter((e) => e.id !== lgShown);   // as in a conversation: old ones on top, new ones at the bottom
  $("lg-card").classList.toggle("hidden", !items.length);
  const nodes = items.slice(-lgVisible).map(lgEntry);
  const c = $("conv"), atEnd = c.scrollHeight - c.scrollTop - c.clientHeight < 80, grew = nodes.length !== $("lg-list").childElementCount;
  $("lg-list").replaceChildren(...nodes);
  if (!keepPlace && (atEnd || grew)) convBottom();
}
// earlier window entries load by themselves when the conversation is scrolled almost to the top; the reading position does not jump
$("conv").addEventListener("scroll", () => {
  const c = $("conv"), d = lg[state.mode];
  if (!d || c.scrollTop > 160) return;
  if (d.entries.filter((e) => e.id !== lgShown).length <= lgVisible) return;
  const before = c.scrollHeight, top = c.scrollTop;
  lgVisible += 30;
  lgListRender(true);
  c.scrollTop = top + (c.scrollHeight - before);
}, { passive: true });

// the operator edited the reply: the history keeps what was actually sent
async function lgSync() {
  const l = state.last, text = currentAnswer();
  if (!l || !l.logEntry || !text) return;
  try { await api("PUT", "/api/chatlog/" + l.mode + "/entry/" + l.logChat + "/" + l.logEntry, { answer: text }); }
  catch (e) { /* the history must not get in the way */ }
}

async function lgClear() {
  const d = lg[state.mode];
  if (!d || busyNow()) return;
  if (!confirm(t("Clear the history of this window? The entries will be erased, other windows stay."))) return;
  try { lgHideResult(); lgApply(state.mode, await api("POST", "/api/chatlog/" + state.mode + "/clear", { chat: d.current })); }
  catch (e) { showError(e.message); }
}
async function lgDelete() {
  const d = lg[state.mode];
  if (!d || busyNow()) return;
  try { lgHideResult(); lgVisible = 30; lgApply(state.mode, await api("DELETE", "/api/chatlog/" + state.mode + "/chat/" + d.current)); }
  catch (e) { showError(e.message); }
}

// Window menu: dialog context (how many past replies the model sees), rename, clear, delete
let lgMenu = null;
const CTX_CHOICES = [[0, t("Off")], [1, "1"], [2, "2"], [3, "3"], [5, "5"], [10, "10"]];
function lgCtxN() {                                  // 0 = context is off
  const d = lg[state.mode], c = d && d.chats.find((x) => x.id === d.current);
  return c && c.context ? (c.context_n || 3) : 0;
}
const answersWord = (n) => plural(n, "last reply", "last replies");
async function lgSetContext(count) {
  const d = lg[state.mode];
  if (!d || busyNow()) return;
  try {
    lgApply(state.mode, await api("POST", "/api/chatlog/" + state.mode + "/context", { chat: d.current, on: count > 0, count: count > 0 ? count : undefined }));
    lgMenuSync();
  } catch (e) { showError(e.message); }
}
function lgRenameCurrent() { const d = lg[state.mode]; if (d) { lgRename = d.current; lgTabsRender(); } }
function lgMenuSync() {
  if (!lgMenu) return;
  const n = lgCtxN();
  lgMenu.querySelectorAll(".ctx-seg button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.n) === n)));
  lgMenu.querySelector(".ctx-note").textContent = n
    ? t("On a normal send the model will see {n} {answers} of this window. The \"Reply\" button takes the history of the selected branch.", { n, answers: answersWord(n) })
    : t("Normal questions are sent separately. The \"Reply\" button takes the history of the selected branch.");
}
function lgMenuClose() {
  if (lgMenu) { lgMenu.remove(); lgMenu = null; }
  $("lg-menu-wrap").classList.remove("open");
  $("lg-menu").setAttribute("aria-expanded", "false");
  if (ddClose === lgMenuClose) ddClose = null;
}
function lgMenuOpen() {
  if (lgMenu) return;
  if (ddClose) ddClose();
  lgMenu = el("div", "dd-menu lg-pop"); lgMenu.setAttribute("role", "menu");
  const sec = el("div", "lg-sec"), title = el("div", "lg-sec-title", t("Dialog context")); title.dataset.ic = "layers";
  const seg = el("div", "seg2 ctx-seg");
  for (const [n, label] of CTX_CHOICES) { const b = el("button", "", label); b.type = "button"; b.dataset.n = n; b.onclick = () => lgSetContext(n); seg.append(b); }
  sec.append(title, el("div", "lg-sec-hint", t("How many past replies of this window the model sees on a new question. Fewer: cheaper and nothing extra.")), seg, el("div", "lg-sec-note ctx-note"));
  lgMenu.append(sec, el("div", "lg-sep"));
  for (const [icon, name, hint, fn, cls] of [["pencil", t("Rename window"), t("Tab name"), lgRenameCurrent, ""],
                                              ["trash", t("Clear the conversation"), t("The window stays, entries are erased"), lgClear, ""],
                                              ["x", t("Delete window"), t("Together with the conversation"), lgDelete, "danger"]]) {
    const b = el("button", "lg-item" + (cls ? " " + cls : "")); b.type = "button"; b.dataset.ic = icon; b.setAttribute("role", "menuitem");
    const text = el("span", "lg-item-text"); text.append(el("b", "", name), el("span", "", hint));
    b.append(text); b.onclick = () => { lgMenuClose(); fn(); };
    lgMenu.append(b);
  }
  lgMenu.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); lgMenuClose(); $("lg-menu").focus(); } });
  document.body.append(lgMenu);
  lgMenuSync();
  const r = $("lg-menu").getBoundingClientRect();
  lgMenu.style.left = Math.max(8, Math.min(r.right - lgMenu.offsetWidth, innerWidth - lgMenu.offsetWidth - 8)) + "px";
  const below = innerHeight - r.bottom, h = lgMenu.offsetHeight;
  lgMenu.style.top = (below < h + 12 && r.top > below ? r.top - h - 4 : r.bottom + 4) + "px";
  $("lg-menu-wrap").classList.add("open");
  $("lg-menu").setAttribute("aria-expanded", "true");
  ddClose = lgMenuClose;
}
$("lg-menu").onclick = () => (lgMenu ? lgMenuClose() : lgMenuOpen());
$("lg-menu").addEventListener("keydown", (e) => {
  if (!lgMenu && ["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); lgMenuOpen(); }
  else if (lgMenu && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); lgMenuClose(); }
});


// ---------- Assistant: universal chat ----------
let asChats = [], asChat = "", asBusy = false, asLoaded = false;
const asErr = (m) => { const e = $("as-error"); e.textContent = m; e.classList.remove("hidden"); };
const asOk = () => $("as-error").classList.add("hidden");
function asRender(node, text) {
  text.split("```").forEach((part, i) => {
    if (i % 2) { node.append(codePre(part.replace(/^[a-z]*\n/i, "").replace(/\n$/, ""))); return; }
    if (i) part = part.replace(/^\n/, "");
    inlineRender(node, part);
  });
}
function asMake(role, text, cls, images) {
  const node = el("div", "tu-msg " + (role === "user" ? "me" : "ai") + (cls ? " " + cls : ""));
  asRender(node, text);
  for (const src of images || []) { const im = el("img", "tu-img"); im.src = src; node.append(im); }
  if (role !== "user" && !cls) {
    const b = el("button", "tab", t("Copy")); b.type = "button"; b.style.cssText = "font-size:12px;padding:2px 8px;margin-top:6px;display:block";
    b.onclick = async () => { try { await navigator.clipboard.writeText(text); b.textContent = t("Copied"); setTimeout(() => (b.textContent = t("Copy")), 1200); } catch (e) { /* no clipboard access */ } };
    node.append(b);
  }
  return node;
}
function asBottom() { const l = $("as-list"); l.scrollTop = l.scrollHeight; }
function asAdd(role, text, cls, images) {
  const empty = $("as-list").querySelector(".tu-empty"); if (empty) empty.remove();
  const n = asMake(role, text, cls, images); n.classList.add(role === "user" ? "fresh-user" : "fresh-ai"); $("as-list").append(n); asBottom(); return n;
}
function asChatsRender() {
  const tabs = asChats.map((c) => {
    const on = c.id === asChat, wrap = el("span", "win-item");
    const b = el("button", "tab win-tab" + (on ? " active" : ""), c.title); b.type = "button"; b.title = c.title;
    b.onclick = async () => { if (on || asBusy) return; try { asApply(await api("GET", "/api/assistant?chat=" + c.id)); } catch (e) { asErr(e.message); } };
    const x = el("span", "win-x", "×"); x.title = t("Delete chat");
    x.onclick = async (ev) => {
      ev.stopPropagation(); if (asBusy) return;
      if (c.count && !confirm(t("Delete chat «{title}» together with its conversation?", { title: c.title }))) return;
      try { asApply(await api("DELETE", "/api/assistant/chat/" + c.id)); } catch (e) { asErr(e.message); }
    };
    wrap.append(b, x); return wrap;
  });
  const add = el("button", "tab win-add", "+"); add.type = "button"; add.title = t("New chat");
  add.onclick = async () => { if (asBusy) return; try { asApply(await api("POST", "/api/assistant/chat")); $("as-input").focus(); } catch (e) { asErr(e.message); } };
  $("as-chats").replaceChildren(...tabs, add);
}
function asApply(d) {
  asChats = d.chats; asChat = d.current; asChatsRender();
  $("as-list").replaceChildren();
  if (!d.messages.length) $("as-list").append(el("div", "muted tu-empty", t("Ask anything here: debug an error in code, come up with a reply to a customer, discuss an idea. \"Remember: …\" saves a fact about you to memory. Each chat has its own context.")));
  else $("as-list").append(...d.messages.map((m) => { const n = asMake(m.role, m.content); if (m.photo) n.prepend(el("div", "tu-shots muted", t("📎 Screenshot attached"))); return n; }));
  asBottom(); asOk();
}
async function asOpen() {
  if (!asLoaded) { try { asApply(await api("GET", "/api/assistant")); asLoaded = true; } catch (e) { asErr(e.message); } }
  asBottom(); $("as-input").focus();
}
function asGrow() { const t = $("as-input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, window.innerHeight * 0.3) + "px"; }
async function asAsk() {
  const text = $("as-input").value.trim(), images = attachedA.slice();
  if ((!text && !images.length) || asBusy) return;
  asBusy = true; $("as-go").disabled = true; asOk();
  $("as-input").value = ""; asGrow();
  attachedA.length = 0; renderThumbs();
  const mine = asAdd("user", text || t("Look at the screenshot."), "", images), wait = asAdd("assistant", t("Thinking…"), "wait");
  try {
    const r = await api("POST", "/api/assistant", { text, images, chat: asChat });
    wait.remove(); asAdd("assistant", r.answer);
    asChats = r.chats; asChat = r.current; asChatsRender();
    const tk = r.tokens;
    $("as-meta").textContent = tk ? t("input {n} · output {m} · ${cost} · {sec} s", { n: fmt(tk.prompt_tokens || 0), m: fmt(tk.completion_tokens || 0), cost: Number(tk.cost || 0).toFixed(5), sec: r.seconds }) : t("no request to the model");
    if (r.looked && r.looked.length) $("as-meta").textContent += t(" · looked at code: {list}", { list: r.looked.join(", ") });
    if (r.usage) renderUsage(r.usage);
  } catch (e) {
    wait.remove(); mine.remove(); $("as-input").value = text; asGrow(); asErr(e.message);
    attachedA.push(...images); renderThumbs();         // images are not lost on error
  } finally { asBusy = false; $("as-go").disabled = false; $("as-input").focus(); }
}
$("as-go").onclick = asAsk;
$("as-input").addEventListener("input", asGrow);
$("as-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); asAsk(); } });
$("as-clear").onclick = async () => {
  if (!confirm(t("Clear this chat? The conversation in it will be erased, memory stays."))) return;
  try { asApply(await api("POST", "/api/assistant/clear", { chat: asChat })); $("as-meta").textContent = ""; } catch (e) { asErr(e.message); }
};

// ---------- "Cache" screen ----------
function showView(name) {
  for (const v of ["answer", "cache", "ticket", "assistant", "training"]) {
    $("view-" + v).classList.toggle("hidden", name !== v);
    $("nav-" + v).classList.toggle("active", name === v);
  }
  document.body.classList.toggle("off-chat", name !== "answer");      // the second window belongs only to the "Chat" section
  $("win-bar").classList.toggle("hidden", name !== "answer");
  $("topbar").classList.toggle("hidden", name === "answer");
  $("topbar").dataset.view = name;
  $("topbar-title").textContent = { ticket: t("Tickets"), assistant: t("Assistant"), training: t("Training"), cache: t("Cache") }[name] || "";
  hideError();
  if (name === "cache") loadCache();
  if (name === "assistant") asOpen();
  if (name === "training") trOpen();
  if (name === "answer") convFit();
}
$("nav-settings").onclick = () => openSettings();
$("nav-answer").onclick = () => showView("answer");
$("nav-ticket").onclick = () => showView("ticket");
$("nav-assistant").onclick = () => showView("assistant");
$("nav-training").onclick = () => showView("training");

// ---------- phone: bottom tabs and "Menu" with all sections (not visible on a computer, where there is a side panel) ----------
(function mobileMenu() {
  const nav = document.querySelector("body > header nav");
  const BAR = ["nav-answer", "nav-ticket", "nav-assistant"];             // these sections are in the bottom bar, the others in "Menu"
  const menuBtn = el("button", "tab m-only", t("Menu")); menuBtn.type = "button"; menuBtn.id = "nav-menu"; menuBtn.dataset.ic = "rows";
  const dot = el("span", "notif-badge hidden m-dot"); menuBtn.append(dot);
  nav.append(menuBtn);
  const sheet = el("div", "msheet hidden"), box = el("div", "msheet-box"), head = el("div", "msheet-head");
  head.append(el("b", "", t("Sections")), el("span", "m-cost m-cost-head"));
  const grid = el("div", "msheet-grid");
  box.append(head, grid); sheet.append(box); document.body.append(sheet);
  const items = [...nav.querySelectorAll("button.tab")].filter((b) => b !== menuBtn);
  const open = () => {
    grid.replaceChildren();
    for (const b of items) {
      const it = el("button", "msheet-item" + (b.classList.contains("active") ? " on" : "")); it.type = "button"; it.dataset.ic = b.dataset.ic || "";
      it.append(el("span", "", b.firstChild && b.firstChild.nodeType === 3 ? b.firstChild.textContent.trim() : b.textContent.trim()));
      const badge = b.querySelector(".notif-badge:not(.hidden)"); if (badge) it.append(el("span", "notif-badge", badge.textContent));
      it.onclick = () => { close(); setTimeout(() => b.click(), 0); };
      grid.append(it);
    }
    sheet.classList.remove("hidden");
  };
  const close = () => sheet.classList.add("hidden");
  menuBtn.onclick = (e) => { e.stopPropagation(); sheet.classList.contains("hidden") ? open() : close(); };
  sheet.addEventListener("click", (e) => { if (e.target === sheet) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  // "Menu" is highlighted when a section from the menu is open; a dot if there are unread notifications
  const sync = () => {
    const act = items.find((b) => b.classList.contains("active"));
    menuBtn.classList.toggle("active", !!act && !BAR.includes(act.id));
    dot.classList.toggle("hidden", $("notif-badge").classList.contains("hidden"));
  };
  new MutationObserver(sync).observe(nav, { subtree: true, attributes: true, attributeFilter: ["class"] });
  sync();
})();

// ---------- phone: shared bottom sheet (sections with rows), window list, long-press actions ----------
const isPhone = () => matchMedia("(max-width: 760px)").matches;
function mSheet({ title, quote, sections }) {
  const sheet = el("div", "msheet"), box = el("div", "msheet-box");
  if (title) { const h = el("div", "msheet-head"); h.append(el("b", "", title)); box.append(h); }
  if (quote) box.append(el("div", "msheet-quote", quote));
  let closed = false;
  const close = () => { if (closed) return; closed = true; sheet.classList.add("closing"); setTimeout(() => sheet.remove(), 190); };
  for (const sec of sections) {
    if (!sec.items || !sec.items.length) continue;
    const w = el("div", "msheet-sec"), list = el("div", "msheet-list" + (sec.grid ? " msheet-grid" : ""));
    if (sec.grid) list.style.setProperty("--cols", String(Math.min(sec.grid, sec.items.length)));
    if (sec.title) w.append(el("div", "msheet-sec-t", sec.title));
    for (const it of sec.items) {
      const r = el("button", "msheet-row" + (it.on ? " on" : "") + (it.danger ? " danger" : "")); r.type = "button"; r.dataset.ic = it.icon || "";
      r.append(el("span", "msheet-label", it.label));
      if (it.extra) {
        const x = el("span", "msheet-x"); x.dataset.ic = it.extra.icon || "trash"; x.setAttribute("role", "button"); x.setAttribute("aria-label", it.extra.label);
        x.onclick = (e) => { e.stopPropagation(); close(); it.extra.onClick(); }; r.append(x);
      }
      r.onclick = () => { close(); it.onClick(); };          // right away, in the same touch: this is how iOS allows opening the keyboard
      list.append(r);
    }
    w.append(list); box.append(w);
  }
  const cancel = el("button", "msheet-cancel", t("Cancel")); cancel.type = "button"; cancel.onclick = close; box.append(cancel);
  sheet.append(box); document.body.append(sheet);
  sheet.addEventListener("click", (e) => { if (e.target === sheet) close(); });
  if (navigator.vibrate) navigator.vibrate(8);
  return close;
}

// windows (chat, assistant): on a phone one button instead of a row of tabs; in the sheet: new window, list, deletion
function winPicker(tabsId, title, newLabel) {
  const tabs = $(tabsId); if (!tabs) return;
  const btn = el("button", "m-pick m-only"); btn.type = "button";
  const lbl = el("span", ""), cnt = el("span", "m-count"); btn.append(lbl, cnt);
  tabs.before(btn);
  const sync = () => {
    const items = tabs.querySelectorAll(".win-item"), act = tabs.querySelector(".tab.active");
    lbl.textContent = act ? (act.dataset.title || act.textContent).trim() : title;
    cnt.textContent = items.length > 1 ? String(items.length) : "";
  };
  new MutationObserver(sync).observe(tabs, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  sync();
  const apply = () => tabs.classList.toggle("m-hidden", isPhone());
  apply(); matchMedia("(max-width: 760px)").addEventListener("change", apply);
  btn.onclick = () => {
    const items = [...tabs.querySelectorAll(".win-item")].map((w) => ({ tab: w.querySelector(".tab"), x: w.querySelector(".win-x") })).filter((i) => i.tab);
    const add = tabs.querySelector(".win-add");
    mSheet({ title, sections: [
      { items: add ? [{ icon: "plus", label: newLabel, onClick: () => add.click() }] : [] },
      { title: t("Open"), items: items.map((i) => ({ icon: "chat", label: (i.tab.dataset.title || i.tab.textContent).trim(), on: i.tab.classList.contains("active"),
        onClick: () => i.tab.click(), extra: i.x ? { label: t("Delete"), onClick: () => i.x.click() } : null })) },
    ] });
  };
}
// phone: there is no "AI-Support" header, the spending is a small icon in the top row of every section with windows and in "Menu"
(function mobileCost() {
  const src = $("u-cost"); if (!src) return;
  document.querySelectorAll(".win-bar").forEach((bar) => { const c = el("span", "m-cost m-only"); c.title = t("Spending for all time"); bar.append(c); });
  const sync = () => document.querySelectorAll(".m-cost").forEach((c) => { c.textContent = src.textContent.trim(); });
  new MutationObserver(sync).observe(src, { childList: true, characterData: true, subtree: true });
  sync();
})();
winPicker("lg-chats", t("Chat windows"), t("New window"));
winPicker("as-chats", t("Assistant chats"), t("New chat"));

// long press on a message: an action sheet instead of a row of buttons under the reply
(function msgActions() {
  const LP = ".conv .answer, .conv .user-bubble, .tu-msg";
  let timer = 0, sx = 0, sy = 0, tgt = null;
  const stop = () => { clearTimeout(timer); timer = 0; if (tgt) tgt.classList.remove("m-pressed"); tgt = null; };
  document.addEventListener("touchstart", (e) => {
    if (!isPhone() || !e.target.closest) return;
    const m = e.target.closest(LP); if (!m || e.target.closest("button, a, textarea, input, select")) return;
    const p = e.touches[0]; sx = p.clientX; sy = p.clientY; tgt = m; m.classList.add("m-pressed");
    timer = setTimeout(() => { const node = tgt; stop(); if (node) openMsg(node); }, 430);
  }, { passive: true });
  document.addEventListener("touchmove", (e) => { if (!timer) return; const p = e.touches[0]; if (Math.abs(p.clientX - sx) > 10 || Math.abs(p.clientY - sy) > 10) stop(); }, { passive: true });
  document.addEventListener("touchend", stop); document.addEventListener("touchcancel", stop);
  document.addEventListener("contextmenu", (e) => { if (isPhone() && e.target.closest && e.target.closest(LP)) e.preventDefault(); });

  const SHORT = { copy: t("Copy"), star: t("Rate"), trash: t("Delete"), "thumbs-up": t("Good reply"), "thumbs-down": t("Bad reply") };     // the history buttons have long labels
  const label = (b) => { const t = (b.getAttribute("aria-label") || b.dataset.tip || b.textContent || "").split(":")[0].trim();
    return t.length > 26 && SHORT[b.dataset.ic] ? SHORT[b.dataset.ic] : t; };
  const asItem = (b, danger) => ({ icon: b.dataset.ic || "", label: label(b), danger: danger || b.dataset.ic === "trash", onClick: () => b.click() });
  function groups(container) {                             // the container's buttons, separated by its dividers
    const out = [[]];
    if (!container) return out;
    for (const n of container.querySelectorAll("button, .msg-sep")) {
      if (n.classList.contains("msg-sep")) { if (out[out.length - 1].length) out.push([]); continue; }
      if (n.classList.contains("hidden") || n.disabled) continue;
      out[out.length - 1].push(n);
    }
    return out.filter((g) => g.length);
  }
  function openMsg(node) {
    const copyText = (text) => ({ icon: "copy", label: t("Copy"), onClick: async () => { try { await navigator.clipboard.writeText(text); toast(t("Copied"), { kind: "ok" }); } catch (e) {} } });
    if (node.classList.contains("tu-msg")) {
      const own = [...node.querySelectorAll("button")].filter((b) => !b.classList.contains("hidden")).map((b) => asItem(b));
      mSheet({ quote: node.textContent.trim(), sections: [{ items: [copyText(node.textContent.trim()), ...own] }] });
      return;
    }
    const entry = node.closest(".lg-entry");
    if (entry) {
      const answer = (entry.querySelector(".answer") || {}).textContent || "", q = entry.dataset.q || "";
      const tools = groups(entry.querySelector(".msg-tools")).flat();
      mSheet({ quote: answer.trim() || q, sections: [
        { items: [{ icon: "undo", label: t("Reply"), onClick: () => setReplyTo(answer, q, entry.dataset.entryId) }], grid: 2 },
        { title: t("Answer"), items: tools.filter((b) => b.dataset.ic !== "trash").map((b) => asItem(b)) },
        { title: t("More"), items: tools.filter((b) => b.dataset.ic === "trash").map((b) => asItem(b, true)) },
      ] });
      return;
    }
    if (node.closest("#result")) {
      const l = win(curKey()).last || {}, answer = currentAnswer() || $("answer-view").textContent;
      const g = groups($("result").querySelector(".msg-actions"));
      const retry = $("retry"), top = [{ icon: "undo", label: t("Reply"), onClick: () => setReplyTo(answer, l.cacheQuestion || l.question || "", l.logEntry) }];
      const w = win(curKey());
      if (w.last && !w.pending) top.push({ icon: "refresh", label: t("Regenerate"), onClick: () => ask(true) });   // the same question again, the reply will be replaced
      const notRetry = (arr) => (arr || []).filter((b) => b !== retry);
      mSheet({ quote: answer.trim(), sections: [
        { items: top, grid: 2 },
        { title: t("Answer"), items: notRetry(g[0]).map((b) => asItem(b)) },
        { title: t("Rewrite with AI"), items: notRetry(g[1]).map((b) => asItem(b)), grid: 3 },
        { title: t("More"), items: g.slice(2).flat().map((b) => asItem(b)) },
      ] });
    }
  }
})();

// ---------- "Training" section ----------
let trTimer = 0, trLast = null;
let trSel = new Set(JSON.parse(localStorage.getItem("trProjects") || '["Nestly"]')), trN = +(localStorage.getItem("trN") || 2), trInfo = null;
const scoreHue = (n) => "hsl(" + ((n - 1) / 9) * 125 + " 58% 46%)";
function trChips() {
  const host = $("tr-projects"); if (!trInfo) return;
  host.replaceChildren();
  const groups = [[t("Pebble Labs apps"), trInfo.filter((p) => p.group === "apps")], ["Nestly", trInfo.filter((p) => p.group === "nestly")]];
  for (const [title, list] of groups) {
    if (!list.length) continue;
    const row = el("div", "trx-pgroup"); row.append(el("b", "", title));
    const all = el("button", "trx-chip all", list.every((p) => trSel.has(p.name)) ? t("Deselect all") : t("Select all")); all.type = "button";
    all.onclick = () => { const on = list.every((p) => trSel.has(p.name)); list.forEach((p) => on ? trSel.delete(p.name) : trSel.add(p.name)); trSave(); trChips(); };
    if (list.length > 1) row.append(all);
    for (const p of list) {
      const c = el("button", "trx-chip" + (trSel.has(p.name) ? " on" : "")); c.type = "button";
      c.append(p.name); c.append(el("small", "", p.real ? t("{n} real", { n: p.real }) : t("no real")));
      c.title = p.real ? t("The log has {n} real customer questions: the model takes them as a sample", { n: p.real }) : t("There are no real questions, the model takes questions of other projects in this group");
      c.onclick = () => { trSel.has(p.name) ? trSel.delete(p.name) : trSel.add(p.name); trSave(); trChips(); };
      row.append(c);
    }
    host.append(row);
  }
}
function trSave() { localStorage.setItem("trProjects", JSON.stringify([...trSel])); localStorage.setItem("trN", String(trN)); }
let trChat = localStorage.getItem("trChat") || "", trKind = "ask", trBusy = false;
function trSetChat(id) { trChat = id || ""; if (trChat) localStorage.setItem("trChat", trChat); else localStorage.removeItem("trChat"); }
async function trLoadList() {
  let d;
  try { d = await api("GET", "/api/training/chats"); } catch (e) { $("tr-chats").replaceChildren(el("div", "notice err", e.message)); return []; }
  const host = $("tr-chats"); host.replaceChildren();
  if (!d.chats.length) host.append(el("div", "trx-empty", t("No trainings yet.")));
  for (const c of d.chats) {
    const row = el("div", "trx-item" + (c.id === trChat ? " on" : ""));
    const open = el("button", "trx-item-main"); open.type = "button";
    open.append(el("span", "trx-item-title", c.title), el("span", "trx-item-sub", plural(c.count, "{n} reply", "{n} replies") + (c.average ? " · " + t("avg {n}", { n: c.average }) : "") + (c.running ? " · " + t("running…") : "")));
    open.onclick = () => { trSetChat(c.id); trShowChat(); };
    const del = el("button", "trx-item-del"); del.type = "button"; del.dataset.ic = "trash"; del.setAttribute("aria-label", t("Delete training")); del.title = t("Delete");
    del.onclick = async () => {
      if (!confirm(t("Delete training «{title}»? This cannot be undone.", { title: c.title }))) return;
      try { await api("DELETE", "/api/training/chats/" + c.id); toast(t("Training deleted"), { kind: "ok" }); if (c.id === trChat) trSetChat(""); trOpen(); }
      catch (e) { toast(e.message, { kind: "warn" }); }
    };
    row.append(open, del); host.append(row);
  }
  $("tr-clear").classList.toggle("hidden", !d.chats.length);
  return d.chats;
}
function trCaseBox(c) {
  const box = el("div", "trx-case"), head = el("div", "trx-chead");
  head.append(el("span", "trx-pill", c.project));
  head.append(el("span", "muted", c.source === "operator" ? t("you asked the question") : c.source === "retry" ? t("reply after your edit") : t("the model came up with the question")));
  if (c.score) { const sc = el("span", "trx-score", c.score + "/10"); sc.style.setProperty("--c", scoreHue(c.score)); head.append(sc); }
  box.append(head);
  const chat = el("div", "trx-chat");
  chat.append(el("div", "trx-who r", t("Customer")), el("div", "trx-msg me", c.question), el("div", "trx-who", t("AI")));
  chat.append(c.answer ? el("div", "trx-msg ai", c.answer) : el("div", "trx-msg ai wait", "—"));
  box.append(chat);
  if (c.score) {
    const j = el("div", "trx-judge"); j.style.setProperty("--c", scoreHue(c.score));
    j.append(el("div", "lbl", t("Judge's score")));
    if (c.why) j.append(el("div", "", c.why));
    if (c.issues && c.issues.length) { const is = el("div", "trx-issues"); c.issues.forEach((x) => is.append(el("span", "", x))); j.append(is); }
    if (c.fix) j.append(el("div", "trx-fix", t("What to fix: {text}", { text: c.fix })));
    box.append(j);
  }
  if (c.error) box.append(el("div", "notice err trx-inset", t("Error: {text}", { text: c.error })));
  return box;
}
function trNoteBox(n) {
  const b = el("div", "trx-note" + (n.correction ? " fix" : ""));
  b.append(el("span", "lbl", n.correction ? t("Your edit") : t("Note")), el("div", "", n.text));
  return b;
}
function trRender(st) {
  trLast = st;
  const list = $("tr-list"), all = (st.archived || []).concat(st.items || []), cases = all.filter((x) => x.kind === "case");
  const head = $("tr-head"); head.classList.remove("hidden"); head.replaceChildren();
  const hd = el("div", ""); hd.append(el("div", "trx-title", st.title), el("div", "trx-sub", t("Projects: {list}", { list: st.projects.join(", ") })));
  const acts = el("div", "trx-acts");
  const cmp = pbtn(t("Compress history"), "shrink", async (e) => {
    const b = e.currentTarget; b.disabled = true; b.textContent = t("Compressing…");
    try { const r = await api("POST", "/api/training/chats/" + st.id + "/compress", {}); toast(r.compressed ? t("Entries collapsed: {n}. Training will continue taking the summary into account.", { n: r.compressed }) : t("Nothing to compress yet"), { kind: "ok" }); }
    catch (x) { toast(x.message, { kind: "warn" }); }
    trShowChat();
  });
  cmp.disabled = st.running || (st.items || []).length <= 6;
  const res = pbtn(t("Results and rules"), "star", () => trModal(st)); res.disabled = !cases.length;
  acts.append(cmp, res); head.append(hd, acts);
  // summary
  const sum = $("tr-summary"), scored = cases.filter((c) => c.score);
  sum.classList.toggle("hidden", !scored.length);
  if (scored.length) {
    const ring = el("div", "trx-ring"); ring.style.setProperty("--p", st.average * 10); ring.style.setProperty("--c", scoreHue(st.average)); ring.append(el("span", "", String(st.average)));
    const bars = el("div", "trx-bars");
    for (const [name, v] of Object.entries(st.per_project || {})) {
      const row = el("div", "trx-bar"), i = el("i"), b = el("b"); b.style.width = v * 10 + "%"; b.style.setProperty("--c", scoreHue(v)); i.append(b); row.append(el("span", "", name), i, el("b", "", String(v))); bars.append(row);
    }
    const info = el("div", "trx-sumtext"); info.append(el("div", "trx-title", t("Average score")), el("div", "trx-sub", plural(scored.length, "{n} reply · weak (6 and below): {w}", "{n} replies · weak (6 and below): {w}", { n: scored.length, w: scored.filter((c) => c.score <= 6).length })));
    sum.replaceChildren(ring, info, bars);
  }
  const sc = $("tr-scroll"), stick = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 80;
  list.replaceChildren();
  if (st.summary) {
    const s2 = el("div", "trx-note sum"); s2.append(el("span", "lbl", t("Summary of the compressed history")), el("div", "", st.summary));
    if ((st.archived || []).length) {
      const old = el("div", "trx-list hidden"); st.archived.forEach((x) => old.append(x.kind === "case" ? trCaseBox(x) : trNoteBox(x)));
      const tg = el("button", "trx-link", t("Show collapsed ({n})", { n: st.archived.length })); tg.type = "button";
      tg.onclick = () => { const o = old.classList.toggle("hidden") === false; tg.textContent = o ? t("Collapse") : t("Show collapsed ({n})", { n: st.archived.length }); };
      s2.append(tg, old);
    }
    list.append(s2);
  }
  (st.items || []).forEach((x) => list.append(x.kind === "case" ? trCaseBox(x) : trNoteBox(x)));
  if (!all.length && !st.running) list.append(el("div", "trx-empty big", t("Click \"Question from the model\" for the model to ask a question, or write the customer's question yourself.")));
  if (st.running) { const w = el("div", "trx-wait"); w.append(el("span", "trx-status run", st.step || t("Training is running…"))); list.append(w); }
  if (st.error) list.append(el("div", "notice err", t("Error: {text}", { text: st.error })));
  const stat = $("tr-status"); stat.classList.toggle("run", !!st.running); stat.textContent = st.running ? (st.step || t("Training is running…")) : "";
  trBusy = !!st.running;
  ["tr-send", "tr-next"].forEach((id) => { $(id).disabled = trBusy; });
  const ps = $("tr-proj"), keep = ps.value; ps.replaceChildren(); st.projects.forEach((p) => ps.append(new Option(p, p))); if (st.projects.includes(keep)) ps.value = keep;
  ps.classList.toggle("hidden", st.projects.length < 2 || trKind !== "ask");
  if (st.running || stick) sc.scrollTop = sc.scrollHeight;
}
let trWasRunning = false;
async function trShowChat() {
  clearTimeout(trTimer);
  const on = !!trChat;
  $("tr-setup").classList.toggle("hidden", on); $("tr-composer").classList.toggle("hidden", !on);
  if (!on) { $("tr-head").classList.add("hidden"); $("tr-summary").classList.add("hidden"); $("tr-list").replaceChildren(); trLoadList(); return; }
  let st;
  try { st = await api("GET", "/api/training/chats/" + trChat); }
  catch (e) { trSetChat(""); toast(e.message, { kind: "warn" }); return trShowChat(); }
  trRender(st);
  if (trWasRunning && !st.running) { trLoadList(); const fresh = (st.items || []).filter((x) => x.kind === "case" && x.rule && x.rule.text && !x.seen); if (fresh.length) trModal(st); }
  trWasRunning = !!st.running;
  document.querySelectorAll("#tr-chats .trx-item").forEach((r) => r.classList.remove("on"));
  trLoadList();
  if (st.running && !$("view-training").classList.contains("hidden")) trTimer = setTimeout(trShowChat, 1800);
}
async function trOpen() {
  if (!trInfo) { try { trInfo = (await api("GET", "/api/training/projects")).projects; trSel = new Set([...trSel].filter((n) => trInfo.some((p) => p.name === n))); if (!trSel.size) trSel.add("Nestly"); } catch (e) { toast(e.message, { kind: "warn" }); return; } }
  trChips();
  document.querySelectorAll("#tr-n button").forEach((b) => b.classList.toggle("on", +b.dataset.v === trN));
  const chats = await trLoadList();
  if (trChat && !chats.some((c) => c.id === trChat)) trSetChat("");
  trShowChat();
}
async function trAction(action, body) {
  if (trBusy) return;
  trBusy = true; ["tr-send", "tr-next"].forEach((id) => { $(id).disabled = true; });
  try { await api("POST", "/api/training/chats/" + trChat + "/" + action, body || {}); trWasRunning = true; }
  catch (e) { toast(e.message, { kind: "warn" }); }
  trShowChat();
}
document.querySelectorAll("#tr-n button").forEach((b) => { b.onclick = () => { trN = +b.dataset.v; trSave(); document.querySelectorAll("#tr-n button").forEach((x) => x.classList.toggle("on", x === b)); }; });
document.querySelectorAll("#tr-kind button").forEach((b) => { b.onclick = () => {
  trKind = b.dataset.v; document.querySelectorAll("#tr-kind button").forEach((x) => x.classList.toggle("on", x === b));
  $("tr-input").placeholder = trKind === "ask" ? t("Write the question the way a customer would write it") : t("What should the app have answered differently? The edit will be saved, and the app will answer the last question again");
  $("tr-proj").classList.toggle("hidden", trKind !== "ask" || $("tr-proj").options.length < 2);
}; });
$("tr-audit").onclick = () => auditModal();
$("tr-new").onclick = () => { trSetChat(""); trShowChat(); $("tr-scroll").scrollTop = 0; };
$("tr-clear").onclick = async () => {
  if (!confirm(t("Delete all trainings? This cannot be undone. The added rules will stay."))) return;
  try { await api("DELETE", "/api/training/chats"); trSetChat(""); toast(t("All trainings deleted"), { kind: "ok" }); trOpen(); }
  catch (e) { toast(e.message, { kind: "warn" }); }
};
$("tr-go").onclick = async () => {
  if (!trSel.size) { toast(t("Select at least one project."), { kind: "warn" }); return; }
  $("tr-go").disabled = true;
  try {
    const r = await api("POST", "/api/training/chats", { projects: [...trSel] });
    trSetChat(r.id);
    await api("POST", "/api/training/chats/" + r.id + "/next", { n: trN, focus: $("tr-focus").value.trim() });
    trWasRunning = true;
  } catch (e) { toast(e.message, { kind: "warn" }); }
  $("tr-go").disabled = false;
  trShowChat();
};
$("tr-send").onclick = () => {
  const text = $("tr-input").value.trim();
  if (!text) { $("tr-input").focus(); return; }
  if (trKind === "correct" && !((trLast && trLast.items) || []).some((x) => x.kind === "case")) { toast(t("The edit applies to the app's last reply, and there are no replies yet."), { kind: "warn" }); return; }
  $("tr-input").value = "";
  trAction(trKind, { text, project: $("tr-proj").value });
};
$("tr-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $("tr-send").click(); } });
$("tr-next").onclick = () => trAction("next", { n: 1 });
const AUDIT_KIND = { conflict: t("Conflict"), duplicate: t("Duplicate"), scope: t("Wrong group"), kb: t("Contradicts the knowledge base") };
async function auditModal() {
  const back = el("div", "trm-back"), m = el("div", "trm"), head = el("div", "trm-head"), body = el("div", "trm-body"), foot = el("div", "trm-foot");
  const close = () => back.remove();
  head.append(el("b", "", t("Rules check")), el("span", "muted", t("Checking the rules, rule files and the knowledge base. This takes up to a minute.")));
  body.append(el("div", "muted", t("Checking…")));
  const cb = el("button", "primary", t("Close")); cb.type = "button"; cb.onclick = close;
  const r2 = el("div", "row"); r2.append(cb); foot.append(r2);
  m.append(head, body, foot); back.append(m);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.body.append(back);
  let d;
  try { d = await api("POST", "/api/rules/audit", {}); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  head.replaceChildren(el("b", "", d.issues.length ? t("Problems found: {n} (rules in total: {total})", { n: d.issues.length, total: d.total }) : t("No problems found")),
    el("span", "muted", t("The marked items will be deleted or moved by the \"Apply\" button. Nothing changes until you press it.")));
  body.replaceChildren();
  if (!d.issues.length) { body.append(el("div", "muted", t("The rules do not contradict each other, the rule files or the knowledge base."))); return; }
  const boxes = [];
  d.issues.forEach((is, i) => {
    const it = el("div", "trm-item"); it.style.setProperty("--d", Math.min(i, 6) * 0.15 + "s");
    const card2 = el("div", "trm-rule"); card2.style.animationDelay = "0s";
    card2.append(el("span", "tag", AUDIT_KIND[is.kind] || is.kind), el("div", "", is.problem));
    for (const r of is.rules) {
      const row = el("label", "row"); row.style.cssText = "display:flex;gap:8px;align-items:flex-start;font-size:13px;color:var(--muted)";
      const act = is.remove.includes(r.id) ? "remove" : is.scope ? "scope" : "";
      if (act) { const c = el("input"); c.type = "checkbox"; c.checked = true; c.dataset.act = act; c.dataset.id = r.id; c.dataset.scope = is.scope || ""; boxes.push(c); row.append(c); }
      row.append(el("span", "", "[" + r.group + ":" + r.mode + "] " + r.text + (act === "remove" ? "  " + t("(will be deleted)") : act === "scope" ? "  " + t("(will be moved to {scope})", { scope: is.scope }) : "  " + t("(will stay)"))));
      card2.append(row);
    }
    it.append(card2); body.append(it);
  });
  const count = el("span", "muted"), upd = () => { count.textContent = t("Selected: {n}", { n: boxes.filter((c) => c.checked).length }); };
  boxes.forEach((c) => c.addEventListener("change", upd)); upd();
  const all = el("button", "", t("Mark all")), none = el("button", "", t("Deselect all")), go = el("button", "primary", t("Apply marked"));
  all.type = none.type = go.type = "button";
  all.onclick = () => { boxes.forEach((c) => c.checked = true); upd(); };
  none.onclick = () => { boxes.forEach((c) => c.checked = false); upd(); };
  go.onclick = async () => {
    const sel = boxes.filter((c) => c.checked), remove = [...new Set(sel.filter((c) => c.dataset.act === "remove").map((c) => c.dataset.id))], scope = {};
    sel.filter((c) => c.dataset.act === "scope").forEach((c) => { if (!remove.includes(c.dataset.id)) scope[c.dataset.id] = c.dataset.scope; });
    if (!remove.length && !Object.keys(scope).length) return;
    go.disabled = true;
    try { const r = await api("POST", "/api/rules/audit/apply", { remove, scope }); toast(t("Rules removed: {removed}, moved: {moved}", { removed: r.removed, moved: r.moved }), { kind: "ok" }); close(); if (typeof loadFeedbackPane === "function" && $("fb-body")) loadFeedbackPane(); }
    catch (e) { go.disabled = false; toast(e.message, { kind: "warn" }); }
  };
  r2.replaceChildren(all, none, count, go, cb);
}
let trCases = [];
function trRuleCard(rule, delayed) {
  const box = el("div", "trm-rule" + (rule && rule.text ? "" : " none"));
  if (!rule || !rule.text) { box.textContent = t("No rule needed: {reason}", { reason: (rule && rule.none) || t("the remark is too specific") }); return box; }
  box.append(el("span", "tag", t("Rule for the model ({group}, {mode})", { group: rule.group === "all" ? t("all projects") : rule.group, mode: rule.mode === "all" ? t("chat and emails") : rule.mode })), el("div", "", rule.text));
  const acts = el("div", "acts");
  const add = el("button", "primary", t("Add")), skip = el("button", "", t("Skip"));
  add.type = skip.type = "button";
  add.onclick = async () => {
    add.disabled = true;
    try { const r = await api("POST", "/api/training/accept", rule); box.classList.add("done"); acts.replaceChildren(el("span", "tag", r.duplicate ? t("✓ This rule already exists") : t("✓ Added: it already applies to new replies"))); box.dataset.state = "done"; }
    catch (e) { add.disabled = false; toast(e.message, { kind: "warn" }); }
  };
  skip.onclick = () => { box.remove(); };
  acts.append(add, skip); box.append(acts); box.dataset.state = "open";
  box._add = () => add.disabled || add.click();
  return box;
}
function trModal(st) {
  const cases = ((st.archived || []).concat(st.items || [])).filter((x) => x.kind === "case"); trCases = cases;
  const back = el("div", "trm-back"), m = el("div", "trm"), head = el("div", "trm-head"), body = el("div", "trm-body"), foot = el("div", "trm-foot");
  const close = () => back.remove();
  head.append(el("b", "", t("Training results: average score {n} out of 10", { n: st.average || 0 })),
              el("span", "muted", t("The judge extracted rules from the weak replies. Nothing changes until you press \"Add\". An added rule applies to all new replies right away.")));
  let d = 0, any = false;
  cases.forEach((c) => {
    if (!c.rule) return;
    any = true;
    const it = el("div", "trm-item"); it.style.setProperty("--d", d + "s"); d += 1.1;
    it.append(el("div", "trm-q", c.question), trRuleCard(c.rule));
    body.append(it);
  });
  if (!any) body.append(el("div", "muted", t("There are no weak replies, no rules are needed. You can add your own remark below.")));
  const mine = el("div", "trm-mine"); mine.style.display = "contents";
  body.append(mine);
  const sel = el("select"); cases.forEach((c, i) => sel.append(new Option(t("For question {n}: {q}", { n: i + 1, q: c.question.slice(0, 50) }), c.id)));
  const ta = el("textarea"); ta.placeholder = t("Your own remark: what the app should do differently. The judge will rephrase it as a rule.");
  const mk = el("button", "", t("Draft a rule")); mk.type = "button";
  mk.onclick = async () => {
    if (!ta.value.trim()) return;
    mk.disabled = true; mk.textContent = t("The judge is thinking…");
    try {
      const rule = await api("POST", "/api/training/propose", { chat: st.id, case: sel.value, comment: ta.value.trim() });
      const it = el("div", "trm-item"); it.append(el("div", "trm-q", ta.value.trim()), trRuleCard(rule)); mine.append(it);
      it.scrollIntoView({ block: "nearest" }); ta.value = "";
    } catch (e) { toast(e.message, { kind: "warn" }); }
    mk.disabled = false; mk.textContent = t("Draft a rule");
  };
  const all = el("button", "", t("Add all suggested")); all.type = "button";
  all.onclick = () => body.querySelectorAll(".trm-rule[data-state=open]").forEach((b) => b._add && b._add());
  const cb = el("button", "primary", t("Close")); cb.type = "button"; cb.onclick = close;
  const r1 = el("div", "row"); if (cases.length) r1.append(sel);
  const r2 = el("div", "row"); r2.append(mk); if (any) r2.append(all); r2.append(cb);
  foot.append(r1, ta, r2);
  m.append(head, body, foot); back.append(m);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.body.append(back);
}
$("nav-cache").onclick = () => showView("cache");

async function loadCache() {
  const params = new URLSearchParams({ group: $("c-group").value, mode: $("c-mode").value, q: $("c-search").value.trim() });
  let data;
  try { data = await api("GET", "/api/cache?" + params); }
  catch (e) { $("c-count").textContent = e.message; return; }
  $("c-count").textContent = t("Entries: {n}", { n: data.entries.length });
  const lost = data.entries.filter((e) => !e.project).length;
  if (lost) $("c-count").textContent += " · " + t("without a project: {n} (please set the project)", { n: lost });
  $("c-list").replaceChildren(...data.entries.map((e) => renderEntry(e, data.projects[e.group])));
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderEntry(entry, names) {
  const card = el("div", "card");
  const modeName = entry.mode === "chat" ? t("chat") : "email";
  const head = el("div", "muted", entry.group + " · " + modeName + " · " + entry.date);
  if ((names || []).length > 1) {                        // several projects in the group: every answer needs its own
    const sel = el("select", ""); sel.style.marginLeft = "8px"; sel.setAttribute("aria-label", t("Project of the answer"));
    if (!entry.project) sel.append(new Option(t("project not set: choose one"), ""));
    names.forEach((n) => sel.append(new Option(n, n)));
    sel.value = entry.project || "";
    sel.onchange = async () => { try { await api("PUT", "/api/cache/" + entry.id, { project: sel.value }); loadCache(); } catch (e) { note.textContent = e.message; } };
    head.append(sel);
  }
  card.append(head);

  const q = el("div", "quote mt", entry.question);
  const a = el("div", "answer mt", entry.answer);
  const qEdit = el("textarea", "mt hidden"); qEdit.rows = 3; qEdit.value = entry.question;
  const aEdit = el("textarea", "mt hidden"); aEdit.rows = 7; aEdit.value = entry.answer;

  const buttons = el("div", "row mt");
  const editBtn = el("button", "", t("Edit"));
  const cancelBtn = el("button", "hidden", t("Cancel"));
  const delBtn = el("button", "danger", t("Delete"));
  const note = el("span", "muted");
  buttons.append(editBtn, cancelBtn, delBtn, note);

  let editing = false;
  function toggle(on) {
    editing = on;
    for (const n of [q, a]) n.classList.toggle("hidden", on);
    for (const n of [qEdit, aEdit]) n.classList.toggle("hidden", !on);
    cancelBtn.classList.toggle("hidden", !on);
    editBtn.textContent = on ? t("Save") : t("Edit");
  }
  editBtn.onclick = async () => {
    if (!editing) { toggle(true); return; }
    if (!qEdit.value.trim() || !aEdit.value.trim()) { note.textContent = t("The question and the reply cannot be empty"); return; }
    try {
      await api("PUT", "/api/cache/" + entry.id, { question: qEdit.value, answer: aEdit.value });
      loadCache();
    } catch (e) { note.textContent = e.message; }
  };
  cancelBtn.onclick = () => { qEdit.value = entry.question; aEdit.value = entry.answer; toggle(false); };
  delBtn.onclick = async () => {
    if (!confirm(t("Delete this entry from the cache?"))) return;
    try { await api("DELETE", "/api/cache/" + entry.id); loadCache(); }
    catch (e) { note.textContent = e.message; }
  };

  card.append(q, qEdit, a, aEdit, buttons);
  return card;
}

$("c-group").onchange = loadCache;
$("c-mode").onchange = loadCache;
let searchTimer;
$("c-search").oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadCache, 250); };

$("c-clear").onclick = async () => {
  const group = $("c-group").value;
  if (!group) { alert(t("First select a group in the list on the left.")); return; }
  if (!confirm(t("Delete ALL saved replies of group «{group}» (chat and email)? This cannot be undone.", { group }))) return;
  try {
    const r = await api("POST", "/api/cache/clear", { group });
    await loadCache();
    $("c-count").textContent += " · " + t("deleted: {n}", { n: r.deleted });
  } catch (e) { $("c-count").textContent = e.message; }
};

// ---------- "Settings" window ----------
// Sections: [group, [[id, icon, name, description], ...]]
// Panes (each has its own title) and menu sections: one section holds several panes in a row.
const PANE_DEFS = [
  ["connect", "key", t("Connection"), t("Access keys for OpenRouter and Telegram")],
  ["model", "sparkles", t("Models and speed"), t("Which neural network answers, how fast and how much it costs")],
  ["reply", "chat", t("Customer replies"), t("Reply length in chat and in emails")],
  ["study", "bulb", t("Assistant"), t("Model and reply length of the \"Assistant\" section")],
  ["cache", "database", t("Cache and limit"), t("Saved replies and the spending limit")],
  ["feedback", "star", t("Rules and ratings"), t("Reply ratings and the rules that grew out of them")],
  ["stale", "clock", t("Saved reply check"), t("Whether they still match the knowledge base after your changes")],
  ["quality", "check", t("Quality check"), t("Reply regression and a check against FACT rules")],
  ["report", "list", t("Report"), t("Request topics and unanswered questions")],
  ["stats", "chart", t("Statistics"), t("Tokens, spending and charts")],
  ["update", "download", t("Update"), t("A new version is installed with one button")],
  ["backup", "archive", t("Backups"), t("Copies of data and texts, cache export")],
  ["look", "palette", t("Appearance"), t("Colors, style and look of the interface")],
  ["texts", "file", t("Texts"), t("Role, rules, templates and examples")],
  ["code", "code", t("Project files"), t("Viewing and editing site files")],
  ["account", "shield", t("Account and access"), t("Login, password, 2FA, sessions and users")],
];
const SECTION_GROUPS = [
  [t("Work"), [
    ["account", "shield", t("Account and access"), "", ["account"]],
    ["connect", "key", t("Connection"), "", ["connect"]],
    ["models", "sparkles", t("Models and replies"), "", ["model", "reply", "study", "cache"]],
  ]],
  [t("Control"), [
    ["rules", "star", t("Rules and replies"), "", ["feedback", "stale", "quality"]],
    ["reports", "chart", t("Reports and statistics"), "", ["report", "stats"]],
    ["system", "download", t("Update and copies"), "", ["update", "backup"]],
    ["code", "code", t("Project files"), "", ["code"]],
  ]],
  [t("Look and data"), [
    ["look", "palette", t("Appearance"), "", ["look"]],
    ["texts", "file", t("Texts"), "", ["texts"]],
  ]],
];
const ROLE = (document.querySelector('meta[name="role"]') || {}).content || "user";
if (ROLE !== "admin") {                         // an ordinary user gets only their own account and appearance (the server will not give them anything else anyway)
  for (const g of SECTION_GROUPS) g[1] = g[1].filter((x) => ["account", "look"].includes(x[0]));
  for (let i = SECTION_GROUPS.length - 1; i >= 0; i--) if (!SECTION_GROUPS[i][1].length) SECTION_GROUPS.splice(i, 1);
}
const SECTIONS = PANE_DEFS;
const SEC_PANES = Object.fromEntries(SECTION_GROUPS.flatMap(([, items]) => items).map((x) => [x[0], x[4]]));
const PANE_SEC = {}; for (const [sec, panes] of Object.entries(SEC_PANES)) for (const p of panes) PANE_SEC[p] = sec;
const FORM_PANES = new Set(["connect", "model", "reply", "study", "cache", "feedback", "backup"]);   // panes with the shared "Save" button
let curSection = ROLE === "admin" ? "connect" : "account", curFile = "", fileSaved = "", filesLoaded = false;
const isOpen = () => !$("modal").classList.contains("hidden");

// Field values: sv.cur (now), sv.orig (as saved on the server). Widgets are subscribed to their own field.
const sv = { cur: {}, orig: {}, subs: {}, flags: {}, kinds: {} };
function svSet(name, value, byUser) {
  sv.cur[name] = value;
  (sv.subs[name] || []).forEach((render) => render(value));
  if (byUser) svDirty();
}
const svChanged = () => Object.keys(sv.cur).filter((k) => String(sv.cur[k]) !== String(sv.orig[k] ?? ""));
function svDirty() {
  const n = svChanged().length;
  $("m-save").disabled = !n;
  $("m-reset").disabled = !n;
  $("m-note").textContent = n ? t("There are unsaved changes") : t("All changes are saved");
  $("m-foot").classList.toggle("dirty", !!n);
}
function svBind(name, kind, render) { (sv.subs[name] = sv.subs[name] || []).push(render); sv.kinds[name] = kind; }

// ---- prices and models ----
const MODELS = { list: [], recs: {}, loaded: false, source: "", updated: 0, newSince: 0, loading: null, at: 0 };
const MODELS_FRESH = 5 * 60000, LIVE_EVERY = 60000;      // the list is re-read after 5 minutes, availability in an open window once a minute
function loadModels(force) {
  if (MODELS.loading && !force && Date.now() - MODELS.at < MODELS_FRESH) return MODELS.loading;
  MODELS.at = Date.now();
  MODELS.loading = api("GET", "/api/models" + (force ? "?force=1" : "")).then((d) => {
    Object.assign(MODELS, { list: d.models, recs: d.recs, loaded: true, source: d.source, updated: d.updated, newSince: d.new_since || 0 });
    document.dispatchEvent(new Event("models-loaded"));
    return d;
  }).catch((e) => { MODELS.loading = null; throw e; });
  return MODELS.loading;
}
const modelById = (id) => MODELS.list.find((m) => m.id === id);
const isNew = (m) => !!MODELS.newSince && (m.created || 0) > MODELS.newSince;

// ---- live availability ----
// Rounded down only: 99.86% must not turn into "100%"
const fmtUp = (v) => (v == null ? t("no data") : (v >= 100 ? "100" : (Math.floor(v * 100) / 100).toLocaleString(uiLocale())) + "%");
const HEALTH = { data: {}, asked: {}, queue: new Set(), timer: 0 };
function wantHealth(id) {                                // requests are collected into a batch; one model at most once a minute
  if (!id || Date.now() - (HEALTH.asked[id] || 0) < LIVE_EVERY - 5000) return;
  HEALTH.asked[id] = Date.now(); HEALTH.queue.add(id);
  if (!HEALTH.timer) HEALTH.timer = setTimeout(flushHealth, 80);
}
function flushHealth() {
  HEALTH.timer = 0;
  const ids = [...HEALTH.queue]; HEALTH.queue.clear();
  for (let i = 0; i < ids.length; i += 20) {
    const part = ids.slice(i, i + 20);
    api("GET", "/api/models/health?ids=" + encodeURIComponent(part.join(","))).then((d) => {
      for (const id of part) HEALTH.data[id] = d.health[id] || HEALTH.data[id] || { uptime: null, total: 0, trouble: 0 };
      document.querySelectorAll("[data-health]").forEach(paintHealth);
    }).catch(() => {});
  }
}
function paintHealth(node) {
  const h = HEALTH.data[node.dataset.health];
  node.classList.toggle("bad", !!h && h.total > 0 && (h.trouble === h.total || (h.uptime != null && h.uptime < 95)));
  node.classList.toggle("none", !h || h.uptime == null);
  if (!h) { node.textContent = t("availability…"); return; }
  node.textContent = t("availability {n}", { n: fmtUp(h.uptime) }) + (h.trouble ? " · " + t("{n} of {total} failing", { n: h.trouble, total: h.total }) : "");
  node.title = t("Over the last 30 minutes, at the best provider.") + (h.total ? " " + t("Providers: {n}.", { n: h.total }) : "") + (h.updated ? " " + t("OpenRouter data as of {time}.", { time: clockTime(h.updated) }) : "");
}
const clockTime = (sec) => new Date(sec * 1000).toLocaleTimeString(uiLocale());
function healthTag(id, cls) { const n = el("span", cls); n.dataset.health = id; paintHealth(n); return n; }
const money = (v) => (v == null ? "—" : v === 0 ? t("free") : "$" + +Number(v).toPrecision(3));
// A typical request: 7000 input tokens (about half of them a constant part which the cache makes cheaper) and 350 output tokens
function costPerAnswer(m) {
  if (!m || m.in == null || m.out == null) return null;
  const cached = m.cache_read != null ? 3500 * m.cache_read + 3500 * m.in : 7000 * m.in;
  return (cached + 350 * m.out) / 1e6;
}
const fmtCost = (c) => (c == null ? "" : "≈ $" + (c < 0.001 ? c.toFixed(5) : c < 0.1 ? c.toFixed(4) : c.toFixed(3)) + " " + t("per reply"));
const fmtCtx = (n) => (n ? (n >= 1e6 ? +(n / 1e6).toFixed(1) + "M" : Math.round(n / 1000) + "K") + " " + t("context") : "");
function vendorTile(vendor) {
  const t = el("span", "vtile", (vendor || "?").trim()[0] || "?");
  let h = 0; for (const ch of vendor || "") h = (h * 31 + ch.charCodeAt(0)) % 360;
  t.style.setProperty("--h", h);
  return t;
}
function badge(text, cls) { return el("span", "pm-badge" + (cls ? " " + cls : ""), text); }

// ---- cards and fields ----
function card(icon, title, hint, control, side) {
  const c = el("div", "sc" + (side ? " side" : ""));
  const tile = el("span", "ic-tile"); tile.dataset.ic = icon;
  const body = el("div", "sc-body");
  body.append(el("div", "sc-title", title));
  if (hint) body.append(el("div", "sc-hint", hint));
  if (control && !side) { const w = el("div", "sc-ctl"); w.append(control); body.append(w); }
  c.append(tile, body);
  if (control && side) { const w = el("div", "sc-side"); w.append(control); c.append(w); }
  return c;
}
function linkTo(url, text) {
  const a = el("a", "sc-link", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; a.dataset.ic = "link";
  return a;
}
function fSecret(name, placeholder) {
  const wrap = el("div", "secret");
  const inp = el("input"); inp.type = "password"; inp.autocomplete = "off"; inp.spellcheck = false; inp.placeholder = placeholder;
  const chip = el("span", "chip");
  inp.oninput = () => svSet(name, inp.value, true);
  svBind(name, "secret", (v) => { inp.value = v; });
  sv.subs[name].chip = chip;
  wrap.append(inp, chip);
  return wrap;
}
function fText(name, placeholder) {
  const inp = el("input"); inp.type = "text"; inp.autocomplete = "off"; inp.spellcheck = false; inp.placeholder = placeholder || "";
  inp.oninput = () => svSet(name, inp.value, true);
  svBind(name, "text", (v) => { inp.value = v; });
  return inp;
}
function fSlider(name, o) {
  const wrap = el("div", "slider");
  const row = el("div", "slider-row"), val = el("b", "slider-val");
  const rng = el("input"); rng.type = "range"; rng.min = o.min; rng.max = o.max; rng.step = o.step;
  rng.oninput = () => svSet(name, Number(rng.value), true);
  row.append(rng, val);
  const ends = el("div", "slider-ends"); ends.append(el("span", "", o.left), el("span", "", o.right));
  wrap.append(row, ends);
  svBind(name, "number", (v) => {
    rng.value = v; val.textContent = o.fmt(Number(v));
    const pct = ((v - o.min) / (o.max - o.min)) * 100; rng.style.setProperty("--pct", pct + "%");
  });
  return wrap;
}
function fSeg(name, options) {
  const wrap = el("div", "seg-wrap"), seg = el("div", "seg2 even"), desc = el("div", "seg-desc");
  // an even grid of identical cells: 6 options are 3 + 3, not 5 + 1 (otherwise there is no symmetry)
  seg.style.setProperty("--cols", options.length <= 3 ? options.length : options.length === 4 ? 4 : options.length === 5 ? 5 : options.length === 6 ? 3 : 4);
  const btns = options.map(([value, label, hint]) => {
    const b = el("button", "", label); b.type = "button"; b.dataset.v = value;
    b.onclick = () => svSet(name, value, true);
    seg.append(b);
    return [value, b, hint];
  });
  wrap.append(seg, desc);
  svBind(name, "text", (v) => {
    for (const [value, b, hint] of btns) { b.setAttribute("aria-pressed", String(value === v)); if (value === v) desc.textContent = hint || ""; }
  });
  return wrap;
}
function fToggle(name) {
  const lab = el("label", "switch"), inp = el("input"); inp.type = "checkbox";
  inp.onchange = () => svSet(name, inp.checked, true);
  lab.append(inp, el("span", "switch-knob"));
  svBind(name, "bool", (v) => { inp.checked = !!v; });
  return lab;
}
function fNumber(name, o) {
  const wrap = el("div", "numfield");
  const row = el("div", "num-row"), inp = el("input"); inp.type = "number"; inp.min = o.min; inp.max = o.max; inp.step = o.step || 1;
  inp.oninput = () => svSet(name, inp.value === "" ? "" : Number(inp.value), true);
  row.append(inp, el("span", "muted", o.unit || ""));
  const chips = el("div", "num-chips");
  const cbs = (o.presets || []).map(([v, label]) => {
    const b = el("button", "", label); b.type = "button"; b.onclick = () => svSet(name, v, true); chips.append(b); return [v, b];
  });
  wrap.append(row, chips);
  svBind(name, "number", (v) => { inp.value = v; for (const [pv, b] of cbs) b.setAttribute("aria-pressed", String(Number(v) === pv)); });
  return wrap;
}
// Custom length range: two numbers "from" and "to". Visible only when "Custom range" is selected in the switch.
function fRange(lenField, minName, maxName, o) {
  const wrap = el("div", "rangebox hidden"), row = el("div", "range-row"), hint = el("div", "seg-desc");
  const make = (label) => {
    const box = el("label", "range-in"), inp = el("input");
    inp.type = "number"; inp.min = o.min; inp.max = o.max; inp.step = o.step;
    box.append(el("span", "muted", label), inp, el("span", "muted", o.unit));
    return [box, inp];
  };
  const [lowBox, low] = make(t("from")), [highBox, high] = make(t("to"));
  const note = () => { hint.textContent = o.note(Number(sv.cur[minName]), Number(sv.cur[maxName])); };
  low.oninput = () => { const v = Number(low.value); svSet(minName, v, true); if (Number(sv.cur[maxName]) < v) svSet(maxName, v, true); };
  high.oninput = () => { const v = Number(high.value); svSet(maxName, v, true); if (Number(sv.cur[minName]) > v) svSet(minName, v, true); };
  svBind(minName, "number", (v) => { if (document.activeElement !== low) low.value = v; note(); });
  svBind(maxName, "number", (v) => { if (document.activeElement !== high) high.value = v; note(); });
  svBind(lenField, "text", (v) => wrap.classList.toggle("hidden", v !== "custom"));
  row.append(lowBox, highBox); wrap.append(row, hint);
  return wrap;
}
// model choice: a short summary (name, price) and a button that opens the choice window
function fModel(name, purpose, o) {
  const wrap = el("div", "modelpick"), info = el("div", "mp-info"), btn = el("button", "primary", t("Choose")); btn.type = "button";
  btn.onclick = () => openPicker(name, purpose, o);
  wrap.append(info, btn);
  const render = () => {
    const id = sv.cur[name] || "", m = modelById(id);
    info.replaceChildren();
    if (!id) { info.append(el("div", "mp-name", o.empty || "—"), el("div", "mp-id muted", o.emptyHint || "")); return; }
    const top = el("div", "mp-name"); top.append(m ? m.name : id);
    info.append(top, el("div", "mp-id muted", id));
    if (m) {
      const chips = el("div", "mp-chips");
      chips.append(badge(money(m.in) + " / " + money(m.out), "price"));
      if (m.vision) chips.append(badge(t("images"), "ok"));
      const est = fmtCost(costPerAnswer(m)); if (est) chips.append(badge(est, "est"));
      chips.append(healthTag(id, "pm-badge")); wantHealth(id);
      info.append(chips);
    }
  };
  svBind(name, "text", render);
  document.addEventListener("models-loaded", render);
  return wrap;
}
// choice of the main model's provider
function fProvider() {
  const wrap = el("div", "modelpick"), info = el("div", "mp-info"), btn = el("button", "primary", t("Choose")); btn.type = "button";
  btn.onclick = () => openProviders();
  wrap.append(info, btn);
  svBind("PROVIDER", "text", (v) => {
    const pc = PROVIDER_CHOICES.find((c) => c[0] === v);
    info.replaceChildren(el("div", "mp-name", pc ? pc[1] : t("Provider: {name}", { name: v })), el("div", "mp-id muted", pc ? pc[2] : t("Requests go to this provider; if it fails, OpenRouter will substitute another one.")));
  });
  return wrap;
}
const PROVIDER_CHOICES = [
  ["", t("Automatic"), t("OpenRouter chooses by itself and keeps requests on one provider so that the cache works. Recommended.")],
  ["sort:throughput", t("Fastest"), t("The provider with the highest generation speed: the reply is written faster.")],
  ["sort:latency", t("Fastest response"), t("The provider that starts answering soonest.")],
  ["sort:price", t("Cheapest"), t("The provider with the lowest price per token.")],
];

const lengthControl = (...parts) => { const box = el("div"); box.append(...parts); return box; };

function paneHead(sec) {
  const [id, icon, title, desc] = sec;
  const h = el("div", "pane-head"), tile = el("span", "ic-tile big"); tile.dataset.ic = icon;
  const t = el("div"); t.append(el("h2", "pane-title", title), el("div", "pane-sub", desc));
  h.append(tile, t);
  return h;
}

function buildSettingsForm() {
  if (buildSettingsForm.done) return;
  buildSettingsForm.done = true;
  // menu on the left
  for (const [group, items] of SECTION_GROUPS) {
    $("m-nav").append(el("div", "m-group", group));
    for (const [id, icon, label] of items) {
      const b = el("button", "m-item", label);
      b.type = "button"; b.dataset.sec = id; b.dataset.ic = icon;
      b.onclick = () => selectSection(id);
      $("m-nav").append(b);
    }
  }
  // pane titles: for ready-made panes the old <h2> is replaced
  for (const sec of SECTIONS) {
    const pane = $("pane-" + sec[0]), old = pane.querySelector(".pane-title");
    if (old) old.replaceWith(paneHead(sec)); else pane.prepend(paneHead(sec));
  }
  const form = (id) => $("form-" + id);

  // --- Connection ---
  const keyHint = " " + t("Stored only in the .env file on this computer. Leave empty to keep it unchanged.");
  form("connect").append(
    card("key", t("OpenRouter key"), t("Without it the neural network does not answer. This is the only required key.") + keyHint,
         el("div", "ctl-col")),
    card("chart", t("OpenRouter management key"), t("Optional: needed only for the daily spending chart straight from OpenRouter.") + keyHint, el("div", "ctl-col")),
    card("send", t("Telegram bot token"), t("Optional. The bot answers only you and starts right after saving. The token is issued by @BotFather.") + keyHint, el("div", "ctl-col")),
    card("route", t("Proxy for Telegram"), t("Needed if Telegram is blocked by your provider or country (\"no connection to Telegram\"). Example: http://127.0.0.1:7890 or socks5://127.0.0.1:1080. Empty: direct (or as the system proxy / VPN is configured)."), el("div", "ctl-col")));
  const cards = form("connect").children;
  cards[0].querySelector(".ctl-col").append(fSecret("API_KEY", "sk-or-…"), linkTo("https://openrouter.ai/keys", t("Get a key")));
  cards[1].querySelector(".ctl-col").append(fSecret("MANAGEMENT_KEY", t("management key")), linkTo("https://openrouter.ai/settings/management-keys", t("Create a management key")));
  const tgState = el("div", "seg-desc");
  cards[2].querySelector(".ctl-col").append(fSecret("TELEGRAM_BOT_TOKEN", "123456:ABC…"), tgState);
  cards[3].querySelector(".ctl-col").append(fText("TELEGRAM_PROXY", "http://127.0.0.1:7890"));
  const tgCheck = el("button", "", t("Check the Telegram connection")); tgCheck.type = "button";
  const tgOut = el("pre", "seg-desc"); tgOut.style.cssText = "white-space:pre-wrap;margin:6px 0 0";
  tgCheck.onclick = async () => {
    tgCheck.disabled = true; tgOut.textContent = t("Checking (up to 30 seconds)…");
    try { tgOut.textContent = (await api("POST", "/api/telegram/diagnose")).lines.join("\n"); } catch (e) { tgOut.textContent = e.message; }
    tgCheck.disabled = false;
  };
  cards[3].querySelector(".ctl-col").append(tgCheck, tgOut);
  const tgRefresh = async () => {
    try {
      const d = await api("GET", "/api/telegram/status");
      tgState.textContent = { off: t("The bot is not running: no token set."), ok: t("Connected") + (d.bot ? ": @" + d.bot : "") + ".", stopped: t("Stopped: {error}", { error: d.error }),
        connecting: t("No connection to Telegram, trying again.") + " " + (d.error || "") }[d.state] || "";
    } catch (e) { /* not critical */ }
  };
  tgRefresh(); const tgTimer = setInterval(() => { if (!tgState.isConnected) clearInterval(tgTimer); else tgRefresh(); }, 4000);

  // --- Models and speed ---
  form("model").append(
    card("sparkles", t("Main model"), t("Writes replies to customers in chat and in emails. Open the list: it has recommendations and prices."), fModel("MODEL", "main", {})),
    card("route", t("Provider"), t("Who physically runs the model: speed, price and the request cache depend on it. Provider prices are shown in the choice window."), fProvider()),
    card("zap", t("Service model"), t("Cheap and fast: detects the customer's language and translates the reply if it came out in the wrong language. The main model is not spent on this."),
         fModel("FAST_MODEL", "fast", { allowEmpty: true, empty: t("Same as main"), emptyHint: t("Service tasks are done by the main model (more expensive and slower).") })),
    card("shield", t("Fallback model"), t("If the main one did not answer (failure, overload, timeout), the request is repeated on the fallback by itself: the error will not reach you. Key and balance errors are not repeated. Service tasks are not affected."),
         fModel("FALLBACK_MODEL", "fallback", { allowEmpty: true, empty: t("Do not use"), emptyHint: t("If the main model fails, you will see an error.") })),
    card("brain", t("Model for \"Thinking\""), t("Answers when the \"Thinking\" button is pressed in the chat. You can choose a stronger model: it is more expensive but more accurate on difficult questions."),
         fModel("THINK_MODEL", "main", { allowEmpty: true, empty: t("Same as main"), emptyHint: t("The main model does the thinking.") })),
    card("shield", t("Reply check before showing"), t("Links, numbers, button names and menu paths are compared with the sources without a model. If something is missing there, there is your note, or the client reports losses or complains, the main model rereads the draft and leaves remarks (the reply is not changed). That is one more large request and about +1-2 s."), fToggle("VERIFY_ANSWERS"), true),
    card("eye", t("Model for screenshots"), t("Reads images from customers and retells them in text. Must understand images."), fModel("VISION_MODEL", "vision", {})),
    card("zap", t("Show the reply as it is being written"), t("The first words appear after a second while the model finishes the rest. The model's own speed does not change, but you do not have to wait blindly."), fToggle("STREAM"), true),
    card("layers", t("Request cache"), t("The constant part of the request (role and rules, about half of all tokens) is remembered by the provider: it is up to 90% cheaper and processed faster. Works for Claude and Qwen by a marker, for the others automatically."), fToggle("PROMPT_CACHE"), true),
    card("clock", t("How long to keep the cache"), t("The cache lives while requests come more often than once in this time. An hour costs slightly more to write, but pays off if you do not answer continuously."),
         fSeg("PROMPT_CACHE_TTL", [["5m", t("5 minutes"), t("Writing is cheaper. Suitable if requests come one after another.")], ["1h", t("1 hour"), t("Writing costs twice as much, but the cache does not disappear during pauses.")]])),
    card("chart", t("How many requests went through the cache"), t("The share of input tokens that the provider took from the cache over all time (counter in the header). A model without a cache shows 0% here: then choose its provider manually (usually Alibaba for Qwen) in the \"Provider\" card: with \"Automatic\" requests jump between providers and the cache has no time to work."), (() => {
      const w = el("div"), out = el("div", "cache-probe hidden");
      const b = pbtn(t("Check the cache now"), "refresh", async () => {
        b.disabled = true; b.textContent = t("Checking…"); out.classList.add("hidden");
        try {
          const r = await api("POST", "/api/cache-test", {});
          if (r.usage) renderUsage(r.usage);
          out.replaceChildren(el("div", r.ok ? "fb-res ok" : "fb-res warn", r.verdict),
            el("div", "muted", r.calls.map((c) => t("Request {n}: input {input}, from cache {read}, written to cache {write}", { n: c.n, input: fmt(c.prompt), read: fmt(c.read), write: fmt(c.write) }) + (c.provider ? ", " + t("provider {name}", { name: c.provider }) : "")).join("  ·  ")));
        } catch (e) { out.replaceChildren(el("div", "fb-res warn", e.message)); }
        out.classList.remove("hidden"); b.disabled = false; b.textContent = t("Check the cache now");
      });
      b.title = t("Two identical requests in a row to the main model (about 2.5 thousand tokens each, fractions of a cent): shows whether the provider writes the cache and reads it");
      w.append(el("div", "muted cache-stat"), el("div", "cache-advice hidden"), b, out);
      return w;
    })()),
    card("search", t("Knowledge base search (embeddings)"), t("Instead of the whole base the model gets only the articles, templates and your saved replies that fit the question. This is several times fewer tokens. The search itself is almost free: the vector of one question is computed. If turned off, the whole base goes into every request."), fToggle("KB_SEARCH"), true),
    card("layers", t("How much of the knowledge base to send"), t("The limit of article text in one request, in characters. Less: cheaper and faster, but a bigger chance that the needed article will be missing (then the site repeats the request with the whole base by itself). Works together with the search above."),
         fNumber("KB_BUDGET", { min: 2000, max: 80000, step: 1000, unit: t("characters"), presets: [[6000, t("6,000")], [10000, t("10,000")], [14000, t("14,000")], [24000, t("24,000")]] })),
    card("thermo", t("Temperature"), t("How freely the model writes. A low value is better for support: replies come out even and based on the knowledge base."),
         fSlider("TEMPERATURE", { min: 0, max: 1.5, step: 0.05, left: t("Strict and stable"), right: t("Freer and more varied"), fmt: (v) => v.toFixed(2) })));
  if (lastUsage) renderUsage(lastUsage);
  api("GET", "/api/cache-advice").then((a) => {            // hint: whether the chosen model and provider support the cache (according to OpenRouter data)
    const box = document.querySelector(".cache-advice");
    if (!a || !box) return;
    box.textContent = (a.status === "no" || a.status === "warn" ? "⚠ " : "") + a.text;
    box.className = "cache-advice " + (a.status === "no" || a.status === "warn" ? "warn" : "muted");
  }).catch(() => {});

  // --- Replies ---
  form("reply").append(
    card("chat", t("Reply length in chat"), t("How much text to write to the customer in chat. Choose a ready option or set your own range."),
         lengthControl(fSeg("CHAT_LENGTH", [["rules", t("As in the rules"), t("The length is taken from the chat rules text: 200–800 characters.")], ["short", t("Short"), t("100–350 characters: just the point.")],
                              ["medium", t("Medium"), t("300–800 characters.")], ["long", t("Long"), t("700–1500 characters: all steps and important caveats.")], ["full", t("Detailed"), t("1200–2500 characters: a full breakdown with reasons and what to do if a step did not help.")],
                              ["custom", t("Custom range"), t("Set the minimum and maximum number of characters (with spaces) below.")]]),
                       fRange("CHAT_LENGTH", "CHAT_LENGTH_MIN", "CHAT_LENGTH_MAX", { min: 20, max: 8000, step: 10, unit: t("characters"),
                         note: (a, b) => t("About {a}–{b} words. The model keeps to the range only approximately: it cannot count characters exactly.", { a: Math.round(a / 6), b: Math.round(b / 6) }) }))),
    card("pencil", t("Fit the reply to the range"), t("If the chat reply came out noticeably longer or shorter than the chosen range, the site asks the model once to rewrite it (paragraphs and steps are kept). This is a separate request: it adds time and a little cost. Turn it off if speed matters more and you do not care about the range."), fToggle("LENGTH_REWRITE"), true),
    card("mail", t("Email length"), t("The main part of the email. The greeting, signature and other parts of the template are not shortened."),
         lengthControl(fSeg("EMAIL_LENGTH", [["rules", t("As in the rules"), t("3–6 sentences.")], ["short", t("Short email"), t("2–4 sentences.")], ["medium", t("Medium email"), t("5–8 sentences in two paragraphs.")],
                               ["long", t("Long email"), t("8–14 sentences: all steps in order and what to do if it did not help.")], ["full", t("Detailed email"), t("14–22 sentences: a full explanation, typical mistakes and further steps.")],
                               ["custom", t("Custom range"), t("Set the minimum and maximum number of sentences below.")]]),
                       fRange("EMAIL_LENGTH", "EMAIL_SENTENCES_MIN", "EMAIL_SENTENCES_MAX", { min: 1, max: 60, step: 1, unit: t("sentences"),
                         note: (a, b) => t("Main part of the email: from {a} to {b} sentences.", { a, b }) }))));

  // --- Assistant ---
  form("study").append(
    card("bulb", t("Assistant model"), t("Answers in the \"Assistant\" section. For difficult questions and code it is better to take a stronger model."),
         fModel("ASSISTANT_MODEL", "study", { allowEmpty: true, empty: t("Same as main"), emptyHint: t("The same model that answers customers.") })),
    card("code", t("Code lookup in the project"), t("The assistant can open the needed function or project file by itself (read only, in parts, without keys and data) to answer about your code."), fToggle("ASSISTANT_CODE_LOOKUP")),
    card("chat", t("Assistant reply length"), t("Maximum tokens in one reply. Short questions still get short replies."),
         fNumber("ASSISTANT_MAX_TOKENS", { min: 200, max: 8000, step: 100, unit: t("tokens"), presets: [[600, t("Brief")], [1500, t("Normal")], [3000, t("In detail")], [6000, t("Very detailed")]] })));

  // --- Cache and limit ---
  form("cache").append(
    card("database", t("Cache match threshold"), t("How similar a question must be to a saved one to get a ready reply without a request to the model."),
         fSlider("CACHE_THRESHOLD", { min: 0, max: 100, step: 1, left: t("Finds more often, but may be wrong"), right: t("Only very similar ones"), fmt: (v) => Math.round(v) + "%" })),
    card("wallet", t("Token limit"), t("When the limit is reached, requests to the model are blocked, the cache keeps working. 0 = no limit."),
         fNumber("TOKEN_LIMIT", { min: 0, max: 1e12, step: 100000, unit: t("tokens in total"), presets: [[0, t("No limit")], [1000000, t("1M")], [5000000, t("5M")], [10000000, t("10M")], [50000000, t("50M")]] })));

  // operator helpers
  form("reply").append(card("tag", t("Request topic"), t("The service model briefly writes what the customer's question is about (for example \"the device does not connect\"). The topic is visible above the reply, becomes the tab name and goes into the report. Costs fractions of a cent."), fToggle("TOPIC_ENABLED"), true));
  form("cache").append(card("bell", t("Low balance warning"), t("When the OpenRouter balance (or the key limit) falls below this amount, a warning appears at the top. The remainder is visible if the key has a limit or a management key is added."),
    fNumber("BALANCE_WARN_USD", { min: 0, max: 100000, step: 0.5, unit: t("$ on the account"), presets: [[0, t("Do not warn")], [0.5, "$0.5"], [1, "$1"], [5, "$5"], [10, "$10"]] })));
  form("feedback").append(card("star", t("Add rules immediately"), t("Off: from your remark the model only suggests a rule, and you add it yourself. On: the rule appears by itself if there is no such rule yet."), fToggle("FEEDBACK_AUTO_RULES"), true));
  form("backup").append(card("archive", t("Daily backup"), t("While the site is running, it makes a copy of the data and texts once a day by itself."), fToggle("BACKUP_AUTO"), true),
    card("layers", t("How many backups to keep"), t("Old backups are deleted by themselves."), fNumber("BACKUP_KEEP", { min: 1, max: 200, step: 1, unit: t("pcs"), presets: [[7, "7"], [14, "14"], [30, "30"]] })));

  // icons on the rows of "Appearance"
  const labelIcons = { "Colors": "palette", "Style": "panel", "Chat window": "chat", "Font": "type", "Density": "rows", "Corner radius": "round", "Content width": "expand" };
  document.querySelectorAll(".set-label").forEach((n) => { const ic = labelIcons[(n.dataset.i18nSrc || n.textContent).trim()]; if (ic) n.dataset.ic = ic; });

  $("m-save").onclick = saveAll;
  $("m-reset").onclick = () => { for (const k of Object.keys(sv.cur)) svSet(k, sv.orig[k] ?? ""); svDirty(); };
  document.querySelectorAll("#m-scroll .field select").forEach(enhanceSelect);
}

// values from the server -> fields
function fillSettings(values) {
  if (values.MODEL) setModel(values.MODEL);
  const flags = { API_KEY: values.api_key_set, MANAGEMENT_KEY: values.mgmt_key_set, TELEGRAM_BOT_TOKEN: values.tg_token_set };
  for (const name of Object.keys(sv.subs)) {
    const secret = name in flags;
    const value = secret ? "" : (values[name] ?? "");
    sv.orig[name] = value; sv.cur[name] = value;
    sv.subs[name].forEach((render) => render(value));
    if (secret && sv.subs[name].chip) {
      const chip = sv.subs[name].chip;
      chip.textContent = flags[name] ? t("Set ✓") : t("Not set");
      chip.className = "chip " + (flags[name] ? "ok" : "off");
    }
  }
  svDirty();
}

function selectSection(id) {
  const first = Object.keys(SEC_PANES)[0];
  let sec = SEC_PANES[id] ? id : PANE_SEC[id];
  if (!sec || !SEC_PANES[sec]) sec = first;            // an ordinary user has no admin sections: open the first available one
  const panes = SEC_PANES[sec];
  curSection = sec;
  document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("hidden", !panes.includes(p.id.replace("pane-", ""))));
  document.querySelectorAll(".m-item").forEach((b) => b.classList.toggle("active", b.dataset.sec === sec));
  $("m-foot").classList.toggle("hidden", !panes.some((p) => FORM_PANES.has(p)));
  $("m-scroll").scrollTop = 0;
  if (panes.includes("texts")) { ensureFiles(); loadLikedNote(); }
  if (panes.includes("stats")) drawStats();
  if (panes.includes("feedback")) loadFeedbackPane();
  if (panes.includes("report")) loadReportPane();
  if (panes.includes("stale")) loadStalePane();
  if (panes.includes("quality")) loadQualityPane();
  if (panes.includes("account")) loadAccountPane();
  if (panes.includes("backup")) loadBackupPane();
  if (panes.includes("update")) loadUpdatePane();
  if (panes.includes("code")) loadCodePane();
}

async function openSettings(sec) {
  buildSettingsForm();
  $("modal").classList.remove("hidden");
  api("GET", "/api/version").then((v) => { $("m-ver").textContent = t("Version {v}", { v: v.version }); }).catch(() => {});
  selectSection(sec || curSection);
  if (ROLE !== "admin") return;                         // server settings (keys, models) are seen and changed only by the administrator
  loadModels().catch(() => {});
  try { fillSettings(await api("GET", "/api/settings")); }
  catch (e) { $("m-note").textContent = e.message; }
}

function closeSettings() {
  if (svChanged().length && !confirm(t("There are unsaved changes in the settings. Close and lose them?"))) return;
  if (fileDirty() && !confirm(t("There are unsaved changes in the text. Close and lose them?"))) return;
  if (codeDirty() && !confirm(t("There are unsaved changes in the project file. Close and lose them?"))) return;
  $("modal").classList.add("hidden");
}
$("m-close").onclick = closeSettings;
$("modal").addEventListener("mousedown", (e) => { if (e.target === $("modal")) closeSettings(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && isOpen() && $("pick-modal").classList.contains("hidden") && $("prov-modal").classList.contains("hidden")) closeSettings();
});

async function saveAll() {
  const body = {};
  for (const name of Object.keys(sv.cur)) {
    const v = sv.cur[name], kind = sv.kinds[name];
    if (kind === "number") body[name] = v === "" ? null : Number(v);
    else if (kind === "bool") body[name] = !!v;
    else body[name] = typeof v === "string" ? v.trim() : v;
  }
  $("m-save").disabled = true;
  try {
    fillSettings(await api("POST", "/api/settings", body));
    await loadStatus();
    $("m-note").textContent = t("Saved ✓ Applied immediately, no restart needed.");
    toast(t("Settings saved"), { kind: "ok", target: { settings: curSection } });
  } catch (e) { $("m-note").textContent = e.message; svDirty(); }
}

// ---------- model choice window ----------
const PM = { field: "", purpose: "main", tab: "rec", opts: {} };
const PURPOSES = {
  fallback: [t("Fallback model"), t("Answers instead of the main one if it failed. Better to choose a reliable and inexpensive one.")],
  main: [t("Main model"), t("Answers customers in chat and in emails. Quality and reply speed matter.")],
  fast: [t("Service model"), t("Detects the language and translates. The cheapest and fastest is needed.")],
  vision: [t("Model for screenshots"), t("Reads images. Only models that understand images are shown.")],
  study: [t("Assistant model"), t("Answers in the \"Assistant\" section.")],
};
const recKey = (purpose) => (purpose === "fallback" ? "main" : purpose);
function openPicker(field, purpose, opts) {
  Object.assign(PM, { field, purpose, opts: opts || {}, tab: (MODELS.recs[recKey(purpose)] || []).length ? "rec" : "all" });
  $("pm-title").textContent = PURPOSES[purpose][0];
  $("pm-sub").textContent = PURPOSES[purpose][1];
  $("pm-search").value = "";
  $("pm-vis").checked = purpose === "vision";
  $("pm-vis-wrap").classList.toggle("hidden", purpose === "vision");
  $("pick-modal").classList.remove("hidden");
  pmRender();
  loadModels().then(() => { if (!$("pick-modal").classList.contains("hidden")) { if (PM.tab === "all" && (MODELS.recs[recKey(purpose)] || []).length) PM.tab = "rec"; pmRender(); } }).catch((e) => { $("pm-meta").textContent = t("The list failed to load: {error}", { error: e.message }); });
}
function pmClose() { $("pick-modal").classList.add("hidden"); }
// a choice of model or provider in the choice window is saved at once, without the "Save" button; other unsaved form edits are left alone
async function saveNow(name, value, what) {
  svSet(name, value, true);
  try {
    await api("POST", "/api/settings", { [name]: value });
    sv.orig[name] = value; svDirty();
    toast(t("{what}: {value}. Saved, already working.", { what, value: value ? value.split("/").pop() : t("default") }), { kind: "ok", target: { settings: "model" } });
    loadStatus().catch(() => {});
  } catch (e) { toast(t("Not saved: {error}", { error: e.message }), { kind: "warn" }); }
}
function pmChoose(id) { saveNow(PM.field, id, PM.field === "MODEL" ? t("Main model") : PM.field === "FALLBACK_MODEL" ? t("Fallback model") : PM.field === "FAST_MODEL" ? t("Service model") : PM.field === "THINK_MODEL" ? t("Model for \"Thinking\"") : PM.field === "VISION_MODEL" ? t("Model for screenshots") : t("Model")); pmClose(); }
const tierText = (x) => t("from {n}K tokens: {price}", { n: Math.round(x.from / 1000), price: money(x.in) + " / " + money(x.out) });
// availability is requested only for the rows visible on the screen
const pmSeen = new IntersectionObserver((items) => { for (const i of items) if (i.isIntersecting) wantHealth(i.target.dataset.model); }, { root: $("pm-list"), rootMargin: "120px" });
function pmRow(m, rec) {
  const sel = sv.cur[PM.field] === m.id;
  const row = el("div", "pm-row" + (sel ? " sel" : "")); row.dataset.model = m.id; pmSeen.observe(row);
  const main = el("div", "pm-main"), name = el("div", "pm-name", m.name);
  for (const b of m.badges || []) name.append(badge(b, ["Quality", "Maximum", "Качество", "Максимум"].includes(b) ? "gold" : ["Cache", "Кэш"].includes(b) ? "ok" : ""));
  if (isNew(m)) name.append(badge(t("recent"), "gold"));
  if (!rec && m.vision) name.append(badge(t("images"), "ok"));
  main.append(name, el("div", "pm-id", m.id + (m.ctx ? " · " + fmtCtx(m.ctx) : "")), healthTag(m.id, "pm-up"));
  if (m.note) main.append(el("div", "pm-note", m.note));
  const price = el("div", "pm-price"), est = fmtCost(costPerAnswer(m));
  price.append(el("b", "", money(m.in) + " / " + money(m.out)), el("span", "", t("input / output, per 1M")));
  if (m.cache_read != null) price.append(el("span", "", t("from cache {price}", { price: money(m.cache_read) })));
  if (m.tier) price.append(el("span", "", tierText(m.tier)));
  if (est) price.append(el("span", "est", est));
  const btn = el("button", sel ? "" : "primary", sel ? t("Selected model") : t("Choose")); btn.type = "button"; btn.disabled = sel;
  if (sel) btn.dataset.ic = "check";
  row.append(vendorTile(m.vendor), main, price, btn);
  row.onclick = () => { if (!sel) pmChoose(m.id); };
  return row;
}
function pmRender() {
  document.querySelectorAll("#pm-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.pm === PM.tab));
  const q = $("pm-search").value.trim().toLowerCase(), onlyVision = $("pm-vis").checked || PM.purpose === "vision", sort = $("pm-sort").value;
  const list = $("pm-list");
  pmSeen.disconnect();
  list.replaceChildren();
  $("pm-sort").parentElement.classList.toggle("hidden", PM.tab !== "all");
  if (PM.opts.allowEmpty && !q) {
    const row = el("div", "pm-row empty" + (!sv.cur[PM.field] ? " sel" : ""));
    const tile = el("span", "vtile", "↺"); tile.style.setProperty("--h", 220);
    const main = el("div", "pm-main"); main.append(el("div", "pm-name", PM.opts.empty || t("Same as main")), el("div", "pm-note", PM.opts.emptyHint || ""));
    const btn = el("button", !sv.cur[PM.field] ? "" : "primary", !sv.cur[PM.field] ? t("Selected") : t("Choose")); btn.type = "button"; btn.disabled = !sv.cur[PM.field];
    row.append(tile, main, el("div"), btn); row.onclick = () => pmChoose("");
    list.append(row);
  }
  let items;
  if (PM.tab === "rec" && !q) {
    items = (MODELS.recs[recKey(PM.purpose)] || []).filter((m) => !onlyVision || m.vision);
    items.forEach((m) => list.append(pmRow(m, true)));
    if (!items.length) list.append(el("div", "pm-empty muted", MODELS.loaded ? t("No recommendations. Open \"All models\".") : t("Loading the model list…")));
  } else {
    items = MODELS.list.filter((m) => (PM.tab !== "new" || q || isNew(m)) && (!onlyVision || m.vision) && (!q || (m.id + " " + m.name + " " + m.vendor).toLowerCase().includes(q)));
    const key = { price: (m) => (m.in ?? 9e9) + (m.out ?? 9e9), new: (m) => -(m.created || 0), name: (m) => m.name.toLowerCase() }[PM.tab === "new" ? "new" : sort];
    items = items.slice().sort((a, b) => (key(a) > key(b) ? 1 : key(a) < key(b) ? -1 : 0));
    items.slice(0, 120).forEach((m) => list.append(pmRow(m, false)));
    if (items.length > 120) list.append(el("div", "pm-empty muted", t("Showing the first 120 of {n}. Refine the search.", { n: items.length })));
    if (!items.length) list.append(el("div", "pm-empty muted", MODELS.loaded ? t("Nothing found.") : t("Loading the model list…")));
    // custom model: enter the name manually
    if (q && /^[\w.\-:~]+\/[\w.\-:~]+$/.test($("pm-search").value.trim()) && !modelById($("pm-search").value.trim())) {
      const id = $("pm-search").value.trim();
      const row = el("div", "pm-row"); const btn = el("button", "primary", t("Use")); btn.type = "button";
      const main = el("div", "pm-main"); main.append(el("div", "pm-name", t("Custom model")), el("div", "pm-id", id));
      row.append(vendorTile(id.split("/")[0]), main, el("div"), btn); row.onclick = () => pmChoose(id);
      list.prepend(row);
    }
  }
  const age = MODELS.updated ? new Date(MODELS.updated * 1000).toLocaleString(uiLocale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  $("pm-meta").textContent = MODELS.loaded ? (MODELS.source === "offline" ? t("No connection to OpenRouter: a short built-in list is shown.") + " " : t("Models: {n}", { n: MODELS.list.length }) + (age ? " · " + t("list updated {age}", { age }) : "") + (MODELS.source === "cache" ? " " + t("(from the saved list)") : "")) : "";
}
$("pm-close").onclick = pmClose;
$("pick-modal").addEventListener("mousedown", (e) => { if (e.target === $("pick-modal")) pmClose(); });
document.querySelectorAll("#pm-tabs button").forEach((b) => { b.onclick = () => { PM.tab = b.dataset.pm; pmRender(); }; });
$("pm-search").oninput = pmRender; $("pm-vis").onchange = pmRender; $("pm-sort").onchange = pmRender;
$("pm-refresh").onclick = async () => { $("pm-meta").textContent = t("Refreshing…"); try { await loadModels(true); pmRender(); } catch (e) { $("pm-meta").textContent = e.message; } };

// while a picker is open, the list and availability refresh by themselves; the scroll position stays
setInterval(() => {
  if (document.hidden) return;
  if (!$("pick-modal").classList.contains("hidden")) {
    const before = MODELS.updated;
    loadModels().then(() => { if (MODELS.updated !== before) { const top = $("pm-list").scrollTop; pmRender(); $("pm-list").scrollTop = top; } }).catch(() => {});
    const box = $("pm-list").getBoundingClientRect();
    $("pm-list").querySelectorAll("[data-model]").forEach((r) => { const b = r.getBoundingClientRect(); if (b.bottom > box.top && b.top < box.bottom) wantHealth(r.dataset.model); });
  } else if (isOpen()) document.querySelectorAll("#modal [data-health]").forEach((n) => { if (n.offsetParent) wantHealth(n.dataset.health); });
}, LIVE_EVERY);

// ---------- provider choice window ----------
const PROV = { timer: 0, run: 0 };
function closeProviders() { $("prov-modal").classList.add("hidden"); clearInterval(PROV.timer); PROV.run++; }
function openProviders() {
  const model = sv.cur.MODEL;
  $("prov-sub").textContent = model ? t("For model {model}", { model }) : "";
  $("prov-modal").classList.remove("hidden");
  $("prov-list").replaceChildren(el("div", "pm-empty muted", t("Loading providers…")));
  const choose = (value) => { saveNow("PROVIDER", value, t("Provider")); closeProviders(); };
  const draw = (rows, error) => {
    const list = $("prov-list"), top = list.scrollTop; list.replaceChildren();
    const cur = sv.cur.PROVIDER || "";
    list.append(el("div", "pm-group", t("How to choose")));
    for (const [value, title, hint] of PROVIDER_CHOICES) {
      const sel = cur === value, row = el("div", "pm-row" + (sel ? " sel" : ""));
      const tile = el("span", "ic-tile"); tile.dataset.ic = value === "" ? "sparkles" : value === "sort:price" ? "dollar" : value === "sort:latency" ? "clock" : "gauge";
      const main = el("div", "pm-main"); main.append(el("div", "pm-name", title), el("div", "pm-note", hint));
      const btn = el("button", sel ? "" : "primary", sel ? t("Selected") : t("Choose")); btn.type = "button"; btn.disabled = sel;
      row.append(tile, main, el("div"), btn); row.onclick = () => { if (!sel) choose(value); };
      list.append(row);
    }
    list.append(el("div", "pm-group", t("Specific provider") + (rows ? " · " + t("prices per 1M tokens") : "")));
    if (error) list.append(el("div", "pm-empty muted", error));
    for (const p of rows || []) {
      const sel = cur === p.slug, row = el("div", "pm-row" + (sel ? " sel" : ""));
      const main = el("div", "pm-main"), name = el("div", "pm-name", p.name);
      if (p.explicit_cache) name.append(badge(t("cache by marker"), "ok"));
      else if (p.implicit_cache) name.append(badge(t("automatic cache"), "ok"));
      if (p.regions > 1) name.append(badge(plural(p.regions, "{n} region", "{n} regions", { n: p.regions })));
      if (p.trouble) name.append(badge(p.status < 0 || (p.uptime_5m != null && p.uptime_5m < 95) ? t("failing now") : t("failures in 30 min"), "bad"));
      const up = el("div", "pm-up" + (p.trouble ? " bad" : p.uptime == null && p.uptime_5m == null ? " none" : ""), t("availability: 5 min {a} · 30 min {b} · day {c}", { a: fmtUp(p.uptime_5m), b: fmtUp(p.uptime), c: fmtUp(p.uptime_1d) }));
      const facts = [p.latency ? t("latency {n} s", { n: (p.latency / 1000).toLocaleString(uiLocale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }) : "", p.speed ? t("≈ {n} tok/s", { n: p.speed }) : "", p.quant ? p.quant : "", p.ctx ? fmtCtx(p.ctx) : ""].filter(Boolean).join(" · ");
      main.append(name, up, el("div", "pm-id", facts || p.slug));
      const price = el("div", "pm-price");
      price.append(el("b", "", money(p.in) + " / " + money(p.out)), el("span", "", t("input / output")));
      if (p.cache_read != null) price.append(el("span", "", t("from cache {price}", { price: money(p.cache_read) })));
      if (p.tier) price.append(el("span", "", tierText(p.tier)));
      const btn = el("button", sel ? "" : "primary", sel ? t("Selected provider") : t("Choose")); btn.type = "button"; btn.disabled = sel;
      row.append(vendorTile(p.name), main, price, btn); row.onclick = () => { if (!sel) choose(p.slug); };
      list.append(row);
    }
    if (rows && !rows.length && !error) list.append(el("div", "pm-empty muted", t("OpenRouter has no data about the providers of this model.")));
    list.scrollTop = top;
  };
  const run = ++PROV.run;
  let shown = false;
  const refresh = () => api("GET", "/api/models/providers?model=" + encodeURIComponent(model || "")).then((d) => {
    if (run !== PROV.run) return;                         // the window was closed or opened again
    shown = true; draw(d.providers);
    const time = clockTime(d.updated);
    $("prov-meta").textContent = d.stale ? t("OpenRouter did not answer, data as of {time}, refreshed every minute.", { time }) : t("OpenRouter data as of {time}, refreshed every minute.", { time });
  }).catch((e) => {
    if (run !== PROV.run) return;
    if (!shown) draw([], t("Could not get the provider list: {error}", { error: e.message }));
    $("prov-meta").textContent = t("Could not refresh: {error}", { error: e.message });
  });
  $("prov-meta").textContent = t("Loading…");
  draw(null); refresh();
  $("prov-refresh").onclick = () => { $("prov-meta").textContent = t("Refreshing…"); refresh(); };
  clearInterval(PROV.timer);
  PROV.timer = setInterval(() => { if ($("prov-modal").classList.contains("hidden")) closeProviders(); else if (!document.hidden) refresh(); }, LIVE_EVERY);
}
$("prov-close").onclick = closeProviders;
$("prov-modal").addEventListener("mousedown", (e) => { if (e.target === $("prov-modal")) closeProviders(); });

// ---- texts ----
const fileDirty = () => !!curFile && $("f-text").value !== fileSaved;

async function ensureFiles() {
  if (filesLoaded) return;
  try {
    const data = await api("GET", "/api/files");
    filesLoaded = true;
    $("f-list").replaceChildren(...data.files.map((f) => {
      const b = el("button", "", f.label);
      b.type = "button"; b.dataset.name = f.name; b.dataset.label = f.label; b.title = f.name;
      b.onclick = () => openFile(f.name);
      return b;
    }));
    if (data.files.length) await openFile(data.files[0].name, true);
  } catch (e) { $("f-note").textContent = e.message; }
}

async function openFile(name, force) {
  if (!force && name !== curFile && fileDirty() && !confirm(t("There are unsaved changes in the text. Open another file and lose them?"))) return;
  $("f-note").textContent = "";
  try {
    const data = await api("GET", "/api/file?name=" + encodeURIComponent(name));
    $("f-text").value = fileSaved = data.text;
    curFile = data.name;
    document.querySelectorAll("#f-list button").forEach((b) => {
      const on = b.dataset.name === curFile;
      b.classList.toggle("active", on);
      if (on) $("f-title").textContent = b.dataset.label;
    });
  } catch (e) { $("f-note").textContent = e.message; }
}

$("f-save").onclick = async () => {
  if (!curFile) return;
  try {
    await api("PUT", "/api/file", { name: curFile, text: $("f-text").value });
    fileSaved = $("f-text").value;
    $("f-note").textContent = t("Saved");
    toast(t("Text saved: {file}", { file: curFile }), { kind: "ok", icon: "file", target: { settings: "texts", file: curFile } });
    await loadStatus();
  } catch (e) { $("f-note").textContent = e.message; }
};

// ---- project files (administrator only) ----
const CD = { files: [], path: "", saved: "", sha: "", ro: true, left: 0, timer: 0, loaded: false };
const codeDirty = () => !!CD.path && $("cd-text").value !== CD.saved;

function cdLockView() {
  const on = CD.left > 0;
  $("cd-lock").textContent = on ? t("Editing allowed · {n} min", { n: Math.ceil(CD.left / 60) }) : t("View only");
  $("cd-lock").className = "chip " + (on ? "ok" : "off");
  $("cd-unlock").classList.toggle("hidden", on);
  $("cd-relock").classList.toggle("hidden", !on);
  if (on) $("cd-auth").classList.add("hidden");
  const editable = on && CD.path && !CD.ro;
  $("cd-text").readOnly = !editable;
  $("cd-save").disabled = !editable;
  $("cd-hint").textContent = !CD.path ? "" : CD.ro ? t("This file is view only.") : on ? (CD.path.endsWith(".py") ? t("Code edits (.py) take effect after the site restarts.") : t("Texts and appearance are applied immediately (appearance: after the page is refreshed).")) : t("To change the file, press \"Allow editing\".");
}
function cdSetLeft(sec) {
  CD.left = sec || 0;
  clearInterval(CD.timer);
  if (CD.left > 0) CD.timer = setInterval(() => { CD.left = Math.max(0, CD.left - 30); cdLockView(); if (!CD.left) clearInterval(CD.timer); }, 30000);
  cdLockView();
}

function cdDrawTree() {
  const q = $("cd-filter").value.trim().toLowerCase();
  const rows = [];
  let dir = null;
  for (const f of CD.files) {
    if (q && !f.path.toLowerCase().includes(q)) continue;
    const i = f.path.lastIndexOf("/"), d = i < 0 ? "" : f.path.slice(0, i), name = f.path.slice(i + 1);
    if (d !== dir) { dir = d; rows.push(el("div", "cd-dir", d ? d + "/" : t("Root"))); }
    const b = el("button", "", name + (f.ro ? " · " + t("view") : ""));
    b.type = "button"; b.title = f.path; b.dataset.path = f.path;
    b.classList.toggle("active", f.path === CD.path);
    b.onclick = () => cdOpen(f.path);
    rows.push(b);
  }
  if (!rows.length) rows.push(el("div", "muted", t("Nothing found.")));
  $("cd-tree").replaceChildren(...rows);
}

async function loadCodePane() {
  if (ROLE !== "admin") return;
  try {
    const d = await api("GET", "/api/admin/code/tree");
    CD.files = d.files; CD.loaded = true;
    cdSetLeft(d.unlocked);
    cdDrawTree();
  } catch (e) { $("cd-note").textContent = e.message; }
}

async function cdOpen(path) {
  if (path !== CD.path && codeDirty() && !confirm(t("There are unsaved changes in the file. Open another one and lose them?"))) return;
  $("cd-note").textContent = "";
  try {
    const d = await api("GET", "/api/admin/code/file?path=" + encodeURIComponent(path));
    CD.path = d.path; CD.saved = d.text; CD.sha = d.sha; CD.ro = d.ro;
    $("cd-text").value = d.text;
    $("cd-title").textContent = d.path;
    cdSetLeft(d.unlocked);
    cdDrawTree();
  } catch (e) { $("cd-note").textContent = e.message; }
}

$("cd-filter").addEventListener("input", cdDrawTree);
$("cd-unlock").onclick = () => { $("cd-auth").classList.toggle("hidden"); if (!$("cd-auth").classList.contains("hidden")) $("cd-pass").focus(); };
$("cd-auth-go").onclick = async () => {
  try {
    const d = await api("POST", "/api/admin/code/unlock", { current_password: $("cd-pass").value, code: $("cd-code").value.trim() });
    $("cd-pass").value = ""; $("cd-code").value = "";
    cdSetLeft(d.unlocked);
    toast(t("File editing is allowed for 15 minutes"), { kind: "ok", target: { settings: "code" } });
  } catch (e) { $("cd-note").textContent = e.message; }
};
$("cd-code").addEventListener("keydown", (e) => { if (e.key === "Enter") $("cd-auth-go").click(); });
$("cd-relock").onclick = async () => { try { await api("POST", "/api/admin/code/lock", {}); } catch (e) {} cdSetLeft(0); };
$("cd-save").onclick = async () => {
  if (!CD.path || CD.ro) return;
  try {
    const d = await api("PUT", "/api/admin/code/file", { path: CD.path, text: $("cd-text").value, sha: CD.sha });
    if (d.sha) CD.sha = d.sha;
    CD.saved = $("cd-text").value;
    $("cd-note").textContent = d.same ? t("No changes") : t("Saved");
    if (d.restart) $("cd-restart").classList.remove("hidden");
    if (!d.same) toast(t("File saved: {path}", { path: CD.path }), { kind: "ok", icon: "code", target: { settings: "code" } });
  } catch (e) {
    $("cd-note").textContent = e.message;
    if (/подтвердите|confirm editing/i.test(e.message)) cdSetLeft(0);
  }
};
$("cd-restart").onclick = async () => {
  if (!confirm(t("Restart the site? It will be unavailable for a few seconds, and replies being written now will be interrupted."))) return;
  try {
    await api("POST", "/api/admin/code/restart", {});
    $("cd-note").textContent = t("Restarting… the page will refresh by itself.");
    setTimeout(() => location.reload(), 6000);
  } catch (e) { $("cd-note").textContent = e.message; }
};

// ---- statistics and the spending chart ----
$("s-reset").onclick = async () => {
  if (!confirm(t("Reset the token and spending counter? The spending chart will not change. This cannot be undone."))) return;
  try { renderUsage((await api("POST", "/api/usage/reset")).usage); }
  catch (e) { alert(e.message); }
};

const DAY = 864e5, HOUR = 36e5;
const chart = { source: "local", mode: "day", metric: "cost", span: 14 * DAY, lo: 0, hi: 100, rangeText: "" };
let hist = [], orDays = null, orError = "";

async function loadHistory() {
  try { hist = (await api("GET", "/api/usage/history")).entries || []; }
  catch (e) { hist = []; $("chart-note").textContent = e.message; }
}

async function loadOrKey() {
  const box = $("or-cards");
  try {
    const k = await api("GET", "/api/openrouter/key");
    const usd = (v) => v == null ? t("none") : "$" + Number(v).toFixed(4);
    const items = [[t("Today"), usd(k.usage_daily)], [t("Week"), usd(k.usage_weekly)], [t("Month"), usd(k.usage_monthly)], [t("Total for the key"), usd(k.usage)]];
    if (k.limit != null) items.push([t("Limit remaining"), usd(k.limit_remaining)]);
    box.replaceChildren(...items.map(([t, v]) => { const d = el("div", "stat"); d.append(el("span", "", t), el("b", "", v)); return d; }));
    $("or-note").textContent = t("OpenRouter data") + (k.label ? " " + t("for key «{label}»", { label: k.label }) : "") + ". " + t("Everything that went through this key is counted, including from other programs.");
  } catch (e) {
    box.replaceChildren();
    $("or-note").textContent = e.message;
  }
}

async function loadOrActivity() {
  orError = "";
  try { orDays = (await api("GET", "/api/openrouter/activity")).days || []; }
  catch (e) { orDays = []; orError = e.message; }
}

async function drawStats() {
  const u = lastUsage;
  if (u) {
    $("st-total").textContent = fmt(u.total_tokens);
    $("st-cost").textContent = "$" + u.cost_usd.toFixed(4);
    $("st-done").textContent = fmt(u.millions_done);
    $("st-limit").textContent = u.limit ? fmt(u.limit) : t("none");
    $("st-bar").style.width = (u.current_million / 10000) + "%";
    $("st-million").textContent = t("{n} of 1,000,000 in the current million", { n: fmt(u.current_million) });
  }
  await loadHistory();
  if (chart.source === "or") await loadOrActivity();
  drawChart();
  loadOrKey();
}

function chartData() {
  const key = chart.metric, now = Date.now();
  const dm = { day: "numeric", month: "short" };
  let items;
    if (chart.source === "or") {
    items = (orDays || []).map((d) => {
      const t = new Date(d.date + "T00:00:00");
      return { t: t.getTime(), label: t.toLocaleDateString(uiLocale(), dm), value: d[key] || 0 };
    });
    if (key === "tokens" && items.length) {
      const todayStart = new Date(); todayStart.setUTCHours(0, 0, 0, 0);
      const mine = hist.filter((e) => e.t >= todayStart.getTime())
        .reduce((s, e) => s + (e.tokens || 0), 0);
      const last = items[items.length - 1];
      if (last.value === 0) last.value = mine;
    }
  } else if (chart.mode === "req") {
    items = hist.slice(-500).map((e) => ({ t: e.t, value: e[key] || 0 }));
  } else {
    const today = new Date(); today.setHours(0, 0, 0, 0);
    items = [];
    for (let i = 59; i >= 0; i--) {
      const d = new Date(today); d.setDate(d.getDate() - i);
      items.push({ t: d.getTime(), label: d.toLocaleDateString(uiLocale(), dm), value: 0 });
    }
    for (const e of hist) {
      for (let i = items.length - 1; i >= 0; i--) { if (e.t >= items[i].t) { items[i].value += e[key] || 0; break; } }
    }
  }
  if (chart.span) items = items.filter((d) => d.t >= now - chart.span);

  if (chart.source === "local" && chart.mode === "req" && items.length) {
    const long = items[items.length - 1].t - items[0].t > DAY;
    for (const d of items) {
      const x = new Date(d.t);
      d.label = long
        ? x.toLocaleDateString(uiLocale(), dm) + " " + x.toLocaleTimeString(uiLocale(), { hour: "2-digit", minute: "2-digit" })
        : x.toLocaleTimeString(uiLocale(), { hour: "2-digit", minute: "2-digit" });
    }
  }

  const n = items.length;
  let i0 = Math.floor(chart.lo / 100 * n), i1 = Math.ceil(chart.hi / 100 * n);
  if (i1 - i0 < 1) i1 = Math.min(n, i0 + 1);
  items = items.slice(i0, i1);
  chart.rangeText = items.length ? items[0].label + " — " + items[items.length - 1].label + " (" + t("{a} of {b}", { a: items.length, b: n }) + ")" : "";
  return items;
}

function svgEl(tag, attrs, cls) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (cls) n.setAttribute("class", cls);
  return n;
}
function fmtVal(v) { return chart.metric === "cost" ? "$" + v.toFixed(v < 1 ? 4 : 2) : fmt(Math.round(v)); }

function drawChart() {
  const asBars = chart.source === "or" || chart.mode === "day";
  $("cm-box").classList.toggle("hidden", chart.source === "or");
  const data = chartData();
  const W = 600, H = 230, L = 64, R = 12, T = 14, B = 30, pw = W - L - R, ph = H - T - B;
  const svg = svgEl("svg", {viewBox: "0 0 " + W + " " + H, role: "img"});
  svg.style.width = "100%";
  svg.style.height = "auto";
  const max = Math.max(...data.map((d) => d.value), 0) || 1;
  const n = data.length;
  for (let i = 0; i <= 4; i++) {
    const y = T + ph - ph * i / 4;
    svg.append(svgEl("line", {x1: L, x2: W - R, y1: y, y2: y}, "ch-grid"));
    const t = svgEl("text", {x: L - 6, y: y + 4, "text-anchor": "end"}, "ch-txt");
    t.textContent = fmtVal(max * i / 4);
    svg.append(t);
  }
  const label = (x, text) => {
    const t = svgEl("text", {x, y: H - 10, "text-anchor": "middle"}, "ch-txt");
    t.textContent = text;
    svg.append(t);
  };
  const tipEl = el("div", "ch-tip hidden");
  const tip = (node, d) => {
    const show = (e) => {
      const box = $("chart").getBoundingClientRect();
      const kind = chart.metric === "cost" ? t("Spending") : t("Tokens");
      tipEl.textContent = d.label + " · " + kind + ": " + fmtVal(d.value);
      tipEl.style.left = (e.clientX - box.left) + "px";
      tipEl.style.top = (e.clientY - box.top - 12) + "px";
      tipEl.classList.remove("hidden");
    };
    node.addEventListener("mouseenter", show);
    node.addEventListener("mousemove", show);
    node.addEventListener("mouseleave", () => tipEl.classList.add("hidden"));
    return node;
  };
  if (asBars) {
    const bw = pw / Math.max(n, 1), every = n > 16 ? 3 : 2;
    data.forEach((d, i) => {
      const hh = ph * d.value / max;
      svg.append(tip(svgEl("rect", {
        x: L + bw * i + bw * 0.15,
        y: T + ph - hh,
        width: bw * 0.7,
        height: Math.max(hh, d.value > 0 ? 1 : 0),
        rx: 3
      }, "ch-bar"), d));
      if ((n - 1 - i) % every === 0) label(L + bw * (i + 0.5), d.label);
    });
  } else if (n) {
    const step = n > 1 ? pw / (n - 1) : 0;
    const pts = data.map((d, i) => [n > 1 ? L + step * i : L + pw / 2, T + ph - ph * d.value / max]);
    if (n > 1) {
      svg.append(svgEl("polygon", {points: pts.map((q) => q.join(",")).join(" ") + " " + (L + pw) + "," + (T + ph) + " " + L + "," + (T + ph)}, "ch-area"));
      svg.append(svgEl("polyline", {points: pts.map((q) => q.join(",")).join(" ")}, "ch-line"));
    }
    pts.forEach((q, i) => svg.append(tip(svgEl("circle", {cx: q[0], cy: q[1], r: 3.5}, "ch-dot"), data[i])));
    const every = Math.ceil(n / 8);
    data.forEach((d, i) => {
      if ((n - 1 - i) % every === 0) label(pts[i][0], d.label);
    });
  }
  $("chart").replaceChildren(svg, tipEl);

  const total = data.reduce((sum, d) => sum + d.value, 0);
  const note = $("chart-note");
  if (chart.source === "or") {
    note.textContent = orError || (n ? t("For {n} days according to OpenRouter: {total}", { n, total: fmtVal(total) }) : t("OpenRouter has not returned data for the last 30 days yet."));
  } else {
    note.textContent = hist.length
            ? t("In the selected period: {total}", { total: fmtVal(total) })
            : t("The chart fills up as requests to the model are made. The history is stored on the server and is not lost on restart.");
  }
  $("rg-label").textContent = chart.rangeText;
}

document.querySelectorAll("[data-csrc]").forEach((b) => b.onclick = async () => {
  chart.source = b.dataset.csrc;
  document.querySelectorAll("[data-csrc]").forEach((x) => x.classList.toggle("active", x === b));
  if (chart.source === "or") await loadOrActivity();
  resetZoom(); drawChart();
});
document.querySelectorAll("[data-cm]").forEach((b) => b.onclick = () => {
  chart.mode = b.dataset.cm;
  document.querySelectorAll("[data-cm]").forEach((x) => x.classList.toggle("active", x === b));
  resetZoom(); drawChart();
});

document.querySelectorAll("[data-cmetric]").forEach((b) => b.onclick = () => {
  chart.metric = b.dataset.cmetric;
  document.querySelectorAll("[data-cmetric]").forEach((x) => x.classList.toggle("active", x === b));
  drawChart();
});
$("or-refresh").onclick = async () => {
  $("or-note").textContent = t("Loading…");
  await loadOrKey();
  if (chart.source === "or") { await loadOrActivity(); drawChart(); }
};
$("ch-clear").onclick = async () => {
  if (!confirm(t("Clear the chart history on the server? The token counter will not change."))) return;
  try { await api("POST", "/api/usage/history/clear"); hist = []; drawChart(); }
  catch (e) { $("chart-note").textContent = e.message; }
};

// ---- chart zoom ----
const PRESETS = {
  req: [[t("1 h"), HOUR], [t("6 h"), 6 * HOUR], [t("24 h"), DAY], [t("7 d"), 7 * DAY], [t("All"), 0]],
  bars: [[t("7 d"), 7 * DAY], [t("14 d"), 14 * DAY], [t("30 d"), 30 * DAY]],
};
const isReq = () => chart.source === "local" && chart.mode === "req";
function syncRange() {
  $("rg-lo").value = chart.lo; $("rg-hi").value = chart.hi;
  $("rg-fill").style.left = chart.lo + "%";
  $("rg-fill").style.right = (100 - chart.hi) + "%";
}
function renderPresets() {
  const list = isReq() ? PRESETS.req : PRESETS.bars;
  $("zoom-presets").replaceChildren(...list.map(([name, ms]) => {
    const b = el("button", "tab" + (chart.span === ms ? " active" : ""), name);
    b.type = "button";
    b.onclick = () => { chart.span = ms; chart.lo = 0; chart.hi = 100; syncRange(); renderPresets(); drawChart(); };
    return b;
  }));
}
function resetZoom() {
  chart.span = isReq() ? DAY : (chart.source === "or" ? 30 * DAY : 14 * DAY);
  chart.lo = 0; chart.hi = 100;
  syncRange(); renderPresets();
}
function onRange(which) {
  let lo = +$("rg-lo").value, hi = +$("rg-hi").value;
  if (which === "lo") lo = Math.min(lo, hi - 2); else hi = Math.max(hi, lo + 2);
  chart.lo = lo; chart.hi = hi; syncRange(); drawChart();
}
$("rg-lo").oninput = () => onRange("lo");
$("rg-hi").oninput = () => onRange("hi");
$("zoom-reset").onclick = () => { resetZoom(); drawChart(); };
$("chart").addEventListener("wheel", (e) => {
  e.preventDefault();
  const box = $("chart").getBoundingClientRect();
  const f = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
  const w = chart.hi - chart.lo;
  const nw = Math.min(100, Math.max(4, w * (e.deltaY < 0 ? 0.8 : 1.25)));
  const lo = Math.max(0, Math.min(100 - nw, chart.lo + (w - nw) * f));
  chart.lo = lo; chart.hi = lo + nw;
  syncRange(); drawChart();
}, { passive: false });
resetZoom();

// ---------- appearance themes ----------
// palettes: [name, light, dark]; each: [id, color1, color2, accent]
const PALETTES = [
  [t("Auto"), ["auto", "#f5f6f8", "#14161a", "#3b6cf6"], null],
  [t("Main"), ["light", "#f5f6f8", "#ffffff", "#3b6cf6"], ["dark", "#14161a", "#1e2127", "#6b93ff"]],
  [t("Sand"), ["sand", "#f6f1e9", "#fffdf9", "#c2562b"], ["sand-dark", "#1c1814", "#25201a", "#e0794a"]],
  [t("Ocean"), ["ocean", "#eef5f8", "#ffffff", "#0e8aa8"], ["ocean-dark", "#0b1a20", "#11262e", "#2bb5d1"]],
  [t("Cream"), ["cream", "#faf9f5", "#ffffff", "#c96442"], ["cream-dark", "#1f1d1a", "#292623", "#d9795a"]],
  ["Apple", ["apple", "#f5f5f7", "#ffffff", "#0071e3"], ["apple-dark", "#1c1c1e", "#2c2c2e", "#0a84ff"]],
  [t("Paper"), ["paper", "#ffffff", "#e8e8e8", "#111111"], ["paper-dark", "#0e0e0e", "#262626", "#ebebeb"]],
  [t("Coffee"), ["coffee", "#f3ece6", "#fffaf6", "#8b5a3c"], ["coffee-dark", "#1d1612", "#271e18", "#c98a5e"]],
  ["Studio", ["studio", "#ffffff", "#eceef0", "#23272e", "#1668d6"], ["studio-dark", "#16181d", "#262a31", "#e9ecef", "#5c9dff"]],
];
// styles: [id, name, description]
const STYLES = [
  ["apple", "Apple", t("soft rounded corners, pill buttons")], ["studio", "Studio", t("strict straight shapes")],
];

function markPressed() {
  const d = document.documentElement;
  document.querySelectorAll("[data-kind]").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.id === (b.dataset.kind === "style" ? d.dataset.style : d.dataset.theme))));
}
function applyTheme(id) {
  document.documentElement.dataset.theme = id;
  try { localStorage.setItem("theme", id); } catch (e) {}
  applyLayout(); markPressed();
}
function applyStyle(id) {
  document.documentElement.dataset.style = id;
  try { localStorage.setItem("style", id); } catch (e) {}
  applyLayout(); markPressed();
}

// ---------- custom dropdown lists ----------
let ddClose = null;   // close the open list
document.addEventListener("mousedown", (e) => {
  if (ddClose && !e.target.closest(".dd-menu, .dd")) ddClose();
});
window.addEventListener("resize", () => ddClose && ddClose());
window.addEventListener("scroll", (e) => {
  if (ddClose && !(e.target.closest && e.target.closest(".dd-menu"))) ddClose();
}, true);

function enhanceSelect(sel) {
  if (sel.dataset.dd) return;
  sel.dataset.dd = "1";
  const wrap = el("div", "dd");
  const btn = el("div", "dd-btn");
  btn.tabIndex = 0; btn.setAttribute("role", "combobox");
  const label = el("span");
  btn.append(label); wrap.append(btn);
  sel.classList.add("dd-native");
  sel.after(wrap);

  let menu = null, act = -1;
  const update = () => {
    const o = sel.options[sel.selectedIndex];
    label.textContent = o ? o.text : "";
    wrap.classList.toggle("disabled", sel.disabled);
  };
  const close = () => {
    if (menu) { menu.remove(); menu = null; }
    wrap.classList.remove("open");
    if (ddClose === close) ddClose = null;
  };
  const choose = (i) => {
    if (i < 0 || i >= sel.options.length) return;
    if (sel.selectedIndex !== i) {
      sel.selectedIndex = i;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }
    update(); close(); btn.focus();
  };
  const mark = () => {
    [...menu.children].forEach((c, i) => c.classList.toggle("act", i === act));
    const a = menu.children[act]; if (a) a.scrollIntoView({ block: "nearest" });
  };
  const open = () => {
    if (sel.disabled) return;
    if (ddClose) ddClose();
    menu = el("div", "dd-menu");
    [...sel.options].forEach((o, i) => {
      const item = el("div", "dd-opt" + (i === sel.selectedIndex ? " sel" : ""), o.text);
      item.onmousedown = (e) => e.preventDefault();
      item.onclick = () => choose(i);
      item.onmousemove = () => { act = i; mark(); };
      menu.append(item);
    });
    document.body.append(menu);
    const r = btn.getBoundingClientRect();
    menu.style.minWidth = r.width + "px";
    menu.style.left = Math.min(r.left, innerWidth - menu.offsetWidth - 8) + "px";
    const below = innerHeight - r.bottom, h = menu.offsetHeight;
    menu.style.top = (below < h + 12 && r.top > below ? r.top - h - 4 : r.bottom + 4) + "px";
    wrap.classList.add("open");
    act = sel.selectedIndex; mark();
    ddClose = close;
  };

  btn.onclick = () => (menu ? close() : open());
  btn.addEventListener("keydown", (e) => {
    const k = e.key;
    if (!menu) {
      if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(k)) { e.preventDefault(); open(); }
      return;
    }
    if (k === "ArrowDown") { e.preventDefault(); act = Math.min(sel.options.length - 1, act + 1); mark(); }
    else if (k === "ArrowUp") { e.preventDefault(); act = Math.max(0, act - 1); mark(); }
    else if (k === "Enter" || k === " ") { e.preventDefault(); choose(act); }
    else if (k === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (k === "Tab") close();
  });

  // the value is changed from code (select.value = ...): the label must update
  const d = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  Object.defineProperty(sel, "value", {
    get() { return d.get.call(this); },
    set(v) { d.set.call(this, v); update(); },
  });
  new MutationObserver(update).observe(sel, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
  update();
}
document.querySelectorAll("select").forEach(enhanceSelect);
// lists that the page creates later (reports, quality check, settings) get the same look by themselves
new MutationObserver((list) => {
  for (const m of list) for (const n of m.addedNodes) {
    if (n.nodeType !== 1) continue;
    if (n.tagName === "SELECT") enhanceSelect(n);
    else if (n.querySelectorAll) n.querySelectorAll("select").forEach(enhanceSelect);
  }
}).observe(document.body, { childList: true, subtree: true });

function renderThemePicker() {
  const save = async (obj) => { try { await api("POST", "/api/settings", obj); } catch (e) { /* already works locally */ } };
  const palCard = (pal, name) => {
    const id = pal[0];
    const btn = el("button", "opt-btn pal-card"); btn.type = "button"; btn.dataset.id = id; btn.dataset.kind = "palette"; btn.title = name;
    const prev = el("span", "pal-prev"); prev.style.background = pal[1];
    const bar = el("i", "bar"); bar.style.background = pal[2] || pal[1];
    const dots = el("span", "pal-dots");
    for (const c of pal.slice(3)) { const i = el("i"); i.style.background = c; dots.append(i); }
    prev.append(bar, dots);
    btn.append(prev, el("span", "pal-label", name));
    btn.onclick = () => { applyTheme(id); save({ THEME: id }); };
    return btn;
  };
  const grid = (cards) => { const g = el("div", "pal-grid"); g.append(...cards); return g; };
  const auto = PALETTES.find((p) => !p[2]), pairs = PALETTES.filter((p) => p[2]);
  $("palette-table").replaceChildren(
    el("div", "pal-group", t("Same as system")), grid([palCard(auto[1], t("Auto: day and night"))]),
    el("div", "pal-group", t("Light")), grid(pairs.map(([name, light]) => palCard(light, name))),
    el("div", "pal-group", t("Dark")), grid(pairs.map(([name, , dark]) => palCard(dark, name))));
  for (const [id, name, hint] of STYLES) {
    const btn = el("button", "opt-btn", name);
    btn.type = "button"; btn.dataset.id = id; btn.dataset.kind = "style"; btn.title = hint;
    btn.onclick = () => { applyStyle(id); save({ STYLE: id }); };
    $("opt-style").append(btn);
  }
  markPressed();
  // the server is the master: pull the saved colors and style from settings.json
  api("GET", "/api/settings").then((v) => {
    if (v.THEME && THEME_IDS.indexOf(v.THEME) >= 0) applyTheme(v.THEME);
    if (v.STYLE && STYLE_IDS.indexOf(v.STYLE) >= 0) applyStyle(v.STYLE);
  }).catch(() => {});
}

const LAYOUT_OPTS = [
  { key: "chatMode", srv: "CHAT", box: "opt-chat", def: "imessage", opts: [["imessage", "iMessage"], ["telegram", "Telegram"]] },
  { key: "fontMode", srv: "FONT", box: "opt-font", opts: [["auto", t("Same as style")], ["sans", t("Sans-serif")], ["serif", t("Serif")], ["mono", t("Mono")], ["rounded", t("Rounded")]] },
  { key: "densityMode", srv: "DENSITY", box: "opt-density", opts: [["auto", t("Standard")], ["compact", t("Compact")], ["comfy", t("Spacious")]] },
  { key: "radiusMode", srv: "RADIUS", box: "opt-radius", opts: [["auto", t("Same as style")], ["sharp", t("Sharp")], ["round", t("Round")]] },
  { key: "widthMode", srv: "WIDTH", box: "opt-width", opts: [["auto", t("Standard")], ["narrow", t("Narrow")], ["wide", t("Wide")]] },
];
function renderLayoutOpts() {
  const settings = api("GET", "/api/settings").catch(() => ({}));
  settings.then((v) => { if (v && v.MODEL) setModel(v.MODEL); });
  for (const g of LAYOUT_OPTS) {
    const box = $(g.box);
    const mark = (v) => box.querySelectorAll(".opt-btn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === v)));
    for (const [v, name] of g.opts) {
      const b = el("button", "opt-btn", name);
      b.type = "button"; b.dataset.v = v;
      b.onclick = async () => {
        try { localStorage.setItem(g.key, v); } catch (e) {}
        mark(v); applyLayout();
        try { await api("POST", "/api/settings", { [g.srv]: v }); } catch (e) { /* it already works locally*/ }
      };
      box.append(b);
    }
    const known = (v) => g.opts.some((o) => o[0] === v);
    let cur = ""; try { cur = localStorage.getItem(g.key) || ""; } catch (e) {}
    mark(known(cur) ? cur : (g.def ? document.documentElement.dataset.chat : "auto"));
    settings.then((v) => { if (v && known(v[g.srv])) { try { localStorage.setItem(g.key, v[g.srv]); } catch (e) {} mark(v[g.srv]); applyLayout(); } });
  }
}

const attached = [];          // data URLs of pictures (the "Chat" screen)
const attachedT = [];         // the same for the "Tickets" screen
const attachedA = [];         // the same for the "Assistant" chat
const onTicket = () => !$("view-ticket").classList.contains("hidden");
const onAssistant = () => !$("view-assistant").classList.contains("hidden");
const curImages = () => (onAssistant() ? attachedA : onTicket() ? attachedT : attached);
const imgErr = (m) => (onAssistant() ? asErr(m) : showError(m));   // the error where the user will see it
const MAX_IMAGES = 4;

async function addImage(file) {
  if (!file || !file.type.startsWith("image/")) return;
  const list = curImages();
  if (list.length >= MAX_IMAGES) { imgErr(t("No more than ") + MAX_IMAGES + t(" pictures.")); return; }
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);   // a transparent PNG will not turn black
    ctx.drawImage(bmp, 0, 0, c.width, c.height);
    list.push(c.toDataURL("image/jpeg", 0.85));
    renderThumbs();
  } catch (e) { imgErr(t("Could not read the picture.")); }
}

function renderThumbs() {
  for (const [id, list] of [["thumbs", attached], ["t-thumbs", attachedT], ["as-thumbs", attachedA]]) {
    $(id).replaceChildren(...list.map((src, i) => {
      const box = el("div", "thumb");
      const img = el("img"); img.src = src;
      const x = el("button", "", "✕"); x.type = "button";
      x.onclick = () => { list.splice(i, 1); renderThumbs(); };
      box.append(img, x);
      return box;
    }));
  }
}

$("attach").onclick = () => $("file").click();
// "Web search": the model searches the web for what is not in the knowledge base (phone settings etc.). The state is remembered
function webSearchOn() { return $("web-btn") ? $("web-btn").getAttribute("aria-pressed") === "true" : false; }
(function webToggle() {
  const b = $("web-btn"); if (!b) return;
  const show = (on) => { b.setAttribute("aria-pressed", on ? "true" : "false"); b.classList.toggle("on", on); };
  let on = false; try { on = localStorage.getItem("webSearch") === "1"; } catch (e) {}
  show(on);
  b.onclick = () => {
    on = !webSearchOn(); show(on);
    try { localStorage.setItem("webSearch", on ? "1" : "0"); } catch (e) {}
    toast(on ? t("Web search on: about $0.02 per answer") : t("Web search off"), { kind: on ? "ok" : "info" });
  };
})();
// "Thinking": the model first thinks the answer over (slower and more expensive). The state is remembered, like web search
function thinkOn() { return $("think-btn") ? $("think-btn").getAttribute("aria-pressed") === "true" : false; }
(function thinkToggle() {
  const b = $("think-btn"); if (!b) return;
  const show = (on) => { b.setAttribute("aria-pressed", on ? "true" : "false"); b.classList.toggle("on", on); };
  let on = false; try { on = localStorage.getItem("thinkMode") === "1"; } catch (e) {}
  show(on);
  b.onclick = () => {
    on = !thinkOn(); show(on);
    try { localStorage.setItem("thinkMode", on ? "1" : "0"); } catch (e) {}
    toast(on ? t("Thinking on: a more accurate answer, but slower and more expensive") : t("Thinking off"), { kind: on ? "ok" : "info" });
  };
})();
// Quick notes: they append a ready "// ..." to the field for the model (like your usual note)
const NOTE_CHIPS = [
  [t("Shorter"), t("answer briefly, 2-3 sentences")],
  [t("More empathy"), t("add warm sympathy for the client's situation")],
  [t("Just the point"), t("no steps or extra details, just the point")],
  [t("Rate the screenshot"), t("assess what is in the screenshot: fine, or what to change")],
  [t("Clarify the question"), t("ask the client one short clarifying question")],
];
(function noteChips() {
  const box = $("note-chips"); if (!box) return;
  box.replaceChildren(...NOTE_CHIPS.map(([label, text]) => {
    const b = el("button", "note-chip", label);
    b.type = "button"; b.title = t("Append a note: // ") + text;
    b.onclick = () => {
      const q = $("question"), cur = q.value.replace(/\s+$/, "");
      if (cur.includes("//" + text) || cur.includes("// " + text)) return;
      q.value = (cur ? cur + "\n" : "") + "//" + text;
      q.dispatchEvent(new Event("input", { bubbles: true }));
    };
    return b;
  }));
})();
$("t-attach").onclick = () => $("file").click();
$("as-attach").onclick = () => $("file").click();
$("file").onchange = async () => { for (const f of $("file").files) await addImage(f); $("file").value = ""; };
document.addEventListener("paste", (e) => {
  const files = [...e.clipboardData.items].filter((i) => i.type.startsWith("image/")).map((i) => i.getAsFile());
  const canPaste = (onAssistant() || onTicket() || !$("view-answer").classList.contains("hidden")) && !isOpen();
  if (files.length && canPaste) { e.preventDefault(); files.forEach(addImage); }
});
// ---- dragging pictures anywhere in the chat window ----
let dragDepth = 0;
const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
// accepted only on the "Chat" screen and when settings are not open
const canDrop = () => (!$("view-answer").classList.contains("hidden") || onTicket() || onAssistant()) && !isOpen();

document.addEventListener("dragenter", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth++;
  if (canDrop()) $("dropzone").classList.remove("hidden");
});
document.addEventListener("dragover", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();   // without this the browser would open the picture in a new tab
  e.dataTransfer.dropEffect = canDrop() ? "copy" : "none";
});
document.addEventListener("dragleave", (e) => {
  if (!hasFiles(e)) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) $("dropzone").classList.add("hidden");
});
document.addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth = 0;
  $("dropzone").classList.add("hidden");
  if (!canDrop()) return;
  const files = [...e.dataTransfer.files].filter((f) => f.type.startsWith("image/"));
  if (!files.length) { imgErr(t("This is not a picture. Drop a screenshot or photo (PNG, JPG).")); return; }
  files.forEach(addImage);
});
// ---------- tickets ----------
async function makeTicket() {
  const text = $("t-raw").value.trim();
  const images = attachedT.slice();
  if (!text && !images.length) return;
  $("t-error").classList.add("hidden");
  $("t-result").classList.add("hidden");
  $("t-go").disabled = true;
  $("t-go").innerHTML = t("<span class=\"spinner\"></span>Thinking…");
  try {
    const r = await api("POST", "/api/ticket", { text, images, project: $("t-project").value });
    $("t-bubble").textContent = text + (images.length ? (text ? "\n" : "") + I18N.t("📎 Screenshots: ") + images.length : "");
    $("t-shot-block").classList.toggle("hidden", !r.screenshot_text);
    $("t-shot-text").textContent = r.screenshot_text || "";
    attachedT.length = 0; renderThumbs();
    $("t-title").textContent = r.title;
    $("t-desc").textContent = r.description;
        const t = r.tokens || {};
    $("t-meta").textContent = I18N.t("in ") + fmt(t.prompt_tokens || 0) + I18N.t(" · out ") + fmt(t.completion_tokens || 0)
      + I18N.t(" · total ") + fmt((t.prompt_tokens || 0) + (t.completion_tokens || 0))
      + " · $" + Number(t.cost || 0).toFixed(5) + " · " + r.seconds + I18N.t(" s");
    $("t-result").classList.remove("hidden");
    if (r.usage) renderUsage(r.usage);
  } catch (e) {
    $("t-error").textContent = e.message;
    $("t-error").classList.remove("hidden");
  } finally {
    $("t-go").disabled = false;
    $("t-go").textContent = t("Generate");
  }
}
async function copyTicket(text) {
  const meta = $("t-meta"), old = meta.textContent;
  try { await navigator.clipboard.writeText(text); meta.textContent = t("Copied"); }
  catch (e) { meta.textContent = t("Could not copy"); }
  setTimeout(() => { meta.textContent = old; }, 1500);
}
$("t-go").onclick = makeTicket;
$("t-raw").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) makeTicket(); });
$("t-copy-title").onclick = () => copyTicket($("t-title").textContent);
$("t-copy-desc").onclick = () => copyTicket($("t-desc").textContent);
$("t-copy-all").onclick = () => copyTicket($("t-title").textContent + "\n\n" + $("t-desc").textContent);
// ---------- shared helpers for code blocks (Assistant) ----------
function inlineRender(node, text) {
  text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/).forEach((part) => {
    if (!part) return;
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) node.append(el("strong", "", part.slice(2, -2)));
    else if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) node.append(el("code", "", part.slice(1, -1)));
    else node.append(document.createTextNode(part));
  });
}
function codePre(code, cls) {                     // a code block with the same highlighting as in the editor
  const pre = el("pre", cls || "");
  for (const [c, t] of pyTokens(code)) pre.append(c ? el("span", "t-" + c, t) : document.createTextNode(t));
  return pre;
}
const PY_KW = new Set("and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield".split(" "));
const PY_CONST = new Set(["True", "False", "None"]);
const PY_BI = new Set("abs all any bool dict enumerate filter float input int isinstance len list map max min open print range reversed round set sorted str sum tuple type zip".split(" "));
const PY_RX = /(#[^\n]*)|((?:\b[rbfRBF]{1,2})?(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?))|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)|(@[\w.]+)/g;
function pyTokens(src) {
  const out = [];
  let last = 0, prev = "", m;
  PY_RX.lastIndex = 0;
  while ((m = PY_RX.exec(src))) {
    if (m.index > last) out.push(["", src.slice(last, m.index)]);
    let cls = "";
    if (m[1]) cls = "com";
    else if (m[2]) cls = "str";
    else if (m[3]) cls = "num";
    else if (m[5]) cls = "dec";
    else if (m[4]) {
      const w = m[4];
      if (prev === "def" || prev === "class") cls = "fn";
      else if (PY_KW.has(w)) cls = "kw";
      else if (PY_CONST.has(w)) cls = "num";
      else if (PY_BI.has(w)) cls = "bi";
      prev = w;
    }
    out.push([cls, m[0]]);
    last = m.index + m[0].length;
    if (!m[0].length) PY_RX.lastIndex++;
  }
  if (last < src.length) out.push(["", src.slice(last)]);
  return out;
}
function fitStick() {
  const h = document.querySelector("header"), cs = getComputedStyle(h);
  const top = (cs.position === "sticky" || cs.position === "fixed") && h.offsetWidth > innerWidth * 0.6 ? h.offsetHeight : 0;
  document.documentElement.style.setProperty("--stick-top", top + "px");
}
new MutationObserver(fitStick).observe(document.documentElement, { attributes: true, attributeFilter: ["data-style", "data-nav", "data-theme", "data-density", "data-font"] });
window.addEventListener("resize", fitStick);
if (window.ResizeObserver) new ResizeObserver(fitStick).observe(document.querySelector("header"));
// ===================== settings panes: ratings, report, quality check, backups =====================
const fmtWhen = (t) => new Date(t * 1000).toLocaleString(uiLocale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const kb = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + t(" MB") : Math.max(1, Math.round(n / 1024)) + t(" KB"));
function psec(title, hint) {
  const box = el("div", "psec"); box.append(el("div", "psec-title", title));
  if (hint) box.append(el("div", "psec-hint", hint));
  return box;
}
function pbtn(text, icon, onclick, cls) {
  const b = el("button", cls || "", text); b.type = "button"; if (icon) b.dataset.ic = icon; b.onclick = onclick; return b;
}
const scoreColor = (n) => "hsl(" + ((n - 1) / 9) * 125 + " 60% 52%)";

// ---------- Rules and ratings ----------
const SCOPE = { all: t("all"), chat: t("chat"), email: t("emails"), nestly: "Nestly", apps: t("apps") };
async function loadLikedNote() {
  try {
    const d = await api("GET", "/api/feedback?days=30");
    $("f-liked").textContent = t("Besides the examples from these files, the model also gets your liked answers (now {n}). Their list and excluding unneeded ones: \"Rules and ratings\".", { n: d.stats.examples });
  } catch (e) { $("f-liked").textContent = ""; }
}
// A rule by hand: you write in your own words (Russian is fine), choose where it applies. It is stored in English, translated automatically.
function ruleForm(o) {
  const box = el("div", "rule-form");
  const ta = el("textarea"); ta.rows = 3; ta.value = o.text || ""; ta.placeholder = t("For example: if a device does not connect to Wi-Fi, first ask to check that the network is 2.4 GHz, and only then suggest a reset");
  const grp = el("select"), mode = el("select");
  for (const [v, t] of [["all", I18N.t("All projects")], ["nestly", "Nestly"], ["apps", I18N.t("Apps")]]) grp.add(new Option(t, v));
  for (const [v, t] of [["all", I18N.t("Chat and emails")], ["chat", I18N.t("Chat only")], ["email", I18N.t("Emails only")]]) mode.add(new Option(t, v));
  grp.value = o.group || "all"; mode.value = o.mode || "all";
  const row = el("div", "rule-form-row"), err = el("div", "fb-res warn hidden");   // the error is visible right in the form (notifications under the window are hidden)
  const add = pbtn(t("Add rule"), "check", async () => {
    add.disabled = true; add.textContent = t("Adding…"); err.classList.add("hidden");
    try {
      const r = await api("POST", "/api/feedback/rule", { text: ta.value, group: grp.value, mode: mode.value, item: o.item || "" });
      if (r.usage) renderUsage(r.usage);
      toast(t("Rule added"), { kind: "ok", target: { settings: "feedback" } });
      if (o.done) o.done(r.rule);
    } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); add.disabled = false; add.textContent = t("Add rule"); }
  }, "primary");
  row.append(el("span", "muted", t("Applies to:")), grp, mode, add);
  box.append(ta, row, err, el("div", "muted", t("You can write in Russian and at length: the site itself shortens a long remark to a short rule and translates it into English (one cheap request). It will go into every following answer.")));
  return box;
}
const fbFilter = { project: "", range: "all" };     // what is selected in the ratings: project and likes or dislikes
const FB_RANGES = [["all", "Any"], ["like", "Liked"], ["dislike", "Disliked"]];
const fbIn = (range) => (r) => range === "all" || r.like === (range === "like");
function openListModal(title, sub, fill) {
  $("lm-title").textContent = title; $("lm-sub").textContent = sub || "";
  const tools = $("lm-tools"), list = $("lm-list");
  tools.replaceChildren(); list.replaceChildren();
  fill(tools, list);
  $("list-modal").classList.remove("hidden");
}
function closeListModal() { $("list-modal").classList.add("hidden"); }
$("lm-close").onclick = closeListModal;
$("list-modal").addEventListener("mousedown", (e) => { if (e.target === $("list-modal")) closeListModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("list-modal").classList.contains("hidden")) { e.stopPropagation(); closeListModal(); } }, true);
async function loadFeedbackPane() {
  // the page is built separately and replaced as a whole: the scroll and the position on the page are not reset when clicking the chart and projects
  const host = $("fb-body"), scroller = $("m-scroll"), keep = scroller.scrollTop, body = el("div");
  let d;
  try { d = await api("GET", "/api/feedback"); } catch (e) { host.replaceChildren(el("div", "notice err", e.message)); return; }

  // suggested rules (if automatic adding is off)
  if (d.stats.pending.length) {
    const sec = psec(t("Suggested rules"), t("Automatic adding is off: decide what to add."));
    for (const it of d.stats.pending) {
      const row = el("div", "prow"), txt = el("div", "prow-main");
      txt.append(el("div", "prow-title", it.rule), el("div", "prow-sub", t("Your remark: ") + it.comment));
      row.append(txt, pbtn(t("Add"), "check", async () => { await api("POST", "/api/feedback/" + it.id + "/approve", {}); toast(t("Rule added"), { kind: "ok" }); loadFeedbackPane(); }, "primary"),
                 pbtn(t("Reject"), "x", async () => { await api("POST", "/api/feedback/" + it.id + "/reject", {}); loadFeedbackPane(); }));
      sec.append(row);
    }
    body.append(sec);
  }

  // learned rules: 5 per page, the rest in the "View all" window
  const rules = psec(t("Learned rules"), t("They go into every request to the model. Edit and delete freely; the hard limits always take priority."));
  if (!d.rules.length) rules.append(el("div", "pempty", t("No rules yet. Rate an answer with the \"Rate\" button and write what to improve: a general remark becomes a rule.")));
  const ruleRow = (r) => {
    const row = el("div", "prow"), main = el("div", "prow-main"), tags = el("div", "prow-tags");
    tags.append(el("span", "pm-badge", SCOPE[r.group] || r.group), el("span", "pm-badge", SCOPE[r.mode] || r.mode));
    for (const p of r.projects || []) tags.append(el("span", "pm-badge gold", p));      // the rule is limited to these projects
    if (r.date) tags.append(el("span", "muted", r.date));
    const text = el("div", "prow-title", r.text);
    main.append(tags, text);
    const edit = pbtn(t("Edit"), "pencil", () => {
      const ta = el("textarea"); ta.rows = 2; ta.value = r.text; text.replaceChildren(ta); ta.focus();
      edit.textContent = t("Save"); edit.className = "primary";
      edit.onclick = async () => { try { await api("PUT", "/api/feedback/rule/" + r.id, { text: ta.value }); toast(t("Rule saved"), { kind: "ok", target: { settings: "feedback" } }); closeListModal(); loadFeedbackPane(); } catch (e) { toast(e.message, { kind: "warn" }); } };
    });
    row.append(main, edit, pbtn(t("Delete"), "trash", async () => { if (!confirm(t("Delete the rule?"))) return; await api("DELETE", "/api/feedback/rule/" + r.id); closeListModal(); loadFeedbackPane(); }, "danger"));
    return row;
  };
  const FB_LIMIT = 5;
  for (const r of d.rules.slice(0, FB_LIMIT)) rules.append(ruleRow(r));
  if (d.rules.length > FB_LIMIT) rules.append(pbtn(t("View all rules (") + d.rules.length + ")", "list", () => {
    openListModal(t("Learned rules"), d.rules.length + t(" items. Edit and delete freely."), (tools, list) => {
      const q = el("input"); q.type = "search"; q.placeholder = t("Search rules"); tools.append(q);
      const draw = () => { const t = q.value.trim().toLowerCase(); list.replaceChildren(...d.rules.filter((r) => !t || r.text.toLowerCase().includes(t)).map(ruleRow)); };
      q.oninput = draw; draw();
    });
  }, "more-btn"));
  rules.append(pbtn(t("Add a rule by hand"), "plus", () => {
    openListModal(t("New rule"), t("Your own rule for the model. It applies to every following answer."), (tools, list) => {
      list.append(ruleForm({ done: () => { closeListModal(); loadFeedbackPane(); } }));
    });
  }, "more-btn"));
  body.append(rules);
  { const ac = card("shield", t("Rules check"), t("The site itself finds contradictions between rules and the rule files, duplicates, rules in the wrong group and mismatches with the knowledge base. You can delete everything found at once or one by one.")); const abtn = pbtn(t("Check rules"), "check", () => auditModal(), "up-btn"); const w = el("div", "sc-ctl"); w.append(abtn); ac.querySelector(".sc-body").append(w); body.append(ac); }
  await loadEditsSection(body);

  // ratings: projects are clickable, the list is cut to 5 with a "View more" button
  const st = d.stats, stats = psec(t("Ratings for 30 days"));
  if (!st.count) stats.append(el("div", "pempty", t("No ratings yet. A rating without text is saved too: it goes into the statistics, and a liked answer becomes a style sample.")));
  else {
    const F = fbFilter;
    const all = st.rows || [];
    const byProject = (rows) => (F.project ? rows.filter((r) => (r.project || "—") === F.project) : rows);
    const scoped = byProject(all), likes = scoped.filter((r) => r.like).length, dislikes = scoped.length - likes;
    const top = el("div", "fb-top");
    const total = (icon, cls, n, label) => {
      const box = el("div", "fb-total " + cls), num = el("b", "", String(n)); num.dataset.ic = icon;
      box.append(num, el("span", "muted", label)); return box;
    };
    const share = el("div", "fb-share"), part = el("i"); part.style.width = (scoped.length ? (100 * likes) / scoped.length : 0) + "%"; share.append(part);
    share.title = t("Likes: {n} of {total}", { n: likes, total: scoped.length });
    top.append(total("thumbs-up", "like", likes, t("liked")), total("thumbs-down", "dislike", dislikes, t("disliked")), share); stats.append(top);
    // projects: a click selects the project, and the numbers and the list are calculated for it
    if (st.by_project.length > 1 || F.project) {
      const pr = el("div", "fb-chips");
      const chip = (label, value, sub) => {
        const b = el("button", "fb-chip" + ((F.project || "") === value ? " on" : ""), label); b.type = "button";
        b.append(el("span", "", sub)); b.onclick = () => { F.project = value; loadFeedbackPane(); };
        return b;
      };
      pr.append(chip(t("All projects"), "", st.likes + " / " + st.dislikes));
      for (const p of st.by_project) pr.append(chip(p.project, p.project, p.likes + " / " + p.dislikes));
      stats.append(pr);
    }
    // quick choice: all, likes, dislikes
    const seg = el("div", "fb-seg");
    for (const [k, label] of FB_RANGES) {
      const b = el("button", F.range === k ? "on" : "", t(label)); b.type = "button";
      b.onclick = () => { F.range = k; loadFeedbackPane(); }; seg.append(b);
    }
    stats.append(seg);
    stats.append(el("div", "psec-hint", t("Liked answers (now {n}) are mixed into the model's context as samples of a good answer, no remark is needed for that. An unneeded sample can be excluded with the button in the row.", { n: st.examples })));

    const rowsNow = scoped.filter(fbIn(F.range));
    const ratingRow = (it) => {
      const row = el("div", "prow"), main = el("div", "prow-main");
      const chip = el("span", "fb-thumb " + (it.like ? "like" : "dislike")); chip.dataset.ic = it.like ? "thumbs-up" : "thumbs-down";
      chip.title = it.like ? t("Liked") : t("Disliked"); chip.setAttribute("role", "img"); chip.setAttribute("aria-label", chip.title);
      const sub = (it.topic ? topicTitle(it.topic) + " · " : "") + (it.project || "—") + " · " + fmtWhen(it.t) + (it.status === "rule_added" ? t(" · became a rule") : "");
      main.append(el("div", "prow-title" + (it.comment ? "" : " muted"), it.comment || t("(no remark)")), el("div", "prow-sub", sub));
      row.append(chip, main);
      if (it.like) {
        const b = pbtn(it.example ? t("Style sample ✓") : t("Not a sample"), "", async () => {
          try { const r = await api("POST", "/api/feedback/" + it.id + "/example", { on: !it.example }); it.example = r.example; b.textContent = it.example ? t("Style sample ✓") : t("Not a sample"); b.classList.toggle("off", !it.example); }
          catch (e) { toast(e.message, { kind: "warn" }); }
        }, "ex-btn" + (it.example ? "" : " off"));
        b.title = it.example ? t("This answer is shown to the model as a sample. Click to exclude it") : t("The answer is excluded from the samples. Click to bring it back");
        row.append(b);
      }
      return row;
    };
    if (!rowsNow.length) stats.append(el("div", "pempty", t("No ratings match the selected conditions.")));
    for (const it of rowsNow.slice(0, FB_LIMIT)) stats.append(ratingRow(it));
    if (rowsNow.length > FB_LIMIT) stats.append(pbtn(t("View more (") + (rowsNow.length - FB_LIMIT) + ")", "list", () => {
      openListModal(t("Ratings"), rowsNow.length + t(" items match the selected conditions"), (tools, list) => {
        const r = { range: "all" };
        const seg2 = el("div", "fb-seg");
        const draw = () => {
          seg2.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.k === r.range));
          list.replaceChildren(...rowsNow.filter(fbIn(r.range)).map(ratingRow));
        };
        for (const [k, label] of FB_RANGES) { const b = el("button", "", t(label)); b.type = "button"; b.dataset.k = k; b.onclick = () => { r.range = k; draw(); }; seg2.append(b); }
        tools.append(seg2); draw();
      });
    }, "more-btn"));
  }
  body.append(stats);
  host.replaceChildren(...body.childNodes);
  scroller.scrollTop = keep;
}


// ---------- Updating the program from an archive ----------
// You choose a zip with the update: the site shows what will change and installs only on the button. The data/, rules/, kb/ folders are not touched by the update.
let upPending = null;
async function upCall(path, body, file) {
  const opt = { method: "POST" };
  if (file) { const f = new FormData(); f.append("file", file); opt.body = f; }
  else { opt.headers = { "Content-Type": "application/json" }; opt.body = JSON.stringify(body || {}); }
  const r = await fetch(path, opt);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || t("Error ") + r.status);
  return d;
}
function upWaitRestart(text) {
  const box = el("div", "up-wait"); box.append(el("div", "spinner"), el("b", "", text), el("span", "muted", t("The page will refresh itself when the site is back.")));
  document.body.append(box);
  const t0 = Date.now();
  const poll = async () => {
    try { const r = await fetch("/api/status", { cache: "no-store" }); if (r.ok && Date.now() - t0 > 2500) { location.reload(); return; } } catch (e) { /* the site is still restarting*/ }
    if (Date.now() - t0 > 60000) { box.replaceChildren(el("b", "", t("The site did not come back within a minute.")), el("span", "muted", t("Start it manually (python app.py): the update is already installed."))); return; }
    setTimeout(poll, 900);
  };
  setTimeout(poll, 1500);
}
async function loadUpdatePane() {
  const body = $("up-body");
  let st;
  try { st = await api("GET", "/api/update/state"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const configured = !!(st.repo && st.token_set);

  // 1. version
  const ver = card("layers", t("Installed version"), st.version + (st.applied ? t(" · installed ") + fmtWhen(st.applied) : "") + (st.commit ? t(" · commit ") + st.commit : ""));
  if (st.notes) ver.querySelector(".sc-body").append(el("div", "up-notes", st.notes));

  // 2. what is available now (filled in automatically on opening)
  const result = el("div", "up-result");
  const avail = card("download", t("Available update"), configured ? t("The site itself looks into the repository. When there is a new version, the list of files that will change will appear here.") : t("Enter the repository and the key below, and the site will find updates by itself."), result);
  const checkBtn = pbtn(t("Check for update"), "refresh", () => runCheck(), "up-btn");
  if (configured) avail.querySelector(".sc-ctl").prepend(checkBtn);
  else avail.querySelector(".sc-ctl").classList.add("hidden");

  async function runCheck() {
    if (!configured) return;
    checkBtn.disabled = true; checkBtn.textContent = t("Checking…");
    result.replaceChildren(el("div", "muted", t("Looking at what is in the repository…")));
    try {
      const c = await upCall("/api/update/check", {});
      if (!c.available) result.replaceChildren(el("div", "up-sum ok", t("✓ You have the latest version")), el("div", "muted", t("Last change in the repository: \"") + c.message + t("\" (commit ") + c.sha + ")."));
      else { result.replaceChildren(el("div", "muted", t("A new version found \"") + c.message + t("\". Comparing with your files…"))); showPlan(await upCall("/api/update/inspect", { remote: true })); }
    } catch (x) { result.replaceChildren(el("div", "fb-res warn", x.message)); }
    checkBtn.disabled = false; checkBtn.textContent = t("Check for update");
  }
  function showPlan(plan) {
    const n = plan.files.length;
    const out = [el("div", "up-sum", n ? t("Files to be updated: ") + n + (plan.same ? t(" (another ") + plan.same + t(" unchanged)") : "") : t("✓ All files are already up to date"))];
    if (plan.version) out.push(el("div", "muted", t("Version ") + plan.version + (plan.remote ? t(" · commit ") + plan.remote.sha : "")));
    if (plan.notes) out.push(el("div", "up-notes", plan.notes));
    if (n) {
      const list = el("div", "up-files");
      for (const f of plan.files) { const r = el("div", "up-file"); r.append(el("span", "pm-badge " + (f.status === "new" ? "ok" : ""), f.status === "new" ? t("new") : t("changed")), el("code", "", f.path), f.note ? el("span", "muted", f.note) : document.createTextNode("")); list.append(r); }
      const files = el("details", "up-more"); files.append(el("summary", "", t("Which files will change (") + n + ")"), list);
      const go = pbtn(t("Install and restart the site"), "download", async () => {
        if (!confirm(t("Install the update? The old files will be saved to the backups folder, and the site will restart for a few seconds."))) return;
        go.disabled = true; go.textContent = t("Installing…");
        try { const r = await upCall("/api/update/apply", { token: plan.token }); upWaitRestart(t("Update installed (files: ") + r.applied + t("). The site is restarting…")); }
        catch (e) { result.append(el("div", "fb-res warn", e.message)); go.disabled = false; go.textContent = t("Install and restart the site"); }
      }, "primary up-btn");
      out.splice(1, 0, go); out.push(files);
    }
    result.replaceChildren(...out);
  }

  // 3. GitHub setup
  const form = el("div", "up-form");
  const field = (label, input) => { const w = el("label", "up-field"); w.append(el("span", "up-label", label), input); return w; };
  const mk = (type, value, ph) => { const i = el("input", "up-input"); i.type = type; i.value = value || ""; i.placeholder = ph || ""; i.autocomplete = "off"; i.spellcheck = false; return i; };
  const repoIn = mk("text", st.repo, t("NAME/REPO, for example 1kdev/AI-Support")), branchIn = mk("text", st.branch || "main", "main");
  const tokIn = mk("password", "", st.token_set ? t("The key is saved. To replace it, paste a new one") : "github_pat_…");
  const saveBtn = pbtn(t("Save"), "check", async () => {
    saveBtn.disabled = true;
    try { await upCall("/api/update/config", { repo: repoIn.value.trim(), branch: branchIn.value.trim(), token: tokIn.value }); toast(t("Update settings saved"), { kind: "ok" }); loadUpdatePane(); }
    catch (e) { toast(e.message, { kind: "warn" }); saveBtn.disabled = false; }
  }, "primary up-btn");
  const actions = el("div", "up-actions"); actions.append(saveBtn);
  form.append(field(t("Repository"), repoIn), field(t("Branch"), branchIn), field(t("GitHub access key"), tokIn), actions);
  const gh = card("key", t("Update source: GitHub"), t("The private repository the updates come from. The key is needed only for reading: it is kept in the .env file on this computer and is not sent anywhere."), form);

  // 4. automatic installation
  const autoLab = el("label", "switch"), autoIn = el("input"); autoIn.type = "checkbox"; autoIn.checked = !!st.auto;
  autoIn.onchange = async () => { try { await upCall("/api/update/config", { repo: repoIn.value.trim(), branch: branchIn.value.trim(), auto: autoIn.checked }); toast(autoIn.checked ? t("New versions will be installed automatically") : t("Auto-install is off"), { kind: "ok" }); } catch (e) { autoIn.checked = !autoIn.checked; toast(e.message, { kind: "warn" }); } };
  autoLab.append(autoIn, el("span", "switch-knob"));
  const auto = card("refresh", t("Install updates automatically"), t("When a new version appears in the repository, the site downloads and installs it itself and restarts (for 2-3 seconds). Off: you get a notification and install it with the button."), autoLab, true);

  // 5. from a file
  const drop = el("label", "up-drop"), inp = el("input"); inp.type = "file"; inp.accept = ".zip,application/zip"; inp.hidden = true;
  drop.append(el("b", "", t("Choose an update file (.zip)")), el("span", "muted", t("or drop it here")), inp);
  const run = async (file) => {
    if (!file) return;
    result.replaceChildren(el("div", "muted", t("Checking ") + file.name + "…"));
    avail.scrollIntoView({ block: "nearest" });
    try { showPlan(await upCall("/api/update/inspect", null, file)); } catch (e) { result.replaceChildren(el("div", "fb-res warn", e.message)); }
  };
  inp.onchange = () => run(inp.files[0]);
  for (const ev of ["dragenter", "dragover"]) drop.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.add("over"); });
  for (const ev of ["dragleave", "drop"]) drop.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.remove("over"); });
  drop.addEventListener("drop", (e) => run(e.dataTransfer.files[0]));
  const file = card("upload", t("Install from a file"), t("If the update came as an archive (zip), drop it here. First the site shows what will change, and installs nothing without your confirmation."), drop);

  // 6. rollback
  const back = card("undo", t("Rollback"), st.backups.length ? t("The old files are saved before every update. If something goes wrong, bring back the previous version.") : t("No backups yet: they will appear after the first update."));
  if (st.backups.length) {
    const rb = pbtn(t("Roll back to the version from ") + fmtWhen(st.backups[0].t), "undo", async () => {
      if (!confirm(t("Return the program files to the state before the last update? The site will restart."))) return;
      try { const r = await upCall("/api/update/rollback", {}); upWaitRestart(t("Rollback done (files: ") + r.restored + t("). The site is restarting…")); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "danger up-btn");
    const w = el("div", "sc-ctl"); w.append(rb); back.querySelector(".sc-body").append(w);
  }

  // 7. sending rules and ratings for review
  const rvRes = el("div", "up-result");
  const rv = card("upload", t("Send rules and ratings for review"), t("One click: the model rules, your ratings and remarks, answer edits and saved answers go into the review/ folder of the repository. Emails, phones and numbers in the texts are hidden. This needs a GitHub key with write access."), rvRes);
  const rvSend = pbtn(t("Send for review"), "upload", async () => {
    rvSend.disabled = true; rvRes.replaceChildren(el("div", "muted", t("Sending…")));
    try { const r = await upCall("/api/review/upload", {}); rvRes.replaceChildren(el("div", "fb-res ok", t("Sent: ") + r.path + " (" + Math.round(r.size / 1024) + t(" KB), commit ") + r.commit + t(". Now tell me what you uploaded."))); }
    catch (e) { rvRes.replaceChildren(el("div", "fb-res warn", e.message)); }
    rvSend.disabled = false;
  }, "up-btn");
  const rvSave = el("a", "btn-link", t("Download as a file")); rvSave.href = "/api/review/download"; rvSave.setAttribute("download", "ai-support-review.json");
  const rvGet = pbtn(t("Apply optimized rules"), "check", async () => {
    if (!confirm(t("Replace the rule files with the optimized ones from the repository? The old ones will be kept in backups/."))) return;
    rvGet.disabled = true; rvRes.replaceChildren(el("div", "muted", t("Downloading rules…")));
    try { const r = await upCall("/api/review/apply", {}); rvRes.replaceChildren(el("div", "fb-res ok", t("Applied: ") + r.files.join(", ") + t(". Old files: backups/") + r.backup + t(". Works at once, no restart needed."))); }
    catch (e) { rvRes.replaceChildren(el("div", "fb-res warn", e.message)); }
    rvGet.disabled = false;
  }, "up-btn");
  const rvCtl = rv.querySelector(".sc-ctl");
  if (rvCtl) { rvCtl.classList.add("rv-ctl"); rvCtl.prepend(rvSend, rvSave, rvGet); } else rv.querySelector(".sc-body").append(rvSend, rvSave, rvGet);

  const extra = el("details", "up-more"); extra.append(el("summary", "", t("More: update source, install from a file, send for review")), gh, file, rv);
  extra.open = !configured;                   // no key yet: the setup is visible at once
  body.append(avail, ver, auto, back, extra);
  if (configured) runCheck();                 // when the section opens we check at once: nothing to press
}

// ---------- Compact lists: one line per record, details on click ----------
function foldRow(title, sub, tags, fill, group) {
  const d = document.createElement("details"); d.className = "fold"; if (group) d.name = group;       // one record of a group is open at a time
  const h = document.createElement("summary"), t = el("div", "fold-text");
  t.append(el("div", "fold-title", title), el("div", "prow-sub", sub)); h.append(t, ...(tags || []));
  const body = el("div", "fold-body"); let done = false;
  d.ontoggle = () => { if (d.open && !done) { done = true; fill(body, h, d); } };
  d.append(h, body); return d;
}
function shortList(items, make, first = 5) {
  const box = el("div", "fold-list"); let shown = 0;
  const more = pbtn("", "chevron-down", () => add(10), "ed-more");
  const add = (n) => {
    for (const it of items.slice(shown, shown + n)) box.insertBefore(make(it), more);
    shown = Math.min(items.length, shown + n);
    more.textContent = t("Show more (") + (items.length - shown) + ")"; more.classList.toggle("hidden", shown >= items.length);
  };
  box.append(more); add(first); return box;
}
// Translation into the interface language by the service model. Ready translations are kept in the browser: the same text is not paid for twice
function foreign(text) {
  const letters = (text || "").match(/\p{L}/gu) || [], own = I18N.lang === "ru" ? /[а-яё]/i : /[a-z]/i;
  return letters.length > 0 && letters.filter((c) => own.test(c)).length <= letters.length / 2;
}
async function translated(text) {
  text = (text || "").trim(); if (!text) return text;
  const key = I18N.lang + ":" + text;
  let cache = {}; try { cache = JSON.parse(localStorage.getItem("trCache") || "{}"); } catch (e) { /* empty cache */ }
  if (cache[key]) return cache[key];
  const r = await api("POST", "/api/answer/rewrite", { action: "translate", answer: text, mode: "chat" });
  if (r.usage) renderUsage(r.usage);
  const keys = Object.keys(cache); for (const k of keys.slice(0, Math.max(0, keys.length - 79))) delete cache[k];
  cache[key] = r.text; try { localStorage.setItem("trCache", JSON.stringify(cache)); } catch (e) { /* storage is full */ }
  return r.text;
}
function twoCols(leftName, left, rightName, right) {
  const g = el("div", "two-cols");
  for (const [name, node, cls] of [[leftName, left, "old"], [rightName, right, "new"]]) {
    const c = el("div", "two-col " + cls), box = el("div", "two-text"); box.append(node); c.append(el("div", "two-name", name), box); g.append(c);
  }
  return g;
}

// ---------- Your answer edits ----------
function wordDiff(a, b) {
  const x = a.split(/(\s+)/).filter(Boolean), y = b.split(/(\s+)/).filter(Boolean);
  if (x.length * y.length > 160000) { const f = el("div"); f.textContent = b; return f; }
  const m = x.length, n = y.length, t = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) t[i][j] = x[i] === y[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  const out = el("div", "diff"); let i = 0, j = 0;
  const add = (tag, txt) => { const last = out.lastChild; if (last && last.tagName === tag) last.textContent += txt; else { const n2 = document.createElement(tag); n2.textContent = txt; out.append(n2); } };
  while (i < m || j < n) {
    if (i < m && j < n && x[i] === y[j]) { out.append(x[i]); i++; j++; }
    else if (j < n && (i >= m || t[i][j + 1] >= t[i + 1][j])) { add("INS", y[j]); j++; }
    else { add("DEL", x[i]); i++; }
  }
  return out;
}
async function loadEditsSection(body) {
  let d;
  try { d = await api("GET", "/api/edits"); } catch (e) { return; }
  const st = d.stats, sec = psec(t("Your answer edits"), st.sent
    ? t("You edited ") + st.edited + t(" of ") + st.sent + t(" replies. Click a line to see what the bot wrote and what you sent.")
    : t("When you edit a reply and copy it, the before and after will appear here."));
  const jobs = el("div", "job-list");
  const job = (title, hint, name, icon, run) => {
    const row = el("div", "job"), t = el("div", "fold-text"); t.append(el("div", "fold-title", title), el("div", "prow-sub", hint));
    row.append(t, pbtn(name, icon, async (e) => {
      const b = e.currentTarget; b.disabled = true; b.textContent = t("Going through…");
      try { await run(); loadFeedbackPane(); } catch (x) { toast(x.message, { kind: "warn" }); b.disabled = false; b.textContent = name; }
    }));
    jobs.append(row);
  };
  if (st.new) job(t("Teach the bot from your edits"), t("New edits: ") + st.new + t(". The bot will find what you keep correcting and suggest rules."), t("Find rules"), "sparkles", async () => {
    const r = await api("POST", "/api/edits/analyze", {}); if (r.usage) renderUsage(r.usage);
    const added = (r.proposals || []).filter((p) => p.status === "rule_added").length, wait = (r.proposals || []).filter((p) => p.status === "pending").length;
    toast(!(r.proposals || []).length ? t("No repeated habits found") : (added ? t("New rules: ") + added : "") + (added && wait ? ", " : "") + (wait ? t("waiting for a decision: ") + wait : ""), { kind: "ok", target: { settings: "feedback" } });
  });
  if (jobs.childElementCount) sec.append(jobs);
  if (d.items.length) sec.append(shortList(d.items, (it) => {
    const size = it.ratio >= 85 ? t("small edit") : it.ratio >= 60 ? t("noticeable edit") : t("rewritten");
    return foldRow(it.question || t("No question text"), it.project + " · " + fmtWhen(it.t), [el("span", "pm-badge" + (it.ratio < 60 ? " gold" : ""), size)], (body) => {
      const was = wordDiff(it.original, it.final), now = was.cloneNode(true), plain = !was.classList.contains("diff");
      if (plain) was.textContent = it.original; else { was.querySelectorAll("ins").forEach((x) => x.remove()); now.querySelectorAll("del").forEach((x) => x.remove()); }
      const cols = twoCols(t("The bot wrote"), was, t("You sent"), now), tr = el("div");
      const b = pbtn(t("Translate"), "languages", async () => {
        b.disabled = true; b.textContent = t("Translating…");
        try { const [x, y] = await Promise.all([translated(it.original), translated(it.final)]); tr.replaceChildren(twoCols(t("The bot wrote, translated"), document.createTextNode(x), t("You sent, translated"), document.createTextNode(y))); b.remove(); }
        catch (e) { toast(e.message, { kind: "warn" }); b.disabled = false; b.textContent = t("Translate"); }
      });
      body.append(cols, tr, b);
    }, "edits");
  }));
  body.append(sec);
}

// ---------- Saved replies to re-check ----------
async function loadStalePane() {
  const body = $("st-body");
  let d;
  try { d = await api("GET", "/api/stale"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const sec = psec(t("Saved replies worth re-checking"), t("You changed an article or a template, but the saved reply to a similar question stayed the same. It is not necessarily wrong: the bot can compare them and say whether they differ."));
  const bar = el("div", "stale-bar"), VERDICT = { ok: [t("no differences"), "ok"], unsure: [t("take a look"), "gold"], conflict: [t("outdated"), "bad"] };
  const flags = d.flags, left = flags.filter((f) => !f.check), good = flags.filter((f) => f.check && f.check.verdict === "ok");
  const check = async (f) => { const r = await api("POST", "/api/stale/" + f.id + "/check", {}); if (r.usage) renderUsage(r.usage); f.check = r; return r; };
  const drop = (f) => api("POST", "/api/stale/" + f.id + "/dismiss", {});
  if (left.length) bar.append(pbtn(t("Check all (") + left.length + ")", "sparkles", async (e) => {
    const b = e.currentTarget; b.disabled = true; let n = 0, bad = "";
    for (const f of left) { b.textContent = t("Checking ") + (++n) + t(" of ") + left.length + "…"; try { await check(f); } catch (x) { bad = x.message; } }
    if (bad) toast(t("Some replies could not be checked: ") + bad, { kind: "warn" });
    loadStalePane();
  }, "primary"));
  if (good.length) bar.append(pbtn(t("Remove the correct ones (") + good.length + ")", "check", async (e) => {
    e.currentTarget.disabled = true;
    try { for (const f of good) await drop(f); toast(t("Removed from the list: ") + good.length + t(". The replies themselves are kept"), { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
    loadStalePane();
  }, left.length ? "" : "primary"));
  bar.append(pbtn(t("Look for new ones"), "refresh", async (e) => {
    e.currentTarget.disabled = true;
    try { const r = await api("POST", "/api/stale/scan", {}); toast(r.baseline ? t("The knowledge base is remembered, further changes are compared with it") : r.changed ? t("Changed articles: ") + r.changed + t(", new replies in the list: ") + r.flagged : t("No changes in the knowledge base"), { kind: "ok", target: { settings: "stale" } }); }
    catch (x) { toast(x.message, { kind: "warn" }); }
    loadStalePane();
  }));
  sec.append(bar);
  if (!flags.length) sec.append(el("div", "pempty", t("All good: nothing to re-check.")));
  const order = { conflict: 0, unsure: 1, ok: 3 }, rank = (f) => f.check ? order[f.check.verdict] : 2;
  if (flags.length) sec.append(shortList([...flags].sort((a, b) => rank(a) - rank(b)), (f) => {
    const badge = el("span", "pm-badge"), mark = () => { const v = f.check ? VERDICT[f.check.verdict] : [t("not checked"), ""]; badge.textContent = v[0]; badge.className = "pm-badge " + v[1]; };
    mark();
    const top = f.related[0], what = "\u201c" + top.title + "\u201d";
    return foldRow(f.question, t("Changed ") + fmtWhen(f.t) + ": " + what, [badge], (body, h, row) => {
      const why = el("div", "fold-why"), say = () => { why.textContent = f.check && f.check.reason ? t("What the bot found: ") + f.check.reason : ""; why.classList.toggle("hidden", !why.textContent); };
      const ans = el("div", "", f.answer), src = el("div", "", f.source || t("This article was changed again or deleted later."));
      const q = el("div", "prow-sub"), note = el("div", "prow-sub", t("Translating…"));
      const cols = twoCols(t("Saved reply"), ans, t("In the knowledge base now"), src); let ru = null, isRu = false;
      const swap = pbtn(t("Show the translation"), "languages", () => { if (!ru) return load(false); isRu = !isRu; put(); });
      const put = () => { ans.textContent = isRu ? ru[1] : f.answer; if (f.source) src.textContent = isRu ? ru[2] : f.source; q.textContent = isRu ? t("Client question: ") + ru[0] : ""; swap.textContent = isRu ? t("Show the original") : t("Show the translation"); };
      const load = async (auto) => {
        swap.disabled = true; if (!note.isConnected) cols.before(note);
        try { ru = await Promise.all([f.question, f.answer, (I18N.lang === "ru" && f.source_ru) || f.source].map((x) => (auto || I18N.lang === "ru") && !foreign(x) ? x : translated(x))); isRu = true; put(); note.remove(); }
        catch (e) { note.textContent = t("Could not translate: ") + e.message; }
        swap.disabled = false;
      };
      const act = el("div", "prow-tags");
      act.append(
        pbtn(t("The reply is correct"), "check", async (ev) => {
          const b = ev.currentTarget; b.disabled = true;
          try { await drop(f); row.classList.add("st-gone"); setTimeout(loadStalePane, 220); toast(t("Removed from the list, the reply is kept"), { kind: "ok" }); }
          catch (e) { b.disabled = false; toast(t("Failed: ") + e.message, { kind: "warn" }); }
        }),
        pbtn(t("Compare"), "sparkles", async (e) => {
          const b = e.currentTarget; b.disabled = true; b.textContent = t("Comparing…");
          try { await check(f); mark(); say(); if (!f.check.reason) toast(t("No differences"), { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
          b.disabled = false; b.textContent = t("Compare");
        }), swap,
        pbtn(t("Delete the reply"), "trash", async () => {
          if (!confirm(t("Delete this saved reply? The bot will no longer use it."))) return;
          try { await api("DELETE", "/api/cache/" + f.entry_id); await drop(f); } catch (x) { toast(x.message, { kind: "warn" }); }
          loadStalePane();
        }, "danger"));
      say(); body.append(why, q, cols, act); if (foreign(f.answer)) load(true);      // the operator's language differs from the reply: translate at once
    }, "stale");
  }));
  if (d.scanned) sec.append(el("div", "prow-sub", t("Last search: ") + fmtWhen(d.scanned)));
  body.append(sec);
}

// ---------- Quality check: regression and reconciliation ----------
let qaTimer = 0;
async function loadQualityPane() {
  const body = $("qa-body");
  if (!body) return;
  let d;
  try { d = await api("GET", "/api/admin/quality"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  clearTimeout(qaTimer);
  if (d.running || d.reconciling) qaTimer = setTimeout(() => { if (isOpen() && curSection === "rules") loadQualityPane(); }, 4000);

  // regression
  const run = d.run || {};
  const reg = psec(t("Answer regression"), t("A set of real questions with expectations: what must and must not be in the answer. The run goes the usual answer path (without the cache and without writing to history), then the judge model checks. Run it after editing the rules or the knowledge base. One run costs about $0.03-0.06 and takes 1-2 minutes."));
  const bar = el("div", "stale-bar");
  bar.append(el("span", "prow-sub", d.running ? (d.progress || t("Run in progress…")) : run.t ? t("Last run ") + fmtWhen(run.t) + t(": passed ") + run.passed + t(" of ") + run.total + " · $" + (run.cost || 0).toFixed(3) + " · " + run.seconds + t(" s") : t("No runs yet.")));
  const go = pbtn(d.running ? t("Run in progress…") : t("Run tests"), "refresh", async (e) => {
    e.currentTarget.disabled = true;
    try { await api("POST", "/api/admin/quality/run", {}); toast(t("The run started, the result will come as a notification"), { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
    loadQualityPane();
  }, "primary");
  go.disabled = !!d.running;
  bar.append(go);
  reg.append(bar);
  const byId = Object.fromEntries((run.results || []).map((r) => [r.id, r]));
  for (const c of d.cases) {
    const r = byId[c.id];
    const row = el("div", "prow"), main = el("div", "prow-main");
    const mark = !r ? "· " : r.ok ? "✓ " : "✗ ";
    const title = el("div", "prow-title", mark + c.project + ": " + c.question.split("\n")[0].slice(0, 140));
    if (r) title.classList.add(r.ok ? "qa-ok" : "qa-bad");
    main.append(title);
    main.append(el("div", "prow-sub", t("Must be: ") + (c.expect.join("; ") || "—")));
    if (c.forbid.length) main.append(el("div", "prow-sub", t("Must not be: ") + c.forbid.join("; ")));
    if (c.image) main.append(el("div", "prow-sub", t("With a screenshot")));
    if (r && !r.ok) {
      if (r.missing.length) main.append(el("div", "prow-sub qa-bad", t("Missing: ") + r.missing.join("; ")));
      if (r.violated.length) main.append(el("div", "prow-sub qa-bad", t("Violated: ") + r.violated.join("; ")));
      if (r.note) main.append(el("div", "prow-sub", r.note));
    }
    if (r && r.answer) {
      const det = el("details", "qa-ans"); det.append(el("summary", "", t("Model answer")), el("div", "qa-ans-text", r.answer)); main.append(det);
    }
    const act = el("div", "prow-tags");
    act.append(pbtn(t("Delete case"), "trash", async () => { if (!confirm(t("Delete this test case?"))) return; await api("DELETE", "/api/admin/quality/cases/" + c.id); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; reg.append(row);
  }
  // add a case
  const form = el("div", "qa-form");
  const proj = el("select"); for (const o of $("project").options) proj.add(new Option(o.value, o.value));
  const q = el("textarea"); q.rows = 3; q.placeholder = t("Client question (you can add a note //…)");
  const ex = el("textarea"); ex.rows = 3; ex.placeholder = t("What must be in the answer: each idea on a new line");
  const fb = el("textarea"); fb.rows = 2; fb.placeholder = t("What must not be: each idea on a new line");
  form.append(el("div", "psec-hint", t("New case")), proj, q, ex, fb, pbtn(t("Add case"), "plus", async () => {
    try {
      await api("POST", "/api/admin/quality/cases", { project: proj.value, question: q.value, expect: ex.value.split("\n"), forbid: fb.value.split("\n") });
      toast(t("Case added"), { kind: "ok" }); loadQualityPane();
    } catch (x) { toast(x.message, { kind: "warn" }); }
  }));
  reg.append(form);
  body.append(reg);

  // reconciliation
  const rec = d.reconcile || {};
  const sv = psec(t("Reconciliation with FACT rules"), t("FACT rules are considered true. The model looks for saved answers and phrases in the knowledge base that contradict them, and suggests an exact replacement. It changes nothing itself: the fix is on a button, with a file copy made first. About $0.02-0.05."));
  const bar2 = el("div", "stale-bar");
  bar2.append(el("span", "prow-sub", d.reconciling ? (d.progress || t("Reconciliation in progress…")) : rec.t ? t("Last reconciliation ") + fmtWhen(rec.t) + (rec.cost != null ? " · $" + rec.cost.toFixed(3) : "") + (rec.error ? t(" · error: ") + rec.error : "") : t("Reconciliation has not been run yet.")));
  const go2 = pbtn(d.reconciling ? t("Reconciliation in progress…") : t("Reconcile now"), "sparkles", async (e) => {
    e.currentTarget.disabled = true;
    try { await api("POST", "/api/admin/quality/reconcile", {}); toast(t("Reconciliation started, the result will come as a notification"), { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
    loadQualityPane();
  }, "primary");
  go2.disabled = !!d.reconciling;
  bar2.append(go2);
  sv.append(bar2);
  if (rec.t && !d.reconciling && !(rec.kb || []).length && !(rec.answers || []).length) sv.append(el("div", "pempty", t("No discrepancies found.")));
  for (const k of rec.kb || []) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", t("Knowledge base (") + k.file + "): " + k.problem),
      el("div", "prow-sub qa-bad", t("Now: ") + k.quote), el("div", "prow-sub qa-ok", t("I suggest: ") + k.fix), el("div", "prow-sub", t("Rule ") + k.fact));
    const act = el("div", "prow-tags");
    act.append(
      pbtn(t("Fix in the base"), "check", async (e) => {
        e.currentTarget.disabled = true;
        try { await api("POST", "/api/admin/quality/kb/" + k.id + "/apply", {}); toast(t("Knowledge base fixed, a copy of the previous version is saved"), { kind: "ok", target: { settings: "texts", file: k.file } }); }
        catch (x) { toast(x.message, { kind: "warn" }); }
        loadQualityPane();
      }, "primary"),
      pbtn(t("Not an error"), "x", async () => { await api("POST", "/api/admin/quality/dismiss", { kind: "kb", id: k.id }); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; sv.append(row);
  }
  for (const a of rec.answers || []) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", t("Saved answer: ") + a.problem), el("div", "prow-sub", t("Question: ") + a.question),
      el("div", "prow-sub qa-bad", t("Answer: ") + a.answer.slice(0, 400) + (a.answer.length > 400 ? "…" : "")), el("div", "prow-sub", t("Rule ") + a.fact + ": " + a.fact_text));
    const act = el("div", "prow-tags");
    act.append(
      pbtn(t("Delete from cache"), "trash", async () => { if (!confirm(t("Delete the saved answer from the cache?"))) return; await api("DELETE", "/api/cache/" + a.entry_id); await api("POST", "/api/admin/quality/dismiss", { kind: "answer", id: a.entry_id }); loadQualityPane(); }, "danger"),
      pbtn(t("Not an error"), "x", async () => { await api("POST", "/api/admin/quality/dismiss", { kind: "answer", id: a.entry_id }); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; sv.append(row);
  }
  body.append(sv);
}

// ---------- Report ----------
let rpDays = 30;
async function loadReportPane() {
  const body = $("rp-body");
  let d;
  try { d = await api("GET", "/api/report?days=" + rpDays); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const bar = el("div", "rp-bar"), sel = el("select");
  for (const [v, t] of [[7, I18N.t("7 days")], [30, I18N.t("30 days")], [90, I18N.t("90 days")], [0, I18N.t("All time")]]) sel.add(new Option(t, v));
  sel.value = rpDays; sel.onchange = () => { rpDays = Number(sel.value); loadReportPane(); };
  bar.append(el("span", "muted", I18N.t("Period")), sel);
  body.append(bar);

  const t = d.topics, topics = psec(I18N.t("Request topics"), t.total ? t.total + I18N.t(" requests") + (t.untagged ? I18N.t(", without a topic: ") + t.untagged : "") : I18N.t("No requests in the period."));
  const max = Math.max(...t.rows.map((r) => r.count), 1);
  for (const r of t.rows) {
    const row = el("div", "rp-row"), label = el("div", "rp-label", r.title), cnt = el("div", "rp-count");
    cnt.append(el("b", "", String(r.count)), el("span", "muted", r.share + "%"));
    if (t.days && r.prev !== r.count) { const dlt = r.count - r.prev; cnt.append(el("span", "rp-trend " + (dlt > 0 ? "up" : "down"), (dlt > 0 ? "▲ +" : "▼ ") + dlt)); }
    const track = el("div", "rp-track"), fill = el("i"); fill.style.width = Math.round((r.count / max) * 100) + "%"; track.append(fill);
    row.append(label, track, cnt); topics.append(row);
  }
  if (t.untagged) {
    const btn = pbtn(I18N.t("Tag old requests (") + t.untagged + ")", "tag", async () => {
      btn.disabled = true; btn.textContent = I18N.t("Tagging…");
      try { const r = await api("POST", "/api/report/backfill", {}); if (r.usage) renderUsage(r.usage); toast(I18N.t("Topics assigned: ") + r.done + (r.remaining ? I18N.t(", remaining ") + r.remaining : ""), { kind: "ok" }); loadReportPane(); }
      catch (e) { toast(e.message, { kind: "warn" }); btn.disabled = false; }
    });
    topics.append(el("div", "psec-hint", I18N.t("The service model will briefly determine the topic of old records (60 at a time, it costs pennies).")), btn);
  }
  body.append(topics);

  const src = t.sources, meta = psec(I18N.t("Where answers come from"));
  const chips = el("div", "prow-tags");
  chips.append(el("span", "pm-badge ok", I18N.t("model: ") + (src.model || 0)), el("span", "pm-badge", I18N.t("from cache: ") + (src.cache || 0)), el("span", "pm-badge gold", I18N.t("did not know: ") + (src.unknown || 0)));
  meta.append(chips);
  if (t.projects.length) { const pr = el("div", "prow-tags"); for (const p of t.projects) pr.append(el("span", "pm-badge", p.project + " · " + p.count)); meta.append(pr); }
  body.append(meta);

  if ((d.missing || []).length) {
    const miss = psec(I18N.t("What the knowledge base lacks"), I18N.t("Facts the model needed for a reply but did not find. Write a fact once and it will be used in all similar replies."));
    for (const it of d.missing) {
      const row = el("div", "prow vertical"), main = el("div", "prow-main"), form = el("div", "gap-form hidden"), ta = el("textarea"), acts = el("div", "prow-acts"), btns = el("div", "prow-tags");
      main.append(el("div", "prow-title", it.text), el("div", "prow-sub", it.project + " · " + I18N.t("times needed: ") + it.count + " · " + fmtWhen(it.t)), el("div", "prow-sub", I18N.t("Client question: ") + it.question.slice(0, 200)));
      ta.rows = 3; ta.maxLength = 380; ta.placeholder = I18N.t("The fact as it is");
      const save = (whole) => async () => {
        btns.querySelectorAll("button").forEach((b) => (b.disabled = true));
        try { const r = await api("POST", "/api/report/missing/" + it.id + "/fact", { text: ta.value, whole_group: whole }); if (r.usage) renderUsage(r.usage); toast(I18N.t("Fact saved"), { kind: "ok", target: { settings: "feedback" } }); loadReportPane(); }
        catch (e) { toast(e.message, { kind: "warn" }); btns.querySelectorAll("button").forEach((b) => (b.disabled = false)); }
      };
      btns.append(pbtn(I18N.t("Remember for ") + it.project, "check", save(false), "primary"), pbtn(I18N.t("For the whole group"), "check", save(true)));
      form.append(ta, btns);
      acts.append(pbtn(I18N.t("Write the fact"), "pencil", () => { form.classList.toggle("hidden"); ta.focus(); }),
                  pbtn(I18N.t("Not needed"), "x", async () => { await api("POST", "/api/report/missing/" + it.id + "/close", {}); loadReportPane(); }));
      row.append(main, acts, form); miss.append(row);
    }
    body.append(miss);
  }

  const g = d.gaps, gaps = psec(I18N.t("Unanswered questions (the model wrote \u201c{mark}\u201d)", { mark: "NO_ANSWER" }), g.items.length ? I18N.t("Add an answer: it will be saved to the cache, and next time the model will take it into account.") : I18N.t("There are no such questions in the period."));
  if (g.groups.length > 1) { const gr = el("div", "prow-tags"); for (const x of g.groups) gr.append(el("span", "pm-badge", x.title + " · " + x.count)); gaps.append(gr); }
  for (const it of g.items.slice(0, 40)) {
    const row = el("div", "prow vertical"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", it.question), el("div", "prow-sub", (it.topic ? topicTitle(it.topic) + " · " : "") + it.project + " · " + it.time));
    const acts = el("div", "prow-acts");
    const form = el("div", "gap-form hidden"), ta = el("textarea"); ta.rows = 4; ta.placeholder = I18N.t("Answer to the client: the way you would answer yourself");
    form.append(ta, pbtn(I18N.t("Save to cache"), "bookmark", async () => {
      if (!ta.value.trim()) return;
      try {
        await api("POST", "/api/cache", { mode: it.mode, project: it.project, question: it.question, answer: ta.value.trim() });
        await api("POST", "/api/report/resolve", { ids: [it.id] });
        toast(I18N.t("Answer saved to the cache"), { kind: "ok", target: { view: "cache" } }); loadReportPane();
      } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "primary"));
    acts.append(pbtn(I18N.t("Reply"), "pencil", () => { form.classList.toggle("hidden"); ta.focus(); }),
                pbtn(I18N.t("Close without an answer"), "check", async () => { await api("POST", "/api/report/resolve", { ids: [it.id] }); loadReportPane(); }));
    row.append(main, acts, form); gaps.append(row);
  }
  body.append(gaps);
}

// ---------- Backups ----------
async function loadBackupPane() {
  const body = $("bk-body");
  let d;
  try { d = await api("GET", "/api/backups"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const make = psec(t("Backup copies"), t("A backup contains the data (answer cache, window history, settings) and your texts: rules, kb, examples, scripts, projects.json. Keys from .env are never copied. The backups are kept in the backups folder next to the project."));
  make.append(pbtn(t("Create a backup now"), "archive", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { const r = await api("POST", "/api/backups", {}); toast(t("Backup created: ") + r.backup.files + t(" files, ") + kb(r.backup.size), { kind: "ok", target: { settings: "backup" } }); loadBackupPane(); }
    catch (x) { toast(x.message, { kind: "warn" }); b.disabled = false; }
  }, "primary"));
  if (!d.backups.length) make.append(el("div", "pempty", t("No backups yet.")));
  for (const b of d.backups) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", fmtWhen(b.t)), el("div", "prow-sub", b.name + " · " + kb(b.size) + (b.kind === "auto" ? t(" · automatic") : b.kind === "restore" ? t(" · before restoring") : "")));
    const dl = el("a", "btn-link", t("Download")); dl.href = "/api/backups/" + encodeURIComponent(b.name) + "/download"; dl.dataset.ic = "download";
    row.append(main, dl,
      pbtn(t("Restore"), "refresh", async () => {
        if (!confirm(t("Restore the data and texts from this backup? A backup of the current state is made first. Files with the same names will be replaced."))) return;
        try { const r = await api("POST", "/api/backups/" + encodeURIComponent(b.name) + "/restore", {}); toast(t("Files restored: ") + r.restored + t(". The page will reload."), { kind: "ok" }); setTimeout(() => location.reload(), 1800); }
        catch (x) { toast(x.message, { kind: "warn" }); }
      }),
      pbtn(t("Delete"), "trash", async () => { if (!confirm(t("Delete the backup?"))) return; await api("DELETE", "/api/backups/" + encodeURIComponent(b.name)); loadBackupPane(); }, "danger"));
    make.append(row);
  }
  body.append(make);

  const cache = psec(t("Answer cache"), t("Your confirmed answers: you can export them to a file and load them on another computer. Identical questions are not duplicated on load."));
  const exp = el("a", "btn-link", t("Export the cache")); exp.href = "/api/cache/export"; exp.dataset.ic = "download";
  const file = el("input"); file.type = "file"; file.accept = ".json,application/json"; file.hidden = true;
  const imp = pbtn(t("Load from a file"), "upload", () => file.click());
  file.onchange = async () => {
    const f = file.files[0]; if (!f) return;
    try { const r = await api("POST", "/api/cache/import", { text: await f.text() }); toast(t("Answers loaded: ") + r.added + t(", skipped (already there): ") + r.skipped, { kind: "ok", target: { view: "cache" } }); }
    catch (e) { toast(e.message, { kind: "warn" }); }
    file.value = "";
  };
  const row = el("div", "prow-tags"); row.append(exp, imp, file); cache.append(row);
  body.append(cache);
}

// ===================== notifications in the corner =====================
// toast(text, {kind: ok|warn|info, target, go}): a small window in the bottom right corner. If target is set,
// a click opens the needed page: {settings: "texts", file: "rules/learned.md"}, {view: "cache"}, {view: "tutor", pane: "quiz"}.
const TOAST_ICONS = { ok: "check", warn: "alert", info: "bell" };
async function goTo(target) {
  if (!target) return;
  if (target.settings) {
    await openSettings(target.settings);
    if (target.file) { await ensureFiles(); openFile(target.file, true); }
  } else if (target.view) {
    if (isOpen()) closeSettings();
    showView(target.view);
  }
}
// Pop-up notifications: no more than three, each lives 3 seconds. The time is counted by the clock, not only by the timer:
// a background tab throttles timers, so when you return to the tab the expired ones are removed at once.
const TOAST_TTL = 3000, TOAST_MAX = 3;
function toastClose(t, instant) {
  if (!t.isConnected || t.classList.contains("out")) return;
  if (instant || document.hidden) { t.remove(); toastLayout(); return; }
  t.style.height = t.offsetHeight + "px";
  void t.offsetHeight;                                  // fix the height so that the card collapses smoothly
  t.classList.add("out"); t._outAt = Date.now();
  setTimeout(() => { t.remove(); toastLayout(); }, 220);
}
function toastSweep() {
  const now = Date.now();
  document.querySelectorAll("#toasts .toast").forEach((t) => {
    if (t.classList.contains("out")) { if (now - t._outAt > 400) { t.remove(); toastLayout(); } return; }
    if (!t._hover && t._until <= now) toastClose(t, now - t._until > 600);   // long expired (the tab was inactive): remove at once
  });
}
setInterval(toastSweep, 250);
document.addEventListener("visibilitychange", toastSweep);
window.addEventListener("focus", toastSweep);
function toast(text, opts) {
  opts = opts || {};
  const box = $("toasts"), kind = opts.kind || "info";
  const t = el("div", "toast " + kind + (opts.target ? " go" : ""));
  const ico = el("span", "toast-ic"); ico.dataset.ic = opts.icon || TOAST_ICONS[kind];
  const body = el("div", "toast-body"); body.append(el("div", "toast-text", text));
  if (opts.target) body.append(el("div", "toast-go", opts.go || I18N.t("Click to open")));
  const x = el("button", "toast-x", "×"); x.type = "button"; x.setAttribute("aria-label", I18N.t("Close"));
  t.append(ico, body, x);
  t._until = Date.now() + (opts.ttl || TOAST_TTL);
  t.onmouseenter = () => { t._hover = true; };
  t.onmouseleave = () => { t._hover = false; t._until = Math.max(t._until, Date.now() + 1500); };
  x.onclick = (e) => { e.stopPropagation(); toastClose(t); };
  t.onclick = () => { if (opts.target) goTo(opts.target); toastClose(t); };
  if (!opts.noLog) notifAdd(text, kind, opts.target, opts.icon);
  box.append(t);
  const live = [...box.querySelectorAll(".toast:not(.out)")], max = matchMedia("(max-width: 760px)").matches ? 1 : TOAST_MAX;   // one on a phone
  live.slice(0, Math.max(0, live.length - max)).forEach((o) => toastClose(o, max === 1));   // the extra (oldest) ones leave
  toastLayout();
}
// The notification stack grows from the "Notifications" button: the newest stands opposite the button, its "nib" points at it
function notifSide(r) {
  const b = $("nav-notif");
  return r.right + 14 + 300 < window.innerWidth && r.width < window.innerWidth * 0.6 && b.parentElement.scrollWidth <= b.parentElement.clientWidth + 2 && r.height < 80 && r.left < window.innerWidth / 2 ? "right" : "below";
}
function toastLayout() {
  const box = $("toasts"), b = $("nav-notif");
  if (!box || !b) return;
  const r = b.getBoundingClientRect(), gap = 14, side = notifSide(r);
  const live = [...box.querySelectorAll(".toast")];
  live.forEach((t) => t.classList.remove("tip"));
  const newest = [...box.querySelectorAll(".toast:not(.out)")].pop();
  box.dataset.side = side;
  if (!newest) return;
  newest.classList.add("tip");
  const h = newest.offsetHeight, cy = r.top + r.height / 2;
  if (side === "right") {
    const bottom = Math.max(8, Math.min(window.innerHeight - (cy + h / 2), window.innerHeight - h - 8));
    box.style.left = Math.round(r.right + gap) + "px"; box.style.right = "auto"; box.style.top = "auto"; box.style.bottom = Math.round(bottom) + "px";
    const top = window.innerHeight - bottom - h;
    newest.style.setProperty("--ay", Math.round(Math.max(10, Math.min(cy - top - 7, h - 24))) + "px");
  } else {
    const w = Math.min(370, window.innerWidth - 36), left = Math.min(Math.max(8, r.left + r.width / 2 - 40), window.innerWidth - w - 8);
    box.style.left = Math.round(left) + "px"; box.style.top = Math.round(r.bottom + gap) + "px"; box.style.right = "auto"; box.style.bottom = "auto";
    newest.style.setProperty("--ax", Math.round(r.left + r.width / 2 - left - 7) + "px");
  }
}
// the notification center slides out at the "Notifications" button: to the right of it (side menu) or under it (top menu)
function notifAnchor() {
  const b = $("nav-notif"), r = b.getBoundingClientRect(), gap = 14, side = notifSide(r), node = $("notif-panel"), w = Math.min(400, window.innerWidth - 36);
  node.dataset.side = side;
  if (side === "right") {
    const top = Math.max(8, Math.min(r.top + r.height / 2 - 30, window.innerHeight - (node.offsetHeight || 0) - 8));   // the button is at the bottom of the strip: the window does not go past the bottom edge
    node.style.left = Math.round(r.right + gap) + "px"; node.style.top = Math.round(top) + "px"; node.style.right = "auto"; node.style.bottom = "auto";
    node.style.setProperty("--ay", Math.round(r.top + r.height / 2 - top - 7) + "px");
  } else {
    const left = Math.min(Math.max(8, r.left + r.width / 2 - 40), window.innerWidth - w - 8);
    node.style.left = Math.round(left) + "px"; node.style.top = Math.round(r.bottom + gap) + "px"; node.style.right = "auto"; node.style.bottom = "auto";
    node.style.setProperty("--ax", Math.round(r.left + r.width / 2 - left - 7) + "px");
  }
  toastLayout();
}
window.addEventListener("resize", notifAnchor);
// notification center: all popped-up notifications stay here (the last 50, kept in the browser)
let notifLog = [], notifSeen = 0;
try { notifLog = JSON.parse(localStorage.getItem("notifLog") || "[]"); notifSeen = Number(localStorage.getItem("notifSeen") || 0); } catch (e) {}
function notifSave() { try { localStorage.setItem("notifLog", JSON.stringify(notifLog)); localStorage.setItem("notifSeen", String(notifSeen)); } catch (e) {} }
function notifBadge() {
  const n = notifLog.filter((x) => x.t > notifSeen).length, b = $("notif-badge");
  b.textContent = n > 9 ? "9+" : String(n); b.classList.toggle("hidden", !n);
}
function notifAdd(text, kind, target, icon) {
  notifLog.unshift({ t: Date.now() / 1000, text, kind, target: target || null, icon: icon || "" });
  notifLog.length = Math.min(notifLog.length, 50);
  notifSave(); notifBadge(); if (!$("notif-panel").classList.contains("hidden")) notifRender();
}
function notifRender() {
  const list = $("notif-list"); list.replaceChildren();
  if (!notifLog.length) { list.append(el("div", "notif-empty", t("No notifications yet."))); return; }
  for (const n of notifLog) {
    const row = el("div", "notif-item" + (n.target ? " go" : "")), ic = el("span", "toast-ic " + n.kind); ic.dataset.ic = n.icon || TOAST_ICONS[n.kind] || "bell";
    const b = el("div", "toast-body"); b.append(el("div", "toast-text", n.text), el("div", "notif-time", fmtWhen(n.t)));
    row.append(ic, b);
    if (n.target) row.onclick = () => { notifClose(); goTo(n.target); };
    list.append(row);
  }
}
function notifClose() { $("notif-panel").classList.add("hidden"); }
$("nav-notif").onclick = (e) => {
  e.stopPropagation();
  const p = $("notif-panel");
  if (!p.classList.contains("hidden")) { notifClose(); return; }
  notifSeen = Date.now() / 1000; notifSave(); notifBadge(); notifRender(); notifAnchor(); p.classList.remove("hidden"); notifAnchor();
};
$("notif-clear").onclick = () => { notifLog = []; notifSave(); notifBadge(); notifRender(); };
document.addEventListener("click", (e) => { if (!e.target.closest("#notif-panel")) notifClose(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") notifClose(); });
notifBadge();

// background server events (backup, quality check, balance) arrive here
let lastEvent = 0, firstEvents = true;
try { lastEvent = Number(sessionStorage.getItem("lastEvent") || 0); firstEvents = !lastEvent; } catch (e) {}   // a page reload does not show the same notifications again
let eventsBusy = false;
async function pollEvents() {
  if (eventsBusy) return;                                       // two polls at once would show the same notification twice
  eventsBusy = true;
  try {
    const d = await api("GET", "/api/events?since=" + lastEvent);
    const now = Date.now() / 1000;
    for (const ev of d.events) {
      if (firstEvents && now - ev.t > 3600) continue;           // old events are not shown when the page opens
      toast(ev.text, { kind: ev.kind, target: ev.target && Object.keys(ev.target).length ? ev.target : null });
    }
    lastEvent = d.last < lastEvent ? 0 : d.last;                // the server was restarted: numbering started again
    firstEvents = false;
    try { sessionStorage.setItem("lastEvent", String(lastEvent)); } catch (e) {}
  } catch (e) { /* the server is unavailable: we will try later*/ }
  finally { eventsBusy = false; }
}
setInterval(pollEvents, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollEvents(); });

// ===================== balance warning =====================
async function loadBalance(force) {
  try {
    const b = await api("GET", "/api/balance" + (force ? "?force=1" : ""));
    const note = $("balance-note");
    const line = $("u-balance");
    if (b.remaining != null) { line.textContent = t("Balance: $") + b.remaining.toFixed(2); line.classList.remove("hidden"); line.classList.toggle("low", b.low); }
    else line.classList.add("hidden");
    if (b.low) {
      const a = el("a", "", t("Top up")); a.href = "https://openrouter.ai/settings/credits"; a.target = "_blank"; a.rel = "noopener";
      note.replaceChildren(t("Low funds on OpenRouter: $") + b.remaining.toFixed(2) + " (" + b.source + "). ", a);
      note.classList.remove("hidden");
    } else note.classList.add("hidden");
  } catch (e) { /* the balance is not required*/ }
}

// ===================== request topic, check, edit and answer rating =====================
const topicTitle = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
let curLang = "", rwBefore = null, checkWarns = false, checkTimer = null;
function currentWin() { return wins[curKey()] || null; }

function renderCheck(r) {
  const box = $("check-box");
  box.replaceChildren();
  checkWarns = r.issues.some((i) => i.level === "warn");
  const chip = (level, text) => { const c = el("span", "chk " + level, text); c.dataset.ic = level === "ok" ? "check" : level === "warn" ? "alert" : "info"; return c; };
  if (!r.issues.length) box.append(chip("ok", t("Check passed: no markup, extra links or promises")));
  else for (const i of r.issues) box.append(chip(i.level, i.text));
  box.classList.remove("hidden");
}
function runCheck(delay) {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => {
    const text = currentAnswer(), box = $("check-box");
    if (!text || !$("unknown-note").classList.contains("hidden")) { box.classList.add("hidden"); checkWarns = false; return; }
    try { renderCheck(await api("POST", "/api/answer/check", { answer: text, mode: state.last ? state.last.mode : state.mode, language: curLang })); }
    catch (e) { box.classList.add("hidden"); }
  }, delay === undefined ? 120 : delay);
}
$("answer-edit").addEventListener("input", () => runCheck(700));

async function rewriteAnswer(action) {
  const text = currentAnswer();
  if (!text) return;
  const ids = ["rw-fix", "rw-translate"], btn = $("rw-" + action);
  ids.forEach((id) => { $(id).disabled = true; });
  btn.classList.add("busy");
  try {
    const r = await api("POST", "/api/answer/rewrite", { action, answer: text, mode: state.last ? state.last.mode : state.mode });
    if (r.usage) renderUsage(r.usage);
    if (action === "translate") {
      $("translate-text").textContent = r.text; $("translate-box").classList.remove("hidden");
    } else {
      if (rwBefore === null) rwBefore = text;                      // "Revert" goes back to the first variant
      $("answer-edit").value = r.text; $("answer-view").textContent = r.text;
      const w = currentWin(); if (w && w.r) w.r.answer = r.text;
      $("rw-undo").classList.remove("hidden"); $("translate-box").classList.add("hidden");
      lgSync(); runCheck(0);
    }
  } catch (e) { flash(e.message); }
  finally { ids.forEach((id) => { $(id).disabled = false; }); btn.classList.remove("busy"); }
}
$("rw-translate").onclick = () => rewriteAnswer("translate");
$("rw-undo").onclick = () => {
  if (rwBefore === null) return;
  $("answer-edit").value = rwBefore; $("answer-view").textContent = rwBefore;
  const w = currentWin(); if (w && w.r) w.r.answer = rwBefore;
  rwBefore = null; $("rw-undo").classList.add("hidden"); lgSync(); runCheck(0);
};

// ---- "Correct": the operator's correction, the main model rewrites the answer ----
function fixOpen() {
  if (!state.last) return;
  $("fix-err").classList.add("hidden");
  $("fix-modal").classList.remove("hidden");
  setTimeout(() => $("fix-text").focus(), 50);
}
function fixClose() { $("fix-modal").classList.add("hidden"); }
async function fixRun() {
  const corr = $("fix-text").value.trim(), btn = $("fix-send"), err = $("fix-err");
  if (corr.length < 3) { err.textContent = t("Write what to correct."); err.classList.remove("hidden"); return; }
  const l = state.last || {}, before = currentAnswer();
  btn.disabled = true; btn.textContent = t("Rewriting…"); err.classList.add("hidden");
  try {
    const r = await api("POST", "/api/answer/fix", { answer: before, correction: corr, mode: l.mode || state.mode, project: l.project || $("project").value,
                                                     question: l.cacheQuestion || l.question || "", language: l.language || "", rule: $("fix-rule").checked });
    if (r.usage) renderUsage(r.usage);
    if (rwBefore === null) rwBefore = before;                        // "Revert" goes back to the answer before the edits
    $("answer-edit").value = r.text; $("answer-view").textContent = r.text;
    $("unknown-note").classList.add("hidden");
    const w = currentWin(); if (w && w.r) { w.r.answer = r.text; w.r.unknown = false; }
    $("rw-undo").classList.remove("hidden"); $("translate-box").classList.add("hidden");
    lgSync(); runCheck(0);
    $("fix-text").value = ""; $("fix-rule").checked = false;
    fixClose();
    flash(t("Answer rewritten") + (r.rule ? t(", rule added") : r.rule_error ? t(". Rule not added: ") + r.rule_error : ""));
  } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); }
  finally { btn.disabled = false; btn.textContent = t("Rewrite"); }
}
$("rw-fix").onclick = fixOpen;
$("fix-send").onclick = fixRun;
$("fix-close").onclick = fixClose; $("fix-cancel").onclick = fixClose;
$("fix-modal").addEventListener("mousedown", (e) => { if (e.target === $("fix-modal")) fixClose(); });
$("fix-text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); fixRun(); }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fixClose(); }
});

// ---- 👍/👎 under the answer, like in ChatGPT, Claude and Qwen ----
// The rating is saved at once on click, a second click removes it. 👍 makes the answer a sample for similar questions.
// 👎 opens "What is wrong?" with reasons: the bad answer and the reasons go into the model request for similar questions,
// and your edit of this answer (or 👍 on a new variant) becomes a "bad → good" pair.
const FB_REASONS = [["fact", t("Wrong fact")], ["missed", t("Did not answer the question")], ["hedge", t("\"I don't know\" excuse")], ["offtopic", t("Off-topic extras")],
                    ["long", t("Too long")], ["tone", t("Wrong tone")], ["note", t("Not per the note")]];
const FB = { ctx: null, reasons: new Set(), done: null };
const isUp = (s) => (s || 0) >= 8, isDown = (s) => (s || 0) > 0 && s <= 3;
function thumbPaint(like, dis, score) {
  for (const [b, on] of [[like, isUp(score)], [dis, isDown(score)]]) {
    if (!b) continue;
    b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on);
  }
}
function legacyChip(chipEl, score) {                       // old ratings 4-7 on the 10-point scale remain visible as a star
  const show = !!score && !isUp(score) && !isDown(score);
  chipEl.textContent = show ? "★ " + score : ""; chipEl.classList.toggle("hidden", !show);
  if (show) chipEl.style.setProperty("--c", scoreColor(score));
}
async function thumb(ctx, kind, like, dis, onScore) {
  const cur = ctx.score || 0, was = kind === "up" ? isUp(cur) : isDown(cur);
  const score = was ? 0 : (kind === "up" ? 10 : 1);
  thumbPaint(like, dis, score);                                     // at once, without waiting for the server
  try {
    const r = await api("POST", "/api/feedback", { mode: ctx.mode, project: ctx.project, question: ctx.question, answer: ctx.answer, score, comment: "",
                                                    entry: ctx.entry, chat: ctx.chat, topic: ctx.topic, model: ctx.model });
    if (r.usage) renderUsage(r.usage);
    ctx.score = score; if (onScore) onScore(score);
    if (score === 10) toast(t("Noted: the model will answer similar questions the same way"), { kind: "ok" });
    if (score === 1) openDislike(ctx, onScore);
  } catch (e) { thumbPaint(like, dis, cur); flash(e.message); }
}
(function buildReasons() {
  $("fb-reasons").replaceChildren(...FB_REASONS.map(([code, label]) => {
    const b = el("button", "note-chip fb-reason", label); b.type = "button"; b.dataset.code = code; b.setAttribute("aria-pressed", "false");
    b.onclick = () => { if (FB.reasons.has(code)) FB.reasons.delete(code); else FB.reasons.add(code); fbMark(); };
    return b;
  }));
})();
function fbMark() {
  document.querySelectorAll("#fb-reasons .fb-reason").forEach((b) => b.setAttribute("aria-pressed", String(FB.reasons.has(b.dataset.code))));
  $("fb-send").disabled = !FB.reasons.size && !$("fb-comment").value.trim();
}
$("fb-comment").addEventListener("input", fbMark);
function openDislike(ctx, onScore) {
  FB.ctx = ctx; FB.done = onScore || null; FB.reasons = new Set();
  $("fb-sub").textContent = (ctx.topic ? t("Topic: ") + topicTitle(ctx.topic) + ". " : "") + t("Choose one or more reasons.");
  $("fb-comment").value = ""; $("fb-result").classList.add("hidden"); $("fb-result").replaceChildren();
  $("fb-send").classList.remove("hidden"); $("fb-send").textContent = t("Send"); $("fb-cancel").textContent = t("Skip");
  fbMark();
  $("fb-modal").classList.remove("hidden");
}
function fbClose() { $("fb-modal").classList.add("hidden"); }
$("fb-close").onclick = fbClose; $("fb-cancel").onclick = fbClose;
$("fb-modal").addEventListener("mousedown", (e) => { if (e.target === $("fb-modal")) fbClose(); });
$("fb-comment").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (!$("fb-send").disabled) $("fb-send").click(); }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fbClose(); }
});
$("fb-send").onclick = async () => {
  const c = FB.ctx; if (!c) return;
  const reasons = [...FB.reasons], comment = $("fb-comment").value.trim();
  $("fb-send").disabled = true; $("fb-send").textContent = comment.length >= 8 ? t("Analyzing…") : t("Saving…");
  try {
    const r = await api("POST", "/api/feedback", { mode: c.mode, project: c.project, question: c.question, answer: c.answer, score: 1, reasons, comment,
                                                    entry: c.entry, chat: c.chat, topic: c.topic, model: c.model });
    if (r.usage) renderUsage(r.usage);
    const it = r.item, res = $("fb-result");
    const say = {
      rule_added: ["ok", (it.rule.startsWith("FACT") ? t("Fact correction added: \"") + it.rule.replace(/^FACT:\s*/, "") + t("\". It takes priority over the knowledge base.") : t("Rule added: \"") + it.rule + t("\"."))],
      duplicate: ["info", t("Reasons saved. ") + (it.reason || t("Such a rule already exists."))],
      too_specific: ["info", t("Reasons saved: the model will take them into account in similar questions. No separate rule created: ") + (it.reason || t("the remark is too specific")) + "."],
      pending: ["warn", t("Rule suggested: \"") + it.rule + t("\". Decide whether to add it in \"Rules and ratings\".")],
      error: ["warn", t("Reasons saved, but the text could not be analyzed: ") + (it.reason || t("model error")) + "."],
      saved: ["ok", t("Thank you. The model will take this into account in similar questions.")],
    }[it.status] || ["ok", t("Thank you. The model will take this into account in similar questions.")];
    res.replaceChildren(el("div", "fb-res " + say[0], say[1]));
    if (c.cached) res.append(el("div", "fb-res warn", t("This answer is from the cache: until the entry is corrected, such a question will get the same answer. Fix the text and press \"To cache\" or delete the entry in the \"Cache\" section.")));
    if (c.current) {                                       // like "Try again" in AI chats: rewrite now taking the reasons into account
      const again = el("button", "", t("Rewrite with reasons")); again.type = "button"; again.dataset.ic = "sparkles";
      again.onclick = () => {
        fbClose(); fixOpen();
        $("fix-text").value = [...reasons.map((x) => (FB_REASONS.find((p) => p[0] === x) || ["", x])[1]), comment].filter(Boolean).join(". ");
      };
      res.append(again);
    }
    if (it.status === "rule_added" || it.status === "pending") {
      const go = el("button", "", t("View rules")); go.type = "button"; go.dataset.ic = "star";
      go.onclick = () => { fbClose(); openSettings("feedback"); };
      res.append(go);
    }
    res.classList.remove("hidden");
    $("fb-send").classList.add("hidden"); $("fb-cancel").textContent = t("Done");
    if (FB.done) FB.done(1);
    if (it.status === "rule_added") toast(t("Rule added from your dislike"), { kind: "ok", target: { settings: "feedback" } });
  } catch (e) {
    $("fb-result").replaceChildren(el("div", "fb-res warn", e.message)); $("fb-result").classList.remove("hidden");
    $("fb-send").disabled = false; $("fb-send").textContent = t("Send");
  }
};
function lastCtx() {
  const l = state.last; if (!l) return null;
  return { mode: l.mode, project: l.project, question: l.cacheQuestion || l.question, answer: currentAnswer(), entry: l.logEntry || "", chat: l.logChat || "",
           topic: l.topic || "", model: l.model || "", score: l.score || 0, cached: l.source === "cache", current: true };
}
const lastScored = (s) => { if (state.last) state.last.score = s; legacyChip($("score-chip"), s); };
$("like").onclick = () => { const c = lastCtx(); if (c) thumb(c, "up", $("like"), $("dislike"), lastScored); };
$("dislike").onclick = () => { const c = lastCtx(); if (c) thumb(c, "down", $("like"), $("dislike"), lastScored); };

// desktop: a narrow strip of section icons on the left, next to it the "Dialog queue" (chat windows) and spending.
// On a phone (≤760px) everything returns to the previous places.
(function queueLayout() {
  const slot = $("q-slot"), foot = $("q-foot"), tabs = $("lg-chats"), usage = $("usage"), cnt = $("q-count");
  if (!slot || !tabs || !usage) return;
  const homeTabs = [tabs.parentNode, tabs.nextSibling], homeUsage = [usage.parentNode, usage.nextSibling];
  document.querySelectorAll("body > header nav button.tab").forEach((b) => {
    const txt = I18N.t((b.childNodes[0] && b.childNodes[0].textContent || "").trim());      // the markup holds the English source text
    if (txt && !b.title) b.title = txt;
    if (txt) b.setAttribute("aria-label", txt);
  });
  const mq = matchMedia("(min-width: 761px)");
  const apply = () => {
    const on = mq.matches;
    document.body.classList.toggle("q-on", on);
    if (on) { if (tabs.parentNode !== slot) slot.append(tabs); if (usage.parentNode !== foot) foot.append(usage); }
    else {
      if (tabs.parentNode !== homeTabs[0]) homeTabs[0].insertBefore(tabs, homeTabs[1]);
      if (usage.parentNode !== homeUsage[0]) homeUsage[0].insertBefore(usage, homeUsage[1]);
    }
    try { notifAnchor(); } catch (e) {}
  };
  apply(); mq.addEventListener("change", apply);
  const count = () => { const n = tabs.querySelectorAll(".win-item").length; cnt.textContent = n ? String(n) : ""; };
  new MutationObserver(count).observe(tabs, { childList: true }); count();
})();
function sideSet(off) {
  document.body.classList.toggle("side-off", off);
  $("side-btn").setAttribute("aria-pressed", String(off));
  try { localStorage.setItem("sideOff", off ? "1" : ""); } catch (e) {}
}
$("side-btn").onclick = () => sideSet(!document.body.classList.contains("side-off"));
try { if (localStorage.getItem("sideOff") === "1") sideSet(true); } catch (e) {}
try { localStorage.removeItem("split"); } catch (e) {}


// ===================== startup =====================
loadBalance(); setInterval(loadBalance, 600000); pollEvents();

fitStick();
renderThemePicker();
renderLayoutOpts();
// "Interface language" selector in the Appearance settings, built here from JS (the language names are never translated).
function renderLangOpt() {
  const anchor = $("opt-width") && $("opt-width").closest(".set-row");
  if (!anchor) return;
  const box = el("div", "seg");
  for (const [code, name] of [["en", "English"], ["ru", "Русский"]]) {
    const b = el("button", "opt-btn", name);
    b.type = "button"; b.dataset.v = code; b.lang = code;
    b.setAttribute("aria-pressed", String(I18N.lang === code));
    b.onclick = () => I18N.setLang(code);          // remembers the choice in the ui_lang cookie and reloads the page
    box.append(b);
  }
  const row = el("div", "set-row");
  row.append(el("div", "set-label", t("Interface language")), box);
  anchor.parentElement.prepend(row);               // first row of the pane: the language must be easy to find
}
renderLangOpt();
// Quick language switch in the header: a tab-styled button that shows the language it will switch to.
(function () {
  const nav = document.querySelector("header nav");
  if (!nav) return;
  const other = I18N.lang === "ru" ? "en" : "ru";
  const b = el("button", "tab", other === "en" ? "English" : "Русский");
  b.id = "nav-lang"; b.type = "button"; b.lang = other; b.setAttribute("data-ic", "globe");
  b.title = t("Interface language");
  b.onclick = () => I18N.setLang(other);
  nav.append(b);
})();
init();

// ---------- Account and access ----------
const AC_EVENTS = { account_delete: t("account deletion"), admin_delete: t("user deletion"), passkey_add: t("sign-in key added"), passkey_delete: t("sign-in key deleted"), passkey_login: t("sign-in by key"), unlock: t("unlock"), login: t("sign-in"), password_ok: t("password correct"), code: t("2FA code entered"), logout: t("sign-out"), password_change: t("password change"), username_change: t("username change"),
  backup_codes: t("new backup codes"), sessions_close: t("sessions closed"), "2fa_enabled": t("2FA enabled"), invite_start: t("invitation"), forbidden: t("access denied"),
  admin_invite: t("invitation created"), admin_block: t("block"), admin_unblock: t("unlock"), admin_reset: t("reset link"), admin_created_cli: t("created by command"), admin_revoke_link: t("link revoked"),  };
function acForm(fields, label, onsubmit) {
  const f = el("form", "ac-form"); f.autocomplete = "off";
  for (const [name, title, type, ac] of fields) {
    const l = el("label", "ac-field"); l.append(el("span", "", title));
    const i = el("input"); i.name = name; i.type = type || "text"; i.autocomplete = ac || "off"; i.maxLength = 128; i.required = true;
    if (name === "code") { i.inputMode = "numeric"; i.maxLength = 20; }
    l.append(i); f.append(l);
  }
  const b = el("button", "primary", label); b.type = "submit"; f.append(b);
  f.onsubmit = async (e) => {
    e.preventDefault(); b.disabled = true;
    try { await onsubmit(Object.fromEntries(new FormData(f).entries())); f.reset(); }
    catch (x) { toast(x.message, { kind: "warn" }); }
    b.disabled = false;
  };
  return f;
}
const AC_REAUTH = [["current_password", t("Current password"), "password", "current-password"], ["code", t("2FA code (or a backup code)"), "text", "one-time-code"]];
function acCodes(list) {
  const box = el("div", "ac-codes"); box.append(el("div", "prow-sub", t("New backup codes. Save them now, they will not be shown again:")), el("pre", "", list.join("\n")));
  return box;
}
let acFlash = "";
// log in portions: a scrolling window, the next 25 records load when scrolled to the end
function acLazyLog(url, line) {
  const box = el("div", "ac-log ac-log-lazy"), end = el("div", "ac-log-end", t("Loading…"));
  box.append(end);
  let before = 0, busy = false, done = false;
  async function more() {
    if (busy || done) return; busy = true;
    try {
      const d = await api("GET", url + (before ? "?before=" + before : ""));
      for (const x of d.log) { end.before(el("div", "ac-logrow" + (x.ok ? "" : " bad"), line(x))); before = x.id; }
      done = !d.more;
      end.textContent = done ? (box.querySelector(".ac-logrow") ? t("That is all the records") : t("No records")) : "";
    } catch (e) { end.textContent = e.message; }
    busy = false;
    if (!done && box.scrollHeight <= box.clientHeight + 8) more();     // the window is not filled yet
  }
  box.addEventListener("scroll", () => { if (box.scrollTop + box.clientHeight > box.scrollHeight - 60) more(); }, { passive: true });
  more();
  return box;
}
// access keys: sign-in by Face ID / Touch ID (the key is stored in the Apple keychain, in Chrome or on the phone)
function acPasskeys() {
  const sec = psec(t("Sign-in with Face ID / Touch ID"), t("The access key (passkey) is stored in the iCloud keychain, in Chrome or in Google and is confirmed by face or fingerprint. ")
    + t("With it you sign in without a password and a code: on the sign-in page there is the \"Sign in with Face ID / Touch ID\" button. Add a key on every device you sign in from."));
  const list = el("div", "pk-list"), formHost = el("div");
  sec.append(list, formHost);
  const fmt = (t) => t ? new Date(t * 1000).toLocaleDateString(uiLocale(), { day: "numeric", month: "short", year: "numeric" }) : I18N.t("never signed in");
  function render(keys) {
    list.replaceChildren();
    if (!keys.length) list.append(el("div", "prow-sub", t("No keys yet: sign-in only with a password and a 2FA code.")));
    for (const k of keys) {
      const row = el("div", "pk-row"); row.dataset.ic = "key";
      const t = el("div", "pk-txt"); t.append(el("b", "", k.name), el("span", "", I18N.t("added ") + fmt(k.created) + I18N.t(" · sign-in: ") + fmt(k.last_used)));
      const del = el("button", "pk-del", ""); del.type = "button"; del.dataset.ic = "trash"; del.setAttribute("aria-label", I18N.t("Delete key")); del.title = I18N.t("Delete key");
      del.onclick = async () => {
        if (!confirm(I18N.t("Delete the key \"") + k.name + I18N.t("\"? You will not be able to sign in from this device with Face ID / Touch ID until you add the key again."))) return;
        try { render((await api("POST", "/api/account/passkeys/" + k.id + "/delete", {})).passkeys); toast(I18N.t("Key deleted"), { kind: "ok" }); } catch (e) { toast(e.message, { kind: "err" }); }
      };
      row.append(t, del); list.append(row);
    }
  }
  if (!(window.Passkey && window.Passkey.supported)) {
    formHost.append(el("div", "prow-sub", t("This browser does not support access keys. Add the key in Safari or Chrome on a phone or a computer.")));
  } else {
    formHost.append(acForm([["code", t("2FA code (to confirm it is you)"), "text", "one-time-code"]], t("Add a key on this device"), async (v) => {
      const b = await api("POST", "/api/account/passkeys/begin", { code: v.code });
      const credential = await window.Passkey.create(b.options);
      render((await api("POST", "/api/account/passkeys/finish", { ticket: b.ticket, credential })).passkeys);
      toast(t("Key added: now you can sign in with Face ID / Touch ID"), { kind: "ok" });
    }));
  }
  api("GET", "/api/account/passkeys").then((d) => render(d.passkeys)).catch((e) => list.replaceChildren(el("div", "notice err", e.message)));
  return sec;
}
async function loadAccountPane() {
  const host = $("pane-account"); if (!host) return;
  let d;
  try { d = await api("GET", "/api/account"); } catch (e) { host.replaceChildren(el("div", "notice err", e.message)); return; }
  host.replaceChildren();
  if (acFlash) {
    const ok = el("div", "ac-done"); ok.dataset.ic = "check"; ok.append(acFlash); host.append(ok); acFlash = "";
    requestAnimationFrame(() => ok.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }
  const me = psec(t("You are signed in as ") + d.username, (d.role === "admin" ? t("Administrator. ") : t("User. ")) + t("Backup codes left: ") + d.backup_left + t(". The username, password and codes can be changed only after entering the current password and a 2FA code."));
  const out = pbtn(t("Sign out"), "x", async () => { await api("POST", "/auth/logout", {}); location.href = "/login"; });
  me.append(out); host.append(me);
  host.append(acPasskeys());
  const grid = el("div", "ac-grid");
  const s1 = psec(t("Change username"), t("3–32 characters: Latin letters, digits, dot, hyphen, underscore."));
  s1.append(acForm([["new_username", t("New username"), "text", "username"], ...AC_REAUTH], t("Change username"), async (v) => {
    const r = await api("POST", "/api/account/username", v);
    acFlash = t("Username changed. New username: ") + r.username + t(". Use it the next time you sign in.");
    toast(t("Username changed: ") + r.username, { kind: "ok" }); loadAccountPane();
  }));
  const s2 = psec(t("Change password"), t("From 12 to 128 characters, a phrase is convenient. After the change all other sessions will end."));
  s2.append(acForm([["new_password", t("New password"), "password", "new-password"], ...AC_REAUTH], t("Change password"), async (v) => {
    const r = await api("POST", "/api/account/password", v);
    if (r.csrf) { CSRF = r.csrf; const m = document.querySelector('meta[name="csrf-token"]'); if (m) m.content = r.csrf; }
    acFlash = t("Password changed ") + new Date().toLocaleTimeString(uiLocale(), { hour: "2-digit", minute: "2-digit" }) + t(". Sign-ins on other devices were ended, this session keeps working.");
    toast(t("Password changed"), { kind: "ok" }); loadAccountPane();
  }));
  const s3 = psec(t("Backup codes"), t("Issue 10 new codes. The old ones will stop working."));
  const codesHost = el("div");
  s3.append(acForm(AC_REAUTH, t("Issue new codes"), async (v) => { const r = await api("POST", "/api/account/backup-codes", v); codesHost.replaceChildren(acCodes(r.backup_codes)); }), codesHost);
  grid.append(s1, s2, s3); host.append(grid);
  const ss = psec(t("Active sessions"), t("Where you are signed in now. A closed session stops working at once."));
  for (const x of d.sessions) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", (x.current ? t("This session · ") : "") + (x.ua || t("unknown browser")).slice(0, 80)), el("div", "prow-sub", "IP " + x.ip + t(" · sign-in ") + fmtWhen(x.created) + t(" · activity ") + fmtWhen(x.seen)));
    row.append(main);
    if (!x.current) row.append(pbtn(t("Close"), "x", async () => { await api("POST", "/api/account/sessions/close", { id: x.id }); loadAccountPane(); }));
    ss.append(row);
  }
  if (d.sessions.length > 1) ss.append(pbtn(t("Close all except this one"), "x", async () => { const r = await api("POST", "/api/account/sessions/close", { id: "others" }); toast(t("Sessions closed: ") + r.closed, { kind: "ok" }); loadAccountPane(); }, "danger"));
  host.append(ss);
  const lg = psec(t("Sign-in log"), t("The latest events of your account."));
  lg.append(acLazyLog("/api/account/log", (x) => fmtWhen(x.t) + " · " + (AC_EVENTS[x.event] || x.event) + (x.ok ? "" : t(" (failed)")) + " · " + x.ip));
  host.append(lg);
  if (d.role !== "admin") {
    const del = psec(t("Delete account"), t("The account, the sign-in keys and all sessions will be deleted forever, it cannot be restored. Confirm with the password and a 2FA code."));
    const f = acForm(AC_REAUTH, t("Delete the account forever"), async (v) => {
      if (!confirm(t("Really delete the account ") + d.username + t("? This cannot be undone."))) return;
      await api("POST", "/api/account/delete", v); location.href = "/login";
    });
    const b = f.querySelector("button[type=submit]"); b.classList.remove("primary"); b.classList.add("danger-fill");
    del.append(f); host.append(del);
  }
  if (d.role === "admin") loadAdminSection(host);
}
async function loadAdminSection(host) {
  let d;
  try { d = await api("GET", "/api/admin/users"); } catch (e) { return; }
  const sec = psec(t("Users"), t("Registration is closed: a new person signs in only by a one-time invitation link (24 hours). If a user lost their phone, issue them a reset link."));
  const inv = el("div", "ac-inv");
  const role = el("select"); role.append(new Option(t("User"), "user"), new Option(t("Administrator"), "admin"));
  const note = el("input"); note.placeholder = t("For whom (optional)"); note.maxLength = 100;
  const linkBox = el("div");
  inv.append(role, note, pbtn(t("Create invitation"), "plus", async () => {
    const r = await api("POST", "/api/admin/invite", { role: role.value, note: note.value.trim() });
    const i = el("input"); i.readOnly = true; i.value = r.link; i.className = "ac-link"; i.onclick = () => i.select();
    linkBox.replaceChildren(el("div", "prow-sub", t("The link works for 24 hours and once. Pass it on in person, not in a shared chat:")), i);
    try { await navigator.clipboard.writeText(r.link); toast(t("Link copied"), { kind: "ok" }); } catch (e) {}
    note.value = "";
  }, "primary"));
  sec.append(inv, linkBox);
  for (const u of d.users) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", u.username + (u.role === "admin" ? t(" · administrator") : "")), el("div", "prow-sub", (u.blocked ? t("blocked") : u.active ? t("active") : t("did not finish setup")) + t(" · created ") + fmtWhen(u.created)));
    const acts = el("div", "prow-tags");
    acts.append(pbtn(t("Reset link"), "refresh", async () => {
      if (!confirm(t("Issue a password and 2FA reset link for ") + u.username + t("? Their current sessions will end."))) return;
      const r = await api("POST", "/api/admin/users/" + u.id + "/reset", {});
      prompt(t("Reset link (24 hours, once):"), r.link);
    }));
    acts.append(pbtn(u.blocked ? t("Unblock") : t("Block"), u.blocked ? "check" : "x", async () => {
      if (!u.blocked && !confirm(t("Block ") + u.username + t("? All their sessions will end."))) return;
      try { await api("POST", "/api/admin/users/" + u.id + "/" + (u.blocked ? "unblock" : "block"), {}); loadAccountPane(); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, u.blocked ? "" : "danger"));
    if (u.role !== "admin") acts.append(pbtn(t("Delete"), "trash", async () => {
      if (!confirm(t("Delete the account ") + u.username + t(" forever? Their sessions, sign-in keys and links will be deleted. This cannot be undone."))) return;
      try { await api("POST", "/api/admin/users/" + u.id + "/delete", {}); toast(t("Account ") + u.username + t(" deleted"), { kind: "ok" }); loadAccountPane(); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "danger"));
    main.append(acts); row.append(main); sec.append(row);
  }
  if (d.links.length) {
    sec.append(el("div", "prow-sub", t("Active links:")));
    for (const l of d.links) {
      const row = el("div", "prow"), main = el("div", "prow-main");
      main.append(el("div", "prow-sub", (l.kind === "invite" ? t("Invitation (") + l.role + ")" : t("Reset for ") + (l.username || "?")) + (l.note ? " · " + l.note : "") + t(" · until ") + fmtWhen(l.expires)));
      row.append(main, pbtn(t("Revoke"), "x", async () => { await api("POST", "/api/admin/links/" + l.id + "/revoke", {}); loadAccountPane(); }));
      sec.append(row);
    }
  }
  host.append(sec);
  const lg = psec(t("Security log"), t("All sign-ins, failures and administrator actions. Records cannot be deleted from the interface."));
  lg.append(acLazyLog("/api/admin/log", (x) => fmtWhen(x.t) + " · " + (x.username || "—") + " · " + (AC_EVENTS[x.event] || x.event) + (x.ok ? "" : t(" (failed)")) + " · " + x.ip + (x.detail ? " · " + x.detail : "")));
  host.append(lg);
}
