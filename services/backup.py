"""Backups. The archive contains the data/ folder (answer cache, window history, settings) and your texts:
rules/, kb/, examples/, scripts/ and projects.json. Keys (.env) are never copied. The search index and the model list are not copied:
they are rebuilt automatically.

Backups live in backups/ (config.BACKUP_DIR). Once a day a backup is made automatically (config.BACKUP_AUTO) and the latest
config.BACKUP_KEEP are kept. A restore first makes one more backup "just in case".
"""
import json
import os
import re
import threading
import time
import zipfile
from datetime import datetime

import config
from services.i18n import tr

FOLDERS = ("data", "rules", "kb", "examples", "scripts")
FILES = ("projects.json",)            # single files from the project root
SKIP = {"data/kb_index.json", "data/models_cache.json"}
NAME_RE = re.compile(r"^backup-\d{8}-\d{6}(?:-[a-z]+)?\.zip$")
_lock = threading.Lock()


def _dir():
    config.BACKUP_DIR.mkdir(exist_ok=True)
    return config.BACKUP_DIR


# The login database (users, sessions, keys) is not part of the backup: a restore would roll back deleted accounts,
# reset passwords and closed sessions. The name is taken from AUTH_DB, like the database itself.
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
    for rel in FILES:
        if (config.BASE_DIR / rel).is_file():
            yield config.BASE_DIR / rel, rel


def _valid(rel, data):
    """A damaged projects.json from a backup must not replace the working one: without it the site does not start."""
    if rel != "projects.json":
        return True
    from support import projects
    try:
        projects.parse(data.decode("utf-8"))
        return True
    except ValueError:                   # ProjectsError and a wrong encoding
        return False


def create(tag="manual"):
    """Makes a backup. Returns {"name", "size", "t", "files"}."""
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
    # "before restore" backups count too, but the newest ones always stay
    for old in list_backups()[keep:]:
        try:
            (_dir() / old["name"]).unlink()
        except OSError:
            pass


def path_of(name):
    if not NAME_RE.match(name or ""):
        raise ValueError(tr("Invalid backup name."))
    path = _dir() / name
    if not path.is_file():
        raise ValueError(tr("No such backup."))
    return path


def delete(name):
    path_of(name).unlink()


def last_age_hours():
    items = list_backups()
    return (time.time() - items[0]["t"]) / 3600 if items else None


def restore(name):
    """Restores files from a backup over the current ones. A backup of the current state is made first."""
    path = path_of(name)
    safety = create("restore")
    restored = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            rel = info.filename
            if info.is_dir() or rel == "backup.json":
                continue
            parts = rel.split("/")
            if (rel not in FILES and parts[0] not in FOLDERS) or ".." in parts or rel.startswith("/") or rel in SKIP or parts[-1] in _AUTH_DB_NAMES:
                continue
            target = (config.BASE_DIR / rel).resolve()
            if not str(target).startswith(str(config.BASE_DIR.resolve()) + os.sep):
                continue
            data = z.read(info)
            if not _valid(rel, data):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = str(target) + ".tmp"
            with open(tmp, "wb") as dst:
                dst.write(data)
            os.replace(tmp, target)
            restored += 1
    return {"restored": restored, "safety": safety["name"]}


def auto_if_needed():
    """Once a day a backup is made automatically. Returns the backup data if one was made."""
    if not getattr(config, "BACKUP_AUTO", True):
        return None
    age = last_age_hours()
    if age is not None and age < 24:
        return None
    return create("auto")


# ---------- answer cache: export and import ----------

def export_cache():
    return config.ANSWERS_FILE.read_bytes() if config.ANSWERS_FILE.exists() else b"[]"


def import_cache(raw):
    """Adds entries from an exported file to the cache; identical questions are not duplicated. Returns (added, skipped)."""
    from support import cache, projects
    try:
        entries = json.loads(raw)
    except ValueError:
        raise ValueError(tr("The file does not look like a cache export (not JSON)."))
    if isinstance(entries, dict):
        entries = entries.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError(tr("The file has no list of answers."))
    have = {(e["group"], e["mode"], cache.owner(e), cache._normalize(e["question"])) for e in cache.list_entries()}
    added = skipped = 0
    for e in entries:
        if not isinstance(e, dict) or not all(isinstance(e.get(k), str) and e.get(k) for k in ("group", "mode", "question", "answer")):
            skipped += 1
            continue
        project = str(e.get("project") or "")
        if project not in projects.PROJECTS or projects.group_of(project) != e["group"]:
            project = ""
        key = (e["group"], e["mode"], cache.owner({"group": e["group"], "project": project}), cache._normalize(e["question"]))
        if key in have or e["group"] not in ("apps", "nestly") or e["mode"] not in ("chat", "email"):
            skipped += 1
            continue
        cache.add(e["group"], e["mode"], e["question"], e["answer"], project)
        have.add(key)
        added += 1
    cache.assign_projects()
    return added, skipped
