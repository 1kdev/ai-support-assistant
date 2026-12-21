"""Accounts, sessions, invitations and the login log (SQLite, parameterized queries only).

Secrets outside the database (in .env): AUTH_PEPPER (the pepper for passwords and codes) and AUTH_ENC_KEY (the key that encrypts 2FA secrets).
- password: Argon2id of HMAC(pepper, "id:password"), so the hash is tied to the user ID and useless without the pepper;
- TOTP secret: AES-256-GCM, the user ID is part of the associated data (it cannot be moved to another record);
- IDs of sessions, invitations and backup codes: only HMAC hashes are stored in the database.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pyotp
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import config
from services.i18n import tr

DB_FILE = Path(os.getenv("AUTH_DB", str(config.DATA_DIR / "auth.db")))
LOCK_SECONDS = 10 * 60           # after 10 minutes of inactivity the site locks and asks only for the 2FA code (the password is not needed again)
IDLE_SECONDS = 30 * 86400        # if not visited for 30 days, a full sign-in is required
ABSOLUTE_SECONDS = 30 * 86400    # a session does not live longer than 30 days
PENDING_SECONDS = 5 * 60         # the "waiting for the 2FA code" state
INVITE_SECONDS = 24 * 3600
RESET_SECONDS = 15 * 60
CODE_ATTEMPTS = 5                # wrong 2FA codes in a row, after which sign-in starts over
SOFT_LOCK = 10                   # failures in a row for an account: locked for an hour
HARD_LOCK = 30                   # failures in a row for an account: after that only an administrator reset (manage.py reset)


def delay_for(fails):
    """Delay after a failure: the first 2 have no delay, then 30 s, 1, 2, 4 ... minutes, at most an hour; from the 10th failure an hour at once."""
    if fails < 3:
        return 0
    if fails >= SOFT_LOCK:
        return 3600
    return min(30 * 2 ** (fails - 3), 3600)
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
ROLES = ("admin", "user")

_ph = PasswordHasher(time_cost=2, memory_cost=19 * 1024 * 2, parallelism=1, hash_len=32, salt_len=16, type=Type.ID)   # 38 MiB, 2 passes
_lock = threading.RLock()
_DUMMY = None


class AuthError(Exception):
    pass


def _secret(name):
    value = os.getenv(name, "")
    if len(value) < 32:
        raise AuthError(tr("{name} is not set in .env. Run: python manage.py init-secrets", name=name))
    return value


def _pepper():
    return _secret("AUTH_PEPPER").encode()


def _aes():
    raw = base64.urlsafe_b64decode(_secret("AUTH_ENC_KEY") + "==")
    if len(raw) != 32:
        raise AuthError(tr("AUTH_ENC_KEY must be 32 bytes in base64. Run: python manage.py init-secrets"))
    return AESGCM(raw)


def h(value):
    """HMAC-SHA256 with the pepper: for tokens, sessions and backup codes (they already have 128+ bits of randomness)."""
    return hmac.new(_pepper(), value.encode(), hashlib.sha256).hexdigest()


def new_token(nbytes=32):
    return secrets.token_urlsafe(nbytes)


# ---------- database ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  pw_hash TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin','user')),
  totp_enc TEXT NOT NULL DEFAULT '',
  totp_last INTEGER NOT NULL DEFAULT 0,
  backup TEXT NOT NULL DEFAULT '[]',
  active INTEGER NOT NULL DEFAULT 0,
  blocked INTEGER NOT NULL DEFAULT 0,
  fails INTEGER NOT NULL DEFAULT 0,
  code_fails INTEGER NOT NULL DEFAULT 0,
  next_try REAL NOT NULL DEFAULT 0,
  created INTEGER NOT NULL,
  pw_changed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  sid TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  stage TEXT NOT NULL CHECK (stage IN ('pending','full','setup')),
  csrf TEXT NOT NULL,
  created INTEGER NOT NULL,
  seen INTEGER NOT NULL,
  ip TEXT NOT NULL DEFAULT '',
  ua TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS vault (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gates (
  th TEXT PRIMARY KEY,
  sid TEXT NOT NULL REFERENCES sessions(sid) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('ticket','cookie')),
  created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
  th TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('invite','reset')),
  role TEXT NOT NULL DEFAULT 'user',
  user_id INTEGER,
  note TEXT NOT NULL DEFAULT '',
  created_by INTEGER,
  created INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS throttle (
  key TEXT PRIMARY KEY,
  fails INTEGER NOT NULL DEFAULT 0,
  next_try REAL NOT NULL DEFAULT 0,
  updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  t INTEGER NOT NULL,
  user_id INTEGER,
  username TEXT NOT NULL DEFAULT '',
  event TEXT NOT NULL,
  ok INTEGER NOT NULL,
  ip TEXT NOT NULL DEFAULT '',
  ua TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS passkeys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  cred_id TEXT NOT NULL UNIQUE,
  pubkey BLOB NOT NULL,
  alg INTEGER NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL DEFAULT '',
  created INTEGER NOT NULL,
  last_used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS passkeys_user ON passkeys(user_id);
CREATE TRIGGER IF NOT EXISTS log_no_update BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT, 'log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS log_no_delete BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT, 'log is append-only'); END;
"""


def _connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_FILE, timeout=10, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    return con


_con = None


def db():
    global _con
    with _lock:
        if _con is None:
            _con = _connect()
            _con.executescript(SCHEMA)
            cols = {r["name"] for r in _con.execute("PRAGMA table_info(users)")}
            if "vpn" not in cols:                       # obsolete column (compatibility with old databases), not shown to the user
                _con.execute("ALTER TABLE users ADD COLUMN vpn INTEGER NOT NULL DEFAULT 0")
            try:
                os.chmod(DB_FILE, 0o600)
            except OSError:
                pass
        return _con


@contextmanager
def tx():
    """A transaction with an immediate write lock: one-time codes and invitations cannot fire twice even with simultaneous requests."""
    with _lock:
        con = db()
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise


def log_event(event, ok, user_id=None, username="", ip="", ua="", detail=""):
    with _lock:
        db().execute("INSERT INTO log (t,user_id,username,event,ok,ip,ua,detail) VALUES (?,?,?,?,?,?,?,?)",
                     (int(time.time()), user_id, username[:64], event, 1 if ok else 0, ip[:64], ua[:200], detail[:300]))


# ---------- passwords ----------

COMMON = None


def _common():
    global COMMON
    if COMMON is None:
        try:
            COMMON = {x.strip().lower() for x in (Path(__file__).parent / "common_passwords.txt").read_text(encoding="utf-8").split() if x.strip()}
        except OSError:
            COMMON = set()
    return COMMON


def password_problem(password, username=""):
    """Text of the problem or ''. 12-128 characters, not from the list of common/leaked ones, does not contain the login. No composition is enforced."""
    if not isinstance(password, str) or len(password) < 12:
        return tr("The password must be at least 12 characters long.")
    if len(password) > 128:
        return tr("The password must be at most 128 characters long.")
    low = password.lower()
    if low in _common() or len(set(low)) < 4:
        return tr("This password is too simple or appears in leaked-password lists. Choose another one (a phrase of several words works well).")
    if username and len(username) >= 3 and username.lower() in low:
        return tr("The password must not contain the login.")
    return ""


def _pw_input(user_id, password):
    return hmac.new(_pepper(), f"{user_id}:{password}".encode(), hashlib.sha256).hexdigest()


def hash_password(user_id, password):
    return _ph.hash(_pw_input(user_id, password))


def check_password(user, password):
    """Password check; for a non-existent user the same amount of time is spent (does not reveal whether the login exists)."""
    global _DUMMY
    if not user or not user["pw_hash"]:
        if _DUMMY is None:
            _DUMMY = _ph.hash("dummy-" + secrets.token_hex(8))
        try:
            _ph.verify(_DUMMY, "x" * 64)
        except (VerificationError, InvalidHashError):
            pass
        return False
    try:
        _ph.verify(user["pw_hash"], _pw_input(user["id"], password))
        return True
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def normalize_username(name):
    name = str(name or "").strip().lower()
    return name if USERNAME_RE.match(name) else ""


# ---------- encrypted data for signing in to other panels ----------

def vault_set(key, value):
    """Save the dictionary encrypted (None - delete)."""
    with _lock:
        if value is None:
            db().execute("DELETE FROM vault WHERE k=?", (key,))
            return
        nonce = os.urandom(12)
        blob = base64.b64encode(nonce + _aes().encrypt(nonce, json.dumps(value).encode(), f"vault:{key}".encode())).decode()
        db().execute("INSERT INTO vault (k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, blob))


def vault_get(key):
    with _lock:
        row = db().execute("SELECT v FROM vault WHERE k=?", (key,)).fetchone()
    if not row:
        return None
    raw = base64.b64decode(row["v"])
    return json.loads(_aes().decrypt(raw[:12], raw[12:], f"vault:{key}".encode()).decode())


# ---------- 2FA ----------

def encrypt_totp(user_id, secret):
    nonce = os.urandom(12)
    ct = _aes().encrypt(nonce, secret.encode(), f"totp:{user_id}".encode())
    return base64.b64encode(nonce + ct).decode()


def decrypt_totp(user_id, blob):
    raw = base64.b64decode(blob)
    return _aes().decrypt(raw[:12], raw[12:], f"totp:{user_id}".encode()).decode()


def new_totp_secret():
    return pyotp.random_base32(32)


def totp_uri(secret, username):
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name="AI-Chat")


def qr_svg_data(uri):
    """The QR code is drawn on the server, without third-party services."""
    import io
    import segno
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=6, border=2, dark="#111", light="#fff")
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


def totp_step_ok(secret, code, last_step):
    """Number of the accepted 30-second step, or 0. The current and one previous step are accepted; an already used one is not."""
    code = re.sub(r"\s", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", code):
        return 0
    totp = pyotp.TOTP(secret)
    now = int(time.time()) // 30
    for step in (now, now - 1):
        if step > last_step and hmac.compare_digest(totp.at(step * 30), code):
            return step
    return 0


def new_backup_codes():
    codes = ["-".join(secrets.token_hex(3) for _ in range(3)) for _ in range(10)]     # 10 codes of 72 bits
    return codes, [h("bk:" + c) for c in codes]


def use_backup_code(con, user, code):
    code = re.sub(r"[^0-9a-f-]", "", str(code or "").lower())
    if len(code) < 10:
        return False
    hashes = json.loads(user["backup"] or "[]")
    target = h("bk:" + code)
    left = [x for x in hashes if not hmac.compare_digest(x, target)]
    if len(left) == len(hashes):
        return False
    con.execute("UPDATE users SET backup=? WHERE id=?", (json.dumps(left), user["id"]))
    return True


# ---------- users ----------

def get_user(user_id=None, username=None):
    with _lock:
        if user_id is not None:
            return db().execute("SELECT * FROM users WHERE id=?", (int(user_id),)).fetchone()
        return db().execute("SELECT * FROM users WHERE username=?", (str(username or ""),)).fetchone()


def count_admins():
    with _lock:
        return db().execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND blocked=0").fetchone()[0]


def list_users():
    with _lock:
        rows = db().execute("SELECT id,username,role,active,blocked,created,fails,vpn FROM users ORDER BY id").fetchall()
    return [dict(r) for r in rows]


# ---------- attempt limiting ----------

def throttle_wait(key):
    """How many more seconds to wait before the next attempt for this key (IP or account)."""
    with _lock:
        row = db().execute("SELECT next_try FROM throttle WHERE key=?", (key,)).fetchone()
    return max(0.0, (row["next_try"] if row else 0) - time.time())


def throttle_fail(key):
    now = time.time()
    with tx() as con:
        row = con.execute("SELECT fails FROM throttle WHERE key=?", (key,)).fetchone()
        fails = (row["fails"] if row else 0) + 1
        delay = delay_for(fails)
        con.execute("INSERT INTO throttle (key,fails,next_try,updated) VALUES (?,?,?,?) "
                    "ON CONFLICT(key) DO UPDATE SET fails=excluded.fails, next_try=excluded.next_try, updated=excluded.updated",
                    (key, fails, now + delay, int(now)))
    return fails


def throttle_ok(key):
    with _lock:
        db().execute("DELETE FROM throttle WHERE key=?", (key,))


# ---------- sessions ----------

def create_session(user_id, stage, ip, ua, data=None):
    sid = new_token(32)
    now = int(time.time())
    with _lock:
        db().execute("INSERT INTO sessions (sid,user_id,stage,csrf,created,seen,ip,ua,data) VALUES (?,?,?,?,?,?,?,?,?)",
                     (h("s:" + sid), user_id, stage, new_token(24), now, now, ip[:64], ua[:200], json.dumps(data or {})))
    return sid


def load_session(sid):
    """A session by cookie or None. An expired one is deleted. The stage field: pending / setup / full."""
    if not sid or len(sid) > 100:
        return None
    return _load_by_key(h("s:" + sid))


def _load_by_key(key):
    now = int(time.time())
    with _lock:
        row = db().execute("SELECT s.*, u.username, u.role, u.active, u.blocked, u.vpn FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.sid=?", (key,)).fetchone()
        if not row:
            return None
        limit_idle = PENDING_SECONDS if row["stage"] != "full" else IDLE_SECONDS
        limit_abs = PENDING_SECONDS * 3 if row["stage"] != "full" else ABSOLUTE_SECONDS
        if now - row["seen"] > limit_idle or now - row["created"] > limit_abs or row["blocked"]:
            db().execute("DELETE FROM sessions WHERE sid=?", (key,))
            return None
        if row["stage"] == "full" and not row["active"]:
            db().execute("DELETE FROM sessions WHERE sid=?", (key,))
            return None
        locked = row["stage"] == "full" and now - row["seen"] > LOCK_SECONDS
        if not locked and now - row["seen"] > 30:                     # a locked session does not extend the activity time
            db().execute("UPDATE sessions SET seen=? WHERE sid=?", (now, key))
    s = dict(row)
    s["locked"] = locked
    s["data"] = json.loads(s["data"] or "{}")
    s["key"] = key
    return s


def unlock_session(key):
    """The 2FA code was entered: the session is open again."""
    with _lock:
        db().execute("UPDATE sessions SET seen=? WHERE sid=?", (int(time.time()), key))


def update_session_data(key, data):
    with _lock:
        db().execute("UPDATE sessions SET data=? WHERE sid=?", (json.dumps(data), key))


def delete_session(key):
    with _lock:
        db().execute("DELETE FROM sessions WHERE sid=?", (key,))


def delete_user_sessions(user_id, except_key=None):
    with _lock:
        if except_key:
            db().execute("DELETE FROM sessions WHERE user_id=? AND sid<>?", (user_id, except_key))
        else:
            db().execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


def delete_tg_sessions(user_id):
    """Earlier Telegram mini-app sessions of this user (a new one is created on every open)."""
    with _lock:
        db().execute("DELETE FROM sessions WHERE user_id=? AND data LIKE '%\"via\": \"tg\"%'", (user_id,))


# ---------- access keys (passkey) ----------

def passkeys(user_id):
    with _lock:
        rows = db().execute("SELECT id,cred_id,name,created,last_used FROM passkeys WHERE user_id=? ORDER BY created", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def passkey_by_cred(cred_id):
    with _lock:
        return db().execute("SELECT * FROM passkeys WHERE cred_id=?", (cred_id,)).fetchone()


def add_passkey(user_id, cred_id, pubkey, alg, count, name):
    with _lock:
        db().execute("INSERT INTO passkeys (user_id,cred_id,pubkey,alg,sign_count,name,created) VALUES (?,?,?,?,?,?,?)",
                     (user_id, cred_id, pubkey, alg, count, name[:60], int(time.time())))


def touch_passkey(row_id, count):
    with _lock:
        db().execute("UPDATE passkeys SET sign_count=?, last_used=? WHERE id=?", (count, int(time.time()), row_id))


def delete_passkey(user_id, row_id):
    with _lock:
        return db().execute("DELETE FROM passkeys WHERE id=? AND user_id=?", (row_id, user_id)).rowcount


def user_sessions(user_id):
    with _lock:
        rows = db().execute("SELECT sid,created,seen,ip,ua FROM sessions WHERE user_id=? AND stage='full' ORDER BY seen DESC", (user_id,)).fetchall()
    return [dict(r) for r in rows]


LOG_KEEP_DAYS = 180  # how long to keep the login log; older rows are deleted


def prune_log(keep_days=LOG_KEEP_DAYS):
    """Deletes rows older than keep_days from the login log. The log_no_delete trigger forbids deleting for all other
    code, so for the duration of the cleanup it is dropped and immediately recreated with the same definition as in the schema."""
    cutoff = int(time.time()) - keep_days * 86400
    with _lock:
        con = db()
        con.execute("DROP TRIGGER IF EXISTS log_no_delete")
        try:
            con.execute("DELETE FROM log WHERE t < ?", (cutoff,))
        finally:
            con.execute("CREATE TRIGGER IF NOT EXISTS log_no_delete BEFORE DELETE ON log "
                        "BEGIN SELECT RAISE(ABORT, 'log is append-only'); END")


def cleanup():
    now = int(time.time())
    with _lock:
        db().execute("DELETE FROM sessions WHERE seen < ?", (now - ABSOLUTE_SECONDS,))
        db().execute("DELETE FROM tokens WHERE expires < ? ", (now - 7 * 86400,))
        db().execute("DELETE FROM throttle WHERE updated < ? AND next_try < ?", (now - 86400, now))
    prune_log()


# ---------- invitations and reset links ----------

def create_token(kind, role="user", user_id=None, note="", created_by=None):
    token = new_token(24)                                  # 192 bits
    now = int(time.time())
    ttl = INVITE_SECONDS if kind == "invite" else RESET_SECONDS * 4 * 24  # administrator's 2FA reset link: 24 hours
    with _lock:
        db().execute("INSERT INTO tokens (th,kind,role,user_id,note,created_by,created,expires) VALUES (?,?,?,?,?,?,?,?)",
                     (h("t:" + token), kind, role, user_id, note[:100], created_by, now, now + ttl))
    return token


def peek_token(token):
    if not token or len(token) > 100:
        return None
    with _lock:
        row = db().execute("SELECT * FROM tokens WHERE th=?", (h("t:" + token),)).fetchone()
    if not row or row["used"] or row["expires"] < time.time():
        return None
    return dict(row)


def list_tokens():
    now = int(time.time())
    with _lock:
        rows = db().execute("SELECT t.rowid AS id, t.kind, t.role, t.note, t.created, t.expires, t.used, u.username FROM tokens t "
                            "LEFT JOIN users u ON u.id=t.user_id WHERE t.used=0 AND t.expires>? ORDER BY t.created DESC", (now,)).fetchall()
    return [dict(r) for r in rows]


def revoke_token(rowid):
    with _lock:
        return db().execute("UPDATE tokens SET used=-1 WHERE rowid=? AND used=0", (int(rowid),)).rowcount > 0
