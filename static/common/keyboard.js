"use strict";
// Phone shell: one module for the site, the login page and the Telegram mini-app.
//  • The page is pinned to the full screen (position: fixed; inset: 0 in CSS), with no empty strip at the bottom
//    in the app launched from the Home Screen.
//  • Keyboard: --kb = its height. The bottom of the page rises smoothly by that amount (transition in CSS),
//    so the input field moves together with the keyboard, like in a native app. The height is known in advance (from last time),
//    so the lift starts at the same moment as the keyboard, not after it.
//  • The keyboard closes on a tap outside the input field and on scrolling the conversation. A tap inside the input area
//    (.composer, .tu-box, .trx-composer, [data-kb-keep]) does not close it.
//  • The keyboard does not pop up by itself: on a phone, focusing a field from code (after "+", after a model reply)
//    is ignored unless you touched that field. To force focus from code use el.focus({ kbForce: true }).
//  • The conversation sticks to the bottom when the keyboard shrinks its height.
//  • No zoom: neither double-tap nor pinch.
//  • The kb-open class on <html> while the keyboard is open.
(function () {
  const root = document.documentElement;
  const vv = window.visualViewport;
  const touch = matchMedia("(pointer: coarse)").matches;
  const KEEP = "textarea, input, select, [contenteditable='true'], [data-kb-keep], .composer, .tu-box, .trx-composer, .msheet, .sheet";
  const OPEN_GAP = 120;
  let kb = 0; try { kb = +localStorage.getItem("kbHeight") || 0; } catch (e) {}
  let open = false, guess = 0;
  let selfResize = false; try { selfResize = localStorage.getItem("kbMode") === "resize"; } catch (e) {}   // the system itself shrinks the page to make room for the keyboard

  const isField = (n) => !!n && n.nodeType === 1 && (n.tagName === "TEXTAREA" || n.isContentEditable ||
    (n.tagName === "INPUT" && !/^(button|checkbox|radio|file|submit|reset|range|color|image|hidden)$/i.test(n.type)));
  // a dropdown (select) does not count: it opens a picker wheel, not the keyboard

  // app launched from the Home Screen on iPhone: iOS treats the "full screen" as shorter than the real one (without the status bar),
  // which leaves an empty strip at the bottom. We take the height from the screen itself: in such a launch the app always fills it completely.
  const iosApp = navigator.standalone === true;
  if (iosApp) root.classList.add("ios-app");
  const fullH = () => (window.innerHeight >= window.innerWidth ? Math.max(screen.width, screen.height) : Math.min(screen.width, screen.height));
  let cur = -1;
  function set(height, isOpen) {
    let h = Math.max(0, Math.round(height));
    if (isOpen && open && cur > 0 && Math.abs(h - cur) <= 3) h = cur;   // a difference of a couple of pixels: do not move anything a second time
    cur = h;
    if (iosApp) root.style.setProperty("--app-full", Math.max(fullH(), window.innerHeight) + "px");
    root.style.setProperty("--kb", h + "px");
    root.style.setProperty("--app-h", Math.round(window.innerHeight - h) + "px");
    if (isOpen !== open) { open = isOpen; root.classList.toggle("kb-open", isOpen); }
  }
  function pinTop() { if (window.scrollY || (vv && vv.offsetTop)) window.scrollTo(0, 0); }   // iOS scrolls the page to the field: put it back

  let baseH = window.innerHeight;                       // page height without the keyboard
  function onResize() {
    if (!vv) return;
    if (!isField(document.activeElement) && window.innerHeight > baseH - OPEN_GAP) baseH = window.innerHeight;
    // how much the keyboard covers on top of the page. In the Home Screen app we count from the screen height:
    // innerHeight is wrong there (shorter than the screen), and the input field stayed under the keyboard
    const gap = (iosApp ? fullH() : window.innerHeight) - vv.height;
    if (!iosApp && window.innerHeight < baseH - OPEN_GAP) {   // the system itself shrank the page (Android, Telegram): no need to lift anything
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

  // ---- no zoom ----
  root.style.touchAction = "manipulation";
  const noZoom = (e) => e.preventDefault();
  for (const ev of ["gesturestart", "gesturechange", "gestureend"]) document.addEventListener(ev, noZoom, { passive: false });
  document.addEventListener("touchmove", (e) => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });

  // ---- iPhone: no jump when the keyboard opens ----
  // Normally iOS scrolls the whole page to the field at the moment of the tap, and then we put it back: the interface jumps.
  // So we handle the tap on the field ourselves (while the keyboard is closed): we immediately lift the bottom by the keyboard height
  // (known from last time) and focus the field without scrolling. The page does not move, only the input field does.
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (ios && !kb) kb = Math.round(Math.max(screen.width, screen.height) * 0.41);   // first time: typical iPhone keyboard height
  let tapX = 0, tapY = 0;
  document.addEventListener("touchstart", (e) => { const t = e.touches[0]; if (t) { tapX = t.clientX; tapY = t.clientY; } }, { passive: true, capture: true });
  if (ios) document.addEventListener("touchend", (e) => {
    const f = e.target;
    if (!isField(f) || f === document.activeElement || f.disabled || f.readOnly) return;
    const t = e.changedTouches[0];
    if (t && (Math.abs(t.clientX - tapX) > 10 || Math.abs(t.clientY - tapY) > 10)) return;   // that was a scroll, not a tap
    e.preventDefault();
    nativeFocus.call(f, { preventScroll: true });       // the focusin handler below immediately lifts the bottom by the keyboard height
    try { const n = (f.value || "").length; if (f.setSelectionRange && (f.tagName === "TEXTAREA" || /^(text|search|url|tel|password|)$/i.test(f.type || ""))) f.setSelectionRange(n, n); } catch (x) {}
    pinTop();
  }, { passive: false });

  // ---- keyboard only on touch ----
  let lastTouch = null, lastTouchAt = 0;
  document.addEventListener("touchstart", (e) => { lastTouch = e.target; lastTouchAt = Date.now(); }, { passive: true, capture: true });
  const nativeFocus = HTMLElement.prototype.focus;
  HTMLElement.prototype.focus = function (opts) {
    if (isField(this) && !(opts && opts.kbForce) && !isField(document.activeElement)) {
      const lbl = lastTouch && lastTouch.closest ? lastTouch.closest("label") : null;
      const touched = lastTouch && Date.now() - lastTouchAt < 1000 && (this === lastTouch || this.contains(lastTouch) || (lbl && lbl.contains(this)));
      if (!touched) return;                              // nobody tapped the field: do not open the keyboard
    }
    return nativeFocus.call(this, opts);
  };

  // ---- the conversation sticks to the bottom ----
  const STICK = ".list, .conv, .tu-list, .trx-list, [data-stick-bottom]";
  const atBottom = new WeakMap();
  document.addEventListener("scroll", (e) => {
    const t = e.target;
    if (t && t.matches && t.matches(STICK)) atBottom.set(t, t.scrollHeight - t.scrollTop - t.clientHeight < 48);
  }, true);
  // the conversation height changed (keyboard, the input field grew): whatever was visible at the bottom stays at the bottom,
  // like in native apps. If we were at the very end, we stay at the end.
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

  // ---- lift at the same time as the keyboard ----
  document.addEventListener("focusin", (e) => {
    watch();
    if (!isField(e.target) || open) return;
    if (kb && (iosApp || !selfResize)) set(kb, true);
    clearTimeout(guess);
    guess = setTimeout(() => { guess = 0; if (vv && window.innerHeight - vv.height <= OPEN_GAP) set(0, false); }, 800);   // the keyboard never appeared
  });
  document.addEventListener("focusout", () => {
    setTimeout(() => { if (!isField(document.activeElement)) { clearTimeout(guess); guess = 0; set(0, false); pinTop(); } }, 0);
  });
  // a tap outside the input area or the start of scrolling the conversation: dismiss the keyboard
  document.addEventListener("touchstart", (e) => {
    const a = document.activeElement;
    if (!isField(a)) return;
    if (e.target.closest && e.target.closest(KEEP)) return;
    a.blur();
  }, { passive: true });
})();
