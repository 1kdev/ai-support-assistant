"""Учёт потраченных токенов и денег. Хранится в usage.json и переживает перезапуск."""
import json
import os
import threading

import config

_lock = threading.Lock()

_EMPTY = {
    "requests": 0,
    "prompt_tokens": 0,      # входные токены (включая попавшие в кэш промпта)
    "cached_tokens": 0,      # из них прочитано из кэша промпта
    "completion_tokens": 0,  # выходные токены
    "cost_usd": 0.0,         # сколько списал OpenRouter, $
}


def load():
    if not config.USAGE_FILE.exists():
        return dict(_EMPTY)
    with open(config.USAGE_FILE, encoding="utf-8") as f:
        return {**_EMPTY, **json.load(f)}


def add(prompt_tokens, completion_tokens, cached_tokens, cost):
    """Добавляет расход одного запроса и возвращает сводку. cost в долларах."""
    with _lock:
        data = load()
        data["requests"] += 1
        data["prompt_tokens"] += prompt_tokens
        data["cached_tokens"] += cached_tokens
        data["completion_tokens"] += completion_tokens
        data["cost_usd"] += cost
        tmp = str(config.USAGE_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, config.USAGE_FILE)
    return summary()


def summary():
    """Данные для интерфейса: итоги и прогресс текущего миллиона."""
    data = load()
    total = data["prompt_tokens"] + data["completion_tokens"]
    data["total_tokens"] = total
    data["millions_done"] = total // 1_000_000        # сколько миллионов уже потрачено
    data["current_million"] = total % 1_000_000       # прогресс-бар, сбрасывается на каждом миллионе
    data["limit"] = config.TOKEN_LIMIT
    data["limit_reached"] = bool(config.TOKEN_LIMIT) and total >= config.TOKEN_LIMIT
    return data


def reset():
    """Обнуляет счётчик (кнопка в настройках)."""
    with _lock:
        if config.USAGE_FILE.exists():
            config.USAGE_FILE.unlink()
    return summary()
