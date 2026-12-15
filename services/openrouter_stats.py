"""Статистика расходов прямо из OpenRouter (а не из локальных файлов).

- key_info(): GET /key, работает с обычным ключом. Расход по ключу за сегодня, неделю, месяц и всего,
  лимит и остаток. Считает всё, что шло через этот ключ, в том числе из других программ.
- activity(): GET /activity, нужен management-ключ. Расход по дням за последние 30 дней.
"""
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

import config

class ORError(Exception):
    pass


def _get(path, key):
    if not key:
        raise ORError("Ключ не задан.")
    req = urllib.request.Request(
        config.BASE_URL.rstrip("/") + path,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ORError("OpenRouter не принял ключ (401). Проверьте ключ в «Настройках».")
        if e.code == 403:
            raise ORError("Для этих данных нужен management-ключ OpenRouter (403).")
        raise ORError(f"OpenRouter вернул ошибку {e.code}.")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ORError(f"Нет связи с OpenRouter: {e}")


def key_info():
    d = _get("/key", config.API_KEY).get("data") or {}
    return {
        "label": d.get("label"),
        "usage": d.get("usage", 0),
        "usage_daily": d.get("usage_daily", 0),
        "usage_weekly": d.get("usage_weekly", 0),
        "usage_monthly": d.get("usage_monthly", 0),
        "limit": d.get("limit"),
        "limit_remaining": d.get("limit_remaining"),
        "is_free_tier": d.get("is_free_tier", False),
    }

def activity():
    if not config.MANAGEMENT_KEY:
        raise ORError("Для графика из OpenRouter нужен management-ключ: добавьте его в «Настройки → Модель».")
    rows = _get("/activity", config.MANAGEMENT_KEY).get("data") or []
    days = {}
    for r in rows:
        day = days.setdefault(r.get("date", "")[:10], {"date": r.get("date", "")[:10], "cost": 0.0, "requests": 0, "tokens": 0})
        day["cost"] += float(r.get("usage") or 0)
        day["requests"] += int(r.get("requests") or 0)
        day["tokens"] += int(r.get("prompt_tokens") or 0) + int(r.get("completion_tokens") or 0) + int(r.get("reasoning_tokens") or 0)
    result = sorted((d for d in days.values() if d["date"]), key=lambda d: d["date"])

    # /activity не отдаёт текущий день (UTC): добавляем его из /key
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not any(d["date"] == today for d in result):
        try:
            spent = float(key_info().get("usage_daily") or 0)
            if spent:
                result.append({"date": today, "cost": spent, "requests": 0, "tokens": 0})
        except ORError:
            pass
    return result