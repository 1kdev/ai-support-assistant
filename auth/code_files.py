"""Project files in the administrator settings: viewing and editing the site's code and texts right from the browser.

Protection (everything at once, not just one measure):
- administrator only (the /api/admin/ prefix is checked by the guard: role, CSRF token, request from our own site);
- only the program folder; the path is checked after resolving links, going above it is impossible;
- secrets are not visible at all: .env and other hidden files, databases (*.db), keys, archives, backups;
- auth/ (login and permissions) and data/ (working data) are view-only: editing login from the browser could open the site;
- saving is possible only after re-entering the password and 2FA code, the permission lives 15 minutes and only in this session;
- before writing, a copy of the old version goes to backups/file-edits/, .py is checked by compiling, .json by parsing;
- every save is written to the login log and sent to the administrator in Telegram.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from flask import jsonify, request

from services.i18n import tr

from . import store
from .web import _alert, _body, _ip, _reauth, _str, _ua, bp, current

ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = ROOT / "backups" / "file-edits"
TEXT_EXT = {".py", ".md", ".txt", ".js", ".css", ".html", ".json", ".jsonl", ".svg", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sh"}
HIDDEN_DIRS = {"backups", "__pycache__", "node_modules", "venv", ".git"}
HIDDEN_EXT = {".db", ".sqlite", ".sqlite3", ".key", ".pem", ".p12", ".crt", ".zip", ".gz", ".tar", ".pyc"}
READ_ONLY = ("auth/", "data/")
MAX_SIZE = 1_000_000
UNLOCK_SECONDS = 15 * 60
_unlocked = {}                   # session key -> until when saving is allowed (in memory: after a restart the code is needed again)
_lock = threading.Lock()


def _hidden(rel):
    parts = rel.split("/")
    if any(p.startswith(".") for p in parts) or any(p in HIDDEN_DIRS for p in parts[:-1]):
        return True
    name = parts[-1].lower()
    if any(name.endswith(e) or (e + "-") in name for e in HIDDEN_EXT):        # auth.db, auth.db-wal, auth.db-shm
        return True
    return any(w in name for w in ("secret", "token", "credential", "passwd"))


def _resolve(rel):
    """Relative path -> (Path, refusal). Prevents leaving the program folder and opening hidden files."""
    rel = (rel or "").strip().lstrip("/")
    if not rel or "\x00" in rel or "\\" in rel or len(rel) > 300:
        return None, tr("Invalid path.")
    path = (ROOT / rel).resolve()
    try:
        rel_real = path.relative_to(ROOT).as_posix()
    except ValueError:
        return None, tr("This file is outside the site folder.")
    if _hidden(rel) or _hidden(rel_real):
        return None, tr("This file is hidden: it holds keys or service data.")
    if path.suffix.lower() not in TEXT_EXT:
        return None, tr("Only text files can be opened.")
    return path, ""


def _read_only(rel):
    return rel.startswith(READ_ONLY)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _key():
    a = current() or {}
    return "" if a.get("internal") else a.get("key", "")


def _unlock_left():
    with _lock:
        return max(0, int(_unlocked.get(_key(), 0) - time.time()))


def _log(event, ok, detail):
    a = current() or {}
    store.log_event(event, ok, a.get("user_id"), a.get("username", ""), _ip(), _ua(), detail[:300])


@bp.get("/api/admin/code/tree")
def code_tree():
    if not _key():
        return jsonify({"error": tr("Administrator login required.")}), 403
    files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in HIDDEN_DIRS)
        for f in sorted(filenames):
            p = Path(dirpath) / f
            rel = p.relative_to(ROOT).as_posix()
            if p.is_symlink() or _hidden(rel) or p.suffix.lower() not in TEXT_EXT:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            files.append({"path": rel, "size": st.st_size, "mtime": int(st.st_mtime), "ro": _read_only(rel)})
    files.sort(key=lambda x: (x["path"].count("/") > 0, x["path"]))
    return jsonify({"files": files, "unlocked": _unlock_left()})


@bp.get("/api/admin/code/file")
def code_file_get():
    if not _key():
        return jsonify({"error": tr("Administrator login required.")}), 403
    rel = request.args.get("path", "")
    path, err = _resolve(rel)
    if err:
        return jsonify({"error": err}), 404
    if not path.is_file():
        return jsonify({"error": tr("File not found.")}), 404
    if path.stat().st_size > MAX_SIZE:
        return jsonify({"error": tr("The file is larger than 1 MB: it cannot be opened here.")}), 400
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return jsonify({"error": tr("This is not a text file.")}), 400
    return jsonify({"path": rel.strip().lstrip("/"), "text": text, "sha": _sha(text), "ro": _read_only(rel.strip().lstrip("/")), "unlocked": _unlock_left()})


@bp.post("/api/admin/code/unlock")
def code_unlock():
    """Allow saving for 15 minutes: current password and 2FA code (or a backup code)."""
    key, a = _key(), current()
    user = store.get_user(a["user_id"]) if key else None
    if not user:
        return jsonify({"error": tr("Administrator login required.")}), 403
    err = _reauth(user, _body())
    if err:
        _log("code_unlock", False, err)
        return jsonify({"error": err}), 403
    with _lock:
        now = time.time()
        for k in [k for k, t in _unlocked.items() if t < now]:
            _unlocked.pop(k, None)
        _unlocked[key] = now + UNLOCK_SECONDS
    _log("code_unlock", True, "")
    _alert(tr("{user} enabled editing of site files for 15 minutes (IP {ip}).", user=a["username"], ip=_ip()))
    return jsonify({"ok": True, "unlocked": UNLOCK_SECONDS})


@bp.post("/api/admin/code/lock")
def code_lock():
    with _lock:
        _unlocked.pop(_key(), None)
    return jsonify({"ok": True})


@bp.put("/api/admin/code/file")
def code_file_save():
    if not _unlock_left():
        return jsonify({"error": tr("First confirm editing with your password and 2FA code."), "locked": True}), 403
    data = _body()
    rel = _str(data, "path", 300).strip().lstrip("/")
    text = data.get("text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_SIZE:
        return jsonify({"error": tr("The text is empty or larger than 1 MB.")}), 400
    path, err = _resolve(rel)
    if err:
        return jsonify({"error": err}), 404
    if _read_only(rel):
        return jsonify({"error": tr("Login files (auth/) and working data (data/) are view-only here.")}), 403
    if not path.is_file():
        return jsonify({"error": tr("New files cannot be created here: only existing ones can be changed.")}), 404
    old = path.read_text(encoding="utf-8")
    if _str(data, "sha", 80) != _sha(old):
        return jsonify({"error": tr("The file has changed since you opened it. Open it again so you do not overwrite someone else's edits.")}), 409
    if old == text:
        return jsonify({"ok": True, "same": True})
    if path.suffix == ".py":
        try:
            compile(text, rel, "exec")
        except SyntaxError as e:
            return jsonify({"error": tr("Code error, line {line}: {msg}. The file was not saved.", line=e.lineno, msg=e.msg)}), 400
    elif path.suffix == ".json":
        try:
            json.loads(text)
        except ValueError as e:
            return jsonify({"error": tr("JSON error: {err}. The file was not saved.", err=e)}), 400
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(BACKUP_DIR, 0o700)
    backup = BACKUP_DIR / (time.strftime("%Y%m%d-%H%M%S-") + rel.replace("/", "__"))
    backup.write_text(old, encoding="utf-8")
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)
    a = current()
    _log("code_save", True, rel)
    _alert(tr("{user} changed file {path} (IP {ip}). Copy of the previous version: backups/file-edits/{backup}", user=a["username"], path=rel, ip=_ip(), backup=backup.name))
    return jsonify({"ok": True, "sha": _sha(text), "restart": path.suffix == ".py", "backup": backup.name})


@bp.post("/api/admin/code/restart")
def code_restart():
    """Restart the site so that .py edits take effect: the process exits and systemd brings it back within 3 seconds."""
    if not _unlock_left():
        return jsonify({"error": tr("First confirm editing with your password and 2FA code."), "locked": True}), 403
    _log("code_restart", True, "")
    _alert(tr("{user} restarted the site after editing files.", user=current()["username"]))
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return jsonify({"ok": True})
