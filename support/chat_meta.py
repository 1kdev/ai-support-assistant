"""Extra data for window history entries (chat_log.json stays as it was).

Holds what chat_log does not: tokens, cost and model response time for each entry,
plus entries replaced by a repeated "Ask the model" request (the cached answer disappears from the window).
The file chat_meta.json sits next to the other data and survives a restart.
"""
import json
import os
import threading

import config

FILE = config.DATA_DIR / "chat_meta.json"
MAX_STATS = 5000      # older ones are not needed: window history is shown in chunks anyway
MAX_HIDDEN = 2000
_lock = threading.Lock()


def _load():
    data = {"stats": {}, "hidden": []}
    if FILE.exists():
        try:
            with open(FILE, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved.get("stats"), dict):
                data["stats"] = saved["stats"]
            if isinstance(saved.get("hidden"), list):
                data["hidden"] = saved["hidden"]
        except (ValueError, OSError, AttributeError):
            pass   # a corrupted file must not break the history: start clean
    return data


def _save(data):
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def set_stats(entry_id, stats):
    """Remembers the usage and response time for a history entry."""
    with _lock:
        data = _load()
        data["stats"][str(entry_id)] = stats
        while len(data["stats"]) > MAX_STATS:          # a dict keeps insertion order: the oldest go first
            data["stats"].pop(next(iter(data["stats"])))
        _save(data)


def used_sources(entry_ids):
    """Names of templates and saved answers that were already inserted into the requests of these entries."""
    stats = _load()["stats"]
    out = set()
    for i in entry_ids:
        for src in (stats.get(str(i)) or {}).get("sources") or []:
            if src.get("kind") in ("script", "saved") and src.get("title"):
                out.add(src["title"])
    return out


def hide(entry_id):
    """Hides an entry: it was replaced by a repeated model request."""
    with _lock:
        data = _load()
        key = str(entry_id)
        if key not in data["hidden"]:
            data["hidden"].append(key)
        data["hidden"] = data["hidden"][-MAX_HIDDEN:]
        _save(data)


def hidden_ids():
    """Numbers of entries replaced by a repeated request (they do not enter the conversation context)."""
    with _lock:
        return set(_load()["hidden"])


def decorate(view):
    """Takes the result of chat_log.view(...): removes hidden entries and adds stats to the rest."""
    if not isinstance(view, dict) or not isinstance(view.get("entries"), list):
        return view
    with _lock:
        data = _load()
    hidden = set(data["hidden"])
    try:
        from support import feedback
        rated = feedback.scores()                 # the rating from "Rate answer" is shown next to the entry
    except Exception:
        rated = {}
    out = []
    for entry in view["entries"]:
        key = str(entry.get("id"))
        if key in hidden:
            continue
        stats = data["stats"].get(key)
        extra = {}
        if stats:
            extra["stats"] = stats
        if key in rated:
            extra["score"] = rated[key]
        out.append({**entry, **extra} if extra else entry)
    return {**view, "entries": out}
