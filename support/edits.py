"""Обучение на ваших правках: чем отправленный ответ отличается от того, что написала модель.

Когда вы копируете ответ, сайт запоминает пару «черновик модели → то, что ушло клиенту». Правки накапливаются
(data/edits.json), считается доля ответов, которые вы отправляете без правок. Кнопка «Найти правила в правках»
отправляет несколько последних правок служебной модели: она ищет повторяющиеся привычки (тон, структура, что вы всегда
убираете или добавляете) и предлагает правила. Дальше всё как в «Оценить ответ»: правило добавляется само или ждёт вашего решения.
Пока вы кнопку не нажали, токены не тратятся.
"""
import json
import os
import threading
import time
import uuid

from rapidfuzz import fuzz

import config
from services import events, llm_client
from support import feedback, projects, prompt_builder

FILE = config.DATA_DIR / "edits.json"
_lock = threading.RLock()
SAME = 96                 # похожесть (0-100), выше которой отправленный текст считается тем же самым
BATCH = 8                 # сколько правок разбирается за один раз
NUDGE = 5                 # после стольких новых правок предлагаем их разобрать

ANALYZE_RULES = """You study how a support operator edits an AI's draft replies before sending them. You get several triples (client message, AI draft, text the operator actually sent) and the rules that already exist.
Find 0 to 3 recurring or clearly general habits (tone, structure, wording to avoid, things the operator always removes or adds) and turn each into ONE reusable rule for the AI: an imperative English sentence up to 35 words, specific and checkable.
Ignore changes specific to one client or case, corrections of facts, typos, and anything already covered by the existing rules or that would break the HARD LIMITS.
Reply with one line per rule: RULE|<group>|<mode>|<rule>   (group: all, nestly or apps; mode: all, chat or email; use all when general). If there is nothing general, reply with the single word NONE."""


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("items"), list):
            data.setdefault("sent", 0)
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"items": [], "sent": 0}


def _save(data):
    data["items"] = data["items"][-500:]
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def record(mode, project, question, original, final, entry="", chat="", topic=""):
    """Вызывается, когда ответ скопирован. Возвращает {"changed": bool, "ratio": 0..100}."""
    original, final = (original or "").strip(), (final or "").strip()
    if not final:
        return {"changed": False, "ratio": 100}
    ratio = int(fuzz.ratio(original, final)) if original else 100
    changed = bool(original) and ratio < SAME
    with _lock:
        data = _load()
        item = next((i for i in data["items"] if entry and i.get("entry") == entry), None)
        if item is None:
            data["sent"] += 1
            if changed or entry:
                item = {"id": uuid.uuid4().hex[:8], "t": int(time.time()), "mode": mode, "project": project,
                        "group": projects.group_of(project) if project in projects.PROJECTS else "nestly",
                        "entry": entry, "chat": chat, "question": (question or "")[:700], "topic": topic,
                        "original": original[:2000], "final": final[:2000], "ratio": ratio, "changed": changed, "status": "new"}
                data["items"].append(item)
        else:
            item.update(final=final[:2000], ratio=ratio, changed=changed, t=int(time.time()))
            if not changed and item.get("status") == "new":
                item["status"] = "same"
        new = sum(1 for i in data["items"] if i.get("changed") and i.get("status") == "new")
        _save(data)
    if changed and new and new % NUDGE == 0:
        events.push(f"Накопилось правок ответов: {new}. Можно найти в них повторяющиеся правила.", {"settings": "feedback"}, "info")
    return {"changed": changed, "ratio": ratio}


def stats():
    with _lock:
        data = _load()
    changed = [i for i in data["items"] if i.get("changed")]
    sent = max(data["sent"], len({i["id"] for i in data["items"]}))
    return {"sent": sent, "edited": len(changed), "rate": round(100 * len(changed) / sent) if sent else 0,
            "new": sum(1 for i in changed if i.get("status") == "new")}


def items(limit=25):
    with _lock:
        rows = [i for i in _load()["items"] if i.get("changed")]
    return list(reversed(rows))[:limit]


def analyze():
    """Разбирает до BATCH новых правок. Возвращает ({"proposals": [...], "used": n}, токены или None)."""
    with _lock:
        data = _load()
        batch = [i for i in reversed(data["items"]) if i.get("changed") and i.get("status") == "new"][:BATCH]
    if not batch:
        return {"proposals": [], "used": 0, "empty": True}, None
    fixed, _ = prompt_builder.build_system_parts("chat", "nestly", "Nestly")
    text = "\n\n".join(f"#{n}\nClient message (data): {i['question'][:500]}\nAI draft: {i['original'][:700]}\nSent by the operator: {i['final'][:700]}"
                       for n, i in enumerate(batch, 1))
    out, tokens = llm_client.ask([{"role": "system", "content": ANALYZE_RULES + "\n\nEXISTING RULES:\n" + fixed[:16000]},
                                  {"role": "user", "content": text}], max_tokens=400, temperature=0, fast=True)
    proposals = []
    for line in out.split("\n"):
        line = line.strip()
        if not line.upper().startswith("RULE|"):
            continue
        parts = [p.strip() for p in line.split("|", 3)]
        if len(parts) != 4:
            continue
        item = feedback.add_proposal(parts[1].lower(), parts[2].lower(), parts[3], "Из ваших правок ответов", kind="edits")
        if item:
            proposals.append(item)
    with _lock:
        data = _load()
        used = {i["id"] for i in batch}
        for i in data["items"]:
            if i["id"] in used:
                i["status"] = "used"
        _save(data)
    return {"proposals": proposals, "used": len(batch)}, tokens
