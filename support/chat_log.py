"""Conversation history by mode ("chat" and "email"), with several windows in each.

Stored in the file chat_log.json. For model requests it can supply
the window context or the reply chain of a specific message.
"""
import json
import os
import threading
import uuid
from datetime import datetime, timedelta

import config
from services.i18n import tr

FILE = config.DATA_DIR / "chat_log.json"
MODES = ("chat", "email")
MAX_CHATS = 60       # windows per mode; when exceeded the oldest is deleted
MAX_ENTRIES = 500    # entries per window; the oldest are deleted
TITLE_LEN = 40
NEW_TITLE = "New chat"      # stored title of an untouched window (shown translated by _shown_title)
LEGACY_NEW_TITLES = ("Новое окно",)   # value stored by older versions; still recognised as "new"

_lock = threading.RLock()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for mode in MODES:
        part = data.get(mode)
        if not isinstance(part, dict):
            part = data[mode] = {}
        if not isinstance(part.get("chats"), list):
            part["chats"] = []
        part.setdefault("current", None)
    return data


def _save(data):
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FILE)


def _make_chat():
    now = _now()
    return {"id": uuid.uuid4().hex[:10], "title": NEW_TITLE, "created": now, "updated": now, "entries": []}


def _pick(part, chat_id=None):
    """The requested window: by id, else the current one, else the last, else a new one."""
    chats = part["chats"]
    for key in (chat_id, part.get("current")):
        if key:
            for chat in chats:
                if chat["id"] == key:
                    return chat
    if chats:
        return chats[-1]
    chat = _make_chat()
    chats.append(chat)
    return chat


def _exact(part, chat_id):
    """The window strictly by id, for edits. If it does not exist (deleted in the other half of the UI), raise an error instead of returning another window."""
    if chat_id:
        for chat in part["chats"]:
            if chat["id"] == chat_id:
                return chat
        raise ValueError(tr("This window has already been deleted. Choose another one."))
    return _pick(part, chat_id)


def _title(text):
    line = " ".join((text or "").split())
    return line if len(line) <= TITLE_LEN else line[:TITLE_LEN].rstrip() + "…"


def _is_new_title(title):
    return title == NEW_TITLE or title in LEGACY_NEW_TITLES


def _shown_title(title):
    """Title for the interface: an untouched window gets a translated name."""
    return tr(NEW_TITLE) if _is_new_title(title) else title


def _view(part, chat):
    """What the interface needs: the list of windows (newest first) and the entries of the selected one."""
    chats = [{"id": c["id"], "title": _shown_title(c["title"]), "count": len(c["entries"]), "updated": c["updated"],
              "context": bool(c.get("context")), "context_n": context_size(c), "project": c.get("project") or ""}
             for c in reversed(part["chats"])]
    return {"chats": chats, "current": chat["id"], "entries": chat["entries"]}


def view(mode, chat_id=None):
    """Open a window (the current one by default). The selected one becomes current."""
    with _lock:
        data = _load()
        part = data[mode]
        existed = bool(part["chats"])
        chat = _pick(part, chat_id)
        changed = part.get("current") != chat["id"] or not existed
        part["current"] = chat["id"]
        if changed:
            _save(data)
        return _view(part, chat)


def new_chat(mode, project="", after=None):
    """A new window. The tab goes right next to the window `after` (usually the open one), not at the start of the row.
    project: the project the window is created with (the one selected when "+" was pressed)."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _make_chat()
        if project:
            chat["project"] = project
        chats = part["chats"]
        anchor = after or part.get("current")
        # tabs are drawn in reverse list order, so "to the right of the window" = right before it in the list
        at = next((i for i, c in enumerate(chats) if c["id"] == anchor), None)
        if at is None:
            chats.insert(0, chat)                  # no open window: the new tab goes to the end of the row
        else:
            chats.insert(at, chat)
        part["current"] = chat["id"]
        while len(chats) > MAX_CHATS:              # surplus window: the one unused for the longest time
            oldest = min((c for c in chats if c is not chat), key=lambda c: c.get("updated") or "")
            chats.remove(oldest)
        _save(data)
        return _view(part, chat)


def delete_chat(mode, chat_id):
    with _lock:
        data = _load()
        part = data[mode]
        part["chats"] = [c for c in part["chats"] if c["id"] != chat_id]
        if part.get("current") == chat_id:
            part["current"] = None
        chat = _pick(part)
        part["current"] = chat["id"]
        _save(data)
        return _view(part, chat)


def rename_chat(mode, chat_id, title):
    """The operator renamed the window. An empty name restores "New chat"."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _pick(part, chat_id)
        chat["title"] = _title(title) or NEW_TITLE
        _save(data)
        return _view(part, chat)


def set_project(mode, chat_id, project):
    """The window remembers the project selected in it. The open window does not change."""
    with _lock:
        data = _load()
        for chat in data[mode]["chats"]:
            if chat["id"] == chat_id:
                chat["project"] = project
                _save(data)
                return True
        return False


MAX_CONTEXT = 20     # no more past answers go into the request: this keeps the model from picking up extras


def context_size(chat):
    """How many past answers of the window the model sees (if context is on). The window's own number or the general one from config."""
    try:
        n = int(chat.get("context_n") or config.CONTEXT_ANSWERS)
    except (TypeError, ValueError):
        n = config.CONTEXT_ANSWERS
    return max(1, min(n, MAX_CONTEXT))


def set_context(mode, chat_id, on, count=None):
    """Conversation context for the window: turn it off or on for the last `count` answers (off by default)."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id)
        chat["context"] = bool(on)
        if count is not None:
            chat["context_n"] = max(1, min(int(count), MAX_CONTEXT))
        _save(data)
        return _view(part, chat)


def context(mode, chat_id, count=None, skip=()):
    """The last (question, answer) pairs of the window if context is on there. Otherwise empty.
    count: how many pairs; None = as many as selected for this window."""
    with _lock:
        part = _load()[mode]
        for chat in part["chats"]:
            if chat["id"] == chat_id:
                if not chat.get("context"):
                    return []
                pairs = [(e.get("question") or "", e.get("answer") or "") for e in chat["entries"]
                         if e.get("answer") and e.get("id") not in skip]
                n = context_size(chat) if count is None else count
                return pairs[-n:] if n > 0 else []
    return []


def reply_branch(mode, chat_id, entry_id, skip=()):
    """The selected entry, its ancestors and their order are captured in a single read of the window."""
    with _lock:
        chat = next((c for c in _load()[mode]["chats"] if c["id"] == chat_id), None)
    if not chat or entry_id in skip:
        return []
    entries = chat["entries"]
    positions = {entry["id"]: i for i, entry in enumerate(entries)}
    if entry_id not in positions or not entries[positions[entry_id]].get("answer"):
        return []
    branch = []
    end = len(entries)
    while entry_id:
        position = positions.get(entry_id, end)
        if position >= end:
            break
        entry = entries[position]
        if entry_id not in skip and entry.get("answer"):
            branch.append(entry)
        entry_id = entry.get("reply_id")
        end = position
    # Keep the start of the conversation and the six nearest entries, including the quote.
    return list(reversed(branch if len(branch) <= 7 else branch[:6] + branch[-1:]))


SUMMARY_LEN = 900    # how many characters of the branch summary are stored in the entry


def _summary_cutoff():
    """Entries older than this time lose the branch summary. The entry time format is compared as a string."""
    days = max(1, int(getattr(config, "BRANCH_SUMMARY_DAYS", 7) or 7))
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")


def branch_summary(entry):
    """The saved branch summary up to this entry (including its parent) if it is not stale yet. Otherwise empty."""
    summary = (entry or {}).get("summary") or ""
    if not summary or (entry.get("time") or "") < _summary_cutoff():
        return ""
    return summary


def _prune_summaries(part):
    """Stale summaries are deleted so the window history does not grow because of them."""
    cutoff = _summary_cutoff()
    for chat in part["chats"]:
        for entry in chat["entries"]:
            if "summary" in entry and (entry.get("time") or "") < cutoff:
                del entry["summary"]


def recent_ids(mode, chat_id, n=3, skip=()):
    """Ids of the last n entries of the window that have an answer (to check which templates they already received)."""
    with _lock:
        for chat in _load()[mode]["chats"]:
            if chat["id"] == chat_id:
                return [e["id"] for e in chat["entries"] if e.get("answer") and e.get("id") not in skip][-n:]
    return []


def clear_chat(mode, chat_id):
    """Erase the entries of the window. The window itself stays, empty."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id)
        chat["entries"] = []
        chat["title"] = NEW_TITLE
        chat["updated"] = _now()
        part["current"] = chat["id"]
        _save(data)
        return _view(part, chat)


def add(mode, chat_id, project, question, answer, source, images=0, topic="", tone="", reply="", reply_id="", summary=""):
    """Record a question and an answer. topic: the subject of the request (a short phrase). Returns (window id, entry id).
    summary: the summary of the "Reply" branch up to this entry; the next reply to it continues it instead of rebuilding it."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id) if reply_id else _pick(part, chat_id)
        entry = {"id": uuid.uuid4().hex[:10], "time": _now(), "project": project,
                 "question": question, "answer": answer, "source": source, "images": images}
        if topic:
            entry["topic"] = topic
        if reply:
            entry["reply"] = reply[:240]           # which message was replied to ("Reply to this"): shown as a quote above the question
        if reply_id:
            entry["reply_id"] = reply_id
            if summary:
                entry["summary"] = summary.strip()[:SUMMARY_LEN]
        if tone and tone != "calm":
            entry["tone"] = tone                   # client tone: calm is not recorded, it is the normal case
        chat["entries"].append(entry)
        del chat["entries"][:-MAX_ENTRIES]
        if _is_new_title(chat["title"]) and (topic or question):
            chat["title"] = _title(topic[:1].upper() + topic[1:]) if topic else _title(question)   # the tab is named after the subject of the request
        chat["updated"] = _now()
        try:
            from support import stats_log
            stats_log.record(mode, chat["id"], entry)      # statistics do not depend on whether the window is deleted later
        except Exception:
            pass
        if project:
            chat["project"] = project          # the window remembers its project
        # the "current" window is not changed here: the answer may arrive in a window the operator is no longer looking at
        # (several requests run at once), and the open window must not switch because of that
        if not part.get("current"):
            part["current"] = chat["id"]
        _prune_summaries(part)
        _save(data)
        return chat["id"], entry["id"]


def iter_entries():
    """All entries of all windows: (mode, window, entry). For reports."""
    with _lock:
        data = _load()
    for mode in MODES:
        for chat in data[mode]["chats"]:
            for entry in chat["entries"]:
                yield mode, chat, entry


def set_topics(mapping):
    """Sets topics on old entries: {entry id: topic}. Returns how many entries were updated."""
    done = 0
    with _lock:
        data = _load()
        for mode in MODES:
            for chat in data[mode]["chats"]:
                for entry in chat["entries"]:
                    if entry["id"] in mapping and not entry.get("topic"):
                        entry["topic"] = mapping[entry["id"]]
                        done += 1
        if done:
            _save(data)
    return done


def delete_entry(mode, chat_id, entry_id):
    """Delete one message (question and answer) from the window. It disappears from the conversation context along with the entry.
    The permanent statistics log (stats_log) stays: question counters do not decrease on deletion."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id)
        before = len(chat["entries"])
        chat["entries"] = [e for e in chat["entries"] if e["id"] != entry_id]
        if len(chat["entries"]) == before:
            raise ValueError(tr("This message has already been deleted."))
        if not chat["entries"]:
            chat["title"] = NEW_TITLE
        chat["updated"] = _now()
        _save(data)
        return _view(part, chat)


def update_answer(mode, chat_id, entry_id, answer):
    """The operator edited the answer before sending: the history keeps what was actually sent."""
    with _lock:
        data = _load()
        for chat in data[mode]["chats"]:
            if chat["id"] != chat_id:
                continue
            for entry in chat["entries"]:
                if entry["id"] == entry_id:
                    if "original" not in entry and entry.get("answer") and entry["answer"] != answer:
                        entry["original"] = entry["answer"]          # what the model wrote before your edits
                    entry["answer"] = answer
                    _save(data)
                    return True
        return False
