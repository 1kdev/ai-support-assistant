"""Program update from an archive (.zip) right from the UI: "Settings -> Update".

How it works:
1. You choose an archive with the update (or give a link to it). The site changes nothing yet, it shows a list: which files are new,
   which will change, whether there are errors. All .py files are syntax-checked before installing: a broken update will not be installed.
2. "Install": before replacing, the old versions of the files are put into backups/code-YYYYMMDD-HHMMSS.zip (there is a "Roll back"),
   the files are replaced and the site restarts itself. The page refreshes when it is back (about 3-5 seconds).

What an update may change: app.py, the services/, support/, study/, templates/, bot/, tools/ folders and README.md.
What an update NEVER touches: data/ (cache, history, settings), rules/, kb/, examples/, scripts/ (your texts), .env, backups/.
config.py is not replaced as a whole: only settings you do not have yet are added from the new config.py, and the values the update
asks to change are listed in update.json (the "config" section).

Archive sources: a file you dragged in; a link (UPDATE_URL); a GitHub repository (UPDATE_REPO, UPDATE_BRANCH, key UPDATE_GITHUB_TOKEN in .env).
From GitHub the site itself sees that a new version is out (compared with the last installed commit), shows what will change and installs on a button press.

The archive may contain update.json: {"version": "2026-11-18-1", "notes": "what is new", "config": {"SCRIPTS_TOP": 10}}.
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
from services.i18n import tr

CODE_DIRS = ("services", "support", "study", "templates", "bot", "tools", "auth", "static")
CODE_FILES = ("app.py", "README.md", "manage.py", "requirements.txt")
ALLOWED_EXT = (".py", ".html", ".js", ".css", ".md", ".txt", ".svg")
MAX_ZIP = 25 * 1024 * 1024
MAX_ENTRIES = 5000                     # files in the archive
MAX_UNCOMPRESSED = 200 * 1024 * 1024   # total size after unpacking (zip bomb protection)
MAX_MANIFEST = 1024 * 1024
STATE_FILE = config.DATA_DIR / "update_state.json"
PENDING_FILE = config.DATA_DIR / "update_pending.zip"
CODE_BACKUP = re.compile(r"^code-\d{8}-\d{6}\.zip$")
_lock = threading.Lock()


class UpdateError(Exception):
    pass


# ---------- state ----------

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


def _version_label(v):
    """Display form of a stored version; "restored backup NAME" is stored in English and translated here."""
    if isinstance(v, str) and v.startswith("restored backup "):
        return tr("restored backup {name}", name=v[len("restored backup "):])
    return v


def backups():
    """Code backups made before updates, newest first: [{"name", "t", "size"}]."""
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
    return {"code_version": VERSION, "version": VERSION or _version_label(s.get("version")) or tr("not specified"), "applied": s.get("applied"), "notes": s.get("notes", ""),
            "url": getattr(config, "UPDATE_URL", "") or "", "backups": backups()[:5], "restart_ok": os.name != "nt",
            "repo": getattr(config, "UPDATE_REPO", "") or "", "branch": getattr(config, "UPDATE_BRANCH", "") or "main",
            "token_set": bool(getattr(config, "UPDATE_TOKEN", "")), "commit": (s.get("commit") or "")[:7],
            "auto": bool(getattr(config, "UPDATE_AUTO", False))}


# ---------- archive analysis ----------

def _safe_path(name):
    """A path inside the project, or None if the update is not allowed to change the file."""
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
    """A GitHub archive puts everything into one folder ("repository-main/"): we strip it."""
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
        raise UpdateError(tr("This is not a zip archive or the file is corrupted."))
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise UpdateError(tr("The archive is too large after unpacking."))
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
                files[safe] = z.read(info)          # the file CRC is checked on reading as well
            except (zipfile.BadZipFile, OSError):
                raise UpdateError(tr("The archive is corrupted: download it again."))
    return files, manifest if isinstance(manifest, dict) else {}


def _sha(data):
    return hashlib.sha1(data).hexdigest()


def _config_changes(new_text, manifest):
    """What will change in config.py: settings you do not have (will be added) and values from update.json (will be replaced)."""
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
            if re.fullmatch(r"[A-Z][A-Z0-9_]*", str(k)) and isinstance(v, (int, float, str, bool)) and k in cur_names and cur_values.get(k) != v}   # only what differs
    return adds, sets


PENDING_META = config.DATA_DIR / "update_pending.json"


def inspect(data, commit=None):
    """Analyses the archive without changing anything. Returns a description to show and saves the archive for installing.
    commit: the GitHub commit the archive was built from (remembered as the installed version after installing)."""
    if len(data) > MAX_ZIP:
        raise UpdateError(tr("The archive is too large for a code update (over 25 MB)."))
    files, manifest = _read_zip(data)
    if not files:
        raise UpdateError(tr("The archive has no program files (app.py, services/, support/, templates/ etc.)."))
    rows, errors = [], []
    for rel in sorted(files):
        blob = files[rel]
        if rel.endswith(".py"):
            try:
                compile(blob, rel, "exec")
            except SyntaxError as e:
                errors.append(tr("{path}: syntax error, line {line}", path=rel, line=e.lineno))
        target = config.BASE_DIR / rel
        if rel == "config.py":
            try:
                adds, sets = _config_changes(blob.decode("utf-8"), manifest)
            except (SyntaxError, UnicodeDecodeError, OSError):
                errors.append(tr("config.py: could not be parsed"))
                continue
            if adds or sets:
                rows.append({"path": "config.py", "status": "changed", "note": tr("settings to be added: {added}, values to be changed: {changed}", added=len(adds), changed=len(sets))})
            continue
        if not target.exists():
            rows.append({"path": rel, "status": "new", "size": len(blob)})
        elif _sha(target.read_bytes()) != _sha(blob):
            rows.append({"path": rel, "status": "changed", "size": len(blob)})
    if errors:
        raise UpdateError(tr("The update cannot be installed, it has errors:") + "\n" + "\n".join(errors))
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
        raise UpdateError(tr("Specify the repository as NAME/REPO (for example, 1kdev/AI-Support)."))
    if not token:
        raise UpdateError(tr("The GitHub key is not set: paste it in Settings -> Update."))
    req = urllib.request.Request("https://api.github.com/repos/" + repo + path,
                                 headers={"Authorization": "Bearer " + token, "Accept": accept, "User-Agent": "AI-Support-updater",
                                          "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(limit)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise UpdateError(tr("GitHub did not accept the key (error {code}): check the key and its expiry date.", code=e.code))
        if e.code == 404:
            raise UpdateError(tr("Repository or branch not found. Check the name and the key permissions for this repository."))
        raise UpdateError(tr("GitHub returned error {code}.", code=e.code))
    except Exception as e:
        raise UpdateError(tr("Cannot reach GitHub: {err}", err=str(e)[:120]))


def check_remote():
    """What is in the repository now and whether it is newer than the installed one. Returns {"available", "sha", "message", "date", "current"}."""
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    info = json.loads(_gh("/commits/" + urllib.request.quote(branch, safe="")).decode("utf-8"))
    sha = info.get("sha", "")
    current = _state().get("commit", "")
    commit = info.get("commit") or {}
    return {"available": bool(sha) and sha != current, "sha": sha[:7], "full": sha, "current": current[:7],
            "message": (commit.get("message") or "").split("\n")[0][:200], "date": (commit.get("committer") or {}).get("date", ""),
            "never_installed": not current}


def inspect_remote():
    """Downloads the latest version from the repository and shows what will change (as for a file)."""
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    meta = check_remote()
    data = _gh("/zipball/" + urllib.request.quote(branch, safe=""), accept="application/vnd.github+json")
    plan = inspect(data, commit=meta["full"])
    plan["remote"] = {k: meta[k] for k in ("sha", "message", "date", "current")}
    if not plan["files"]:
        # you already have exactly these files: the version is remembered as installed and a "new version" is no longer offered
        st = _state()
        st.update(commit=meta["full"], version=plan.get("version") or st.get("version", ""), notes=plan.get("notes") or st.get("notes", ""))
        _save_state(st)
    return plan


def apply_seed():
    """First set-up without manual input: the data/update_seed.json file (repository, branch, key) is applied once and deleted.
    The key goes to .env, not into the program files or the repository."""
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
    """GitHub key for updates: stored in .env (next to the OpenRouter key), never committed to the repo."""
    from dotenv import set_key
    from services import settings
    token = (token or "").strip()
    if token:
        set_key(str(settings.ENV_FILE), "UPDATE_GITHUB_TOKEN", token)
        os.environ["UPDATE_GITHUB_TOKEN"] = token
        config.UPDATE_TOKEN = token


def notify_if_new():
    """Once per background pass: if the repository has a new version, reports it once with a notification. Errors are silent."""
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
        # auto-install: one attempt per version (if something is wrong there are no retries), only if the new version has no errors
        st["auto_tried"] = info["full"]
        _save_state(st)
        try:
            plan = inspect_remote()
            if plan["files"]:
                apply(plan["token"])
                events.push("Update installed automatically: {what}. The site is restarting.", {"settings": "update"}, "ok", what=info["message"] or info["sha"])
                restart(delay=2.0)
            return
        except Exception as e:
            events.push("Could not install the update automatically: {err}. Install it manually under Update.", {"settings": "update"}, "warn", err=str(e)[:150])
            return
    if st.get("notified") != info["full"]:
        events.push("A program update is available: {what}", {"settings": "update"}, "info", what=info["message"] or info["sha"])
        st = _state()
        st["notified"] = info["full"]
        _save_state(st)


def _public_host(host):
    """Rejects internal network, loopback, link-local and service addresses: the updater must not reach inside."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise UpdateError(tr("Could not resolve the host name."))
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise UpdateError(tr("The link points to an internal or service address, which is forbidden."))


def _check_update_url(url):
    from urllib.parse import urlsplit
    parts = urlsplit(url or "")
    if parts.scheme != "https":
        raise UpdateError(tr("The link must start with https://"))
    if not parts.hostname:
        raise UpdateError(tr("The link has no host address."))
    _public_host(parts.hostname)


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """Every redirect is checked again: a public address must not redirect to an internal one."""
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
        raise UpdateError(tr("Could not download the update: {err}", err=str(e)[:120]))
    return inspect(data)


# ---------- installation ----------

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
    for node in reversed(ast.parse(text).body):               # from the end so that line numbers do not shift
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in sets:
            name = node.targets[0].id
            tail = ""
            m = re.search(r"\s+#.*$", lines[node.end_lineno - 1])
            if m and node.lineno == node.end_lineno:
                tail = m.group(0)                                # the trailing comment on the line stays
            lines[node.lineno - 1:node.end_lineno] = [f"{name} = {sets[name]!r}{tail}"]
    if adds:
        lines += ["", "# --- added by the update " + datetime.now().strftime("%Y-%m-%d") + " ---"] + [block for _, block in adds]
    out = "\n".join(lines)
    compile(out, "config.py", "exec")                             # the result must be valid Python
    _write(path, out.encode("utf-8"))
    return len(adds), len(sets)


def apply(token):
    """Installs the archive that inspect showed. Returns {"applied", "backup", "version"}; a restart (restart()) is needed afterwards."""
    with _lock:
        if not PENDING_FILE.exists():
            raise UpdateError(tr("There is no prepared update: choose the archive again."))
        data = PENDING_FILE.read_bytes()
        if token and _sha(data)[:16] != token:
            raise UpdateError(tr("The archive changed after the check: choose it again."))
        files, manifest = _read_zip(data)
        for rel, blob in files.items():                           # re-check before writing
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
        if "requirements.txt" in changed:                         # new libraries are installed before the restart, otherwise the site will not come up
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(config.BASE_DIR / "requirements.txt")],
                               timeout=600, check=False, capture_output=True)
            except Exception:
                pass
        cfg = (0, 0)
        if "config.py" in files:
            cfg = _apply_config(files["config.py"].decode("utf-8"), manifest)
        for old in backups()[8:]:                                 # the last 8 code backups are kept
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
    """Restores files from the backup made before an update (the latest or the chosen one). Files the update added are deleted."""
    with _lock:
        rows = backups()
        if not rows:
            raise UpdateError(tr("There are no code backups yet: nothing to roll back."))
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
        _save_state({"version": "restored backup " + name, "applied": int(time.time()), "notes": ""})
        return {"restored": len(restored), "name": name}


def restart(delay=1.2):
    """Restarts the site the same way it was started. Called after the answer is sent to the browser (separate thread)."""
    def go():
        time.sleep(delay)
        try:
            sys.stdout.flush()
            if os.name == "nt":
                subprocess.Popen([sys.executable] + sys.argv)
                os._exit(0)
            # The server's listening socket stays open across exec, and the new process cannot take the port ("Address already in use").
            # Closing ALL descriptors blindly is not allowed: on macOS system libraries hold "guarded" descriptors,
            # and closing them kills the process with a signal (the console only says "Killed"). So inheritance is removed
            # from Python sockets instead: the OS closes them itself on exec.
            import gc, socket
            for obj in gc.get_objects():
                try:
                    if isinstance(obj, socket.socket) and obj.fileno() >= 0:      # Python's own sockets only: we do not touch system descriptors
                        obj.set_inheritable(False)
                except Exception:
                    pass
            print("Restarting the site after the update...", flush=True)
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception as e:
            print("Could not restart the site by itself (%s). Start it manually: python app.py" % e, flush=True)
    threading.Thread(target=go, daemon=True).start()
