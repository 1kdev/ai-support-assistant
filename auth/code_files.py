"""Файлы проекта в настройках администратора: просмотр и правка кода и текстов сайта прямо из браузера.

Защита (всё сразу, а не что-то одно):
- только администратор (префикс /api/admin/ проверяет guard: роль, CSRF-токен, запрос с нашего сайта);
- только папка программы; путь проверяется после раскрытия ссылок, выйти выше нельзя;
- секреты не видны совсем: .env и другие скрытые файлы, базы (*.db), ключи, архивы, резервные копии;
- auth/ (вход и права) и data/ (рабочие данные) только для просмотра: правка входа из браузера могла бы открыть сайт;
- сохранять можно только после повторного ввода пароля и кода 2FA, разрешение живёт 15 минут и только в этой сессии;
- перед записью копия старой версии в backups/file-edits/, .py проверяется компиляцией, .json разбором;
- каждое сохранение пишется в журнал входов и приходит администратору в Telegram.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from flask import jsonify, request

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
_unlocked = {}                   # ключ сессии -> до какого времени можно сохранять (в памяти: после перезапуска снова нужен код)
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
    """Относительный путь -> (Path, отказ). Не даёт выйти из папки программы и открыть скрытое."""
    rel = (rel or "").strip().lstrip("/")
    if not rel or "\x00" in rel or "\\" in rel or len(rel) > 300:
        return None, "Неверный путь."
    path = (ROOT / rel).resolve()
    try:
        rel_real = path.relative_to(ROOT).as_posix()
    except ValueError:
        return None, "Этот файл вне папки сайта."
    if _hidden(rel) or _hidden(rel_real):
        return None, "Этот файл скрыт: в нём ключи или служебные данные."
    if path.suffix.lower() not in TEXT_EXT:
        return None, "Открываются только текстовые файлы."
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
        return jsonify({"error": "Нужен вход администратора."}), 403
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
        return jsonify({"error": "Нужен вход администратора."}), 403
    rel = request.args.get("path", "")
    path, err = _resolve(rel)
    if err:
        return jsonify({"error": err}), 404
    if not path.is_file():
        return jsonify({"error": "Файл не найден."}), 404
    if path.stat().st_size > MAX_SIZE:
        return jsonify({"error": "Файл больше 1 МБ: открыть его здесь нельзя."}), 400
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return jsonify({"error": "Это не текстовый файл."}), 400
    return jsonify({"path": rel.strip().lstrip("/"), "text": text, "sha": _sha(text), "ro": _read_only(rel.strip().lstrip("/")), "unlocked": _unlock_left()})


@bp.post("/api/admin/code/unlock")
def code_unlock():
    """Разрешить сохранение на 15 минут: текущий пароль и код 2FA (или резервный код)."""
    key, a = _key(), current()
    user = store.get_user(a["user_id"]) if key else None
    if not user:
        return jsonify({"error": "Нужен вход администратора."}), 403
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
    _alert(f"{a['username']} включил правку файлов сайта на 15 минут (IP {_ip()}).")
    return jsonify({"ok": True, "unlocked": UNLOCK_SECONDS})


@bp.post("/api/admin/code/lock")
def code_lock():
    with _lock:
        _unlocked.pop(_key(), None)
    return jsonify({"ok": True})


@bp.put("/api/admin/code/file")
def code_file_save():
    if not _unlock_left():
        return jsonify({"error": "Сначала подтвердите правку паролем и кодом 2FA.", "locked": True}), 403
    data = _body()
    rel = _str(data, "path", 300).strip().lstrip("/")
    text = data.get("text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_SIZE:
        return jsonify({"error": "Текст пустой или больше 1 МБ."}), 400
    path, err = _resolve(rel)
    if err:
        return jsonify({"error": err}), 404
    if _read_only(rel):
        return jsonify({"error": "Файлы входа (auth/) и рабочие данные (data/) здесь только для просмотра."}), 403
    if not path.is_file():
        return jsonify({"error": "Новые файлы здесь не создаются: можно только менять существующие."}), 404
    old = path.read_text(encoding="utf-8")
    if _str(data, "sha", 80) != _sha(old):
        return jsonify({"error": "Файл изменился с тех пор, как вы его открыли. Откройте заново, чтобы не затереть чужие правки."}), 409
    if old == text:
        return jsonify({"ok": True, "same": True})
    if path.suffix == ".py":
        try:
            compile(text, rel, "exec")
        except SyntaxError as e:
            return jsonify({"error": f"Ошибка в коде, строка {e.lineno}: {e.msg}. Файл не сохранён."}), 400
    elif path.suffix == ".json":
        try:
            json.loads(text)
        except ValueError as e:
            return jsonify({"error": f"Ошибка в JSON: {e}. Файл не сохранён."}), 400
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
    _alert(f"{a['username']} изменил файл {rel} (IP {_ip()}). Копия прежней версии: backups/file-edits/{backup.name}")
    return jsonify({"ok": True, "sha": _sha(text), "restart": path.suffix == ".py", "backup": backup.name})


@bp.post("/api/admin/code/restart")
def code_restart():
    """Перезапуск сайта, чтобы применились правки .py: процесс выходит, systemd поднимает его за 3 секунды."""
    if not _unlock_left():
        return jsonify({"error": "Сначала подтвердите правку паролем и кодом 2FA.", "locked": True}), 403
    _log("code_restart", True, "")
    _alert(f"{current()['username']} перезапустил сайт после правки файлов.")
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return jsonify({"ok": True})
