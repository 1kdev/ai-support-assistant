// UI localisation. English strings are the source of truth and double as dictionary keys;
// Russian translations live in static/common/i18n/ru.*.js and are merged into I18N.ru.
// Usage in JS:   t("Save"), t("Deleted {n} items", { n: 3 })
// Usage in HTML: <button data-i18n>Save</button>, <input data-i18n-attr="placeholder:Search...">
(function () {
  const SUPPORTED = ["en", "ru"];
  const m = document.cookie.match(/(?:^|; )ui_lang=(\w+)/);
  let lang = m && SUPPORTED.includes(m[1]) ? m[1] : (/^ru\b/i.test(navigator.language || "") ? "ru" : "en");
  const I18N = (window.I18N = { lang, ru: {}, supported: SUPPORTED });

  I18N.t = function (en, params) {
    let s = I18N.lang === "ru" && I18N.ru[en] !== undefined ? I18N.ru[en] : en;
    if (params) s = s.replace(/\{(\w+)\}/g, (_, k) => (params[k] !== undefined ? params[k] : "{" + k + "}"));
    return s;
  };
  window.t = I18N.t;

  // Translate static markup: data-i18n (element text) and data-i18n-attr="attr:English text;attr2:English text".
  I18N.apply = function (root) {
    root = root || document;
    document.documentElement.lang = I18N.lang;
    root.querySelectorAll("[data-i18n]").forEach((el) => {
      if (el.dataset.i18nSrc === undefined) el.dataset.i18nSrc = el.textContent.trim();
      el.textContent = I18N.t(el.dataset.i18nSrc);
    });
    root.querySelectorAll("[data-i18n-attr]").forEach((el) => {
      el.dataset.i18nAttr.split(";").forEach((pair) => {
        const i = pair.indexOf(":");
        if (i > 0) el.setAttribute(pair.slice(0, i).trim(), I18N.t(pair.slice(i + 1).trim()));
      });
    });
    if (document.documentElement.dataset.i18nTitle) document.title = I18N.t(document.documentElement.dataset.i18nTitle);
  };

  // Switch language: remember it in a cookie (the server reads it too) and reload so every screen is rebuilt.
  I18N.setLang = function (next) {
    if (!SUPPORTED.includes(next) || next === I18N.lang) return;
    document.cookie = "ui_lang=" + next + "; path=/; max-age=31536000; samesite=lax";
    location.reload();
  };

  document.addEventListener("DOMContentLoaded", () => I18N.apply());
})();
