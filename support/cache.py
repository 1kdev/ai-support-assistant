"""Cache of confirmed answers in the file answers.json.

Entry: id, group, mode, question, answer, date.
Looking up a similar question: find_similar() first compares by characters (rapidfuzz),
and if nothing matches, searches by meaning via embeddings (find_by_meaning).
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime

from rapidfuzz import fuzz

import config
from support import kb_search, projects, textsub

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


def _words(text):
    return [w for w in (x.strip("?!.,;:…\"'()«»“”¿¡") for x in text.lower().replace("’", "'").split()) if w]


# Pairs that reverse or change the answer: such questions look almost the same by characters
_OPPOSITES = [(re.compile(a), re.compile(b)) for a, b in (
    (r"\bon\b", r"\boff\b"), (r"\benabl", r"\bdisabl"), (r"\bactivat", r"\bdeactivat"), (r"\bopen", r"\bclos"),
    (r"\bstart|\bresum", r"\bstop|\bpaus"), (r"\badd", r"\bremov|\bdelet"), (r"\bbuy", r"\bsell"), (r"\bdeposit", r"\bwithdr[ae]w"),
    (r"\b(?:log|sign)[ -]?in\b", r"\b(?:log|sign)[ -]?out\b"), (r"\bconnect", r"\bdisconnect"), (r"\bincreas", r"\b(?:de|re)(?:creas|duc)"),
    (r"\binstall", r"\buninstall"), (r"\bsubscrib", r"\bunsubscrib|\bcancel"), (r"\block", r"\bunlock"), (r"\bupgrad", r"\bdowngrad"),
    (r"\bshow", r"\bhid[ei]"), (r"\bimport(?!ant)", r"\bexport"), (r"\bminim|\bmin\b", r"\bmaxim|\bmax\b"), (r"\bbefore\b", r"\bafter\b"),
    (r"\bmonth", r"\byear|\bannual"), (r"\bios\b|\biphone|\bipad", r"\bandroid"), (r"\b(?:real|live)\b", r"\bdemo"), (r"\bprofit", r"\bloss|\blos[et]"),
    (r"\bвключ", r"\b(?:вы|от)ключ"), (r"\bоткры", r"\bзакры"), (r"\bподключ", r"\bотключ"), (r"\bдобав", r"\bудал|\bубра"),
    (r"\bкуп|\bпокуп", r"\bпрода"), (r"\bпополн", r"\bвыв[оеё]"), (r"\bвойти|\bвход", r"\bвыйти|\bвыход"), (r"\bувелич", r"\bуменьш"),
)]
_NEGATION = re.compile(r"\b(?:not|no|never|without|cannot)\b|n't\b|\b(?:не|нет|нельзя|без)\b")


def _numbers(text):
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def _conflict(a, b, negation=False):
    """The questions are certainly about different things: numbers differ, or one says "on" and the other "off". No model needed.
    negation: compare negation too ("I can" and "I can't"), for questions made of almost the same words."""
    a, b = a.lower().replace("’", "'"), b.lower().replace("’", "'")
    if _numbers(a) != _numbers(b):
        return True
    for x, y in _OPPOSITES:
        ax, ay, bx, by = bool(x.search(a)), bool(y.search(a)), bool(x.search(b)), bool(y.search(b))
        if (ax and not ay and by and not bx) or (ay and not ax and bx and not by):
            return True
    return negation and bool(_NEGATION.search(a)) != bool(_NEGATION.search(b))


def _siblings(group):
    return [n for n in projects.PROJECTS if projects.group_of(n) == group]


def owner(entry):
    """Project of an entry. If it is not set: the only project of the group, or an empty string (unknown)."""
    if entry.get("project"):
        return entry["project"]
    names = _siblings(entry["group"])
    return names[0] if len(names) == 1 else ""


def for_project(entries, project):
    """Entries usable by a project: its own word for word, those of its twins (projects.SHARED) with names and links replaced.
    An entry of a twin has "foreign": True and is a copy: the saved answer must not be edited through it."""
    own, twins = [], []
    for e in entries:
        if owner(e) == project:
            own.append(e)
        elif e["group"] in projects.SHARED:
            answer = textsub.transfer(e["answer"], project)
            if answer is not None:
                twins.append({**e, "answer": answer, "question": textsub.rename(e["question"], project),
                              "indexed": e["question"], "foreign": True})
    return own + twins


def assign_projects():
    """For older entries without a project: the project from the chat history (the same model reply) or the only name in the text.
    If it cannot be determined, the entry stays without a project: it is not served as its own, the operator picks the project. Returns how many were filled."""
    if all(owner(e) for e in _load()):
        return 0
    from support import chat_log
    seen = {}
    for part in (chat_log._load().get(m, {}) for m in chat_log.MODES):
        for chat in part.get("chats", []):
            for e in chat.get("entries", []):
                if e.get("answer") and e.get("source") != "cache":      # a reply from the cache may have had its name replaced
                    seen.setdefault(_normalize(e["answer"]), set()).add(e.get("project"))
    filled = 0
    with _lock:
        entries = _load()
        for entry in entries:
            if owner(entry):
                continue
            names = _siblings(entry["group"])
            found = seen.get(_normalize(entry["answer"]), set()) & set(names)
            if len(found) != 1:
                text = re.sub(r"\s+", "", (entry["question"] + " " + entry["answer"]).lower())
                found = {n for n in names if any(re.sub(r"\s+", "", a.lower()) in text for a in (n, projects.SCRIPT_NAMES.get(n, n)))}
            if len(found) == 1:
                entry["project"] = found.pop()
                filled += 1
        if filled:
            _save(entries)
    return filled


def find_similar(question, group, mode, project):
    """Looks for a saved question of the same project and mode. Returns (entry, score 0-100) or None.

    The same question (ignoring case and punctuation) is served at once. One that is similar by characters but not the same:
    only if there is no obvious contradiction and the helper model confirmed that the answer fits. Otherwise the search by meaning."""
    target, words = _normalize(question), _words(question)
    usable = for_project([e for e in _load() if e["group"] == group and e["mode"] == mode], project)
    rejected = set()
    for foreign in (False, True):                  # first the answers of the project itself, then of its twins
        near = []
        for entry in usable:
            if bool(entry.get("foreign")) != foreign:
                continue
            if target == _normalize(entry["question"]) or (words and words == _words(entry["question"])):
                return entry, 100
            score = fuzz.token_sort_ratio(target, _normalize(entry["question"]))
            if score >= config.CACHE_THRESHOLD and not _conflict(question, entry["question"], negation=True):
                near.append((score, entry))
        if near:
            score, entry = max(near, key=lambda x: x[0])
            if _same_question(question, entry["question"]):
                return entry, min(99, round(score))
            rejected.add(entry["id"])              # the model is not asked about the same entry twice
    return find_by_meaning(question, [e for e in usable if e["id"] not in rejected])


def find_by_meaning(question, entries):
    """Search by meaning among usable entries: the same question in other words. Returns (entry, score 0-100) or None."""
    if not getattr(config, "CACHE_SEMANTIC", False):
        return None
    entries = [e for e in entries if not _conflict(question, e["question"])]
    if not entries:
        return None
    try:
        scores, _ = kb_search.rank(question, [e.get("indexed") or e["question"] for e in entries])
    except kb_search.SearchError:
        return None        # search is unavailable: the question simply goes to the model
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
            "Reply NO if they ask for opposite actions, about different products or details, or are written in different languages. "
            "Reply YES or NO only.\n\nMessage 1: " + a[:600] + "\n\nMessage 2: " + b[:600]}],
            max_tokens=3, temperature=0, fast=True, session="cache-check")
        return (text or "").strip().upper().startswith("YES")
    except Exception:
        return False


def add(group, mode, question, answer, project=""):
    """Saves a confirmed answer. An identical question is overwritten."""
    with _lock:
        entries = _load()
        for entry in entries:
            same_place = entry["group"] == group and entry["mode"] == mode and owner(entry) in ("", project)
            if same_place and _normalize(entry["question"]) == _normalize(question):
                entry["answer"] = answer
                entry["project"] = project
                entry["date"] = _now()
                _save(entries)
                return entry
        entry = {
            "id": uuid.uuid4().hex[:12],
            "group": group,
            "mode": mode,
            "project": project,
            "question": question,
            "answer": answer,
            "date": _now(),
        }
        entries.append(entry)
        _save(entries)
        return entry


def update(entry_id, question=None, answer=None, project=None):
    with _lock:
        entries = _load()
        for entry in entries:
            if entry["id"] == entry_id:
                if question:
                    entry["question"] = question
                if answer:
                    entry["answer"] = answer
                if project in projects.PROJECTS and projects.group_of(project) == entry["group"]:
                    entry["project"] = project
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
