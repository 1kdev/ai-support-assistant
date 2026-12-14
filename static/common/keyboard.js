"use strict";
// Телефонная оболочка: один модуль для сайта, страницы входа и мини-приложения Telegram.
//  • Страница закреплена на весь экран (position: fixed; inset: 0 в CSS), без пустой полосы снизу
//    в приложении с экрана «Домой».
//  • Клавиатура: --kb = её высота. Низ страницы плавно поднимается на эту величину (transition в CSS),
//    поле ввода едет вместе с клавиатурой, как в приложении. Высоту знаем заранее (с прошлого раза),
//    поэтому подъём начинается одновременно с клавиатурой, а не после неё.
//  • Клавиатура закрывается тапом мимо поля ввода и прокруткой переписки. Внутри области ввода
//    (.composer, .tu-box, .trx-composer, [data-kb-keep]) тап её не закрывает.
//  • Клавиатура не выскакивает сама: фокус в поле из кода (после «+», после ответа модели) на телефоне
//    игнорируется, если вы не касались этого поля. Нужен фокус из кода: el.focus({ kbForce: true }).
//  • Переписка прилипает к низу, когда клавиатура уменьшает её высоту.
//  • Без зума: ни двойной тап, ни щипок.
//  • Класс kb-open на <html>, пока клавиатура открыта.
(function () {
  const root = document.documentElement;
  const vv = window.visualViewport;
  const touch = matchMedia("(pointer: coarse)").matches;
  const KEEP = "textarea, input, select, [contenteditable='true'], [data-kb-keep], .composer, .tu-box, .trx-composer, .msheet, .sheet";
  const OPEN_GAP = 120;
  let kb = 0; try { kb = +localStorage.getItem("kbHeight") || 0; } catch (e) {}
  let open = false, guess = 0;
  let selfResize = false; try { selfResize = localStorage.getItem("kbMode") === "resize"; } catch (e) {}   // система сама ужимает страницу под клавиатуру

  const isField = (n) => !!n && n.nodeType === 1 && (n.tagName === "TEXTAREA" || n.isContentEditable ||
    (n.tagName === "INPUT" && !/^(button|checkbox|radio|file|submit|reset|range|color|image|hidden)$/i.test(n.type)));
  // выпадающий список (select) не считается: он открывает колесо выбора, а не клавиатуру

  // приложение с экрана «Домой» на iPhone: iOS считает «весь экран» короче настоящего (без строки состояния),
  // и снизу остаётся пустая полоса. Высоту берём по самому экрану: в таком запуске приложение всегда занимает его целиком.
  const iosApp = navigator.standalone === true;
  if (iosApp) root.classList.add("ios-app");
  const fullH = () => (window.innerHeight >= window.innerWidth ? Math.max(screen.width, screen.height) : Math.min(screen.width, screen.height));
  let cur = -1;
  function set(height, isOpen) {
    let h = Math.max(0, Math.round(height));
    if (isOpen && open && cur > 0 && Math.abs(h - cur) <= 3) h = cur;   // разница в пару пикселей: не двигаем ничего второй раз
    cur = h;
    if (iosApp) root.style.setProperty("--app-full", Math.max(fullH(), window.innerHeight) + "px");
    root.style.setProperty("--kb", h + "px");
    root.style.setProperty("--app-h", Math.round(window.innerHeight - h) + "px");
    if (isOpen !== open) { open = isOpen; root.classList.toggle("kb-open", isOpen); }
  }
  function pinTop() { if (window.scrollY || (vv && vv.offsetTop)) window.scrollTo(0, 0); }   // iOS сдвигает страницу к полю: возвращаем

  let baseH = window.innerHeight;                       // высота страницы без клавиатуры
  function onResize() {
    if (!vv) return;
    if (!isField(document.activeElement) && window.innerHeight > baseH - OPEN_GAP) baseH = window.innerHeight;
    // сколько закрыто клавиатурой поверх страницы. В приложении с экрана «Домой» считаем от высоты экрана:
    // innerHeight там врёт (короче экрана), и поле ввода оставалось под клавиатурой
    const gap = (iosApp ? fullH() : window.innerHeight) - vv.height;
    if (!iosApp && window.innerHeight < baseH - OPEN_GAP) {   // страницу ужала сама система (Android, Telegram): поднимать не нужно
      clearTimeout(guess); guess = 0;
      if (!selfResize) { selfResize = true; try { localStorage.setItem("kbMode", "resize"); } catch (e) {} }
      set(0, true);
    } else if (gap > OPEN_GAP) {
      kb = Math.round(gap);
      try { localStorage.setItem("kbHeight", String(kb)); } catch (e) {}
      clearTimeout(guess); guess = 0;
      set(gap, true);
    } else if (!guess) {
      set(0, false);
    }
    pinTop();
  }

  if (vv) {
    vv.addEventListener("resize", onResize);
    vv.addEventListener("scroll", pinTop);
    window.addEventListener("orientationchange", () => { kb = 0; setTimeout(() => { baseH = window.innerHeight; onResize(); set(0, false); }, 350); });
  }
  set(0, false);
  if (!touch) return;

  // ---- без зума ----
  root.style.touchAction = "manipulation";
  const noZoom = (e) => e.preventDefault();
  for (const ev of ["gesturestart", "gesturechange", "gestureend"]) document.addEventListener(ev, noZoom, { passive: false });
  document.addEventListener("touchmove", (e) => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });

  // ---- iPhone: без прыжка при открытии клавиатуры ----
  // Обычно iOS в момент нажатия сама сдвигает всю страницу к полю, а потом мы возвращаем её на место: интерфейс прыгает.
  // Поэтому нажатие на поле (пока клавиатура закрыта) обрабатываем сами: сразу поднимаем низ на высоту клавиатуры
  // (она известна с прошлого раза) и ставим фокус без прокрутки. Страница не двигается, едет только поле ввода.
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (ios && !kb) kb = Math.round(Math.max(screen.width, screen.height) * 0.41);   // первый раз: типичная высота клавиатуры iPhone
  let tapX = 0, tapY = 0;
  document.addEventListener("touchstart", (e) => { const t = e.touches[0]; if (t) { tapX = t.clientX; tapY = t.clientY; } }, { passive: true, capture: true });
  if (ios) document.addEventListener("touchend", (e) => {
    const f = e.target;
    if (!isField(f) || f === document.activeElement || f.disabled || f.readOnly) return;
    const t = e.changedTouches[0];
    if (t && (Math.abs(t.clientX - tapX) > 10 || Math.abs(t.clientY - tapY) > 10)) return;   // это была прокрутка, не нажатие
    e.preventDefault();
    nativeFocus.call(f, { preventScroll: true });       // focusin ниже сразу поднимет низ на высоту клавиатуры
    try { const n = (f.value || "").length; if (f.setSelectionRange && (f.tagName === "TEXTAREA" || /^(text|search|url|tel|password|)$/i.test(f.type || ""))) f.setSelectionRange(n, n); } catch (x) {}
    pinTop();
  }, { passive: false });

  // ---- клавиатура только по касанию ----
  let lastTouch = null, lastTouchAt = 0;
  document.addEventListener("touchstart", (e) => { lastTouch = e.target; lastTouchAt = Date.now(); }, { passive: true, capture: true });
  const nativeFocus = HTMLElement.prototype.focus;
  HTMLElement.prototype.focus = function (opts) {
    if (isField(this) && !(opts && opts.kbForce) && !isField(document.activeElement)) {
      const lbl = lastTouch && lastTouch.closest ? lastTouch.closest("label") : null;
      const touched = lastTouch && Date.now() - lastTouchAt < 1000 && (this === lastTouch || this.contains(lastTouch) || (lbl && lbl.contains(this)));
      if (!touched) return;                              // никто не нажимал на поле: клавиатуру не открываем
    }
    return nativeFocus.call(this, opts);
  };

  // ---- переписка прилипает к низу ----
  const STICK = ".list, .conv, .tu-list, .trx-list, [data-stick-bottom]";
  const atBottom = new WeakMap();
  document.addEventListener("scroll", (e) => {
    const t = e.target;
    if (t && t.matches && t.matches(STICK)) atBottom.set(t, t.scrollHeight - t.scrollTop - t.clientHeight < 48);
  }, true);
  // высота переписки изменилась (клавиатура, поле ввода выросло): внизу остаётся то же, что было видно внизу,
  // как в приложениях. Если были в самом конце, остаёмся в конце.
  const lastH = new WeakMap();
  const ro = window.ResizeObserver ? new ResizeObserver((items) => {
    for (const it of items) {
      const t = it.target, h = t.clientHeight, prev = lastH.get(t);
      lastH.set(t, h);
      if (atBottom.get(t) !== false) t.scrollTop = t.scrollHeight;
      else if (prev && prev !== h) t.scrollTop += prev - h;
    }
  }) : null;
  const watched = new WeakSet();
  const watch = () => { if (ro) document.querySelectorAll(STICK).forEach((n) => { if (!watched.has(n)) { watched.add(n); ro.observe(n); } }); };
  document.addEventListener("DOMContentLoaded", watch);
  setTimeout(watch, 1500);

  // ---- подъём одновременно с клавиатурой ----
  document.addEventListener("focusin", (e) => {
    watch();
    if (!isField(e.target) || open) return;
    if (kb && (iosApp || !selfResize)) set(kb, true);
    clearTimeout(guess);
    guess = setTimeout(() => { guess = 0; if (vv && window.innerHeight - vv.height <= OPEN_GAP) set(0, false); }, 800);   // клавиатура так и не появилась
  });
  document.addEventListener("focusout", () => {
    setTimeout(() => { if (!isField(document.activeElement)) { clearTimeout(guess); guess = 0; set(0, false); pinTop(); } }, 0);
  });
  // тап мимо области ввода или начало прокрутки переписки: убрать клавиатуру
  document.addEventListener("touchstart", (e) => {
    const a = document.activeElement;
    if (!isField(a)) return;
    if (e.target.closest && e.target.closest(KEEP)) return;
    a.blur();
  }, { passive: true });
})();
