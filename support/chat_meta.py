"""Дополнительные данные к записям истории окон (chat_log.json остаётся как был).

Здесь хранится то, чего нет в chat_log: токены, стоимость и время ответа модели по каждой записи,
а также записи, которые заменил повторный запрос «Спросить модель» (ответ из кэша пропадает из окна).
Файл chat_meta.json лежит рядом с остальными данными и переживает перезапуск.
"""
import json
import os
import threading

import config

FILE = config.DATA_DIR / "chat_meta.json"
MAX_STATS = 5000      # старше не нужны: историю окон всё равно показываем кусками
MAX_HIDDEN = 2000
_lock = threading.Lock()


def _load():
    data = {"stats": {}, "hidden": []}
    if FILE.exists():
        try:
            with open(FILE, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved.get("stats"), dict):
                data["stats"] = saved["stats"]
            if isinstance(saved.get("hidden"), list):
                data["hidden"] = saved["hidden"]
        except (ValueError, OSError, AttributeError):
            pass   # испорченный файл не должен ломать историю: начинаем с чистого
    return data


def _save(data):
    tmp = str(FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def set_stats(entry_id, stats):
    """Запоминает расход и время ответа для записи истории."""
    with _lock:
        data = _load()
        data["stats"][str(entry_id)] = stats
        while len(data["stats"]) > MAX_STATS:          # словарь помнит порядок: сначала уходят самые старые
            data["stats"].pop(next(iter(data["stats"])))
        _save(data)


def used_sources(entry_ids):
    """Названия шаблонов и сохранённых ответов, которые уже подставлялись в запросы этих записей."""
    stats = _load()["stats"]
    out = set()
    for i in entry_ids:
        for src in (stats.get(str(i)) or {}).get("sources") or []:
            if src.get("kind") in ("script", "saved") and src.get("title"):
                out.add(src["title"])
    return out


def hide(entry_id):
    """Прячет запись: её заменил повторный запрос к модели."""
    with _lock:
        data = _load()
        key = str(entry_id)
        if key not in data["hidden"]:
            data["hidden"].append(key)
        data["hidden"] = data["hidden"][-MAX_HIDDEN:]
        _save(data)


def hidden_ids():
    """Номера записей, которые заменил повторный запрос (в контекст диалога не попадают)."""
    with _lock:
        return set(_load()["hidden"])


def decorate(view):
    """Ответ chat_log.view(...): убирает скрытые записи и добавляет к остальным stats."""
    if not isinstance(view, dict) or not isinstance(view.get("entries"), list):
        return view
    with _lock:
        data = _load()
    hidden = set(data["hidden"])
    try:
        from support import feedback
        rated = feedback.scores()                 # оценка из «Оценить ответ» показывается рядом с записью
    except Exception:
        rated = {}
    out = []
    for entry in view["entries"]:
        key = str(entry.get("id"))
        if key in hidden:
            continue
        stats = data["stats"].get(key)
        extra = {}
        if stats:
            extra["stats"] = stats
        if key in rated:
            extra["score"] = rated[key]
        out.append({**entry, **extra} if extra else entry)
    return {**view, "entries": out}
