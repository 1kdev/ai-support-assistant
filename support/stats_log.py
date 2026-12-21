"""Permanent question log for the reports ("Request topics", "Unanswered questions").

The window history (chat_log.json) lives together with the windows: if you delete a window, clear a conversation or there are more than 60 windows, the entries
disappear. Because of that the statistics "lost weight". Here every question is recorded separately and stays whatever you do with the windows.
The file is data/questions_log.json; up to 20,000 entries are kept. Entries that already lie in the window history are picked up automatically.
"""
import json
import os
import threading

import config

FILE = config.DATA_DIR / "questions_log.json"
MAX_ITEMS = 20000
_lock = threading.RLock()


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"items": []}


def _save(data):
    data["items"] = data["items"][-MAX_ITEMS:]
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def _row(mode, chat_id, e):
    return {"id": e["id"], "mode": mode, "chat": chat_id, "time": e.get("time", ""), "project": e.get("project", ""),
            "question": (e.get("question") or "")[:700], "source": e.get("source", "model"),
            "topic": e.get("topic", ""), "tone": e.get("tone", "")}


def record(mode, chat_id, entry):
    """Record of a new question (called when an answer is saved to the window history)."""
    with _lock:
        data = _load()
        if not any(i["id"] == entry["id"] for i in data["items"][-200:]):
            data["items"].append(_row(mode, chat_id, entry))
            _save(data)


def sync():
    """Pulls in entries from the window history that are not in the log yet (old entries and topics set later)."""
    from support import chat_log
    with _lock:
        data = _load()
        known = {i["id"]: i for i in data["items"]}
        changed = False
        for mode, chat, e in chat_log.iter_entries():
            have = known.get(e["id"])
            if have is None:
                row = _row(mode, chat["id"], e)
                data["items"].append(row)
                known[e["id"]] = row
                changed = True
            elif not have.get("topic") and e.get("topic"):
                have["topic"] = e["topic"]
                changed = True
        if changed:
            data["items"].sort(key=lambda i: i.get("time", ""))
            _save(data)
        return data["items"]


def all_items():
    return sync()


def set_topics(mapping):
    done = 0
    with _lock:
        data = _load()
        for i in data["items"]:
            if i["id"] in mapping and not i.get("topic"):
                i["topic"] = mapping[i["id"]]
                done += 1
        if done:
            _save(data)
    return done
