// Вход: CSRF-токен из страницы добавляется к каждому запросу, меняющему данные; если сессия кончилась, открывается вход.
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

// ---------- значки ----------
// Значок ставится атрибутом data-ic="имя" на любой элемент: он рисуется перед текстом (псевдоэлементом ::before),
// поэтому не пропадает, когда скрипт меняет текст кнопки. Новый значок: добавить строку в ICONS.
const ICONS = {
  "thumbs-up": '<path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
  "thumbs-down": '<path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>',
  bot: '<rect x="4" y="8" width="16" height="12" rx="2"/><path d="M12 8V4"/><circle cx="12" cy="3" r="1"/><path d="M9 13v1"/><path d="M15 13v1"/><path d="M2 14h2"/><path d="M20 14h2"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
  ticket: '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/><path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>',
  cap: '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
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
// Пока вы пользуетесь сайтом (тапы, клавиши, прокрутка), раз в 2 минуты сервер узнаёт, что вы здесь: код 2FA спросится
// только после 10 минут настоящего бездействия, а не посреди работы, когда долго пишете или читаете без запросов к серверу.
(function keepAlive() {
  let active = false;
  for (const ev of ["pointerdown", "keydown", "input", "wheel", "touchstart", "scroll"]) document.addEventListener(ev, () => { active = true; }, { passive: true, capture: true });
  setInterval(() => {
    if (!active || document.hidden) return;
    active = false;
    fetch("/api/version", { credentials: "same-origin" }).then((r) => { if (r.status === 401) location.href = "/login"; }).catch(() => {});
  }, 2 * 60 * 1000);
})();
// Вернулись на вкладку после 10+ минут: сразу проверяем доступ, и если сайт закрылся, откроется страница ввода кода, а не ошибка при первом действии.
(function lockCheck() {
  let hiddenAt = 0;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (hiddenAt && Date.now() - hiddenAt > 10 * 60 * 1000) fetch("/api/version", { credentials: "same-origin" }).then((r) => { if (r.status === 401) location.href = "/login"; }).catch(() => {});
    hiddenAt = 0;
  });
})();
// значки на уже существующих элементах: селектор -> имя значка
const ICON_MAP = {
  "body > header h1": "bot", "#nav-answer": "chat", "#nav-ticket": "ticket", "#nav-assistant": "bulb", "#nav-training": "play", "#nav-cache": "database", "#nav-settings": "settings",
  '[data-mode="chat"]': "chat", '[data-mode="email"]': "mail",
  "#attach, #t-attach, #tu-attach, #as-attach": "image", "#web-btn": "globe", "#think-btn": "brain", "#ask, #tu-go, #as-go": "send", "#t-go": "sparkles",
  "#nav-notif": "bell", "#copy, #t-copy-title, #t-copy-desc, #t-copy-all": "copy", "#save": "database", "#edit": "pencil", "#retry": "refresh", 
  '[data-tu="chat"]': "chat", '[data-tu="code"]': "code", '[data-tu="quiz"]': "checks", '[data-tu="idea"]': "bulb", '[data-tu="progress"]': "chart",
  "#tu-memory": "brain", "#tu-clear, #c-clear, #ch-clear": "trash", "#tu-new": "sparkles", "#tu-hist": "clock",
  "#like": "thumbs-up", "#dislike": "thumbs-down", "#rw-translate": "languages", "#rw-undo": "undo", "#pr-ask": "chat", "#pr-check": "play", "#pr-finish": "check", "#or-refresh, #zoom-reset": "refresh", "#s-reset": "trash",
};
// на телефоне подсказка про Ctrl+V бессмысленна
if (matchMedia("(pointer: coarse)").matches) document.querySelectorAll("textarea[placeholder]").forEach((t) => { t.placeholder = t.placeholder.replace(/\s*\((скриншот|фото)[^)]*Ctrl\+V\)/i, "").replace(/\s*\(скриншот[^)]*\)/i, ""); });
for (const [selector, name] of Object.entries(ICON_MAP)) {
  document.querySelectorAll(selector).forEach((node) => { if (!node.dataset.ic) node.dataset.ic = name; });
}


// ---------- общие помощники ----------
// Ответ потоком: сервер присылает строки JSON (delta, reset, result, error). Текст показывается по мере написания.
async function askStream(body, onEvent) {
  let response;
  try {
    response = await fetch("/api/answer/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (e) {
    throw new Error("Нет связи с локальным сервером. Проверьте, что python app.py запущен.");
  }
  if (!response.ok || !response.body) {                       // старый браузер или сбой: обычный запрос целиком
    let data = null;
    try { data = await response.json(); } catch (e) { /* не JSON */ }
    if (!response.ok) throw new Error((data && data.error) || "Ошибка сервера " + response.status);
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
  if (!result) throw new Error("Ответ оборвался. Попробуйте ещё раз.");
  return result;
}

// Подпись автора «by 1kdev» (LICENSE, раздел 2, и NOTICE). Без неё интерфейс не работает.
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
  box.innerHTML = '<div style="max-width:560px;margin:auto"><h1>Сайт остановлен</h1><p>Удалена или скрыта подпись автора <b>by 1kdev</b> ' +
    '(<a href="https://github.com/1kdev">github.com/1kdev</a>). Её требует лицензия (LICENSE, раздел 2). Верните подпись, чтобы сайт снова работал.</p></div>';
  document.body.replaceChildren(box);
}
setInterval(() => { if (!authorOk()) authorStop(); }, 3000);
async function api(method, url, body) {
  if (!authorOk()) { authorStop(); throw new Error("Удалена подпись автора by 1kdev, которую требует лицензия."); }
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new Error("Нет связи с локальным сервером. Проверьте, что python app.py запущен.");
  }
  let data = null;
  try { data = await response.json(); } catch (e) { /* не JSON */ }
  if (!response.ok) throw new Error((data && data.error) || "Ошибка сервера " + response.status);
  return data;
}

function showError(message) {
  const box = $($("view-ticket").classList.contains("hidden") ? "error" : "t-error");   // на экране тикетов своя плашка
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
const fmt = (n) => Number(n).toLocaleString("ru-RU");

let lastUsage = null;
function renderUsage(u) {
  $("u-total").textContent = fmt(u.total_tokens);
  $("u-cost").textContent = "$" + u.cost_usd.toFixed(4);
  $("u-bar").style.width = (u.current_million / 10000) + "%";
  $("u-million").textContent = fmt(u.current_million) + " из 1 000 000";
  $("u-extra").textContent = u.limit ? "лимит " + fmt(u.limit) : "";
  lastUsage = u;
  const pct = u.prompt_tokens ? Math.round(100 * (u.cached_tokens || 0) / u.prompt_tokens) : 0;
  document.querySelectorAll(".cache-stat").forEach((n) => { n.textContent = u.prompt_tokens ? "Из кэша: " + pct + "% входа (" + fmt(u.cached_tokens || 0) + " из " + fmt(u.prompt_tokens) + " токенов)" : "Запросов ещё не было"; });
  if (isOpen() && SEC_PANES[curSection].includes("stats")) drawStats();
}


// ---------- загрузка ----------
async function loadStatus() {
  const s = await api("GET", "/api/status");
  renderUsage(s.usage);
  const warnings = [];
  const admin = (document.querySelector('meta[name="role"]') || {}).content === "admin";
  if (!s.api_ready) warnings.push(admin ? "Не задан ключ OpenRouter: впишите его в разделе «Настройки»." : "Модель пока не подключена: администратор ещё не вписал ключ OpenRouter.");
  if (s.empty_files.length && admin) warnings.push("Пустые тексты (модель будет отвечать без них): " + s.empty_files.join(", "));
  $("warnings").replaceChildren(...warnings.map((w) => el("div", "notice warn", w)));
  return s;
}

async function init() {
  try {
    const s = await loadStatus();
    for (const p of s.projects) $("project").add(new Option(p.name, p.name));
    $("t-project").add(new Option("— не указан —", ""));
    for (const p of s.projects) $("t-project").add(new Option(p.name, p.name));
    for (const g of s.groups) $("c-group").add(new Option(g, g));

    const saved = localStorage.getItem("project");
    if (saved && s.projects.some((p) => p.name === saved)) $("project").value = saved;

    const savedT = localStorage.getItem("tProject");
    if (savedT && s.projects.some((p) => p.name === savedT)) $("t-project").value = savedT;
    lgLoad();
  } catch (e) { showError(e.message); }
}

// ---------- экран «Ответ» ----------
document.querySelectorAll("[data-mode]").forEach((btn) => {
  btn.onclick = () => {
    if (state.mode === btn.dataset.mode) return;
    winStash(); shownKey = null;      // черновик остаётся у окна, из которого уходим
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
// Проект запоминает само окно: у каждой вкладки он свой. Выбор хранится и здесь (wins), и на сервере:
// локальная запись главнее, потому что ответ сервера со списком окон может прийти раньше, чем он сохранит выбор.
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
  $("edit").dataset.tip = on ? "Готово: применить правку" : "Править текст вручную";
  $("edit").setAttribute("aria-label", on ? "Готово" : "Править текст");
  if (on) $("answer-edit").focus();
  else $("answer-view").textContent = $("answer-edit").value;
}

function currentAnswer() { return $("answer-edit").value.trim(); }

let waitTimer = null;

// статистика свёрнута до «31.5 с · $0.0013», по клику раскрывается целиком (токены, кэш, из чего сложилось время)
function statShort(tokens, seconds, fromCache) {
  const p = [];
  if (seconds != null) p.push(seconds + " с");
  if (tokens && tokens.cost != null && !fromCache) p.push("$" + Number(tokens.cost).toFixed(4));
  else if (fromCache) p.push("из кэша");
  return p.join(" · ") || "статистика";
}
function statToggle(node, full, short) {
  let open = false;
  node.classList.add("stat-toggle");
  node.title = "Нажмите, чтобы показать или скрыть подробности";
  const paint = () => { node.textContent = (open ? full : short) + (open ? "  ▴" : "  ▾"); };
  node.onclick = () => { open = !open; paint(); };
  paint();
}
// «вход 12 345 · выход 130 · $0.00123 · 3.4 с»: один формат и для текущего ответа, и для истории
function statsText(tokens, seconds, fromCache, timing) {
  const p = [];
  if (fromCache && !tokens) p.push("токены не тратились");
  else if (tokens) {
    if (fromCache) p.push("служебный запрос (тема)");
    p.push("вход " + fmt(tokens.prompt_tokens || 0) + " (из кэша " + fmt(tokens.cached_tokens || 0) + ")");
    p.push("выход " + fmt(tokens.completion_tokens || 0));
    if (tokens.cost != null) p.push("$" + Number(tokens.cost).toFixed(5));
  }
  if (seconds != null) p.push(seconds + " с");
  if (timing && !fromCache) {                           // из чего сложилось время: подготовка, ожидание первого слова, остальная генерация, доделки после ответа
    const t = [];
    if (timing.prep > 0.5) t.push("подготовка " + timing.prep + (timing.prep > 3 && timing.search != null ? " [поиск по базе " + timing.search + ", язык " + timing.lang + "]" : ""));
    if (timing.first != null) t.push("до 1-го слова " + timing.first);
    if (timing.model != null && timing.first != null && timing.model - timing.first > 0.5) t.push("текст " + (timing.model - timing.first).toFixed(1));
    if (timing.after > 0.5) t.push("после " + timing.after);
    if (t.length) p.push("(" + t.join(" + ") + " с)");
  }
  return p.join(" · ");
}

// «Думаю…»: в карточке ответа остаётся только вопрос и анимация, как в чате с наставником
function quoteText(t) { t = (t || "").replace(/\s+/g, " ").trim(); return "↩ В ответ на: «" + t.slice(0, 120) + (t.length > 120 ? "…" : "") + "»"; }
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
  $("user-bubble").textContent = (question || "") + (n ? "\n📎 Скриншотов: " + n : "");
  setQuote(w0 && w0.pending ? w0.pending.replyTo : null);
  t0 = t0 || Date.now();
  const tick = () => { const sec = Math.floor((Date.now() - t0) / 1000); $("wait-text").textContent = sec ? "Думаю… " + sec + " с" : "Думаю…"; };
  tick();
  waitTimer = setInterval(tick, 1000);
  res.classList.remove("hidden");
}

// ---------- несколько запросов сразу ----------
// У каждого окна (вкладки) своё состояние: идущий запрос, последний ответ, черновик вопроса, картинки, ошибка.
// Запрос привязан к окну, из которого отправлен: пока он идёт, можно открыть другое окно (и другой проект)
// и спросить там. Ответ попадает только в своё окно, данные окон не смешиваются.
const wins = {};                                   // "режим:окно" -> состояние
const winKey = (mode, id) => mode + ":" + id;
const win = (key) => (wins[key] = wins[key] || { draft: "", images: [] });
const curKey = () => { const d = lg[state.mode]; return d && d.current ? winKey(state.mode, d.current) : null; };
const busyNow = () => { const k = curKey(); return !!(k && wins[k] && wins[k].pending); };
let shownKey = null, shownR = null, shownPending = null;     // что сейчас нарисовано на экране

// уходим из окна: запоминаем черновик, картинки и правки ответа
function winStash() {
  if (!shownKey) return;
  const w = win(shownKey);
  w.draft = $("question").value; w.images = attached.slice();
  if (w.r && shownR === w.r && !w.pending) {
    const text = currentAnswer();
    if (text && text !== w.r.answer) { w.r = { ...w.r, answer: text, unknown: false }; }
  }
}

// рисует состояние открытого окна: проект, черновик, идущий запрос или последний ответ
// пока модель пишет, текст ответа растёт прямо в пузыре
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
  // проект окна: выбранный в нём; иначе проект его последнего ответа; иначе тот, что выбран сейчас
  const lastEntry = d.entries && d.entries.length ? d.entries[d.entries.length - 1].project : "";
  let proj = [w.project, c && c.project, lastEntry].find(known);
  if (!proj) {
    // у окна ещё нет своего проекта: закрепляем за ним текущий, чтобы он не менялся вслед за другими вкладками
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
  if (w.pending) $("ask").innerHTML = '<span class="spinner"></span>Думаю…'; else $("ask").textContent = "";
  lgTabsRender(); lgListRender();
  renderReplyChip();
}

// ---------- «Ответить на это»: клиент отвечает на конкретное сообщение ИИ ----------
// ID выбранного ответа связывает новую реплику с её веткой в истории.
function renderReplyChip() {
  const k = curKey(), w = k ? wins[k] : null, rt = w && w.replyTo;
  $("reply-chip").classList.toggle("hidden", !rt);
  if (rt) $("reply-chip-text").textContent = "Ответ на сообщение: «" + rt.answer.replace(/\s+/g, " ").slice(0, 90) + (rt.answer.length > 90 ? "…" : "") + "»";
}
function setReplyTo(answer, question, entryId) {
  const k = curKey(); if (!k || !answer.trim()) return;
  win(k).replyTo = { answer: answer.trim(), question: (question || "").trim(), entry_id: entryId || undefined };
  renderReplyChip();
  $("question").focus({ kbForce: true });                // «Ответить» нажато пальцем: клавиатура нужна сразу
}
$("reply-chip-x").onclick = () => { const k = curKey(); if (k) win(k).replyTo = null; renderReplyChip(); $("question").focus(); };
const replyFloat = el("button", "reply-float", "↩ Ответить");
replyFloat.type = "button"; replyFloat.id = "reply-float"; replyFloat.title = "Продолжить ветку этого сообщения";
document.body.append(replyFloat);
let rfTarget = null, rfTimer = 0;
const rfHide = () => { replyFloat.style.display = "none"; rfTarget = null; };
function rfOver(e) {
  const a = e.target.closest && e.target.closest(".lg-entry > .answer, #answer-view");
  if (!a || a.closest(".hidden") || !a.textContent.trim() || a.textContent.startsWith("(ответа не было")) return;
  clearTimeout(rfTimer); rfTarget = a;
  const r = a.getBoundingClientRect();
  replyFloat.style.display = "block";
  // справа от рамки сообщения, на уровне её верха; если места нет (длинное сообщение), то внутри правого верхнего угла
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

// ---------- подсказка проекта: похоже ли обращение на другой проект (локально, без токенов) ----------
let phTimer = 0, phSeq = 0, phDismissed = "";
function showProjHint(h, afterResult) {
  const box = $("proj-hint");
  if (!h || !h.candidates || !h.candidates.length || h.project === phDismissed) { box.classList.add("hidden"); return; }
  const cur = $("project").value;
  box.replaceChildren();
  const t = el("span", "ph-text"); t.append("Похоже на другой проект: " + h.candidates.join(" или ") + ". Сейчас выбран " + cur + ".");
  box.append(t);
  // после ответа: переключение без повторного вопроса оставило бы ответ и «В кэш» за прежним проектом, поэтому вопрос задаётся заново
  for (const c of h.candidates) box.append(pbtn(afterResult ? "Переключить на " + c + " и спросить заново" : "Переключить на " + c, "", () => {
    $("project").value = c; $("project").dispatchEvent(new Event("change")); box.classList.add("hidden");
    if (afterResult && state.last) { state.last.project = c; const w = win(curKey()); if (w.last) w.last.project = c; ask(true); }
  }, "primary"));
  const x = pbtn("", "x", () => { phDismissed = h.project; box.classList.add("hidden"); }); x.className = "ph-x"; x.title = "Скрыть подсказку";
  box.append(x); box.classList.remove("hidden");
}
// Пока оператор смотрит на вставленный вопрос, сервер заранее считает его вектор для поиска: ответ потом начинается на 1-3 секунды раньше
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
    try { const r = await api("POST", "/api/project/guess", { text, current: $("project").value }); if (seq === phSeq) showProjHint(r.hint); } catch (e) { /* подсказка не обязательна */ }
  }, 600);
}
$("question").addEventListener("input", projHintSoon);
// поле вопроса растёт вместе с текстом, но не выше 30% экрана (дальше появляется прокрутка)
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
  if (w.pending) return;                       // в этом окне запрос уже идёт; в других окнах спрашивать можно
  // «Спросить модель» повторяет тот же запрос: тот же текст, проект и картинки
  const prev = skipCache ? w.last : null;
  const question = prev ? prev.question : $("question").value.trim();
  const images = prev ? prev.images : attached.slice();
  if (!question && !images.length) { showError("Вставьте вопрос клиента."); return; }
  const project = prev ? prev.project : $("project").value;
  w.error = "";
  const replyTo = prev ? (prev.replyTo || null) : (w.replyTo || null);       // «Ответить на это»: клиент отвечает на конкретное сообщение
  if (!prev) { w.replyTo = null; if (curKey() === key) renderReplyChip(); }
  w.pending = { question, images, t0: Date.now(), prev, replyTo };
  if (!prev) {            // отправлено: поле ввода и вложения очищаются сразу (при ошибке вернутся)
    w.draft = ""; w.images = [];
    if (curKey() === key) { $("question").value = ""; qFit(); attached.length = 0; renderThumbs(); }
  }
  // новый вопрос: прошлый ответ уходит в историю окна.
  // повтор: ответ из кэша исчезает, в историю он не попадает, его заменит ответ модели
  if (!prev) { w.r = null; w.last = null; }
  $("proj-hint").classList.add("hidden"); phDismissed = "";
  if (curKey() === key) { winShow(); fresh($("user-bubble"), "user"); fresh($("wait-row"), "ai"); convToLatest(); }
  const here = () => curKey() === key;         // оператор всё ещё смотрит в это окно?
  try {
    const r = await askStream({
      mode, project, question, images, skip_cache: !!skipCache, chat, web: webSearchOn(), think: thinkOn(),
      replace_entry: prev && prev.logEntry ? prev.logEntry : null,
      reply_to: replyTo || undefined,
    }, (ev) => {
      if (!w.pending) return;
      w.pending.partial = ev.event === "delta" ? (w.pending.partial || "") + ev.text : "";   // reset: ответ начат заново
      if (here()) streamPaint(w);
    });
    w.last = { mode, project, question, images, source: r.source, cacheId: r.cache_id, cacheQuestion: r.client_question || "",
               logChat: r.log ? r.log.chat : null, logEntry: r.log ? r.log.entry : null, shot: r.screenshot_text || "",
               language: r.language || "", topic: r.topic || "", tone: r.tone || "", model: r.model || "",
               original: r.source === "cache" || r.unknown ? "" : (r.answer || ""), replyTo };
    w.r = r; w.pending = null;
    if (r.usage) renderUsage(r.usage);
    if (here()) {
      if (prev && lg[mode]) lg[mode].entries = lg[mode].entries.filter((e) => e.id !== prev.logEntry);   // без мигания дублем
      winShow();
      fresh($("answer-view"), "ai"); convToLatest();
      // запись появилась в истории окна: перечитываем его, если оператор за это время не ушёл в другое окно
      if (r.log) api("GET", "/api/chatlog/" + mode + "?chat=" + r.log.chat).then((v) => { if (here()) lgApply(mode, v); }).catch(() => {});
    } else {
      // ответ пришёл в окно, которое сейчас не открыто: помечаем вкладку, открытое окно не трогаем
      w.unread = true;
      const c = lg[mode] && lg[mode].chats.find((x) => x.id === chat);
      if (c) { c.count = (c.count || 0) + 1; if (c.title === "Новое окно") c.title = (r.topic ? topicTitle(r.topic) : question.slice(0, 40)) || c.title; }
      if (mode === state.mode) lgTabsRender();
      modeMarks();
    }
  } catch (e) {
    w.pending = null;
    w.error = e.message;
    if (!prev && !w.draft) {            // не отправилось: вопрос и картинки возвращаются в поле ввода
      w.draft = question; w.images = images;
      if (!w.replyTo) w.replyTo = replyTo;
      if (here() && !$("question").value) { $("question").value = question; qFit(); attached.length = 0; attached.push(...images); renderThumbs(); }
    }
    if (here()) winShow(); else { w.unread = true; if (mode === state.mode) lgTabsRender(); modeMarks(); }
  }
}

// точка на кнопках «Чат» / «Email», если в окнах другого режима идёт запрос или ждёт непрочитанный ответ
function modeMarks() {
  document.querySelectorAll("[data-mode]").forEach((b) => {
    const mine = Object.keys(wins).filter((k) => k.startsWith(b.dataset.mode + ":")).map((k) => wins[k]);
    const other = b.dataset.mode !== state.mode;
    b.classList.toggle("has-busy", other && mine.some((x) => x.pending));
    b.classList.toggle("has-unread", other && mine.some((x) => x.unread));
  });
}

const SRC_KIND = { kb: "База знаний", script: "Шаблон", saved: "Сохранённый ответ", cache: "Кэш", rules: "Правила", full: "Всё сразу" };
const TONE = { angry: "Клиент раздражён", upset: "Клиент расстроен", urgent: "Срочно", grateful: "Клиент благодарен" };
function showResult(r) {
  const fromCache = r.source === "cache";
  const badge = $("badge");
  if (fromCache) { badge.className = "badge cache"; badge.textContent = "из кэша · совпадение " + r.score + "%"; }
  else if (r.unknown) { badge.className = "badge unknown"; badge.textContent = "НЕ_ЗНАЮ"; }
  else { badge.className = "badge model"; badge.textContent = "модель" + (r.think ? " · размышление" : "") + (Array.isArray(r.verify) && r.verify.length ? " · есть замечания" : ""); }

statToggle($("tokens"), statsText(r.tokens, r.seconds, fromCache, r.timing) + (r.context_used ? " · контекст: " + r.context_used + " отв." : "")
    + (r.provider ? " · " + (r.model || "").split("/").pop() + " (" + r.provider + ")" : "")
    + (r.fallback ? " · ответила запасная модель" : "")
    + (r.think ? " · с размышлением" : "")
    + (Array.isArray(r.verify) ? (r.verify.length ? " · замечания проверки (ответ не менялся): " + r.verify.join(" | ") : " · проверка ответа: замечаний нет") : "")
    + ((r.prompt_parts || []).length ? " · из чего запрос (≈ токенов): " + r.prompt_parts.map((p) => p[0] + " " + fmt(p[1])).join(", ") : "")
    + (r.search_fallback ? " · ВНИМАНИЕ: поиск по базе не сработал (" + r.search_fallback + "), статьи подобраны по словам" : "")
    + ({ rewritten: " · длина: ответ переписан под диапазон", rejected_size: " · длина: переписывание тоже не уложилось, оставлен исходный ответ",
         rejected_layout: " · длина: переписанный текст потерял абзацы, оставлен исходный", error: " · длина: переписать не удалось" }[r.fit] || ""), statShort(r.tokens, r.seconds, fromCache));
  const used = r.used_saved || [], srcs = r.sources || [];
  if (srcs.length) {
    // «откуда взят ответ»: то, что и так выбрано при сборке запроса, токены не тратятся
    $("used-block").classList.remove("hidden");
    $("used-title").textContent = "Источники ответа: " + srcs.length;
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
    $("used-title").textContent = "Опиралась на сохранённые ответы: " + used.length;
    $("used-text").textContent = used.map((q) => "• " + q).join("\n");
  }
  discClose();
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
  $("user-bubble").textContent = (state.last.question || "") + (n ? "\n📎 Скриншотов: " + n : "");
  setQuote(state.last.replyTo);
  curLang = r.language || ""; rwBefore = null;                      // язык нужен проверке ответа, rwBefore: текст до правок «Короче» и т.п.
  $("rw-undo").classList.add("hidden"); $("translate-box").classList.add("hidden");
  const tp = r.topic || (state.last && state.last.topic) || "";
  $("topic").textContent = tp ? "Тема: " + topicTitle(tp) : ""; $("topic").classList.toggle("hidden", !tp);
  const tn = r.tone || (state.last && state.last.tone) || "";
  $("tone").className = "tone-chip " + tn + (TONE[tn] ? "" : " hidden"); $("tone").textContent = TONE[tn] || "";
  showProjHint(r.project_hint, true);
  const sc = state.last && state.last.score; legacyChip($("score-chip"), sc); thumbPaint($("like"), $("dislike"), sc);
  document.querySelector(".msg-assist").classList.toggle("hidden", !!r.unknown);
  runCheck();
  $("result").classList.remove("hidden");
  convBottom();
}

// сворачиваемые пояснения под вопросом: нажатие выдвигает текст, повторное задвигает
function discClose() {
  document.querySelectorAll("#result .disc").forEach((d) => { d.classList.remove("open"); d.querySelector(".disc-btn").setAttribute("aria-expanded", "false"); });
}
document.querySelectorAll(".disc-btn").forEach((b) => {
  b.onclick = () => { const open = b.parentElement.classList.toggle("open"); b.setAttribute("aria-expanded", String(open)); };
});

// Высота беседы считается от её места на странице: страница не прокручивается, листается только сама беседа
function convFit() { const c = $("conv"); if (c) c.style.height = ""; }   // высоту беседы задаёт раскладка (flex)
function convBottom() { const c = $("conv"); if (c) c.scrollTop = c.scrollHeight; }
// Новое сообщение всегда в поле зрения: короткий обмен прокручивается вниз, длинный (выше окна) показывается с начала вопроса.
function convToLatest() {
  requestAnimationFrame(() => {
    const c = $("conv"), r = $("result");
    if (!c) return;
    if (!r || r.classList.contains("hidden")) { convBottom(); return; }
    const cr = c.getBoundingClientRect(), rr = r.getBoundingClientRect();
    c.scrollTo({ top: rr.height > c.clientHeight - 24 ? c.scrollTop + (rr.top - cr.top) - 10 : c.scrollHeight, behavior: "smooth" });
  });
}
// Запускает анимацию «пузырь + подсветка» заново, даже если класс уже стоял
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

// ответ скопирован: сервер запоминает разницу между черновиком модели и отправленным (токены не тратятся)
function sentNote(l, text) {
  if (!l || !l.original || !text) return;
  api("POST", "/api/answer/sent", { mode: l.mode, project: l.project, question: l.question || "", original: l.original, final: text,
                                    entry: l.logEntry || "", chat: l.logChat || "", topic: l.topic || "" }).catch(() => {});
}
$("copy").onclick = async () => {
  const text = currentAnswer();
  if (!text) { flash("Ответ пустой"); return; }
  try { await navigator.clipboard.writeText(text); flash("Скопировано" + (checkWarns ? ". Но в проверке выше есть замечания" : "")); lgSync(); sentNote(state.last, text);
        $("copy").dataset.ic = "check"; setTimeout(() => { $("copy").dataset.ic = "copy"; }, 1500); }
  catch (e) { flash("Не удалось скопировать, выделите текст вручную"); }
};

$("save").onclick = async () => {
  const answer = currentAnswer();
  if (!answer) { flash("Сначала впишите ответ"); return; }
  const last = state.last;
  let target = last.project;
  if (last.source !== "cache" && $("project").value !== last.project &&
      confirm("Ответ получен для проекта «" + last.project + "», а сейчас выбран «" + $("project").value + "». Сохранить в кэш проекта «" + $("project").value + "»?\n\nОК: «" + $("project").value + "». Отмена: «" + last.project + "».")) target = $("project").value;
  try {
    if (last.source === "cache") {
      // ответ пришёл из кэша: обновляем ту же запись
      await api("PUT", "/api/cache/" + last.cacheId, { answer });
    } else {
      let q = last.cacheQuestion || last.question;   // в кэш идёт вопрос клиента без комментария оператора
      if (last.shot) {
        // вопрос + суть скриншота, чтобы запись не срабатывала на любой «limit reach»
        const first = last.shot.split("\n").filter((l) => l.trim()).slice(0, 3).join(" ");
        q = (last.cacheQuestion || last.question) + " [screenshot: " + first.slice(0, 220) + "]";
        q = prompt("Вопрос для кэша (можно поправить):", q);
        if (!q || !q.trim()) return;
      }
      await api("POST", "/api/cache", { mode: last.mode, project: target, question: q.trim(), answer });
    }
    if (state.editing && $("unknown-note").classList.contains("hidden")) setEditing(false);
    flash("Сохранено в кэш");
    toast("Ответ сохранён в кэш (" + (last.source === "cache" ? last.project : target) + ")", { kind: "ok", icon: "database", target: { view: "cache" } });
    lgSync();
  } catch (e) { flash(e.message); }
};

// ---------- окна (чат / email) ----------
// Хранятся на сервере в chat_log.json (расход и время ответа: chat_meta.json), в запросы к модели не попадают.
const lg = { chat: null, email: null };   // ответ сервера по режиму: { chats, current, entries }
let lgShown = null;                       // запись, показанная в карточке ответа: в списке не дублируем
let lgVisible = 30;                       // сколько записей рисуем сразу

// окно очищают или удаляют: его состояние (ответ на экране, ошибка) сбрасывается, черновик вопроса остаётся
// Удалить сообщение: оно уходит из окна и из контекста диалога, дальше можно спросить заново (уже с новыми настройками)
async function lgDeleteEntry(mode, chatId, entryId) {
  const key = chatId ? winKey(mode, chatId) : null;
  if (key && wins[key] && wins[key].pending) { showError("В этом окне ещё идёт запрос. Дождитесь ответа."); return; }
  if (!confirm("Удалить это сообщение и ответ? Из контекста диалога они тоже исчезнут.")) return;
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
  if (mode !== state.mode) return;   // пока грузилось, оператор мог переключить вкладку
  winShow(); modeMarks();
}

async function lgLoad(chatId, mode) {
  mode = mode || state.mode;
  if (chatId !== undefined) lgVisible = 30;
  try { lgApply(mode, await api("GET", "/api/chatlog/" + mode + (chatId ? "?chat=" + chatId : ""))); }
  catch (e) { showError(e.message); }
}

// вкладки окон: активная подсвечена, «+» создаёт новое.
// Двойной клик по вкладке переименовывает её, «×» справа (при наведении) удаляет окно.
let lgRename = null;   // id окна, название которого сейчас правится

function lgCtxOn() {
  const d = lg[state.mode];
  const c = d && d.chats.find((x) => x.id === d.current);
  return !!(c && c.context);
}
// подпись окна в списке сбоку: проект и когда было последнее сообщение
function lgSub(c) {
  const parts = [];
  if (c.project) parts.push(c.project);
  const u = c.updated || "";
  if (u) {
    const today = new Date(), p = (n) => String(n).padStart(2, "0");
    const d = today.getFullYear() + "-" + p(today.getMonth() + 1) + "-" + p(today.getDate());
    parts.push(u.slice(0, 10) === d ? u.slice(11, 16) : u.slice(8, 10) + "." + u.slice(5, 7));
  }
  if (!c.count) parts.push("пусто");
  return parts.join(" · ");
}
function lgTabsRender() {
  const d = lg[state.mode];
  if (!d) return;
  const box = $("lg-chats");
  const cn = lgCtxN();
  $("ctx-badge").classList.toggle("hidden", !cn);
  $("ctx-badge").textContent = "Контекст: " + cn + " отв.";
  $("lg-menu").textContent = cn ? String(cn) : "";                   // значок; число = сколько прошлых ответов видит модель
  $("lg-menu").title = cn ? "Контекст диалога: модель видит " + cn + " прошл. ответ(ов). Меню окна" : "Контекст диалога, переименование, очистка окна";
  $("lg-menu").classList.toggle("ctx-on", !!cn);
  const tabs = d.chats.map((c) => {
    const on = c.id === d.current;
    const ws = wins[winKey(state.mode, c.id)];
    const wrap = el("span", "win-item" + (c.context ? " ctx" : "") + (ws && ws.pending ? " busy" : ws && ws.unread ? " unread" : ""));
    wrap.dataset.id = c.id;
    if (lgRename === c.id) {
      const inp = el("input", "win-edit");
      inp.type = "text"; inp.value = c.title === "Новое окно" ? "" : (c.title || ""); inp.placeholder = "Название окна";
      inp.maxLength = 60; inp.setAttribute("aria-label", "Название окна");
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
    const b = el("button", "tab win-tab" + (on ? " active" : ""), c.title || "Окно");
    b.type = "button"; b.title = (c.title || "Окно") + " · двойной клик: переименовать";
    b.dataset.title = c.title || "Окно";
    b.replaceChildren(el("span", "q-t", c.title || "Окно"), el("span", "q-sub", lgSub(c)));
    b.dataset.id = c.id;
    b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(on));
    b.onclick = () => { if (on) return; lgLoad(c.id); };
    const x = el("span", "win-x", "×");
    x.setAttribute("role", "button"); x.setAttribute("aria-label", "Удалить окно"); x.title = "Удалить окно";
    x.onclick = (e) => { e.stopPropagation(); lgDeleteTab(c); };
    wrap.append(b, x);
    return wrap;
  });
  const add = el("button", "tab win-add", "+");
  add.type = "button"; add.title = "Новое окно"; add.setAttribute("aria-label", "Новое окно");
  add.onclick = async () => {
    // новая вкладка встаёт справа от открытой и получает тот проект, что выбран сейчас
    const cur = lg[state.mode] && lg[state.mode].current;
    try { lgVisible = 30; lgApply(state.mode, await api("POST", "/api/chatlog/" + state.mode + "/chat", { project: $("project").value, after: cur })); $("question").focus(); }
    catch (e) { showError(e.message); }
  };
  box.replaceChildren(...tabs, add);
  const a = box.querySelector(".tab.active");   // активная вкладка всегда в поле зрения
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

// двойной клик по вкладке: правка названия на месте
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
  const cur = c ? (c.title === "Новое окно" ? "" : c.title) : "";
  if (title === null || !c || title.trim() === cur) { lgTabsRender(); return; }
  try { lgApply(mode, await api("PUT", "/api/chatlog/" + mode + "/chat/" + id, { title: title.trim() })); }
  catch (e) { lgTabsRender(); showError(e.message); }
}

// «×» на вкладке: пустое окно удаляется сразу, окно с перепиской: после подтверждения
async function lgDeleteTab(c) {
  const key = winKey(state.mode, c.id);
  if (wins[key] && wins[key].pending) { showError("В этом окне ещё идёт запрос. Дождитесь ответа."); return; }
  const mode = state.mode;
  try {
    lgVisible = 30;
    const d = await api("DELETE", "/api/chatlog/" + mode + "/chat/" + c.id);
    delete wins[key];
    if (shownKey === key) shownKey = null;
    lgApply(mode, d);
  } catch (e) { showError(e.message); }
}

function lgEntry(e) {
  const box = el("div", "lg-entry");
  box.dataset.entryId = e.id;
  box.dataset.q = e.question || "";                      // вопрос клиента: нужен ссылке «Ответить» у ответа
  const kind = e.source === "cache" ? ["cache", "из кэша"] : e.source === "unknown" ? ["unknown", "НЕ_ЗНАЮ"] : ["model", "модель"];
  const meta = el("div", "msg-meta");
  if (e.topic) meta.append(el("span", "topic-chip", "Тема: " + topicTitle(e.topic)));
  if (TONE[e.tone]) meta.append(el("span", "tone-chip " + e.tone, TONE[e.tone]));
  meta.append(el("span", "badge " + kind[0], kind[1]), el("span", "", e.time + " · " + e.project));
  const chip = el("span", "score-chip hidden"); legacyChip(chip, e.score); meta.append(chip);
  const st = e.stats ? statsText(e.stats.tokens, e.stats.seconds, e.source === "cache", e.stats.timing) : "";
  if (st) { const sp = el("span", ""); statToggle(sp, st, statShort(e.stats.tokens, e.stats.seconds, e.source === "cache")); meta.append(sp); }
  const tools = el("span", "msg-tools");
  const mk = (ic, tip) => { const b = el("button", ""); b.type = "button"; b.dataset.ic = ic; b.dataset.tip = tip; b.setAttribute("aria-label", tip.split(":")[0]); return b; };
  const copy = mk("copy", "Копировать ответ клиенту");
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(e.answer || ""); copy.dataset.ic = "check"; copy.dataset.tip = "Скопировано"; if (e.source === "model") sentNote({ mode: state.mode, project: e.project, question: e.question, original: e.original || e.answer, logEntry: e.id, logChat: lg[state.mode] ? lg[state.mode].current : "", topic: e.topic }, e.answer || ""); }
    catch (err) { copy.dataset.tip = "Не удалось скопировать"; }
    setTimeout(() => { copy.dataset.ic = "copy"; copy.dataset.tip = "Копировать ответ клиенту"; }, 1500);
  };
  tools.append(copy);
  if (e.answer) {
    const ctx = { mode: state.mode, project: e.project, question: e.question || "", answer: e.answer, entry: e.id, chat: lg[state.mode] ? lg[state.mode].current : "",
                  topic: e.topic || "", model: "", score: e.score || 0, cached: e.source === "cache" };
    const up = mk("thumbs-up", "Хороший ответ: на похожие вопросы модель будет отвечать так же");
    const down = mk("thumbs-down", "Плохой ответ: модель запомнит, как не надо отвечать на похожие вопросы");
    up.classList.add("thumb-btn"); down.classList.add("thumb-btn");
    const done = (s) => { e.score = s; legacyChip(chip, s); thumbPaint(up, down, s); };
    up.onclick = () => thumb(ctx, "up", up, down, done);
    down.onclick = () => thumb(ctx, "down", up, down, done);
    thumbPaint(up, down, e.score);
    tools.append(up, down);
  }
  const del = mk("trash", "Удалить это сообщение и ответ из окна и из контекста диалога");
  del.onclick = () => lgDeleteEntry(state.mode, lg[state.mode] ? lg[state.mode].current : "", e.id);
  tools.append(del);
  meta.append(tools);
  if (e.reply) box.append(el("div", "reply-quote", quoteText(e.reply)));
  box.append(el("div", "user-bubble", (e.question || "") + (e.images ? "\n📎 Скриншотов: " + e.images : "")),
             el("div", "answer", e.answer || "(ответа не было)"), meta);
  return box;
}

function lgListRender(keepPlace) {
  const d = lg[state.mode];
  if (!d) return;
  const items = d.entries.filter((e) => e.id !== lgShown);   // как в переписке: старые сверху, новые снизу
  $("lg-card").classList.toggle("hidden", !items.length);
  const nodes = items.slice(-lgVisible).map(lgEntry);
  const c = $("conv"), atEnd = c.scrollHeight - c.scrollTop - c.clientHeight < 80, grew = nodes.length !== $("lg-list").childElementCount;
  $("lg-list").replaceChildren(...nodes);
  if (!keepPlace && (atEnd || grew)) convBottom();
}
// ранние записи окна подгружаются сами, когда беседа долистана почти до верха; место чтения не прыгает
$("conv").addEventListener("scroll", () => {
  const c = $("conv"), d = lg[state.mode];
  if (!d || c.scrollTop > 160) return;
  if (d.entries.filter((e) => e.id !== lgShown).length <= lgVisible) return;
  const before = c.scrollHeight, top = c.scrollTop;
  lgVisible += 30;
  lgListRender(true);
  c.scrollTop = top + (c.scrollHeight - before);
}, { passive: true });

// оператор поправил ответ: в истории остаётся то, что он реально отправил
async function lgSync() {
  const l = state.last, text = currentAnswer();
  if (!l || !l.logEntry || !text) return;
  try { await api("PUT", "/api/chatlog/" + l.mode + "/entry/" + l.logChat + "/" + l.logEntry, { answer: text }); }
  catch (e) { /* история не должна мешать работе */ }
}

async function lgClear() {
  const d = lg[state.mode];
  if (!d || busyNow()) return;
  if (!confirm("Очистить историю этого окна? Записи сотрутся, остальные окна останутся.")) return;
  try { lgHideResult(); lgApply(state.mode, await api("POST", "/api/chatlog/" + state.mode + "/clear", { chat: d.current })); }
  catch (e) { showError(e.message); }
}
async function lgDelete() {
  const d = lg[state.mode];
  if (!d || busyNow()) return;
  try { lgHideResult(); lgVisible = 30; lgApply(state.mode, await api("DELETE", "/api/chatlog/" + state.mode + "/chat/" + d.current)); }
  catch (e) { showError(e.message); }
}

// Меню окна: контекст диалога (сколько прошлых ответов видит модель), переименование, очистка, удаление
let lgMenu = null;
const CTX_CHOICES = [[0, "Выкл"], [1, "1"], [2, "2"], [3, "3"], [5, "5"], [10, "10"]];
function lgCtxN() {                                  // 0 = контекст выключен
  const d = lg[state.mode], c = d && d.chats.find((x) => x.id === d.current);
  return c && c.context ? (c.context_n || 3) : 0;
}
const ruAnswers = (n) => n === 1 ? "последний ответ" : n >= 2 && n <= 4 ? "последних ответа" : "последних ответов";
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
    ? "При обычной отправке модель увидит " + n + " " + ruAnswers(n) + " этого окна. Кнопка «Ответить» берёт историю выбранной ветки."
    : "Обычные вопросы уходят отдельно. Кнопка «Ответить» берёт историю выбранной ветки.";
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
  const sec = el("div", "lg-sec"), title = el("div", "lg-sec-title", "Контекст диалога"); title.dataset.ic = "layers";
  const seg = el("div", "seg2 ctx-seg");
  for (const [n, label] of CTX_CHOICES) { const b = el("button", "", label); b.type = "button"; b.dataset.n = n; b.onclick = () => lgSetContext(n); seg.append(b); }
  sec.append(title, el("div", "lg-sec-hint", "Сколько прошлых ответов этого окна видит модель при новом вопросе. Меньше: дешевле и без лишнего."), seg, el("div", "lg-sec-note ctx-note"));
  lgMenu.append(sec, el("div", "lg-sep"));
  for (const [icon, name, hint, fn, cls] of [["pencil", "Переименовать окно", "Название вкладки", lgRenameCurrent, ""],
                                              ["trash", "Очистить переписку", "Окно останется, записи сотрутся", lgClear, ""],
                                              ["x", "Удалить окно", "Вместе с перепиской", lgDelete, "danger"]]) {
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


// ---------- Ассистент: универсальный чат ----------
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
    const b = el("button", "tab", "Копировать"); b.type = "button"; b.style.cssText = "font-size:12px;padding:2px 8px;margin-top:6px;display:block";
    b.onclick = async () => { try { await navigator.clipboard.writeText(text); b.textContent = "Скопировано"; setTimeout(() => (b.textContent = "Копировать"), 1200); } catch (e) { /* нет доступа к буферу */ } };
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
    const x = el("span", "win-x", "×"); x.title = "Удалить чат";
    x.onclick = async (ev) => {
      ev.stopPropagation(); if (asBusy) return;
      if (c.count && !confirm("Удалить чат «" + c.title + "» вместе с перепиской?")) return;
      try { asApply(await api("DELETE", "/api/assistant/chat/" + c.id)); } catch (e) { asErr(e.message); }
    };
    wrap.append(b, x); return wrap;
  });
  const add = el("button", "tab win-add", "+"); add.type = "button"; add.title = "Новый чат";
  add.onclick = async () => { if (asBusy) return; try { asApply(await api("POST", "/api/assistant/chat")); $("as-input").focus(); } catch (e) { asErr(e.message); } };
  $("as-chats").replaceChildren(...tabs, add);
}
function asApply(d) {
  asChats = d.chats; asChat = d.current; asChatsRender();
  $("as-list").replaceChildren();
  if (!d.messages.length) $("as-list").append(el("div", "muted tu-empty", "Здесь можно спросить что угодно: разобрать ошибку в коде, придумать ответ клиенту, обсудить идею. «Запомни: …» сохранит факт о вас в память. У каждого чата свой контекст."));
  else $("as-list").append(...d.messages.map((m) => { const n = asMake(m.role, m.content); if (m.photo) n.prepend(el("div", "tu-shots muted", "📎 Скриншот приложен")); return n; }));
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
  const mine = asAdd("user", text || "Посмотри на скриншот.", "", images), wait = asAdd("assistant", "Думаю…", "wait");
  try {
    const r = await api("POST", "/api/assistant", { text, images, chat: asChat });
    wait.remove(); asAdd("assistant", r.answer);
    asChats = r.chats; asChat = r.current; asChatsRender();
    const t = r.tokens;
    $("as-meta").textContent = t ? "вход " + fmt(t.prompt_tokens || 0) + " · выход " + fmt(t.completion_tokens || 0) + " · $" + Number(t.cost || 0).toFixed(5) + " · " + r.seconds + " с" : "без запроса к модели";
    if (r.looked && r.looked.length) $("as-meta").textContent += " · смотрела код: " + r.looked.join(", ");
    if (r.usage) renderUsage(r.usage);
  } catch (e) {
    wait.remove(); mine.remove(); $("as-input").value = text; asGrow(); asErr(e.message);
    attachedA.push(...images); renderThumbs();         // картинки не пропадают при ошибке
  } finally { asBusy = false; $("as-go").disabled = false; $("as-input").focus(); }
}
$("as-go").onclick = asAsk;
$("as-input").addEventListener("input", asGrow);
$("as-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); asAsk(); } });
$("as-clear").onclick = async () => {
  if (!confirm("Очистить этот чат? Переписка в нём сотрётся, память останется.")) return;
  try { asApply(await api("POST", "/api/assistant/clear", { chat: asChat })); $("as-meta").textContent = ""; } catch (e) { asErr(e.message); }
};

// ---------- экран «Кэш» ----------
function showView(name) {
  for (const v of ["answer", "cache", "ticket", "assistant", "training"]) {
    $("view-" + v).classList.toggle("hidden", name !== v);
    $("nav-" + v).classList.toggle("active", name === v);
  }
  document.body.classList.toggle("off-chat", name !== "answer");      // второе окно относится только к разделу «Чат»
  $("win-bar").classList.toggle("hidden", name !== "answer");
  $("topbar").classList.toggle("hidden", name === "answer");
  $("topbar").dataset.view = name;
  $("topbar-title").textContent = { ticket: "Тикеты", assistant: "Ассистент", training: "Тренировка", cache: "Кэш" }[name] || "";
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

// ---------- телефон: нижние вкладки и «Меню» со всеми разделами (на компьютере не видно, там боковая панель) ----------
(function mobileMenu() {
  const nav = document.querySelector("body > header nav");
  const BAR = ["nav-answer", "nav-ticket", "nav-assistant"];             // эти разделы стоят в нижней панели, остальные в «Меню»
  const menuBtn = el("button", "tab m-only", "Меню"); menuBtn.type = "button"; menuBtn.id = "nav-menu"; menuBtn.dataset.ic = "rows";
  const dot = el("span", "notif-badge hidden m-dot"); menuBtn.append(dot);
  nav.append(menuBtn);
  const sheet = el("div", "msheet hidden"), box = el("div", "msheet-box"), head = el("div", "msheet-head");
  head.append(el("b", "", "Разделы"), el("span", "m-cost m-cost-head"));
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
  // «Меню» подсвечено, когда открыт раздел из меню; точка, если есть непрочитанные уведомления
  const sync = () => {
    const act = items.find((b) => b.classList.contains("active"));
    menuBtn.classList.toggle("active", !!act && !BAR.includes(act.id));
    dot.classList.toggle("hidden", $("notif-badge").classList.contains("hidden"));
  };
  new MutationObserver(sync).observe(nav, { subtree: true, attributes: true, attributeFilter: ["class"] });
  sync();
})();

// ---------- телефон: общий лист снизу (разделы со строками), список окон, действия по удержанию ----------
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
      r.onclick = () => { close(); it.onClick(); };          // сразу, в том же касании: так iOS разрешает открыть клавиатуру
      list.append(r);
    }
    w.append(list); box.append(w);
  }
  const cancel = el("button", "msheet-cancel", "Отмена"); cancel.type = "button"; cancel.onclick = close; box.append(cancel);
  sheet.append(box); document.body.append(sheet);
  sheet.addEventListener("click", (e) => { if (e.target === sheet) close(); });
  if (navigator.vibrate) navigator.vibrate(8);
  return close;
}

// окна (чат, ассистент): на телефоне вместо ряда вкладок одна кнопка; в листе: новое окно, список, удаление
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
      { title: "Открыть", items: items.map((i) => ({ icon: "chat", label: (i.tab.dataset.title || i.tab.textContent).trim(), on: i.tab.classList.contains("active"),
        onClick: () => i.tab.click(), extra: i.x ? { label: "Удалить", onClick: () => i.x.click() } : null })) },
    ] });
  };
}
// телефон: шапки «AI-Support» нет, расход маленьким значком в верхнем ряду каждого раздела с окнами и в «Меню»
(function mobileCost() {
  const src = $("u-cost"); if (!src) return;
  document.querySelectorAll(".win-bar").forEach((bar) => { const c = el("span", "m-cost m-only"); c.title = "Расход за всё время"; bar.append(c); });
  const sync = () => document.querySelectorAll(".m-cost").forEach((c) => { c.textContent = src.textContent.trim(); });
  new MutationObserver(sync).observe(src, { childList: true, characterData: true, subtree: true });
  sync();
})();
winPicker("lg-chats", "Окна чата", "Новое окно");
winPicker("as-chats", "Чаты ассистента", "Новый чат");

// удержание пальцем на сообщении: лист действий вместо ряда кнопок под ответом
(function msgActions() {
  const LP = ".conv .answer, .conv .user-bubble, .tu-msg";
  let timer = 0, sx = 0, sy = 0, tgt = null;
  const stop = () => { clearTimeout(timer); timer = 0; if (tgt) tgt.classList.remove("m-pressed"); tgt = null; };
  document.addEventListener("touchstart", (e) => {
    if (!isPhone() || !e.target.closest) return;
    const m = e.target.closest(LP); if (!m || e.target.closest("button, a, textarea, input, select")) return;
    const p = e.touches[0]; sx = p.clientX; sy = p.clientY; tgt = m; m.classList.add("m-pressed");
    timer = setTimeout(() => { const t = tgt; stop(); if (t) openMsg(t); }, 430);
  }, { passive: true });
  document.addEventListener("touchmove", (e) => { if (!timer) return; const p = e.touches[0]; if (Math.abs(p.clientX - sx) > 10 || Math.abs(p.clientY - sy) > 10) stop(); }, { passive: true });
  document.addEventListener("touchend", stop); document.addEventListener("touchcancel", stop);
  document.addEventListener("contextmenu", (e) => { if (isPhone() && e.target.closest && e.target.closest(LP)) e.preventDefault(); });

  const SHORT = { copy: "Копировать", star: "Оценить", trash: "Удалить", "thumbs-up": "Хороший ответ", "thumbs-down": "Плохой ответ" };     // у кнопок истории подписи длинные
  const label = (b) => { const t = (b.getAttribute("aria-label") || b.dataset.tip || b.textContent || "").split(":")[0].trim();
    return t.length > 26 && SHORT[b.dataset.ic] ? SHORT[b.dataset.ic] : t; };
  const asItem = (b, danger) => ({ icon: b.dataset.ic || "", label: label(b), danger: danger || b.dataset.ic === "trash", onClick: () => b.click() });
  function groups(container) {                             // кнопки контейнера, разделённые его разделителями
    const out = [[]];
    if (!container) return out;
    for (const n of container.querySelectorAll("button, .msg-sep")) {
      if (n.classList.contains("msg-sep")) { if (out[out.length - 1].length) out.push([]); continue; }
      if (n.classList.contains("hidden") || n.disabled) continue;
      out[out.length - 1].push(n);
    }
    return out.filter((g) => g.length);
  }
  function openMsg(t) {
    const copyText = (text) => ({ icon: "copy", label: "Копировать", onClick: async () => { try { await navigator.clipboard.writeText(text); toast("Скопировано", { kind: "ok" }); } catch (e) {} } });
    if (t.classList.contains("tu-msg")) {
      const own = [...t.querySelectorAll("button")].filter((b) => !b.classList.contains("hidden")).map((b) => asItem(b));
      mSheet({ quote: t.textContent.trim(), sections: [{ items: [copyText(t.textContent.trim()), ...own] }] });
      return;
    }
    const entry = t.closest(".lg-entry");
    if (entry) {
      const answer = (entry.querySelector(".answer") || {}).textContent || "", q = entry.dataset.q || "";
      const tools = groups(entry.querySelector(".msg-tools")).flat();
      mSheet({ quote: answer.trim() || q, sections: [
        { items: [{ icon: "undo", label: "Ответить", onClick: () => setReplyTo(answer, q, entry.dataset.entryId) }], grid: 2 },
        { title: "Ответ", items: tools.filter((b) => b.dataset.ic !== "trash").map((b) => asItem(b)) },
        { title: "Ещё", items: tools.filter((b) => b.dataset.ic === "trash").map((b) => asItem(b, true)) },
      ] });
      return;
    }
    if (t.closest("#result")) {
      const l = win(curKey()).last || {}, answer = currentAnswer() || $("answer-view").textContent;
      const g = groups($("result").querySelector(".msg-actions"));
      const retry = $("retry"), top = [{ icon: "undo", label: "Ответить", onClick: () => setReplyTo(answer, l.cacheQuestion || l.question || "", l.logEntry) }];
      const w = win(curKey());
      if (w.last && !w.pending) top.push({ icon: "refresh", label: "Перегенерировать", onClick: () => ask(true) });   // тот же вопрос заново, ответ заменится
      const notRetry = (arr) => (arr || []).filter((b) => b !== retry);
      mSheet({ quote: answer.trim(), sections: [
        { items: top, grid: 2 },
        { title: "Ответ", items: notRetry(g[0]).map((b) => asItem(b)) },
        { title: "Переписать с ИИ", items: notRetry(g[1]).map((b) => asItem(b)), grid: 3 },
        { title: "Ещё", items: g.slice(2).flat().map((b) => asItem(b)) },
      ] });
    }
  }
})();

// ---------- раздел «Тренировка» ----------
let trTimer = 0, trLast = null;
let trSel = new Set(JSON.parse(localStorage.getItem("trProjects") || '["Nestly"]')), trN = +(localStorage.getItem("trN") || 2), trInfo = null;
const scoreHue = (n) => "hsl(" + ((n - 1) / 9) * 125 + " 58% 46%)";
function trChips() {
  const host = $("tr-projects"); if (!trInfo) return;
  host.replaceChildren();
  const groups = [["Приложения Pebble Labs", trInfo.filter((p) => p.group === "apps")], ["Nestly", trInfo.filter((p) => p.group === "nestly")]];
  for (const [title, list] of groups) {
    if (!list.length) continue;
    const row = el("div", "trx-pgroup"); row.append(el("b", "", title));
    const all = el("button", "trx-chip all", list.every((p) => trSel.has(p.name)) ? "Снять все" : "Выбрать все"); all.type = "button";
    all.onclick = () => { const on = list.every((p) => trSel.has(p.name)); list.forEach((p) => on ? trSel.delete(p.name) : trSel.add(p.name)); trSave(); trChips(); };
    if (list.length > 1) row.append(all);
    for (const p of list) {
      const c = el("button", "trx-chip" + (trSel.has(p.name) ? " on" : "")); c.type = "button";
      c.append(p.name); c.append(el("small", "", p.real ? p.real + " реальных" : "нет реальных"));
      c.title = p.real ? "В журнале " + p.real + " настоящих вопросов клиентов: модель берёт их за образец" : "Настоящих вопросов нет, модель берёт вопросы других проектов этой группы";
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
  if (!d.chats.length) host.append(el("div", "trx-empty", "Тренировок пока нет."));
  for (const c of d.chats) {
    const row = el("div", "trx-item" + (c.id === trChat ? " on" : ""));
    const open = el("button", "trx-item-main"); open.type = "button";
    open.append(el("span", "trx-item-title", c.title), el("span", "trx-item-sub", c.count + " ответов" + (c.average ? " · средняя " + c.average : "") + (c.running ? " · идёт…" : "")));
    open.onclick = () => { trSetChat(c.id); trShowChat(); };
    const del = el("button", "trx-item-del"); del.type = "button"; del.dataset.ic = "trash"; del.setAttribute("aria-label", "Удалить тренировку"); del.title = "Удалить";
    del.onclick = async () => {
      if (!confirm("Удалить тренировку «" + c.title + "»? Это нельзя отменить.")) return;
      try { await api("DELETE", "/api/training/chats/" + c.id); toast("Тренировка удалена", { kind: "ok" }); if (c.id === trChat) trSetChat(""); trOpen(); }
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
  head.append(el("span", "muted", c.source === "operator" ? "вопрос задали вы" : c.source === "retry" ? "ответ после вашей правки" : "вопрос придумала модель"));
  if (c.score) { const sc = el("span", "trx-score", c.score + "/10"); sc.style.setProperty("--c", scoreHue(c.score)); head.append(sc); }
  box.append(head);
  const chat = el("div", "trx-chat");
  chat.append(el("div", "trx-who r", "Клиент"), el("div", "trx-msg me", c.question), el("div", "trx-who", "ИИ"));
  chat.append(c.answer ? el("div", "trx-msg ai", c.answer) : el("div", "trx-msg ai wait", "—"));
  box.append(chat);
  if (c.score) {
    const j = el("div", "trx-judge"); j.style.setProperty("--c", scoreHue(c.score));
    j.append(el("div", "lbl", "Оценка судьи"));
    if (c.why) j.append(el("div", "", c.why));
    if (c.issues && c.issues.length) { const is = el("div", "trx-issues"); c.issues.forEach((x) => is.append(el("span", "", x))); j.append(is); }
    if (c.fix) j.append(el("div", "trx-fix", "Что поправить: " + c.fix));
    box.append(j);
  }
  if (c.error) box.append(el("div", "notice err trx-inset", "Ошибка: " + c.error));
  return box;
}
function trNoteBox(n) {
  const b = el("div", "trx-note" + (n.correction ? " fix" : ""));
  b.append(el("span", "lbl", n.correction ? "Ваша правка" : "Заметка"), el("div", "", n.text));
  return b;
}
function trRender(st) {
  trLast = st;
  const list = $("tr-list"), all = (st.archived || []).concat(st.items || []), cases = all.filter((x) => x.kind === "case");
  const head = $("tr-head"); head.classList.remove("hidden"); head.replaceChildren();
  const t = el("div", ""); t.append(el("div", "trx-title", st.title), el("div", "trx-sub", "Проекты: " + st.projects.join(", ")));
  const acts = el("div", "trx-acts");
  const cmp = pbtn("Сжать историю", "shrink", async (e) => {
    const b = e.currentTarget; b.disabled = true; b.textContent = "Сжимаю…";
    try { const r = await api("POST", "/api/training/chats/" + st.id + "/compress", {}); toast(r.compressed ? "Свёрнуто записей: " + r.compressed + ". Тренировка продолжится с учётом резюме." : "Сжимать пока нечего", { kind: "ok" }); }
    catch (x) { toast(x.message, { kind: "warn" }); }
    trShowChat();
  });
  cmp.disabled = st.running || (st.items || []).length <= 6;
  const res = pbtn("Итоги и правила", "star", () => trModal(st)); res.disabled = !cases.length;
  acts.append(cmp, res); head.append(t, acts);
  // сводка
  const sum = $("tr-summary"), scored = cases.filter((c) => c.score);
  sum.classList.toggle("hidden", !scored.length);
  if (scored.length) {
    const ring = el("div", "trx-ring"); ring.style.setProperty("--p", st.average * 10); ring.style.setProperty("--c", scoreHue(st.average)); ring.append(el("span", "", String(st.average)));
    const bars = el("div", "trx-bars");
    for (const [name, v] of Object.entries(st.per_project || {})) {
      const row = el("div", "trx-bar"), i = el("i"), b = el("b"); b.style.width = v * 10 + "%"; b.style.setProperty("--c", scoreHue(v)); i.append(b); row.append(el("span", "", name), i, el("b", "", String(v))); bars.append(row);
    }
    const info = el("div", "trx-sumtext"); info.append(el("div", "trx-title", "Средняя оценка"), el("div", "trx-sub", scored.length + " ответов · слабых (6 и ниже): " + scored.filter((c) => c.score <= 6).length));
    sum.replaceChildren(ring, info, bars);
  }
  const sc = $("tr-scroll"), stick = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 80;
  list.replaceChildren();
  if (st.summary) {
    const s2 = el("div", "trx-note sum"); s2.append(el("span", "lbl", "Резюме сжатой истории"), el("div", "", st.summary));
    if ((st.archived || []).length) {
      const old = el("div", "trx-list hidden"); st.archived.forEach((x) => old.append(x.kind === "case" ? trCaseBox(x) : trNoteBox(x)));
      const tg = el("button", "trx-link", "Показать свёрнутые (" + st.archived.length + ")"); tg.type = "button";
      tg.onclick = () => { const o = old.classList.toggle("hidden") === false; tg.textContent = o ? "Свернуть" : "Показать свёрнутые (" + st.archived.length + ")"; };
      s2.append(tg, old);
    }
    list.append(s2);
  }
  (st.items || []).forEach((x) => list.append(x.kind === "case" ? trCaseBox(x) : trNoteBox(x)));
  if (!all.length && !st.running) list.append(el("div", "trx-empty big", "Нажмите «Вопрос от модели», чтобы модель задала вопрос, или напишите вопрос клиента сами."));
  if (st.running) { const w = el("div", "trx-wait"); w.append(el("span", "trx-status run", st.step || "Идёт тренировка…")); list.append(w); }
  if (st.error) list.append(el("div", "notice err", "Ошибка: " + st.error));
  const stat = $("tr-status"); stat.classList.toggle("run", !!st.running); stat.textContent = st.running ? (st.step || "Идёт тренировка…") : "";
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
  $("tr-input").placeholder = trKind === "ask" ? "Напишите вопрос так, как его написал бы клиент" : "Что приложение должен был ответить иначе? Правка сохранится, и приложение ответит на последний вопрос заново";
  $("tr-proj").classList.toggle("hidden", trKind !== "ask" || $("tr-proj").options.length < 2);
}; });
$("tr-audit").onclick = () => auditModal();
$("tr-new").onclick = () => { trSetChat(""); trShowChat(); $("tr-scroll").scrollTop = 0; };
$("tr-clear").onclick = async () => {
  if (!confirm("Удалить все тренировки? Это нельзя отменить. Добавленные правила останутся.")) return;
  try { await api("DELETE", "/api/training/chats"); trSetChat(""); toast("Все тренировки удалены", { kind: "ok" }); trOpen(); }
  catch (e) { toast(e.message, { kind: "warn" }); }
};
$("tr-go").onclick = async () => {
  if (!trSel.size) { toast("Выберите хотя бы один проект.", { kind: "warn" }); return; }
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
  if (trKind === "correct" && !((trLast && trLast.items) || []).some((x) => x.kind === "case")) { toast("Правка относится к последнему ответу приложения, а ответов пока нет.", { kind: "warn" }); return; }
  $("tr-input").value = "";
  trAction(trKind, { text, project: $("tr-proj").value });
};
$("tr-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $("tr-send").click(); } });
$("tr-next").onclick = () => trAction("next", { n: 1 });
const AUDIT_KIND = { conflict: "Противоречие", duplicate: "Дубль", scope: "Не та группа", kb: "Расходится с базой знаний" };
async function auditModal() {
  const back = el("div", "trm-back"), m = el("div", "trm"), head = el("div", "trm-head"), body = el("div", "trm-body"), foot = el("div", "trm-foot");
  const close = () => back.remove();
  head.append(el("b", "", "Проверка правил"), el("span", "muted", "Проверяю правила, файлы правил и базу знаний. Это занимает до минуты."));
  body.append(el("div", "muted", "Проверяю…"));
  const cb = el("button", "primary", "Закрыть"); cb.type = "button"; cb.onclick = close;
  const r2 = el("div", "row"); r2.append(cb); foot.append(r2);
  m.append(head, body, foot); back.append(m);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.body.append(back);
  let d;
  try { d = await api("POST", "/api/rules/audit", {}); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  head.replaceChildren(el("b", "", d.issues.length ? "Найдено проблем: " + d.issues.length + " (правил всего: " + d.total + ")" : "Проблем не найдено"),
    el("span", "muted", "Отмеченное будет удалено или перенесено кнопкой «Применить». Ничего не меняется, пока вы её не нажмёте."));
  body.replaceChildren();
  if (!d.issues.length) { body.append(el("div", "muted", "Правила не противоречат друг другу, файлам правил и базе знаний.")); return; }
  const boxes = [];
  d.issues.forEach((is, i) => {
    const it = el("div", "trm-item"); it.style.setProperty("--d", Math.min(i, 6) * 0.15 + "s");
    const card2 = el("div", "trm-rule"); card2.style.animationDelay = "0s";
    card2.append(el("span", "tag", AUDIT_KIND[is.kind] || is.kind), el("div", "", is.problem));
    for (const r of is.rules) {
      const row = el("label", "row"); row.style.cssText = "display:flex;gap:8px;align-items:flex-start;font-size:13px;color:var(--muted)";
      const act = is.remove.includes(r.id) ? "remove" : is.scope ? "scope" : "";
      if (act) { const c = el("input"); c.type = "checkbox"; c.checked = true; c.dataset.act = act; c.dataset.id = r.id; c.dataset.scope = is.scope || ""; boxes.push(c); row.append(c); }
      row.append(el("span", "", "[" + r.group + ":" + r.mode + "] " + r.text + (act === "remove" ? "  (будет удалено)" : act === "scope" ? "  (будет перенесено в " + is.scope + ")" : "  (останется)")));
      card2.append(row);
    }
    it.append(card2); body.append(it);
  });
  const count = el("span", "muted"), upd = () => { count.textContent = "Отмечено: " + boxes.filter((c) => c.checked).length; };
  boxes.forEach((c) => c.addEventListener("change", upd)); upd();
  const all = el("button", "", "Отметить все"), none = el("button", "", "Снять все"), go = el("button", "primary", "Применить отмеченное");
  all.type = none.type = go.type = "button";
  all.onclick = () => { boxes.forEach((c) => c.checked = true); upd(); };
  none.onclick = () => { boxes.forEach((c) => c.checked = false); upd(); };
  go.onclick = async () => {
    const sel = boxes.filter((c) => c.checked), remove = [...new Set(sel.filter((c) => c.dataset.act === "remove").map((c) => c.dataset.id))], scope = {};
    sel.filter((c) => c.dataset.act === "scope").forEach((c) => { if (!remove.includes(c.dataset.id)) scope[c.dataset.id] = c.dataset.scope; });
    if (!remove.length && !Object.keys(scope).length) return;
    go.disabled = true;
    try { const r = await api("POST", "/api/rules/audit/apply", { remove, scope }); toast("Удалено правил: " + r.removed + ", перенесено: " + r.moved, { kind: "ok" }); close(); if (typeof loadFeedbackPane === "function" && $("fb-body")) loadFeedbackPane(); }
    catch (e) { go.disabled = false; toast(e.message, { kind: "warn" }); }
  };
  r2.replaceChildren(all, none, count, go, cb);
}
let trCases = [];
function trRuleCard(rule, delayed) {
  const box = el("div", "trm-rule" + (rule && rule.text ? "" : " none"));
  if (!rule || !rule.text) { box.textContent = "Правило не нужно: " + ((rule && rule.none) || "замечание слишком частное"); return box; }
  box.append(el("span", "tag", "Правило для модели (" + (rule.group === "all" ? "все проекты" : rule.group) + ", " + (rule.mode === "all" ? "чат и письма" : rule.mode) + ")"), el("div", "", rule.text));
  const acts = el("div", "acts");
  const add = el("button", "primary", "Добавить"), skip = el("button", "", "Пропустить");
  add.type = skip.type = "button";
  add.onclick = async () => {
    add.disabled = true;
    try { const r = await api("POST", "/api/training/accept", rule); box.classList.add("done"); acts.replaceChildren(el("span", "tag", r.duplicate ? "✓ Такое правило уже есть" : "✓ Добавлено: уже действует на новые ответы")); box.dataset.state = "done"; }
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
  head.append(el("b", "", "Итоги тренировки: средняя оценка " + (st.average || 0) + " из 10"),
              el("span", "muted", "Из слабых ответов судья извлёк правила. Пока вы не нажмёте «Добавить», ничего не изменится. Добавленное правило сразу действует на все новые ответы."));
  let d = 0, any = false;
  cases.forEach((c) => {
    if (!c.rule) return;
    any = true;
    const it = el("div", "trm-item"); it.style.setProperty("--d", d + "s"); d += 1.1;
    it.append(el("div", "trm-q", c.question), trRuleCard(c.rule));
    body.append(it);
  });
  if (!any) body.append(el("div", "muted", "Слабых ответов нет, правила не нужны. Можно добавить своё замечание ниже."));
  const mine = el("div", "trm-mine"); mine.style.display = "contents";
  body.append(mine);
  const sel = el("select"); cases.forEach((c, i) => sel.append(new Option("К вопросу " + (i + 1) + ": " + c.question.slice(0, 50), c.id)));
  const ta = el("textarea"); ta.placeholder = "Своё замечание: что приложение должен делать иначе. Судья переформулирует его в правило.";
  const mk = el("button", "", "Сформулировать правило"); mk.type = "button";
  mk.onclick = async () => {
    if (!ta.value.trim()) return;
    mk.disabled = true; mk.textContent = "Судья думает…";
    try {
      const rule = await api("POST", "/api/training/propose", { chat: st.id, case: sel.value, comment: ta.value.trim() });
      const it = el("div", "trm-item"); it.append(el("div", "trm-q", ta.value.trim()), trRuleCard(rule)); mine.append(it);
      it.scrollIntoView({ block: "nearest" }); ta.value = "";
    } catch (e) { toast(e.message, { kind: "warn" }); }
    mk.disabled = false; mk.textContent = "Сформулировать правило";
  };
  const all = el("button", "", "Добавить все предложенные"); all.type = "button";
  all.onclick = () => body.querySelectorAll(".trm-rule[data-state=open]").forEach((b) => b._add && b._add());
  const cb = el("button", "primary", "Закрыть"); cb.type = "button"; cb.onclick = close;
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
  $("c-count").textContent = "Записей: " + data.entries.length;
  $("c-list").replaceChildren(...data.entries.map(renderEntry));
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderEntry(entry) {
  const card = el("div", "card");
  const modeName = entry.mode === "chat" ? "чат" : "email";
  card.append(el("div", "muted", entry.group + " · " + modeName + " · " + entry.date));

  const q = el("div", "quote mt", entry.question);
  const a = el("div", "answer mt", entry.answer);
  const qEdit = el("textarea", "mt hidden"); qEdit.rows = 3; qEdit.value = entry.question;
  const aEdit = el("textarea", "mt hidden"); aEdit.rows = 7; aEdit.value = entry.answer;

  const buttons = el("div", "row mt");
  const editBtn = el("button", "", "Править");
  const cancelBtn = el("button", "hidden", "Отмена");
  const delBtn = el("button", "danger", "Удалить");
  const note = el("span", "muted");
  buttons.append(editBtn, cancelBtn, delBtn, note);

  let editing = false;
  function toggle(on) {
    editing = on;
    for (const n of [q, a]) n.classList.toggle("hidden", on);
    for (const n of [qEdit, aEdit]) n.classList.toggle("hidden", !on);
    cancelBtn.classList.toggle("hidden", !on);
    editBtn.textContent = on ? "Сохранить" : "Править";
  }
  editBtn.onclick = async () => {
    if (!editing) { toggle(true); return; }
    if (!qEdit.value.trim() || !aEdit.value.trim()) { note.textContent = "Вопрос и ответ не могут быть пустыми"; return; }
    try {
      await api("PUT", "/api/cache/" + entry.id, { question: qEdit.value, answer: aEdit.value });
      loadCache();
    } catch (e) { note.textContent = e.message; }
  };
  cancelBtn.onclick = () => { qEdit.value = entry.question; aEdit.value = entry.answer; toggle(false); };
  delBtn.onclick = async () => {
    if (!confirm("Удалить эту запись из кэша?")) return;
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
  if (!group) { alert("Сначала выберите группу в списке слева."); return; }
  if (!confirm("Удалить ВСЕ сохранённые ответы группы «" + group + "» (чат и email)? Отменить нельзя.")) return;
  try {
    const r = await api("POST", "/api/cache/clear", { group });
    await loadCache();
    $("c-count").textContent += " · удалено: " + r.deleted;
  } catch (e) { $("c-count").textContent = e.message; }
};

// ---------- окно «Настройки» ----------
// Разделы: [группа, [[id, значок, название, описание], ...]]
// Панели (у каждой свой заголовок) и разделы меню: в одном разделе несколько панелей подряд.
const PANE_DEFS = [
  ["connect", "key", "Подключение", "Ключи доступа к OpenRouter и Telegram"],
  ["model", "sparkles", "Модели и скорость", "Какая нейросеть отвечает, как быстро и сколько это стоит"],
  ["reply", "chat", "Ответы клиентам", "Длина ответов в чате и в письмах"],
  ["study", "bulb", "Ассистент", "Модель и длина ответов раздела «Ассистент»"],
  ["cache", "database", "Кэш и лимит", "Сохранённые ответы и ограничение расходов"],
  ["feedback", "star", "Правила и оценки", "Оценки ответов и правила, которые из них выросли"],
  ["stale", "clock", "Устаревшие ответы", "Сохранённые ответы, которые могли устареть после правки базы знаний"],
  ["quality", "check", "Проверка качества", "Регрессия ответов и сверка с FACT-правилами"],
  ["report", "list", "Отчёт", "Темы обращений и вопросы без ответа"],
  ["stats", "chart", "Статистика", "Токены, расходы и графики"],
  ["update", "download", "Обновление", "Установка новой версии из архива"],
  ["backup", "archive", "Резервные копии", "Копии данных и текстов, выгрузка кэша"],
  ["look", "palette", "Оформление", "Цвета, стиль и вид интерфейса"],
  ["texts", "file", "Тексты", "Роль, правила, шаблоны и примеры"],
  ["code", "code", "Файлы проекта", "Просмотр и правка файлов сайта"],
  ["account", "shield", "Аккаунт и доступ", "Логин, пароль, 2FA, сессии и пользователи"],
];
const SECTION_GROUPS = [
  ["Работа", [
    ["account", "shield", "Аккаунт и доступ", "", ["account"]],
    ["connect", "key", "Подключение", "", ["connect"]],
    ["models", "sparkles", "Модели и ответы", "", ["model", "reply", "study", "cache"]],
  ]],
  ["Контроль", [
    ["rules", "star", "Правила и ответы", "", ["feedback", "stale", "quality"]],
    ["reports", "chart", "Отчёты и статистика", "", ["report", "stats"]],
    ["system", "download", "Обновление и копии", "", ["update", "backup"]],
    ["code", "code", "Файлы проекта", "", ["code"]],
  ]],
  ["Вид и данные", [
    ["look", "palette", "Оформление", "", ["look"]],
    ["texts", "file", "Тексты", "", ["texts"]],
  ]],
];
const ROLE = (document.querySelector('meta[name="role"]') || {}).content || "user";
if (ROLE !== "admin") {                         // обычному пользователю: только свой аккаунт и оформление (остальное сервер ему всё равно не отдаст)
  for (const g of SECTION_GROUPS) g[1] = g[1].filter((x) => ["account", "look"].includes(x[0]));
  for (let i = SECTION_GROUPS.length - 1; i >= 0; i--) if (!SECTION_GROUPS[i][1].length) SECTION_GROUPS.splice(i, 1);
}
const SECTIONS = PANE_DEFS;
const SEC_PANES = Object.fromEntries(SECTION_GROUPS.flatMap(([, items]) => items).map((x) => [x[0], x[4]]));
const PANE_SEC = {}; for (const [sec, panes] of Object.entries(SEC_PANES)) for (const p of panes) PANE_SEC[p] = sec;
const FORM_PANES = new Set(["connect", "model", "reply", "study", "cache", "feedback", "backup"]);   // панели с общей кнопкой «Сохранить»
let curSection = ROLE === "admin" ? "connect" : "account", curFile = "", fileSaved = "", filesLoaded = false;
const isOpen = () => !$("modal").classList.contains("hidden");

// Значения полей: sv.cur (сейчас), sv.orig (как сохранено на сервере). Виджеты подписаны на своё поле.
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
  $("m-note").textContent = n ? "Есть несохранённые изменения" : "Все изменения сохранены";
  $("m-foot").classList.toggle("dirty", !!n);
}
function svBind(name, kind, render) { (sv.subs[name] = sv.subs[name] || []).push(render); sv.kinds[name] = kind; }

// ---- цены и модели ----
const MODELS = { list: [], recs: {}, loaded: false, source: "", updated: 0, loading: null };
function loadModels(force) {
  if (MODELS.loading && !force) return MODELS.loading;
  MODELS.loading = api("GET", "/api/models" + (force ? "?force=1" : "")).then((d) => {
    Object.assign(MODELS, { list: d.models, recs: d.recs, loaded: true, source: d.source, updated: d.updated });
    document.dispatchEvent(new Event("models-loaded"));
    return d;
  }).catch((e) => { MODELS.loading = null; throw e; });
  return MODELS.loading;
}
const modelById = (id) => MODELS.list.find((m) => m.id === id);
const money = (v) => (v == null ? "—" : v === 0 ? "бесплатно" : "$" + +Number(v).toPrecision(3));
// Типичный запрос: 7000 токенов на входе (около половины из них постоянная часть, которую кэш удешевляет) и 350 на выходе
function costPerAnswer(m) {
  if (!m || m.in == null || m.out == null) return null;
  const cached = m.cache_read != null ? 3500 * m.cache_read + 3500 * m.in : 7000 * m.in;
  return (cached + 350 * m.out) / 1e6;
}
const fmtCost = (c) => (c == null ? "" : "≈ $" + (c < 0.001 ? c.toFixed(5) : c < 0.1 ? c.toFixed(4) : c.toFixed(3)) + " за ответ");
const fmtCtx = (n) => (n ? (n >= 1e6 ? +(n / 1e6).toFixed(1) + "M" : Math.round(n / 1000) + "K") + " контекст" : "");
function vendorTile(vendor) {
  const t = el("span", "vtile", (vendor || "?").trim()[0] || "?");
  let h = 0; for (const ch of vendor || "") h = (h * 31 + ch.charCodeAt(0)) % 360;
  t.style.setProperty("--h", h);
  return t;
}
function badge(text, cls) { return el("span", "pm-badge" + (cls ? " " + cls : ""), text); }

// ---- карточки и поля ----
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
  // ровная сетка одинаковых ячеек: 6 вариантов это 3 + 3, а не 5 + 1 (иначе нет симметрии)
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
// Свой диапазон длины: два числа «от» и «до». Видны, только когда в переключателе выбран «Свой диапазон».
function fRange(lenField, minName, maxName, o) {
  const wrap = el("div", "rangebox hidden"), row = el("div", "range-row"), hint = el("div", "seg-desc");
  const make = (label) => {
    const box = el("label", "range-in"), inp = el("input");
    inp.type = "number"; inp.min = o.min; inp.max = o.max; inp.step = o.step;
    box.append(el("span", "muted", label), inp, el("span", "muted", o.unit));
    return [box, inp];
  };
  const [lowBox, low] = make("от"), [highBox, high] = make("до");
  const note = () => { hint.textContent = o.note(Number(sv.cur[minName]), Number(sv.cur[maxName])); };
  low.oninput = () => { const v = Number(low.value); svSet(minName, v, true); if (Number(sv.cur[maxName]) < v) svSet(maxName, v, true); };
  high.oninput = () => { const v = Number(high.value); svSet(maxName, v, true); if (Number(sv.cur[minName]) > v) svSet(minName, v, true); };
  svBind(minName, "number", (v) => { if (document.activeElement !== low) low.value = v; note(); });
  svBind(maxName, "number", (v) => { if (document.activeElement !== high) high.value = v; note(); });
  svBind(lenField, "text", (v) => wrap.classList.toggle("hidden", v !== "custom"));
  row.append(lowBox, highBox); wrap.append(row, hint);
  return wrap;
}
// выбор модели: краткая сводка (название, цена) и кнопка, открывающая окно выбора
function fModel(name, purpose, o) {
  const wrap = el("div", "modelpick"), info = el("div", "mp-info"), btn = el("button", "primary", "Выбрать"); btn.type = "button";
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
      if (m.vision) chips.append(badge("картинки", "ok"));
      const est = fmtCost(costPerAnswer(m)); if (est) chips.append(badge(est, "est"));
      info.append(chips);
    }
  };
  svBind(name, "text", render);
  document.addEventListener("models-loaded", render);
  return wrap;
}
// выбор провайдера основной модели
function fProvider() {
  const wrap = el("div", "modelpick"), info = el("div", "mp-info"), btn = el("button", "primary", "Выбрать"); btn.type = "button";
  btn.onclick = () => openProviders();
  wrap.append(info, btn);
  svBind("PROVIDER", "text", (v) => {
    const t = PROVIDER_CHOICES.find((c) => c[0] === v);
    info.replaceChildren(el("div", "mp-name", t ? t[1] : "Провайдер: " + v), el("div", "mp-id muted", t ? t[2] : "Запросы идут к этому провайдеру, при его сбое OpenRouter подставит другого."));
  });
  return wrap;
}
const PROVIDER_CHOICES = [
  ["", "Автоматически", "OpenRouter выбирает сам и держит запросы на одном провайдере, чтобы работал кэш. Рекомендуем."],
  ["sort:throughput", "Самый быстрый", "Провайдер с самой высокой скоростью генерации: ответ пишется быстрее."],
  ["sort:latency", "Самый быстрый отклик", "Провайдер, который быстрее всех начинает отвечать."],
  ["sort:price", "Самый дешёвый", "Провайдер с наименьшей ценой за токен."],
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
  // меню слева
  for (const [group, items] of SECTION_GROUPS) {
    $("m-nav").append(el("div", "m-group", group));
    for (const [id, icon, label] of items) {
      const b = el("button", "m-item", label);
      b.type = "button"; b.dataset.sec = id; b.dataset.ic = icon;
      b.onclick = () => selectSection(id);
      $("m-nav").append(b);
    }
  }
  // заголовки панелей: у готовых панелей заменяется старый <h2>
  for (const sec of SECTIONS) {
    const pane = $("pane-" + sec[0]), old = pane.querySelector(".pane-title");
    if (old) old.replaceWith(paneHead(sec)); else pane.prepend(paneHead(sec));
  }
  const form = (id) => $("form-" + id);

  // --- Подключение ---
  const keyHint = " Хранится только в файле .env на этом компьютере. Оставьте пустым, чтобы не менять.";
  form("connect").append(
    card("key", "Ключ OpenRouter", "Без него нейросеть не отвечает. Это единственный обязательный ключ." + keyHint,
         el("div", "ctl-col")),
    card("chart", "Management-ключ OpenRouter", "Необязательно: нужен только для графика расходов по дням прямо из OpenRouter." + keyHint, el("div", "ctl-col")),
    card("send", "Токен Telegram-бота", "Необязательно. Бот отвечает только вам и запускается сразу после сохранения. Токен выдаёт @BotFather." + keyHint, el("div", "ctl-col")),
    card("route", "Прокси для Telegram", "Нужен, если Telegram закрыт вашим провайдером или страной («нет связи с Telegram»). Пример: http://127.0.0.1:7890 или socks5://127.0.0.1:1080. Пусто: напрямую (или как настроен системный прокси / VPN).", el("div", "ctl-col")));
  const cards = form("connect").children;
  cards[0].querySelector(".ctl-col").append(fSecret("API_KEY", "sk-or-…"), linkTo("https://openrouter.ai/keys", "Получить ключ"));
  cards[1].querySelector(".ctl-col").append(fSecret("MANAGEMENT_KEY", "ключ управления"), linkTo("https://openrouter.ai/settings/management-keys", "Создать management-ключ"));
  const tgState = el("div", "seg-desc");
  cards[2].querySelector(".ctl-col").append(fSecret("TELEGRAM_BOT_TOKEN", "123456:ABC…"), tgState);
  cards[3].querySelector(".ctl-col").append(fText("TELEGRAM_PROXY", "http://127.0.0.1:7890"));
  const tgCheck = el("button", "", "Проверить связь с Telegram"); tgCheck.type = "button";
  const tgOut = el("pre", "seg-desc"); tgOut.style.cssText = "white-space:pre-wrap;margin:6px 0 0";
  tgCheck.onclick = async () => {
    tgCheck.disabled = true; tgOut.textContent = "Проверяю (до 30 секунд)…";
    try { tgOut.textContent = (await api("POST", "/api/telegram/diagnose")).lines.join("\n"); } catch (e) { tgOut.textContent = e.message; }
    tgCheck.disabled = false;
  };
  cards[3].querySelector(".ctl-col").append(tgCheck, tgOut);
  const tgRefresh = async () => {
    try {
      const d = await api("GET", "/api/telegram/status");
      tgState.textContent = { off: "Бот не запущен: токен не задан.", ok: "Подключён" + (d.bot ? ": @" + d.bot : "") + ".", stopped: "Остановлен: " + d.error,
        connecting: "Нет связи с Telegram, пробую снова. " + (d.error || "") }[d.state] || "";
    } catch (e) { /* не страшно */ }
  };
  tgRefresh(); const tgTimer = setInterval(() => { if (!tgState.isConnected) clearInterval(tgTimer); else tgRefresh(); }, 4000);

  // --- Модели и скорость ---
  form("model").append(
    card("sparkles", "Основная модель", "Пишет ответы клиентам в чате и в письмах. Откройте список: там рекомендации и цены.", fModel("MODEL", "main", {})),
    card("route", "Провайдер", "Кто физически запускает модель: от него зависят скорость, цена и кэш запроса. Цены провайдеров видны в окне выбора.", fProvider()),
    card("zap", "Служебная модель", "Дешёвая и быстрая: определяет язык клиента и переводит ответ, если он вышел не на том языке. Основная модель на это не тратится.",
         fModel("FAST_MODEL", "fast", { allowEmpty: true, empty: "Как основная", emptyHint: "Служебные задачи выполняет основная модель (дороже и медленнее)." })),
    card("shield", "Запасная модель", "Если основная не ответила (сбой, перегрузка, таймаут), запрос сам повторится на запасной: ошибка не дойдёт до вас. Ошибки ключа и баланса не повторяются. Служебные задачи не затрагиваются.",
         fModel("FALLBACK_MODEL", "fallback", { allowEmpty: true, empty: "Не использовать", emptyHint: "При сбое основной модели вы увидите ошибку." })),
    card("brain", "Модель для «Размышления»", "Отвечает, когда в чате нажата кнопка «Размышление». Можно выбрать более сильную модель: она дороже, но точнее на сложных вопросах.",
         fModel("THINK_MODEL", "main", { allowEmpty: true, empty: "Как основная", emptyHint: "Размышляет основная модель." })),
    card("shield", "Проверка ответа перед показом", "Основная модель перечитывает черновик: противоречия, факты не из базы, лишние вставки, благодарность за скриншот, эмпатия и ваша пометка. Если нашла ошибки, ответ один раз пишется заново. Около +1-2 с и +$0.001.", fToggle("VERIFY_ANSWERS"), true),
    card("eye", "Модель для скриншотов", "Читает картинки от клиентов и пересказывает их текстом. Должна понимать изображения.", fModel("VISION_MODEL", "vision", {})),
    card("zap", "Показывать ответ по мере написания", "Первые слова появляются через секунду, пока модель дописывает остальное. Скорость самой модели не меняется, но ждать вслепую не приходится.", fToggle("STREAM"), true),
    card("layers", "Кэш запроса", "Постоянная часть запроса (роль и правила, около половины всех токенов) запоминается у провайдера: она дешевле до 90% и обрабатывается быстрее. Работает у Claude и Qwen по маркеру, у остальных автоматически.", fToggle("PROMPT_CACHE"), true),
    card("clock", "Как долго держать кэш", "Кэш живёт, пока запросы идут чаще, чем раз в это время. Час стоит чуть дороже при записи, но выгоден, если вы отвечаете не непрерывно.",
         fSeg("PROMPT_CACHE_TTL", [["5m", "5 минут", "Запись дешевле. Подходит, если запросы идут один за другим."], ["1h", "1 час", "Запись стоит вдвое больше, зато кэш не пропадает в паузах."]])),
    card("chart", "Сколько запросов шло через кэш", "Доля входных токенов, которые провайдер взял из кэша, за всё время (счётчик в шапке). У модели без кэша тут 0%: тогда выберите её провайдера вручную (для Qwen обычно Alibaba) в карточке «Провайдер»: при «Автоматически» запросы скачут между провайдерами, и кэш не успевает сработать.", (() => {
      const w = el("div"), out = el("div", "cache-probe hidden");
      const b = pbtn("Проверить кэш сейчас", "refresh", async () => {
        b.disabled = true; b.textContent = "Проверяю…"; out.classList.add("hidden");
        try {
          const r = await api("POST", "/api/cache-test", {});
          if (r.usage) renderUsage(r.usage);
          out.replaceChildren(el("div", r.ok ? "fb-res ok" : "fb-res warn", r.verdict),
            el("div", "muted", r.calls.map((c) => "Запрос " + c.n + ": вход " + fmt(c.prompt) + ", из кэша " + fmt(c.read) + ", записано в кэш " + fmt(c.write) + (c.provider ? ", провайдер " + c.provider : "")).join("  ·  ")));
        } catch (e) { out.replaceChildren(el("div", "fb-res warn", e.message)); }
        out.classList.remove("hidden"); b.disabled = false; b.textContent = "Проверить кэш сейчас";
      });
      b.title = "Два одинаковых запроса подряд к основной модели (около 2,5 тысячи токенов каждый, доли цента): покажет, пишет ли провайдер кэш и читает ли его";
      w.append(el("div", "muted cache-stat"), el("div", "cache-advice hidden"), b, out);
      return w;
    })()),
    card("search", "Поиск по базе знаний (эмбеддинги)", "Вместо всей базы модель получает только подходящие к вопросу статьи, шаблоны и ваши сохранённые ответы. Это в разы меньше токенов. Сам поиск почти бесплатен: считается вектор одного вопроса. Если выключить, в каждый запрос уйдёт вся база целиком.", fToggle("KB_SEARCH"), true),
    card("layers", "Сколько базы знаний отправлять", "Предел текста статей в одном запросе, в знаках. Меньше: дешевле и быстрее, но больше шанс, что нужной статьи не окажется (тогда сайт сам повторит запрос со всей базой). Работает вместе с поиском выше.",
         fNumber("KB_BUDGET", { min: 2000, max: 80000, step: 1000, unit: "знаков", presets: [[6000, "6 000"], [10000, "10 000"], [14000, "14 000"], [24000, "24 000"]] })),
    card("thermo", "Температура", "Насколько свободно пишет модель. Для поддержки лучше низкая: ответы получаются ровными и по базе знаний.",
         fSlider("TEMPERATURE", { min: 0, max: 1.5, step: 0.05, left: "Строго и стабильно", right: "Свободнее и разнообразнее", fmt: (v) => v.toFixed(2) })));
  if (lastUsage) renderUsage(lastUsage);
  api("GET", "/api/cache-advice").then((a) => {            // подсказка: умеет ли выбранная модель и провайдер кэш (по данным OpenRouter)
    const box = document.querySelector(".cache-advice");
    if (!a || !box) return;
    box.textContent = (a.status === "no" || a.status === "warn" ? "⚠ " : "") + a.text;
    box.className = "cache-advice " + (a.status === "no" || a.status === "warn" ? "warn" : "muted");
  }).catch(() => {});

  // --- Ответы ---
  form("reply").append(
    card("chat", "Длина ответа в чате", "Сколько текста писать клиенту в чате. Выберите готовый вариант или задайте свой диапазон.",
         lengthControl(fSeg("CHAT_LENGTH", [["rules", "Как в правилах", "Длина берётся из текста правил чата: 200–800 знаков."], ["short", "Короткий", "100–350 знаков: только суть."],
                              ["medium", "Средний", "300–800 знаков."], ["long", "Длинный", "700–1500 знаков: все шаги и важные оговорки."], ["full", "Подробный", "1200–2500 знаков: полный разбор с причинами и что делать, если шаг не помог."],
                              ["custom", "Свой диапазон", "Задайте минимум и максимум знаков (с пробелами) ниже."]]),
                       fRange("CHAT_LENGTH", "CHAT_LENGTH_MIN", "CHAT_LENGTH_MAX", { min: 20, max: 8000, step: 10, unit: "знаков",
                         note: (a, b) => "Примерно " + Math.round(a / 6) + "–" + Math.round(b / 6) + " слов. Модель держится в диапазоне приблизительно: считать знаки точно она не умеет." }))),
    card("pencil", "Подгонять ответ под диапазон", "Если ответ в чате вышел заметно длиннее или короче выбранного диапазона, сайт один раз просит модель переписать его (абзацы и шаги сохраняются). Это отдельный запрос: он добавляет время и немного расходов. Выключите, если важнее скорость, а диапазон вас не волнует.", fToggle("LENGTH_REWRITE"), true),
    card("mail", "Длина письма", "Основная часть письма. Приветствие, подпись и остальные части шаблона не сокращаются.",
         lengthControl(fSeg("EMAIL_LENGTH", [["rules", "Как в правилах", "3–6 предложений."], ["short", "Короткое", "2–4 предложения."], ["medium", "Среднее", "5–8 предложений в двух абзацах."],
                               ["long", "Длинное", "8–14 предложений: все шаги по порядку и что делать, если не помогло."], ["full", "Подробное", "14–22 предложения: полное объяснение, типичные ошибки и дальнейшие шаги."],
                               ["custom", "Свой диапазон", "Задайте минимум и максимум предложений ниже."]]),
                       fRange("EMAIL_LENGTH", "EMAIL_SENTENCES_MIN", "EMAIL_SENTENCES_MAX", { min: 1, max: 60, step: 1, unit: "предложений",
                         note: (a, b) => "Основная часть письма: от " + a + " до " + b + " предложений." }))));

  // --- Ассистент ---
  form("study").append(
    card("bulb", "Модель ассистента", "Отвечает в разделе «Ассистент». Для сложных вопросов и кода лучше взять модель посильнее.",
         fModel("ASSISTANT_MODEL", "study", { allowEmpty: true, empty: "Как основная", emptyHint: "Та же модель, что отвечает клиентам." })),
    card("code", "Просмотр кода проектом", "Ассистент может сам открыть нужную функцию или файл проекта (только чтение, по частям, без ключей и данных), чтобы ответить про ваш код.", fToggle("ASSISTANT_CODE_LOOKUP")),
    card("chat", "Длина ответа ассистента", "Максимум токенов в одном ответе. Короткие вопросы всё равно получают короткие ответы.",
         fNumber("ASSISTANT_MAX_TOKENS", { min: 200, max: 8000, step: 100, unit: "токенов", presets: [[600, "Коротко"], [1500, "Обычно"], [3000, "Подробно"], [6000, "Очень подробно"]] })));

  // --- Кэш и лимит ---
  form("cache").append(
    card("database", "Порог совпадения с кэшем", "Насколько вопрос должен быть похож на сохранённый, чтобы получить готовый ответ без запроса к модели.",
         fSlider("CACHE_THRESHOLD", { min: 0, max: 100, step: 1, left: "Находит чаще, но может ошибиться", right: "Только очень похожие", fmt: (v) => Math.round(v) + "%" })),
    card("wallet", "Лимит токенов", "При достижении лимита запросы к модели блокируются, кэш продолжает работать. 0 = без лимита.",
         fNumber("TOKEN_LIMIT", { min: 0, max: 1e12, step: 100000, unit: "токенов всего", presets: [[0, "Без лимита"], [1000000, "1 млн"], [5000000, "5 млн"], [10000000, "10 млн"], [50000000, "50 млн"]] })));

  // помощники оператора
  form("reply").append(card("tag", "Тема обращения", "Служебная модель коротко пишет, о чём вопрос клиента (например «не подключается устройство»). Тема видна над ответом, становится названием вкладки и попадает в отчёт. Стоит доли цента.", fToggle("TOPIC_ENABLED"), true));
  form("cache").append(card("bell", "Предупреждение о конце денег", "Когда на счёте OpenRouter (или в лимите ключа) остаётся меньше этой суммы, наверху появляется предупреждение. Остаток виден, если у ключа задан лимит или добавлен management-ключ.",
    fNumber("BALANCE_WARN_USD", { min: 0, max: 100000, step: 0.5, unit: "$ на счёте", presets: [[0, "Не предупреждать"], [0.5, "$0.5"], [1, "$1"], [5, "$5"], [10, "$10"]] })));
  form("feedback").append(card("star", "Добавлять правила сразу", "Выключено: из вашего замечания модель только предлагает правило, а добавляете его вы сами. Включено: правило появляется само, если такого ещё нет.", fToggle("FEEDBACK_AUTO_RULES"), true));
  form("backup").append(card("archive", "Ежедневная копия", "Пока сайт работает, раз в сутки сам делает копию данных и текстов.", fToggle("BACKUP_AUTO"), true),
    card("layers", "Сколько копий хранить", "Старые копии удаляются сами.", fNumber("BACKUP_KEEP", { min: 1, max: 200, step: 1, unit: "штук", presets: [[7, "7"], [14, "14"], [30, "30"]] })));

  // значки у строк «Оформления»
  const labelIcons = { "Цвета": "palette", "Стиль": "panel", "Окно чата": "chat", "Шрифт": "type", "Плотность": "rows", "Скругления": "round", "Ширина контента": "expand" };
  document.querySelectorAll(".set-label").forEach((n) => { const ic = labelIcons[n.textContent.trim()]; if (ic) n.dataset.ic = ic; });

  $("m-save").onclick = saveAll;
  $("m-reset").onclick = () => { for (const k of Object.keys(sv.cur)) svSet(k, sv.orig[k] ?? ""); svDirty(); };
  document.querySelectorAll("#m-scroll .field select").forEach(enhanceSelect);
}

// значения с сервера -> поля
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
      chip.textContent = flags[name] ? "Задан ✓" : "Не задан";
      chip.className = "chip " + (flags[name] ? "ok" : "off");
    }
  }
  svDirty();
}

function selectSection(id) {
  const first = Object.keys(SEC_PANES)[0];
  let sec = SEC_PANES[id] ? id : PANE_SEC[id];
  if (!sec || !SEC_PANES[sec]) sec = first;            // у обычного пользователя нет админских разделов: открываем первый доступный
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
  api("GET", "/api/version").then((v) => { $("m-ver").textContent = "Версия " + v.version; }).catch(() => {});
  selectSection(sec || curSection);
  if (ROLE !== "admin") return;                         // настройки сервера (ключи, модели) видит и меняет только администратор
  loadModels().catch(() => {});
  try { fillSettings(await api("GET", "/api/settings")); }
  catch (e) { $("m-note").textContent = e.message; }
}

function closeSettings() {
  if (svChanged().length && !confirm("Есть несохранённые изменения настроек. Закрыть и потерять их?")) return;
  if (fileDirty() && !confirm("В тексте есть несохранённые изменения. Закрыть и потерять их?")) return;
  if (codeDirty() && !confirm("В файле проекта есть несохранённые изменения. Закрыть и потерять их?")) return;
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
    $("m-note").textContent = "Сохранено ✓ Действует сразу, перезапуск не нужен.";
    toast("Настройки сохранены", { kind: "ok", target: { settings: curSection } });
  } catch (e) { $("m-note").textContent = e.message; svDirty(); }
}

// ---------- окно выбора модели ----------
const PM = { field: "", purpose: "main", tab: "rec", opts: {} };
const PURPOSES = {
  fallback: ["Запасная модель", "Отвечает вместо основной, если та не справилась. Лучше выбрать надёжную и недорогую."],
  main: ["Основная модель", "Отвечает клиентам в чате и в письмах. Важны качество и скорость ответа."],
  fast: ["Служебная модель", "Определяет язык и переводит. Нужна самая дешёвая и быстрая."],
  vision: ["Модель для скриншотов", "Читает картинки. Показаны только модели, которые понимают изображения."],
  study: ["Модель ассистента", "Отвечает в разделе «Ассистент»."],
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
  loadModels().then(() => { if (!$("pick-modal").classList.contains("hidden")) { if (PM.tab === "all" && (MODELS.recs[recKey(purpose)] || []).length) PM.tab = "rec"; pmRender(); } }).catch((e) => { $("pm-meta").textContent = "Список не загрузился: " + e.message; });
}
function pmClose() { $("pick-modal").classList.add("hidden"); }
// выбор модели или провайдера в окне выбора сохраняется сразу, без кнопки «Сохранить»; остальные несохранённые правки формы не трогаются
async function saveNow(name, value, what) {
  svSet(name, value, true);
  try {
    await api("POST", "/api/settings", { [name]: value });
    sv.orig[name] = value; svDirty();
    toast(what + ": " + (value ? value.split("/").pop() : "по умолчанию") + ". Сохранено, уже работает.", { kind: "ok", target: { settings: "model" } });
    loadStatus().catch(() => {});
  } catch (e) { toast("Не сохранилось: " + e.message, { kind: "warn" }); }
}
function pmChoose(id) { saveNow(PM.field, id, PM.field === "MODEL" ? "Основная модель" : PM.field === "FALLBACK_MODEL" ? "Запасная модель" : PM.field === "FAST_MODEL" ? "Служебная модель" : PM.field === "THINK_MODEL" ? "Модель для «Размышления»" : PM.field === "VISION_MODEL" ? "Модель для скриншотов" : "Модель"); pmClose(); }
function pmRow(m, rec) {
  const sel = sv.cur[PM.field] === m.id;
  const row = el("div", "pm-row" + (sel ? " sel" : ""));
  const main = el("div", "pm-main"), name = el("div", "pm-name", m.name);
  for (const b of m.badges || []) name.append(badge(b, b === "Качество" || b === "Максимум" ? "gold" : b === "Кэш" ? "ok" : ""));
  if (!rec && m.vision) name.append(badge("картинки", "ok"));
  main.append(name, el("div", "pm-id", m.id + (m.ctx ? " · " + fmtCtx(m.ctx) : "")));
  if (m.note) main.append(el("div", "pm-note", m.note));
  const price = el("div", "pm-price"), est = fmtCost(costPerAnswer(m));
  price.append(el("b", "", money(m.in) + " / " + money(m.out)), el("span", "", "вход / выход, за 1 млн"));
  if (m.cache_read != null) price.append(el("span", "", "из кэша " + money(m.cache_read)));
  if (est) price.append(el("span", "est", est));
  const btn = el("button", sel ? "" : "primary", sel ? "Выбрана" : "Выбрать"); btn.type = "button"; btn.disabled = sel;
  if (sel) btn.dataset.ic = "check";
  row.append(vendorTile(m.vendor), main, price, btn);
  row.onclick = () => { if (!sel) pmChoose(m.id); };
  return row;
}
function pmRender() {
  document.querySelectorAll("#pm-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.pm === PM.tab));
  const q = $("pm-search").value.trim().toLowerCase(), onlyVision = $("pm-vis").checked || PM.purpose === "vision", sort = $("pm-sort").value;
  const list = $("pm-list");
  list.replaceChildren();
  $("pm-sort").parentElement.classList.toggle("hidden", PM.tab === "rec");
  if (PM.opts.allowEmpty && !q) {
    const row = el("div", "pm-row empty" + (!sv.cur[PM.field] ? " sel" : ""));
    const t = el("span", "vtile", "↺"); t.style.setProperty("--h", 220);
    const main = el("div", "pm-main"); main.append(el("div", "pm-name", PM.opts.empty || "Как основная"), el("div", "pm-note", PM.opts.emptyHint || ""));
    const btn = el("button", !sv.cur[PM.field] ? "" : "primary", !sv.cur[PM.field] ? "Выбрано" : "Выбрать"); btn.type = "button"; btn.disabled = !sv.cur[PM.field];
    row.append(t, main, el("div"), btn); row.onclick = () => pmChoose("");
    list.append(row);
  }
  let items;
  if (PM.tab === "rec" && !q) {
    items = (MODELS.recs[recKey(PM.purpose)] || []).filter((m) => !onlyVision || m.vision);
    items.forEach((m) => list.append(pmRow(m, true)));
    if (!items.length) list.append(el("div", "pm-empty muted", MODELS.loaded ? "Рекомендаций нет. Откройте «Все модели»." : "Загружаю список моделей…"));
  } else {
    items = MODELS.list.filter((m) => (!onlyVision || m.vision) && (!q || (m.id + " " + m.name + " " + m.vendor).toLowerCase().includes(q)));
    const key = { price: (m) => (m.in ?? 9e9) + (m.out ?? 9e9), new: (m) => -(m.created || 0), name: (m) => m.name.toLowerCase() }[sort];
    items = items.slice().sort((a, b) => (key(a) > key(b) ? 1 : key(a) < key(b) ? -1 : 0));
    items.slice(0, 120).forEach((m) => list.append(pmRow(m, false)));
    if (items.length > 120) list.append(el("div", "pm-empty muted", "Показаны первые 120 из " + items.length + ". Уточните поиск."));
    if (!items.length) list.append(el("div", "pm-empty muted", MODELS.loaded ? "Ничего не найдено." : "Загружаю список моделей…"));
    // своя модель: ввести название вручную
    if (q && /^[\w.\-:~]+\/[\w.\-:~]+$/.test($("pm-search").value.trim()) && !modelById($("pm-search").value.trim())) {
      const id = $("pm-search").value.trim();
      const row = el("div", "pm-row"); const btn = el("button", "primary", "Использовать"); btn.type = "button";
      const main = el("div", "pm-main"); main.append(el("div", "pm-name", "Своя модель"), el("div", "pm-id", id));
      row.append(vendorTile(id.split("/")[0]), main, el("div"), btn); row.onclick = () => pmChoose(id);
      list.prepend(row);
    }
  }
  const age = MODELS.updated ? new Date(MODELS.updated * 1000).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  $("pm-meta").textContent = MODELS.loaded ? (MODELS.source === "offline" ? "Нет связи с OpenRouter: показан короткий встроенный список. " : "Моделей: " + MODELS.list.length + (age ? " · обновлено " + age : "") + (MODELS.source === "cache" ? " (из сохранённого списка)" : "")) : "";
}
$("pm-close").onclick = pmClose;
$("pick-modal").addEventListener("mousedown", (e) => { if (e.target === $("pick-modal")) pmClose(); });
document.querySelectorAll("#pm-tabs button").forEach((b) => { b.onclick = () => { PM.tab = b.dataset.pm; pmRender(); }; });
$("pm-search").oninput = pmRender; $("pm-vis").onchange = pmRender; $("pm-sort").onchange = pmRender;
$("pm-refresh").onclick = async () => { $("pm-meta").textContent = "Обновляю…"; try { await loadModels(true); pmRender(); } catch (e) { $("pm-meta").textContent = e.message; } };

// ---------- окно выбора провайдера ----------
function openProviders() {
  const model = sv.cur.MODEL;
  $("prov-sub").textContent = model ? "Для модели " + model : "";
  $("prov-modal").classList.remove("hidden");
  $("prov-list").replaceChildren(el("div", "pm-empty muted", "Загружаю провайдеров…"));
  const choose = (value) => { saveNow("PROVIDER", value, "Провайдер"); $("prov-modal").classList.add("hidden"); };
  const draw = (rows, error) => {
    const list = $("prov-list"); list.replaceChildren();
    const cur = sv.cur.PROVIDER || "";
    list.append(el("div", "pm-group", "Как выбирать"));
    for (const [value, title, hint] of PROVIDER_CHOICES) {
      const sel = cur === value, row = el("div", "pm-row" + (sel ? " sel" : ""));
      const tile = el("span", "ic-tile"); tile.dataset.ic = value === "" ? "sparkles" : value === "sort:price" ? "dollar" : value === "sort:latency" ? "clock" : "gauge";
      const main = el("div", "pm-main"); main.append(el("div", "pm-name", title), el("div", "pm-note", hint));
      const btn = el("button", sel ? "" : "primary", sel ? "Выбрано" : "Выбрать"); btn.type = "button"; btn.disabled = sel;
      row.append(tile, main, el("div"), btn); row.onclick = () => { if (!sel) choose(value); };
      list.append(row);
    }
    list.append(el("div", "pm-group", "Конкретный провайдер" + (rows ? " · цены за 1 млн токенов" : "")));
    if (error) list.append(el("div", "pm-empty muted", error));
    for (const p of rows || []) {
      const sel = cur === p.slug, row = el("div", "pm-row" + (sel ? " sel" : ""));
      const main = el("div", "pm-main"), name = el("div", "pm-name", p.name);
      if (p.explicit_cache) name.append(badge("кэш по маркеру", "ok"));
      else if (p.implicit_cache) name.append(badge("кэш автоматический", "ok"));
      if (p.regions > 1) name.append(badge(p.regions + " региона"));
      const facts = [p.uptime != null ? "доступность " + Math.round(p.uptime) + "%" : "", p.speed ? "≈ " + p.speed + " ток/с" : "", p.quant ? p.quant : "", p.ctx ? fmtCtx(p.ctx) : ""].filter(Boolean).join(" · ");
      main.append(name, el("div", "pm-id", facts || p.slug));
      const price = el("div", "pm-price");
      price.append(el("b", "", money(p.in) + " / " + money(p.out)), el("span", "", "вход / выход"));
      if (p.cache_read != null) price.append(el("span", "", "из кэша " + money(p.cache_read)));
      const btn = el("button", sel ? "" : "primary", sel ? "Выбран" : "Выбрать"); btn.type = "button"; btn.disabled = sel;
      row.append(vendorTile(p.name), main, price, btn); row.onclick = () => { if (!sel) choose(p.slug); };
      list.append(row);
    }
    if (rows && !rows.length) list.append(el("div", "pm-empty muted", "У OpenRouter нет данных о провайдерах этой модели."));
  };
  draw(null);
  api("GET", "/api/models/providers?model=" + encodeURIComponent(model || "")).then((d) => draw(d.providers)).catch((e) => draw([], "Не удалось получить список провайдеров: " + e.message));
}
$("prov-close").onclick = () => $("prov-modal").classList.add("hidden");
$("prov-modal").addEventListener("mousedown", (e) => { if (e.target === $("prov-modal")) $("prov-modal").classList.add("hidden"); });

// ---- тексты ----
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
  if (!force && name !== curFile && fileDirty() && !confirm("В тексте есть несохранённые изменения. Открыть другой файл и потерять их?")) return;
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
    $("f-note").textContent = "Сохранено";
    toast("Текст сохранён: " + curFile, { kind: "ok", icon: "file", target: { settings: "texts", file: curFile } });
    await loadStatus();
  } catch (e) { $("f-note").textContent = e.message; }
};

// ---- файлы проекта (только администратор) ----
const CD = { files: [], path: "", saved: "", sha: "", ro: true, left: 0, timer: 0, loaded: false };
const codeDirty = () => !!CD.path && $("cd-text").value !== CD.saved;

function cdLockView() {
  const on = CD.left > 0;
  $("cd-lock").textContent = on ? "Правка разрешена · " + Math.ceil(CD.left / 60) + " мин" : "Только просмотр";
  $("cd-lock").className = "chip " + (on ? "ok" : "off");
  $("cd-unlock").classList.toggle("hidden", on);
  $("cd-relock").classList.toggle("hidden", !on);
  if (on) $("cd-auth").classList.add("hidden");
  const editable = on && CD.path && !CD.ro;
  $("cd-text").readOnly = !editable;
  $("cd-save").disabled = !editable;
  $("cd-hint").textContent = !CD.path ? "" : CD.ro ? "Этот файл только для просмотра." : on ? (CD.path.endsWith(".py") ? "Правка кода (.py) применится после перезапуска сайта." : "Тексты и оформление применяются сразу (оформление — после обновления страницы).") : "Чтобы менять файл, нажмите «Разрешить правку».";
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
    if (d !== dir) { dir = d; rows.push(el("div", "cd-dir", d ? d + "/" : "Корень")); }
    const b = el("button", "", name + (f.ro ? " · просмотр" : ""));
    b.type = "button"; b.title = f.path; b.dataset.path = f.path;
    b.classList.toggle("active", f.path === CD.path);
    b.onclick = () => cdOpen(f.path);
    rows.push(b);
  }
  if (!rows.length) rows.push(el("div", "muted", "Ничего не найдено."));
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
  if (path !== CD.path && codeDirty() && !confirm("В файле есть несохранённые изменения. Открыть другой и потерять их?")) return;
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
    toast("Правка файлов разрешена на 15 минут", { kind: "ok", target: { settings: "code" } });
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
    $("cd-note").textContent = d.same ? "Изменений нет" : "Сохранено";
    if (d.restart) $("cd-restart").classList.remove("hidden");
    if (!d.same) toast("Файл сохранён: " + CD.path, { kind: "ok", icon: "code", target: { settings: "code" } });
  } catch (e) {
    $("cd-note").textContent = e.message;
    if (/подтвердите/.test(e.message)) cdSetLeft(0);
  }
};
$("cd-restart").onclick = async () => {
  if (!confirm("Перезапустить сайт? Он будет недоступен несколько секунд, ответы, которые пишутся сейчас, прервутся.")) return;
  try {
    await api("POST", "/api/admin/code/restart", {});
    $("cd-note").textContent = "Перезапуск… страница обновится сама.";
    setTimeout(() => location.reload(), 6000);
  } catch (e) { $("cd-note").textContent = e.message; }
};

// ---- статистика и график затрат ----
$("s-reset").onclick = async () => {
  if (!confirm("Обнулить счётчик токенов и расходов? График затрат не изменится. Отменить нельзя.")) return;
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
    const usd = (v) => v == null ? "нет" : "$" + Number(v).toFixed(4);
    const items = [["Сегодня", usd(k.usage_daily)], ["Неделя", usd(k.usage_weekly)], ["Месяц", usd(k.usage_monthly)], ["Всего по ключу", usd(k.usage)]];
    if (k.limit != null) items.push(["Остаток лимита", usd(k.limit_remaining)]);
    box.replaceChildren(...items.map(([t, v]) => { const d = el("div", "stat"); d.append(el("span", "", t), el("b", "", v)); return d; }));
    $("or-note").textContent = "Данные OpenRouter" + (k.label ? " по ключу «" + k.label + "»" : "") + ". Считается всё, что шло через этот ключ, в том числе из других программ.";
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
    $("st-limit").textContent = u.limit ? fmt(u.limit) : "нет";
    $("st-bar").style.width = (u.current_million / 10000) + "%";
    $("st-million").textContent = fmt(u.current_million) + " из 1 000 000 в текущем миллионе";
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
      return { t: t.getTime(), label: t.toLocaleDateString("ru-RU", dm), value: d[key] || 0 };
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
      items.push({ t: d.getTime(), label: d.toLocaleDateString("ru-RU", dm), value: 0 });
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
        ? x.toLocaleDateString("ru-RU", dm) + " " + x.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })
        : x.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    }
  }

  const n = items.length;
  let i0 = Math.floor(chart.lo / 100 * n), i1 = Math.ceil(chart.hi / 100 * n);
  if (i1 - i0 < 1) i1 = Math.min(n, i0 + 1);
  items = items.slice(i0, i1);
  chart.rangeText = items.length ? items[0].label + " — " + items[items.length - 1].label + " (" + items.length + " из " + n + ")" : "";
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
      const kind = chart.metric === "cost" ? "Расход" : "Токены";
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
    note.textContent = orError || (n ? "За " + n + " дн. по данным OpenRouter: " + fmtVal(total) : "OpenRouter пока не вернул данных за последние 30 дней.");
  } else {
    note.textContent = hist.length
            ? "В выбранном периоде: " + fmtVal(total)
            : "График наполняется по мере запросов к модели. История хранится на сервере и не теряется при перезапуске.";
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
  $("or-note").textContent = "Загрузка…";
  await loadOrKey();
  if (chart.source === "or") { await loadOrActivity(); drawChart(); }
};
$("ch-clear").onclick = async () => {
  if (!confirm("Очистить историю графика на сервере? Счётчик токенов не изменится.")) return;
  try { await api("POST", "/api/usage/history/clear"); hist = []; drawChart(); }
  catch (e) { $("chart-note").textContent = e.message; }
};

// ---- зум графика ----
const PRESETS = {
  req: [["1 ч", HOUR], ["6 ч", 6 * HOUR], ["24 ч", DAY], ["7 д", 7 * DAY], ["Всё", 0]],
  bars: [["7 д", 7 * DAY], ["14 д", 14 * DAY], ["30 д", 30 * DAY]],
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

// ---------- темы оформления ----------
// палитры: [название, светлая, тёмная]; у каждой: [id, цвет1, цвет2, акцент]
const PALETTES = [
  ["Авто", ["auto", "#f5f6f8", "#14161a", "#3b6cf6"], null],
  ["Основная", ["light", "#f5f6f8", "#ffffff", "#3b6cf6"], ["dark", "#14161a", "#1e2127", "#6b93ff"]],
  ["Песок", ["sand", "#f6f1e9", "#fffdf9", "#c2562b"], ["sand-dark", "#1c1814", "#25201a", "#e0794a"]],
  ["Океан", ["ocean", "#eef5f8", "#ffffff", "#0e8aa8"], ["ocean-dark", "#0b1a20", "#11262e", "#2bb5d1"]],
  ["Крем", ["cream", "#faf9f5", "#ffffff", "#c96442"], ["cream-dark", "#1f1d1a", "#292623", "#d9795a"]],
  ["Apple", ["apple", "#f5f5f7", "#ffffff", "#0071e3"], ["apple-dark", "#1c1c1e", "#2c2c2e", "#0a84ff"]],
  ["Бумага", ["paper", "#ffffff", "#e8e8e8", "#111111"], ["paper-dark", "#0e0e0e", "#262626", "#ebebeb"]],
  ["Кофе", ["coffee", "#f3ece6", "#fffaf6", "#8b5a3c"], ["coffee-dark", "#1d1612", "#271e18", "#c98a5e"]],
  ["Studio", ["studio", "#ffffff", "#eceef0", "#23272e", "#1668d6"], ["studio-dark", "#16181d", "#262a31", "#e9ecef", "#5c9dff"]],
];
// стили: [id, название, описание]
const STYLES = [
  ["apple", "Apple", "мягкие скругления, кнопки-таблетки"], ["studio", "Studio", "строгие прямые формы"],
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

// ---------- свои выпадающие списки ----------
let ddClose = null;   // закрыть открытый список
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

  // значение меняют из кода (select.value = ...): подпись должна обновляться
  const d = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  Object.defineProperty(sel, "value", {
    get() { return d.get.call(this); },
    set(v) { d.set.call(this, v); update(); },
  });
  new MutationObserver(update).observe(sel, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
  update();
}
document.querySelectorAll("select").forEach(enhanceSelect);
// списки, которые страница создаёт позже (отчёты, проверка качества, настройки), получают тот же вид сами
new MutationObserver((list) => {
  for (const m of list) for (const n of m.addedNodes) {
    if (n.nodeType !== 1) continue;
    if (n.tagName === "SELECT") enhanceSelect(n);
    else if (n.querySelectorAll) n.querySelectorAll("select").forEach(enhanceSelect);
  }
}).observe(document.body, { childList: true, subtree: true });

function renderThemePicker() {
  const save = async (obj) => { try { await api("POST", "/api/settings", obj); } catch (e) { /* локально уже работает */ } };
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
    el("div", "pal-group", "Как в системе"), grid([palCard(auto[1], "Авто: день и ночь")]),
    el("div", "pal-group", "Светлые"), grid(pairs.map(([name, light]) => palCard(light, name))),
    el("div", "pal-group", "Тёмные"), grid(pairs.map(([name, , dark]) => palCard(dark, name))));
  for (const [id, name, hint] of STYLES) {
    const btn = el("button", "opt-btn", name);
    btn.type = "button"; btn.dataset.id = id; btn.dataset.kind = "style"; btn.title = hint;
    btn.onclick = () => { applyStyle(id); save({ STYLE: id }); };
    $("opt-style").append(btn);
  }
  markPressed();
  // сервер главный: подтягиваем сохранённые цвета и стиль из settings.json
  api("GET", "/api/settings").then((v) => {
    if (v.THEME && THEME_IDS.indexOf(v.THEME) >= 0) applyTheme(v.THEME);
    if (v.STYLE && STYLE_IDS.indexOf(v.STYLE) >= 0) applyStyle(v.STYLE);
  }).catch(() => {});
}

const LAYOUT_OPTS = [
  { key: "chatMode", srv: "CHAT", box: "opt-chat", def: "imessage", opts: [["imessage", "iMessage"], ["telegram", "Telegram"]] },
  { key: "fontMode", srv: "FONT", box: "opt-font", opts: [["auto", "Как в стиле"], ["sans", "Без засечек"], ["serif", "С засечками"], ["mono", "Моно"], ["rounded", "Округлый"]] },
  { key: "densityMode", srv: "DENSITY", box: "opt-density", opts: [["auto", "Обычная"], ["compact", "Компактная"], ["comfy", "Просторная"]] },
  { key: "radiusMode", srv: "RADIUS", box: "opt-radius", opts: [["auto", "Как в стиле"], ["sharp", "Острые"], ["round", "Круглые"]] },
  { key: "widthMode", srv: "WIDTH", box: "opt-width", opts: [["auto", "Обычная"], ["narrow", "Узкая"], ["wide", "Широкая"]] },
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
        try { await api("POST", "/api/settings", { [g.srv]: v }); } catch (e) { /* локально уже работает */ }
      };
      box.append(b);
    }
    const known = (v) => g.opts.some((o) => o[0] === v);
    let cur = ""; try { cur = localStorage.getItem(g.key) || ""; } catch (e) {}
    mark(known(cur) ? cur : (g.def ? document.documentElement.dataset.chat : "auto"));
    settings.then((v) => { if (v && known(v[g.srv])) { try { localStorage.setItem(g.key, v[g.srv]); } catch (e) {} mark(v[g.srv]); applyLayout(); } });
  }
}

const attached = [];          // data-URL картинок (экран «Чат»)
const attachedT = [];         // то же для экрана «Тикеты»
const attachedA = [];         // то же для чата «Ассистент»
const onTicket = () => !$("view-ticket").classList.contains("hidden");
const onAssistant = () => !$("view-assistant").classList.contains("hidden");
const curImages = () => (onAssistant() ? attachedA : onTicket() ? attachedT : attached);
const imgErr = (m) => (onAssistant() ? asErr(m) : showError(m));   // ошибка там, где пользователь её увидит
const MAX_IMAGES = 4;

async function addImage(file) {
  if (!file || !file.type.startsWith("image/")) return;
  const list = curImages();
  if (list.length >= MAX_IMAGES) { imgErr("Не больше " + MAX_IMAGES + " картинок."); return; }
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);   // прозрачный PNG не станет чёрным
    ctx.drawImage(bmp, 0, 0, c.width, c.height);
    list.push(c.toDataURL("image/jpeg", 0.85));
    renderThumbs();
  } catch (e) { imgErr("Не удалось прочитать картинку."); }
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
// «Поиск в интернете»: модель ищет в сети то, чего нет в базе знаний (настройки телефона и т.п.). Состояние запоминается
function webSearchOn() { return $("web-btn") ? $("web-btn").getAttribute("aria-pressed") === "true" : false; }
(function webToggle() {
  const b = $("web-btn"); if (!b) return;
  const show = (on) => { b.setAttribute("aria-pressed", on ? "true" : "false"); b.classList.toggle("on", on); };
  let on = false; try { on = localStorage.getItem("webSearch") === "1"; } catch (e) {}
  show(on);
  b.onclick = () => {
    on = !webSearchOn(); show(on);
    try { localStorage.setItem("webSearch", on ? "1" : "0"); } catch (e) {}
    toast(on ? "Поиск в интернете включён: около $0.02 за ответ" : "Поиск в интернете выключен", { kind: on ? "ok" : "info" });
  };
})();
// «Размышление»: модель сначала обдумывает ответ (дольше и дороже). Состояние запоминается, как у поиска в интернете
function thinkOn() { return $("think-btn") ? $("think-btn").getAttribute("aria-pressed") === "true" : false; }
(function thinkToggle() {
  const b = $("think-btn"); if (!b) return;
  const show = (on) => { b.setAttribute("aria-pressed", on ? "true" : "false"); b.classList.toggle("on", on); };
  let on = false; try { on = localStorage.getItem("thinkMode") === "1"; } catch (e) {}
  show(on);
  b.onclick = () => {
    on = !thinkOn(); show(on);
    try { localStorage.setItem("thinkMode", on ? "1" : "0"); } catch (e) {}
    toast(on ? "Размышление включено: ответ точнее, но дольше и дороже" : "Размышление выключено", { kind: on ? "ok" : "info" });
  };
})();
// Быстрые пометки: дописывают в поле готовое «// …» для модели (как ваша обычная пометка)
const NOTE_CHIPS = [
  ["Короче", "ответь коротко, 2-3 предложения"],
  ["Больше эмпатии", "добавь тёплое сочувствие клиенту по его ситуации"],
  ["Только суть", "без шагов и лишних деталей, только суть"],
  ["Оцени скриншот", "оцени то, что на скриншоте: нормально или что поменять"],
  ["Уточни вопрос", "задай клиенту один короткий уточняющий вопрос"],
];
(function noteChips() {
  const box = $("note-chips"); if (!box) return;
  box.replaceChildren(...NOTE_CHIPS.map(([label, text]) => {
    const b = el("button", "note-chip", label);
    b.type = "button"; b.title = "Дописать пометку: // " + text;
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
// ---- перетаскивание картинок в любое место окна чата ----
let dragDepth = 0;
const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
// принимаем только на экране «Чат» и когда не открыты настройки
const canDrop = () => (!$("view-answer").classList.contains("hidden") || onTicket() || onAssistant()) && !isOpen();

document.addEventListener("dragenter", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth++;
  if (canDrop()) $("dropzone").classList.remove("hidden");
});
document.addEventListener("dragover", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();   // без этого браузер откроет картинку в новой вкладке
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
  if (!files.length) { imgErr("Это не картинка. Перетащите скриншот или фото (PNG, JPG)."); return; }
  files.forEach(addImage);
});
// ---------- тикеты ----------
async function makeTicket() {
  const text = $("t-raw").value.trim();
  const images = attachedT.slice();
  if (!text && !images.length) return;
  $("t-error").classList.add("hidden");
  $("t-result").classList.add("hidden");
  $("t-go").disabled = true;
  $("t-go").innerHTML = '<span class="spinner"></span>Думаю…';
  try {
    const r = await api("POST", "/api/ticket", { text, images, project: $("t-project").value });
    $("t-bubble").textContent = text + (images.length ? (text ? "\n" : "") + "📎 Скриншотов: " + images.length : "");
    $("t-shot-block").classList.toggle("hidden", !r.screenshot_text);
    $("t-shot-text").textContent = r.screenshot_text || "";
    attachedT.length = 0; renderThumbs();
    $("t-title").textContent = r.title;
    $("t-desc").textContent = r.description;
        const t = r.tokens || {};
    $("t-meta").textContent = "вход " + fmt(t.prompt_tokens || 0) + " · выход " + fmt(t.completion_tokens || 0)
      + " · всего " + fmt((t.prompt_tokens || 0) + (t.completion_tokens || 0))
      + " · $" + Number(t.cost || 0).toFixed(5) + " · " + r.seconds + " с";
    $("t-result").classList.remove("hidden");
    if (r.usage) renderUsage(r.usage);
  } catch (e) {
    $("t-error").textContent = e.message;
    $("t-error").classList.remove("hidden");
  } finally {
    $("t-go").disabled = false;
    $("t-go").textContent = "Сгенерировать";
  }
}
async function copyTicket(text) {
  const meta = $("t-meta"), old = meta.textContent;
  try { await navigator.clipboard.writeText(text); meta.textContent = "Скопировано"; }
  catch (e) { meta.textContent = "Не удалось скопировать"; }
  setTimeout(() => { meta.textContent = old; }, 1500);
}
$("t-go").onclick = makeTicket;
$("t-raw").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) makeTicket(); });
$("t-copy-title").onclick = () => copyTicket($("t-title").textContent);
$("t-copy-desc").onclick = () => copyTicket($("t-desc").textContent);
$("t-copy-all").onclick = () => copyTicket($("t-title").textContent + "\n\n" + $("t-desc").textContent);
// ---------- общие помощники для блоков кода (Ассистент) ----------
function inlineRender(node, text) {
  text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/).forEach((part) => {
    if (!part) return;
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) node.append(el("strong", "", part.slice(2, -2)));
    else if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) node.append(el("code", "", part.slice(1, -1)));
    else node.append(document.createTextNode(part));
  });
}
function codePre(code, cls) {                     // блок кода с той же подсветкой, что в редакторе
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
// ===================== панели настроек: оценки, отчёт, проверка качества, копии =====================
const fmtWhen = (t) => new Date(t * 1000).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const kb = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + " МБ" : Math.max(1, Math.round(n / 1024)) + " КБ");
function psec(title, hint) {
  const box = el("div", "psec"); box.append(el("div", "psec-title", title));
  if (hint) box.append(el("div", "psec-hint", hint));
  return box;
}
function pbtn(text, icon, onclick, cls) {
  const b = el("button", cls || "", text); b.type = "button"; if (icon) b.dataset.ic = icon; b.onclick = onclick; return b;
}
const scoreColor = (n) => "hsl(" + ((n - 1) / 9) * 125 + " 60% 52%)";

// ---------- Правила и оценки ----------
const SCOPE = { all: "все", chat: "чат", email: "письма", nestly: "Nestly", apps: "приложения" };
async function loadLikedNote() {
  try {
    const d = await api("GET", "/api/feedback?days=30");
    $("f-liked").textContent = "К примерам из этих файлов модель получает и ваши оценённые ответы (оценка " + d.stats.good_score + " и выше, сейчас " + d.stats.examples + " шт.). Их список и исключение ненужных: «Правила и оценки».";
  } catch (e) { $("f-liked").textContent = ""; }
}
// Правило вручную: пишете своими словами (можно по-русски), выбираете, где оно действует. Хранится по-английски, перевод автоматический.
function ruleForm(o) {
  const box = el("div", "rule-form");
  const ta = el("textarea"); ta.rows = 3; ta.value = o.text || ""; ta.placeholder = "Например: если устройство не подключается к Wi-Fi, сначала проси проверить, что сеть 2,4 ГГц, и только потом предлагай сброс";
  const grp = el("select"), mode = el("select");
  for (const [v, t] of [["all", "Все проекты"], ["nestly", "Nestly"], ["apps", "Приложения"]]) grp.add(new Option(t, v));
  for (const [v, t] of [["all", "Чат и письма"], ["chat", "Только чат"], ["email", "Только письма"]]) mode.add(new Option(t, v));
  grp.value = o.group || "all"; mode.value = o.mode || "all";
  const row = el("div", "rule-form-row"), err = el("div", "fb-res warn hidden");   // ошибка видна прямо в форме (уведомления под окном скрыты)
  const add = pbtn("Добавить правило", "check", async () => {
    add.disabled = true; add.textContent = "Добавляю…"; err.classList.add("hidden");
    try {
      const r = await api("POST", "/api/feedback/rule", { text: ta.value, group: grp.value, mode: mode.value, item: o.item || "" });
      if (r.usage) renderUsage(r.usage);
      toast("Правило добавлено", { kind: "ok", target: { settings: "feedback" } });
      if (o.done) o.done(r.rule);
    } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); add.disabled = false; add.textContent = "Добавить правило"; }
  }, "primary");
  row.append(el("span", "muted", "Действует:"), grp, mode, add);
  box.append(ta, row, err, el("div", "muted", "Можно писать по-русски и подробно: длинное замечание сайт сам сократит до короткого правила и переведёт на английский (один недорогой запрос). Оно попадёт в каждый следующий ответ."));
  return box;
}
const fbFilter = { project: "", score: 0, range: "all" };     // что выбрано в оценках: проект, одна оценка или диапазон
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
  // страница собирается отдельно и подменяется целиком: прокрутка и положение на странице при нажатии на график и проекты не сбрасываются
  const host = $("fb-body"), scroller = $("m-scroll"), keep = scroller.scrollTop, body = el("div");
  let d;
  try { d = await api("GET", "/api/feedback"); } catch (e) { host.replaceChildren(el("div", "notice err", e.message)); return; }

  // предложенные правила (если автоматическое добавление выключено)
  if (d.stats.pending.length) {
    const sec = psec("Предложенные правила", "Автоматическое добавление выключено: решите, что добавить.");
    for (const it of d.stats.pending) {
      const row = el("div", "prow"), txt = el("div", "prow-main");
      txt.append(el("div", "prow-title", it.rule), el("div", "prow-sub", "Ваше замечание: " + it.comment));
      row.append(txt, pbtn("Добавить", "check", async () => { await api("POST", "/api/feedback/" + it.id + "/approve", {}); toast("Правило добавлено", { kind: "ok" }); loadFeedbackPane(); }, "primary"),
                 pbtn("Отклонить", "x", async () => { await api("POST", "/api/feedback/" + it.id + "/reject", {}); loadFeedbackPane(); }));
      sec.append(row);
    }
    body.append(sec);
  }

  // выученные правила: на странице 5, остальные в окне «Смотреть все»
  const rules = psec("Выученные правила", "Они попадают в каждый запрос к модели. Правьте и удаляйте свободно; жёсткие ограничения всегда главнее.");
  if (!d.rules.length) rules.append(el("div", "pempty", "Пока нет правил. Оцените ответ кнопкой «Оценить» и напишите, что улучшить: из общего замечания получится правило."));
  const ruleRow = (r) => {
    const row = el("div", "prow"), main = el("div", "prow-main"), tags = el("div", "prow-tags");
    tags.append(el("span", "pm-badge", SCOPE[r.group] || r.group), el("span", "pm-badge", SCOPE[r.mode] || r.mode));
    if (r.date) tags.append(el("span", "muted", r.date));
    const text = el("div", "prow-title", r.text);
    main.append(tags, text);
    const edit = pbtn("Править", "pencil", () => {
      const ta = el("textarea"); ta.rows = 2; ta.value = r.text; text.replaceChildren(ta); ta.focus();
      edit.textContent = "Сохранить"; edit.className = "primary";
      edit.onclick = async () => { try { await api("PUT", "/api/feedback/rule/" + r.id, { text: ta.value }); toast("Правило сохранено", { kind: "ok", target: { settings: "feedback" } }); closeListModal(); loadFeedbackPane(); } catch (e) { toast(e.message, { kind: "warn" }); } };
    });
    row.append(main, edit, pbtn("Удалить", "trash", async () => { if (!confirm("Удалить правило?")) return; await api("DELETE", "/api/feedback/rule/" + r.id); closeListModal(); loadFeedbackPane(); }, "danger"));
    return row;
  };
  const FB_LIMIT = 5;
  for (const r of d.rules.slice(0, FB_LIMIT)) rules.append(ruleRow(r));
  if (d.rules.length > FB_LIMIT) rules.append(pbtn("Смотреть все правила (" + d.rules.length + ")", "list", () => {
    openListModal("Выученные правила", d.rules.length + " шт. Правьте и удаляйте свободно.", (tools, list) => {
      const q = el("input"); q.type = "search"; q.placeholder = "Поиск по правилам"; tools.append(q);
      const draw = () => { const t = q.value.trim().toLowerCase(); list.replaceChildren(...d.rules.filter((r) => !t || r.text.toLowerCase().includes(t)).map(ruleRow)); };
      q.oninput = draw; draw();
    });
  }, "more-btn"));
  rules.append(pbtn("Добавить правило вручную", "plus", () => {
    openListModal("Новое правило", "Своё правило для модели. Оно действует в каждом следующем ответе.", (tools, list) => {
      list.append(ruleForm({ done: () => { closeListModal(); loadFeedbackPane(); } }));
    });
  }, "more-btn"));
  body.append(rules);
  { const ac = card("shield", "Проверка правил", "Сайт сам найдёт противоречия между правилами и файлами правил, дубли, правила не в той группе и расхождения с базой знаний. Удалить можно сразу всё найденное или по одному."); const abtn = pbtn("Проверить правила", "check", () => auditModal(), "up-btn"); const w = el("div", "sc-ctl"); w.append(abtn); ac.querySelector(".sc-body").append(w); body.append(ac); }
  await loadEditsSection(body);

  // оценки: график и проекты кликабельны, список сжат до 5 с кнопкой «Смотреть ещё»
  const st = d.stats, stats = psec("Оценки за 30 дней");
  if (!st.count) stats.append(el("div", "pempty", "Оценок пока нет. Оценка без текста тоже сохраняется: она попадает в статистику, а с оценкой " + st.good_score + " и выше ответ становится образцом стиля."));
  else {
    const F = fbFilter;
    const all = st.rows || [];
    const byProject = (rows) => (F.project ? rows.filter((r) => (r.project || "—") === F.project) : rows);
    const inRange = (r) => F.score ? r.score === F.score : F.range === "low" ? r.score <= 5 : F.range === "high" ? r.score >= st.good_score : true;
    const scoped = byProject(all);
    const avgOf = (rows) => rows.length ? Math.round(10 * rows.reduce((a, r) => a + r.score, 0) / rows.length) / 10 : 0;
    const top = el("div", "fb-top");
    const avg = el("div", "fb-avg"); avg.append(el("b", "", String(avgOf(scoped))), el("span", "muted", "средняя из 10 · " + scoped.length + " " + (scoped.length % 10 === 1 && scoped.length % 100 !== 11 ? "оценка" : "оценок") + (F.project ? " · " + F.project : " · все проекты")));
    avg.style.setProperty("--c", scoreColor(Math.max(1, Math.round(avgOf(scoped)))));
    const dist = Array.from({ length: 10 }, (_, i) => scoped.filter((r) => r.score === i + 1).length), max = Math.max(...dist, 1);
    const bars = el("div", "fb-bars");
    dist.forEach((n, i) => {
      const col = el("button", "fb-bar" + (F.score === i + 1 ? " on" : "")); col.type = "button";
      const fill = el("i"); fill.style.height = Math.round((n / max) * 100) + "%"; fill.style.background = scoreColor(i + 1);
      col.title = "Оценка " + (i + 1) + ": " + n + (n ? ". Нажмите, чтобы показать их" : "");
      col.append(el("em", "", n ? String(n) : ""), fill, el("span", "", String(i + 1)));
      col.onclick = () => { F.score = F.score === i + 1 ? 0 : i + 1; loadFeedbackPane(); };
      bars.append(col);
    });
    top.append(avg, bars); stats.append(top);
    // проекты: нажатие выбирает проект, и график, средняя и список считаются по нему
    if (st.by_project.length > 1 || F.project) {
      const pr = el("div", "fb-chips");
      const chip = (label, value, sub) => {
        const b = el("button", "fb-chip" + ((F.project || "") === value ? " on" : ""), label); b.type = "button";
        b.append(el("span", "", sub)); b.onclick = () => { F.project = value; F.score = 0; loadFeedbackPane(); };
        return b;
      };
      pr.append(chip("Все проекты", "", avgOf(all) + " · " + all.length));
      for (const p of st.by_project) pr.append(chip(p.project, p.project, p.avg + " · " + p.count));
      stats.append(pr);
    }
    // быстрый выбор: все, низкие, высокие
    const seg = el("div", "fb-seg");
    for (const [k, label] of [["all", "Все"], ["low", "Низкие (до 5)"], ["high", "Высокие (" + st.good_score + "+)"]]) {
      const b = el("button", (!F.score && F.range === k) ? "on" : "", label); b.type = "button";
      b.onclick = () => { F.range = k; F.score = 0; loadFeedbackPane(); }; seg.append(b);
    }
    stats.append(seg);
    stats.append(el("div", "psec-hint", "Оценки " + st.good_score + " и выше (сейчас " + st.examples + " шт.) подмешиваются модели как образцы хорошего ответа, замечание для этого не нужно. Ненужный образец можно исключить кнопкой в строке."));

    const rowsNow = scoped.filter(inRange);
    const ratingRow = (it) => {
      const row = el("div", "prow"), main = el("div", "prow-main");
      const chip = el("span", "score-chip", "★ " + it.score); chip.style.setProperty("--c", scoreColor(it.score));
      const sub = (it.topic ? topicTitle(it.topic) + " · " : "") + (it.project || "—") + " · " + fmtWhen(it.t) + (it.status === "rule_added" ? " · стало правилом" : "");
      main.append(el("div", "prow-title" + (it.comment ? "" : " muted"), it.comment || "(без замечания)"), el("div", "prow-sub", sub));
      row.append(chip, main);
      if (it.score >= st.good_score) {
        const b = pbtn(it.example ? "Образец стиля ✓" : "Не образец", "", async () => {
          try { const r = await api("POST", "/api/feedback/" + it.id + "/example", { on: !it.example }); it.example = r.example; b.textContent = it.example ? "Образец стиля ✓" : "Не образец"; b.classList.toggle("off", !it.example); }
          catch (e) { toast(e.message, { kind: "warn" }); }
        }, "ex-btn" + (it.example ? "" : " off"));
        b.title = it.example ? "Этот ответ показывается модели как образец. Нажмите, чтобы исключить" : "Ответ исключён из образцов. Нажмите, чтобы вернуть";
        row.append(b);
      }
      return row;
    };
    if (!rowsNow.length) stats.append(el("div", "pempty", "По выбранным условиям оценок нет."));
    for (const it of rowsNow.slice(0, FB_LIMIT)) stats.append(ratingRow(it));
    if (rowsNow.length > FB_LIMIT) stats.append(pbtn("Смотреть ещё (" + (rowsNow.length - FB_LIMIT) + ")", "list", () => {
      openListModal("Оценки", rowsNow.length + " шт. по выбранным условиям", (tools, list) => {
        const r = { range: "all" };
        const seg2 = el("div", "fb-seg");
        const draw = () => {
          seg2.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.k === r.range));
          list.replaceChildren(...rowsNow.filter((x) => r.range === "low" ? x.score <= 5 : r.range === "high" ? x.score >= st.good_score : true).map(ratingRow));
        };
        for (const [k, label] of [["all", "Все"], ["low", "Низкие"], ["high", "Высокие"]]) { const b = el("button", "", label); b.type = "button"; b.dataset.k = k; b.onclick = () => { r.range = k; draw(); }; seg2.append(b); }
        tools.append(seg2); draw();
      });
    }, "more-btn"));
  }
  body.append(stats);
  host.replaceChildren(...body.childNodes);
  scroller.scrollTop = keep;
}


// ---------- Обновление программы из архива ----------
// Выбираете zip с обновлением: сайт показывает, что изменится, и только по кнопке ставит. Папки data/, rules/, kb/ обновление не трогает.
let upPending = null;
async function upCall(path, body, file) {
  const opt = { method: "POST" };
  if (file) { const f = new FormData(); f.append("file", file); opt.body = f; }
  else { opt.headers = { "Content-Type": "application/json" }; opt.body = JSON.stringify(body || {}); }
  const r = await fetch(path, opt);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || "Ошибка " + r.status);
  return d;
}
function upWaitRestart(text) {
  const box = el("div", "up-wait"); box.append(el("div", "spinner"), el("b", "", text), el("span", "muted", "Страница обновится сама, когда сайт вернётся."));
  document.body.append(box);
  const t0 = Date.now();
  const poll = async () => {
    try { const r = await fetch("/api/status", { cache: "no-store" }); if (r.ok && Date.now() - t0 > 2500) { location.reload(); return; } } catch (e) { /* сайт ещё перезапускается */ }
    if (Date.now() - t0 > 60000) { box.replaceChildren(el("b", "", "Сайт не вернулся за минуту."), el("span", "muted", "Запустите его вручную (python app.py): обновление уже установлено.")); return; }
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

  // 1. версия
  const ver = card("layers", "Установленная версия", st.version + (st.applied ? " · установлено " + fmtWhen(st.applied) : "") + (st.commit ? " · коммит " + st.commit : ""));
  if (st.notes) ver.querySelector(".sc-body").append(el("div", "up-notes", st.notes));

  // 2. что доступно сейчас (заполняется автоматически при открытии)
  const result = el("div", "up-result");
  const avail = card("download", "Доступное обновление", configured ? "Сайт сам смотрит в репозиторий. Когда есть новая версия, здесь будет список файлов, которые изменятся." : "Укажите репозиторий и ключ ниже, и сайт будет находить обновления сам.", result);
  const checkBtn = pbtn("Проверить обновление", "refresh", () => runCheck(), "up-btn");
  if (configured) avail.querySelector(".sc-ctl").prepend(checkBtn);
  else avail.querySelector(".sc-ctl").classList.add("hidden");

  async function runCheck() {
    if (!configured) return;
    checkBtn.disabled = true; checkBtn.textContent = "Проверяю…";
    result.replaceChildren(el("div", "muted", "Смотрю, что лежит в репозитории…"));
    try {
      const c = await upCall("/api/update/check", {});
      if (!c.available) result.replaceChildren(el("div", "up-sum ok", "✓ У вас последняя версия"), el("div", "muted", "Последнее изменение в репозитории: «" + c.message + "» (коммит " + c.sha + ")."));
      else { result.replaceChildren(el("div", "muted", "Найдена новая версия «" + c.message + "». Сравниваю с вашими файлами…")); showPlan(await upCall("/api/update/inspect", { remote: true })); }
    } catch (x) { result.replaceChildren(el("div", "fb-res warn", x.message)); }
    checkBtn.disabled = false; checkBtn.textContent = "Проверить обновление";
  }
  function showPlan(plan) {
    const n = plan.files.length;
    const out = [el("div", "up-sum", n ? "Будет обновлено файлов: " + n + (plan.same ? " (ещё " + plan.same + " без изменений)" : "") : "✓ Все файлы уже актуальны")];
    if (plan.version) out.push(el("div", "muted", "Версия " + plan.version + (plan.remote ? " · коммит " + plan.remote.sha : "")));
    if (plan.notes) out.push(el("div", "up-notes", plan.notes));
    if (n) {
      const list = el("div", "up-files");
      for (const f of plan.files) { const r = el("div", "up-file"); r.append(el("span", "pm-badge " + (f.status === "new" ? "ok" : ""), f.status === "new" ? "новый" : "изменён"), el("code", "", f.path), f.note ? el("span", "muted", f.note) : document.createTextNode("")); list.append(r); }
      out.push(list);
      const go = pbtn("Установить и перезапустить сайт", "download", async () => {
        if (!confirm("Установить обновление? Старые файлы сохранятся в папку backups, а сайт перезапустится на несколько секунд.")) return;
        go.disabled = true; go.textContent = "Устанавливаю…";
        try { const r = await upCall("/api/update/apply", { token: plan.token }); upWaitRestart("Обновление установлено (файлов: " + r.applied + "). Сайт перезапускается…"); }
        catch (e) { result.append(el("div", "fb-res warn", e.message)); go.disabled = false; go.textContent = "Установить и перезапустить сайт"; }
      }, "primary up-btn");
      out.push(go);
    }
    result.replaceChildren(...out);
  }

  // 3. настройка GitHub
  const form = el("div", "up-form");
  const field = (label, input) => { const w = el("label", "up-field"); w.append(el("span", "up-label", label), input); return w; };
  const mk = (type, value, ph) => { const i = el("input", "up-input"); i.type = type; i.value = value || ""; i.placeholder = ph || ""; i.autocomplete = "off"; i.spellcheck = false; return i; };
  const repoIn = mk("text", st.repo, "ИМЯ/РЕПО, например 1kdev/AI-Support"), branchIn = mk("text", st.branch || "main", "main");
  const tokIn = mk("password", "", st.token_set ? "Ключ сохранён. Чтобы заменить, вставьте новый" : "github_pat_…");
  const saveBtn = pbtn("Сохранить", "check", async () => {
    saveBtn.disabled = true;
    try { await upCall("/api/update/config", { repo: repoIn.value.trim(), branch: branchIn.value.trim(), token: tokIn.value }); toast("Настройки обновлений сохранены", { kind: "ok" }); loadUpdatePane(); }
    catch (e) { toast(e.message, { kind: "warn" }); saveBtn.disabled = false; }
  }, "primary up-btn");
  const actions = el("div", "up-actions"); actions.append(saveBtn);
  form.append(field("Репозиторий", repoIn), field("Ветка", branchIn), field("Ключ доступа GitHub", tokIn), actions);
  const gh = card("key", "Источник обновлений: GitHub", "Приватный репозиторий, откуда берутся обновления. Ключ нужен только для чтения: он хранится в файле .env на этом компьютере и никуда не отправляется.", form);

  // 4. автоматическая установка
  const autoLab = el("label", "switch"), autoIn = el("input"); autoIn.type = "checkbox"; autoIn.checked = !!st.auto;
  autoIn.onchange = async () => { try { await upCall("/api/update/config", { repo: repoIn.value.trim(), branch: branchIn.value.trim(), auto: autoIn.checked }); toast(autoIn.checked ? "Новые версии будут ставиться сами" : "Автоустановка выключена", { kind: "ok" }); } catch (e) { autoIn.checked = !autoIn.checked; toast(e.message, { kind: "warn" }); } };
  autoLab.append(autoIn, el("span", "switch-knob"));
  const auto = card("refresh", "Ставить обновления автоматически", "Когда в репозитории появляется новая версия, сайт сам скачает и установит её и перезапустится (на 2-3 секунды). Выключено: вы получаете уведомление и ставите кнопкой.", autoLab, true);

  // 5. из файла
  const drop = el("label", "up-drop"), inp = el("input"); inp.type = "file"; inp.accept = ".zip,application/zip"; inp.hidden = true;
  drop.append(el("b", "", "Выбрать файл обновления (.zip)"), el("span", "muted", "или перетащите его сюда"), inp);
  const run = async (file) => {
    if (!file) return;
    result.replaceChildren(el("div", "muted", "Проверяю " + file.name + "…"));
    avail.scrollIntoView({ block: "nearest" });
    try { showPlan(await upCall("/api/update/inspect", null, file)); } catch (e) { result.replaceChildren(el("div", "fb-res warn", e.message)); }
  };
  inp.onchange = () => run(inp.files[0]);
  for (const ev of ["dragenter", "dragover"]) drop.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.add("over"); });
  for (const ev of ["dragleave", "drop"]) drop.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.remove("over"); });
  drop.addEventListener("drop", (e) => run(e.dataTransfer.files[0]));
  const file = card("upload", "Установить из файла", "Если обновление пришло архивом (zip), перетащите его сюда. Сначала сайт покажет, что изменится, и ничего не поставит без вашего подтверждения.", drop);

  // 6. откат
  const back = card("undo", "Откат", st.backups.length ? "Перед каждым обновлением старые файлы сохраняются. Если что-то пошло не так, верните прошлую версию." : "Копий пока нет: они появятся после первого обновления.");
  if (st.backups.length) {
    const rb = pbtn("Откатить к версии от " + fmtWhen(st.backups[0].t), "undo", async () => {
      if (!confirm("Вернуть файлы программы к состоянию до последнего обновления? Сайт перезапустится.")) return;
      try { const r = await upCall("/api/update/rollback", {}); upWaitRestart("Откат выполнен (файлов: " + r.restored + "). Сайт перезапускается…"); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "danger up-btn");
    const w = el("div", "sc-ctl"); w.append(rb); back.querySelector(".sc-body").append(w);
  }

  // 7. выгрузка правил и оценок на разбор
  const rvRes = el("div", "up-result");
  const rv = card("upload", "Отправить правила и оценки на разбор", "Одно нажатие: правила модели, ваши оценки и замечания, правки ответов и сохранённые ответы уходят в папку review/ репозитория. Почта, телефоны и номера в текстах скрываются. Для этого нужен ключ GitHub с правом записи.", rvRes);
  const rvSend = pbtn("Отправить на разбор", "upload", async () => {
    rvSend.disabled = true; rvRes.replaceChildren(el("div", "muted", "Отправляю…"));
    try { const r = await upCall("/api/review/upload", {}); rvRes.replaceChildren(el("div", "fb-res ok", "Отправлено: " + r.path + " (" + Math.round(r.size / 1024) + " КБ), коммит " + r.commit + ". Теперь напишите мне, что выгрузили.")); }
    catch (e) { rvRes.replaceChildren(el("div", "fb-res warn", e.message)); }
    rvSend.disabled = false;
  }, "up-btn");
  const rvSave = el("a", "btn-link", "Скачать файлом"); rvSave.href = "/api/review/download"; rvSave.setAttribute("download", "ai-support-review.json");
  const rvGet = pbtn("Применить оптимизированные правила", "check", async () => {
    if (!confirm("Заменить файлы правил на оптимизированные из репозитория? Старые сохранятся в папке backups/.")) return;
    rvGet.disabled = true; rvRes.replaceChildren(el("div", "muted", "Скачиваю правила…"));
    try { const r = await upCall("/api/review/apply", {}); rvRes.replaceChildren(el("div", "fb-res ok", "Применено: " + r.files.join(", ") + ". Старые файлы: backups/" + r.backup + ". Работает сразу, перезапуск не нужен.")); }
    catch (e) { rvRes.replaceChildren(el("div", "fb-res warn", e.message)); }
    rvGet.disabled = false;
  }, "up-btn");
  const rvCtl = rv.querySelector(".sc-ctl");
  if (rvCtl) { rvCtl.classList.add("rv-ctl"); rvCtl.prepend(rvSend, rvSave, rvGet); } else rv.querySelector(".sc-body").append(rvSend, rvSave, rvGet);

  body.append(ver, avail, gh, auto, rv, file, back);
  if (configured) runCheck();                 // при открытии раздела сразу проверяем: ничего нажимать не нужно
}

// ---------- Ваши правки ответов ----------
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
  const st = d.stats, sec = psec("Ваши правки ответов", st.sent
    ? "Отправлено ответов: " + st.sent + ", из них вы правили: " + st.edited + " (" + st.rate + "%). Черновик модели сравнивается с тем, что вы скопировали. Пока вы не нажмёте кнопку, токены не тратятся."
    : "Когда вы поправите ответ и скопируете его, здесь появится сравнение черновика с отправленным текстом, и из повторяющихся правок можно сделать правила.");
  if (st.new) {
    sec.append(pbtn("Найти правила в правках (" + st.new + ")", "sparkles", async (e) => {
      const b = e.currentTarget; b.disabled = true; b.textContent = "Разбираю…";
      try {
        const r = await api("POST", "/api/edits/analyze", {}); if (r.usage) renderUsage(r.usage);
        const added = (r.proposals || []).filter((p) => p.status === "rule_added").length, wait = (r.proposals || []).filter((p) => p.status === "pending").length;
        toast(!(r.proposals || []).length ? "Повторяющихся привычек не нашлось" : (added ? "Новых правил: " + added : "") + (added && wait ? ", " : "") + (wait ? "ждут решения: " + wait : ""), { kind: "ok", target: { settings: "feedback" } });
        loadFeedbackPane();
      } catch (x) { toast(x.message, { kind: "warn" }); b.disabled = false; b.textContent = "Найти правила в правках (" + st.new + ")"; }
    }, "primary"));
  }
  const items = d.items.slice(0, 30), rest = el("div", "ed-rest hidden");
  items.forEach((it, i) => {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-sub", (it.topic ? topicTitle(it.topic) + " · " : "") + it.project + " · " + fmtWhen(it.t) + " · совпало " + it.ratio + "%" + (it.status === "used" ? " · разобрано" : "")), wordDiff(it.original, it.final));
    row.append(main); row.style.alignItems = "flex-start"; (i ? rest : sec).append(row);
  });
  if (items.length > 1) {
    const more = "Показать остальные (" + (items.length - 1) + ")";
    const tg = pbtn(more, "chevron-down", () => {
      const open = rest.classList.toggle("hidden") === false;
      tg.textContent = open ? "Свернуть" : more; tg.dataset.ic = open ? "chevron-up" : "chevron-down";
    }, "ed-more");
    sec.append(rest, tg);
  }
  body.append(sec);
}

// ---------- Устаревшие ответы ----------
async function loadStalePane() {
  const body = $("st-body");
  let d;
  try { d = await api("GET", "/api/stale"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const sec = psec("Устаревшие ответы в кэше", "Когда вы меняете базу знаний или шаблоны, сайт сам находит сохранённые ответы, близкие по смыслу к изменённым статьям. Проверка использует готовые векторы и модель не вызывает. Глубокая проверка по кнопке стоит доли цента.");
  const bar = el("div", "stale-bar");
  bar.append(el("span", "prow-sub", d.scanned ? "Последняя проверка: " + fmtWhen(d.scanned) : "Проверка ещё не запускалась."));
  bar.append(pbtn("Проверить сейчас", "refresh", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { const r = await api("POST", "/api/stale/scan", {}); toast(r.baseline ? "Запомнила текущую базу знаний, дальше буду сравнивать с ней" : r.changed ? "Изменённых статей: " + r.changed + ", отмечено ответов: " + r.flagged : "Изменений в базе знаний нет", { kind: "ok", target: { settings: "stale" } }); }
    catch (x) { toast(x.message, { kind: "warn" }); }
    loadStalePane();
  }, "primary"));
  sec.append(bar);
  if (!d.flags.length) sec.append(el("div", "pempty", "Отмеченных ответов нет."));
  for (const f of d.flags) {
    const row = el("div", "prow"), main = el("div", "prow-main"), res = el("div", "prow-sub");
    main.append(el("div", "prow-title", f.question), el("div", "prow-sub", f.answer.slice(0, 300) + (f.answer.length > 300 ? "…" : "")),
                el("div", "prow-sub", "Связано со статьями: " + f.related.map((r) => r.title + " (" + r.score + "%)").join("; ")), res);
    const show = (c) => { res.textContent = c ? (c.verdict === "conflict" ? "Противоречит: " : c.verdict === "unsure" ? "Не уверена: " : "Всё в порядке. ") + (c.reason || "") : ""; };
    show(f.check);
    const act = el("div", "prow-tags");
    act.append(
      pbtn("Актуален", "check", async (ev) => {
        const b = ev.currentTarget; b.disabled = true;
        try {
          await api("POST", "/api/stale/" + f.id + "/dismiss", {});
          row.classList.add("st-gone"); setTimeout(loadStalePane, 220);
          toast("Ответ отмечен актуальным и убран из списка", { kind: "ok" });
        } catch (e) { b.disabled = false; toast("Не удалось отметить: " + e.message, { kind: "warn" }); }
      }),
      pbtn("Проверить глубже", "sparkles", async (e) => {
        const b = e.currentTarget; b.disabled = true; b.textContent = "Сравниваю…";
        try { const r = await api("POST", "/api/stale/" + f.id + "/check", {}); if (r.usage) renderUsage(r.usage); show(r); }
        catch (x) { toast(x.message, { kind: "warn" }); }
        b.disabled = false; b.textContent = "Проверить глубже";
      }),
      pbtn("Удалить из кэша", "trash", async () => { if (!confirm("Удалить сохранённый ответ из кэша?")) return; await api("DELETE", "/api/cache/" + f.entry_id); await api("POST", "/api/stale/" + f.id + "/dismiss", {}); loadStalePane(); }, "danger"));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; sec.append(row);
  }
  body.append(sec);
}

// ---------- Проверка качества: регрессия и сверка ----------
let qaTimer = 0;
async function loadQualityPane() {
  const body = $("qa-body");
  if (!body) return;
  let d;
  try { d = await api("GET", "/api/admin/quality"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  clearTimeout(qaTimer);
  if (d.running || d.reconciling) qaTimer = setTimeout(() => { if (isOpen() && curSection === "rules") loadQualityPane(); }, 4000);

  // регрессия
  const run = d.run || {};
  const reg = psec("Регрессия ответов", "Набор реальных вопросов с ожиданиями: что в ответе должно быть и чего быть не должно. Прогон идёт обычным путём ответа (без кэша и без записи в историю), потом модель-судья сверяет. Запускайте после правки правил или базы знаний. Один прогон около $0.03-0.06 и 1-2 минуты.");
  const bar = el("div", "stale-bar");
  bar.append(el("span", "prow-sub", d.running ? (d.progress || "Идёт прогон…") : run.t ? "Последний прогон " + fmtWhen(run.t) + ": прошло " + run.passed + " из " + run.total + " · $" + (run.cost || 0).toFixed(3) + " · " + run.seconds + " с" : "Прогонов ещё не было."));
  const go = pbtn(d.running ? "Идёт прогон…" : "Прогнать тесты", "refresh", async (e) => {
    e.currentTarget.disabled = true;
    try { await api("POST", "/api/admin/quality/run", {}); toast("Прогон запущен, результат придёт уведомлением", { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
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
    main.append(el("div", "prow-sub", "Должно быть: " + (c.expect.join("; ") || "—")));
    if (c.forbid.length) main.append(el("div", "prow-sub", "Не должно быть: " + c.forbid.join("; ")));
    if (c.image) main.append(el("div", "prow-sub", "Со скриншотом"));
    if (r && !r.ok) {
      if (r.missing.length) main.append(el("div", "prow-sub qa-bad", "Не хватает: " + r.missing.join("; ")));
      if (r.violated.length) main.append(el("div", "prow-sub qa-bad", "Нарушено: " + r.violated.join("; ")));
      if (r.note) main.append(el("div", "prow-sub", r.note));
    }
    if (r && r.answer) {
      const det = el("details", "qa-ans"); det.append(el("summary", "", "Ответ модели"), el("div", "qa-ans-text", r.answer)); main.append(det);
    }
    const act = el("div", "prow-tags");
    act.append(pbtn("Удалить кейс", "trash", async () => { if (!confirm("Удалить этот тестовый кейс?")) return; await api("DELETE", "/api/admin/quality/cases/" + c.id); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; reg.append(row);
  }
  // добавить кейс
  const form = el("div", "qa-form");
  const proj = el("select"); for (const o of $("project").options) proj.add(new Option(o.value, o.value));
  const q = el("textarea"); q.rows = 3; q.placeholder = "Вопрос клиента (можно с пометкой //…)";
  const ex = el("textarea"); ex.rows = 3; ex.placeholder = "Что должно быть в ответе: каждая мысль с новой строки";
  const fb = el("textarea"); fb.rows = 2; fb.placeholder = "Чего быть не должно: каждая мысль с новой строки";
  form.append(el("div", "psec-hint", "Новый кейс"), proj, q, ex, fb, pbtn("Добавить кейс", "plus", async () => {
    try {
      await api("POST", "/api/admin/quality/cases", { project: proj.value, question: q.value, expect: ex.value.split("\n"), forbid: fb.value.split("\n") });
      toast("Кейс добавлен", { kind: "ok" }); loadQualityPane();
    } catch (x) { toast(x.message, { kind: "warn" }); }
  }));
  reg.append(form);
  body.append(reg);

  // сверка
  const rec = d.reconcile || {};
  const sv = psec("Сверка с FACT-правилами", "FACT-правила считаются верными. Модель ищет сохранённые ответы и фразы в базе знаний, которые им противоречат, и предлагает точную замену. Сама ничего не меняет: исправление по кнопке, перед ним копия файла. Около $0.02-0.05.");
  const bar2 = el("div", "stale-bar");
  bar2.append(el("span", "prow-sub", d.reconciling ? (d.progress || "Идёт сверка…") : rec.t ? "Последняя сверка " + fmtWhen(rec.t) + (rec.cost != null ? " · $" + rec.cost.toFixed(3) : "") + (rec.error ? " · ошибка: " + rec.error : "") : "Сверка ещё не запускалась."));
  const go2 = pbtn(d.reconciling ? "Идёт сверка…" : "Сверить сейчас", "sparkles", async (e) => {
    e.currentTarget.disabled = true;
    try { await api("POST", "/api/admin/quality/reconcile", {}); toast("Сверка запущена, результат придёт уведомлением", { kind: "ok" }); } catch (x) { toast(x.message, { kind: "warn" }); }
    loadQualityPane();
  }, "primary");
  go2.disabled = !!d.reconciling;
  bar2.append(go2);
  sv.append(bar2);
  if (rec.t && !d.reconciling && !(rec.kb || []).length && !(rec.answers || []).length) sv.append(el("div", "pempty", "Расхождений не найдено."));
  for (const k of rec.kb || []) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", "База знаний (" + k.file + "): " + k.problem),
      el("div", "prow-sub qa-bad", "Сейчас: " + k.quote), el("div", "prow-sub qa-ok", "Предлагаю: " + k.fix), el("div", "prow-sub", "Правило " + k.fact));
    const act = el("div", "prow-tags");
    act.append(
      pbtn("Исправить в базе", "check", async (e) => {
        e.currentTarget.disabled = true;
        try { await api("POST", "/api/admin/quality/kb/" + k.id + "/apply", {}); toast("База знаний исправлена, копия прежней версии сохранена", { kind: "ok", target: { settings: "texts", file: k.file } }); }
        catch (x) { toast(x.message, { kind: "warn" }); }
        loadQualityPane();
      }, "primary"),
      pbtn("Не ошибка", "x", async () => { await api("POST", "/api/admin/quality/dismiss", { kind: "kb", id: k.id }); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; sv.append(row);
  }
  for (const a of rec.answers || []) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", "Сохранённый ответ: " + a.problem), el("div", "prow-sub", "Вопрос: " + a.question),
      el("div", "prow-sub qa-bad", "Ответ: " + a.answer.slice(0, 400) + (a.answer.length > 400 ? "…" : "")), el("div", "prow-sub", "Правило " + a.fact + ": " + a.fact_text));
    const act = el("div", "prow-tags");
    act.append(
      pbtn("Удалить из кэша", "trash", async () => { if (!confirm("Удалить сохранённый ответ из кэша?")) return; await api("DELETE", "/api/cache/" + a.entry_id); await api("POST", "/api/admin/quality/dismiss", { kind: "answer", id: a.entry_id }); loadQualityPane(); }, "danger"),
      pbtn("Не ошибка", "x", async () => { await api("POST", "/api/admin/quality/dismiss", { kind: "answer", id: a.entry_id }); loadQualityPane(); }));
    main.append(act); row.append(main); row.style.alignItems = "flex-start"; sv.append(row);
  }
  body.append(sv);
}

// ---------- Отчёт ----------
let rpDays = 30;
async function loadReportPane() {
  const body = $("rp-body");
  let d;
  try { d = await api("GET", "/api/report?days=" + rpDays); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const bar = el("div", "rp-bar"), sel = el("select");
  for (const [v, t] of [[7, "7 дней"], [30, "30 дней"], [90, "90 дней"], [0, "Всё время"]]) sel.add(new Option(t, v));
  sel.value = rpDays; sel.onchange = () => { rpDays = Number(sel.value); loadReportPane(); };
  bar.append(el("span", "muted", "Период"), sel);
  body.append(bar);

  const t = d.topics, topics = psec("Темы обращений", t.total ? t.total + " обращений" + (t.untagged ? ", без темы: " + t.untagged : "") : "Обращений за период нет.");
  const max = Math.max(...t.rows.map((r) => r.count), 1);
  for (const r of t.rows) {
    const row = el("div", "rp-row"), label = el("div", "rp-label", r.title), cnt = el("div", "rp-count");
    cnt.append(el("b", "", String(r.count)), el("span", "muted", r.share + "%"));
    if (t.days && r.prev !== r.count) { const dlt = r.count - r.prev; cnt.append(el("span", "rp-trend " + (dlt > 0 ? "up" : "down"), (dlt > 0 ? "▲ +" : "▼ ") + dlt)); }
    const track = el("div", "rp-track"), fill = el("i"); fill.style.width = Math.round((r.count / max) * 100) + "%"; track.append(fill);
    row.append(label, track, cnt); topics.append(row);
  }
  if (t.untagged) {
    const btn = pbtn("Разметить старые обращения (" + t.untagged + ")", "tag", async () => {
      btn.disabled = true; btn.textContent = "Размечаю…";
      try { const r = await api("POST", "/api/report/backfill", {}); if (r.usage) renderUsage(r.usage); toast("Проставлено тем: " + r.done + (r.remaining ? ", осталось " + r.remaining : ""), { kind: "ok" }); loadReportPane(); }
      catch (e) { toast(e.message, { kind: "warn" }); btn.disabled = false; }
    });
    topics.append(el("div", "psec-hint", "Служебная модель коротко определит тему у старых записей (по 60 за раз, это копейки)."), btn);
  }
  body.append(topics);

  const src = t.sources, meta = psec("Откуда ответы");
  const chips = el("div", "prow-tags");
  chips.append(el("span", "pm-badge ok", "модель: " + (src.model || 0)), el("span", "pm-badge", "из кэша: " + (src.cache || 0)), el("span", "pm-badge gold", "не знала: " + (src.unknown || 0)));
  meta.append(chips);
  if (t.projects.length) { const pr = el("div", "prow-tags"); for (const p of t.projects) pr.append(el("span", "pm-badge", p.project + " · " + p.count)); meta.append(pr); }
  body.append(meta);

  const g = d.gaps, gaps = psec("Вопросы без ответа (модель написала «НЕ_ЗНАЮ»)", g.items.length ? "Добавьте ответ: он сохранится в кэш, и в следующий раз модель его учтёт." : "Таких вопросов за период нет.");
  if (g.groups.length > 1) { const gr = el("div", "prow-tags"); for (const x of g.groups) gr.append(el("span", "pm-badge", x.title + " · " + x.count)); gaps.append(gr); }
  for (const it of g.items.slice(0, 40)) {
    const row = el("div", "prow vertical"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", it.question), el("div", "prow-sub", (it.topic ? topicTitle(it.topic) + " · " : "") + it.project + " · " + it.time));
    const acts = el("div", "prow-acts");
    const form = el("div", "gap-form hidden"), ta = el("textarea"); ta.rows = 4; ta.placeholder = "Ответ клиенту: так, как вы ответили бы сами";
    form.append(ta, pbtn("Сохранить в кэш", "bookmark", async () => {
      if (!ta.value.trim()) return;
      try {
        await api("POST", "/api/cache", { mode: it.mode, project: it.project, question: it.question, answer: ta.value.trim() });
        await api("POST", "/api/report/resolve", { ids: [it.id] });
        toast("Ответ сохранён в кэш", { kind: "ok", target: { view: "cache" } }); loadReportPane();
      } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "primary"));
    acts.append(pbtn("Ответить", "pencil", () => { form.classList.toggle("hidden"); ta.focus(); }),
                pbtn("Закрыть без ответа", "check", async () => { await api("POST", "/api/report/resolve", { ids: [it.id] }); loadReportPane(); }));
    row.append(main, acts, form); gaps.append(row);
  }
  body.append(gaps);
}

// ---------- Резервные копии ----------
async function loadBackupPane() {
  const body = $("bk-body");
  let d;
  try { d = await api("GET", "/api/backups"); } catch (e) { body.replaceChildren(el("div", "notice err", e.message)); return; }
  body.replaceChildren();
  const make = psec("Копии", "В копию попадают данные (кэш ответов, история окон, настройки) и ваши тексты: rules, kb, examples, scripts. Ключи из .env не копируются никогда. Лежат копии в папке backups рядом с проектом.");
  make.append(pbtn("Создать копию сейчас", "archive", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { const r = await api("POST", "/api/backups", {}); toast("Копия создана: " + r.backup.files + " файлов, " + kb(r.backup.size), { kind: "ok", target: { settings: "backup" } }); loadBackupPane(); }
    catch (x) { toast(x.message, { kind: "warn" }); b.disabled = false; }
  }, "primary"));
  if (!d.backups.length) make.append(el("div", "pempty", "Копий пока нет."));
  for (const b of d.backups) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", fmtWhen(b.t)), el("div", "prow-sub", b.name + " · " + kb(b.size) + (b.kind === "auto" ? " · автоматическая" : b.kind === "restore" ? " · перед восстановлением" : "")));
    const dl = el("a", "btn-link", "Скачать"); dl.href = "/api/backups/" + encodeURIComponent(b.name) + "/download"; dl.dataset.ic = "download";
    row.append(main, dl,
      pbtn("Восстановить", "refresh", async () => {
        if (!confirm("Восстановить данные и тексты из этой копии? Сначала будет сделана копия текущего состояния. Файлы с такими же именами заменятся.")) return;
        try { const r = await api("POST", "/api/backups/" + encodeURIComponent(b.name) + "/restore", {}); toast("Восстановлено файлов: " + r.restored + ". Страница перезагрузится.", { kind: "ok" }); setTimeout(() => location.reload(), 1800); }
        catch (x) { toast(x.message, { kind: "warn" }); }
      }),
      pbtn("Удалить", "trash", async () => { if (!confirm("Удалить копию?")) return; await api("DELETE", "/api/backups/" + encodeURIComponent(b.name)); loadBackupPane(); }, "danger"));
    make.append(row);
  }
  body.append(make);

  const cache = psec("Кэш ответов", "Ваши подтверждённые ответы: можно выгрузить файлом и загрузить на другом компьютере. При загрузке одинаковые вопросы не дублируются.");
  const exp = el("a", "btn-link", "Выгрузить кэш"); exp.href = "/api/cache/export"; exp.dataset.ic = "download";
  const file = el("input"); file.type = "file"; file.accept = ".json,application/json"; file.hidden = true;
  const imp = pbtn("Загрузить из файла", "upload", () => file.click());
  file.onchange = async () => {
    const f = file.files[0]; if (!f) return;
    try { const r = await api("POST", "/api/cache/import", { text: await f.text() }); toast("Загружено ответов: " + r.added + ", пропущено (уже есть): " + r.skipped, { kind: "ok", target: { view: "cache" } }); }
    catch (e) { toast(e.message, { kind: "warn" }); }
    file.value = "";
  };
  const row = el("div", "prow-tags"); row.append(exp, imp, file); cache.append(row);
  body.append(cache);
}

// ===================== уведомления в углу =====================
// toast(текст, {kind: ok|warn|info, target, go}): небольшое окошко в правом нижнем углу. Если задан target,
// по нажатию открывается нужная страница: {settings: "texts", file: "rules/learned.md"}, {view: "cache"}, {view: "tutor", pane: "quiz"}.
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
// Всплывающие уведомления: не больше трёх, каждое живёт 3 секунды. Срок считается по часам, а не только таймером:
// в неактивной вкладке браузер притормаживает таймеры, поэтому при возврате на вкладку просроченные убираются сразу.
const TOAST_TTL = 3000, TOAST_MAX = 3;
function toastClose(t, instant) {
  if (!t.isConnected || t.classList.contains("out")) return;
  if (instant || document.hidden) { t.remove(); toastLayout(); return; }
  t.style.height = t.offsetHeight + "px";
  void t.offsetHeight;                                  // зафиксировать высоту, чтобы карточка плавно схлопнулась
  t.classList.add("out"); t._outAt = Date.now();
  setTimeout(() => { t.remove(); toastLayout(); }, 220);
}
function toastSweep() {
  const now = Date.now();
  document.querySelectorAll("#toasts .toast").forEach((t) => {
    if (t.classList.contains("out")) { if (now - t._outAt > 400) { t.remove(); toastLayout(); } return; }
    if (!t._hover && t._until <= now) toastClose(t, now - t._until > 600);   // давно просрочено (вкладка была неактивна): убрать сразу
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
  if (opts.target) body.append(el("div", "toast-go", opts.go || "Нажмите, чтобы открыть"));
  const x = el("button", "toast-x", "×"); x.type = "button"; x.setAttribute("aria-label", "Закрыть");
  t.append(ico, body, x);
  t._until = Date.now() + (opts.ttl || TOAST_TTL);
  t.onmouseenter = () => { t._hover = true; };
  t.onmouseleave = () => { t._hover = false; t._until = Math.max(t._until, Date.now() + 1500); };
  x.onclick = (e) => { e.stopPropagation(); toastClose(t); };
  t.onclick = () => { if (opts.target) goTo(opts.target); toastClose(t); };
  if (!opts.noLog) notifAdd(text, kind, opts.target, opts.icon);
  box.append(t);
  const live = [...box.querySelectorAll(".toast:not(.out)")], max = matchMedia("(max-width: 760px)").matches ? 1 : TOAST_MAX;   // на телефоне одно
  live.slice(0, Math.max(0, live.length - max)).forEach((o) => toastClose(o, max === 1));   // лишние (самые старые) уходят
  toastLayout();
}
// Стопка уведомлений растёт от кнопки «Уведомления»: самое новое стоит напротив кнопки, его «пипка» указывает на неё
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
// центр уведомлений выезжает у кнопки «Уведомления»: справа от неё (боковое меню) или под ней (меню сверху)
function notifAnchor() {
  const b = $("nav-notif"), r = b.getBoundingClientRect(), gap = 14, side = notifSide(r), node = $("notif-panel"), w = Math.min(400, window.innerWidth - 36);
  node.dataset.side = side;
  if (side === "right") {
    const top = Math.max(8, Math.min(r.top + r.height / 2 - 30, window.innerHeight - (node.offsetHeight || 0) - 8));   // кнопка внизу полосы: окно не уходит за нижний край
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
// центр уведомлений: все всплывавшие уведомления остаются здесь (последние 50, хранятся в браузере)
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
  if (!notifLog.length) { list.append(el("div", "notif-empty", "Пока уведомлений нет.")); return; }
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

// фоновые события сервера (резервная копия, проверка качества, баланс) приходят сюда
let lastEvent = 0, firstEvents = true;
try { lastEvent = Number(sessionStorage.getItem("lastEvent") || 0); firstEvents = !lastEvent; } catch (e) {}   // перезагрузка страницы не показывает те же уведомления снова
async function pollEvents() {
  try {
    const d = await api("GET", "/api/events?since=" + lastEvent);
    const now = Date.now() / 1000;
    for (const ev of d.events) {
      if (firstEvents && now - ev.t > 3600) continue;           // при открытии страницы старые события не показываем
      toast(ev.text, { kind: ev.kind, target: ev.target && Object.keys(ev.target).length ? ev.target : null });
    }
    lastEvent = d.last < lastEvent ? 0 : d.last;                // сервер перезапускали: нумерация началась заново
    firstEvents = false;
    try { sessionStorage.setItem("lastEvent", String(lastEvent)); } catch (e) {}
  } catch (e) { /* сервер недоступен: попробуем позже */ }
}
setInterval(pollEvents, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollEvents(); });

// ===================== предупреждение о балансе =====================
async function loadBalance(force) {
  try {
    const b = await api("GET", "/api/balance" + (force ? "?force=1" : ""));
    const note = $("balance-note");
    const line = $("u-balance");
    if (b.remaining != null) { line.textContent = "Остаток: $" + b.remaining.toFixed(2); line.classList.remove("hidden"); line.classList.toggle("low", b.low); }
    else line.classList.add("hidden");
    if (b.low) {
      const a = el("a", "", "Пополнить"); a.href = "https://openrouter.ai/settings/credits"; a.target = "_blank"; a.rel = "noopener";
      note.replaceChildren("Мало денег на OpenRouter: осталось $" + b.remaining.toFixed(2) + " (" + b.source + "). ", a);
      note.classList.remove("hidden");
    } else note.classList.add("hidden");
  } catch (e) { /* баланс не обязателен */ }
}

// ===================== тема обращения, проверка, правка и оценка ответа =====================
const topicTitle = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
let curLang = "", rwBefore = null, checkWarns = false, checkTimer = null;
function currentWin() { return wins[curKey()] || null; }

function renderCheck(r) {
  const box = $("check-box");
  box.replaceChildren();
  checkWarns = r.issues.some((i) => i.level === "warn");
  const chip = (level, text) => { const c = el("span", "chk " + level, text); c.dataset.ic = level === "ok" ? "check" : level === "warn" ? "alert" : "info"; return c; };
  if (!r.issues.length) box.append(chip("ok", "Проверка пройдена: разметки, лишних ссылок и обещаний нет"));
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
      if (rwBefore === null) rwBefore = text;                      // «Вернуть» возвращает к первому варианту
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

// ---- «Поправить»: поправка оператора, основная модель переписывает ответ ----
function fixOpen() {
  if (!state.last) return;
  $("fix-err").classList.add("hidden");
  $("fix-modal").classList.remove("hidden");
  setTimeout(() => $("fix-text").focus(), 50);
}
function fixClose() { $("fix-modal").classList.add("hidden"); }
async function fixRun() {
  const corr = $("fix-text").value.trim(), btn = $("fix-send"), err = $("fix-err");
  if (corr.length < 3) { err.textContent = "Напишите, что поправить."; err.classList.remove("hidden"); return; }
  const l = state.last || {}, before = currentAnswer();
  btn.disabled = true; btn.textContent = "Переписываю…"; err.classList.add("hidden");
  try {
    const r = await api("POST", "/api/answer/fix", { answer: before, correction: corr, mode: l.mode || state.mode, project: l.project || $("project").value,
                                                     question: l.cacheQuestion || l.question || "", language: l.language || "", rule: $("fix-rule").checked });
    if (r.usage) renderUsage(r.usage);
    if (rwBefore === null) rwBefore = before;                        // «Вернуть» возвращает к ответу до правок
    $("answer-edit").value = r.text; $("answer-view").textContent = r.text;
    $("unknown-note").classList.add("hidden");
    const w = currentWin(); if (w && w.r) { w.r.answer = r.text; w.r.unknown = false; }
    $("rw-undo").classList.remove("hidden"); $("translate-box").classList.add("hidden");
    lgSync(); runCheck(0);
    $("fix-text").value = ""; $("fix-rule").checked = false;
    fixClose();
    flash("Ответ переписан" + (r.rule ? ", правило добавлено" : r.rule_error ? ". Правило не добавлено: " + r.rule_error : ""));
  } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); }
  finally { btn.disabled = false; btn.textContent = "Переписать"; }
}
$("rw-fix").onclick = fixOpen;
$("fix-send").onclick = fixRun;
$("fix-close").onclick = fixClose; $("fix-cancel").onclick = fixClose;
$("fix-modal").addEventListener("mousedown", (e) => { if (e.target === $("fix-modal")) fixClose(); });
$("fix-text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); fixRun(); }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fixClose(); }
});

// ---- 👍/👎 под ответом, как в ChatGPT, Claude и Qwen ----
// Оценка сохраняется сразу по нажатию, повторное нажатие её снимает. 👍 делает ответ образцом для похожих вопросов.
// 👎 открывает «Что не так?» с причинами: плохой ответ и причины попадают в запрос модели при похожих вопросах,
// а ваша правка этого ответа (или 👍 на новый вариант) становится парой «плохо → хорошо».
const FB_REASONS = [["fact", "Неверный факт"], ["missed", "Не ответил на вопрос"], ["hedge", "Отговорка «не знаю»"], ["offtopic", "Лишнее не по теме"],
                    ["long", "Слишком длинно"], ["tone", "Не тот тон"], ["note", "Не по пометке"]];
const FB = { ctx: null, reasons: new Set(), done: null };
const isUp = (s) => (s || 0) >= 8, isDown = (s) => (s || 0) > 0 && s <= 3;
function thumbPaint(like, dis, score) {
  for (const [b, on] of [[like, isUp(score)], [dis, isDown(score)]]) {
    if (!b) continue;
    b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on);
  }
}
function legacyChip(chipEl, score) {                       // старые оценки 4-7 по 10-балльной шкале остаются видны звёздочкой
  const show = !!score && !isUp(score) && !isDown(score);
  chipEl.textContent = show ? "★ " + score : ""; chipEl.classList.toggle("hidden", !show);
  if (show) chipEl.style.setProperty("--c", scoreColor(score));
}
async function thumb(ctx, kind, like, dis, onScore) {
  const cur = ctx.score || 0, was = kind === "up" ? isUp(cur) : isDown(cur);
  const score = was ? 0 : (kind === "up" ? 10 : 1);
  thumbPaint(like, dis, score);                                     // сразу, без ожидания сервера
  try {
    const r = await api("POST", "/api/feedback", { mode: ctx.mode, project: ctx.project, question: ctx.question, answer: ctx.answer, score, comment: "",
                                                    entry: ctx.entry, chat: ctx.chat, topic: ctx.topic, model: ctx.model });
    if (r.usage) renderUsage(r.usage);
    ctx.score = score; if (onScore) onScore(score);
    if (score === 10) toast("Учтено: на похожие вопросы модель будет отвечать так же", { kind: "ok" });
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
  $("fb-sub").textContent = (ctx.topic ? "Тема: " + topicTitle(ctx.topic) + ". " : "") + "Выберите одну или несколько причин.";
  $("fb-comment").value = ""; $("fb-result").classList.add("hidden"); $("fb-result").replaceChildren();
  $("fb-send").classList.remove("hidden"); $("fb-send").textContent = "Отправить"; $("fb-cancel").textContent = "Пропустить";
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
  $("fb-send").disabled = true; $("fb-send").textContent = comment.length >= 8 ? "Анализирую…" : "Сохраняю…";
  try {
    const r = await api("POST", "/api/feedback", { mode: c.mode, project: c.project, question: c.question, answer: c.answer, score: 1, reasons, comment,
                                                    entry: c.entry, chat: c.chat, topic: c.topic, model: c.model });
    if (r.usage) renderUsage(r.usage);
    const it = r.item, res = $("fb-result");
    const say = {
      rule_added: ["ok", (it.rule.startsWith("FACT") ? "Добавлена поправка к фактам: «" + it.rule.replace(/^FACT:\s*/, "") + "». Она главнее базы знаний." : "Добавлено правило: «" + it.rule + "».")],
      duplicate: ["info", "Причины сохранены. " + (it.reason || "Такое правило уже есть.")],
      too_specific: ["info", "Причины сохранены: модель учтёт их в похожих вопросах. Отдельное правило не создано: " + (it.reason || "замечание слишком частное") + "."],
      pending: ["warn", "Предложено правило: «" + it.rule + "». Решите, добавлять ли его, в «Правила и оценки»."],
      error: ["warn", "Причины сохранены, но разобрать текст не получилось: " + (it.reason || "ошибка модели") + "."],
      saved: ["ok", "Спасибо. Модель учтёт это в похожих вопросах."],
    }[it.status] || ["ok", "Спасибо. Модель учтёт это в похожих вопросах."];
    res.replaceChildren(el("div", "fb-res " + say[0], say[1]));
    if (c.cached) res.append(el("div", "fb-res warn", "Этот ответ из кэша: пока запись не исправлена, такой вопрос будет получать тот же ответ. Поправьте текст и нажмите «В кэш» или удалите запись в разделе «Кэш»."));
    if (c.current) {                                       // как «Попробовать снова» в чатах ИИ: переписать сейчас с учётом причин
      const again = el("button", "", "Переписать с учётом"); again.type = "button"; again.dataset.ic = "sparkles";
      again.onclick = () => {
        fbClose(); fixOpen();
        $("fix-text").value = [...reasons.map((x) => (FB_REASONS.find((p) => p[0] === x) || ["", x])[1]), comment].filter(Boolean).join(". ");
      };
      res.append(again);
    }
    if (it.status === "rule_added" || it.status === "pending") {
      const go = el("button", "", "Посмотреть правила"); go.type = "button"; go.dataset.ic = "star";
      go.onclick = () => { fbClose(); openSettings("feedback"); };
      res.append(go);
    }
    res.classList.remove("hidden");
    $("fb-send").classList.add("hidden"); $("fb-cancel").textContent = "Готово";
    if (FB.done) FB.done(1);
    if (it.status === "rule_added") toast("Правило добавлено из вашего дизлайка", { kind: "ok", target: { settings: "feedback" } });
  } catch (e) {
    $("fb-result").replaceChildren(el("div", "fb-res warn", e.message)); $("fb-result").classList.remove("hidden");
    $("fb-send").disabled = false; $("fb-send").textContent = "Отправить";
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

// компьютер: слева узкая полоса значков разделов, рядом «Очередь диалогов» (окна чата) и расход.
// На телефоне (≤760px) всё возвращается на прежние места.
(function queueLayout() {
  const slot = $("q-slot"), foot = $("q-foot"), tabs = $("lg-chats"), usage = $("usage"), cnt = $("q-count");
  if (!slot || !tabs || !usage) return;
  const homeTabs = [tabs.parentNode, tabs.nextSibling], homeUsage = [usage.parentNode, usage.nextSibling];
  document.querySelectorAll("body > header nav button.tab").forEach((b) => {
    const t = (b.childNodes[0] && b.childNodes[0].textContent || "").trim();
    if (t && !b.title) b.title = t;
    if (t) b.setAttribute("aria-label", t);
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


// ===================== запуск =====================
loadBalance(); setInterval(loadBalance, 600000); pollEvents();

fitStick();
renderThemePicker();
renderLayoutOpts();
init();

// ---------- Аккаунт и доступ ----------
const AC_EVENTS = { account_delete: "удаление аккаунта", admin_delete: "удаление пользователя", passkey_add: "добавлен ключ входа", passkey_delete: "удалён ключ входа", passkey_login: "вход по ключу", unlock: "разблокировка", login: "вход", password_ok: "пароль верный", code: "код 2FA", logout: "выход", password_change: "смена пароля", username_change: "смена логина",
  backup_codes: "новые резервные коды", sessions_close: "закрытие сессий", "2fa_enabled": "2FA включена", invite_start: "приглашение", forbidden: "запрет доступа",
  admin_invite: "приглашение создано", admin_block: "блокировка", admin_unblock: "разблокировка", admin_reset: "ссылка сброса", admin_created_cli: "создан командой", admin_revoke_link: "ссылка отозвана",  };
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
const AC_REAUTH = [["current_password", "Текущий пароль", "password", "current-password"], ["code", "Код 2FA (или резервный код)", "text", "one-time-code"]];
function acCodes(list) {
  const box = el("div", "ac-codes"); box.append(el("div", "prow-sub", "Новые резервные коды. Сохраните их сейчас, больше они не покажутся:"), el("pre", "", list.join("\n")));
  return box;
}
let acFlash = "";
// журнал порциями: окно с прокруткой, следующие 25 записей подгружаются, когда долистали до конца
function acLazyLog(url, line) {
  const box = el("div", "ac-log ac-log-lazy"), end = el("div", "ac-log-end", "Загрузка…");
  box.append(end);
  let before = 0, busy = false, done = false;
  async function more() {
    if (busy || done) return; busy = true;
    try {
      const d = await api("GET", url + (before ? "?before=" + before : ""));
      for (const x of d.log) { end.before(el("div", "ac-logrow" + (x.ok ? "" : " bad"), line(x))); before = x.id; }
      done = !d.more;
      end.textContent = done ? (box.querySelector(".ac-logrow") ? "Это все записи" : "Записей нет") : "";
    } catch (e) { end.textContent = e.message; }
    busy = false;
    if (!done && box.scrollHeight <= box.clientHeight + 8) more();     // окно ещё не заполнено
  }
  box.addEventListener("scroll", () => { if (box.scrollTop + box.clientHeight > box.scrollHeight - 60) more(); }, { passive: true });
  more();
  return box;
}
// ключи доступа: вход по Face ID / Touch ID (ключ хранится в связке Apple, в Chrome или в телефоне)
function acPasskeys() {
  const sec = psec("Вход по Face ID / Touch ID", "Ключ доступа (passkey) хранится в связке iCloud, в Chrome или в Google и подтверждается лицом или отпечатком. "
    + "С ним вход без пароля и кода: на странице входа кнопка «Войти по Face ID / Touch ID». Добавьте ключ на каждом устройстве, где входите.");
  const list = el("div", "pk-list"), formHost = el("div");
  sec.append(list, formHost);
  const fmt = (t) => t ? new Date(t * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "short", year: "numeric" }) : "ещё не входили";
  function render(keys) {
    list.replaceChildren();
    if (!keys.length) list.append(el("div", "prow-sub", "Ключей пока нет: вход только по паролю и коду 2FA."));
    for (const k of keys) {
      const row = el("div", "pk-row"); row.dataset.ic = "key";
      const t = el("div", "pk-txt"); t.append(el("b", "", k.name), el("span", "", "добавлен " + fmt(k.created) + " · вход: " + fmt(k.last_used)));
      const del = el("button", "pk-del", ""); del.type = "button"; del.dataset.ic = "trash"; del.setAttribute("aria-label", "Удалить ключ"); del.title = "Удалить ключ";
      del.onclick = async () => {
        if (!confirm("Удалить ключ «" + k.name + "»? Входить с этого устройства по Face ID / Touch ID будет нельзя, пока не добавите ключ заново.")) return;
        try { render((await api("POST", "/api/account/passkeys/" + k.id + "/delete", {})).passkeys); toast("Ключ удалён", { kind: "ok" }); } catch (e) { toast(e.message, { kind: "err" }); }
      };
      row.append(t, del); list.append(row);
    }
  }
  if (!(window.Passkey && window.Passkey.supported)) {
    formHost.append(el("div", "prow-sub", "Этот браузер не умеет ключи доступа. Добавьте ключ в Safari или Chrome на телефоне или компьютере."));
  } else {
    formHost.append(acForm([["code", "Код 2FA (подтвердить, что это вы)", "text", "one-time-code"]], "Добавить ключ на этом устройстве", async (v) => {
      const b = await api("POST", "/api/account/passkeys/begin", { code: v.code });
      const credential = await window.Passkey.create(b.options);
      render((await api("POST", "/api/account/passkeys/finish", { ticket: b.ticket, credential })).passkeys);
      toast("Ключ добавлен: теперь можно входить по Face ID / Touch ID", { kind: "ok" });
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
  const me = psec("Вы вошли как " + d.username, (d.role === "admin" ? "Администратор. " : "Пользователь. ") + "Осталось резервных кодов: " + d.backup_left + ". Логин, пароль и коды меняются только после ввода текущего пароля и кода 2FA.");
  const out = pbtn("Выйти", "x", async () => { await api("POST", "/auth/logout", {}); location.href = "/login"; });
  me.append(out); host.append(me);
  host.append(acPasskeys());
  const grid = el("div", "ac-grid");
  const s1 = psec("Сменить логин", "3–32 символа: латиница, цифры, точка, дефис, подчёркивание.");
  s1.append(acForm([["new_username", "Новый логин", "text", "username"], ...AC_REAUTH], "Сменить логин", async (v) => {
    const r = await api("POST", "/api/account/username", v);
    acFlash = "Логин изменён. Новый логин: " + r.username + ". Входите с ним в следующий раз.";
    toast("Логин изменён: " + r.username, { kind: "ok" }); loadAccountPane();
  }));
  const s2 = psec("Сменить пароль", "От 12 до 128 символов, удобно фразой. После смены все другие сессии завершатся.");
  s2.append(acForm([["new_password", "Новый пароль", "password", "new-password"], ...AC_REAUTH], "Сменить пароль", async (v) => {
    const r = await api("POST", "/api/account/password", v);
    if (r.csrf) { CSRF = r.csrf; const m = document.querySelector('meta[name="csrf-token"]'); if (m) m.content = r.csrf; }
    acFlash = "Пароль изменён " + new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" }) + ". Входы на других устройствах завершены, эта сессия продолжает работать.";
    toast("Пароль изменён", { kind: "ok" }); loadAccountPane();
  }));
  const s3 = psec("Резервные коды", "Выпустить 10 новых кодов. Старые перестанут работать.");
  const codesHost = el("div");
  s3.append(acForm(AC_REAUTH, "Выпустить новые коды", async (v) => { const r = await api("POST", "/api/account/backup-codes", v); codesHost.replaceChildren(acCodes(r.backup_codes)); }), codesHost);
  grid.append(s1, s2, s3); host.append(grid);
  const ss = psec("Активные сессии", "Где вы сейчас вошли. Закрытая сессия сразу перестаёт работать.");
  for (const x of d.sessions) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", (x.current ? "Эта сессия · " : "") + (x.ua || "неизвестный браузер").slice(0, 80)), el("div", "prow-sub", "IP " + x.ip + " · вход " + fmtWhen(x.created) + " · активность " + fmtWhen(x.seen)));
    row.append(main);
    if (!x.current) row.append(pbtn("Закрыть", "x", async () => { await api("POST", "/api/account/sessions/close", { id: x.id }); loadAccountPane(); }));
    ss.append(row);
  }
  if (d.sessions.length > 1) ss.append(pbtn("Закрыть все, кроме этой", "x", async () => { const r = await api("POST", "/api/account/sessions/close", { id: "others" }); toast("Закрыто сессий: " + r.closed, { kind: "ok" }); loadAccountPane(); }, "danger"));
  host.append(ss);
  const lg = psec("Журнал входов", "Последние события вашего аккаунта.");
  lg.append(acLazyLog("/api/account/log", (x) => fmtWhen(x.t) + " · " + (AC_EVENTS[x.event] || x.event) + (x.ok ? "" : " (неудачно)") + " · " + x.ip));
  host.append(lg);
  if (d.role !== "admin") {
    const del = psec("Удалить аккаунт", "Аккаунт, ключи входа и все сессии удалятся навсегда, восстановить нельзя. Подтвердите паролем и кодом 2FA.");
    const f = acForm(AC_REAUTH, "Удалить аккаунт навсегда", async (v) => {
      if (!confirm("Точно удалить аккаунт " + d.username + "? Это нельзя отменить.")) return;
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
  const sec = psec("Пользователи", "Регистрация закрыта: новый человек входит только по одноразовой ссылке-приглашению (24 часа). Если пользователь потерял телефон, выпустите ему ссылку сброса.");
  const inv = el("div", "ac-inv");
  const role = el("select"); role.append(new Option("Пользователь", "user"), new Option("Администратор", "admin"));
  const note = el("input"); note.placeholder = "Для кого (необязательно)"; note.maxLength = 100;
  const linkBox = el("div");
  inv.append(role, note, pbtn("Создать приглашение", "plus", async () => {
    const r = await api("POST", "/api/admin/invite", { role: role.value, note: note.value.trim() });
    const i = el("input"); i.readOnly = true; i.value = r.link; i.className = "ac-link"; i.onclick = () => i.select();
    linkBox.replaceChildren(el("div", "prow-sub", "Ссылка действует 24 часа и один раз. Передайте её лично, не в общий чат:"), i);
    try { await navigator.clipboard.writeText(r.link); toast("Ссылка скопирована", { kind: "ok" }); } catch (e) {}
    note.value = "";
  }, "primary"));
  sec.append(inv, linkBox);
  for (const u of d.users) {
    const row = el("div", "prow"), main = el("div", "prow-main");
    main.append(el("div", "prow-title", u.username + (u.role === "admin" ? " · администратор" : "")), el("div", "prow-sub", (u.blocked ? "заблокирован" : u.active ? "активен" : "не завершил настройку") + " · создан " + fmtWhen(u.created)));
    const acts = el("div", "prow-tags");
    acts.append(pbtn("Ссылка сброса", "refresh", async () => {
      if (!confirm("Выпустить ссылку сброса пароля и 2FA для " + u.username + "? Его текущие сессии завершатся.")) return;
      const r = await api("POST", "/api/admin/users/" + u.id + "/reset", {});
      prompt("Ссылка сброса (24 часа, один раз):", r.link);
    }));
    acts.append(pbtn(u.blocked ? "Разблокировать" : "Заблокировать", u.blocked ? "check" : "x", async () => {
      if (!u.blocked && !confirm("Заблокировать " + u.username + "? Все его сессии завершатся.")) return;
      try { await api("POST", "/api/admin/users/" + u.id + "/" + (u.blocked ? "unblock" : "block"), {}); loadAccountPane(); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, u.blocked ? "" : "danger"));
    if (u.role !== "admin") acts.append(pbtn("Удалить", "trash", async () => {
      if (!confirm("Удалить аккаунт " + u.username + " навсегда? Его сессии, ключи входа и ссылки удалятся. Это нельзя отменить.")) return;
      try { await api("POST", "/api/admin/users/" + u.id + "/delete", {}); toast("Аккаунт " + u.username + " удалён", { kind: "ok" }); loadAccountPane(); } catch (e) { toast(e.message, { kind: "warn" }); }
    }, "danger"));
    main.append(acts); row.append(main); sec.append(row);
  }
  if (d.links.length) {
    sec.append(el("div", "prow-sub", "Действующие ссылки:"));
    for (const l of d.links) {
      const row = el("div", "prow"), main = el("div", "prow-main");
      main.append(el("div", "prow-sub", (l.kind === "invite" ? "Приглашение (" + l.role + ")" : "Сброс для " + (l.username || "?")) + (l.note ? " · " + l.note : "") + " · до " + fmtWhen(l.expires)));
      row.append(main, pbtn("Отозвать", "x", async () => { await api("POST", "/api/admin/links/" + l.id + "/revoke", {}); loadAccountPane(); }));
      sec.append(row);
    }
  }
  host.append(sec);
  const lg = psec("Журнал безопасности", "Все входы, неудачи и действия администратора. Записи нельзя удалить из интерфейса.");
  lg.append(acLazyLog("/api/admin/log", (x) => fmtWhen(x.t) + " · " + (x.username || "—") + " · " + (AC_EVENTS[x.event] || x.event) + (x.ok ? "" : " (неудачно)") + " · " + x.ip + (x.detail ? " · " + x.detail : "")));
  host.append(lg);
}
