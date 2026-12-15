"""Список моделей и провайдеров OpenRouter с ценами: для выбора модели в «Настройках».

Список берётся из открытого API OpenRouter (ключ не нужен), сохраняется в data/models_cache.json
и обновляется раз в сутки. Нет интернета: показывается последний сохранённый список,
а если его ещё не было, короткий встроенный (FALLBACK).
Провайдеры конкретной модели (у кого дешевле, у кого есть кэш запроса) запрашиваются при открытии окна выбора.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import config

CACHE_FILE = config.DATA_DIR / "models_cache.json"
API = config.BASE_URL.rstrip("/")
LIST_TTL = 24 * 3600          # список моделей обновляется раз в сутки
ENDPOINTS_TTL = 600           # провайдеры модели: раз в 10 минут
ID_RE = re.compile(r"^[\w.\-:~]+/[\w.\-:~]+$")

_lock = threading.Lock()
_mem = None                   # {"updated": время, "models": [...], "source": "live" | "cache" | "offline"}
_endpoints = {}               # id модели -> (время, список провайдеров)


class ModelsError(Exception):
    pass


# Если интернета нет и сохранённого списка тоже: этот минимум (цены на 2026-11-17, за 1 млн токенов, $).
FALLBACK = [
    {"id": "qwen/qwen3.8-flash", "name": "Qwen3.8 Flash", "vendor": "Qwen", "in": 0.15, "out": 0.47, "cache_read": 0.016, "cache_write": None, "ctx": 1000000, "vision": True},
    {"id": "qwen/qwen3.7-flash", "name": "Qwen3.7 Flash", "vendor": "Qwen", "in": 0.03, "out": 0.13, "cache_read": 0.006, "cache_write": 0.038, "ctx": 1000000, "vision": True},
    {"id": "anthropic/claude-haiku-5.5", "name": "Claude Haiku 5.5", "vendor": "Anthropic", "in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125, "ctx": 1000000, "vision": True},
    {"id": "anthropic/claude-sonnet-5.5", "name": "Claude Sonnet 5.5", "vendor": "Anthropic", "in": 2.0, "out": 10.0, "cache_read": 0.10, "cache_write": 2.5, "ctx": 1000000, "vision": True},
    {"id": "deepseek/deepseek-v4-flash", "name": "DeepSeek V4 Flash", "vendor": "DeepSeek", "in": 0.09, "out": 0.18, "cache_read": 0.018, "cache_write": None, "ctx": 1048576, "vision": False},
    {"id": "google/gemini-3.5-flash", "name": "Gemini 3.5 Flash", "vendor": "Google", "in": 1.5, "out": 9.0, "cache_read": 0.15, "cache_write": None, "ctx": 1048576, "vision": True},
    {"id": "openai/gpt-5.4-mini", "name": "GPT-5.4 Mini", "vendor": "OpenAI", "in": 0.75, "out": 4.5, "cache_read": 0.075, "cache_write": None, "ctx": 400000, "vision": True},
]

# Что рекомендуем и для чего. «for»: main (ответы клиентам), fast (служебная: язык, перевод),
# vision (скриншоты), study (ассистент). Модели, которых сейчас нет у OpenRouter, из рекомендаций пропадают сами.
RECS = [
    {"id": "qwen/qwen3.8-flash", "badges": ["Быстро", "Дёшево"], "for": ["main", "study", "vision"],
     "note": "Лёгкая модель Qwen: хороший ответ в чат за несколько секунд при очень низкой цене."},
    {"id": "anthropic/claude-haiku-5.5", "badges": ["Быстро", "Дёшево", "Кэш"], "for": ["main", "study", "vision", "fast"],
     "note": "Лёгкая модель Claude: цена как у Qwen, обычно быстрее Sonnet. Кэш запроса даёт скидку до 90%."},
    {"id": "deepseek/deepseek-v4-flash", "badges": ["Дёшево"], "for": ["main", "fast", "study"],
     "note": "Одна из самых дешёвых. Читает только текст: скриншоты ей не отправляются."},
    {"id": "qwen/qwen3.7-plus", "badges": ["Баланс"], "for": ["main", "study", "vision"],
     "note": "Старшая модель Qwen: аккуратнее в сложных вопросах, дороже flash в 2 раза."},
    {"id": "google/gemini-3.5-flash", "badges": ["Баланс"], "for": ["main", "vision"],
     "note": "Быстрая модель Google с хорошим пониманием многих языков."},
    {"id": "openai/gpt-5.4-mini", "badges": ["Баланс"], "for": ["main", "study"],
     "note": "Компактная модель OpenAI: ровные ответы, кэш запроса включается сам."},
    {"id": "anthropic/claude-sonnet-5.5", "badges": ["Качество"], "for": ["main", "study"],
     "note": "Самые аккуратные ответы, но заметно медленнее (около 20 с). Включите стриминг: текст пойдёт сразу."},
    {"id": "anthropic/claude-opus-5.5", "badges": ["Максимум"], "for": ["main"],
     "note": "Самая сильная и самая дорогая. Для рядовых вопросов поддержки избыточна."},
    {"id": "qwen/qwen3.7-flash", "badges": ["Быстро", "Дёшево"], "for": ["fast", "vision", "study"],
     "note": "Самая дешёвая из проверенных: подходит для определения языка и перевода."},
    {"id": "google/gemini-3.5-flash-lite", "badges": ["Быстро", "Дёшево"], "for": ["fast", "vision"],
     "note": "Сверхлёгкая модель Google, понимает картинки."},
    {"id": "openai/gpt-5.4-nano", "badges": ["Быстро", "Дёшево"], "for": ["fast"],
     "note": "Самая маленькая модель OpenAI: для коротких служебных задач."},
]


def _per_million(value):
    """Цена за токен (строка из API) -> доллары за 1 млн токенов."""
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "support-helper"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ModelsError(f"OpenRouter ответил ошибкой {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ModelsError(f"Нет связи с OpenRouter: {e}")


def _trim(m):
    """Из ответа API оставляется только нужное: компактный словарь с ценами за 1 млн токенов."""
    arch = m.get("architecture") or {}
    outs = arch.get("output_modalities") or []
    mid = m.get("id") or ""
    # только текстовые модели: без генераторов картинок и аудио, без пакетных (:batch) и «плавающих» (~...) вариантов
    if not mid or mid.startswith("~") or mid.endswith(":batch") or "text" not in outs or any(o != "text" for o in outs):
        return None
    pricing = m.get("pricing") or {}
    full = m.get("name") or mid
    vendor, _, short = full.partition(": ")
    return {
        "id": mid, "name": short or full, "vendor": vendor if short else mid.split("/")[0],
        "in": _per_million(pricing.get("prompt")), "out": _per_million(pricing.get("completion")),
        "cache_read": _per_million(pricing.get("input_cache_read")),
        "cache_write": _per_million(pricing.get("input_cache_write")),
        "ctx": m.get("context_length"), "vision": "image" in (arch.get("input_modalities") or []),
        "created": m.get("created") or 0,
    }


def _read_file():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("models"), list):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _write_file(data):
    try:
        tmp = str(CACHE_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass            # кэш списка не обязателен


def load(force=False):
    """Список моделей: {"models": [...], "updated": время, "source": "live" | "cache" | "offline"}."""
    global _mem
    with _lock:
        mem = _mem or _read_file()
        fresh = bool(mem) and time.time() - mem.get("updated", 0) < LIST_TTL
        if force or not fresh:
            try:
                rows = [t for t in (_trim(m) for m in _get(API + "/models")["data"]) if t]
                if not rows:
                    raise ModelsError("пустой список")
                mem = {"updated": time.time(), "models": rows, "source": "live"}
                _write_file(mem)
            except (ModelsError, KeyError, TypeError):
                if not mem:
                    mem = {"updated": 0, "models": FALLBACK, "source": "offline"}
                else:
                    mem = {**mem, "source": "cache"}
        _mem = mem
        return mem


def known(model_id):
    """Модель из уже загруженного списка (без запросов в сеть) или None."""
    mem = _mem or _read_file()
    return next((m for m in (mem or {}).get("models", []) if m["id"] == model_id), None)


def recommended(models):
    """Рекомендации для каждой задачи: {задача: [{id, name, badges, note, цены...}]}. Нет модели у OpenRouter: пропускается."""
    by_id = {m["id"]: m for m in models}
    out = {}
    for rec in RECS:
        m = by_id.get(rec["id"])
        if not m:
            continue
        for purpose in rec["for"]:
            if purpose == "vision" and not m.get("vision"):
                continue
            out.setdefault(purpose, []).append({**m, "badges": rec["badges"], "note": rec["note"]})
    if "fast" in out:                                   # для служебных задач важна цена: дешёвые первыми
        out["fast"].sort(key=lambda m: (m.get("in") or 0) + (m.get("out") or 0))
    return out


def overview(force=False):
    mem = load(force)
    return {"models": mem["models"], "recs": recommended(mem["models"]), "updated": mem.get("updated", 0), "source": mem["source"]}


def providers(model_id):
    """Провайдеры модели: у каждого цена, кэш запроса и доступность. Одинаковые провайдеры (регионы) сводятся в одну строку."""
    if not ID_RE.match(model_id or ""):
        raise ModelsError("Неверное название модели.")
    now = time.time()
    with _lock:
        hit = _endpoints.get(model_id)
        if hit and now - hit[0] < ENDPOINTS_TTL:
            return hit[1]
    data = _get(f"{API}/models/{model_id}/endpoints")
    rows = {}
    for e in (data.get("data") or {}).get("endpoints") or []:
        price = e.get("pricing") or {}
        slug = ((e.get("tag") or e.get("provider_name") or "").split("/")[0]).lower()
        if not slug:
            continue
        row = {
            "slug": slug, "name": e.get("provider_name") or slug,
            "in": _per_million(price.get("prompt")), "out": _per_million(price.get("completion")),
            "cache_read": _per_million(price.get("input_cache_read")),
            "cache_write": _per_million(price.get("input_cache_write")),
            "ctx": e.get("context_length"), "max_out": e.get("max_completion_tokens"),
            "quant": (e.get("quantization") or "") if e.get("quantization") != "unknown" else "",
            "uptime": e.get("uptime_last_30m"),
            "speed": _speed(e.get("throughput_last_30m")),
            "implicit_cache": bool(e.get("supports_implicit_caching")),
            "explicit_cache": price.get("input_cache_write") is not None,
            "regions": 1,
        }
        old = rows.get(slug)
        if old:
            old["regions"] += 1
            old["implicit_cache"] = old["implicit_cache"] or row["implicit_cache"]
            old["explicit_cache"] = old["explicit_cache"] or row["explicit_cache"]
            if (row["in"] or 0) + (row["out"] or 0) < (old["in"] or 0) + (old["out"] or 0):
                row.update(regions=old["regions"], implicit_cache=old["implicit_cache"], explicit_cache=old["explicit_cache"])
                rows[slug] = row
        else:
            rows[slug] = row
    result = sorted(rows.values(), key=lambda r: ((r["in"] or 0) + (r["out"] or 0), r["name"]))
    with _lock:
        _endpoints[model_id] = (now, result)
    return result


def _speed(value):
    """Скорость генерации, токенов в секунду (если OpenRouter её отдаёт)."""
    if isinstance(value, dict):
        value = value.get("p50")
    try:
        return round(float(value)) if value else None
    except (TypeError, ValueError):
        return None
