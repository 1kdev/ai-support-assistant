"""Communication with the Telegram Bot API: HTTP client, routes, timeouts, sending and editing messages."""
import base64
import html
import json
import os
import threading
import time
import uuid

import httpx

import config
from support import projects
from .core import bot_tr, log, API, LIMIT, _lock, TgError, status, _clients, rt


ROUTES = ("auto", "ipv4", "ip")


API_IP = "https://149.154.167.220"


def route_args(route):
    if route == "ip":
        return API_IP, {"Host": "api.telegram.org"}, {"sni_hostname": "api.telegram.org"}
    return API, {}, {}


def _proxy():
    """Proxy: from settings, then from the system environment variables (VPN clients often set exactly those)."""
    own = (getattr(config, "TELEGRAM_PROXY", "") or os.getenv("TELEGRAM_PROXY", "")).strip()
    if own:
        return own
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy"):
        if os.getenv(name):
            return os.getenv(name).strip()
    return None


def make_client(route="auto"):
    """HTTP client to Telegram for the chosen route (see ROUTES). On some networks IPv6 to Telegram "hangs".
    TCP keepalive is on: a long getUpdates request must not be dropped "silently" by a home router or provider."""
    import socket
    force_v4 = route in ("ipv4", "ip") or route is True
    kw = {"proxy": _proxy()} if _proxy() else {}
    if force_v4:
        kw["local_address"] = "0.0.0.0"
    opts = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for name, val in (("TCP_KEEPIDLE", 20), ("TCP_KEEPALIVE", 20), ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 4)):
        if hasattr(socket, name):                 # "TCP_KEEPALIVE" on macOS, "TCP_KEEPIDLE" on Linux
            opts.append((socket.IPPROTO_TCP, getattr(socket, name), val))
    limits = httpx.Limits(max_keepalive_connections=4, keepalive_expiry=15)     # do not hold a connection for long: a stale one is not reused
    try:
        return httpx.Client(transport=httpx.HTTPTransport(retries=0, socket_options=opts, limits=limits, **kw))
    except ImportError:
        status["error"] = bot_tr("for a socks proxy the package is needed: pip install \"httpx[socks]\"")
        return httpx.Client()


def _client(route):
    with _lock:
        if route not in _clients:
            _clients[route] = make_client(route)
        return _clients[route]


def _send(method, path, read_timeout, **kw):
    """Request to Telegram. If the connection cannot be established (but not when Telegram answered "refused"), the other routes are tried at once:
    the working one is remembered. Connection setup is limited (12 seconds for the usual route, 6 for the others), not by the whole answer wait time."""
    cur = status.get("route", "auto")
    order = [cur] + [r for r in ROUTES if r != cur]
    last = None
    for route in order:
        base, headers, ext = route_args(route)
        try:
            r = _client(route).request(method, f"{base}{path}", headers=headers, extensions=ext,
                                       timeout=httpx.Timeout(connect=12 if route == cur else 6, read=read_timeout, write=20, pool=10), **kw)
            if route != cur:
                status["route"] = route
                log.info("switched to route %s", route)
            return r
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError) as e:
            last = e
            log.warning("route %s did not answer (%s), trying the next one", route, type(e).__name__)
            _clients.pop(route, None)              # the connection failed: the next request on this route will open a new one
            continue
    raise last


def diagnose():
    """Step-by-step check of the connection to Telegram: name, addresses, TCP and HTTPS. Returns a list of lines for the screen."""
    import socket
    out = []
    host = "api.telegram.org"
    px = _proxy()
    out.append(bot_tr("Proxy: {value}", value=(px.split("@")[-1] if px else bot_tr("none (direct)"))))
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        addrs = sorted({(i[0], i[4][0]) for i in infos}, key=lambda x: x[0].name)
        out.append(bot_tr("Addresses {host}: {list}", host=host, list=", ".join(a for _, a in addrs)))
    except OSError as e:
        return out + [bot_tr("DNS: cannot find {host} ({err}). A DNS problem, or Telegram is blocked at the network level.", host=host, err=str(e)[:80])]
    if not px:
        for fam, addr in addrs:
            try:
                sock = socket.socket(fam, socket.SOCK_STREAM); sock.settimeout(6)
                sock.connect((addr, 443)); sock.close()
                out.append(bot_tr("TCP {addr}: connected", addr=addr))
            except OSError as e:
                out.append(bot_tr("TCP {addr}: NO ({err})", addr=addr, err=type(e).__name__))
    for route in ROUTES:
        base, headers, ext = route_args(route)
        label = {"auto": bot_tr("regular"), "ipv4": bot_tr("IPv4 only"), "ip": bot_tr("direct IP 149.154.167.220")}[route]
        try:
            r = make_client(route).get(f"{base}/bot{rt.token or '0:0'}/getMe", timeout=10, headers=headers, extensions=ext)
            out.append(bot_tr("HTTPS {label}: answer {code}", label=label, code=r.status_code)
                       + (bot_tr(" (token accepted)") if r.status_code == 200 else bot_tr(" (token rejected)") if r.status_code == 401 else bot_tr(" (connection works)")))
        except Exception as e:
            out.append(bot_tr("HTTPS {label}: ERROR {err}", label=label, err=type(e).__name__ + " " + str(e)[:100]))
    return out


def tg(method, _timeout=30, **params):
    try:
        r = _send("POST", f"/bot{rt.token}/{method}", _timeout, json=params)
        data = r.json()
    except httpx.ReadTimeout:
        if method == "getUpdates":
            return []                  # the long poll ended with no new messages: this is normal
        raise TgError(bot_tr("no connection to Telegram: ReadTimeout (Telegram did not answer in time)"), network=True)
    except (httpx.HTTPError, ValueError) as e:
        raise TgError(bot_tr("no connection to Telegram: {err}", err=type(e).__name__ + (f" ({str(e)[:90]})" if str(e) else "")), network=True)
    if not data.get("ok"):
        raise TgError(f"{data.get('error_code')}: {data.get('description')}")
    return data["result"]


def kb(*rows):
    """Keyboard under a message: rows of (label, button data) pairs."""
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows if row]}


def split_text(text):
    parts = []
    while len(text) > LIMIT:
        cut = text.rfind("\n", 0, LIMIT)
        if cut < LIMIT // 2:
            cut = LIMIT
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    return parts


def send(chat_id, text, markup=None, html_mode=False):
    """Sends text; a long one is cut into parts, the buttons go under the last one."""
    parts = split_text(text) or [bot_tr("(empty)")]
    for i, part in enumerate(parts):
        params = {"chat_id": chat_id, "text": part, "disable_web_page_preview": True}
        if html_mode:
            params["parse_mode"] = "HTML"
        if markup and i == len(parts) - 1:
            params["reply_markup"] = markup
        tg("sendMessage", **params)


def send_copyable(chat_id, text, title=""):
    """Text in a "monospace" block: in Telegram it is copied with one tap."""
    for i, part in enumerate(split_text(text)):
        head = f"{html.escape(title)}\n" if title and i == 0 else ""
        tg("sendMessage", chat_id=chat_id, parse_mode="HTML",
           text=f"{head}<pre>{html.escape(part)}</pre>")


def edit(chat_id, message_id, text, markup=None):
    """Edits an already sent message (for menus). If that fails, sends a new one."""
    params = {"chat_id": chat_id, "message_id": message_id, "text": text[:LIMIT],
              "parse_mode": "HTML", "disable_web_page_preview": True}
    if markup:
        params["reply_markup"] = markup
    try:
        tg("editMessageText", **params)
    except TgError as e:
        if "not modified" not in str(e):
            send(chat_id, text[:LIMIT], markup, html_mode=True)


class typing:
    """While the model is thinking, "typing..." is shown in the chat."""

    def __init__(self, chat_id):
        self.chat_id, self.stop = chat_id, threading.Event()

    def __enter__(self):
        def loop():
            while not self.stop.is_set():
                try:
                    tg("sendChatAction", chat_id=self.chat_id, action="typing")
                except TgError:
                    pass
                self.stop.wait(4)
        threading.Thread(target=loop, daemon=True).start()

    def __exit__(self, *_):
        self.stop.set()


def load_image(message):
    """A picture from a message as data:image/...;base64 or None."""
    file_id, mime = None, "image/jpeg"
    if message.get("photo"):
        file_id = message["photo"][-1]["file_id"]          # the largest size
    elif (message.get("document") or {}).get("mime_type", "").startswith("image/"):
        file_id, mime = message["document"]["file_id"], message["document"]["mime_type"]
    if not file_id:
        return None
    info = tg("getFile", file_id=file_id)
    try:
        r = _send("GET", f"/file/bot{rt.token}/{info['file_path']}", 60)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise TgError(bot_tr("could not download the picture: {err}", err=type(e).__name__))
    return f"data:{mime};base64," + base64.b64encode(r.content).decode("ascii")
