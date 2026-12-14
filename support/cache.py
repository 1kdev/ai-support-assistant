"""Кэш подтверждённых ответов в файле answers.json.

Запись: id, group, mode, question, answer, date.
Поиск похожего вопроса: find_similar() сначала сравнивает по буквам (rapidfuzz),
а если совпадения нет, ищет по смыслу через эмбеддинги (find_by_meaning).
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
    # Пишем во временный файл и подменяем, чтобы не испортить кэш при сбое.
    tmp = str(config.ANSWERS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config.ANSWERS_FILE)


def _normalize(text):
    return " ".join(text.lower().split())


def find_similar(question, group, mode):
    """Ищет самый похожий сохранённый вопрос внутри своей группы и режима.

    Возвращает (запись, оценка 0-100) или None, если ничего выше порога нет.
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
    """Поиск по смыслу: тот же вопрос другими словами. Возвращает (запись, оценка 0-100) или None."""
    if not getattr(config, "CACHE_SEMANTIC", False):
        return None
    entries = [e for e in _load() if e["group"] == group and e["mode"] == mode]
    if not entries:
        return None
    try:
        scores, _ = kb_search.rank(question, [e["question"] for e in entries])
    except kb_search.SearchError:
        return None        # поиск недоступен: вопрос просто уйдёт к модели
    best = max(range(len(entries)), key=lambda i: scores[i])
    if scores[best] >= config.CACHE_SEMANTIC_THRESHOLD and _same_question(question, entries[best]["question"]):
        return entries[best], round(scores[best] * 100)
    return None


def _same_question(a, b):
    """Похожие по смыслу вопросы бывают про разное («чем отличаются Starter и Plus» и «почему в Plus нет истории»).
    Служебная модель подтверждает, что ответ на один подходит для другого. При сбое кэш не используется."""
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
    """Сохраняет подтверждённый ответ. Точно такой же вопрос перезаписывается."""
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
    """Удаляет все записи группы. Возвращает количество удалённых."""
    with _lock:
        entries = _load()
        kept = [e for e in entries if e["group"] != group]
        _save(kept)
        return len(entries) - len(kept)


def list_entries(group=None, mode=None, search=None):
    """Список записей для страницы «Кэш», новые сверху."""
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
