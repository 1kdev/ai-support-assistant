"""Cache of confirmed answers in the file answers.json.

Entry: id, group, mode, question, answer, date.
Looking up a similar question: find_similar() first compares by characters (rapidfuzz),
and if nothing matches, searches by meaning via embeddings (find_by_meaning).
"""
import json
import os
import threading
import uuid
from datetime import datetime

from rapidfuzz import fuzz

import config
from support import kb_search

_lock = threading.Lock()


def _load():
    if not config.ANSWERS_FILE.exists():
        return []
    with open(config.ANSWERS_FILE, encoding="utf-8") as f:
        return json.load(f)


def _save(entries):
    # Write to a temporary file and swap it in, so a failure cannot corrupt the cache.
    tmp = str(config.ANSWERS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config.ANSWERS_FILE)


def _normalize(text):
    return " ".join(text.lower().split())


def find_similar(question, group, mode):
    """Finds the most similar saved question within its own group and mode.

    Returns (entry, score 0-100) or None if nothing is above the threshold.
    """
    target = _normalize(question)
    best, best_score = None, 0
    for entry in _load():
        if entry["group"] != group or entry["mode"] != mode:
            continue
        score = fuzz.token_sort_ratio(target, _normalize(entry["question"]))
        if score > best_score:
            best, best_score = entry, score
    if best and best_score >= config.CACHE_THRESHOLD:
        return best, round(best_score)
    return find_by_meaning(question, group, mode)


def find_by_meaning(question, group, mode):
    """Search by meaning: the same question in other words. Returns (entry, score 0-100) or None."""
    if not getattr(config, "CACHE_SEMANTIC", False):
        return None
    entries = [e for e in _load() if e["group"] == group and e["mode"] == mode]
    if not entries:
        return None
    try:
        scores, _ = kb_search.rank(question, [e["question"] for e in entries])
    except kb_search.SearchError:
        return None        # search unavailable: the question simply goes to the model
    best = max(range(len(entries)), key=lambda i: scores[i])
    if scores[best] >= config.CACHE_SEMANTIC_THRESHOLD and _same_question(question, entries[best]["question"]):
        return entries[best], round(scores[best] * 100)
    return None


def _same_question(a, b):
    """Questions that are similar in meaning can be about different things ("how do Starter and Plus differ" vs "why does Plus have no history").
    The service model confirms that the answer to one fits the other. On failure the cache is not used."""
    try:
        from services import llm_client
        text, _ = llm_client.ask([{"role": "user", "content":
            "Would one and the same support answer fully answer both client messages, with nothing missing or extra? "
            "Reply YES or NO only.\n\nMessage 1: " + a[:600] + "\n\nMessage 2: " + b[:600]}],
            max_tokens=3, temperature=0, fast=True, session="cache-check")
        return (text or "").strip().upper().startswith("YES")
    except Exception:
        return False


def add(group, mode, question, answer):
    """Saves a confirmed answer. An identical question is overwritten."""
    with _lock:
        entries = _load()
        for entry in entries:
            same_place = entry["group"] == group and entry["mode"] == mode
            if same_place and _normalize(entry["question"]) == _normalize(question):
                entry["answer"] = answer
                entry["date"] = _now()
                _save(entries)
                return entry
        entry = {
            "id": uuid.uuid4().hex[:12],
            "group": group,
            "mode": mode,
            "question": question,
            "answer": answer,
            "date": _now(),
        }
        entries.append(entry)
        _save(entries)
        return entry


def update(entry_id, question=None, answer=None):
    with _lock:
        entries = _load()
        for entry in entries:
            if entry["id"] == entry_id:
                if question:
                    entry["question"] = question
                if answer:
                    entry["answer"] = answer
                entry["date"] = _now()
                _save(entries)
                return entry
    return None


def delete(entry_id):
    with _lock:
        entries = _load()
        kept = [e for e in entries if e["id"] != entry_id]
        _save(kept)
        return len(entries) - len(kept)


def clear_group(group):
    """Deletes all entries of the group. Returns the number deleted."""
    with _lock:
        entries = _load()
        kept = [e for e in entries if e["group"] != group]
        _save(kept)
        return len(entries) - len(kept)


def list_entries(group=None, mode=None, search=None):
    """List of entries for the Cache page, newest first."""
    entries = _load()
    if group:
        entries = [e for e in entries if e["group"] == group]
    if mode:
        entries = [e for e in entries if e["mode"] == mode]
    if search:
        s = search.lower()
        entries = [e for e in entries
                   if s in e["question"].lower() or s in e["answer"].lower()]
    return sorted(entries, key=lambda e: e["date"], reverse=True)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")
