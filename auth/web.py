"""Вход на сайт: проверка сессии в каждом запросе, вход в два шага (пароль, затем код 2FA), приглашения, аккаунт, админка.

Без входа открыты только: /login, /invite/<токен>, /reset/<токен>, их запросы /auth/... и файлы /static/auth/.
Всё остальное (страницы, каждый /api/..., потоковые ответы, файлы) требует полной сессии; иначе 401 без данных.
ID пользователя, роль и признак «2FA пройдена» берутся только из серверной сессии.
"""
import hmac
import json
import os
import time
from urllib.parse import quote, urlsplit

from flask import Blueprint, abort, g, jsonify, make_response, redirect, render_template, request

from services import attribution

from . import passkey, store

bp = Blueprint("auth", __name__)

PUBLIC_URL = os.getenv("AUTH_PUBLIC_URL", "").rstrip("/")           # https://your-domain.example на сервере; пусто на своём компьютере
SECURE = PUBLIC_URL.startswith("https://")
COOKIE = "__Host-session" if SECURE else "aichat_session"
ALLOWED_HOSTS = {x.strip().lower() for x in os.getenv("AUTH_ALLOWED_HOSTS", "").split(",") if x.strip()}
if PUBLIC_URL:
    ALLOWED_HOSTS.add(urlsplit(PUBLIC_URL).netloc.lower())
if not ALLOWED_HOSTS:                                                   # свой компьютер: только локальные адреса
    _port = os.getenv("AICHAT_PORT", "") or str(__import__("config").PORT)
    ALLOWED_HOSTS = {f"127.0.0.1:{_port}", f"localhost:{_port}", "127.0.0.1", "localhost"}

OPEN_PATHS = ("/login", "/auth/", "/static/auth/", "/favicon.ico", "/static/tg/", "/static/common/")
OPEN_PREFIX = ("/invite/", "/reset/")
ADMIN_API = ("/api/admin/", "/api/settings", "/api/update/", "/api/backup", "/api/files", "/api/file", "/api/usage/reset",
             "/api/usage/history/clear", "/api/openrouter/", "/api/telegram/", "/api/cache/import", "/api/cache/export",
             "/api/review/",
             # Меняют общую базу знаний или кэш для всех операторов разом, а не только свою запись:
             "/api/cache/clear", "/api/feedback/rule", "/api/rules/audit/apply", "/api/training/accept")


def _ip():
    return request.remote_addr or ""


def _ua():
    return (request.headers.get("User-Agent") or "")[:200]


def _deny(status=401, message="Нужен вход."):
    if request.path.startswith("/api/") or request.path.startswith("/auth/") or request.method != "GET":
        return jsonify({"error": message, "login": status == 401}), status
    return redirect("/login")


def _set_cookie(resp, sid):
    resp.set_cookie(COOKIE, sid, httponly=True, secure=SECURE, samesite="Strict", path="/", max_age=store.ABSOLUTE_SECONDS)
    return resp


def _clear_cookie(resp):
    resp.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True, samesite="Strict")
    return resp


def current():
    return getattr(g, "auth", None)


def is_admin():
    a = current()
    return bool(a and a.get("role") == "admin")


def _same_origin():
    """Запрос, меняющий данные, должен прийти с нашего же сайта (Origin или Referer)."""
    origin = request.headers.get("Origin") or ""
    if not origin:
        ref = request.headers.get("Referer") or ""
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(ref)) if ref else ""
    if not origin:
        return False
    return urlsplit(origin).netloc.lower() in ALLOWED_HOSTS


_hits = {}                       # IP -> время последних запросов к /auth/ (в памяти)
AUTH_RATE = 20                   # не больше 20 попыток входа в 10 минут с одного IP


def _rate_limited():
    now = time.time()
    ip = _ip()
    q = [t for t in _hits.get(ip, []) if now - t < 600]
    q.append(now)
    _hits[ip] = q[-100:]
    if len(_hits) > 5000:
        for k in list(_hits)[:2500]:
            _hits.pop(k, None)
    return len(q) > AUTH_RATE


def _alert(text):
    """Оповещение администратору в Telegram (если бот запущен). Пароли и коды сюда не попадают."""
    store.log_event("alert", False, None, "", _ip(), _ua(), text[:300])
    def go():
        try:
            from bot.core import allowed_ids, rt
            from bot.tg_api import send
            if rt.token:
                for uid in allowed_ids():
                    send(uid, "🔐 AI-Chat: " + text)
        except Exception:
            pass
    import threading
    threading.Thread(target=go, daemon=True).start()


def guard():
    """before_request: всё, что не разрешено явно, запрещено."""
    if not attribution.ok():                                            # без подписи автора (LICENSE, раздел 2) сайт не работает
        if request.path.startswith("/api/") or request.path.startswith("/auth/"):
            return jsonify({"error": "Удалена подпись автора by 1kdev, которую требует лицензия. Верните её."}), 503
        return make_response(attribution.PAGE, 503)
    if request.environ.get("aichat.internal") == "telegram":           # внутренний вызов Telegram-бота (метку нельзя передать по HTTP)
        g.auth = {"user_id": 0, "username": "telegram-bot", "role": "admin", "internal": True}
        return None
    host = (request.host or "").lower()
    if host not in ALLOWED_HOSTS:
        abort(400)
    path = request.path
    if "//" in path or "\\" in path or "/../" in path + "/" or "\x00" in path:
        abort(400)
    tg_sid = request.headers.get("X-TG-Session", "")                  # мини-приложение Telegram шлёт сессию заголовком, cookie ему не нужна
    sess = store.load_session(tg_sid) if tg_sid else store.load_session(request.cookies.get(COOKIE, ""))
    g.session = sess
    public = path in ("/login", "/favicon.ico", "/tg", "/tg/auth") or path.startswith(OPEN_PATHS[1:]) or path.startswith(OPEN_PREFIX)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin():
        return _deny(403, "Запрос с чужого сайта отклонён.")
    if public:
        if request.method == "POST" and (path.startswith("/auth/") or path == "/tg/auth") and path != "/auth/logout" and _rate_limited():
            store.log_event("rate_limit", False, None, "", _ip(), _ua(), path)
            if len(_hits.get(_ip(), [])) == AUTH_RATE + 1:
                _alert(f"Много попыток входа с IP {_ip()}: больше {AUTH_RATE} за 10 минут, запросы с него временно отклоняются.")
            return jsonify({"error": "Слишком много попыток. Подождите 10 минут."}), 429
        return None
    if not sess or sess["stage"] != "full" or sess.get("locked"):
        return _deny()
    if (sess.get("data") or {}).get("via") == "tg" and not _tg_id_allowed((sess["data"] or {}).get("tg")):
        # Сессия мини-приложения живёт долго: если ID убрали из TELEGRAM_ALLOWED_IDS, она должна умереть сразу.
        store.delete_session(sess["key"])
        return _deny()
    g.auth = {"user_id": sess["user_id"], "username": sess["username"], "role": sess["role"], "key": sess["key"], "csrf": sess["csrf"]}
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        token = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(token, sess["csrf"]):
            return _deny(403, "Сессия устарела. Обновите страницу.")
    if path.startswith(ADMIN_API) and sess["role"] != "admin":
        store.log_event("forbidden", False, sess["user_id"], sess["username"], _ip(), _ua(), path)
        return _deny(403, "Это доступно только администратору.")
    return None


def headers(resp):
    """after_request: заголовки безопасности и запрет кэширования закрытых данных."""
    tg_page = request.path == "/tg"                       # мини-приложение: Telegram Web показывает его во фрейме web.telegram.org
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                                               "connect-src 'self'; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
                                               + ("frame-ancestors https://web.telegram.org" if tg_page else "frame-ancestors 'none'"))
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if not tg_page:
        resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    if not tg_page:
        resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if SECURE:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if not request.path.startswith("/static/") or request.path.startswith("/static/auth/"):
        resp.headers["Cache-Control"] = "no-store"
    resp.headers.pop("Access-Control-Allow-Origin", None)
    return resp


# ---------- страницы без входа ----------

def _login_next():
    n = request.args.get("next", "")
    return "/"


@bp.get("/login")
def login_page():
    s = getattr(g, "session", None)
    if s and s["stage"] == "full":
        if not s.get("locked"):
            return redirect(_login_next())
        return render_template("login.html", page="lock", who=s["username"], has_pk=bool(store.passkeys(s["user_id"])))      # сессия жива, но закрыта по бездействию: нужен только код
    if not store.count_admins() and _local_first_run():
        # первый запуск на своём компьютере: сразу форма создания администратора, ссылку из консоли искать не нужно
        token = store.create_token("invite", role="admin", note="первый администратор (локальный запуск)")
        return redirect("/invite/" + token)
    return render_template("login.html", page="login", no_users=not store.count_admins())


def _local_first_run():
    """Сайт открыт на этом же компьютере (не на сервере за прокси): администратора можно создать прямо в браузере.
    На сервере (AUTH_PUBLIC_URL или AUTH_BEHIND_PROXY) первый администратор создаётся только по ссылке из консоли."""
    if PUBLIC_URL or os.getenv("AUTH_BEHIND_PROXY", "") == "1":
        return False
    return (request.remote_addr or "") in ("127.0.0.1", "::1")


# ---------- мини-приложение Telegram ----------
# Вход без пароля: Telegram подписывает данные пользователя токеном нашего бота (initData). Подпись проверяется здесь,
# пускаются только ID из TELEGRAM_ALLOWED_IDS. Сессия передаётся заголовком X-TG-Session (во фрейме Telegram Web cookie не работают).
# Кому из пользователей сайта соответствует Telegram ID: TELEGRAM_WEBAPP_USERS=ID:логин,ID:логин в .env. Без записи вход закрыт.

def _bot_token():
    try:
        from bot.core import rt
        if rt.token:
            return rt.token
    except Exception:
        pass
    return os.getenv("TELEGRAM_BOT_TOKEN", "")


def tg_verify(init_data, token, max_age=3600):
    """Данные пользователя Telegram, если подпись верна и данные не старше часа. Иначе None.
    У initData нет одноразового номера, поэтому короткое окно — единственное ограничение повторного использования."""
    import hashlib
    from urllib.parse import parse_qsl
    if not init_data or not token or len(init_data) > 4096:
        return None
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    got = fields.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    if not got or not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), got):
        return None
    try:
        if time.time() - int(fields.get("auth_date", "0")) > max_age:
            return None
        user = json.loads(fields.get("user") or "{}")
        return user if isinstance(user.get("id"), int) else None
    except (ValueError, TypeError):
        return None


def static_ver(base="1"):
    """Метка для ?v= у скриптов и стилей: меняется при каждой выкладке, телефон не держит старые файлы."""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
    newest = 0
    for sub in ("app", "common", "tg", "auth"):
        try:
            for name in os.listdir(os.path.join(root, sub)):
                newest = max(newest, int(os.path.getmtime(os.path.join(root, sub, name))))
        except OSError:
            pass
    return f"{base}.{newest}"


def _tg_id_allowed(tg_id):
    """Telegram ID есть в списке разрешённых (TELEGRAM_ALLOWED_IDS). Любая ошибка или пустой список — отказ."""
    try:
        from bot.core import allowed_ids
        return isinstance(tg_id, int) and tg_id in allowed_ids()
    except Exception:
        return False


def _tg_site_user(tg_id):
    """Пользователь сайта для этого Telegram ID. Без явной записи в TELEGRAM_WEBAPP_USERS — никто: раньше ID без
    записи получал права первого администратора, то есть вход без пароля и 2FA для любого разрешённого ID."""
    for pair in os.getenv("TELEGRAM_WEBAPP_USERS", "").replace(" ", "").split(","):
        if ":" in pair and pair.split(":", 1)[0] == str(tg_id):
            return store.get_user(username=store.normalize_username(pair.split(":", 1)[1]))
    return None


@bp.get("/tg")
def tg_page():
    return render_template("tg.html", ver=static_ver())


@bp.post("/tg/auth")
def tg_auth():
    ip_key = "ip:" + _ip()
    wait = store.throttle_wait(ip_key)
    if wait > 0:
        return jsonify({"error": _wait_msg(wait)}), 429
    tg_user = tg_verify(_str(_body(), "initData", 4096), _bot_token())
    if not tg_user or not _tg_id_allowed(tg_user["id"]):
        store.throttle_fail(ip_key)
        store.log_event("tg_login", False, None, str((tg_user or {}).get("id", "")), _ip(), _ua(), "bad signature" if not tg_user else "id not allowed")
        if tg_user:
            _alert(f"Попытка открыть мини-приложение с чужого Telegram ID {tg_user['id']} (@{tg_user.get('username', '')}).")
        return jsonify({"error": "Нет доступа. Откройте приложение через бота со своего аккаунта." if tg_user else "Подпись Telegram не прошла проверку. Закройте и откройте приложение заново."}), 403
    user = _tg_site_user(tg_user["id"])
    if not user or not user["active"] or user["blocked"]:
        return jsonify({"error": "Аккаунт на сайте не найден или заблокирован."}), 403
    store.throttle_ok(ip_key)
    store.delete_tg_sessions(user["id"])
    sid = store.create_session(user["id"], "full", _ip(), _ua(), {"via": "tg", "tg": tg_user["id"]})
    sess = store.load_session(sid)
    store.log_event("tg_login", True, user["id"], user["username"], _ip(), _ua(), "telegram " + str(tg_user["id"]))
    return jsonify({"session": sid, "csrf": sess["csrf"], "user": user["username"], "role": user["role"],
                    "name": tg_user.get("first_name", "")})


@bp.get("/invite/<token>")
def invite_page(token):
    return render_template("login.html", page="invite", valid=bool((store.peek_token(token) or {}).get("kind") == "invite"))


@bp.get("/reset/<token>")
def reset_page(token):
    return render_template("login.html", page="reset", valid=bool((store.peek_token(token) or {}).get("kind") == "reset"))


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _str(data, key, limit=200):
    v = data.get(key)
    return v[:limit] if isinstance(v, str) else ""


def _wait_msg(sec):
    return f"Слишком много попыток. Подождите {int(sec) + 1} с."


@bp.post("/auth/login")
def auth_login():
    data = _body()
    username, password = store.normalize_username(_str(data, "username", 64)), _str(data, "password", 200)
    ip_key = "ip:" + _ip()
    wait = store.throttle_wait(ip_key)
    user = store.get_user(username=username) if username else None
    if user:
        wait = max(wait, user["next_try"] - time.time())
    if wait > 0:
        store.log_event("login", False, user["id"] if user else None, username, _ip(), _ua(), "throttled")
        return jsonify({"error": _wait_msg(wait)}), 429
    ok = store.check_password(user, password) and user["active"] and not user["blocked"] and user["fails"] < store.HARD_LOCK and user["totp_enc"]
    if not ok:
        store.throttle_fail(ip_key)
        if user:
            with store.tx() as con:
                fails = user["fails"] + 1
                con.execute("UPDATE users SET fails=?, next_try=? WHERE id=?", (fails, time.time() + store.delay_for(fails), user["id"]))
            if fails in (store.SOFT_LOCK, store.HARD_LOCK):
                _alert(f"Подбор пароля к аккаунту {user['username']}: {fails} неудач подряд, последняя с IP {_ip()}. "
                       + ("Вход заблокирован на час." if fails == store.SOFT_LOCK else "Вход заблокирован до сброса: python manage.py reset " + user["username"]))
        store.log_event("login", False, user["id"] if user else None, username, _ip(), _ua(), "bad password or account")
        return jsonify({"error": "Неверный логин или пароль."}), 401
    sid = store.create_session(user["id"], "pending", _ip(), _ua(), {"attempts": 0})
    store.log_event("password_ok", True, user["id"], username, _ip(), _ua())
    return _set_cookie(jsonify({"next": "code"}), sid)


def _check_second_factor(user_id, code):
    """Проверка кода 2FA или резервного кода. Возвращает (верно, по резервному коду). Неудачи учитываются в аккаунте."""
    with store.tx() as con:
        user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        step = store.totp_step_ok(store.decrypt_totp(user["id"], user["totp_enc"]), code, user["totp_last"])
        used_backup = False
        if step:
            con.execute("UPDATE users SET totp_last=?, fails=0, code_fails=0, next_try=0 WHERE id=?", (step, user["id"]))
        elif store.use_backup_code(con, user, code):
            used_backup = True
            con.execute("UPDATE users SET fails=0, code_fails=0, next_try=0 WHERE id=?", (user["id"],))
        else:
            code_fails = user["code_fails"] + 1
            con.execute("UPDATE users SET code_fails=?, fails=fails+1, next_try=? WHERE id=?", (code_fails, time.time() + store.delay_for(code_fails), user["id"]))
    return bool(step or used_backup), used_backup


@bp.post("/auth/code")
def auth_code():
    s = getattr(g, "session", None)
    if not s or s["stage"] != "pending":
        return jsonify({"error": "Начните вход заново.", "restart": True}), 401
    user = store.get_user(s["user_id"])
    code = _str(_body(), "code", 40).strip()
    wait = max(store.throttle_wait("ip:" + _ip()), user["next_try"] - time.time())
    if wait > 0:
        return jsonify({"error": _wait_msg(wait)}), 429
    good, used_backup = _check_second_factor(s["user_id"], code)
    if not good:
        store.throttle_fail("ip:" + _ip())
        attempts = s["data"].get("attempts", 0) + 1
        store.log_event("code", False, user["id"], user["username"], _ip(), _ua())
        if attempts >= store.CODE_ATTEMPTS:
            store.delete_session(s["key"])
            return _clear_cookie(make_response(jsonify({"error": "Слишком много неверных кодов. Войдите заново.", "restart": True}), 401))
        store.update_session_data(s["key"], {"attempts": attempts})
        return jsonify({"error": "Неверный код."}), 401
    store.delete_session(s["key"])                                          # новый ID сессии после входа
    store.throttle_ok("ip:" + _ip())
    sid = store.create_session(user["id"], "full", _ip(), _ua())
    left = len(json.loads(store.get_user(user["id"])["backup"]))
    store.log_event("login", True, user["id"], user["username"], _ip(), _ua(), "backup code" if used_backup else "totp")
    return _set_cookie(jsonify({"ok": True, "backup_left": left if used_backup else None}), sid)


@bp.post("/auth/unlock")
def auth_unlock():
    """Сессия закрыта после 10 минут бездействия: открывается кодом 2FA, пароль не нужен. 5 неверных кодов: вход заново с паролем."""
    s = getattr(g, "session", None)
    if not s or s["stage"] != "full" or not s.get("locked"):
        return jsonify({"error": "Нужен полный вход.", "restart": True}), 401
    user = store.get_user(s["user_id"])
    code = _str(_body(), "code", 40).strip()
    wait = max(store.throttle_wait("ip:" + _ip()), user["next_try"] - time.time())
    if wait > 0:
        return jsonify({"error": _wait_msg(wait)}), 429
    good, used_backup = _check_second_factor(s["user_id"], code)
    if not good:
        store.throttle_fail("ip:" + _ip())
        attempts = s["data"].get("unlock_attempts", 0) + 1
        store.log_event("unlock", False, user["id"], user["username"], _ip(), _ua())
        if attempts >= store.CODE_ATTEMPTS:
            store.delete_session(s["key"])
            return _clear_cookie(make_response(jsonify({"error": "Слишком много неверных кодов. Войдите заново.", "restart": True}), 401))
        store.update_session_data(s["key"], dict(s["data"], unlock_attempts=attempts))
        return jsonify({"error": "Неверный код."}), 401
    store.throttle_ok("ip:" + _ip())
    store.update_session_data(s["key"], dict(s["data"], unlock_attempts=0))
    store.unlock_session(s["key"])
    left = len(json.loads(store.get_user(user["id"])["backup"]))
    store.log_event("unlock", True, user["id"], user["username"], _ip(), _ua(), "backup code" if used_backup else "totp")
    return jsonify({"ok": True, "backup_left": left if used_backup else None})


@bp.post("/auth/logout")
def auth_logout():
    s = getattr(g, "session", None)
    if s:
        store.delete_session(s["key"])
        store.log_event("logout", True, s["user_id"], s["username"], _ip(), _ua())
    return _clear_cookie(jsonify({"ok": True}))


def _setup_start(token_row, user_id, username):
    """Создаёт секрет 2FA (ещё не включён) и временную сессию настройки. Возвращает ответ с QR."""
    secret = store.new_totp_secret()
    sid = store.create_session(user_id, "setup", _ip(), _ua(), {"secret_enc": store.encrypt_totp(user_id, secret), "token": token_row["th"]})
    uri = store.totp_uri(secret, username)
    return _set_cookie(jsonify({"qr": store.qr_svg_data(uri), "secret": secret, "next": "confirm"}), sid)


@bp.post("/auth/invite")
def auth_invite():
    """Шаг 1 приглашения: логин и пароль. Аккаунт создаётся неактивным, пока не подтверждена 2FA."""
    data = _body()
    token = _str(data, "token", 100)
    wait = store.throttle_wait("ip:" + _ip())
    if wait > 0:
        return jsonify({"error": _wait_msg(wait)}), 429
    row = store.peek_token(token)
    if not row or row["kind"] != "invite":
        store.throttle_fail("ip:" + _ip())
        return jsonify({"error": "Приглашение недействительно или уже использовано."}), 400
    username = store.normalize_username(_str(data, "username", 64))
    password = _str(data, "password", 200)
    if not username:
        return jsonify({"error": "Логин: 3–32 символа, латиница, цифры, точка, дефис, подчёркивание."}), 400
    problem = store.password_problem(password, username)
    if problem:
        return jsonify({"error": problem}), 400
    with store.tx() as con:
        fresh = con.execute("SELECT * FROM tokens WHERE th=?", (row["th"],)).fetchone()
        if fresh["used"] or fresh["expires"] < time.time():
            return jsonify({"error": "Приглашение недействительно или уже использовано."}), 400
        if fresh["user_id"]:                                    # приглашение уже начали: продолжить может только тот же логин
            prev = con.execute("SELECT * FROM users WHERE id=?", (fresh["user_id"],)).fetchone()
            if not prev or prev["username"].lower() != username or prev["active"]:
                return jsonify({"error": "Приглашение уже используется."}), 400
            user_id = prev["id"]
        else:
            if con.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                return jsonify({"error": "Такой логин уже занят."}), 400
            user_id = con.execute("INSERT INTO users (username, role, created) VALUES (?,?,?)", (username, fresh["role"], int(time.time()))).lastrowid
            con.execute("UPDATE tokens SET user_id=? WHERE th=?", (user_id, row["th"]))
        con.execute("UPDATE users SET pw_hash=?, pw_changed=? WHERE id=?", (store.hash_password(user_id, password), int(time.time()), user_id))
    store.log_event("invite_start", True, user_id, username, _ip(), _ua())
    return _setup_start(row, user_id, username)


@bp.post("/auth/reset")
def auth_reset():
    """Ссылка сброса 2FA от администратора: пароль подтверждает личность, дальше новая настройка 2FA."""
    data = _body()
    row = store.peek_token(_str(data, "token", 100))
    if store.throttle_wait("ip:" + _ip()) > 0:
        return jsonify({"error": "Слишком много попыток, подождите."}), 429
    if not row or row["kind"] != "reset":
        store.throttle_fail("ip:" + _ip())
        return jsonify({"error": "Ссылка недействительна или уже использована."}), 400
    user = store.get_user(row["user_id"])
    new_password = _str(data, "new_password", 200)
    if new_password:                                       # сброс пароля: новый пароль задаёт сам пользователь
        problem = store.password_problem(new_password, user["username"])
        if problem:
            return jsonify({"error": problem}), 400
        with store.tx() as con:
            con.execute("UPDATE users SET pw_hash=?, pw_changed=?, fails=0, next_try=0 WHERE id=?", (store.hash_password(user["id"], new_password), int(time.time()), user["id"]))
    elif not store.check_password(user, _str(data, "password", 200)):
        store.throttle_fail("ip:" + _ip())
        store.log_event("reset_2fa", False, user["id"], user["username"], _ip(), _ua(), "bad password")
        return jsonify({"error": "Неверный пароль."}), 401
    store.delete_user_sessions(user["id"])
    return _setup_start(row, user["id"], user["username"])


@bp.post("/auth/confirm")
def auth_confirm():
    """Шаг 2: первый верный код включает 2FA, приглашение/ссылка гасится, выдаются 10 резервных кодов, создаётся сессия."""
    s = getattr(g, "session", None)
    if not s or s["stage"] != "setup":
        return jsonify({"error": "Начните заново по ссылке.", "restart": True}), 401
    code = _str(_body(), "code", 20)
    secret = store.decrypt_totp(s["user_id"], s["data"]["secret_enc"])
    step = store.totp_step_ok(secret, code, 0)
    if not step:
        attempts = s["data"].get("attempts", 0) + 1
        if attempts >= store.CODE_ATTEMPTS:
            store.delete_session(s["key"])
            return jsonify({"error": "Слишком много неверных кодов. Откройте ссылку заново.", "restart": True}), 401
        store.update_session_data(s["key"], dict(s["data"], attempts=attempts))
        return jsonify({"error": "Код не подошёл. Проверьте время на телефоне и введите новый код."}), 401
    codes, hashes = store.new_backup_codes()
    with store.tx() as con:
        tok = con.execute("SELECT * FROM tokens WHERE th=?", (s["data"]["token"],)).fetchone()
        if not tok or tok["used"] or tok["expires"] < time.time():
            return jsonify({"error": "Ссылка уже использована.", "restart": True}), 400
        con.execute("UPDATE tokens SET used=? WHERE th=?", (int(time.time()), tok["th"]))
        con.execute("UPDATE users SET totp_enc=?, totp_last=?, backup=?, active=1, fails=0, code_fails=0, next_try=0 WHERE id=?",
                    (store.encrypt_totp(s["user_id"], secret), step, json.dumps(hashes), s["user_id"]))
    store.delete_user_sessions(s["user_id"])
    sid = store.create_session(s["user_id"], "full", _ip(), _ua())
    store.log_event("2fa_enabled", True, s["user_id"], s["username"], _ip(), _ua(), tok["kind"])
    return _set_cookie(jsonify({"ok": True, "backup_codes": codes}), sid)


# ---------- аккаунт (нужна полная сессия) ----------

def _reauth(user, data):
    """Повторное подтверждение: текущий пароль и код 2FA (или резервный код)."""
    if store.throttle_wait("acct:" + str(user["id"])) > 0:
        return "Слишком много попыток, подождите."
    if not store.check_password(user, _str(data, "current_password", 200)):
        store.throttle_fail("acct:" + str(user["id"]))
        return "Неверный текущий пароль."
    code = _str(data, "code", 40)
    with store.tx() as con:
        fresh = con.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        step = store.totp_step_ok(store.decrypt_totp(fresh["id"], fresh["totp_enc"]), code, fresh["totp_last"])
        if step:
            con.execute("UPDATE users SET totp_last=? WHERE id=?", (step, fresh["id"]))
        elif store.use_backup_code(con, fresh, code):
            step = 1
    if not step:
        store.throttle_fail("acct:" + str(user["id"]))
        return "Неверный код 2FA."
    store.throttle_ok("acct:" + str(user["id"]))
    return ""


def _me():
    a = current()
    return store.get_user(a["user_id"]) if a and not a.get("internal") else None


@bp.get("/api/account")
def account():
    user = _me()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    key = current()["key"]
    sessions = [{"id": x["sid"][:16], "current": x["sid"] == key, "created": x["created"], "seen": x["seen"], "ip": x["ip"], "ua": x["ua"][:120]}
                for x in store.user_sessions(user["id"])]
    with store._lock:
        rows = store.db().execute("SELECT t,event,ok,ip,ua FROM log WHERE user_id=? ORDER BY id DESC LIMIT 30", (user["id"],)).fetchall()
    return jsonify({"username": user["username"], "role": user["role"], "backup_left": len(json.loads(user["backup"])),
                    "sessions": sessions, "log": [dict(r) for r in rows], "csrf": current()["csrf"]})


@bp.post("/api/account/password")
def account_password():
    user, data = _me(), _body()
    new = _str(data, "new_password", 200)
    problem = store.password_problem(new, user["username"])
    if problem:
        return jsonify({"error": problem}), 400
    err = _reauth(user, data)
    if err:
        store.log_event("password_change", False, user["id"], user["username"], _ip(), _ua(), err)
        return jsonify({"error": err}), 403
    with store.tx() as con:
        con.execute("UPDATE users SET pw_hash=?, pw_changed=? WHERE id=?", (store.hash_password(user["id"], new), int(time.time()), user["id"]))
    store.delete_user_sessions(user["id"])                       # завершает все сессии, текущая получает новый ID
    sid = store.create_session(user["id"], "full", _ip(), _ua())
    store.log_event("password_change", True, user["id"], user["username"], _ip(), _ua())
    fresh = store.load_session(sid)
    return _set_cookie(jsonify({"ok": True, "csrf": fresh["csrf"] if fresh else ""}), sid)


@bp.post("/api/account/username")
def account_username():
    user, data = _me(), _body()
    new = store.normalize_username(_str(data, "new_username", 64))
    if not new:
        return jsonify({"error": "Логин: 3–32 символа, латиница, цифры, точка, дефис, подчёркивание."}), 400
    other = store.get_user(username=new)
    if other and other["id"] != user["id"]:
        return jsonify({"error": "Такой логин уже занят."}), 400
    err = _reauth(user, data)
    if err:
        store.log_event("username_change", False, user["id"], user["username"], _ip(), _ua(), err)
        return jsonify({"error": err}), 403
    try:
        with store.tx() as con:
            con.execute("UPDATE users SET username=? WHERE id=?", (new, user["id"]))
    except Exception:
        return jsonify({"error": "Такой логин уже занят."}), 400
    store.log_event("username_change", True, user["id"], new, _ip(), _ua(), "from " + user["username"])
    return jsonify({"ok": True, "username": new})


@bp.post("/api/account/backup-codes")
def account_backup():
    user, data = _me(), _body()
    err = _reauth(user, data)
    if err:
        return jsonify({"error": err}), 403
    codes, hashes = store.new_backup_codes()
    with store.tx() as con:
        con.execute("UPDATE users SET backup=? WHERE id=?", (json.dumps(hashes), user["id"]))
    store.log_event("backup_codes", True, user["id"], user["username"], _ip(), _ua())
    return jsonify({"backup_codes": codes})


@bp.post("/api/account/sessions/close")
def account_close_session():
    user = _me()
    target = _str(_body(), "id", 40)
    closed = 0
    for x in store.user_sessions(user["id"]):                    # только свои сессии: чужой ID просто не найдётся
        if (target == "others" and x["sid"] != current()["key"]) or (target and x["sid"].startswith(target) and len(target) >= 16):
            store.delete_session(x["sid"])
            closed += 1
    store.log_event("sessions_close", True, user["id"], user["username"], _ip(), _ua(), str(closed))
    return jsonify({"closed": closed})


# ---------- журналы порциями ----------

def _log_page(user_id=None):
    """25 записей журнала старше ?before=ID (без него: самые новые). Для своего журнала только свои записи."""
    try:
        before = int(request.args.get("before", "0") or 0)
    except ValueError:
        before = 0
    q, args = "SELECT id,t,username,event,ok,ip,ua,detail FROM log WHERE 1=1", []
    if user_id is not None:
        q += " AND user_id=?"; args.append(user_id)
    if before > 0:
        q += " AND id<?"; args.append(before)
    q += " ORDER BY id DESC LIMIT 26"
    with store._lock:
        rows = [dict(r) for r in store.db().execute(q, args).fetchall()]
    return jsonify({"log": rows[:25], "more": len(rows) > 25})


@bp.get("/api/account/log")
def account_log():
    user = _me()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    return _log_page(user["id"])


@bp.get("/api/admin/log")
def admin_log():
    return _log_page()


# ---------- удаление аккаунта ----------

def _delete_user(user_id):
    with store.tx() as con:
        con.execute("DELETE FROM tokens WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM passkeys WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM users WHERE id=?", (user_id,))


@bp.post("/api/account/delete")
def account_delete():
    """Пользователь удаляет свой аккаунт сам: пароль и код 2FA. Администратора так удалить нельзя."""
    user, data = _me(), _body()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    if user["role"] == "admin":
        return jsonify({"error": "Аккаунт администратора удалить нельзя."}), 400
    err = _reauth(user, data)
    if err:
        store.log_event("account_delete", False, user["id"], user["username"], _ip(), _ua(), err)
        return jsonify({"error": err}), 403
    store.log_event("account_delete", True, user["id"], user["username"], _ip(), _ua())
    _delete_user(user["id"])
    _alert(f"Пользователь {user['username']} удалил свой аккаунт (IP {_ip()}).")
    return _clear_cookie(jsonify({"ok": True}))


# ---------- ключи доступа (passkey: Face ID / Touch ID) ----------

def _rp():
    """ID сайта для ключей и точный адрес, с которого браузер их предъявляет. Хост уже проверен в guard()."""
    host = (request.host or "").lower()
    return host.split(":")[0], ("https://" if SECURE else "http://") + host


def _pk_name():
    ua = _ua()
    for needle, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Macintosh", "Mac"), ("Windows", "Windows"), ("Linux", "Linux")):
        if needle in ua:
            browser = "Chrome" if "Chrome/" in ua and "Edg/" not in ua else "Safari" if "Safari/" in ua else ""
            return name + (" · " + browser if browser else "")
    return "Ключ"


@bp.get("/api/account/passkeys")
def account_passkeys():
    user = _me()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    return jsonify({"passkeys": [{"id": p["id"], "name": p["name"], "created": p["created"], "last_used": p["last_used"]} for p in store.passkeys(user["id"])]})


@bp.post("/api/account/passkeys/begin")
def account_passkey_begin():
    """Добавить ключ: подтверждение кодом 2FA (сессию могли угнать, а ключ дал бы вечный вход)."""
    user, data = _me(), _body()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    if store.throttle_wait("acct:" + str(user["id"])) > 0:
        return jsonify({"error": "Слишком много попыток, подождите."}), 429
    good, _ = _check_second_factor(user["id"], _str(data, "code", 40).strip())
    if not good:
        store.throttle_fail("acct:" + str(user["id"]))
        store.log_event("passkey_add", False, user["id"], user["username"], _ip(), _ua(), "bad code")
        return jsonify({"error": "Неверный код 2FA."}), 403
    store.throttle_ok("acct:" + str(user["id"]))
    rp_id, _ = _rp()
    ticket, challenge = passkey.new_challenge("reg", user["id"])
    opts = passkey.registration_options(rp_id, "AI-Support", user["id"], user["username"], challenge,
                                        [p["cred_id"] for p in store.passkeys(user["id"])])
    return jsonify({"ticket": ticket, "options": opts})


@bp.post("/api/account/passkeys/finish")
def account_passkey_finish():
    user, data = _me(), _body()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    rp_id, origin = _rp()
    try:
        challenge = passkey.take_challenge(_str(data, "ticket", 64), "reg", user["id"])
        cred_id, der, alg, count = passkey.verify_registration(data.get("credential"), challenge, origin, rp_id)
    except passkey.PasskeyError as e:
        store.log_event("passkey_add", False, user["id"], user["username"], _ip(), _ua(), str(e)[:100])
        return jsonify({"error": "Ключ не добавлен: " + str(e)}), 400
    if store.passkey_by_cred(cred_id):
        return jsonify({"error": "Этот ключ уже добавлен."}), 400
    if len(store.passkeys(user["id"])) >= 10:
        return jsonify({"error": "Не больше 10 ключей. Удалите ненужный."}), 400
    store.add_passkey(user["id"], cred_id, der, alg, count, _str(data, "name", 60).strip() or _pk_name())
    store.log_event("passkey_add", True, user["id"], user["username"], _ip(), _ua())
    _alert(f"К аккаунту {user['username']} добавлен ключ входа (Face ID / Touch ID) с IP {_ip()}.")
    return account_passkeys()


@bp.post("/api/account/passkeys/<int:row_id>/delete")
def account_passkey_delete(row_id):
    user = _me()
    if not user:
        return jsonify({"error": "Нет аккаунта."}), 403
    n = store.delete_passkey(user["id"], row_id)
    store.log_event("passkey_delete", bool(n), user["id"], user["username"], _ip(), _ua(), str(row_id))
    return account_passkeys()


@bp.post("/auth/passkey/begin")
def auth_passkey_begin():
    """Вход или разблокировка по ключу: браузер сам предложит ключи этого сайта (Face ID / Touch ID)."""
    if store.throttle_wait("ip:" + _ip()) > 0:
        return jsonify({"error": "Слишком много попыток, подождите."}), 429
    rp_id, _ = _rp()
    s = getattr(g, "session", None)
    locked = bool(s and s["stage"] == "full" and s.get("locked"))
    pending = bool(s and s["stage"] == "pending")                 # пароль уже введён: ключ вместо кода 2FA, только ключи этого аккаунта
    bound = locked or pending
    ticket, challenge = passkey.new_challenge("unlock" if locked else "login", s["user_id"] if bound else None)
    allow = [p["cred_id"] for p in store.passkeys(s["user_id"])] if bound else None
    if bound and not allow:
        return jsonify({"error": "У этого аккаунта ещё нет ключей входа. Введите код и добавьте ключ в настройках (Аккаунт)."}), 400
    return jsonify({"ticket": ticket, "options": passkey.login_options(rp_id, challenge, allow)})


@bp.post("/auth/passkey/finish")
def auth_passkey_finish():
    data = _body()
    cred = data.get("credential")
    rp_id, origin = _rp()
    s = getattr(g, "session", None)
    locked = bool(s and s["stage"] == "full" and s.get("locked"))
    bound = locked or bool(s and s["stage"] == "pending")
    if store.throttle_wait("ip:" + _ip()) > 0:
        return jsonify({"error": "Слишком много попыток, подождите."}), 429
    row = store.passkey_by_cred(cred.get("id")) if isinstance(cred, dict) and isinstance(cred.get("id"), str) else None
    try:
        challenge = passkey.take_challenge(_str(data, "ticket", 64), "unlock" if locked else "login", s["user_id"] if bound else None)
        if not row:
            raise passkey.PasskeyError("Этот ключ не привязан ни к одному аккаунту. Войдите паролем и добавьте ключ в настройках.")
        if bound and row["user_id"] != s["user_id"]:
            raise passkey.PasskeyError("Это ключ другого аккаунта.")
        resp = cred.get("response")
        handle = resp.get("userHandle") if isinstance(resp, dict) else None
        if handle and passkey.unb64u(handle) != passkey.user_handle(row["user_id"]):
            raise passkey.PasskeyError("Ключ не совпал с аккаунтом.")
        count = passkey.verify_login(cred, challenge, origin, rp_id, row["pubkey"], row["alg"], row["sign_count"])
    except passkey.PasskeyError as e:
        store.throttle_fail("ip:" + _ip())
        store.log_event("passkey_login", False, row["user_id"] if row else None, "", _ip(), _ua(), str(e)[:100])
        return jsonify({"error": str(e)}), 401
    user = store.get_user(row["user_id"])
    # user["fails"] не проверяется: подпись ключа уже проверена выше, а fails считает неудачные ПАРОЛИ, которые
    # удалённый аноним может набить любому логину и тем самым запереть владельца ключа. Успешный вход обнуляет fails ниже.
    if not user or not user["active"] or user["blocked"]:
        store.log_event("passkey_login", False, row["user_id"], user["username"] if user else "", _ip(), _ua(), "account disabled")
        return jsonify({"error": "Вход для этого аккаунта закрыт."}), 403
    store.touch_passkey(row["id"], count)
    store.throttle_ok("ip:" + _ip())
    with store.tx() as con:
        con.execute("UPDATE users SET fails=0, code_fails=0, next_try=0 WHERE id=?", (user["id"],))
    if locked:
        store.unlock_session(s["key"])
        store.log_event("unlock", True, user["id"], user["username"], _ip(), _ua(), "passkey")
        return jsonify({"ok": True})
    if s:
        store.delete_session(s["key"])
    sid = store.create_session(user["id"], "full", _ip(), _ua())
    store.log_event("login", True, user["id"], user["username"], _ip(), _ua(), "passkey")
    return _set_cookie(jsonify({"ok": True}), sid)


# ---------- администратор ----------

@bp.get("/api/admin/users")
def admin_users():
    with store._lock:
        rows = store.db().execute("SELECT t,username,event,ok,ip,detail FROM log ORDER BY id DESC LIMIT 60").fetchall()
    return jsonify({"users": store.list_users(), "links": store.list_tokens(), "log": [dict(r) for r in rows]})


@bp.post("/api/admin/invite")
def admin_invite():
    role = _str(_body(), "role", 10)
    if role not in store.ROLES:
        return jsonify({"error": "Неизвестная роль."}), 400
    note = _str(_body(), "note", 100)
    token = store.create_token("invite", role=role, note=note, created_by=current()["user_id"])
    store.log_event("admin_invite", True, current()["user_id"], current()["username"], _ip(), _ua(), f"role={role} {note}")
    return jsonify({"link": (PUBLIC_URL or request.host_url.rstrip("/")) + "/invite/" + token, "expires_hours": 24})


@bp.post("/api/admin/users/<int:user_id>/<action>")
def admin_user_action(user_id, action):
    me = current()
    user = store.get_user(user_id)
    if not user:
        return jsonify({"error": "Нет такого пользователя."}), 404
    if action in ("block", "unblock"):
        if user_id == me["user_id"]:
            return jsonify({"error": "Себя заблокировать нельзя."}), 400
        with store.tx() as con:
            con.execute("UPDATE users SET blocked=?, fails=0, next_try=0 WHERE id=?", (1 if action == "block" else 0, user_id))
        if action == "block":
            store.delete_user_sessions(user_id)
        result = {"ok": True}
    elif action == "delete":                                # полное удаление: только не администратора
        if user["role"] == "admin" or user_id == me["user_id"]:
            return jsonify({"error": "Администратора удалить нельзя."}), 400
        _delete_user(user_id)
        result = {"ok": True}
    elif action == "reset":                                 # новая ссылка: пользователь сам задаёт пароль и заново настраивает 2FA
        with store.tx() as con:
            con.execute("UPDATE users SET fails=0, next_try=0 WHERE id=?", (user_id,))
        store.delete_user_sessions(user_id)
        with store.tx() as con:                             # ключи доступа тоже: после сброса входят заново и добавляют ключи сами
            con.execute("DELETE FROM passkeys WHERE user_id=?", (user_id,))
        token = store.create_token("reset", role=user["role"], user_id=user_id, created_by=me["user_id"])
        result = {"link": (PUBLIC_URL or request.host_url.rstrip("/")) + "/reset/" + token, "expires_hours": 24}
    else:
        return jsonify({"error": "Неизвестное действие."}), 404
    store.log_event("admin_" + action, True, me["user_id"], me["username"], _ip(), _ua(), "user=" + user["username"])
    return jsonify(result)


@bp.post("/api/admin/links/<int:link_id>/revoke")
def admin_revoke(link_id):
    ok = store.revoke_token(link_id)
    store.log_event("admin_revoke_link", ok, current()["user_id"], current()["username"], _ip(), _ua(), str(link_id))
    return jsonify({"ok": ok})


def _ensure_secrets():
    """Если в .env ещё нет секретов входа, они создаются (один раз). На сервере их создаёт manage.py init-secrets."""
    if len(os.getenv("AUTH_PEPPER", "")) >= 32 and len(os.getenv("AUTH_ENC_KEY", "")) >= 32:
        return
    import base64
    import secrets as _s
    from pathlib import Path
    env = Path(__file__).resolve().parent.parent / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    add = {}
    if len(os.getenv("AUTH_PEPPER", "")) < 32:
        add["AUTH_PEPPER"] = _s.token_urlsafe(48)
    if len(os.getenv("AUTH_ENC_KEY", "")) < 32:
        add["AUTH_ENC_KEY"] = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    text = (text.rstrip("\n") + "\n" if text.strip() else "") + "".join(f"{k}={v}\n" for k, v in add.items())
    env.write_text(text, encoding="utf-8")
    try:
        os.chmod(env, 0o600)
    except OSError:
        pass
    os.environ.update(add)


def install(app):
    """Подключает вход к приложению: проверка в каждом запросе, заголовки, маршруты."""
    from werkzeug.middleware.proxy_fix import ProxyFix
    if os.getenv("AUTH_BEHIND_PROXY", "") == "1":            # доверяем только своему прокси (Caddy на этом же сервере)
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=SECURE, SESSION_COOKIE_SAMESITE="Strict")
    _ensure_secrets()
    store.db()
    store.cleanup()
    if not store.count_admins():                         # первый запуск: администратора ещё нет
        if PUBLIC_URL or os.getenv("AUTH_BEHIND_PROXY", "") == "1":
            token = store.create_token("invite", role="admin", note="первый администратор (запуск)")
            print("\n=== Администратора ещё нет. ===\nОткройте ссылку (действует 24 часа, один раз) и задайте логин, пароль и 2FA:\n"
                  + (PUBLIC_URL or "https://<ваш-домен>") + "/invite/" + token
                  + "\nНовая ссылка: python manage.py create-admin\n", flush=True)
        else:
            _port = os.getenv("AICHAT_PORT", "") or str(__import__("config").PORT)
            print(f"\n=== Администратора ещё нет. ===\nОткройте http://127.0.0.1:{_port} в браузере на этом компьютере: "
                  "там сразу откроется создание администратора (логин, пароль от 12 символов и 2FA).\n", flush=True)
    from . import code_files  # noqa: F401  (маршруты «Файлы проекта» регистрируются на bp)
    app.register_blueprint(bp)
    app.before_request(guard)
    app.after_request(headers)
