"""История запросов к модели для графика затрат: файл usage_history.jsonl.

Одна строка = один запрос: время (мс), токены, стоимость в $, модель.
Файл лежит рядом с usage.json и не теряется при перезапуске.
"""
import json
import threading
import time

import config

_lock = threading.Lock()
MAX_ROWS = 20000   # больше не читаем: график и так показывает последние 30 дней / 40 запросов


def add(tokens, cost, model=""):
    entry = {
        "t": int(time.time() * 1000),
        "tokens": int(tokens.get("prompt_tokens", 0)) + int(tokens.get("completion_tokens", 0)),
        "prompt": int(tokens.get("prompt_tokens", 0)),
        "cached": int(tokens.get("cached_tokens", 0)),
        "completion": int(tokens.get("completion_tokens", 0)),
        "cost": max(0.0, float(cost or 0)),
        "model": model,
    }
    with _lock:
        with open(config.HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load():
    if not config.HISTORY_FILE.exists():
        return []
    rows = []
    with _lock, open(config.HISTORY_FILE, encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue   # битая строка не должна ломать график
    return rows[-MAX_ROWS:]


def clear():
    with _lock:
        if config.HISTORY_FILE.exists():
            config.HISTORY_FILE.unlink()
