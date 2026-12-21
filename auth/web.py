"""Site sign-in: session check on every request, two-step sign-in (password, then 2FA code), invitations, account, admin.

Without signing in only these are open: /login, /invite/<token>, /reset/<token>, their /auth/... requests and the /static/auth/ files.
Everything else (pages, every /api/..., streaming answers, files) requires a full session; otherwise 401 with no data.
The user ID, the role and the "2FA passed" flag are taken only from the server-side session.
"""
import hmac
import json
import os
import time
from urllib.parse import quote, urlsplit

from flask import Blueprint, abort, g, jsonify, make_response, redirect, render_template, request

from services import attribution
from services.i18n import tr

from . import passkey, store

bp = Blueprint("auth", __name__)

PUBLIC_URL = os.getenv("AUTH_PUBLIC_URL", "").rstrip("/")           # https://your-domain.example on a server; empty on your own computer
SECURE = PUBLIC_URL.startswith("https://")
COOKIE = "__Host-session" if SECURE else "aichat_session"
ALLOWED_HOSTS = {x.strip().lower() for x in os.getenv("AUTH_ALLOWED_HOSTS", "").split(",") if x.strip()}
if PUBLIC_URL:
    ALLOWED_HOSTS.add(urlsplit(PUBLIC_URL).netloc.lower())
if not ALLOWED_HOSTS:                                                   # own computer: local addresses only
    _port = os.getenv("AICHAT_PORT", "") or str(__import__("config").PORT)
    ALLOWED_HOSTS = {f"127.0.0.1:{_port}", f"localhost:{_port}", "127.0.0.1", "localhost"}

OPEN_PATHS = ("/login", "/auth/", "/static/auth/", "/favicon.ico", "/static/tg/", "/static/common/")
OPEN_PREFIX = ("/invite/", "/reset/")
ADMIN_API = ("/api/admin/", "/api/settings", "/api/update/", "/api/backup", "/api/files", "/api/file", "/api/usage/reset",
             "/api/usage/history/clear", "/api/openrouter/", "/api/telegram/", "/api/cache/import", "/api/cache/export",
             "/api/review/",
             # They change the shared knowledge base or cache for all operators at once, not just one's own entry:
             "/api/cache/clear", "/api/feedback/rule", "/api/rules/audit/apply", "/api/training/accept")


def _ip():
    return request.remote_addr or ""


def _ua():
    return (request.headers.get("User-Agent") or "")[:200]


def _deny(status=401, message=None):
    message = message or tr("Sign-in required.")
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
    """A request that changes data must come from our own site (Origin or Referer)."""
    origin = request.headers.get("Origin") or ""
    if not origin:
        ref = request.headers.get("Referer") or ""
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(ref)) if ref else ""
    if not origin:
        return False
    return urlsplit(origin).netloc.lower() in ALLOWED_HOSTS


_hits = {}                       # IP -> times of the latest requests to /auth/ (in memory)
AUTH_RATE = 20                   # at most 20 sign-in attempts in 10 minutes from one IP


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
    """Notification to the administrator in Telegram (if the bot is running). Passwords and codes never get here."""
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
    """before_request: everything that is not explicitly allowed is forbidden."""
    if not attribution.ok():                                            # without the author attribution (LICENSE, section 2) the site does not work
        if request.path.startswith("/api/") or request.path.startswith("/auth/"):
            return jsonify({"error": tr("The author attribution \"by 1kdev\" required by the license has been removed. Restore it.")}), 503
        return make_response(attribution.page(), 503)
    if request.environ.get("aichat.internal") == "telegram":           # internal call from the Telegram bot (the mark cannot be passed over HTTP)
        g.auth = {"user_id": 0, "username": "telegram-bot", "role": "admin", "internal": True}
        return None
    host = (request.host or "").lower()
    if host not in ALLOWED_HOSTS:
        abort(400)
    path = request.path
    if "//" in path or "\\" in path or "/../" in path + "/" or "\x00" in path:
        abort(400)
    tg_sid = request.headers.get("X-TG-Session", "")                  # the Telegram mini-app sends the session in a header, it needs no cookie
    sess = store.load_session(tg_sid) if tg_sid else store.load_session(request.cookies.get(COOKIE, ""))
    g.session = sess
    public = path in ("/login", "/favicon.ico", "/tg", "/tg/auth") or path.startswith(OPEN_PATHS[1:]) or path.startswith(OPEN_PREFIX)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin():
        return _deny(403, tr("A request from another site was rejected."))
    if public:
        if request.method == "POST" and (path.startswith("/auth/") or path == "/tg/auth") and path != "/auth/logout" and _rate_limited():
            store.log_event("rate_limit", False, None, "", _ip(), _ua(), path)
            if len(_hits.get(_ip(), [])) == AUTH_RATE + 1:
                _alert(tr("Many sign-in attempts from IP {ip}: more than {limit} in 10 minutes, requests from it are temporarily rejected.", ip=_ip(), limit=AUTH_RATE))
            return jsonify({"error": tr("Too many attempts. Wait 10 minutes.")}), 429
        return None
    if not sess or sess["stage"] != "full" or sess.get("locked"):
        return _deny()
    if (sess.get("data") or {}).get("via") == "tg" and not _tg_id_allowed((sess["data"] or {}).get("tg")):
        # A mini-app session lives long: if the ID was removed from TELEGRAM_ALLOWED_IDS, it must die at once.
        store.delete_session(sess["key"])
        return _deny()
    g.auth = {"user_id": sess["user_id"], "username": sess["username"], "role": sess["role"], "key": sess["key"], "csrf": sess["csrf"]}
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        token = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(token, sess["csrf"]):
            return _deny(403, tr("The session is outdated. Refresh the page."))
    if path.startswith(ADMIN_API) and sess["role"] != "admin":
        store.log_event("forbidden", False, sess["user_id"], sess["username"], _ip(), _ua(), path)
        return _deny(403, tr("This is available to the administrator only."))
    return None


def headers(resp):
    """after_request: security headers and a ban on caching private data."""
    tg_page = request.path == "/tg"                       # mini-app: Telegram Web shows it in a web.telegram.org frame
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


# ---------- pages without sign-in ----------

def _login_next():
    n = request.args.get("next", "")
    return "/"


@bp.get("/login")
def login_page():
    s = getattr(g, "session", None)
    if s and s["stage"] == "full":
        if not s.get("locked"):
            return redirect(_login_next())
        return render_template("login.html", page="lock", who=s["username"], has_pk=bool(store.passkeys(s["user_id"])))      # the session is alive but locked after inactivity: only the code is needed
    if not store.count_admins() and _local_first_run():
        # first start on your own computer: the administrator creation form right away, no need to look for the link in the console
        token = store.create_token("invite", role="admin", note="first administrator (local start)")
        return redirect("/invite/" + token)
    return render_template("login.html", page="login", no_users=not store.count_admins())


def _local_first_run():
    """The site is opened on this same computer (not on a server behind a proxy): the administrator can be created right in the browser.
    On a server (AUTH_PUBLIC_URL or AUTH_BEHIND_PROXY) the first administrator is created only via the link from the console."""
    if PUBLIC_URL or os.getenv("AUTH_BEHIND_PROXY", "") == "1":
        return False
    return (request.remote_addr or "") in ("127.0.0.1", "::1")


# ---------- Telegram mini-app ----------
# Passwordless sign-in: Telegram signs the user data with our bot's token (initData). The signature is checked here,
# only IDs from TELEGRAM_ALLOWED_IDS are let in. The session is passed in the X-TG-Session header (cookies do not work in the Telegram Web frame).
# Which site user a Telegram ID corresponds to: TELEGRAM_WEBAPP_USERS=ID:login,ID:login in .env. Without an entry sign-in is closed.

def _bot_token():
    try:
        from bot.core import rt
        if rt.token:
            return rt.token
    except Exception:
        pass
    return os.getenv("TELEGRAM_BOT_TOKEN", "")


def tg_verify(init_data, token, max_age=3600):
    """Telegram user data if the signature is valid and the data is not older than an hour. Otherwise None.
    initData has no one-time number, so the short window is the only limit on reuse."""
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
    """A tag for ?v= on scripts and styles: changes on every deploy so that the phone does not keep old files."""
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
    """The Telegram ID is in the allowed list (TELEGRAM_ALLOWED_IDS). Any error or an empty list means refusal."""
    try:
        from bot.core import allowed_ids
        return isinstance(tg_id, int) and tg_id in allowed_ids()
    except Exception:
        return False


def _tg_site_user(tg_id):
    """The site user for this Telegram ID. Without an explicit entry in TELEGRAM_WEBAPP_USERS, nobody: previously an ID without
    an entry got the rights of the first administrator, i.e. sign-in without a password and 2FA for any allowed ID."""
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
            _alert(tr("Attempt to open the mini-app with a foreign Telegram ID {id} (@{username}).", id=tg_user["id"], username=tg_user.get("username", "")))
        return jsonify({"error": tr("No access. Open the app through the bot from your own account.") if tg_user else tr("The Telegram signature failed verification. Close and reopen the app.")}), 403
    user = _tg_site_user(tg_user["id"])
    if not user or not user["active"] or user["blocked"]:
        return jsonify({"error": tr("The account on the site was not found or is blocked.")}), 403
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
    return tr("Too many attempts. Wait {sec} s.", sec=int(sec) + 1)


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
                _alert(tr("Password guessing against account {user}: {fails} failures in a row, the last from IP {ip}.", user=user["username"], fails=fails, ip=_ip()) + " "
                       + (tr("Sign-in is blocked for an hour.") if fails == store.SOFT_LOCK else tr("Sign-in is blocked until a reset: python manage.py reset {user}", user=user["username"])))
        store.log_event("login", False, user["id"] if user else None, username, _ip(), _ua(), "bad password or account")
        return jsonify({"error": tr("Wrong login or password.")}), 401
    sid = store.create_session(user["id"], "pending", _ip(), _ua(), {"attempts": 0})
    store.log_event("password_ok", True, user["id"], username, _ip(), _ua())
    return _set_cookie(jsonify({"next": "code"}), sid)


def _check_second_factor(user_id, code):
    """Check of the 2FA code or a backup code. Returns (correct, by backup code). Failures are counted on the account."""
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
        return jsonify({"error": tr("Start signing in again."), "restart": True}), 401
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
            return _clear_cookie(make_response(jsonify({"error": tr("Too many wrong codes. Sign in again."), "restart": True}), 401))
        store.update_session_data(s["key"], {"attempts": attempts})
        return jsonify({"error": tr("Wrong code.")}), 401
    store.delete_session(s["key"])                                          # a new session ID after sign-in
    store.throttle_ok("ip:" + _ip())
    sid = store.create_session(user["id"], "full", _ip(), _ua())
    left = len(json.loads(store.get_user(user["id"])["backup"]))
    store.log_event("login", True, user["id"], user["username"], _ip(), _ua(), "backup code" if used_backup else "totp")
    return _set_cookie(jsonify({"ok": True, "backup_left": left if used_backup else None}), sid)


@bp.post("/auth/unlock")
def auth_unlock():
    """The session is locked after 10 minutes of inactivity: it is opened with the 2FA code, no password needed. 5 wrong codes: sign in again with the password."""
    s = getattr(g, "session", None)
    if not s or s["stage"] != "full" or not s.get("locked"):
        return jsonify({"error": tr("Full sign-in required."), "restart": True}), 401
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
            return _clear_cookie(make_response(jsonify({"error": tr("Too many wrong codes. Sign in again."), "restart": True}), 401))
        store.update_session_data(s["key"], dict(s["data"], unlock_attempts=attempts))
        return jsonify({"error": tr("Wrong code.")}), 401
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
    """Creates a 2FA secret (not enabled yet) and a temporary set-up session. Returns a response with a QR code."""
    secret = store.new_totp_secret()
    sid = store.create_session(user_id, "setup", _ip(), _ua(), {"secret_enc": store.encrypt_totp(user_id, secret), "token": token_row["th"]})
    uri = store.totp_uri(secret, username)
    return _set_cookie(jsonify({"qr": store.qr_svg_data(uri), "secret": secret, "next": "confirm"}), sid)


@bp.post("/auth/invite")
def auth_invite():
    """Invitation step 1: login and password. The account is created inactive until 2FA is confirmed."""
    data = _body()
    token = _str(data, "token", 100)
    wait = store.throttle_wait("ip:" + _ip())
    if wait > 0:
        return jsonify({"error": _wait_msg(wait)}), 429
    row = store.peek_token(token)
    if not row or row["kind"] != "invite":
        store.throttle_fail("ip:" + _ip())
        return jsonify({"error": tr("The invitation is invalid or already used.")}), 400
    username = store.normalize_username(_str(data, "username", 64))
    password = _str(data, "password", 200)
    if not username:
        return jsonify({"error": tr("Login: 3-32 characters, Latin letters, digits, dot, hyphen, underscore.")}), 400
    problem = store.password_problem(password, username)
    if problem:
        return jsonify({"error": problem}), 400
    with store.tx() as con:
        fresh = con.execute("SELECT * FROM tokens WHERE th=?", (row["th"],)).fetchone()
        if fresh["used"] or fresh["expires"] < time.time():
            return jsonify({"error": tr("The invitation is invalid or already used.")}), 400
        if fresh["user_id"]:                                    # the invitation was already started: only the same login can continue
            prev = con.execute("SELECT * FROM users WHERE id=?", (fresh["user_id"],)).fetchone()
            if not prev or prev["username"].lower() != username or prev["active"]:
                return jsonify({"error": tr("The invitation is already in use.")}), 400
            user_id = prev["id"]
        else:
            if con.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                return jsonify({"error": tr("This login is already taken.")}), 400
            user_id = con.execute("INSERT INTO users (username, role, created) VALUES (?,?,?)", (username, fresh["role"], int(time.time()))).lastrowid
            con.execute("UPDATE tokens SET user_id=? WHERE th=?", (user_id, row["th"]))
        con.execute("UPDATE users SET pw_hash=?, pw_changed=? WHERE id=?", (store.hash_password(user_id, password), int(time.time()), user_id))
    store.log_event("invite_start", True, user_id, username, _ip(), _ua())
    return _setup_start(row, user_id, username)


@bp.post("/auth/reset")
def auth_reset():
    """2FA reset link from the administrator: the password confirms identity, then a new 2FA set-up follows."""
    data = _body()
    row = store.peek_token(_str(data, "token", 100))
    if store.throttle_wait("ip:" + _ip()) > 0:
        return jsonify({"error": tr("Too many attempts, please wait.")}), 429
    if not row or row["kind"] != "reset":
        store.throttle_fail("ip:" + _ip())
        return jsonify({"error": tr("The link is invalid or already used.")}), 400
    user = store.get_user(row["user_id"])
    new_password = _str(data, "new_password", 200)
    if new_password:                                       # password reset: the user sets the new password themselves
        problem = store.password_problem(new_password, user["username"])
        if problem:
            return jsonify({"error": problem}), 400
        with store.tx() as con:
            con.execute("UPDATE users SET pw_hash=?, pw_changed=?, fails=0, next_try=0 WHERE id=?", (store.hash_password(user["id"], new_password), int(time.time()), user["id"]))
    elif not store.check_password(user, _str(data, "password", 200)):
        store.throttle_fail("ip:" + _ip())
        store.log_event("reset_2fa", False, user["id"], user["username"], _ip(), _ua(), "bad password")
        return jsonify({"error": tr("Wrong password.")}), 401
    store.delete_user_sessions(user["id"])
    return _setup_start(row, user["id"], user["username"])


@bp.post("/auth/confirm")
def auth_confirm():
    """Step 2: the first correct code enables 2FA, the invitation/link is consumed, 10 backup codes are issued, a session is created."""
    s = getattr(g, "session", None)
    if not s or s["stage"] != "setup":
        return jsonify({"error": tr("Start over from the link."), "restart": True}), 401
    code = _str(_body(), "code", 20)
    secret = store.decrypt_totp(s["user_id"], s["data"]["secret_enc"])
    step = store.totp_step_ok(secret, code, 0)
    if not step:
        attempts = s["data"].get("attempts", 0) + 1
        if attempts >= store.CODE_ATTEMPTS:
            store.delete_session(s["key"])
            return jsonify({"error": tr("Too many wrong codes. Open the link again."), "restart": True}), 401
        store.update_session_data(s["key"], dict(s["data"], attempts=attempts))
        return jsonify({"error": tr("The code did not fit. Check the time on your phone and enter a new code.")}), 401
    codes, hashes = store.new_backup_codes()
    with store.tx() as con:
        tok = con.execute("SELECT * FROM tokens WHERE th=?", (s["data"]["token"],)).fetchone()
        if not tok or tok["used"] or tok["expires"] < time.time():
            return jsonify({"error": tr("The link has already been used."), "restart": True}), 400
        con.execute("UPDATE tokens SET used=? WHERE th=?", (int(time.time()), tok["th"]))
        con.execute("UPDATE users SET totp_enc=?, totp_last=?, backup=?, active=1, fails=0, code_fails=0, next_try=0 WHERE id=?",
                    (store.encrypt_totp(s["user_id"], secret), step, json.dumps(hashes), s["user_id"]))
    store.delete_user_sessions(s["user_id"])
    sid = store.create_session(s["user_id"], "full", _ip(), _ua())
    store.log_event("2fa_enabled", True, s["user_id"], s["username"], _ip(), _ua(), tok["kind"])
    return _set_cookie(jsonify({"ok": True, "backup_codes": codes}), sid)


# ---------- account (a full session is required) ----------

def _reauth(user, data):
    """Re-confirmation: the current password and the 2FA code (or a backup code)."""
    if store.throttle_wait("acct:" + str(user["id"])) > 0:
        return tr("Too many attempts, please wait.")
    if not store.check_password(user, _str(data, "current_password", 200)):
        store.throttle_fail("acct:" + str(user["id"]))
        return tr("Wrong current password.")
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
        return tr("Wrong 2FA code.")
    store.throttle_ok("acct:" + str(user["id"]))
    return ""


def _me():
    a = current()
    return store.get_user(a["user_id"]) if a and not a.get("internal") else None


@bp.get("/api/account")
def account():
    user = _me()
    if not user:
        return jsonify({"error": tr("No account.")}), 403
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
    store.delete_user_sessions(user["id"])                       # ends all sessions, the current one gets a new ID
    sid = store.create_session(user["id"], "full", _ip(), _ua())
    store.log_event("password_change", True, user["id"], user["username"], _ip(), _ua())
    fresh = store.load_session(sid)
    return _set_cookie(jsonify({"ok": True, "csrf": fresh["csrf"] if fresh else ""}), sid)


@bp.post("/api/account/username")
def account_username():
    user, data = _me(), _body()
    new = store.normalize_username(_str(data, "new_username", 64))
    if not new:
        return jsonify({"error": tr("Login: 3-32 characters, Latin letters, digits, dot, hyphen, underscore.")}), 400
    other = store.get_user(username=new)
    if other and other["id"] != user["id"]:
        return jsonify({"error": tr("This login is already taken.")}), 400
    err = _reauth(user, data)
    if err:
        store.log_event("username_change", False, user["id"], user["username"], _ip(), _ua(), err)
        return jsonify({"error": err}), 403
    try:
        with store.tx() as con:
            con.execute("UPDATE users SET username=? WHERE id=?", (new, user["id"]))
    except Exception:
        return jsonify({"error": tr("This login is already taken.")}), 400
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
    for x in store.user_sessions(user["id"]):                    # own sessions only: someone else's ID simply will not be found
        if (target == "others" and x["sid"] != current()["key"]) or (target and x["sid"].startswith(target) and len(target) >= 16):
            store.delete_session(x["sid"])
            closed += 1
    store.log_event("sessions_close", True, user["id"], user["username"], _ip(), _ua(), str(closed))
    return jsonify({"closed": closed})


# ---------- logs in portions ----------

def _log_page(user_id=None):
    """25 log entries older than ?before=ID (without it: the newest ones). For one's own log, only one's own entries."""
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
        return jsonify({"error": tr("No account.")}), 403
    return _log_page(user["id"])


@bp.get("/api/admin/log")
def admin_log():
    return _log_page()


# ---------- account deletion ----------

def _delete_user(user_id):
    with store.tx() as con:
        con.execute("DELETE FROM tokens WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM passkeys WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM users WHERE id=?", (user_id,))


@bp.post("/api/account/delete")
def account_delete():
    """A user deletes their own account: password and 2FA code. An administrator cannot be deleted this way."""
    user, data = _me(), _body()
    if not user:
        return jsonify({"error": tr("No account.")}), 403
    if user["role"] == "admin":
        return jsonify({"error": tr("An administrator account cannot be deleted.")}), 400
    err = _reauth(user, data)
    if err:
        store.log_event("account_delete", False, user["id"], user["username"], _ip(), _ua(), err)
        return jsonify({"error": err}), 403
    store.log_event("account_delete", True, user["id"], user["username"], _ip(), _ua())
    _delete_user(user["id"])
    _alert(tr("User {user} deleted their own account (IP {ip}).", user=user["username"], ip=_ip()))
    return _clear_cookie(jsonify({"ok": True}))


# ---------- access keys (passkey: Face ID / Touch ID) ----------

def _rp():
    """The site ID for keys and the exact address from which the browser presents them. The host has already been checked in guard()."""
    host = (request.host or "").lower()
    return host.split(":")[0], ("https://" if SECURE else "http://") + host


def _pk_name():
    ua = _ua()
    for needle, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Macintosh", "Mac"), ("Windows", "Windows"), ("Linux", "Linux")):
        if needle in ua:
            browser = "Chrome" if "Chrome/" in ua and "Edg/" not in ua else "Safari" if "Safari/" in ua else ""
            return name + (" · " + browser if browser else "")
    return tr("Key")


@bp.get("/api/account/passkeys")
def account_passkeys():
    user = _me()
    if not user:
        return jsonify({"error": tr("No account.")}), 403
    return jsonify({"passkeys": [{"id": p["id"], "name": p["name"], "created": p["created"], "last_used": p["last_used"]} for p in store.passkeys(user["id"])]})


@bp.post("/api/account/passkeys/begin")
def account_passkey_begin():
    """Add a key: confirmation with a 2FA code (the session could have been hijacked, and a key would give permanent sign-in)."""
    user, data = _me(), _body()
    if not user:
        return jsonify({"error": tr("No account.")}), 403
    if store.throttle_wait("acct:" + str(user["id"])) > 0:
        return jsonify({"error": tr("Too many attempts, please wait.")}), 429
    good, _ = _check_second_factor(user["id"], _str(data, "code", 40).strip())
    if not good:
        store.throttle_fail("acct:" + str(user["id"]))
        store.log_event("passkey_add", False, user["id"], user["username"], _ip(), _ua(), "bad code")
        return jsonify({"error": tr("Wrong 2FA code.")}), 403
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
        return jsonify({"error": tr("No account.")}), 403
    rp_id, origin = _rp()
    try:
        challenge = passkey.take_challenge(_str(data, "ticket", 64), "reg", user["id"])
        cred_id, der, alg, count = passkey.verify_registration(data.get("credential"), challenge, origin, rp_id)
    except passkey.PasskeyError as e:
        store.log_event("passkey_add", False, user["id"], user["username"], _ip(), _ua(), str(e)[:100])
        return jsonify({"error": tr("The key was not added: {err}", err=str(e))}), 400
    if store.passkey_by_cred(cred_id):
        return jsonify({"error": tr("This key has already been added.")}), 400
    if len(store.passkeys(user["id"])) >= 10:
        return jsonify({"error": tr("No more than 10 keys. Delete one you do not need.")}), 400
    store.add_passkey(user["id"], cred_id, der, alg, count, _str(data, "name", 60).strip() or _pk_name())
    store.log_event("passkey_add", True, user["id"], user["username"], _ip(), _ua())
    _alert(tr("A sign-in key (Face ID / Touch ID) was added to account {user} from IP {ip}.", user=user["username"], ip=_ip()))
    return account_passkeys()


@bp.post("/api/account/passkeys/<int:row_id>/delete")
def account_passkey_delete(row_id):
    user = _me()
    if not user:
        return jsonify({"error": tr("No account.")}), 403
    n = store.delete_passkey(user["id"], row_id)
    store.log_event("passkey_delete", bool(n), user["id"], user["username"], _ip(), _ua(), str(row_id))
    return account_passkeys()


@bp.post("/auth/passkey/begin")
def auth_passkey_begin():
    """Sign-in or unlock with a key: the browser itself offers the keys of this site (Face ID / Touch ID)."""
    if store.throttle_wait("ip:" + _ip()) > 0:
        return jsonify({"error": tr("Too many attempts, please wait.")}), 429
    rp_id, _ = _rp()
    s = getattr(g, "session", None)
    locked = bool(s and s["stage"] == "full" and s.get("locked"))
    pending = bool(s and s["stage"] == "pending")                 # the password is already entered: a key instead of the 2FA code, only this account's keys
    bound = locked or pending
    ticket, challenge = passkey.new_challenge("unlock" if locked else "login", s["user_id"] if bound else None)
    allow = [p["cred_id"] for p in store.passkeys(s["user_id"])] if bound else None
    if bound and not allow:
        return jsonify({"error": tr("This account has no sign-in keys yet. Enter the code and add a key in the settings (Account).")}), 400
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
        return jsonify({"error": tr("Too many attempts, please wait.")}), 429
    row = store.passkey_by_cred(cred.get("id")) if isinstance(cred, dict) and isinstance(cred.get("id"), str) else None
    try:
        challenge = passkey.take_challenge(_str(data, "ticket", 64), "unlock" if locked else "login", s["user_id"] if bound else None)
        if not row:
            raise passkey.PasskeyError(tr("This key is not linked to any account. Sign in with a password and add a key in the settings."))
        if bound and row["user_id"] != s["user_id"]:
            raise passkey.PasskeyError(tr("This is another account's key."))
        resp = cred.get("response")
        handle = resp.get("userHandle") if isinstance(resp, dict) else None
        if handle and passkey.unb64u(handle) != passkey.user_handle(row["user_id"]):
            raise passkey.PasskeyError(tr("The key did not match the account."))
        count = passkey.verify_login(cred, challenge, origin, rp_id, row["pubkey"], row["alg"], row["sign_count"])
    except passkey.PasskeyError as e:
        store.throttle_fail("ip:" + _ip())
        store.log_event("passkey_login", False, row["user_id"] if row else None, "", _ip(), _ua(), str(e)[:100])
        return jsonify({"error": str(e)}), 401
    user = store.get_user(row["user_id"])
    # user["fails"] is not checked: the key signature was already verified above, and fails counts failed PASSWORDS, which
    # a remote anonymous party could pile onto any login and thereby lock out the key owner. A successful sign-in resets fails below.
    if not user or not user["active"] or user["blocked"]:
        store.log_event("passkey_login", False, row["user_id"], user["username"] if user else "", _ip(), _ua(), "account disabled")
        return jsonify({"error": tr("Sign-in for this account is closed.")}), 403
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


# ---------- administrator ----------

@bp.get("/api/admin/users")
def admin_users():
    with store._lock:
        rows = store.db().execute("SELECT t,username,event,ok,ip,detail FROM log ORDER BY id DESC LIMIT 60").fetchall()
    return jsonify({"users": store.list_users(), "links": store.list_tokens(), "log": [dict(r) for r in rows]})


@bp.post("/api/admin/invite")
def admin_invite():
    role = _str(_body(), "role", 10)
    if role not in store.ROLES:
        return jsonify({"error": tr("Unknown role.")}), 400
    note = _str(_body(), "note", 100)
    token = store.create_token("invite", role=role, note=note, created_by=current()["user_id"])
    store.log_event("admin_invite", True, current()["user_id"], current()["username"], _ip(), _ua(), f"role={role} {note}")
    return jsonify({"link": (PUBLIC_URL or request.host_url.rstrip("/")) + "/invite/" + token, "expires_hours": 24})


@bp.post("/api/admin/users/<int:user_id>/<action>")
def admin_user_action(user_id, action):
    me = current()
    user = store.get_user(user_id)
    if not user:
        return jsonify({"error": tr("No such user.")}), 404
    if action in ("block", "unblock"):
        if user_id == me["user_id"]:
            return jsonify({"error": tr("You cannot block yourself.")}), 400
        with store.tx() as con:
            con.execute("UPDATE users SET blocked=?, fails=0, next_try=0 WHERE id=?", (1 if action == "block" else 0, user_id))
        if action == "block":
            store.delete_user_sessions(user_id)
        result = {"ok": True}
    elif action == "delete":                                # full deletion: not for an administrator
        if user["role"] == "admin" or user_id == me["user_id"]:
            return jsonify({"error": tr("An administrator cannot be deleted.")}), 400
        _delete_user(user_id)
        result = {"ok": True}
    elif action == "reset":                                 # a new link: the user sets the password themselves and sets up 2FA again
        with store.tx() as con:
            con.execute("UPDATE users SET fails=0, next_try=0 WHERE id=?", (user_id,))
        store.delete_user_sessions(user_id)
        with store.tx() as con:                             # access keys too: after a reset they sign in again and add keys themselves
            con.execute("DELETE FROM passkeys WHERE user_id=?", (user_id,))
        token = store.create_token("reset", role=user["role"], user_id=user_id, created_by=me["user_id"])
        result = {"link": (PUBLIC_URL or request.host_url.rstrip("/")) + "/reset/" + token, "expires_hours": 24}
    else:
        return jsonify({"error": tr("Unknown action.")}), 404
    store.log_event("admin_" + action, True, me["user_id"], me["username"], _ip(), _ua(), "user=" + user["username"])
    return jsonify(result)


@bp.post("/api/admin/links/<int:link_id>/revoke")
def admin_revoke(link_id):
    ok = store.revoke_token(link_id)
    store.log_event("admin_revoke_link", ok, current()["user_id"], current()["username"], _ip(), _ua(), str(link_id))
    return jsonify({"ok": ok})


def _ensure_secrets():
    """If .env has no sign-in secrets yet, they are created (once). On a server they are created by manage.py init-secrets."""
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
    """Attaches sign-in to the app: a check on every request, headers, routes."""
    from werkzeug.middleware.proxy_fix import ProxyFix
    if os.getenv("AUTH_BEHIND_PROXY", "") == "1":            # we trust only our own proxy (Caddy on this same server)
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=SECURE, SESSION_COOKIE_SAMESITE="Strict")
    _ensure_secrets()
    store.db()
    store.cleanup()
    if not store.count_admins():                         # first start: there is no administrator yet
        if PUBLIC_URL or os.getenv("AUTH_BEHIND_PROXY", "") == "1":
            token = store.create_token("invite", role="admin", note="first administrator (start)")
            print("\n=== There is no administrator yet. ===\nOpen the link (valid for 24 hours, single use) and set the login, password and 2FA:\n"
                  + (PUBLIC_URL or "https://<your-domain>") + "/invite/" + token
                  + "\nNew link: python manage.py create-admin\n", flush=True)
        else:
            _port = os.getenv("AICHAT_PORT", "") or str(__import__("config").PORT)
            print(f"\n=== There is no administrator yet. ===\nOpen http://127.0.0.1:{_port} in a browser on this computer: "
                  "the administrator creation form (login, a password of 12+ characters and 2FA) opens right away.\n", flush=True)
    from . import code_files  # noqa: F401  (the "Project files" routes are registered on bp)
    app.register_blueprint(bp)
    app.before_request(guard)
    app.after_request(headers)
