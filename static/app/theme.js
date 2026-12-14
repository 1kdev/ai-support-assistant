// оставлены два стиля (Apple, Studio), навигация слева и два окна чата (iMessage, Telegram)
  var STYLE_IDS = ["apple", "studio"], CHAT_IDS = ["imessage", "telegram"];
  var THEME_IDS = ["auto", "light", "dark", "sand", "sand-dark", "ocean", "ocean-dark", "cream", "cream-dark", "apple", "apple-dark", "paper", "paper-dark", "coffee", "coffee-dark", "studio", "studio-dark"];
  try {
    var tt = localStorage.getItem("theme");
    document.documentElement.dataset.theme = THEME_IDS.indexOf(tt) < 0 ? "auto" : tt;
    var st = localStorage.getItem("style");
    document.documentElement.dataset.style = STYLE_IDS.indexOf(st) < 0 ? "apple" : st;
  } catch (e) {}
  function applyLayout() {
    var d = document.documentElement, chat = "";
    try { chat = localStorage.getItem("chatMode") || ""; } catch (e) {}
    d.dataset.nav = "left";
    d.dataset.chat = CHAT_IDS.indexOf(chat) >= 0 ? chat : (d.dataset.style === "studio" ? "telegram" : "imessage");
    ["font", "density", "radius", "width"].forEach(function (k) {
      var v = "auto"; try { v = localStorage.getItem(k + "Mode") || "auto"; } catch (e) {}
      if (v === "auto") delete d.dataset[k]; else d.dataset[k] = v;
    });
  }
  applyLayout();
  try { if (new URLSearchParams(location.search).get("embed")) document.documentElement.classList.add("embed"); } catch (e) {}
