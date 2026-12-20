"""Обновление программы из архива (.zip) прямо из интерфейса: «Настройки → Обновление».

Как это работает:
1. Вы выбираете архив с обновлением (или даёте ссылку на него). Сайт ничего не меняет, а показывает список: какие файлы новые,
   какие изменятся, есть ли ошибки. Все .py-файлы перед установкой проверяются на синтаксис: сломанное обновление не поставится.
2. «Установить»: перед заменой старые версии файлов складываются в backups/code-ГГГГММДД-ЧЧММСС.zip (есть «Откатить»),
   файлы заменяются, и сайт сам перезапускается. Страница обновляется, когда он вернётся (около 3-5 секунд).

Что обновление может менять: app.py, папки services/, support/, study/, templates/, bot/, tools/ и README.md.
Что обновление не трогает НИКОГДА: data/ (кэш, история, настройки), rules/, kb/, examples/, scripts/ (ваши тексты), .env, backups/.
config.py не заменяется целиком: из нового config.py добавляются только отсутствующие у вас настройки, а значения, которые обновление
просит изменить, перечислены в update.json (раздел "config").

Источники архива: файл, который вы перетащили; ссылка (UPDATE_URL); репозиторий GitHub (UPDATE_REPO, UPDATE_BRANCH, ключ UPDATE_GITHUB_TOKEN в .env).
Из GitHub сайт сам видит, что вышла новая версия (сравнение с последним установленным коммитом), показывает, что изменится, и ставит по кнопке.

В архиве может лежать update.json: {"version": "2026-11-18-1", "notes": "что нового", "config": {"SCRIPTS_TOP": 10}}.
"""
import ast
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime

import config

CODE_DIRS = ("services", "support", "study", "templates", "bot", "tools", "auth", "static")
CODE_FILES = ("app.py", "README.md", "manage.py", "requirements.txt")
ALLOWED_EXT = (".py", ".html", ".js", ".css", ".md", ".txt", ".svg")
MAX_ZIP = 25 * 1024 * 1024
MAX_ENTRIES = 5000                     # файлов в архиве
MAX_UNCOMPRESSED = 200 * 1024 * 1024   # суммарный размер после распаковки (защита от zip-бомбы)
MAX_MANIFEST = 1024 * 1024
STATE_FILE = config.DATA_DIR / "update_state.json"
PENDING_FILE = config.DATA_DIR / "update_pending.zip"
CODE_BACKUP = re.compile(r"^code-\d{8}-\d{6}\.zip$")
_lock = threading.Lock()


class UpdateError(Exception):
    pass


# ---------- состояние ----------

def _state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save_state(data):
    tmp = str(STATE_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


def backups():
    """Копии кода перед обновлениями, новые первыми: [{"name", "t", "size"}]."""
    root = config.BACKUP_DIR
    rows = []
    if root.exists():
        for p in root.iterdir():
            if CODE_BACKUP.match(p.name):
                rows.append({"name": p.name, "t": int(p.stat().st_mtime), "size": p.stat().st_size})
    return sorted(rows, key=lambda r: -r["t"])


def state():
    s = _state()
    try:
        from services.version import VERSION
    except ImportError:
        VERSION = ""
    return {"code_version": VERSION, "version": VERSION or s.get("version") or "не указана", "applied": s.get("applied"), "notes": s.get("notes", ""),
            "url": getattr(config, "UPDATE_URL", "") or "", "backups": backups()[:5], "restart_ok": os.name != "nt",
            "repo": getattr(config, "UPDATE_REPO", "") or "", "branch": getattr(config, "UPDATE_BRANCH", "") or "main",
            "token_set": bool(getattr(config, "UPDATE_TOKEN", "")), "commit": (s.get("commit") or "")[:7],
            "auto": bool(getattr(config, "UPDATE_AUTO", False))}


# ---------- разбор архива ----------

def _safe_path(name):
    """Путь внутри проекта или None, если файл обновлению менять нельзя."""
    name = name.replace("\\", "/").lstrip("/")
    if not name or name.endswith("/") or ".." in name.split("/") or ":" in name.split("/")[0]:
        return None
    parts = name.split("/")
    if parts[-1].startswith(".") or "__pycache__" in parts:
        return None
    if not name.lower().endswith(ALLOWED_EXT):
        return None
    if len(parts) == 1:
        return name if name in CODE_FILES or name == "config.py" else None
    return name if parts[0] in CODE_DIRS else None


def _strip_root(names):
    """Архив с GitHub кладёт всё в одну папку («репозиторий-main/»): её убираем."""
    tops = {n.replace("\\", "/").split("/", 1)[0] for n in names if "/" in n.replace("\\", "/")}
    flat = [n for n in names if "/" not in n.replace("\\", "/") and not n.endswith("/")]
    if len(tops) == 1 and not flat:
        top = next(iter(tops))
        if top not in CODE_DIRS:
            return top + "/"
    return ""


def _read_zip(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError("Это не zip-архив или файл повреждён.")
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise UpdateError("Архив слишком большой после распаковки.")
    names = [i.filename for i in z.infolist() if not i.is_dir()]
    root = _strip_root(names)
    files, manifest = {}, {}
    for info in z.infolist():
        if info.is_dir():
            continue
        rel = info.filename.replace("\\", "/")
        if root and rel.startswith(root):
            rel = rel[len(root):]
        if rel == "update.json":
            try:
                if info.file_size > MAX_MANIFEST:
                    raise ValueError("manifest too large")
                manifest = json.loads(z.read(info).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                manifest = {}
            continue
        safe = _safe_path(rel)
        if safe and info.file_size <= 8 * 1024 * 1024:
            try:
                files[safe] = z.read(info)          # при чтении проверяется и CRC файла
            except (zipfile.BadZipFile, OSError):
                raise UpdateError("Архив повреждён: скачайте его ещё раз.")
    return files, manifest if isinstance(manifest, dict) else {}


def _sha(data):
    return hashlib.sha1(data).hexdigest()


def _config_changes(new_text, manifest):
    """Что изменится в config.py: настройки, которых у вас нет (добавятся), и значения из update.json (заменятся)."""
    path = config.BASE_DIR / "config.py"
    cur_text = path.read_text(encoding="utf-8")
    cur_names, cur_values = set(), {}
    for node in ast.parse(cur_text).body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    cur_names.add(t.id)
                    try:
                        cur_values[t.id] = ast.literal_eval(node.value)
                    except (ValueError, SyntaxError):
                        pass
    adds, lines = [], new_text.split("\n")
    for node in ast.parse(new_text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name not in cur_names:
                adds.append((name, "\n".join(lines[node.lineno - 1:node.end_lineno])))
    sets = {k: v for k, v in (manifest.get("config") or {}).items()
            if re.fullmatch(r"[A-Z][A-Z0-9_]*", str(k)) and isinstance(v, (int, float, str, bool)) and k in cur_names and cur_values.get(k) != v}   # только то, что отличается
    return adds, sets


PENDING_META = config.DATA_DIR / "update_pending.json"


def inspect(data, commit=None):
    """Разбирает архив, ничего не меняя. Возвращает описание для показа и сохраняет архив для установки.
    commit: номер коммита GitHub, из которого собран архив (запоминается как установленная версия после установки)."""
    if len(data) > MAX_ZIP:
        raise UpdateError("Архив слишком большой для обновления кода (больше 25 МБ).")
    files, manifest = _read_zip(data)
    if not files:
        raise UpdateError("В архиве нет файлов программы (app.py, services/, support/, templates/ и т.п.).")
    rows, errors = [], []
    for rel in sorted(files):
        blob = files[rel]
        if rel.endswith(".py"):
            try:
                compile(blob, rel, "exec")
            except SyntaxError as e:
                errors.append(f"{rel}: синтаксическая ошибка, строка {e.lineno}")
        target = config.BASE_DIR / rel
        if rel == "config.py":
            try:
                adds, sets = _config_changes(blob.decode("utf-8"), manifest)
            except (SyntaxError, UnicodeDecodeError, OSError):
                errors.append("config.py: не удалось разобрать")
                continue
            if adds or sets:
                rows.append({"path": "config.py", "status": "changed", "note": "добавится настроек: %d, значений поменяется: %d" % (len(adds), len(sets))})
            continue
        if not target.exists():
            rows.append({"path": rel, "status": "new", "size": len(blob)})
        elif _sha(target.read_bytes()) != _sha(blob):
            rows.append({"path": rel, "status": "changed", "size": len(blob)})
    if errors:
        raise UpdateError("Обновление не установится, в нём ошибки:\n" + "\n".join(errors))
    with _lock:
        config.DATA_DIR.mkdir(exist_ok=True)
        PENDING_FILE.write_bytes(data)
        try:
            PENDING_META.write_text(json.dumps({"commit": commit or ""}), encoding="utf-8")
        except OSError:
            pass
    return {"version": str(manifest.get("version") or ""), "notes": str(manifest.get("notes") or ""), "files": rows,
            "same": len(files) - len(rows), "token": _sha(data)[:16]}


# ---------- GitHub ----------

def _gh(path, accept="application/vnd.github+json", limit=MAX_ZIP + 1):
    repo = (getattr(config, "UPDATE_REPO", "") or "").strip()
    token = (getattr(config, "UPDATE_TOKEN", "") or "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise UpdateError("Укажите репозиторий в виде ИМЯ/РЕПО (например, 1kdev/AI-Support).")
    if not token:
        raise UpdateError("Не задан ключ GitHub: вставьте его в «Настройки → Обновление».")
    req = urllib.request.Request("https://api.github.com/repos/" + repo + path,
                                 headers={"Authorization": "Bearer " + token, "Accept": accept, "User-Agent": "AI-Support-updater",
                                          "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(limit)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise UpdateError("GitHub не принял ключ (ошибка %d): проверьте ключ и срок его действия." % e.code)
        if e.code == 404:
            raise UpdateError("Репозиторий или ветка не найдены. Проверьте название и права ключа на этот репозиторий.")
        raise UpdateError("GitHub ответил ошибкой %d." % e.code)
    except Exception as e:
        raise UpdateError("Нет связи с GitHub: " + str(e)[:120])


def check_remote():
    """Что сейчас лежит в репозитории и новее ли это установленного. Возвращает {"available", "sha", "message", "date", "current"}."""
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    info = json.loads(_gh("/commits/" + urllib.request.quote(branch, safe="")).decode("utf-8"))
    sha = info.get("sha", "")
    current = _state().get("commit", "")
    commit = info.get("commit") or {}
    return {"available": bool(sha) and sha != current, "sha": sha[:7], "full": sha, "current": current[:7],
            "message": (commit.get("message") or "").split("\n")[0][:200], "date": (commit.get("committer") or {}).get("date", ""),
            "never_installed": not current}


def inspect_remote():
    """Скачивает последнюю версию из репозитория и показывает, что изменится (как и для файла)."""
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    meta = check_remote()
    data = _gh("/zipball/" + urllib.request.quote(branch, safe=""), accept="application/vnd.github+json")
    plan = inspect(data, commit=meta["full"])
    plan["remote"] = {k: meta[k] for k in ("sha", "message", "date", "current")}
    if not plan["files"]:
        # у вас уже ровно эти файлы: версия запоминается как установленная, и «новая версия» больше не предлагается
        st = _state()
        st.update(commit=meta["full"], version=plan.get("version") or st.get("version", ""), notes=plan.get("notes") or st.get("notes", ""))
        _save_state(st)
    return plan


def apply_seed():
    """Первая настройка без ручного ввода: файл data/update_seed.json (репозиторий, ветка, ключ) применяется один раз и удаляется.
    Ключ уходит в .env, а не в файлы программы и не в репозиторий."""
    seed = config.DATA_DIR / "update_seed.json"
    if not seed.exists():
        return False
    try:
        data = json.loads(seed.read_text(encoding="utf-8"))
        from services import settings
        if data.get("token"):
            save_token(str(data["token"]))
        fields = {k: str(data[v]) for k, v in (("UPDATE_REPO", "repo"), ("UPDATE_BRANCH", "branch")) if data.get(v)}
        if fields:
            settings.save(fields)
        seed.unlink()
        return True
    except Exception:
        return False


def save_token(token):
    """Ключ GitHub для обновлений: в .env (рядом с ключом OpenRouter), в repo он не попадает."""
    from dotenv import set_key
    from services import settings
    token = (token or "").strip()
    if token:
        set_key(str(settings.ENV_FILE), "UPDATE_GITHUB_TOKEN", token)
        os.environ["UPDATE_GITHUB_TOKEN"] = token
        config.UPDATE_TOKEN = token


def notify_if_new():
    """Раз в проход фоновых дел: если в репозитории новая версия, один раз сообщает уведомлением. Ошибки тихие."""
    if not (getattr(config, "UPDATE_REPO", "") and getattr(config, "UPDATE_TOKEN", "")):
        return
    try:
        info = check_remote()
    except UpdateError:
        return
    st = _state()
    if not info["available"]:
        return
    from services import events
    if getattr(config, "UPDATE_AUTO", False) and st.get("auto_tried") != info["full"]:
        # автоустановка: одна попытка на версию (если что-то не так, повторов нет), только если в новой версии нет ошибок
        st["auto_tried"] = info["full"]
        _save_state(st)
        try:
            plan = inspect_remote()
            if plan["files"]:
                apply(plan["token"])
                events.push("Обновление установлено автоматически: " + (info["message"] or info["sha"]) + ". Сайт перезапускается.", {"settings": "update"}, "ok")
                restart(delay=2.0)
            return
        except Exception as e:
            events.push("Не удалось установить обновление автоматически: " + str(e)[:150] + ". Поставьте его вручную в «Обновление».", {"settings": "update"}, "warn")
            return
    if st.get("notified") != info["full"]:
        events.push("Вышло обновление программы: " + (info["message"] or info["sha"]), {"settings": "update"}, "info")
        st = _state()
        st["notified"] = info["full"]
        _save_state(st)


def _public_host(host):
    """Отклоняет адреса внутренней сети, loopback, link-local и служебные: обновление не должно ходить внутрь."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise UpdateError("Не удалось разрешить имя хоста.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise UpdateError("Ссылка ведёт на внутренний или служебный адрес, это запрещено.")


def _check_update_url(url):
    from urllib.parse import urlsplit
    parts = urlsplit(url or "")
    if parts.scheme != "https":
        raise UpdateError("Ссылка должна начинаться с https://")
    if not parts.hostname:
        raise UpdateError("Ссылка без адреса хоста.")
    _public_host(parts.hostname)


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """Каждый редирект проверяется заново: публичный адрес не должен перенаправить на внутренний."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_update_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def inspect_url(url):
    _check_update_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "AI-Support-updater"})
    opener = urllib.request.build_opener(_CheckedRedirect, urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            data = r.read(MAX_ZIP + 1)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError("Не удалось скачать обновление: " + str(e)[:120])
    return inspect(data)


# ---------- установка ----------

def _write(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".upd"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.replace(tmp, path)


def _apply_config(new_text, manifest):
    path = config.BASE_DIR / "config.py"
    text = path.read_text(encoding="utf-8")
    adds, sets = _config_changes(new_text, manifest)
    lines = text.split("\n")
    for node in reversed(ast.parse(text).body):               # с конца, чтобы номера строк не съезжали
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in sets:
            name = node.targets[0].id
            tail = ""
            m = re.search(r"\s+#.*$", lines[node.end_lineno - 1])
            if m and node.lineno == node.end_lineno:
                tail = m.group(0)                                # комментарий в конце строки остаётся
            lines[node.lineno - 1:node.end_lineno] = [f"{name} = {sets[name]!r}{tail}"]
    if adds:
        lines += ["", "# --- добавлено обновлением " + datetime.now().strftime("%Y-%m-%d") + " ---"] + [block for _, block in adds]
    out = "\n".join(lines)
    compile(out, "config.py", "exec")                             # результат обязан быть рабочим Python
    _write(path, out.encode("utf-8"))
    return len(adds), len(sets)


def apply(token):
    """Устанавливает архив, который показали в inspect. Возвращает {"applied", "backup", "version"}; потом нужен перезапуск (restart())."""
    with _lock:
        if not PENDING_FILE.exists():
            raise UpdateError("Нет подготовленного обновления: выберите архив заново.")
        data = PENDING_FILE.read_bytes()
        if token and _sha(data)[:16] != token:
            raise UpdateError("Архив изменился после проверки: выберите его заново.")
        files, manifest = _read_zip(data)
        for rel, blob in files.items():                           # повторная проверка перед записью
            if rel.endswith(".py"):
                compile(blob, rel, "exec")
        changed = [r for r in sorted(files) if r != "config.py" and (not (config.BASE_DIR / r).exists() or _sha((config.BASE_DIR / r).read_bytes()) != _sha(files[r]))]
        config.BACKUP_DIR.mkdir(exist_ok=True)
        name = "code-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip"
        with zipfile.ZipFile(config.BACKUP_DIR / name, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in changed + ["config.py"]:
                src = config.BASE_DIR / rel
                if src.exists():
                    z.write(src, rel)
            z.writestr("_new_files.json", json.dumps([r for r in changed if not (config.BASE_DIR / r).exists()]))
        for rel in changed:
            _write(config.BASE_DIR / rel, files[rel])
        if "requirements.txt" in changed:                         # новые библиотеки ставятся до перезапуска, иначе сайт не поднимется
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(config.BASE_DIR / "requirements.txt")],
                               timeout=600, check=False, capture_output=True)
            except Exception:
                pass
        cfg = (0, 0)
        if "config.py" in files:
            cfg = _apply_config(files["config.py"].decode("utf-8"), manifest)
        for old in backups()[8:]:                                 # хранятся последние 8 копий кода
            try:
                (config.BACKUP_DIR / old["name"]).unlink()
            except OSError:
                pass
        try:
            PENDING_FILE.unlink()
        except OSError:
            pass
        commit = ""
        try:
            commit = json.loads(PENDING_META.read_text(encoding="utf-8")).get("commit", "")
            PENDING_META.unlink()
        except (OSError, ValueError):
            pass
        old_state = _state()
        _save_state({"version": str(manifest.get("version") or datetime.now().strftime("%Y-%m-%d %H:%M")), "applied": int(time.time()),
                     "notes": str(manifest.get("notes") or ""), "backup": name,
                     "commit": commit or old_state.get("commit", ""), "notified": old_state.get("notified", "")})
        return {"applied": len(changed) + (1 if cfg != (0, 0) else 0), "backup": name, "config": cfg,
                "version": _state().get("version")}


def rollback(name=None):
    """Возвращает файлы из копии, сделанной перед обновлением (последней или выбранной). Файлы, которые добавило обновление, удаляются."""
    with _lock:
        rows = backups()
        if not rows:
            raise UpdateError("Копий кода пока нет: откатывать нечего.")
        name = name if name and CODE_BACKUP.match(name) and any(r["name"] == name for r in rows) else rows[0]["name"]
        path = config.BACKUP_DIR / name
        with zipfile.ZipFile(path) as z:
            new_files = json.loads(z.read("_new_files.json").decode("utf-8")) if "_new_files.json" in z.namelist() else []
            restored = []
            for info in z.infolist():
                rel = info.filename
                if rel == "_new_files.json" or not (_safe_path(rel) or rel == "config.py"):
                    continue
                _write(config.BASE_DIR / rel, z.read(info))
                restored.append(rel)
        for rel in new_files:
            if _safe_path(rel):
                try:
                    (config.BASE_DIR / rel).unlink()
                except OSError:
                    pass
        _save_state({"version": "восстановлена копия " + name, "applied": int(time.time()), "notes": ""})
        return {"restored": len(restored), "name": name}


def restart(delay=1.2):
    """Перезапускает сайт тем же способом, каким он запущен. Вызывается после ответа браузеру (отдельный поток)."""
    def go():
        time.sleep(delay)
        try:
            sys.stdout.flush()
            if os.name == "nt":
                subprocess.Popen([sys.executable] + sys.argv)
                os._exit(0)
            # Слушающий сокет сервера остаётся открытым при exec, и новый процесс не может занять порт («Address already in use»).
            # Закрывать ВСЕ дескрипторы подряд нельзя: на macOS системные библиотеки держат «охраняемые» дескрипторы,
            # и их закрытие убивает процесс сигналом (в консоли только «Killed»). Поэтому снимается наследование
            # у сокетов Python: при exec ОС закроет их сама.
            import gc, socket
            for obj in gc.get_objects():
                try:
                    if isinstance(obj, socket.socket) and obj.fileno() >= 0:      # только сокеты самого Python: системные дескрипторы не трогаем
                        obj.set_inheritable(False)
                except Exception:
                    pass
            print("Перезапуск сайта после обновления…", flush=True)
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception as e:
            print("Не удалось перезапустить сайт сам (%s). Запустите его вручную: python app.py" % e, flush=True)
    threading.Thread(target=go, daemon=True).start()
