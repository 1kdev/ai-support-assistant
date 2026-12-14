"""Связь с Telegram Bot API: HTTP-клиент, маршруты, таймауты, отправка и правка сообщений."""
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
from .core import log, API, LIMIT, _lock, TgError, status, _clients, rt


ROUTES = ("auto", "ipv4", "ip")


API_IP = "https://149.154.167.220"


def route_args(route):
    if route == "ip":
        return API_IP, {"Host": "api.telegram.org"}, {"sni_hostname": "api.telegram.org"}
    return API, {}, {}


def _proxy():
    """Прокси: из настроек, затем из переменных окружения системы (VPN-клиенты часто задают именно их)."""
    own = (getattr(config, "TELEGRAM_PROXY", "") or os.getenv("TELEGRAM_PROXY", "")).strip()
    if own:
        return own
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy"):
        if os.getenv(name):
            return os.getenv(name).strip()
    return None


def make_client(route="auto"):
    """HTTP-клиент к Telegram для выбранного маршрута (см. ROUTES). На части сетей IPv6 до Telegram «висит».
    Включены TCP keepalive: долгий запрос getUpdates не должен «тихо» обрываться домашним роутером или провайдером."""
    import socket
    force_v4 = route in ("ipv4", "ip") or route is True
    kw = {"proxy": _proxy()} if _proxy() else {}
    if force_v4:
        kw["local_address"] = "0.0.0.0"
    opts = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for name, val in (("TCP_KEEPIDLE", 20), ("TCP_KEEPALIVE", 20), ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 4)):
        if hasattr(socket, name):                 # на macOS «TCP_KEEPALIVE», на Linux «TCP_KEEPIDLE»
            opts.append((socket.IPPROTO_TCP, getattr(socket, name), val))
    limits = httpx.Limits(max_keepalive_connections=4, keepalive_expiry=15)     # соединение не держим долго: застарелое не используется
    try:
        return httpx.Client(transport=httpx.HTTPTransport(retries=0, socket_options=opts, limits=limits, **kw))
    except ImportError:
        status["error"] = "для прокси socks нужен пакет: pip install \"httpx[socks]\""
        return httpx.Client()


def _client(route):
    with _lock:
        if route not in _clients:
            _clients[route] = make_client(route)
        return _clients[route]


def _send(method, path, read_timeout, **kw):
    """Запрос к Telegram. Если соединение не устанавливается (но не при ответе «Telegram отказал»), тут же пробуются остальные маршруты:
    рабочий запоминается. Установка соединения ограничена (12 секунд на привычный маршрут, 6 на остальные), а не всем временем ожидания ответа."""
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
                log.info("переключился на маршрут %s", route)
            return r
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError) as e:
            last = e
            log.warning("маршрут %s не ответил (%s), пробую следующий", route, type(e).__name__)
            _clients.pop(route, None)              # соединение не вышло: следующий запрос по этому маршруту откроет новое
            continue
    raise last


def diagnose():
    """Пошаговая проверка связи с Telegram: имя, адреса, TCP и HTTPS. Возвращает список строк для экрана."""
    import socket
    out = []
    host = "api.telegram.org"
    px = _proxy()
    out.append("Прокси: " + (px.split("@")[-1] if px else "нет (напрямую)"))
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        addrs = sorted({(i[0], i[4][0]) for i in infos}, key=lambda x: x[0].name)
        out.append("Адреса " + host + ": " + ", ".join(a for _, a in addrs))
    except OSError as e:
        return out + ["DNS: не находит " + host + " (" + str(e)[:80] + "). Проблема с DNS или Telegram закрыт на уровне сети."]
    if not px:
        for fam, addr in addrs:
            try:
                sock = socket.socket(fam, socket.SOCK_STREAM); sock.settimeout(6)
                sock.connect((addr, 443)); sock.close()
                out.append("TCP " + addr + ": соединение есть")
            except OSError as e:
                out.append("TCP " + addr + ": НЕТ (" + type(e).__name__ + ")")
    for route in ROUTES:
        base, headers, ext = route_args(route)
        label = {"auto": "обычный", "ipv4": "только IPv4", "ip": "прямой IP 149.154.167.220"}[route]
        try:
            r = make_client(route).get(f"{base}/bot{rt.token or '0:0'}/getMe", timeout=10, headers=headers, extensions=ext)
            out.append("HTTPS " + label + ": ответ " + str(r.status_code)
                       + (" (токен принят)" if r.status_code == 200 else " (токен не принят)" if r.status_code == 401 else " (связь есть)"))
        except Exception as e:
            out.append("HTTPS " + label + ": ОШИБКА " + type(e).__name__ + " " + str(e)[:100])
    return out


def tg(method, _timeout=30, **params):
    try:
        r = _send("POST", f"/bot{rt.token}/{method}", _timeout, json=params)
        data = r.json()
    except httpx.ReadTimeout:
        if method == "getUpdates":
            return []                  # долгий опрос закончился без новых сообщений: это нормально
        raise TgError("нет связи с Telegram: ReadTimeout (Telegram не ответил вовремя)", network=True)
    except (httpx.HTTPError, ValueError) as e:
        raise TgError(f"нет связи с Telegram: {type(e).__name__}" + (f" ({str(e)[:90]})" if str(e) else ""), network=True)
    if not data.get("ok"):
        raise TgError(f"{data.get('error_code')}: {data.get('description')}")
    return data["result"]


def kb(*rows):
    """Клавиатура под сообщением: строки из пар (подпись, данные кнопки)."""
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
    """Отправляет текст; длинный режет на части, кнопки ставит под последней."""
    parts = split_text(text) or ["(пусто)"]
    for i, part in enumerate(parts):
        params = {"chat_id": chat_id, "text": part, "disable_web_page_preview": True}
        if html_mode:
            params["parse_mode"] = "HTML"
        if markup and i == len(parts) - 1:
            params["reply_markup"] = markup
        tg("sendMessage", **params)


def send_copyable(chat_id, text, title=""):
    """Текст в «моноширинном» блоке: в Telegram он копируется одним нажатием."""
    for i, part in enumerate(split_text(text)):
        head = f"{html.escape(title)}\n" if title and i == 0 else ""
        tg("sendMessage", chat_id=chat_id, parse_mode="HTML",
           text=f"{head}<pre>{html.escape(part)}</pre>")


def edit(chat_id, message_id, text, markup=None):
    """Меняет уже отправленное сообщение (для меню). Если не вышло, шлёт новое."""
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
    """Пока модель думает, в чате видно «печатает…»."""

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
    """Картинка из сообщения в виде data:image/...;base64 или None."""
    file_id, mime = None, "image/jpeg"
    if message.get("photo"):
        file_id = message["photo"][-1]["file_id"]          # самый крупный размер
    elif (message.get("document") or {}).get("mime_type", "").startswith("image/"):
        file_id, mime = message["document"]["file_id"], message["document"]["mime_type"]
    if not file_id:
        return None
    info = tg("getFile", file_id=file_id)
    try:
        r = _send("GET", f"/file/bot{rt.token}/{info['file_path']}", 60)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise TgError(f"не удалось скачать картинку: {type(e).__name__}")
    return f"data:{mime};base64," + base64.b64encode(r.content).decode("ascii")
