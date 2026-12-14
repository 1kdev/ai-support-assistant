"""Устаревшие ответы в кэше: после правки базы знаний или шаблонов находит сохранённые ответы, которые к изменённым
статьям близки по смыслу и поэтому могли устареть.

Как это работает и почему почти ничего не стоит:
- запоминается «снимок» статей и шаблонов (по хэшу текста); новая или изменённая статья = изменение;
- для каждого сохранённого вопроса считается близость к изменённым статьям по готовым векторам (поиск по смыслу их уже хранит);
  в сеть уходят только векторы самих изменённых статей, это доли цента, а языковая модель не вызывается совсем;
- глубокая проверка («сравнить ответ со статьёй») запускается только вашей кнопкой, по одному ответу, служебной моделью.
Проверка запускается сама, когда вы сохраняете базу знаний, и при запуске сайта; если ничего не менялось, она ничего не делает.
"""
import json
import os
import re
import threading
import time

import config
from services import events, llm_client
from support import cache, kb_search, projects, prompt_builder

FILE = config.DATA_DIR / "stale.json"
_lock = threading.RLock()
MAX_FLAGS = 60

DEEP_RULES = """You compare a knowledge-base excerpt with a saved support reply.
Does the reply contradict the excerpt, or miss an important point that the excerpt now states? Ignore wording and style.
Answer with exactly one line: OK | CONFLICT|<reason in Russian, up to 20 words> | UNSURE|<reason in Russian, up to 20 words>"""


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
    return re.sub(r"^(ЗАГОЛОВОК(?: \(всегда\))?:|#+)\s*", "", line).strip()[:110]


def _current():
    """Все статьи базы знаний и шаблоны: {хэш: {title, group, text}}."""
    out = {}
    for group, name in projects.GROUPS.items():
        for chunk in kb_search.split_kb(prompt_builder.read_text(prompt_builder.KB_DIR / name)):
            if chunk["text"].strip():
                out[kb_search._key(chunk["text"])] = {"title": _head(chunk["text"]), "group": group, "text": chunk["text"]}
        for project in (n for n in projects.PROJECTS if projects.group_of(n) == group):
            for block in prompt_builder.script_blocks(group, project):
                out.setdefault(kb_search._key(block), {"title": "Шаблон: " + _head(block).replace("Topic: ", ""), "group": group, "text": block})
    return out


def scan(rebaseline=False):
    """Возвращает {"baseline", "changed", "flagged"}. Без изменений в статьях ничего не делает и в сеть не ходит."""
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
                failed.add(group)                          # поиск недоступен: снимок этой группы не обновляем, повторим позже
                continue
            for i, e in enumerate(ents):
                related = sorted(((matrix[i][j], chunks[j][0], chunks[j][1]["title"]) for j in range(len(chunks)) if matrix[i][j] >= threshold), reverse=True)[:3]
                if related:
                    found[e["id"]] = [{"key": k, "title": t, "score": round(s * 100)} for s, k, t in related]
    with _lock:
        data = _load()
        by_entry = {f["entry_id"]: f for f in data["flags"] if f["status"] == "open"}
        confirmed = {}                                     # ответы, которые вы уже отметили «Актуален», по этим же статьям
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
        events.push(f"Изменилась база знаний: сохранённых ответов, которые могли устареть: {new}", {"settings": "stale"}, "warn")
    return {"baseline": False, "changed": len(changed), "flagged": new}


def open_flags():
    """Открытые отметки вместе с самими сохранёнными ответами (удалённые ответы отбрасываются)."""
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
    return sorted(out, key=lambda f: -f["related"][0]["score"]), scanned


def dismiss(flag_id):
    """«Актуален»: закрывает отметку (и её двойников с тем же id из старых версий). True, если что-то закрылось."""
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
    """Сравнивает сохранённый ответ с самой близкой изменённой статьёй. Возвращает ({"verdict", "reason"}, токены)."""
    with _lock:
        data = _load()
        flag = next((f for f in data["flags"] if f["id"] == flag_id and f["status"] == "open"), None) or next((f for f in data["flags"] if f["id"] == flag_id), None)
    if not flag:
        raise ValueError("Такой отметки нет.")
    entry = next((e for e in cache.list_entries() if e["id"] == flag["entry_id"]), None)
    if not entry:
        raise ValueError("Сохранённого ответа уже нет.")
    current = _current()
    chunk = current.get(flag["related"][0]["key"])
    if not chunk:
        raise ValueError("Статья снова изменилась. Нажмите «Проверить сейчас».")
    text, tokens = llm_client.ask(
        [{"role": "system", "content": DEEP_RULES},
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
