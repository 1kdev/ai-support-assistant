"""Фоновые дела, пока работает сайт: суточная резервная копия и проверка баланса.
Запускается один раз из app.py. О результатах сообщает через services.events (уведомления в углу страницы)."""
import threading
import time

import config
from services import backup, balance, events

_started = False
_state = {"low_notified": 0.0, "token_notified": 0.0}


def tick():
    """Один проход: сначала копия, потом баланс. Ошибки не должны ронять поток."""
    try:
        made = backup.auto_if_needed()
        if made:
            events.push(f"Сделана резервная копия: {made['files']} файлов, {made['size'] // 1024} КБ", {"settings": "backup"}, "ok")
    except Exception:
        pass
    try:
        from support import prompt_builder
        prompt_builder.warm_index()                  # векторы для новых статей и ответов считаются заранее, а не в первом вопросе
    except Exception:
        pass
    try:
        from services import updater
        updater.notify_if_new()                      # вышла новая версия в репозитории: одно уведомление
    except Exception:
        pass
    try:
        from auth import store as auth_store
        auth_store.cleanup()               # истёкшие сессии и приглашения, старые строки журнала входов
    except Exception:
        pass
    try:
        from support import stale
        stale.scan()                       # если база знаний менялась, находит сохранённые ответы, которые могли устареть
    except Exception:
        pass
    try:
        info = balance.status(force=True)
        now = time.time()
        if info["low"] and now - _state["low_notified"] > 6 * 3600:      # не чаще раза в 6 часов
            _state["low_notified"] = now
            events.push(f"Мало денег на OpenRouter: осталось ${info['remaining']:.2f} ({info['source']})", {"settings": "connect"}, "warn")
        if info["token_limit_low"] and now - _state["token_notified"] > 6 * 3600:
            _state["token_notified"] = now
            events.push("Почти исчерпан лимит токенов из настроек", {"settings": "cache"}, "warn")
    except Exception:
        pass


def _loop():
    try:
        from support import stats_log
        stats_log.sync()                             # записи из истории окон попадают в постоянный журнал для отчётов
    except Exception:
        pass
    time.sleep(5)
    try:
        from support import prompt_builder
        prompt_builder.warm_index()                  # сразу после запуска: чтобы первый вопрос не ждал пересчёта поиска
    except Exception:
        pass
    time.sleep(15)                                   # даём сайту запуститься
    while True:
        tick()
        time.sleep(15 * 60)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, name="jobs", daemon=True).start()
