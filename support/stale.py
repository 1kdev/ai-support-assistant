"""Stale answers in the cache: after the knowledge base or templates are edited, finds saved answers that are close in meaning
to the changed articles and therefore may have become outdated.

How it works and why it costs almost nothing:
- a "snapshot" of articles and templates is remembered (by text hash); a new or changed article = a change;
- for each saved question the closeness to the changed articles is computed from ready vectors (the semantic search already stores them);
  only the vectors of the changed articles themselves go over the network, a fraction of a cent, and the language model is not called at all;
- the deep check ("compare the answer with the article") runs only on your button, one answer at a time, with the service model.
The check runs by itself when you save the knowledge base and when the site starts; if nothing changed, it does nothing.
"""
import json
import os
import re
import threading
import time

import config
from services import events, llm_client
from services.i18n import current_lang, tr
from support.langutil import language_name
from support import cache, kb_search, projects, prompt_builder

FILE = config.DATA_DIR / "stale.json"
_lock = threading.RLock()
MAX_FLAGS = 60

DEEP_RULES = """You compare a knowledge-base excerpt with a saved support reply.
Does the reply contradict the excerpt, or miss an important point that the excerpt now states? Ignore wording and style.
Answer with exactly one line: OK | CONFLICT|<reason in {language}, up to 20 words> | UNSURE|<reason in {language}, up to 20 words>"""


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data.setdefault("flags", [])
            return data
    except (OSError, ValueError):
        pass
    return {"chunks": None, "flags": [], "scanned": 0}


def _save(data):
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def _head(text):
    line = text.strip().split("\n", 1)[0]
    # also strips the older Russian heading spelling ("ЗАГОЛОВОК" / "(всегда)")
    return re.sub(r"^((?:TITLE|ЗАГОЛОВОК)(?: \((?:always|всегда)\))?:|#+)\s*", "", line).strip()[:110]


def _current():
    """All knowledge-base articles and templates: {hash: {title, group, text}}."""
    out = {}
    for group, name in projects.GROUPS.items():
        for chunk in kb_search.split_kb(prompt_builder.read_text(prompt_builder.KB_DIR / name)):
            if chunk["text"].strip():
                out[kb_search._key(chunk["text"])] = {"title": _head(chunk["text"]), "group": group, "text": chunk["text"]}
        for project in (n for n in projects.PROJECTS if projects.group_of(n) == group):
            for block in prompt_builder.script_blocks(group, project):
                out.setdefault(kb_search._key(block), {"title": tr("Template: ") + _head(block).replace("Topic: ", ""), "group": group, "text": block})
    return out


def scan(rebaseline=False):
    """Returns {"baseline", "changed", "flagged"}. Does nothing and makes no network calls if the articles did not change."""
    current = _current()
    with _lock:
        data = _load()
        snapshot = data.get("chunks")
    now = int(time.time())
    if rebaseline or snapshot is None:
        with _lock:
            data = _load()
            data.update(chunks={k: {"title": v["title"], "group": v["group"]} for k, v in current.items()}, scanned=now)
            _save(data)
        return {"baseline": True, "changed": 0, "flagged": 0}
    changed = {k: v for k, v in current.items() if k not in snapshot}
    found, failed = {}, set()
    if changed:
        threshold = float(getattr(config, "STALE_THRESHOLD", 0.60))
        entries = cache.list_entries()
        for group in projects.GROUPS:
            chunks = [(k, v) for k, v in changed.items() if v["group"] == group]
            ents = [e for e in entries if e["group"] == group]
            if not chunks or not ents:
                continue
            try:
                matrix, _ = kb_search.cross_scores([e["question"] for e in ents], [v["text"] for _, v in chunks])
            except kb_search.SearchError:
                failed.add(group)                          # search unavailable: do not update the snapshot of this group, retry later
                continue
            for i, e in enumerate(ents):
                related = sorted(((matrix[i][j], chunks[j][0], chunks[j][1]["title"]) for j in range(len(chunks)) if matrix[i][j] >= threshold), reverse=True)[:3]
                if related:
                    found[e["id"]] = [{"key": k, "title": t, "score": round(s * 100)} for s, k, t in related]
    with _lock:
        data = _load()
        by_entry = {f["entry_id"]: f for f in data["flags"] if f["status"] == "open"}
        confirmed = {}                                     # answers you have already marked "Still valid" for these same articles
        for f in data["flags"]:
            if f["status"] == "done":
                confirmed.setdefault(f["entry_id"], set()).update(r["key"] for r in f.get("related", []))
        new = 0
        for eid, related in sorted(found.items(), key=lambda kv: -kv[1][0]["score"])[:MAX_FLAGS]:
            related = [r for r in related if r["key"] not in confirmed.get(eid, ())]
            if not related:
                continue
            if eid in by_entry:
                have = {r["key"] for r in by_entry[eid]["related"]}
                by_entry[eid]["related"] += [r for r in related if r["key"] not in have]
                by_entry[eid]["t"] = now
            else:
                data["flags"].append({"id": "s" + eid[:10] + format(now % 1000000, "x"), "entry_id": eid, "t": now, "related": related, "status": "open"})
                new += 1
        data["flags"] = data["flags"][-300:]
        old = data.get("chunks") or {}
        data["chunks"] = {**{k: v for k, v in old.items() if v.get("group") in failed},
                          **{k: {"title": v["title"], "group": v["group"]} for k, v in current.items() if v["group"] not in failed}}
        data["scanned"] = now
        _save(data)
    if new:
        events.push(tr("The knowledge base changed: saved answers that may be outdated: {n}", n=new), {"settings": "stale"}, "warn")
    return {"baseline": False, "changed": len(changed), "flagged": new}


def open_flags():
    """Open flags together with the saved answers themselves (deleted answers are dropped)."""
    entries = {e["id"]: e for e in cache.list_entries()}
    out = []
    with _lock:
        data = _load()
        keep = []
        for f in data["flags"]:
            if f["status"] != "open":
                keep.append(f)
                continue
            e = entries.get(f["entry_id"])
            if not e:
                continue
            keep.append(f)
            out.append({**f, "question": e["question"], "answer": e["answer"], "mode": e["mode"], "group": e["group"]})
        if len(keep) != len(data["flags"]):
            data["flags"] = keep
            _save(data)
        scanned = data.get("scanned", 0)
    current = _current() if out else {}
    for f in out:                                          # what the changed article says now: so that there is something to compare with
        text = (current.get(f["related"][0]["key"]) or {}).get("text", "")
        ru = re.search(r"^RU: (.+?)(?=^(?:EN|Operator note): |\Z)", text, re.M | re.S)
        en = re.search(r"^EN: (.+?)(?=^Operator note: |\Z)", text, re.M | re.S)
        f["source"] = (en or ru).group(1).strip()[:1500] if en or ru else text.strip()[:1500]
        f["source_ru"] = ru.group(1).strip()[:1500] if ru else ""     # a template already has the translation, no model needed
    return sorted(out, key=lambda f: -f["related"][0]["score"]), scanned


def dismiss(flag_id):
    """Marks an answer as still valid: closes the flag (and its duplicates with the same id from older versions). True if something was closed."""
    with _lock:
        data = _load()
        hit = False
        for f in data["flags"]:
            if f["id"] == flag_id and f["status"] == "open":
                f["status"] = "done"
                f["done_t"] = int(time.time())
                hit = True
        if hit:
            _save(data)
        return hit


def deep_check(flag_id):
    """Compares the saved answer with the closest changed article. Returns ({"verdict", "reason"}, tokens)."""
    with _lock:
        data = _load()
        flag = next((f for f in data["flags"] if f["id"] == flag_id and f["status"] == "open"), None) or next((f for f in data["flags"] if f["id"] == flag_id), None)
    if not flag:
        raise ValueError(tr("No such flag."))
    entry = next((e for e in cache.list_entries() if e["id"] == flag["entry_id"]), None)
    if not entry:
        raise ValueError(tr("The saved answer no longer exists."))
    current = _current()
    chunk = current.get(flag["related"][0]["key"])
    if not chunk:
        raise ValueError(tr("The article changed again. Press \"Check now\"."))
    text, tokens = llm_client.ask(
        [{"role": "system", "content": DEEP_RULES.replace("{language}", language_name())},
         {"role": "user", "content": f"Knowledge-base excerpt:\n{chunk['text'][:3500]}\n\nSaved reply:\n{entry['answer'][:1800]}"}],
        max_tokens=70, temperature=0, fast=True)
    line = text.strip().split("\n")[0]
    verdict = "conflict" if line.upper().startswith("CONFLICT") else "unsure" if line.upper().startswith("UNSURE") else "ok"
    reason = line.split("|", 1)[1].strip() if "|" in line else ""
    result = {"verdict": verdict, "reason": reason}
    with _lock:
        data = _load()
        for f in data["flags"]:
            if f["id"] == flag_id and f["status"] == "open":
                f["check"] = result
        _save(data)
    return result, tokens
