"""Резервные копии. В архив попадают папка data/ (кэш ответов, история окон, настройки) и ваши тексты:
rules/, kb/, examples/, scripts/. Ключи (.env) не копируются никогда. Индекс поиска и список моделей не копируются:
они пересоздаются сами.

Копии лежат в backups/ (config.BACKUP_DIR). Раз в сутки копия делается сама (config.BACKUP_AUTO), хранятся последние
config.BACKUP_KEEP штук. Восстановление сначала делает ещё одну копию «на всякий случай».
"""
import json
import os
import re
import threading
import time
import zipfile
from datetime import datetime

import config

FOLDERS = ("data", "rules", "kb", "examples", "scripts")
SKIP = {"data/kb_index.json", "data/models_cache.json"}
NAME_RE = re.compile(r"^backup-\d{8}-\d{6}(?:-[a-z]+)?\.zip$")
_lock = threading.Lock()


def _dir():
    config.BACKUP_DIR.mkdir(exist_ok=True)
    return config.BACKUP_DIR


# База входа (пользователи, сессии, ключи) в копию не входит: восстановление откатило бы удалённые аккаунты,
# сброшенные пароли и закрытые сессии. Имя берётся из AUTH_DB, как и у самой базы.
_AUTH_DB = os.getenv("AUTH_DB", str(config.DATA_DIR / "auth.db")).rsplit("/", 1)[-1].rsplit("\\", 1)[-1] or "auth.db"
_AUTH_DB_NAMES = {_AUTH_DB, _AUTH_DB + "-wal", _AUTH_DB + "-shm", _AUTH_DB + "-journal"}


def _files():
    for folder in FOLDERS:
        root = config.BASE_DIR / folder
        if not root.exists():
            continue
        for path in root.rglob("*"):
            rel = path.relative_to(config.BASE_DIR).as_posix()
            if path.is_file() and rel not in SKIP and not path.name.endswith(".tmp") and "__pycache__" not in rel and path.name != ".DS_Store" and path.name not in _AUTH_DB_NAMES:
                yield path, rel


def create(tag="manual"):
    """Делает копию. Возвращает {"name", "size", "t", "files"}."""
    with _lock:
        name = f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}" + (f"-{tag}" if re.fullmatch(r"[a-z]+", tag or "") else "") + ".zip"
        path = _dir() / name
        tmp = str(path) + ".part"
        count = 0
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for file, rel in _files():
                try:
                    z.write(file, rel)
                    count += 1
                except OSError:
                    continue
            z.writestr("backup.json", json.dumps({"created": datetime.now().isoformat(timespec="seconds"), "files": count}))
        os.replace(tmp, path)
        prune()
        return {"name": name, "size": path.stat().st_size, "t": int(path.stat().st_mtime), "files": count}


def list_backups():
    out = []
    for p in _dir().iterdir():
        if NAME_RE.match(p.name) and p.is_file():
            st = p.stat()
            out.append({"name": p.name, "size": st.st_size, "t": int(st.st_mtime), "kind": p.stem.split("-")[3] if p.stem.count("-") >= 3 else "manual"})
    return sorted(out, key=lambda b: -b["t"])


def prune():
    keep = max(1, int(getattr(config, "BACKUP_KEEP", 14)))
    # копии «до восстановления» тоже считаются, но самые свежие всегда остаются
    for old in list_backups()[keep:]:
        try:
            (_dir() / old["name"]).unlink()
        except OSError:
            pass


def path_of(name):
    if not NAME_RE.match(name or ""):
        raise ValueError("Неверное имя копии.")
    path = _dir() / name
    if not path.is_file():
        raise ValueError("Такой копии нет.")
    return path


def delete(name):
    path_of(name).unlink()


def last_age_hours():
    items = list_backups()
    return (time.time() - items[0]["t"]) / 3600 if items else None


def restore(name):
    """Восстанавливает файлы из копии поверх текущих. Сначала делается копия текущего состояния."""
    path = path_of(name)
    safety = create("restore")
    restored = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            rel = info.filename
            if info.is_dir() or rel == "backup.json":
                continue
            parts = rel.split("/")
            if parts[0] not in FOLDERS or ".." in parts or rel.startswith("/") or rel in SKIP or parts[-1] in _AUTH_DB_NAMES:
                continue
            target = (config.BASE_DIR / rel).resolve()
            if not str(target).startswith(str(config.BASE_DIR.resolve()) + os.sep):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = str(target) + ".tmp"
            with z.open(info) as src, open(tmp, "wb") as dst:
                dst.write(src.read())
            os.replace(tmp, target)
            restored += 1
    return {"restored": restored, "safety": safety["name"]}


def auto_if_needed():
    """Раз в сутки копия делается сама. Возвращает данные копии, если она была сделана."""
    if not getattr(config, "BACKUP_AUTO", True):
        return None
    age = last_age_hours()
    if age is not None and age < 24:
        return None
    return create("auto")


# ---------- кэш ответов: выгрузка и загрузка ----------

def export_cache():
    return config.ANSWERS_FILE.read_bytes() if config.ANSWERS_FILE.exists() else b"[]"


def import_cache(raw):
    """Добавляет записи из выгруженного файла в кэш; одинаковые вопросы не дублируются. Возвращает (добавлено, пропущено)."""
    from support import cache
    try:
        entries = json.loads(raw)
    except ValueError:
        raise ValueError("Файл не похож на выгрузку кэша (не JSON).")
    if isinstance(entries, dict):
        entries = entries.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("В файле нет списка ответов.")
    have = {(e["group"], e["mode"], cache._normalize(e["question"])) for e in cache.list_entries()}
    added = skipped = 0
    for e in entries:
        if not isinstance(e, dict) or not all(isinstance(e.get(k), str) and e.get(k) for k in ("group", "mode", "question", "answer")):
            skipped += 1
            continue
        key = (e["group"], e["mode"], cache._normalize(e["question"]))
        if key in have or e["group"] not in ("apps", "nestly") or e["mode"] not in ("chat", "email"):
            skipped += 1
            continue
        cache.add(e["group"], e["mode"], e["question"], e["answer"])
        have.add(key)
        added += 1
    return added, skipped
