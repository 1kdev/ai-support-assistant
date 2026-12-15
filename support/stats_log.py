"""Постоянный журнал вопросов для отчётов («Темы обращений», «Вопросы без ответа»).

История окон (chat_log.json) живёт вместе с окнами: удалили окно, очистили переписку или окон стало больше 60, и записи
пропали. Из-за этого статистика «худела». Здесь каждый вопрос записывается отдельно и остаётся, что бы вы ни делали с окнами.
Файл data/questions_log.json; хранится до 20 000 записей. Записи, которые уже лежат в истории окон, подтягиваются сами.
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
    """Запись о новом вопросе (вызывается при сохранении ответа в историю окна)."""
    with _lock:
        data = _load()
        if not any(i["id"] == entry["id"] for i in data["items"][-200:]):
            data["items"].append(_row(mode, chat_id, entry))
            _save(data)


def sync():
    """Подтягивает записи из истории окон, которых в журнале ещё нет (старые записи и темы, проставленные позже)."""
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
