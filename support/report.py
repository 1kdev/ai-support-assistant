"""Report on requests: which topics are the most frequent and which questions the model found no answer to (the UNKNOWN marker).

Everything comes from the local window history (data/chat_log.json). Topics of old entries can be filled in with the "Tag
old requests" button: these are cheap service-model requests.
"""
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from rapidfuzz import fuzz

import config
from services.i18n import current_lang, tr
from support import chat_log, prompt_builder, stats_log, topic

GAPS_FILE = config.DATA_DIR / "gaps.json"
_lock = threading.Lock()


def _load():
    try:
        with open(GAPS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("resolved"), list):
            data.setdefault("missing", [])
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"resolved": [], "missing": []}


def _save(data):
    data["resolved"] = data["resolved"][-3000:]
    data["missing"] = data["missing"][-500:]
    tmp = str(GAPS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, GAPS_FILE)


def _time(text):
    try:
        return datetime.strptime(text or "", "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _rows(days):
    """Entries for the last `days` days and for the same period before them (days=0: all time)."""
    now = datetime.now()
    start = now - timedelta(days=days) if days else None
    before = start - timedelta(days=days) if days else None
    cur, prev = [], []
    for entry in stats_log.all_items():
        mode, chat = entry.get("mode", "chat"), {"id": entry.get("chat", "")}
        t = _time(entry.get("time"))
        if t is None:
            continue
        if start is None or t >= start:
            cur.append((mode, chat, entry, t))
        elif before is not None and t >= before:
            prev.append((mode, chat, entry, t))
    return cur, prev


def topics(days=30):
    cur, prev = _rows(days)
    count = lambda rows: {k: sum(1 for r in rows if (r[2].get("topic") or "").strip().lower() == k) for k in {(r[2].get("topic") or "").strip().lower() for r in rows}}
    now, before = count(cur), count(prev)
    total = len(cur)
    untagged = now.get("", 0)
    top = sorted(((k, n) for k, n in now.items() if k), key=lambda x: -x[1])[:15]
    by_project = {}
    sources = {"model": 0, "cache": 0, "unknown": 0}
    for _, _, e, _ in cur:
        by_project[e.get("project") or "—"] = by_project.get(e.get("project") or "—", 0) + 1
        sources[e.get("source", "model")] = sources.get(e.get("source", "model"), 0) + 1
    return {
        "days": days, "total": total, "tagged": total - untagged, "untagged": untagged, "sources": sources,
        "rows": [{"topic": k, "title": topic.title(k), "count": n, "share": round(100 * n / total) if total else 0, "prev": before.get(k, 0)} for k, n in top],
        "projects": sorted(({"project": p, "count": n} for p, n in by_project.items()), key=lambda r: -r["count"])[:10],
    }


def gaps(days=30):
    """Questions the model answered with the UNKNOWN marker and that you have not closed yet."""
    with _lock:
        resolved = set(_load()["resolved"])
    cur, _ = _rows(days)
    items = []
    for mode, chat, e, t in cur:
        if e.get("source") == "unknown" and e["id"] not in resolved:
            question, note = prompt_builder.split_operator_note(e.get("question", ""))
            items.append({"id": e["id"], "mode": mode, "chat": chat["id"], "project": e.get("project", ""), "time": e.get("time", ""),
                          "question": (question or e.get("question", ""))[:600], "topic": e.get("topic", "")})
    items.sort(key=lambda i: i["time"], reverse=True)
    groups = {}
    for i in items:
        groups.setdefault(i["topic"] or tr("no topic"), []).append(i["id"])
    return {"items": items, "groups": sorted(({"topic": t, "title": topic.title(t), "count": len(v)} for t, v in groups.items()), key=lambda g: -g["count"])}


def add_missing(mode, project, question, texts):
    """What the model lacked in the knowledge base (N lines of the grounds block). A repeated gap is counted, not added again."""
    now = int(time.time())
    with _lock:
        data = _load()
        for text in texts[:3]:
            text = " ".join(str(text).split())[:200]
            if len(text) < 6:
                continue
            old = next((i for i in data["missing"] if i["project"] == project and fuzz.token_set_ratio(i["text"].lower(), text.lower()) >= 88), None)
            if old:
                old.update(t=now, count=old.get("count", 1) + 1)
            else:
                data["missing"].append({"id": uuid.uuid4().hex[:8], "t": now, "mode": mode, "project": project, "text": text,
                                        "question": (question or "")[:600], "count": 1, "done": False})
        _save(data)


def missing(limit=40):
    """Open gaps of the knowledge base, the most needed first."""
    with _lock:
        rows = [i for i in _load()["missing"] if not i.get("done")]
    return sorted(rows, key=lambda i: (-i.get("count", 1), -i["t"]))[:limit]


def close_missing(item_id):
    with _lock:
        data = _load()
        item = next((i for i in data["missing"] if i["id"] == item_id), None)
        if item:
            item["done"] = True
            _save(data)
    return bool(item)


def resolve(entry_ids):
    with _lock:
        data = _load()
        data["resolved"] = list(dict.fromkeys(data["resolved"] + [i for i in entry_ids if isinstance(i, str)]))
        _save(data)
    return len(entry_ids)


def backfill(limit=60):
    """Sets topics on entries without one (newest first). Returns {"done", "remaining", "tokens"}."""
    lang = current_lang()          # the worker threads below have no request: pass the language explicitly
    todo = [(e["id"], prompt_builder.split_operator_note(e.get("question", ""))[0] or e.get("question", ""))
            for e in stats_log.all_items() if not e.get("topic") and e.get("question")]
    todo.reverse()
    batch = todo[:limit]
    mapping, total = {}, {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "cost": 0.0}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for (eid, _), (name, tokens) in zip(batch, pool.map(lambda x: topic.detect(x[1], lang=lang), batch)):
            if name:
                mapping[eid] = name
            if tokens:
                total = {k: total[k] + tokens[k] for k in total}
    chat_log.set_topics(mapping)
    done = stats_log.set_topics(mapping)
    return {"done": done, "remaining": max(0, len(todo) - len(batch)) + (len(batch) - done), "tokens": total}
