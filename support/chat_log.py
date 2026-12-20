"""История переписки по режимам («чат» и «email»), по несколько окон в каждом.

Хранится в файле chat_log.json. Для запросов к модели можно прочитать
контекст окна или цепочку ответов на конкретное сообщение.
"""
import json
import os
import threading
import uuid
from datetime import datetime, timedelta

import config

FILE = config.DATA_DIR / "chat_log.json"
MODES = ("chat", "email")
MAX_CHATS = 60       # окон на режим; при превышении самое старое удаляется
MAX_ENTRIES = 500    # записей в одном окне; самые старые удаляются
TITLE_LEN = 40
NEW_TITLE = "Новое окно"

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
    """Нужное окно: по номеру, иначе текущее, иначе последнее, иначе новое."""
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
    """Окно строго по номеру: для правок. Если окна нет (его удалили в соседней половине), ошибка, а не чужое окно."""
    if chat_id:
        for chat in part["chats"]:
            if chat["id"] == chat_id:
                return chat
        raise ValueError("Это окно уже удалено. Выберите другое.")
    return _pick(part, chat_id)


def _title(text):
    line = " ".join((text or "").split())
    return line if len(line) <= TITLE_LEN else line[:TITLE_LEN].rstrip() + "…"


def _view(part, chat):
    """Что нужно интерфейсу: список окон (новые первыми) и записи выбранного."""
    chats = [{"id": c["id"], "title": c["title"], "count": len(c["entries"]), "updated": c["updated"],
              "context": bool(c.get("context")), "context_n": context_size(c), "project": c.get("project") or ""}
             for c in reversed(part["chats"])]
    return {"chats": chats, "current": chat["id"], "entries": chat["entries"]}


def view(mode, chat_id=None):
    """Открыть окно (по умолчанию текущее). Выбранное становится текущим."""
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
    """Новое окно. Вкладка встаёт сразу справа от окна after (обычно это открытое окно), а не в начало ряда.
    project: проект, с которым окно создано (тот, что был выбран в момент нажатия «+»)."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _make_chat()
        if project:
            chat["project"] = project
        chats = part["chats"]
        anchor = after or part.get("current")
        # вкладки рисуются в обратном порядке списка, поэтому «справа от окна» = прямо перед ним в списке
        at = next((i for i, c in enumerate(chats) if c["id"] == anchor), None)
        if at is None:
            chats.insert(0, chat)                  # открытого окна нет: новая вкладка в конец ряда
        else:
            chats.insert(at, chat)
        part["current"] = chat["id"]
        while len(chats) > MAX_CHATS:              # лишнее окно: то, которым дольше всех не пользовались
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
    """Оператор переименовал окно. Пустое название возвращает «Новое окно»."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _pick(part, chat_id)
        chat["title"] = _title(title) or NEW_TITLE
        _save(data)
        return _view(part, chat)


def set_project(mode, chat_id, project):
    """Окно запоминает выбранный в нём проект. Открытое окно при этом не меняется."""
    with _lock:
        data = _load()
        for chat in data[mode]["chats"]:
            if chat["id"] == chat_id:
                chat["project"] = project
                _save(data)
                return True
        return False


MAX_CONTEXT = 20     # больше прошлых ответов в запрос не кладётся: так модель не хватает лишнего


def context_size(chat):
    """Сколько прошлых ответов окна видит модель (если контекст включён). Своё число окна или общее из config."""
    try:
        n = int(chat.get("context_n") or config.CONTEXT_ANSWERS)
    except (TypeError, ValueError):
        n = config.CONTEXT_ANSWERS
    return max(1, min(n, MAX_CONTEXT))


def set_context(mode, chat_id, on, count=None):
    """Контекст диалога для окна: выключить или включить на count последних ответов (по умолчанию выключен)."""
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
    """Последние пары (вопрос, ответ) окна, если в нём включён контекст. Иначе пусто.
    count: сколько пар; None = столько, сколько выбрано для этого окна."""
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
    """Выбранная запись, её предки и их порядок фиксируются одним чтением окна."""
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
    # Сохраняем начало обращения и шесть ближайших записей, включая цитату.
    return list(reversed(branch if len(branch) <= 7 else branch[:6] + branch[-1:]))


SUMMARY_LEN = 900    # столько знаков резюме ветки хранится в записи


def _summary_cutoff():
    """Записи раньше этого времени теряют резюме ветки. Формат времени записей сравнивается как строка."""
    days = max(1, int(getattr(config, "BRANCH_SUMMARY_DAYS", 7) or 7))
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")


def branch_summary(entry):
    """Сохранённое резюме ветки до этой записи (включая её родителя), если оно ещё не устарело. Иначе пусто."""
    summary = (entry or {}).get("summary") or ""
    if not summary or (entry.get("time") or "") < _summary_cutoff():
        return ""
    return summary


def _prune_summaries(part):
    """Устаревшие резюме удаляются, чтобы история окон не росла от них."""
    cutoff = _summary_cutoff()
    for chat in part["chats"]:
        for entry in chat["entries"]:
            if "summary" in entry and (entry.get("time") or "") < cutoff:
                del entry["summary"]


def recent_ids(mode, chat_id, n=3, skip=()):
    """Номера последних n записей окна с ответом (для сверки, какие шаблоны им уже давались)."""
    with _lock:
        for chat in _load()[mode]["chats"]:
            if chat["id"] == chat_id:
                return [e["id"] for e in chat["entries"] if e.get("answer") and e.get("id") not in skip][-n:]
    return []


def clear_chat(mode, chat_id):
    """Стереть записи окна. Само окно остаётся пустым."""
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
    """Записать вопрос и ответ. topic: тема обращения (короткая фраза). Возвращает (номер окна, номер записи).
    summary: резюме ветки «Ответить» до этой записи; следующий ответ на неё продолжит его, а не соберёт заново."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id) if reply_id else _pick(part, chat_id)
        entry = {"id": uuid.uuid4().hex[:10], "time": _now(), "project": project,
                 "question": question, "answer": answer, "source": source, "images": images}
        if topic:
            entry["topic"] = topic
        if reply:
            entry["reply"] = reply[:240]           # на какое сообщение отвечено («Ответить на это»): показывается цитатой над вопросом
        if reply_id:
            entry["reply_id"] = reply_id
            if summary:
                entry["summary"] = summary.strip()[:SUMMARY_LEN]
        if tone and tone != "calm":
            entry["tone"] = tone                   # тон клиента: спокойный не записывается, это обычный случай
        chat["entries"].append(entry)
        del chat["entries"][:-MAX_ENTRIES]
        if chat["title"] == NEW_TITLE and (topic or question):
            chat["title"] = _title(topic[:1].upper() + topic[1:]) if topic else _title(question)   # вкладка называется темой обращения
        chat["updated"] = _now()
        try:
            from support import stats_log
            stats_log.record(mode, chat["id"], entry)      # статистика не зависит от того, удалят ли потом окно
        except Exception:
            pass
        if project:
            chat["project"] = project          # окно помнит свой проект
        # «текущее» окно здесь не меняется: ответ может прийти в окно, которое оператор уже не смотрит
        # (несколько запросов идут одновременно), и открытое окно не должно из-за этого переключаться
        if not part.get("current"):
            part["current"] = chat["id"]
        _prune_summaries(part)
        _save(data)
        return chat["id"], entry["id"]


def iter_entries():
    """Все записи всех окон: (режим, окно, запись). Для отчётов."""
    with _lock:
        data = _load()
    for mode in MODES:
        for chat in data[mode]["chats"]:
            for entry in chat["entries"]:
                yield mode, chat, entry


def set_topics(mapping):
    """Проставляет темы старым записям: {номер записи: тема}. Возвращает, сколько записей обновлено."""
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
    """Удалить одно сообщение (вопрос и ответ) из окна. Из контекста диалога оно пропадает вместе с записью.
    Постоянный журнал статистики (stats_log) остаётся: счётчики вопросов от удаления не уменьшаются."""
    with _lock:
        data = _load()
        part = data[mode]
        chat = _exact(part, chat_id)
        before = len(chat["entries"])
        chat["entries"] = [e for e in chat["entries"] if e["id"] != entry_id]
        if len(chat["entries"]) == before:
            raise ValueError("Это сообщение уже удалено.")
        if not chat["entries"]:
            chat["title"] = NEW_TITLE
        chat["updated"] = _now()
        _save(data)
        return _view(part, chat)


def update_answer(mode, chat_id, entry_id, answer):
    """Оператор поправил ответ перед отправкой: в истории остаётся то, что он реально отправил."""
    with _lock:
        data = _load()
        for chat in data[mode]["chats"]:
            if chat["id"] != chat_id:
                continue
            for entry in chat["entries"]:
                if entry["id"] == entry_id:
                    if "original" not in entry and entry.get("answer") and entry["answer"] != answer:
                        entry["original"] = entry["answer"]          # что написала модель до ваших правок
                    entry["answer"] = answer
                    _save(data)
                    return True
        return False
